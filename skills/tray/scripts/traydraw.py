"""What the Tray's drawings are made of: colours, icons, text cut into cells, and rows. The pane
(trayview.py), a guide (trayguide.py) and the window (traywindow.py) all draw with these.

A row is made of segments, each with its colour (None: its row's background), whether it is bold,
the target a click on it has and a background. A target is a tuple such as ("tick", 41). On a row
with a target of its own, the segments without one share the row's."""
import functools
import re
from typing import NamedTuple

from trayterm import cell, safe, width

EDGE = 2         # columns at the left of an open Tray that minimize it, all the way down
GRIP = "›"       # halfway down it, with a brighter cell above and below
PLACES = ("at", "typing")  # targets that are places to be and not something to press
LOOKS = re.compile("[\ufe0e\ufe0f\U0001f3fb-\U0001f3ff]")

# ---- colours ----------------------------------------------------------------------------------
PANE, PAGE, WHITE = "#1D1E20", "#262729", "#FFFFFF"
TEXT, DIM, GRAY = "#DCDFE4", "#9AA2AC", "#B0BEC4"
WINDOW = "#2F3237"
BLUE, YELLOW, GREEN, PURPLE, RED = "#00B0FF", "#FFC900", "#3DD177", "#C678DD", "#EE3C75"
LINK, ON_CHIP, ON_FIELD = "#80D7FE", "#A9DDFF", "#E3E6EB"
FIELD, TYPING = "#4A4E56", "#F4F6F8"


@functools.cache
def mix(a: str, b: str, part: float) -> str:
    """`part` of b in a."""
    return "#" + "".join(
        f"{int(int(a[i:i + 2], 16) * (1 - part) + int(b[i:i + 2], 16) * part + 0.5):02X}"
        for i in (1, 3, 5))


CHIP = mix(PAGE, BLUE, 0.24)


def code_of(ground: str) -> str:
    """The background of a block to copy: a shade darker than what is behind it."""
    return mix(ground, "#000000", 0.3)


@functools.cache
def sgr(colour: str, is_bold: bool, back: str) -> str:
    fg, bg = (";".join(str(int(c[i:i + 2], 16)) for i in (1, 3, 5)) for c in (colour, back))
    return f"\x1b[0{';1' if is_bold else ''};38;2;{fg};48;2;{bg}m"


class Icons(NamedTuple):
    box: str
    done: str
    shut: str
    open: str
    pencil: str
    undo: str
    remove: str
    wider: str
    left: str
    expand: str
    is_wide: bool  # the pencil and the expand icon are wider than their cells


NERD = Icons("\uf096", "\uf00c", "\uf0da", "\uf0d7", "\U000f03eb", "\uf0e2", "\uf00d", "↔", "\uf0d9",
             "\U000f0616", True)
PLAIN = Icons("☐", "✓", "▸", "▾", "✎", "↶", "✕", "↔", "◂", "⤢", False)


# ---- text into cells --------------------------------------------------------------------------
def clean(text: str) -> str:
    """Text of an item or file as it may be drawn. What only picks how a symbol looks goes too, its
    skin tone included, since terminals disagree on the width they give it."""
    return LOOKS.sub("", safe(text.expandtabs(4)))


def in_a_row(text: str) -> str:
    return clean(text.replace("\n", " "))


def head(text: str, columns: int) -> str:
    """As much of its start as fits."""
    if width(text) <= columns:
        return text
    used = 0
    for n, c in enumerate(text):
        used += cell(c)
        if used > columns:
            return text[:n]
    return text


def tail(text: str, columns: int) -> str:
    return head(text[::-1], columns)[::-1]


def cut(text: str, columns: int) -> str:
    if width(text) <= columns:
        return text
    return head(text, columns - 1).rstrip() + "…" if columns > 0 else ""


@functools.lru_cache(256)
def chop(text: str, columns: int) -> list[str]:
    """Its lines as they are, each cut into rows wherever the width ends."""
    out = []
    for line in text.splitlines() or [""]:
        line = clean(line)
        start = used = 0
        for n, size in enumerate(map(cell, line)) if width(line) > columns else ():
            if used + size > columns and n > start:
                out.append(line[start:n])
                start, used = n, 0
            used += size
        out.append(line[start:])
    return out


@functools.lru_cache(256)
def wrap(text: str, columns: int) -> list[str]:
    """Between words, and inside one only when it is wider than a row."""
    out = []
    for line in text.splitlines() or [""]:
        row = ""
        for word in clean(line).split(" "):
            if row and width(row) + 1 + width(word) > columns:
                out.append(row)
                row = word
            else:
                row = f"{row} {word}" if row else word
            if width(row) > columns:
                *full, row = chop(row, columns)
                out += full
        out.append(row)
    return out


# ---- rows -------------------------------------------------------------------------------------
def number_of(target: tuple | None) -> int | None:
    """The item a target is about: the first number in it."""
    return next((part for part in target[1:] if type(part) is int), None) if target else None


class Seg(NamedTuple):
    text: str
    colour: str | None = TEXT
    is_bold: bool = False
    target: tuple | None = None
    back: str | None = None


class Line(NamedTuple):
    segs: list[Seg]
    target: tuple | None = None
    back: str | None = None
    indent: int = 0  # columns before its background starts
    label: Seg | None = None  # what stands in those


def cells(segs: list[Seg]) -> int:
    return sum(width(s.text) for s in segs)


def fitted(segs: list[Seg], columns: int) -> list[Seg]:
    if cells(segs) <= columns:
        return segs
    out, left = [], columns
    for seg in segs:
        if (size := width(seg.text)) >= left:
            return [*out, seg._replace(text=cut(seg.text + " ", left))]
        out.append(seg)
        left -= size
    return out


def spread(left: list[Seg], right: list[Seg], columns: int) -> list[Seg]:
    """left and right at the two ends of a row, with left cut where they would meet."""
    size = cells(right)
    left = fitted(left, columns - (size + 1 if size else 0))
    return [*left, Seg(" " * max(0, columns - cells(left) - size)), *right]


def chip(text: str, *target, colour: str = ON_CHIP) -> Seg:
    """Whatever can be pressed is a filled one of these. Plain text never is."""
    return Seg(f" {text} ", colour, target=target, back=CHIP)


class Painter:
    """One row from left to right: its text with colours, and which cells have which target."""

    def __init__(self, hover: tuple | None, selected: tuple | None, edge: str = "", ground: str = PANE,
        x: int = 0,
    ):
        """edge: on a row that begins with the edge, what is there: GRIP, two spaces beside it, or one.
        ground: the background where nothing says otherwise. x: the column it starts in."""
        self.hover, self.selected, self.edge, self.ground = hover, selected, edge, ground
        self.out, self.x, self.hits = [], x, []

    def put(self, segs: list[Seg], columns: int, back: str | None = None, target: tuple | None = None):
        back = back or self.ground
        is_hot = target and target[0] not in PLACES and target == self.hover \
            or target and target == self.selected
        back = mix(back, WHITE, 0.13) if is_hot else back
        segs = fitted(segs, columns)
        for seg in [*segs, Seg(" " * (columns - cells(segs)))]:
            if not seg.text:
                continue
            if self.edge and self.x < EDGE:
                seg = self.on_edge(seg, back)
                if not seg.text:
                    continue
            colour, own = seg.colour or back, seg.back
            if seg.target and seg.target == self.hover:
                colour, own = (colour, mix(own, WHITE, 0.45)) if own else (WHITE, own)
            self.out.append(sgr(colour, seg.is_bold, own or back) + seg.text)
            size = width(seg.text)
            if hit := seg.target or target:
                self.hits.append((self.x, self.x + size, hit))
            self.x += size
        return self

    def on_edge(self, seg: Seg, back: str) -> Seg:
        """Draws the start of seg that is on the edge, and returns the rest. Its first cell is always
        one of the Tray's own blanks."""
        start = head(seg.text, EDGE - self.x)
        is_hot, is_grip = self.hover == ("small",), self.edge != " "
        for c in start:
            shade = back if self.x and not is_hot else mix(PANE, BLUE, (
                0.62 if is_grip else 0.42) if is_hot else 0.5 if is_grip else 0.14)
            colour = seg.colour or back
            if self.x == 0:
                c, colour = self.edge[0], WHITE
            self.out.append(sgr(colour, seg.is_bold, shade) + c)
            self.hits.append((self.x, self.x + 1, ("small",)))
            self.x += 1
        return seg._replace(text=seg.text[len(start):])

    def line(self, line: Line, columns: int) -> "Painter":
        self.put([line.label] if line.label else [], line.indent)
        return self.put(line.segs, columns - line.indent, line.back, line.target)


@functools.lru_cache(16)
def block_rows(text: str, columns: int, colour: str, start: int, ground: str = PANE) -> list[Line]:
    return [Line([Seg("│ ", colour), Seg(row)], back=code_of(ground), indent=start)
            for row in chop(text, columns)]


def body_text(item: dict, part: str) -> str:
    """A part of an item's details; a list there is one line each."""
    value = item["body"].get(part, "")
    return value if isinstance(value, str) else "\n".join(value)
