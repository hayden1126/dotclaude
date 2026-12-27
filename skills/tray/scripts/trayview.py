"""What the Tray looks like, and what a key or click on it means. Items in, rows of coloured text
out, with what each cell of them does when clicked. Nothing here touches the terminal, the store or
tmux: an event comes back as acts, (name, arguments), which traypane.py carries out.

A row is made of segments, each with its colour (None: its row's background), whether it is bold,
the target a click on it has and a background. A target is a tuple such as ("tick", 41). On a row
with a target of its own, the segments without one share the row's."""
import functools
import re
import time
from typing import NamedTuple

from trayterm import Key, Mouse, Text, cell, safe, width

SMALL = 20       # columns below which only the count is drawn
TITLE_ROWS = 2   # rows of a title until its item is opened
WHEEL = 3        # rows a box scrolls for one step of the wheel
STILL = 0.4      # seconds after something moved in which a click where it was counts for nothing
FIELD_END = " not sent"
EDGE = 2         # columns at the left of an open Tray that minimize it, all the way down
GRIP = "›"       # halfway down it, with a brighter cell above and below
LOOKS = re.compile("[\ufe0e\ufe0f\U0001f3fb-\U0001f3ff]")

# ---- colours ----------------------------------------------------------------------------------
PANE, PAGE, WHITE = "#1D1E20", "#262729", "#FFFFFF"
TEXT, DIM, GRAY = "#DCDFE4", "#9AA2AC", "#B0BEC4"
BLUE, YELLOW, GREEN, PURPLE, RED = "#00B0FF", "#FFC900", "#3DD177", "#C678DD", "#EE3C75"
LINK, ON_CHIP, ON_FIELD = "#80D7FE", "#A9DDFF", "#E3E6EB"
FIELD, TYPING = "#4A4E56", "#F4F6F8"


@functools.cache
def mix(a: str, b: str, part: float) -> str:
    """`part` of b in a."""
    return "#" + "".join(
        f"{int(int(a[i:i + 2], 16) * (1 - part) + int(b[i:i + 2], 16) * part + 0.5):02X}"
        for i in (1, 3, 5))


CHIP, CODE = mix(PAGE, BLUE, 0.24), mix(PANE, "#000000", 0.3)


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
    is_wide: bool  # the pencil is wider than its cell


NERD = Icons("\uf096", "\uf00c", "\uf0da", "\uf0d7", "\U000f03eb", "\uf0e2", "\uf00d", "↔", "\uf0d9",
             True)
PLAIN = Icons("☐", "✓", "▸", "▾", "✎", "↶", "✕", "↔", "◂", False)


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


class Box(NamedTuple):
    """A part of the Tray with a border of its own. Without a colour it has neither border nor
    title."""
    key: str
    body: list[Line]
    colour: str | None = None
    title: str = ""
    count: int = 0
    right: str = ""


class Stop(NamedTuple):
    """Rows first to last of a box, which the arrow keys go to in one step."""
    box: str
    target: tuple
    first: int
    last: int


class Frame(NamedTuple):
    """What was on the screen until a moment ago."""
    until: float
    hits: list[list[tuple]]
    revs: dict[int, int]
    latest: int | None


# Targets that are places to be and not something to press.
PLACES = ("at", "typing")
LETTERS = set(" xucamwh")  # those that are keys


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

    def __init__(self, hover: tuple | None, selected: tuple | None, edge: str = ""):
        """edge: on a row that begins with the edge, what is there: GRIP, two spaces beside it, or one."""
        self.hover, self.selected, self.edge = hover, selected, edge
        self.out, self.x, self.hits = [], 0, []

    def put(self, segs: list[Seg], columns: int, back: str = PANE, target: tuple | None = None):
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
        self.put([], line.indent)
        return self.put(line.segs, columns - line.indent, line.back or PANE, line.target)


@functools.lru_cache(16)
def block_rows(text: str, columns: int, colour: str, start: int) -> list[Line]:
    return [Line([Seg("│ ", colour), Seg(row)], back=CODE, indent=start)
            for row in chop(text, columns)]


# ---- items ------------------------------------------------------------------------------------
def body_text(item: dict, part: str) -> str:
    """A part of an item's details; a list there is one line each."""
    value = item["body"].get(part, "")
    return value if isinstance(value, str) else "\n".join(value)


def needs_him(items: list[dict]) -> list[dict]:
    """What is his to do or answer, with what a session waits for first."""
    return sorted((i for i in items if i["state"] == "open" and i["kind"] != "note"),
                  key=lambda i: not i["waits"])


def being_checked(items: list[dict]) -> list[dict]:
    """What he ticked or answered and no session has closed yet, the latest last."""
    return sorted((i for i in items if i["state"] in ("ticked", "answered")),
                  key=lambda i: i["seq"])


class Dialog(NamedTuple):
    """What a lane has stopped on, which only its own tab can answer."""
    kind: str  # question, plan, permission
    tab: int | None  # the number the tab bar shows, where it is known

    @property
    def short(self) -> str:
        return f"tab {self.tab} {self.kind}" if self.tab is not None else self.kind

    @property
    def long(self) -> str:
        where = f"tab {self.tab}" if self.tab is not None else "its own tab"
        return f"{self.kind.capitalize()}: answer it in {where}"


class View:
    def __init__(self, settings):
        self.icons = PLAIN if settings.is_plain else NERD
        self.board: dict | None = None  # as last drawn, and so as he sees it
        self.trouble = ""   # why the store can't be read, for as long as it can't
        self.lanes = 0      # how many lanes there are, for the lead's Tray
        self.dialogs: dict[str, Dialog] = {}  # by lane, for the lead's Tray too
        self.files: dict = {}  # item -> trayfile.Seen, of each open item with a file
        self.opened: set = set()  # targets that are unfolded
        self.drafts: dict[int, str] = {}  # what he typed, before the store's word for it
        self.field: int | None = None  # the item he is typing on
        self.is_clicked = False  # whether he began with a click
        self.cut: int | None = None  # the item he was typing on when the field went away under him
        self.at = self.rev = 0  # where in his text, and the item's rev as he began
        self.missed: set[int] = set()  # items whose draft the store couldn't take
        self.acted = float("-inf")  # when a letter last came, or the store's answer to one
        self.letter_was = ""  # which one
        self.was_key = False  # whether it counted as a key
        self.is_talking = False  # what he types is for Claude, until a key that isn't a letter
        self.left: tuple | None = None  # the row that words took the selection from
        self.is_from_h = False  # whether `h` selected the row he is on, and no arrow
        self.asked: tuple | None = None  # what a key asked of the store, until it has answered
        self.entered = float("-inf")  # when Enter last did something else than sending
        self.hover = self.selected = None
        self.is_copied: tuple | None = None  # the target of the last copy
        self.message, self.command = "", None  # what the Tray says to him, until his next act
        self.offsets: dict[str, int] = {}
        self.heights: dict[str, tuple[int, int]] = {}  # rows shown and rows there are, by box
        self.stops: list[Stop] = []
        self.hits: list[list[tuple]] = []  # by row
        self.boxes: list[str | None] = []  # by row
        self.revs: dict[int, int] = {}  # each item's rev, as drawn
        self.latest: int | None = None  # the item that `u` takes back, as drawn
        self.did: list[int] = []  # what he ticked, answered or removed here and hasn't taken back
        self.frames: list[Frame] = []   # the ones before, for as long as STILL
        self.reveal: tuple | None = None  # a target to scroll to
        self.clock = time.monotonic

    # ---- what others tell it
    def say(self, text: str, command: str | None = None) -> None:
        self.message, self.command = text, command

    def said(self, item: int, text: str, command: str | None = None) -> None:
        self.answered()
        self.say(f"T{item}: {text}", command)

    def answered(self) -> tuple | None:
        """The store has answered a key, which can take it a while: what he pressed meanwhile was for
        the same item, so the guard against a doubled key starts now."""
        asked, self.asked = self.asked, None
        if asked:
            self.acted = self.clock()
        return asked

    def saved(self, do: str, number: int) -> list[tuple]:
        """The store took it. An answer he takes back is his to change, as unsent words."""
        if self.answered() in (("tick", number), ("remove", number)):
            self.selected = self.reveal = self.neighbour(number) or (
                ("checked", "") if do == "tick" else ("closed",))
        if do != "note":
            self.did = [n for n in self.did if n != number] + [number] * (do != "untick")
        if do in ("answer", "note"):
            self.drafts[number] = ""
        item = self.item(number) if do == "untick" else None
        if item and item["answer"] and not self.draft(item):
            return self.keep(number, item["answer"])
        return []

    def waited(self, seconds: float) -> None:
        """The Tray was busy for so long. What he pressed meanwhile came sooner than it seems."""
        self.acted = min(self.acted + seconds, self.clock())
        self.entered = min(self.entered + seconds, self.clock())

    def copied(self, *target) -> None:
        self.is_copied = target

    def has_items(self, board: dict | None) -> bool:
        """Whether there is anything the Tray should be wide for. What he typed and never sent
        counts, also on an item that was closed since. A lane's dialog doesn't: many come and go in a
        day, and each would move Claude's text. The strip counts them."""
        if not board:
            return False
        return bool(board["items"] or any(map(self.draft, board["closed"]))
                    or any(needs_him(lane["items"]) for lane in board["lanes"]))

    def open_files(self, board: dict | None) -> list[dict]:
        """The items whose file is on the screen."""
        return [i for i in self.all_items(board)
                if ("open", i["id"]) in self.opened and "file" in i["body"]]

    def all_items(self, board: dict | None) -> list[dict]:
        if not board:
            return []
        return [*board["items"], *(i for lane in board["lanes"] for i in lane["items"]),
                *board["closed"]]

    def item(self, number: int) -> dict | None:
        return next((i for i in self.all_items(self.board) if i["id"] == number), None)

    def draft(self, item: dict) -> str:
        return self.drafts.get(item["id"], item["draft"])

    def words(self, number: int) -> str:
        """draft, also of an item that is no longer on the board."""
        item = self.item(number)
        return self.draft(item) if item else self.drafts.get(number, "")

    # ---- an item
    def item_rows(self, item: dict, columns: int, indent: int = 0) -> list[Line]:
        number, is_note = item["id"], item["kind"] == "note"
        target, colour = ("open", number), GRAY if is_note else YELLOW
        is_open, is_quiet = target in self.opened, not (is_note or item["waits"])
        start = indent + (2 if is_note else 4)
        right = self.copy_chip(item)
        room = columns - start - (cells(right) + 1 if right else 0)
        title = wrap(item["title"], room)
        if len(title) > TITLE_ROWS and not is_open:
            title = [*title[:TITLE_ROWS - 1],
                     head(title[TITLE_ROWS - 1], room - 1).rstrip() + "…"]
        out = []
        for n, text in enumerate(title):
            tick = [] if is_note else [
                Seg("  ") if n else Seg(f"{self.icons.box} ", colour, True, ("tick", number))]
            fold = "  " if n else (self.icons.open if is_open else self.icons.shut) + " "
            segs = [Seg(" " * indent), *tick, Seg(fold, DIM),
                    Seg(text, DIM if is_quiet else TEXT, not is_quiet)]
            out.append(Line(spread(segs, [] if n else right, columns), target,
                            mix(PANE, colour, 0.24) if item["new"] else None))
        if is_open:
            out += self.details(item, columns, start, colour)
        if is_open or self.field == number or self.draft(item):
            out += self.typing_rows(item, columns, start)
        if is_open:
            out.append(Line(spread(
                [Seg(" " * start + f"T{number} · from {clean(self.author(item))}", DIM)],
                [chip(self.icons.remove, "remove", number)], columns)))
        return out

    def author(self, item: dict) -> str:
        lane = item["author"].split("/", 1)[-1]
        return "lead" if lane == "main" else lane

    def copy_chip(self, item: dict) -> list[Seg]:
        target = ("copy", item["id"])
        if not (body_text(item, "copy") or body_text(item, "file")):
            return []
        return [chip("copied", *target, colour=GREEN) if self.is_copied == target
                else chip("copy", *target)]

    def details(self, item: dict, columns: int, start: int, colour: str) -> list[Line]:
        room, pad = columns - start, " " * start
        out, block = [], body_text(item, "copy")
        if text := body_text(item, "text"):
            out += [Line([Seg(pad + row, DIM)]) for row in wrap(text, room)]
        if "file" in item["body"]:
            seen = self.files.get(item["id"])
            label = seen.label if seen else body_text(item, "file")
            out += [Line([Seg(pad), Seg(row, LINK)]) for row in chop(label, room)]
            if seen and seen.why and not block:
                out += [Line([Seg(pad + row, DIM)]) for row in wrap(f"({seen.why})", room)]
            block = block or (seen.text if seen else "")
        if block:
            out += block_rows(block, room - 2, colour, start)
        return out

    # ---- what he types
    def typing_rows(self, item: dict, columns: int, start: int) -> list[Line]:
        number, draft = item["id"], self.draft(item)
        room = columns - start
        if self.field == number:
            before = tail(in_a_row(draft[:self.at]), room - 2)
            under = in_a_row(draft[self.at:self.at + 1]) or " "
            after = head(in_a_row(draft[self.at + 1:]), room - 1 - width(before) - width(under))
            segs = [Seg(" " + before, PANE, True, back=TYPING), Seg(under, WHITE, True, back=BLUE),
                    Seg(after, PANE, True, back=TYPING)]
            fill = Seg(" " * (room - cells(segs)), back=TYPING)
            here = ("typing", number)
            return [Line([*segs, fill], here, indent=start),
                    Line([Seg(" " * start + "Enter sends · Esc keeps it for later", DIM)])]
        target = ("type", number)
        if not draft:
            hint = "Answer" if item["kind"] == "waiting" else "Write the session a note"
            text = cut(f"{self.icons.pencil} {hint}", room)
            field = [Seg(text + " " * (room - width(text)), ON_FIELD, target=target, back=FIELD)]
            return [Line([*self.before_pencil(start, target), *field], target)]
        clear = chip("clear", "clear", number)
        room -= width(FIELD_END) + cells([clear])
        draft = in_a_row(draft)
        text = f"{self.icons.pencil} " + (
            draft if width(draft) <= room - 2 else "…" + tail(draft, room - 3))
        return [Line([*self.before_pencil(start, target),
                      Seg(text + " " * (room - width(text)), WHITE, True, target, FIELD),
                      Seg(FIELD_END, YELLOW, False, target, FIELD), clear], target)]

    def before_pencil(self, columns: int, target: tuple) -> list[Seg]:
        """The pencil is a third wider than its cell and runs out of it on the right. Starting the
        field three eighths into the cell before it puts the pencil in the middle again."""
        if not self.icons.is_wide:
            return [Seg(" " * columns)]
        return [Seg(" " * (columns - 1)), Seg("▍", None, target=target, back=FIELD)]

    def unsent_rows(self, item: dict, columns: int, indent: int) -> list[Line]:
        """What he typed on an item that is folded away by now."""
        if not (draft := in_a_row(self.draft(item))):
            return []
        number = item["id"]
        return [Line(spread([Seg(" " * indent + "not sent: ", YELLOW), Seg(draft, TEXT)],
                            [chip("copy", "copy draft", number), chip("clear", "clear", number)],
                            columns), ("at", number))]

    # ---- the boxes
    def for_him(self, items: list[dict], columns: int, indent: int = 0) -> list[Line]:
        out = []
        for item in needs_him(items):
            if out and not indent:
                out.append(Line([]))
            out += self.item_rows(item, columns, indent)
        return out

    def checked_rows(self, items: list[dict], lane: str, columns: int, indent: int = 0):
        done, target = being_checked(items), ("checked", lane)
        if not done:
            return []
        is_open, pad = target in self.opened, " " * indent
        undo = lambda item: chip(self.icons.undo, "undo", item["id"])
        unsent = [] if is_open else self.unsent_mark(done)
        out = [Line(spread([Seg(f"{pad}{self.fold(is_open)} ", DIM),
                            Seg(f"{len(done)} done, the session is checking", DIM), *unsent],
                           [] if is_open else [undo(done[-1])], columns), target)]
        for item in done if is_open else ():
            answer = f" · {in_a_row(item['answer'])}" if item["answer"] else ""
            out.append(Line(spread([Seg(f"{pad}  {self.icons.done} ", GREEN),
                                    Seg(clean(item["title"]), DIM), Seg(answer, GREEN)],
                                   [undo(item)], columns), ("at", item["id"])))
            out += self.unsent_rows(item, columns, indent + 4)
        return out

    def closed_rows(self, items: list[dict], columns: int) -> list[Line]:
        if not items:
            return []
        is_open = ("closed",) in self.opened
        unsent = [] if is_open else self.unsent_mark(items)
        out = [Line([Seg(f"{self.fold(is_open)} {len(items)} recently closed", DIM), *unsent],
                    ("closed",))]
        for item in items if is_open else ():
            lane = item["scope"].split("/", 1)[-1]  # the lead sees those of its lanes too
            whose = f"{lane}: " if self.board["lane"] == "lead" and lane != "main" else ""
            out.append(Line(spread([Seg(f"  {clean(whose + item['title'])}", DIM)],
                                   [Seg(clean(item["reason"] or "") + " ", DIM),
                                    chip(self.icons.undo, "undo", item["id"])], columns),
                            ("at", item["id"])))
            out += self.unsent_rows(item, columns, 2)
        return out

    def fold(self, is_open: bool) -> str:
        return self.icons.open if is_open else self.icons.shut

    def unsent_mark(self, items: list[dict]) -> list[Seg]:
        count = sum(bool(self.draft(i)) for i in items)
        return [Seg(f" · {count} not sent", YELLOW)] if count else []

    def lane_rows(self, lanes: list[dict], columns: int) -> list[Line]:
        stopped = self.dialogs.keys() - {lane["lane"] for lane in lanes}
        lanes = sorted([*lanes, *({"lane": name, "items": []} for name in stopped)],
                       key=lambda lane: lane["lane"])
        shown = [lane for lane in lanes if needs_him(lane["items"]) or lane["lane"] in self.dialogs
                 or ("lane", lane["lane"]) in self.opened]
        if not shown:
            return []
        size = min(18, max(12, *(width(lane["lane"]) + 2 for lane in shown)))
        out = []
        for lane in shown:
            target, need = ("lane", lane["lane"]), needs_him(lane["items"])
            is_open, dialog = target in self.opened, self.dialogs.get(lane["lane"])
            name = cut(clean(lane["lane"]), size - 2)
            first = Seg("") if is_open else Seg(dialog.short, YELLOW) if dialog \
                else Seg(clean(need[0]["title"]), DIM) if need else Seg("")
            out.append(Line(spread(
                [Seg(f"{self.fold(is_open)} ", DIM), Seg(name + " " * (size - width(name)), WHITE, True),
                 first], [Seg(f" {len(need) + bool(dialog)} ", PAGE, True, back=YELLOW)], columns), target))
            if is_open and dialog:
                out.append(Line([Seg("    "), Seg(dialog.long, YELLOW)]))
            if is_open:
                out += [*self.for_him(lane["items"], columns, 2),
                        *self.checked_rows(lane["items"], lane["lane"], columns, 2), Line([])]
        if (more := self.lanes - len(shown)) > 0:
            out.append(Line([Seg(f"  {more} more".ljust(size + 2), DIM), Seg("nothing for you", DIM)]))
        return out

    def content(self, board: dict, columns: int) -> list[Box]:
        items, out = board["items"], []
        need, checked = self.for_him(items, columns), self.checked_rows(items, "", columns)
        if need or checked:
            gap = [Line([])] if need and checked else []
            out.append(Box("him", [*need, *gap, *checked], YELLOW, "For you", len(needs_him(items))))
        notes = []
        for item in items:
            if item["kind"] == "note":
                notes += [*([Line([])] if notes else []), *self.item_rows(item, columns)]
        if notes:
            out.append(Box("notes", notes, GRAY, "Keep at hand"))
        if lanes := self.lane_rows(board["lanes"], columns):
            count = len(self.dialogs.keys()
                        | {lane["lane"] for lane in board["lanes"] if needs_him(lane["items"])})
            out.append(Box("lanes", lanes, PURPLE, "Lanes", right=f"{count} need you"))
        if closed := self.closed_rows(board["closed"], columns):
            out.append(Box("closed", closed))
        return out

    def bands(self, board: dict | None, columns: int) -> list[Line]:
        """What the Tray itself has to say, right under its title."""
        out = []
        stopped = board["stopped"] if board else "no"
        for text, colour in (
                (self.trouble, RED),
                ({"esc": "The session has stopped. Send it a message, and it hears what you do here.",
                  "error": "The session stopped on an error. What it waits for wakes it, and so does "
                           "a message."}.get(stopped, ""), RED),
                (self.message, YELLOW)):
            if text:
                back = mix(PANE, colour, 0.3)
                out += [Line([Seg(" ! " if n == 0 else "   ", colour, True), Seg(row, WHITE)],
                             back=back) for n, row in enumerate(wrap(text, columns - 4))]
        if self.command:
            out += block_rows(self.command, columns - 6, YELLOW, 3)
            target = ("command",)
            is_done = self.is_copied == target
            out.append(Line(spread([], [
                chip("copied" if is_done else "copy the command", *target,
                     colour=GREEN if is_done else ON_CHIP), Seg("  ")], columns)))
        return out

    # ---- the whole of it
    def rows(self, board: dict | None, columns: int, lines: int) -> list[str]:
        is_news, self.board = board is not self.board, board
        self.stops, self.boxes = [], []
        last = Frame(self.clock(), self.hits, self.revs, self.latest)
        self.hits, self.revs = [], {i["id"]: i["rev"] for i in self.all_items(board)}
        if is_news:  # one that is open again has nothing left to take back
            self.did = [n for n in self.did if not (item := self.item(n)) or item["state"] != "open"]
        done = [n for n in self.did if self.item(n)] or [i["id"] for i in being_checked(self.all_items(board))]
        self.latest = done[-1] if done else None
        if board:
            self.forget(board, is_news)
        rows = self.small(columns, lines) if columns < SMALL else self.full(board, columns, lines)
        self.frames = [f for f in self.frames if last.until - f.until < STILL]
        if (self.hits, self.revs, self.latest) != last[1:]:
            self.frames.append(last)
        return rows

    def small(self, columns: int, lines: int) -> list[str]:
        board = self.board or {"items": [], "lanes": []}
        count = sum(len(needs_him(items)) for items in
                    (board["items"], *(lane["items"] for lane in board["lanes"]))) + len(self.dialogs)
        text = str(count) if count < 100 else "99+"
        self.selected = None  # nothing to see of it here, so no key may reach it
        self.cut_off()
        out = []
        for n in range(lines):
            seg = Seg(f" {self.icons.left}", DIM, True) if n == 0 else \
                Seg(text.center(columns), PAGE, True, back=YELLOW) if n == 1 and count else Seg("")
            self.add(out, self.painter().put([seg], columns, target=("small",)))
        return out

    def painter(self) -> Painter:
        return Painter(self.hover, self.selected)

    def edged(self, y: int, lines: int) -> Painter:
        """For row y of an open Tray, which begins with the edge."""
        away = abs(y - lines // 2)
        return Painter(self.hover, self.selected, GRIP if away == 0 else "  " if away == 1 else " ")

    def add(self, out: list[str], row: Painter, box: str | None = None) -> None:
        out.append("".join(row.out))
        self.hits.append(row.hits)
        self.boxes.append(box)

    def full(self, board: dict | None, columns: int, lines: int) -> list[str]:
        out, inner = [], columns - 6
        name = clean(board["lane"]) if board else ""
        self.add(out, self.edged(len(out), lines).put(spread(
            [Seg(f" Tray · {name}" if name else " Tray", WHITE, True)],
            [Seg(f" {self.icons.wider} ", DIM, True, ("width",))],
            columns), columns))
        for band in self.bands(board, columns):
            self.add(out, self.edged(len(out), lines).line(band, columns))
        boxes = self.content(board, inner) if board else []
        if board and not boxes:
            boxes = [Box("none", [Line([Seg("Nothing for you right now.", DIM)])])]
        room = lines - len(out) - 1
        rims = [3 if box.colour else 1 for box in boxes]
        while boxes and sum(rims) + len(boxes) > room:  # each has a row at least, or isn't there
            boxes.pop()
            rims.pop()
        sizes = self.share([len(box.body) for box in boxes], room - sum(rims))
        self.heights = {}
        for box, size in zip(boxes, sizes):
            self.heights[box.key] = size, len(box.body)
            self.find_stops(box)
        self.scroll()
        if not self.stop_of(("typing", self.field)):
            self.cut_off()
        if self.selected and not self.is_shown(self.selected):
            self.selected = None
        for box, size in zip(boxes, sizes):
            self.box(out, box, size, columns, lines)
        while len(out) < lines - 1:
            self.add(out, self.edged(len(out), lines).put([], columns))
        for rest in (out, self.hits, self.boxes):
            del rest[max(0, lines - 1):]
        if lines > 0:
            self.add(out, self.edged(len(out), lines).put([Seg(" " + self.hints(columns - 2), DIM)], columns))
        return out

    @staticmethod
    def share(sizes: list[int], room: int) -> list[int]:
        """The rows each box gets: the longest gives way first."""
        most = max(room, 0)
        while most and sum(min(size, most) for size in sizes) > room:
            most -= 1
        out = [min(size, most) for size in sizes]
        for n, size in enumerate(sizes):  # the few rows that are left
            if size > most and sum(out) < room:
                out[n] += 1
        return out

    def find_stops(self, box: Box) -> None:
        """Rows in a row with the same target are one stop, and rows with none belong to it too."""
        stops: list[list] = []
        for n, line in enumerate(box.body):
            if line.target and not (stops and stops[-1][0] == line.target):
                stops.append([line.target, n, n])
            elif stops and line.segs:
                stops[-1][2] = n
        self.stops += [Stop(box.key, *stop) for stop in stops]

    def scroll(self) -> None:
        for key, (size, there) in self.heights.items():
            self.offsets[key] = max(0, min(there - size, self.offsets.get(key, 0)))
        stop = self.stop_of(self.reveal)
        self.reveal = None
        if stop:
            size, _ = self.heights[stop.box]
            offset = self.offsets[stop.box]
            last = min(stop.last, stop.first + size - 1)
            self.offsets[stop.box] = min(stop.first, max(offset, last - size + 1))

    def is_shown(self, target: tuple) -> bool:
        """Whether any row of it is on the screen."""
        if not (stop := self.stop_of(target)):
            return False
        offset = self.offsets[stop.box]
        return stop.first < offset + self.heights[stop.box][0] and stop.last >= offset

    def stop_of(self, target: tuple | None) -> Stop | None:
        return next((s for s in self.stops if s.target == target), None) if target else None

    def box(self, out: list[str], box: Box, size: int, columns: int, lines: int) -> None:
        colour, there, offset = box.colour, len(box.body), self.offsets[box.key]
        hidden = there - size
        self.add(out, self.edged(len(out), lines).put([], columns))
        if colour:
            more = f"↓{hidden - offset} more " if offset < hidden else f"↑{offset} more "
            right = [Seg(f"{more}", DIM)] * bool(hidden) + [Seg(f"{box.right} ", colour)] * bool(box.right)
            left = [Seg("╭─ ", colour), Seg(box.title, colour, True)]
            if box.count:
                left += [Seg(" "), Seg(f" {box.count} ", PAGE, True, back=colour)]
            left.append(Seg(" ", colour))
            line = "─" * (columns - 4 - cells(left) - cells(right)) + (" " if right else "─")
            self.add(out, self.edged(len(out), lines).put([], 1).put([*left, Seg(line, colour), *right,
                                                         Seg("╮", colour)], columns - 2).put([], 1),
                     box.key)
        for n in range(size):
            row = self.edged(len(out), lines).put([], 1)
            row.put([Seg("│ ", colour)] if colour else [], 2)
            row.line(box.body[offset + n], columns - 6)
            is_thumb = hidden and offset * size // there <= n < -(-(offset + size) * size // there)
            edge = "┃" if is_thumb else "│"
            row.put([Seg(" "), Seg(edge, colour)] if colour else [], 2).put([], 1)
            self.add(out, row, box.key)
        if colour:
            self.add(out, self.edged(len(out), lines).put([], 1).put(
                [Seg("╰" + "─" * (columns - 4) + "╯", colour)], columns - 2).put([], 1), box.key)

    def hints(self, columns: int) -> str:
        """The keys that do something where he is."""
        kind, *rest = self.selected or ("",)  # no key acts on what is only under the pointer
        if self.cut is not None:
            parts = ["your words are kept", "Esc stop writing"]
        elif self.field is not None:
            parts = ["Enter send", "Esc keep for later"]
        elif self.is_talking:
            parts = ["This isn't Claude's pane", "Esc goes there"]
        elif kind in ("open", "tick", "copy", "type", "remove") and (item := self.item(rest[0])):
            parts = ["Enter open", *(["space tick"] if item["kind"] != "note" else []),
                     *(["c copy"] if self.copy_chip(item) else []), "a write", "x remove"]
        elif kind in ("checked", "closed", "lane"):
            parts = ["Enter open or close", "Tab next box"]
        elif kind in ("at", "undo"):
            parts = ["u undo", "Tab next box"]
        else:
            parts = ["↑↓ move", "Tab box", "w width"]
        text = " · ".join(parts)
        return text if width(text) <= columns else cut(text.replace("x remove", "x"), columns)

    # ---- what he does
    def on(self, event) -> list[tuple]:
        match event:
            case Mouse("move", x, y):
                self.hover, self.selected = self.hit(self.hits, x, y), None
            case Mouse("press", x, y):
                return self.press(self.hit(self.hits, x, y), x, y)
            case Mouse(("wheel up" | "wheel down") as way, _, y):
                self.wheel(y, WHEEL if way == "wheel down" else -WHEEL)
            case Key("blur"):
                self.hover = self.cut = None
                self.is_talking = False
            case Key("focus"):
                self.cut = None  # the item was closed while he was elsewhere, so nothing goes on here
            case Key(name) if self.typing_on() is not None:
                return self.field_key(name)
            case Text(text) if self.typing_on() is not None:
                return self.typed(text)
            case Key(name):
                return self.key(name)
            case Text(text, is_paste):
                is_word = is_paste or bool(set(text) - LETTERS)
                acts = self.letter(text) if not is_word or not is_paste and text[0] == "a" else []
                if is_word and self.field is None:
                    self.talk()
                return acts
        return []

    @staticmethod
    def hit(hits: list[list[tuple]], x: int, y: int) -> tuple | None:
        row = hits[y] if 0 <= y < len(hits) else ()
        return next((target for first, end, target in row if first <= x < end), None)

    def press(self, target: tuple | None, x: int, y: int) -> list[tuple]:
        """A click. What moved under his pointer a moment ago isn't what he aimed at, and neither
        is what the first click of a double click brought there."""
        self.cut, self.is_talking = None, False
        for frame in self.recent():
            if self.hit(frame.hits, x, y) != target:
                return []
        if self.has_new_words(target):
            return []
        self.selected = None
        if self.field is not None and target != ("typing", self.field):
            self.field = None
        if not target or target[0] in PLACES:
            return []
        acts = self.act(target)
        self.is_clicked = target[0] == "type"
        # Whatever he types next is for Claude, unless he is about to go on here.
        is_here = target[0] in ("open", "type", "checked", "closed", "lane")
        return acts if is_here else [*acts, ("leave",)]

    def recent(self) -> list[Frame]:
        return [f for f in self.frames if self.clock() - f.until < STILL]

    def has_new_words(self, target: tuple | None) -> bool:
        """Whether its item came or changed too short a while ago for him to have read it."""
        number = target[-1] if target else None
        return any(f.revs.get(number) != self.revs.get(number) for f in self.recent())

    def wheel(self, y: int, rows: int) -> None:
        if 0 <= y < len(self.boxes) and (key := self.boxes[y]):
            self.offsets[key] = self.offsets.get(key, 0) + rows  # scroll() keeps it in range

    def act(self, target: tuple) -> list[tuple]:
        command, self.is_copied = self.command, None
        self.say("")
        kind, *rest = target
        match kind:
            case "small" | "width":
                return [(kind,)]
            case "command":
                self.say("Paste it into a terminal tab on your computer.", command)
                return [("text", command, target)]
            case "open" | "checked" | "closed" | "lane":
                self.opened ^= {target}
                item = self.item(rest[0]) if kind == "open" else None
                if item and item["new"] and target in self.opened:
                    return [("opened", item["id"], item["rev"])]
                return []
        if not (item := self.item(rest[0])):
            return []
        number, rev = item["id"], item["rev"]
        match kind:
            case "tick":
                self.opened.discard(("open", number))
                return [("item", "tick", number, rev)]
            case "remove":
                self.opened.discard(("open", number))
                return [("item", "remove", number, rev)]
            case "undo":
                return [("item", "untick", number, rev)]
            case "copy":
                return [("copy", number)]
            case "copy draft":
                return [("text", self.draft(item), target)]
            case "clear":
                return self.keep(number, "")
            case "type":
                self.opened.add(("open", number))
                self.field, self.at, self.rev = number, len(self.draft(item)), rev
                self.drafts[number] = self.draft(item)  # also if the item goes before he types
                self.is_clicked = False
                self.selected, self.reveal = None, ("typing", number)
                if item["new"]:
                    return [("opened", number, rev)]
        return []

    def unsaved(self) -> dict[int, str]:
        """What he typed that the store couldn't take, as when it was locked. Not all that differs from
        the store: he may have gone on with the same text in a different Tray."""
        return {n: self.drafts[n] for n in sorted(self.missed) if n in self.drafts}

    def keep(self, item: int, text: str) -> list[tuple]:
        self.reveal = ("typing", item)
        self.drafts[item] = text
        return [("draft", item, text)]

    # ---- the field
    def typing_on(self) -> int | None:
        return self.cut if self.field is None else self.field

    def cut_off(self) -> None:
        """The field goes away, and not by his doing. He may not see that at once: until he ends it,
        what he types is still part of his text, and no key."""
        if self.field is not None:
            self.cut, self.field = self.field, None

    def forget(self, board: dict, is_news: bool) -> None:
        """The store's word counts again for what he typed, unless it couldn't take that or hasn't been
        read since. The item he is typing on may have gone meanwhile."""
        there = {i["id"]: i["draft"] for i in self.all_items(board)}
        kept, number = {}, self.typing_on()
        for n, text in self.drafts.items():
            if n not in there:
                if n == number:
                    kept[n] = text
            elif n in self.missed or not is_news:
                kept[n] = text
            elif n == number:
                kept[n] = there[n]
                if there[n] != text:  # he went on with it in a different Tray
                    self.at = len(there[n])
        self.drafts, self.missed = kept, self.missed & kept.keys()
        if self.field is None:
            return
        item = self.item(self.field)
        if item is None or item["state"] != "open":
            self.said(self.field, "it is gone" if item is None else "it was closed while you wrote."
                      + (" Your words are kept with it, not sent." if self.draft(item) else ""))
            self.cut_off()

    def field_key(self, name: str) -> list[tuple]:
        number = self.typing_on()
        text = self.words(number)
        match name:
            case "enter" if self.cut is None:
                return self.send(self.item(number), text.strip())
            case "esc" | "ctrl-c" | "enter":
                self.selected = None if self.is_clicked or self.cut is not None \
                    else ("open", number)
                self.field = self.cut = None
            case "backspace" if self.at:
                self.at -= 1
                return self.keep(number, text[:self.at] + text[self.at + 1:])
            case "delete":
                return self.keep(number, text[:self.at] + text[self.at + 1:])
            case "left":
                self.at = max(0, self.at - 1)
            case "right":
                self.at = min(len(text), self.at + 1)
            case "home":
                self.at = 0
            case "end":
                self.at = len(text)
        return []

    def typed(self, new: str) -> list[tuple]:
        number = self.typing_on()
        text = self.words(number)
        text = text[:self.at] + new + text[self.at:]
        self.at += len(new)
        return self.keep(number, text)

    def send(self, item: dict, text: str) -> list[tuple]:
        is_new = self.rev != item["rev"]
        if is_new or self.clock() - self.entered < STILL:  # held, or pressed twice
            self.rev, self.entered = item["rev"], self.clock()
            if is_new:
                self.said(item["id"], "changed while you wrote. Look at it again. Enter sends your "
                                      "words as they are.")
            return []
        self.field, self.message = None, ""
        # Begun with a click, it ends as one does. No row is selected then, so that no letter of what
        # he writes to Claude acts on it.
        self.selected = None if self.is_clicked else ("open", item["id"])
        leave = [("leave",)] if self.is_clicked else []
        if not text:
            return [*self.keep(item["id"], ""), *leave]
        is_answer = item["kind"] == "waiting"
        if is_answer:
            self.opened.discard(("open", item["id"]))
        return [("item", "answer" if is_answer else "note", item["id"], item["rev"], text), *leave]

    # ---- keys
    def key(self, name: str) -> list[tuple]:
        if name in ("up", "down", "tab", "back tab", "enter", "esc"):
            self.is_talking = False
        match name:
            case "up" | "down":
                self.letter_was, self.is_from_h = "", False  # he has chosen what the next letter is for
                self.move(1 if name == "down" else -1)
            case "tab" | "back tab":
                self.letter_was, self.is_from_h = "", False
                self.next_box(1 if name == "tab" else -1)
            case "enter" if self.selected:
                self.entered = self.clock()
                item = self.item(self.selected[1]) if self.selected[0] == "type" else None
                return self.begin(item, "") if item else self.act(self.selected)
            case ("left" | "right") if self.selected and self.selected[0] in (
                    "open", "checked", "closed", "lane"):
                if (self.selected in self.opened) == (name == "left"):
                    return self.act(self.selected)
            case "esc":
                if not self.selected:
                    return [("leave",)]
                self.selected = None
        return []

    def talk(self) -> None:
        """What he types is for Claude, so the row he is on is given up."""
        self.is_talking = True
        self.letter_was, self.was_key, self.acted = "words", False, self.clock()
        if self.selected:
            self.selected, self.left = None, self.selected

    def letter(self, text: str) -> list[tuple]:
        """The letters that change something need a row to be selected: he may be typing to Claude
        with the focus still here. For the same reason a letter silences those that come within STILL
        of it: they are words. The same one again after one that counted is a key held down or pressed
        twice, which counts too where it changes no item. `m` and `w` go together, to find a size.
        After one that is no key here, or a paste, no letter is one, whatever the pace."""
        kind, *rest = self.selected or ("",)
        item = self.item(rest[0]) if kind in ("open", "type") else None
        was, self.letter_was = self.letter_was, text
        is_again = text == was and text in "hc" or {text, was} <= {"m", "w"} \
            or text[0] == "a" and was in (" ", "x")  # on to the next item
        is_word = was and self.clock() - self.acted < STILL and not (is_again and self.was_key)
        self.was_key = not (is_word or self.is_talking)
        self.acted = self.clock()
        if self.is_talking:
            pass
        elif text[0] == "a" and kind:
            if item and not is_word:
                return self.begin(item, text[1:])
            self.talk()  # so that the words he goes on with are no keys here, and Enter sends none
            if not item:
                self.say("There is nothing to write on in that row. Select an open item first.")
        elif is_word:
            pass
        elif text in ("m", "w"):
            return self.act(("small" if text == "m" else "width",))
        elif text == "h" and self.board and self.board["closed"]:
            self.reveal = self.selected = ("closed",)
            self.is_from_h = True
            return self.act(("closed",))
        elif self.has_new_words(self.selected):
            pass
        elif text == "u" and kind and not self.is_from_h:
            return self.undo_last(rest[0] if kind == "at" else None)
        elif text == "c" and item and self.copy_chip(item):
            return self.act(("copy", item["id"]))
        elif item and (text == "x" or text == " " and item["kind"] != "note"):
            return self.ask("remove" if text == "x" else "tick", item["id"])
        return []

    def begin(self, item: dict, words: str) -> list[tuple]:
        """A key opens the field, with his first words if they came along. If the item changed too
        short a while ago for him to have read it, Enter says so first."""
        number = item["id"]
        seen = next((f.revs[number] for f in self.recent() if number in f.revs), item["rev"])
        acts = self.act(("type", number))
        self.rev = seen
        return [*acts, *self.typed(words)] if words else acts

    def ask(self, do: str, number: int) -> list[tuple]:
        """A key changes an item. The selection moves on once the store has taken it, so that a second
        try after a refusal is for the same item."""
        acts = self.act((do, number))
        self.asked = do, number
        return acts

    def undo_last(self, number: int | None) -> list[tuple]:
        """The one he is on, or else the last one he did something with here, and then the one before.
        With none of those left it is the last that is ticked or answered. Not if a different one was
        that a moment ago: he means that one."""
        if number is None:
            number = self.latest
            if number is None or any(f.latest != number for f in self.recent()):
                return []
        return self.ask("undo", number)

    def neighbour(self, number: int) -> tuple | None:
        """The stop after an item that is about to fold away, or else the one before."""
        rest = [s.target for s in self.stops if s.target[-1] != number or s.target[0] == "lane"]
        here = next((n for n, s in enumerate(self.stops) if s.target == ("open", number)), 0)
        return rest[min(here, len(rest) - 1)] if rest else None

    def move(self, way: int) -> None:
        """To the next stop, unless the one he is on goes on outside its box: then that scrolls. Back
        to the row that words took the selection from, first."""
        left, self.left = self.left, None
        if not self.selected and self.stop_of(left):
            self.selected = self.reveal = left
            return
        stop = self.stop_of(self.selected)
        if stop is None:
            if self.stops:
                self.selected = self.reveal = self.stops[0 if way > 0 else -1].target
            return
        size, _ = self.heights[stop.box]
        offset = self.offsets[stop.box]
        if stop.last >= offset + size if way > 0 else stop.first < offset:
            self.offsets[stop.box] = offset + way * max(1, size - 1)
            return
        n = self.stops.index(stop) + way
        if 0 <= n < len(self.stops):
            self.selected = self.reveal = self.stops[n].target

    def next_box(self, way: int) -> None:
        firsts = {}
        for stop in self.stops:
            firsts.setdefault(stop.box, stop.target)
        if not firsts:
            return
        boxes, stop = list(firsts), self.stop_of(self.selected)
        n = (boxes.index(stop.box) + way) % len(boxes) if stop else 0
        self.selected = self.reveal = firsts[boxes[n]]
