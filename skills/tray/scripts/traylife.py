"""What the Tray's two programs share: the pane beside Claude (traypane.py) and the big window
(traypopup.py). Each shows a view (trayview.py) of the same store, carries out what comes back from
it, and draws again when something changed."""
import contextlib
import os
import re
import select
import signal
import sqlite3
import subprocess
import time
import tomllib
from typing import NamedTuple

import traydialogs
import trayfile
import traysteps
import traystore
import trayterm
import trayview

LOOK = 0.5         # seconds between looks at the store
ASK_IDLE = 5.0     # and at the lanes' records
ASK_LANES = 2.0    # and between the lead's looks at which lanes have stopped on a dialog
TOOK = 3.0         # seconds a tmux call may take
PANE_ID = re.compile(r"%[0-9]+")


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


def tab_numbers(me: str) -> dict[str, int]:
    """The number of each tab of this one's tmux session, by the id of its window."""
    with contextlib.suppress(TmuxFailed, ValueError):
        rows = tmux("list-windows", "-t", me, "-F", "#{window_id} #{window_index}").splitlines()
        return {window: int(number) for window, number in map(str.split, rows)}
    return {}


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


NOT_SAVED = "The store doesn't answer, so your last words aren't saved."


# ---- a program on the screen ------------------------------------------------------------------
class Program:
    """me: the Tray's own pane."""

    failed = ""  # which use of the store failed last

    def __init__(self, d: sqlite3.Connection, at: traystore.At, me: str, screen: trayterm.Screen,
        view: trayview.View,
    ):
        self.d, self.at, self.me, self.screen, self.view = d, at, me, screen, view
        self.switch = traystore.Switch(at.config)
        self.keys = trayterm.Keys()
        self.board, self.stamp = None, None
        self.changed: dict[int, float] = {}  # when the file of an item last changed on the screen
        self.lanes: dict[str, str] = {}  # each lane's folder
        self.lanes_read = self.dialogs_read = float("-inf")
        self.to_copy: tuple[float, str] | None = None

    # ---- what it knows
    def look(self) -> str | None:
        """One look at what it shows. Returns why it should close, or None."""
        start = time.monotonic()
        why = self.look_now()
        self.view.waited(time.monotonic() - start)
        return why

    def look_now(self) -> str | None:
        raise NotImplementedError

    def read_store(self, is_due: bool) -> None:
        """is_due: also when nobody wrote to it, since times pass."""
        for words in self.view.unsaved() if is_due else ():
            self.do_draft(*words)  # before the store is read, or the older text would count again
        if self.view.message.startswith(NOT_SAVED) and not self.view.unsaved():
            self.view.say("")
        with self.trouble("items"):
            stamp = self.d.execute("PRAGMA data_version").fetchone()[0]
            if stamp != self.stamp or is_due:
                self.board, self.stamp = traystore.board(self.d, self.at), stamp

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

    @contextlib.contextmanager
    def trouble(self, what: str):
        """A store that is locked or full doesn't end the pane: it says so, and looks again. what: which use of it
        this is, since one that goes well says nothing about a different one that failed."""
        try:
            yield
            if self.failed == what:
                self.view.trouble = ""
        except sqlite3.Error as e:
            self.failed = what
            self.view.trouble = f"The Tray's store doesn't answer ({e})"

    # ---- what he does
    def on(self, event) -> bool:
        """One key, click or paste. What the view makes of it comes back as acts. Returns whether
        there were any."""
        acts = self.view.on(event)
        start = time.monotonic()
        for act, *args in acts:
            getattr(self, f"do_{act}")(*args)
        self.view.waited(time.monotonic() - start)
        return bool(acts)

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

    def do_part(self, item: int, rev: int, text: str, is_on: bool) -> None:
        try:
            traystore.tick_part(self.d, self.at.key, item, rev, text, is_on)
        except traystore.Refused as e:
            self.view.said(item, f"Not saved: {e}")
        except sqlite3.Error as e:
            self.view.said(item, f"Not saved, try again ({e})")
        self.stamp = None

    def do_opened(self, item: int, rev: int) -> None:
        with contextlib.suppress(sqlite3.Error):  # then it stays marked as new, which harms nothing
            traystore.opened(self.d, self.at.key, item, rev)
        self.stamp = None

    def do_draft(self, item: int, text: str, act: str = "") -> bool:
        """What he typed so far, and what for (trayview.slot). Until the store has it, the view does. Returns
        whether it is a text that may be kept."""
        at = trayview.slot(item, act)
        try:
            traystore.keep_draft(self.d, item, text, act)
        except traystore.Refused as e:
            self.view.drafts[at] = ""
            self.view.missed.pop(at, None)
            if at == trayview.slot(self.view.typing_on(), self.view.doing):
                self.view.at = 0
            self.view.said(item, f"Not taken: {e}")
            self.stamp = None
            return False
        except sqlite3.Error:
            self.view.missed[at] = text
        else:
            self.view.missed.pop(at, None)
        self.stamp = None
        return True

    def do_copy(self, number: int, block: int | None = None) -> None:
        """What an item gives him to paste: its text, or else its file, or else the file's path. block:
        which one of a step's commands, with his values in it."""
        item, target = self.view.item(number), ("copy", number)
        text = trayview.body_text(item, "copy")
        if item.get("parent"):
            steps, target = self.view.item(item["parent"])["steps"], ("copy", number, block)
            if traysteps.is_paused(item, steps):
                return self.view.said(number, "not copied. Wait until it is checked.")
            text, why = ("", "") if block is None else traysteps.filled(traysteps.blocks(item["body"])[block], steps)
            if why:
                return self.view.said(number, f"not copied. It {why}." if why.startswith("needs") else
                                      "not copied, since what you gave there isn't safe in a command. Ask for it.")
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
        self.do_text(text, target)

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
        """Until there is a reason to close, which it returns, with nothing of his left undone: words that
        the store couldn't take before, and a copy whose turn hasn't come (trayterm.COPY_GAP)."""
        why = self.until_closed()
        for words in self.view.unsaved():
            self.do_draft(*words)
        if self.to_copy:
            time.sleep(max(0.0, self.to_copy[0] - time.monotonic()))
            with contextlib.suppress(OSError):  # the terminal is gone
                self.screen.copy(self.to_copy[1])
        return why

    def until_closed(self) -> str:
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
                self.resized()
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

    def resized(self) -> None:
        self.screen.again()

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
