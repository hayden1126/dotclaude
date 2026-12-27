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
import sqlite3
import subprocess
import sys
import time
import traceback
from typing import NamedTuple

import traystore
import trayterm
import trayview
from traylife import ASK_IDLE, LOOK, PANE_ID, TOOK, Program, TmuxFailed, TmuxSlow, settings, tmux

NO_TMUX = 3        # exit code of `open`: no tmux here, so there will be no pane
WIDTHS = (52, 60, 44)  # columns, in the order the width key steps through
STRIP = 3          # columns of a minimized Tray
NARROW = 100       # where Claude and the Tray have fewer columns together, it is a strip
BACK = 1.5         # seconds `open` waits for a Tray that is there to say so
ASK = 1.0          # seconds between looks at Claude's pane while the tab shows this one's title,
                   # and ASK_IDLE otherwise
UNREAD = 30.0      # seconds without a session before it closes
AGAIN = "@tray_window"  # on the Tray's pane: UP, or how the window that has just closed wants to open again
UP = "up"
SELF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tray-pane")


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
    start = ["-c", "/", *my_folders(), SELF, "draw", at, claude]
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


def my_folders() -> list[str]:
    """What tmux needs to hand on to a program it starts, since the server's own may differ."""
    return [word for name in ("XDG_STATE_HOME", "XDG_CONFIG_HOME") if name in os.environ
            for word in ("-e", f"{name}={os.environ[name]}")]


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


DOING = ("", *traystore.ASIDES)  # trayview.View.doing


class Layers(NamedTuple):
    """What the big window shows (traypopup.py), as its last arguments and the option AGAIN say it: a guide at
    one of its steps, over the whole Tray or alone, and the item he is typing on: what for (its number in DOING),
    where in the text, and the item's rev as he began. 0: none."""
    is_whole: int
    guide: int
    step: int
    field: int = 0
    doing: int = 0
    at: int = 0
    rev: int = 0

    @classmethod
    def read(cls, words: list[str]) -> "Layers":
        return cls(*map(int, words))


def client_of(pane: str, was: str = "") -> str | None:
    """The terminal he sees this pane's tab on: of those that show it, `was`, or else the one he used last. The
    window has to be told, since tmux would take the last one used anywhere."""
    window, *clients = tmux("display-message", "-p", "-t", pane, "#{window_id}", ";", "list-clients", "-F",
                            "#{window_id} #{client_control_mode} #{client_activity} #{client_name}").splitlines()
    shown = [(int(activity), name) for shows, control, activity, name in (c.split(" ", 3) for c in clients)
             if shows == window and control != "1"]
    return max(shown, key=lambda client: (client[1] == was, client))[1] if shown else None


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


# ---- its life ---------------------------------------------------------------------------------
class Pane(Program):
    def __init__(self, d: sqlite3.Connection, at: traystore.At, me: str, claude: str,
        screen: trayterm.Screen,
    ):
        super().__init__(d, at, me, screen, trayview.View(settings()))
        self.claude = claude
        self.name, self.beside = place_name(me, os.getpid()), traystore.pane_here(claude)
        self.wish, self.width = None, WIDTHS[0]  # the size he asked for, and how wide open is
        self.was = None         # whether there was little room and the Tray had items
        self.place: Place | None = None
        self.copied: dict = {}  # what its own pane has of Claude's
        self.coming: int | None = None  # the width tmux was asked for, until the terminal has it
        self.fitted = None      # the Tray's width when it was last set, and what else decided on it
        self.seen: Place | None = None  # the place at the last look that could set it
        self.shown = None       # as last told to the store
        self.beat = self.asked = self.read = float("-inf")
        self.began = time.monotonic()
        self.window: subprocess.Popen | None = None  # tmux's command for the big one, as long as that is open
        self.client = ""             # the terminal it is on
        self.ended = float("-inf")   # when it closed

    # ---- what it knows
    def look_now(self) -> str | None:
        t = time.monotonic()
        if not self.switch.on():
            return "switched off"
        is_due = traystore.now() - self.beat >= traystore.BEAT  # the store's clock runs in a sleep
        self.read_store(is_due)
        self.look_at_window()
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

    def resized(self) -> None:
        self.asked = float("-inf")
        self.coming = None
        super().resized()

    def pause(self) -> float:
        return min(super().pause(), LOOK / 5 if self.window else LOOK)

    # ---- the big window
    def do_window(self, guide: int | None) -> None:
        """Not while the store doesn't have his last words: he would go on without them there, and this Tray would
        save them over what he writes."""
        for words in self.view.unsaved():
            self.do_draft(*words)
        if self.view.unsaved():
            return self.view.say("The store doesn't answer, so your last words aren't saved. Open the window once they are.")
        self.open_window(Layers(guide is None, guide or 0, self.view.steps.get(guide, 0)))

    def open_window(self, layers: Layers, client: str = "") -> None:
        """client: the terminal it was on, when it opens again. The focus goes to the Tray first and stays there
        for as long as the window is open: what he presses before it is there, or after it has gone, mustn't
        reach Claude."""
        with contextlib.suppress(TmuxFailed):
            if not (client := client_of(self.me, client)):
                return
            if self.window:  # on a different terminal, and there is one at a time
                with contextlib.suppress(TmuxFailed, subprocess.TimeoutExpired):
                    tmux("display-popup", "-C", "-c", self.client)
                    self.window.wait(TOOK)
            self.client = client
            tmux("select-pane", "-Z", "-t", self.me, ";", "set-option", "-p", "-u", "-t", self.me, AGAIN)
            self.window = subprocess.Popen(
                ["tmux", "-u", "display-popup", "-B", "-E", "-c", client, "-t", self.me, "-w", "100%", "-h", "100%",
                 "-d", "/", *my_folders(), SELF, "window", self.at.text(), self.me, self.claude, client,
                 *(str(int(part)) for part in layers)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def look_at_window(self) -> None:
        """Opens it again when it closed for that alone: a popup can't grow with its terminal."""
        if self.window is None or self.window.poll() is None:
            return
        self.window, self.ended = None, time.monotonic()
        with contextlib.suppress(TmuxFailed, ValueError, TypeError):
            if (said := self.window_says()) and said != UP:
                self.open_window(Layers.read(said.split()), self.client)

    def window_says(self) -> str:
        return tmux("show-options", "-p", "-q", "-v", "-t", self.me, AGAIN).strip()

    # ---- what he does
    def on(self, event) -> bool:
        """While the window is up it hears his terminal, so what comes here is from a different one, such as
        his phone, and counts. While it opens, closes or opens again, nothing does. Nor does a click or a
        letter just after it: the second click of two beside it would press what was under it."""
        self.look_at_window()
        if event == trayterm.Key("focus"):
            self.asked = float("-inf")  # its title shows from now on
        elif event == trayterm.Key("blur"):
            pass
        elif self.window:
            is_up = False
            with contextlib.suppress(TmuxFailed):
                is_up = self.window_says() == UP
            if not is_up:
                return False
        elif not isinstance(event, trayterm.Key) and time.monotonic() - self.ended < trayview.STILL:
            return False
        return super().on(event)

    def do_small(self) -> None:
        """The other of the two sizes, by what he sees: he may have dragged it."""
        columns = self.coming or self.screen.size()[0]
        self.wish = "open" if columns < trayview.SMALL else "strip"
        self.fitted = None

    def do_width(self) -> None:
        self.width = WIDTHS[(WIDTHS.index(self.width) + 1) % len(WIDTHS)]

    def do_leave(self) -> None:
        """Back to Claude, so that what he types next goes there."""
        if self.place and not self.place.is_zoomed:
            with contextlib.suppress(TmuxFailed):
                tmux("select-pane", "-t", self.claude)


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
            return kept_if_it_fails(draw_pane, at, claude)
        case ["window", at, me, claude, client, *layers]:
            import traypopup  # which imports this module
            return kept_if_it_fails(traypopup.draw_window, at, me, claude, client, Layers.read(layers))
    print("usage: tray-pane open AT | draw AT PANE | window AT TRAY PANE CLIENT WHOLE GUIDE STEP", file=sys.stderr)
    return 2


def kept_if_it_fails(run, *args) -> int:
    """What it drew on closes with it, so the failure is kept where somebody can look."""
    try:
        return run(*args)
    except Exception:
        path = os.path.join(traystore.state_dir(), "tray", "pane.err")
        with contextlib.suppress(OSError), open(path, "w") as f:
            f.write(f"{time.ctime()}\n{traceback.format_exc()}")
        return 1
