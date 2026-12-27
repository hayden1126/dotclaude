"""The Tray's terminal: what he presses, clicks and pastes, as events, and what is written to it.

Nothing an item says goes to the terminal unchecked: safe() is the only way in for its text."""
import base64
import codecs
import contextlib
import functools
import os
import re
import sys
import termios
import tty
import unicodedata
from typing import NamedTuple

COPY_MAX = 12_000  # bytes. mosh cuts a copy at 16,384 encoded characters and says nothing
COPY_GAP = 0.4     # seconds from the blank copy to the real one: mosh drops one equal to the last
ESC_WAIT = 0.05    # seconds after which an Esc is the key, not the start of a sequence
PASTE_MAX = 200_000  # bytes of one paste that are kept
# Alternate screen; mouse with motion, in SGR form; focus events; bracketed paste; no cursor; and
# no new row at the end of one, so a character wider than cell() says moves no other row.
ON = b"\x1b[?1049h\x1b[?1003h\x1b[?1006h\x1b[?1004h\x1b[?2004h\x1b[?25l\x1b[?7l"
OFF = b"\x1b[?7h\x1b[?2004l\x1b[?1004l\x1b[?1006l\x1b[?1003l\x1b[?25h\x1b[?1049l"

PASTE_ON, PASTE_OFF = b"\x1b[200~", b"\x1b[201~"
MOUSE = re.compile(rb"\x1b\[<(\d{1,6});(\d{1,6});(\d{1,6})([Mm])")
SEQUENCE = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|O[ -~])")
UNFINISHED = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*|O)?\Z")
NAMES = {b"\x1b[A": "up", b"\x1b[B": "down", b"\x1b[C": "right", b"\x1b[D": "left",
         b"\x1bOA": "up", b"\x1bOB": "down", b"\x1bOC": "right", b"\x1bOD": "left",
         b"\x1b[H": "home", b"\x1b[F": "end", b"\x1b[1~": "home", b"\x1b[4~": "end",
         b"\x1b[5~": "page up", b"\x1b[6~": "page down", b"\x1b[3~": "delete",
         b"\x1b[Z": "back tab", b"\x1b[I": "focus", b"\x1b[O": "blur"}
# Where tmux 3.7c counts differently than Unicode's tables: measured over all that prints below
# U+20000. The first kind takes two cells, the second none.
WIDER = frozenset("☝⛹✌✍🏋🏌🕴🕵🖐").union(map(chr, [*range(0x3248, 0x3250), *range(0x4dc0, 0x4e00)]))
JOINED = frozenset(map(chr, [*range(0x1160, 0x1200), *range(0xd7b0, 0xd7fc), 0x3164]))
CONTROLS = {b"\r": "enter", b"\n": "enter", b"\t": "tab", b"\x7f": "backspace", b"\x08": "backspace"}


class Key(NamedTuple):
    """A key with a name, such as up, enter, esc or ctrl-c. focus and blur: the pane's."""
    name: str


class Text(NamedTuple):
    """Characters typed, or pasted in one go."""
    text: str
    is_paste: bool = False


class Mouse(NamedTuple):
    """what: press, release, move, wheel up or wheel down. x and y count from 0."""
    what: str
    x: int
    y: int


def safe(text: str, keep: str = "") -> str:
    """The text with nothing in it that a terminal acts on or that he couldn't see. A space of a different kind, as
    web pages have between words, becomes a plain one."""
    if text.isprintable():
        return text
    return "".join(" " if unicodedata.category(c) == "Zs" else c for c in text
                   if c in keep or c.isprintable() or unicodedata.category(c) == "Zs")


@functools.cache
def cell(c: str) -> int:
    """How many cells one character takes."""
    if unicodedata.category(c) in ("Mn", "Me") or c in JOINED:
        return 0
    return 2 if c in WIDER or unicodedata.east_asian_width(c) in "WF" else 1


def width(text: str) -> int:
    return len(text) if text.isascii() else sum(map(cell, text))


class Keys:
    """Bytes in, events out. A sequence can arrive in pieces, so what is unfinished is kept; after
    ESC_WAIT with nothing more, late() says that an Esc was the key."""

    def __init__(self):
        self.rest = b""
        self.pasting: bytearray | None = None
        self.decode = codecs.getincrementaldecoder("utf-8")("ignore").decode

    def feed(self, data: bytes) -> list:
        self.rest += data
        out = []
        while self.rest:
            if self.pasting is not None:
                if not self.paste(out):
                    break
            elif self.rest.startswith(PASTE_ON):
                self.rest, self.pasting = self.rest[len(PASTE_ON):], bytearray()
            elif self.rest[0] == 0x1b:
                if not self.sequence(out):
                    break
            else:
                self.typed(out)
        return out

    def late(self) -> list:
        """The time for the rest of a sequence is over."""
        if self.pasting is not None or not self.rest:
            return []
        escs = 0 if self.rest.strip(b"\x1b") else len(self.rest)
        self.rest = b""
        return [Key("esc")] * escs

    def paste(self, out: list) -> bool:
        body, end, after = self.rest.partition(PASTE_OFF)
        if not end:  # its end may be cut in two
            keep = next((n for n in range(len(PASTE_OFF) - 1, 0, -1)
                         if body.endswith(PASTE_OFF[:n])), 0)
            body, after = body[:len(body) - keep], body[len(body) - keep:]
        self.pasting += body[:PASTE_MAX - len(self.pasting)]
        self.rest = after
        if end:
            text = self.pasting.decode("utf-8", "ignore").replace("\r\n", "\n").replace("\r", "\n")
            out.append(Text(safe(text, keep="\n\t"), is_paste=True))
            self.pasting = None
        return bool(end)

    def sequence(self, out: list) -> bool:
        """What begins with an Esc. Alt with a key arrives as an Esc and the key, and does nothing:
        as an Esc it would end the text he writes, and the key would act on the item."""
        if self.rest[1:2] == b"\x1b":
            return self.second_esc(out)
        if m := MOUSE.match(self.rest):
            self.mouse(out, int(m[1]), int(m[2]) - 1, int(m[3]) - 1, m[4] == b"M")
        elif m := SEQUENCE.match(self.rest):
            if m[0] in NAMES:
                out.append(Key(NAMES[m[0]]))
        elif UNFINISHED.match(self.rest):
            return False
        else:
            first = self.rest[1]
            size = 1 + (1 if first < 0xc0 else 2 if first < 0xe0 else 3 if first < 0xf0 else 4)
            if len(self.rest) < size:
                return False
            self.rest = self.rest[size:]
            return True
        self.rest = self.rest[m.end():]
        return True

    def second_esc(self, out: list) -> bool:
        """Two in a row: Alt with an arrow or the like, or else the first is the key."""
        m = SEQUENCE.match(self.rest, 1)
        if not m and UNFINISHED.match(self.rest, 1):
            return False
        if m and NAMES.get(m[0], "focus") not in ("focus", "blur"):
            self.rest = self.rest[m.end():]
        else:
            self.rest = self.rest[1:]
            out.append(Key("esc"))
        return True

    def mouse(self, out: list, button: int, x: int, y: int, is_down: bool) -> None:
        """Only the plain left button acts. With shift, ctrl or alt it is his terminal's or tmux's."""
        if button in (64, 65):
            out.append(Mouse("wheel up" if button == 64 else "wheel down", x, y))
        elif button in (32, 35):
            out.append(Mouse("move", x, y))
        elif button == 0:
            out.append(Mouse("press" if is_down else "release", x, y))

    def typed(self, out: list) -> None:
        first = self.rest[:1]
        if first in CONTROLS:
            out.append(Key(CONTROLS[first]))
        elif first < b" ":
            out.append(Key(f"ctrl-{chr(first[0] + 0x60)}"))
        else:
            size = next((n for n, c in enumerate(self.rest) if c < 0x20 or c == 0x7f),
                        len(self.rest))
            text = safe(self.decode(self.rest[:size]))
            self.rest = self.rest[size:]
            if text:
                out.append(Text(text))
            return
        self.rest = self.rest[1:]


class Screen:
    """The pane as a terminal in raw mode, from `with` to its end."""

    def __init__(self, fd_in: int = 0, fd_out: int = 1):
        self.fd_in, self.fd_out, self.drawn = fd_in, fd_out, None

    def __enter__(self) -> "Screen":
        self.was = termios.tcgetattr(self.fd_in)
        tty.setraw(self.fd_in)
        self.write(ON)
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.suppress(OSError):  # the pane may be gone already
            self.write(OFF)
        with contextlib.suppress(termios.error):
            termios.tcsetattr(self.fd_in, termios.TCSADRAIN, self.was)

    def write(self, data: bytes) -> None:
        while data:
            data = data[os.write(self.fd_out, data):]

    def size(self) -> tuple[int, int]:
        size = os.get_terminal_size(self.fd_out)
        return size.columns, size.lines

    def draw(self, rows: list[str]) -> None:
        """These rows from the top, one for each the pane has and already cut to its width, with only
        colours in them besides safe() text. In one go, so nothing is seen half drawn."""
        if rows == self.drawn:
            return
        was = self.drawn if self.drawn and len(self.drawn) == len(rows) else [None] * len(rows)
        self.drawn = list(rows)
        # The rows that changed alone: a line that is slow, as over ssh, falls behind with all of them at each move
        # of his mouse. tmux then drops what is waiting, so that rows stay erased and the window seems to hang.
        body = "".join(f"\x1b[{n};1H\x1b[0m\x1b[K{row}" for n, (row, old) in enumerate(zip(rows, was), 1) if row != old)
        self.write(f"\x1b[?2026h{body}\x1b[0m\x1b[?2026l".encode())

    def again(self) -> None:
        """What is on the screen is no longer known, as after a resize."""
        self.drawn = None

    def copy(self, text: str) -> None:
        """To the clipboard of the terminal he sits at. Its selection has to be named (`c`): mosh
        passes no other."""
        self.write(b"\x1b]52;c;" + base64.b64encode(text.encode()) + b"\x07")


def fits(text: str) -> bool:
    return len(text.encode()) <= COPY_MAX


if __name__ == "__main__":  # what the terminal sends, for looking into a key that does nothing
    keys = Keys()
    with Screen() as screen:
        while (data := os.read(0, 4096)) != b"\x03":
            sys.stdout.write(f"{data!r} {keys.feed(data) or keys.late()}\r\n")
            sys.stdout.flush()
