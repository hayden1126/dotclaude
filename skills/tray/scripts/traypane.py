"""The Tray's pane: how it gets beside Claude, and its life there. trayview.py draws it, trayterm.py
is its terminal, traystore.py holds the items.

It belongs to one Claude pane, and follows it: it copies its title, star and folder, so the tab
bar and the tab's menus work the same with the focus on the Tray. It closes by itself when that
pane is gone, when a newer Tray has taken over, when the Tray is switched off, or when no session has
read for its lane for UNREAD seconds. A /pass is shorter than that, so the Tray stays through one.

It runs in /, since a folder of the lane would keep `lane done` from removing it."""
import contextlib
import os
import re
import select
import signal
import sqlite3
import subprocess
import sys
import time
import tomllib
import traceback
from typing import NamedTuple

import traydialogs
import trayfile
import trayterm
import traystore
import trayview

NO_TMUX = 3        # exit code of `open`: no tmux here, so there will be no pane
WIDTHS = (52, 60, 44)  # columns, in the order the width key steps through
STRIP = 3          # columns of a minimized Tray
NARROW = 100       # where Claude and the Tray have fewer columns together, it is a strip
BACK = 1.5         # seconds `open` waits for a Tray that is there to say so
LOOK = 0.5         # seconds between looks at the store
ASK = 1.0          # seconds between looks at Claude's pane while the tab shows this one's title
ASK_IDLE = 5.0     # and otherwise
ASK_LANES = 2.0    # and between the lead's looks at which lanes have stopped on a dialog
UNREAD = 30.0      # seconds without a session before it closes
PANE_ID = re.compile(r"%[0-9]+")
TOOK = 3.0         # seconds a tmux call may take
SELF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tray-pane")


class TmuxFailed(Exception):
    """tmux said no: what it was asked for isn't there, or it isn't running."""


class TmuxSlow(TmuxFailed):
    """It gave no answer in time, which says nothing about what is there."""


def tmux(*args: str) -> str:
    """-u: without it, a server started in no UTF-8 locale prints tabs and accents as _."""
    try:
        run = subprocess.run(["tmux", "-u", *args], capture_output=True, text=True, errors="replace",
                             timeout=TOOK, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        raise TmuxSlow(str(e)) from None
    except OSError as e:
        raise TmuxFailed(str(e)) from None
    if run.returncode:
        raise TmuxFailed(run.stderr.strip())
    return run.stdout


# ---- beside Claude ----------------------------------------------------------------------------
def open_pane(at: str) -> int:
    """Put the Tray of `at` beside the Claude whose environment this runs in. A Tray that is there
    already but that nobody hears from is started again in its place. After a sleep of the machine,
    nobody has heard from a healthy one either, so it gets a moment."""
    claude = os.environ.get("TMUX_PANE", "")
    if not (traystore.pane_here() and PANE_ID.fullmatch(claude)):
        return NO_TMUX
    fields = "#{pane_id}\t#{pane_width}\t#{window_zoomed_flag}\t#{@tray_of}"
    try:
        panes = [line.split("\t") for line in
                 tmux("list-panes", "-t", claude, "-F", fields).splitlines()]
    except TmuxSlow:
        raise
    except TmuxFailed:
        return NO_TMUX
    start = ["-c", "/"]
    for name in ("XDG_STATE_HOME", "XDG_CONFIG_HOME"):  # the server's own may differ
        if name in os.environ:
            start += ["-e", f"{name}={os.environ[name]}"]
    start += [SELF, "draw", at, claude]
    was = next((pane for pane, *_, beside in panes if beside == claude), None)
    if was and is_heard(traystore.At.read(at).scope, traystore.pane_here(claude)):
        return 0
    if was:
        tmux("respawn-pane", "-k", "-t", was, *start)
    else:
        _, columns, zoomed, _ = next(pane for pane in panes if pane[0] == claude)
        # A zoomed pane of his stays zoomed, with the Tray behind it. In any other window -Z would zoom.
        # What room Claude has without the zoom isn't known, so the Tray gets its width afterwards.
        zoom = ["-Z"] if zoomed == "1" else []
        width = STRIP if zoom or int(columns) < NARROW else WIDTHS[0]
        tmux("split-window", "-h", "-d", *zoom, "-l", str(width), "-t", claude, *start)
    return 0


def is_heard(scope: str, beside: str) -> bool:
    """Whether the Tray beside that Claude says within BACK seconds that it is there."""
    end = time.monotonic() + BACK
    with contextlib.closing(traystore.connect(traystore.store_path())) as d:
        while traystore.pane_shows(d, scope, beside) == "gone":
            if time.monotonic() >= end:
                return False
            time.sleep(0.1)
    return True


def place_name(pane: str, pid: int) -> str:
    """What a Tray calls itself in the store. With its process, since a respawned pane keeps its id
    and the old process may still be on its way out."""
    return f"{traystore.pane_here(pane)} {pid}"


class Place(NamedTuple):
    """Where the Tray's pane is, and what it copies from Claude's."""
    window_width: int
    columns: int
    beside: tuple[int, str] | None  # the columns and id of the pane across the border to its left
    before: frozenset[str]  # the panes to its left
    after: tuple[str, ...]  # the panes to its right
    is_active: bool  # its title is the tab's
    is_zoomed: bool  # one pane fills the window
    star: str
    title: str
    folder: str

    @property
    def room(self) -> int:
        """The columns there are for the Tray and the pane beside it, Claude's unless he split that one.
        Moving their border doesn't change it, or the Tray could open and close without end."""
        return self.beside[0] + 1 + self.columns if self.beside else self.window_width


MINE = "#{window_id}\t#{window_width}\t#{pane_active}\t#{window_zoomed_flag}\t#{window_panes}"
SIDES = "#{pane_id}\t#{pane_left}\t#{pane_right}\t#{pane_top}\t#{pane_bottom}"
CLAUDES = "#{window_id}\t#{pane_dead}\t#{?@claude_star,1,}\t#{pane_title}\t#{pane_current_path}"


def look_around(me: str, claude: str) -> Place | None:
    """None: Claude's pane is gone, or in a different window. Raises TmuxSlow."""
    try:
        out = tmux("display-message", "-p", "-t", me, MINE, ";", "list-panes", "-t", me, "-F", SIDES, ";",
                   "display-message", "-p", "-t", claude, CLAUDES)
        mine, _, rest = out.partition("\n")
        window, window_width, active, zoomed, count = mine.split("\t")
        *panes, claudes = rest.split("\n", int(count))
        # The folder last: it may hold anything.
        beside, is_dead, star, title, folder = claudes.removesuffix("\n").split("\t", 4)
        sides = {pane: tuple(map(int, numbers)) for pane, *numbers in (p.split("\t") for p in panes)}
        left, right, top, bottom = sides[me]
    except TmuxSlow:
        raise
    except (TmuxFailed, ValueError, KeyError):
        return None
    if beside != window or is_dead == "1":
        return None
    # The widest of those that touch it: one that is split further has its size from a border of its own.
    # Not right if every one of them is, with something to the Tray's right as well: tmux then has no
    # pane whose size moves the border to its left alone.
    touching = [(b - a + 1, pane) for pane, (a, b, c, d) in sides.items()
                if b + 2 == left and c <= bottom and top <= d]
    return Place(int(window_width), right - left + 1, max(touching, default=None),
                 frozenset(pane for pane, (_, b, *_) in sides.items() if b < left),
                 tuple(pane for pane, (a, *_) in sides.items() if a > right),
                 active == "1", zoomed == "1", star, title, folder)


def tab_numbers(me: str) -> dict[str, int]:
    """The number of each tab of this one's tmux session, by the id of its window."""
    with contextlib.suppress(TmuxFailed, ValueError):
        rows = tmux("list-windows", "-t", me, "-F", "#{window_id} #{window_index}").splitlines()
        return {window: int(number) for window, number in map(str.split, rows)}
    return {}


def plan(place: Place, wish: str | None, width: int, has_items: bool) -> tuple[int, str]:
    """How wide the Tray should be, and what he can see of it (traystore.SHOWN). wish: the size he
    chose himself, open or strip."""
    is_open = wish == "open"
    width = min(width, place.room - 2)
    if wish == "strip" or width < trayview.SMALL or place.room < NARROW and not is_open:
        return STRIP, "strip"
    if place.is_zoomed and not place.is_active:
        return width, "strip"
    return (width if has_items or is_open else STRIP), "open" if has_items else "empty"


def folders_of(at: traystore.At) -> dict[str, str]:
    """The checkout of each lane of the repo, as far as its record can be trusted: a sandboxed
    session can write those."""
    lib = traystore.lanelib()
    repo = lib.Repo(os.path.dirname(at.common), at.common)
    lanes = repo.lanes()
    return {lane["id"]: lane["path"] for lane in lanes
            if lib.is_live(lane) and not lib.worktree_problem(repo, lane["path"], lanes)}


# ---- its settings -----------------------------------------------------------------------------
class Settings(NamedTuple):
    """This device's, from ~/.config/dotclaude/tray.toml, which only he writes."""
    host: str | None = None  # what `ssh` on his other computer calls this one
    is_plain: bool = False   # icons that need no Nerd Font


def settings() -> Settings:
    """Whatever is missing or wrong there counts as not set."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        with open(os.path.join(base, "dotclaude", "tray.toml"), "rb") as f:
            said = tomllib.load(f)
    except (OSError, ValueError):
        return Settings()
    host = said.get("host")
    return Settings(host if isinstance(host, str) else None, said.get("icons") == "plain")


# ---- its life ---------------------------------------------------------------------------------
class Pane:
    def __init__(self, d: sqlite3.Connection, at: traystore.At, me: str, claude: str,
        screen: trayterm.Screen,
    ):
        self.d, self.at, self.me, self.claude, self.screen = d, at, me, claude, screen
        self.name, self.beside = place_name(me, os.getpid()), traystore.pane_here(claude)
        self.switch = traystore.Switch(at.config)
        self.keys = trayterm.Keys()
        self.view = trayview.View(settings())
        self.wish, self.width = None, WIDTHS[0]  # the size he asked for, and how wide open is
        self.was = None         # whether there was little room and the Tray had items
        self.board, self.stamp = None, None
        self.place: Place | None = None
        self.copied: dict = {}  # what its own pane has of Claude's
        self.coming: int | None = None  # the width tmux was asked for, until the terminal has it
        self.fitted = None      # the Tray's width when it was last set, and what else decided on it
        self.seen: Place | None = None  # the place at the last look that could set it
        self.changed: dict[int, float] = {}  # when the file of an item last changed on the screen
        self.shown = None       # as last told to the store
        self.beat = self.asked = self.read = float("-inf")
        self.lanes: dict[str, str] = {}  # each lane's folder
        self.lanes_read = self.dialogs_read = float("-inf")
        self.began = time.monotonic()
        self.to_copy: tuple[float, str] | None = None

    # ---- what it knows
    def look(self) -> str | None:
        """One look at the store and at tmux. Returns why the pane should close, or None."""
        start = time.monotonic()
        why = self.look_now()
        self.view.waited(time.monotonic() - start)
        return why

    def look_now(self) -> str | None:
        t = time.monotonic()
        if not self.switch.on():
            return "switched off"
        is_due = traystore.now() - self.beat >= traystore.BEAT  # the store's clock runs in a sleep
        for item, text in self.view.unsaved().items() if is_due else ():
            self.do_draft(item, text)  # before the store is read, or the older text would count again
        with self.trouble():
            stamp = self.d.execute("PRAGMA data_version").fetchone()[0]
            if stamp != self.stamp or is_due:
                self.board, self.stamp = traystore.board(self.d, self.at), stamp
        if self.board and self.board["attended"]:
            self.read = t
        if t - max(self.read, self.began) > UNREAD:
            return "nobody reads for the lane"
        if t - self.asked >= (ASK if self.place and self.place.is_active else ASK_IDLE):
            self.asked = t
            try:
                if not self.find_place():
                    return "no Claude beside it"
            except TmuxSlow:
                if self.place is None:
                    return None
            self.copy_claudes(self.place)
        self.look_at_files(t)
        if self.place is None:
            return None
        has_items = self.view.has_items(self.board)
        self.keep_wish((self.place.room < NARROW, has_items))
        width, shown = plan(self.place, self.wish, self.width, has_items)
        self.fit(width)
        if shown == "open" and (self.coming or self.screen.size()[0]) < trayview.SMALL:
            shown = "strip"  # he dragged it that small: it draws only the count
        if (is_due or shown != self.shown) and not self.tell(shown):
            return "a newer Tray took over"
        return None

    def keep_wish(self, now: tuple[bool, bool]) -> None:
        """Open lasts while what made it a strip does: until the room crosses NARROW, or the last item
        goes."""
        if self.was and self.wish == "open" and (now[0] != self.was[0] or self.was[1] > now[1]):
            self.wish = None
        self.was = now

    def look_at_files(self, t: float) -> None:
        """The lanes and their dialogs, for the lead, and the files of the items he has open."""
        if self.at.is_lead:
            self.view.lanes = len(self.folders_by_lane(t))
            if t - self.dialogs_read >= ASK_LANES:
                self.dialogs_read = t
                try:
                    self.view.dialogs = traydialogs.dialogs(
                        self.lanes, lambda: tab_numbers(self.me), lambda: traystore.planning(self.d, self.at))
                except Exception:  # as for the lanes: Claude Code's files are its own to change
                    self.view.dialogs = {}
        was, self.view.files = self.view.files, {
            i["id"]: trayfile.look(i["body"]["file"], self.folders(i))
            for i in self.view.open_files(self.board)}
        for number, seen in self.view.files.items():
            if number in was and seen != was[number]:
                self.changed[number] = time.monotonic()

    def folders_by_lane(self, t: float) -> dict[str, str]:
        if t - self.lanes_read >= ASK_IDLE:
            self.lanes_read = t
            try:
                self.lanes = folders_of(self.at)
            except Exception:  # whatever is wrong with the records, the Tray goes on without
                self.lanes = {}
        return self.lanes

    def folders(self, item: dict) -> list[str]:
        """Where a file of this item may be read: its lane's checkout and the main one."""
        own = self.folders_by_lane(time.monotonic()).get(traystore.lane_name(item["scope"]))
        return [*([own] if own else []), os.path.dirname(self.at.common)]

    def tell(self, shown: str) -> bool:
        """The beat. False: a newer pane has the place. It needn't outlast a power cut, so it
        doesn't wait for the disk as his ticks do."""
        with self.trouble():
            self.d.execute("PRAGMA synchronous=NORMAL")
            try:
                is_mine = traystore.pane_beat(self.d, self.at.scope, self.name, self.beside, shown,
                                              is_first=self.shown is None)
            finally:
                self.d.execute("PRAGMA synchronous=FULL")
            self.beat, self.shown = traystore.now(), shown
            return is_mine
        return True

    @contextlib.contextmanager
    def trouble(self):
        """A store that is locked or full doesn't end the pane: it says so, and looks again."""
        try:
            yield
            self.view.trouble = ""
        except sqlite3.Error as e:
            self.view.trouble = f"The Tray's store doesn't answer ({e})"

    # ---- what it does to tmux
    def copy_claudes(self, place: Place) -> None:
        """The tab bar and the menus read these from the pane with the focus."""
        want = {"@claude_star": place.star, "@tray_cwd": place.folder}
        with contextlib.suppress(TmuxFailed):
            for name, value in want.items():
                value = re.sub(r";\Z", r"\;", value)  # tmux takes a last ; as the end of a command
                if self.copied.get(name) != value:
                    tmux("set-option", "-p", "-t", self.me, *(
                        [name, value] if value else ["-u", name]))
                    self.copied[name] = value
        if self.copied.get("title") != place.title:
            # Not with select-pane -T, which would run a #(command) in a title.
            self.screen.write(f"\x1b]2;{trayterm.safe(place.title)}\x1b\\".encode())
            self.copied["title"] = place.title

    def find_place(self) -> bool:
        """Look at the panes now. False: there is no Claude beside this one. Raises TmuxSlow."""
        if not (place := look_around(self.me, self.claude)):
            return False
        if place.is_zoomed and self.place:  # the sizes are those of the one pane that shows
            place = place._replace(columns=self.place.columns, beside=self.place.beside,
                                   after=self.place.after)
        self.place = place
        return True

    def fit(self, width: int) -> None:
        """Set the width when it changes, or the window's does, or the panes to the right do, or one to
        the left closes: tmux may have given the Tray its columns. In between it is his to drag. The columns come from the
        pane to its left and go back there: tmux would take them from one to its right."""
        want = lambda: (self.place.window_width, self.place.after, width)
        if self.place.is_zoomed:
            return
        # tmux 3.8 gives the columns of a pane that closes to its left to the Tray (3.7: to the pane
        # before that one). limit: one that came and went between two looks can't be told from his
        # dragging, so then the Tray keeps them.
        now, seen = self.place, self.seen or self.place
        if seen.before - now.before and seen.columns != now.columns:
            self.fitted = None
        self.seen = now
        if want() == self.fitted:
            return
        with contextlib.suppress(TmuxFailed):
            # The last look is up to ASK_IDLE old. He may have zoomed since, which this would end.
            if not self.find_place() or self.place.is_zoomed:
                return
            self.fitted = want()
            if self.place.beside and self.place.after:
                columns, pane = self.place.beside
                tmux("resize-pane", "-t", pane, "-x", str(columns + self.place.columns - width))
            else:
                tmux("resize-pane", "-t", self.me, "-x", str(width))
            self.coming = width

    # ---- what he does
    def on(self, event) -> bool:
        """One key, click or paste. What the view makes of it comes back as acts. Returns whether
        there were any."""
        if event == trayterm.Key("focus"):
            self.asked = float("-inf")  # its title shows from now on
        acts = self.view.on(event)
        start = time.monotonic()
        for act, *args in acts:
            getattr(self, f"do_{act}")(*args)
        self.view.waited(time.monotonic() - start)
        return bool(acts)

    def do_small(self) -> None:
        """The other of the two sizes, by what he sees: he may have dragged it."""
        columns = self.coming or self.screen.size()[0]
        self.wish = "open" if columns < trayview.SMALL else "strip"
        self.fitted = None

    def do_width(self) -> None:
        self.width = WIDTHS[(WIDTHS.index(self.width) + 1) % len(WIDTHS)]

    def do_item(self, do: str, item: int, rev: int, text: str | None = None) -> None:
        """An act on an item, on disk before the Tray shows it as done."""
        try:
            traystore.hayden(self.d, self.at.key, {"do": do, "id": item, "rev": rev, "text": text})
        except traystore.Refused as e:
            self.view.said(item, f"Not saved: {e}")
        except sqlite3.Error as e:
            self.view.said(item, f"Not saved, try again ({e})")
        else:
            for _, *words in self.view.saved(do, item):
                self.do_draft(*words)
        self.stamp = None  # its own writes don't show in data_version

    def do_opened(self, item: int, rev: int) -> None:
        with self.trouble():
            traystore.opened(self.d, self.at.key, item, rev)
        self.stamp = None

    def do_draft(self, item: int, text: str) -> None:
        """What he typed so far. Until the store has it, the view does."""
        try:
            traystore.keep_draft(self.d, item, text)
        except sqlite3.Error:
            self.view.missed.add(item)
        else:
            self.view.missed.discard(item)
        self.stamp = None

    def do_leave(self) -> None:
        """Back to Claude, so that what he types next goes there."""
        if self.place and not self.place.is_zoomed:
            with contextlib.suppress(TmuxFailed):
                tmux("select-pane", "-t", self.claude)

    def do_copy(self, number: int) -> None:
        """What an item gives him to paste: its text, or else its file, or else the file's path."""
        item = self.view.item(number)
        text = trayview.body_text(item, "copy")
        if not text:
            path, folders = item["body"]["file"], self.folders(item)
            try:
                file = trayfile.read(path, folders)
            except trayfile.TooLong:
                return self.too_long(number, "", trayfile.copy_command(path, settings().host), True)
            except trayfile.NotShown:
                text = path
            else:
                seen = self.view.files.get(number)
                if seen and (not seen.file or seen.file.stamp != file.stamp) \
                        or time.monotonic() - self.changed.get(number, float("-inf")) < trayview.STILL:
                    self.changed[number] = time.monotonic()
                    return self.view.said(number, "its file has just changed. Look at it again, "
                                                  "then copy it.")
                text = file.text
                if not text:
                    return self.view.said(number, "its file is empty, so nothing was copied.")
                if not trayterm.fits(text):
                    return self.too_long(number, text, trayfile.copy_command(
                        path, settings().host), True)
        self.do_text(text, ("copy", number))

    def too_long(self, number: int, text: str, command: str | None, is_file: bool) -> None:
        size = f"{len(text.encode()):,} bytes" if text else f"over {trayfile.READ_MAX:,} bytes"
        why = f"too long to copy from here ({size}, and {trayterm.COPY_MAX:,} get through)."
        if command and not trayterm.fits(command):
            command = None
        if command:
            why += (" This copies the whole file from a terminal tab on your computer, as the file is "
                    "at that moment.")
        elif is_file:
            why += " With host in ~/.config/dotclaude/tray.toml there is a command for it here."
        else:
            why += " Ask the session to put it in a file."
        self.view.said(number, why, command)

    def do_text(self, text: str, target: tuple) -> None:
        """To his clipboard."""
        if not trayterm.fits(text):
            return self.view.say("It is too long to copy from here.") if len(target) == 1 \
                else self.too_long(target[1], text, None, False)
        with contextlib.suppress(TmuxFailed):  # it can't say: then try
            if tmux("show-options", "-sv", "set-clipboard").strip() != "on":
                return self.view.say("Not copied: tmux's set-clipboard option isn't on.")
        self.screen.copy(" ")
        self.to_copy = (time.monotonic() + trayterm.COPY_GAP, text)
        self.view.copied(*target)

    # ---- the loop
    def run(self) -> str:
        """Until there is a reason to close, which it returns."""
        woken = wake_on(signal.SIGTERM, signal.SIGHUP, signal.SIGWINCH)
        while True:
            if why := self.look():
                return why
            self.draw()
            ready = select.select([self.screen.fd_in, woken], [], [], self.pause())[0]
            if self.to_copy and time.monotonic() >= self.to_copy[0]:
                self.screen.copy(self.to_copy[1])
                self.to_copy = None
            if woken in ready:
                if set(os.read(woken, 1024)) - {signal.SIGWINCH}:
                    return "told to end"
                self.asked = float("-inf")
                self.coming = None
                self.screen.again()
            if self.screen.fd_in in ready:
                data = os.read(self.screen.fd_in, 65536)
                if not data:
                    return "no terminal"
                events = self.keys.feed(data)
            else:
                events = self.keys.late()
            for event in settled(events):  # each on what the one before left, also when they come together
                if self.on(event) and (why := self.look()):
                    return why
                self.draw()

    def draw(self) -> None:
        self.screen.draw(self.view.rows(self.board, *self.screen.size()))

    def pause(self) -> float:
        if self.keys.rest and self.keys.pasting is None:
            return trayterm.ESC_WAIT
        if self.to_copy:
            return max(0.0, min(LOOK, self.to_copy[0] - time.monotonic()))
        return LOOK


def settled(events: list) -> list:
    """Without the places his pointer only passed: each would cost a drawing."""
    is_move = lambda e: isinstance(e, trayterm.Mouse) and e.what == "move"
    return [e for e, then in zip(events, [*events[1:], None]) if not (is_move(e) and is_move(then))]


def wake_on(*signals: int) -> int:
    """A descriptor with a byte for each of these signals, its number."""
    out, into = os.pipe()
    os.set_blocking(into, False)
    signal.set_wakeup_fd(into)
    for number in signals:
        signal.signal(number, lambda *_: None)
    return out


def draw_pane(at_text: str, claude: str) -> int:
    """What runs in the pane."""
    at, me = traystore.At.read(at_text), os.environ.get("TMUX_PANE", "")
    if not (traystore.pane_here(me) and PANE_ID.fullmatch(me) and PANE_ID.fullmatch(claude)):
        return NO_TMUX
    tmux("set-option", "-p", "-t", me, "@tray_of", claude, ";",
         "set-option", "-p", "-t", me, "remain-on-exit", "off")
    with contextlib.closing(traystore.connect(traystore.store_path())) as d:
        try:
            with trayterm.Screen() as screen:
                Pane(d, at, me, claude, screen).run()
        finally:
            with contextlib.suppress(sqlite3.Error):
                traystore.pane_left(d, at.scope, place_name(me, os.getpid()))
    return 0


def main(argv: list[str]) -> int:
    match argv:
        case ["open", at]:
            try:
                return open_pane(at)
            except TmuxFailed as e:
                print(f"tray-pane: {e}", file=sys.stderr)
                return 1
        case ["draw", at, claude]:
            try:
                return draw_pane(at, claude)
            except Exception:  # the pane closes with it, so it is kept where somebody can look
                path = os.path.join(traystore.state_dir(), "tray", "pane.err")
                with contextlib.suppress(OSError), open(path, "w") as f:
                    f.write(f"{time.ctime()}\n{traceback.format_exc()}")
                return 1
    print("usage: tray-pane open AT | tray-pane draw AT PANE", file=sys.stderr)
    return 2
