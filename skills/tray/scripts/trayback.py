"""The picture behind the window: the tab as it was a moment ago (traypopup.BEHIND), dimmed, with the tab
bar above it as it is. tmux's popup hides what is under it, and only one as big as the tab hears a click beside
the window, so the window has to draw this itself.

The text of a pane is whatever a program wrote there. Only its characters and colours are taken, through
safe(), and everything is written out again from those."""
import re
import unicodedata
from typing import NamedTuple

from traydraw import PAGE, TEXT, mix, sgr
from trayterm import cell, safe

DARK = 0.5   # how much of the picture's light is gone
BORDER = "#3A3C40"
# A style, or any other sequence, such as the ones around a link, or a character.
CODES = re.compile(r"(\x1b\[[0-9;:]*m)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[ -/]*[0-~]|(.)",
                   re.DOTALL)
STYLE = re.compile(r"#\[([^\]]*)\]|(##)|(.)", re.DOTALL)
BASIC = ("#000000", "#CD3131", "#0DBC79", "#E5E510", "#2472C8", "#BC3FBC", "#11A8CD", "#E5E5E5",
         "#666666", "#F14C4C", "#23D18B", "#F5F543", "#3B8EEA", "#D670D6", "#29B8DB", "#FFFFFF")


class Pen(NamedTuple):
    colour: str = TEXT
    back: str = PAGE
    is_bold: bool = False
    is_dim: bool = False
    is_reverse: bool = False


Cell = tuple[str, Pen]  # "" is the second half of a wide character


def colour_of(n: int) -> str:
    """One of the 256."""
    if n < 16:
        return BASIC[max(0, n)]
    if n >= 232:
        return "#" + f"{min(n, 255) * 10 - 2312:02X}" * 3
    n -= 16
    return "#" + "".join(f"{55 + part * 40 if part else 0:02X}" for part in (n // 36, n // 6 % 6, n % 6))


def styled(pen: Pen, codes: str) -> Pen:
    """The pen after one SGR sequence."""
    todo = [int(code or 0) for code in re.split("[;:]", codes)]
    while todo:
        match todo:
            case [38 | 48 as which, 2, red, green, blue, *todo]:
                colour = "#" + "".join(f"{min(255, part):02X}" for part in (red, green, blue))
                pen = pen._replace(**{"colour" if which == 38 else "back": colour})
            case [38 | 48 as which, 5, n, *todo]:
                pen = pen._replace(**{"colour" if which == 38 else "back": colour_of(n)})
            case [n, *todo]:
                if n == 0:
                    pen = Pen()
                elif n in (1, 2, 7):
                    pen = pen._replace(**{{1: "is_bold", 2: "is_dim", 7: "is_reverse"}[n]: True})
                elif n == 22:
                    pen = pen._replace(is_bold=False, is_dim=False)
                elif n == 27:
                    pen = pen._replace(is_reverse=False)
                elif n == 39:
                    pen = pen._replace(colour=TEXT)
                elif n == 49:
                    pen = pen._replace(back=PAGE)
                elif 30 <= n <= 37 or 90 <= n <= 97:
                    pen = pen._replace(colour=BASIC[n - 30 if n < 90 else n - 82])
                elif 40 <= n <= 47 or 100 <= n <= 107:
                    pen = pen._replace(back=BASIC[n - 40 if n < 100 else n - 92])
    return pen


def put(row: list[Cell], text: str, pen: Pen) -> None:
    """An icon of a Nerd Font has a code of private use, which Python doesn't call printable. Any other such
    character leaves its cell blank, so that what follows stays where it is."""
    for c in text:
        c = c if unicodedata.category(c) == "Co" else safe(c) or " "
        if size := cell(c):
            row += [(c, pen), ("", pen)][:size]


def captured(text: str) -> list[list[Cell]]:
    """A pane's screen, as `capture-pane -e -p` prints it."""
    out, pen = [], Pen()
    for line in text.split("\n"):
        row: list[Cell] = []
        for style, c in CODES.findall(line):
            if c:
                put(row, c, pen)
            elif style:
                pen = styled(pen, style[2:-1])
        out.append(row)
    return out


def bar_row(text: str, columns: int) -> list[Cell]:
    """A row of the tab bar, from its format with the values filled in. It has the styles that
    tmux-tab-bar and claude.conf write; any other changes nothing.
    limit: what a #(command) in it prints is missing, since tmux gives that to nobody else."""
    left, right = [], []
    row, pen, base = left, Pen(back=colour_of(236)), Pen(back=colour_of(236))
    for styles, sharp, c in STYLE.findall(text):
        if not styles:
            put(row, "#" if sharp else c, pen)
        for style in re.split("[ ,]+", styles):
            name, _, value = style.partition("=")
            shade = re.fullmatch(r"colou?r([0-9]{1,3})", value)
            if name in ("fg", "bg") and shade:
                pen = pen._replace(**{"colour" if name == "fg" else "back": colour_of(int(shade[1]))})
            elif style in ("bold", "nobold", "dim", "nodim"):
                pen = pen._replace(**{"is_" + style.removeprefix("no"): not style.startswith("no")})
            elif style == "default":
                pen = base
            elif name == "align":
                row = right if value == "right" else left
    left = left[:columns]
    return [*left, *[(" ", base)] * (columns - len(left) - len(right)), *right][:columns]


class Pane(NamedTuple):
    """One on the screen: where it starts, and its rows."""
    left: int
    top: int
    columns: int
    rows: list[list[Cell]]


class Picture:
    def __init__(self, columns: int, lines: int, bar: list[list[Cell]], panes: list[Pane], is_bar_on_top: bool = True):
        """The panes count from the window's own corner, which is under the bar where that is on top."""
        self.columns, self.bar_rows = columns, len(bar) if is_bar_on_top else 0
        blank = (" ", dimmed(Pen()))
        middle = [[blank] * columns for _ in range(max(0, lines - len(bar)))]
        for pane in panes:
            for y, row in enumerate(pane.rows[:max(0, len(middle) - pane.top)], pane.top):
                for x, (c, pen) in enumerate(row[:max(0, min(pane.columns, columns - pane.left))], pane.left):
                    middle[y][x] = c, dimmed(pen)
            if 0 < pane.left <= columns:  # the line between two panes
                for row in middle[pane.top:pane.top + len(pane.rows)]:
                    row[pane.left - 1] = "│", dimmed(Pen(BORDER))
        self.rows = [*bar, *middle] if is_bar_on_top else [*middle, *bar]

    def cut(self, y: int, start: int, end: int) -> str:
        """Row y from one column to another. Half a wide character is a blank."""
        row = self.rows[y] if y < len(self.rows) else []
        cells = [*row[start:end], *[(" ", dimmed(Pen()))] * (end - start - len(row[start:end]))]
        out, was = [], None
        for n, (c, pen) in enumerate(cells):
            is_half = not c and n == 0 or c and cell(c) == 2 and n == len(cells) - 1
            if pen != was:
                out.append(sgr(pen.colour, pen.is_bold, pen.back))
                was = pen
            out.append(" " if is_half else c)
        return "".join(out)


def dimmed(pen: Pen) -> Pen:
    colour, back = (pen.back, pen.colour) if pen.is_reverse else (pen.colour, pen.back)
    colour = mix(colour, back, 0.4) if pen.is_dim else colour
    return Pen(mix(colour, "#000000", DARK), mix(back, "#000000", DARK), pen.is_bold)
