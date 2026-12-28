"""What the Tray looks like, and what a key or click on it means. Items in, rows of coloured text
out, with what each cell of them does when clicked. Nothing here touches the terminal, the store or
tmux: an event comes back as acts, (name, arguments), which traypane.py carries out.

Rows, segments and targets: traydraw.py."""
import time
from typing import NamedTuple

import trayguide
import traysteps
from traydraw import (
    FIELD, GRAY, GREEN, GRIP, LINK, NERD, ON_CHIP, ON_FIELD, PAGE, PANE, PLACES, PLAIN, PURPLE, RED,
    TEXT, TYPING, WHITE, BLUE, YELLOW, DIM, Line, Painter, Seg, block_rows, body_text, cells, chip, chop, clean,
    cut, head, in_a_row, mix, number_of, spread, tail, wrap,
)
from trayterm import Key, Mouse, Text, width

SMALL = 20       # columns below which only the count is drawn
TITLE_ROWS = 2   # rows of a title until its item is opened
WHEEL = 3        # rows a box scrolls for one step of the wheel
STILL = 0.4      # seconds after something moved in which a click where it was counts for nothing
FIELD_END = " not sent"


# ---- boxes ------------------------------------------------------------------------------------
class Box(NamedTuple):
    """A part of the Tray with a border of its own. Without a colour it has neither border nor
    title."""
    key: str
    body: list[Line]
    colour: str | None = None
    title: str = ""
    count: int = 0
    right: str = ""


def slot(number: int, act: str = "") -> int | tuple[int, str]:
    """Where words of his are kept: an item's own, or on a step those for one act of trayguide.SAYS."""
    return (number, act) if act else number


class Stop(NamedTuple):
    """Rows first to last of what scrolls together, which the arrow keys go to in one step. box: what Tab
    goes on from, which in the window is a part of that."""
    scrolled: str
    target: tuple
    first: int
    last: int
    box: str


class Frame(NamedTuple):
    """What was on the screen until a moment ago."""
    until: float
    hits: list[list[tuple]]
    revs: dict[int, int]
    latest: int | None


ROWS = ("open", "type", "at", "part", "copy", "step", "fold")  # the kinds of target that letters act on
LETTERS = set(" xucamwhdpl")  # those that are keys
STEP_LETTERS = set(" cdpl")  # and of those, what step_letter has for a step
UNDONE = ("tick", "answer", "value", "remove")  # the acts that `u` takes back


# ---- items ------------------------------------------------------------------------------------
def needs_him(items: list[dict]) -> list[dict]:
    """What is his to do or answer, with what a session waits for first."""
    return sorted((i for i in items if i["state"] == "open" and i["kind"] != "note"
                   and (i["kind"] != "guide" or traysteps.waits_on_him(i["steps"]))),
                  key=lambda i: not i["waits"])


def on_the_session(items: list[dict]) -> list[dict]:
    """The guides that wait on the session: all of it is done, or what is left is being checked."""
    return [i for i in items if i["kind"] == "guide" and i["state"] == "open"
            and not traysteps.waits_on_him(i["steps"])]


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
    ground = PANE       # what everything is drawn on
    is_window = False   # traywindow.WindowView is one

    def __init__(self, settings):
        self.icons = PLAIN if settings.is_plain else NERD
        self.board: dict | None = None  # as last drawn, and so as he sees it
        self.trouble = ""   # why the store can't be read, for as long as it can't
        self.lanes = 0      # how many lanes there are, for the lead's Tray
        self.dialogs: dict[str, Dialog] = {}  # by lane, for the lead's Tray too
        self.files: dict = {}  # item -> trayfile.Seen, of each open item with a file
        self.opened: set = set()  # targets that are unfolded, or folded for those that start open
        self.starts: dict[int, bool] = {}  # whether each guide starts open, as drawn
        self.steps: dict[int, int] = {}  # the step each guide is open at, where he chose one
        self.drafts: dict = {}  # slot -> what he typed, before the store's word for it
        self.field: int | None = None  # the item he is typing on
        self.doing = ""  # and what for: an act of trayguide.SAYS, or "" for the item's own
        self.is_clicked = False  # whether he began with a click
        self.cut: int | None = None  # the item he was typing on when the field went away under him
        self.at = self.rev = 0  # where in his text, and the item's rev as he began
        # slot -> words the store couldn't take. Only their saving, sending or refusal removes them (keep, saved and
        # the program's do_draft), so no board, field or closing may touch them.
        self.missed: dict = {}
        self.acted = float("-inf")  # when a letter last came, or the store's answer to one
        self.letter_was = ""  # which one
        self.was_key = False  # whether it counted as a key
        self.is_talking = False  # what he types is for Claude, until a key that isn't a letter
        self.parted: tuple = (None, float("-inf"))  # the part of a step he last clicked, and when
        self.at_steps: dict[int, int] = {}  # the step each guide showed, as drawn
        self.moved: dict[int, float] = {}  # when a different one took its place, and not by his doing
        self.led: int | None = None  # the guide he has just gone to a step of
        self.left: tuple | None = None  # the row that words took the selection from
        self.aimed: int | None = None  # the item or step his letters are for, as drawn
        self.turned = float("-inf")  # when a different one took its place, and not by a key of his
        self.went: int | None = None  # the item or guide he went to since he last ticked, answered or removed one
        self.pointer: tuple[int, int] | None = None  # where his pointer was when it last moved
        self.is_from_h = False  # whether `h` selected the closed ones, and no arrow. Counts while that row is selected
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
        self.led = number  # so what his letters are for changes by his own doing
        if do in UNDONE:
            self.went = None
        if self.answered() in (("tick", number), ("remove", number)):  # step_saved has its own for a step
            self.selected = self.reveal = self.neighbour(number) or (
                ("closed",) if do == "remove" else ("checked", ""))
            self.is_from_h = False
        if do in UNDONE or do == "untick":
            self.did = [n for n in self.did if n != number] + [number] * (do != "untick")
        if do in ("answer", "note", "value", *trayguide.SAYS):
            at = slot(number, do if do in trayguide.SAYS else "")
            self.drafts[at] = ""
            self.missed.pop(at, None)
        item = self.item(number)
        if item and item.get("parent"):
            self.step_saved(do, item)
        if do == "untick" and item and item["answer"] and not self.draft(item):
            return self.keep(number, item["answer"], "")
        return []

    def step_saved(self, do: str, step: dict) -> None:
        """A finished step makes room for the next one. One that he opened again or said something of stays:
        he wants to see what becomes of it."""
        guide = self.item(step["parent"])
        self.led = guide["id"]
        if do not in ("tick", "value"):
            self.steps[guide["id"]], self.reveal = step["id"], ("at", step["id"])
        else:
            self.steps.pop(guide["id"], None)
            left = traysteps.current([{**s, "state": "ticked"} if s is step else s for s in guide["steps"]])
            self.reveal = ("at", left["id"]) if left else ("open", guide["id"])
        if self.selected:
            self.selected = self.reveal

    def waited(self, seconds: float) -> None:
        """The Tray was busy for so long. What he pressed meanwhile came sooner than it seems."""
        self.acted = min(self.acted + seconds, self.clock())
        self.entered = min(self.entered + seconds, self.clock())
        self.parted = self.parted[0], min(self.parted[1] + seconds, self.clock())

    def copied(self, *target) -> None:
        self.is_copied = target

    def has_items(self, board: dict | None) -> bool:
        """Whether there is anything the Tray should be wide for. What he typed and never sent
        counts, also on an item that was closed since. A lane's dialog doesn't: many come and go in a
        day, and each would move Claude's text. The strip counts them."""
        if not board:
            return False
        return bool(board["items"] or any(map(self.unsent, board["closed"]))
                    or any(needs_him(lane["items"]) or self.unsent_mark(lane["items"]) for lane in board["lanes"]))

    def is_open(self, target: tuple) -> bool:
        """Whether it is unfolded. `opened` holds what he changed: a guide of the lane's own starts open."""
        return (target in self.opened) != self.starts_open(target)

    def starts_open(self, target: tuple) -> bool:
        item = self.item(target[1]) if target[0] == "open" else None
        return bool(item and item["kind"] == "guide" and self.board and item in self.board["items"])

    def is_shown_whole(self, item: dict) -> bool:
        if not item.get("parent"):
            return self.is_open(("open", item["id"]))
        guide = self.item(item["parent"])
        here = self.step_of(guide) if guide and self.is_open(("open", guide["id"])) else None
        return bool(here and here["id"] == item["id"])

    def step_of(self, guide: dict) -> dict | None:
        """The step a guide is open at: the one he chose, or the one to do now, or the last. None: it has none,
        as when it is closed or a session has yet to add one."""
        steps = guide["steps"]
        return next((s for s in steps if s["id"] == self.steps.get(guide["id"])), None) \
            or traysteps.current(steps) or (steps[-1] if steps else None)

    def shown_step(self, item: dict | None) -> dict | None:
        """What his keys act on when a row of this item is selected: of an open guide, the step it shows."""
        if item and item["kind"] == "guide":
            return self.step_of(item) if item["steps"] and self.is_open(("open", item["id"])) else None
        return item if not (item and item.get("parent")) or self.is_shown_whole(item) else None

    def go_to(self, step: dict) -> list[tuple]:
        """Opens its guide at it. At the one to do now it isn't held there, so that it goes on by itself."""
        guide = self.item(step["parent"])
        self.led = self.went = guide["id"]
        self.steps[guide["id"]] = step["id"]
        if step is traysteps.current(guide["steps"]):
            del self.steps[guide["id"]]
        if not self.is_open(("open", guide["id"])):
            self.opened ^= {("open", guide["id"])}
        self.reveal = ("at", step["id"])
        if self.selected:  # the row he pressed Enter on may go
            self.selected = self.reveal
        return self.seen(step)

    def seen(self, item: dict | None) -> list[tuple]:
        """What tells the store that he has opened it, or its guide."""
        if item and item.get("parent"):
            item = self.item(item["parent"])
        return [("opened", item["id"], item["rev"])] if item and item["new"] else []

    def open_files(self, board: dict | None) -> list[dict]:
        """The items whose file is on the screen."""
        return [i for i in self.all_items(board)
                if self.is_shown_whole(i) and "file" in i["body"]]

    def all_items(self, board: dict | None) -> list[dict]:
        if not board:
            return []
        items = [*board["items"], *(i for lane in board["lanes"] for i in lane["items"]), *board["closed"]]
        return [*items, *(step for i in items if i["kind"] == "guide" for step in i["steps"])]

    def item(self, number: int) -> dict | None:
        return next((i for i in self.all_items(self.board) if i["id"] == number), None)

    def draft(self, item: dict, act: str = "") -> str:
        at, kept = slot(item["id"], act), item.get("asides", {}).get(act, "") if act else item["draft"]
        return self.missed.get(at, self.drafts.get(at, kept))

    def unsent(self, item: dict) -> list[str]:
        """What his unsent words on it are for, each by its act."""
        return [act for act in ("", *trayguide.SAYS) if self.draft(item, act)]

    def words(self, number: int) -> str:
        """What he is typing there, also on an item that is no longer on the board."""
        item = self.item(number)
        at = slot(number, self.doing)
        return self.draft(item, self.doing) if item else self.missed.get(at, self.drafts.get(at, ""))

    # ---- an item
    def item_rows(self, item: dict, columns: int, indent: int = 0) -> list[Line]:
        if item["kind"] == "guide":
            return trayguide.rows(self, item, columns, indent)
        number, is_note, is_waiting = item["id"], item["kind"] == "note", item["kind"] == "waiting"
        target, colour = ("open", number), GRAY if is_note else YELLOW
        is_open, is_quiet = self.is_open(target), not (is_note or item["waits"])
        start = indent + (2 if is_note else 4)
        right = [*([Seg("new ", YELLOW, True)] if item["new"] else []), *self.copy_chip(item)]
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
            out.append(Line(spread(segs, [] if n else right, columns), target))
        if is_open:
            out += self.details(item, columns, start, colour)
        # in the window most items are open, so there a button stands for the empty field
        is_brief = self.is_window and not is_waiting and self.field != number and not self.draft(item)
        if is_open and not is_brief or self.field == number or self.draft(item):
            out += self.typing_rows(item, columns, start)
        if is_open:
            out.append(Line(spread(
                [Seg(" " * start + f"T{number} · from {clean(self.author(item))}", DIM)],
                [*([chip("note", "type", number), Seg(" ")] if is_brief else []),
                 chip(self.icons.remove, "remove", number)], columns)))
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
            out += block_rows(block, room - 2, colour, start, self.ground)
        return out

    # ---- what he types
    def typing_rows(self, item: dict, columns: int, start: int, act: str = "") -> list[Line]:
        """act: what the words are for, on a step."""
        number, draft, more = item["id"], self.draft(item, act), (act,) if act else ()
        room = columns - start
        if self.field == number and self.doing == act:
            before = tail(in_a_row(draft[:self.at]), room - 2)
            under = in_a_row(draft[self.at:self.at + 1]) or " "
            after = head(in_a_row(draft[self.at + 1:]), room - 1 - width(before) - width(under))
            segs = [Seg(" " + before, PANE, True, back=TYPING), Seg(under, WHITE, True, back=BLUE),
                    Seg(after, PANE, True, back=TYPING)]
            fill = Seg(" " * (room - cells(segs)), back=TYPING)
            here = ("typing", number)
            return [Line([*segs, fill], here, indent=start),
                    *(Line([Seg(" " * start + row, DIM)]) for row in wrap("Enter sends · Esc keeps it for later", room))]
        target = ("type", number, *more)
        if not draft:
            ask = clean(body_text(item, "ask"))  # which stands over it where it has no room here
            hint = (ask if self.has_room(ask, room) else "Write it here") if item.get("parent") else "Answer" if item["kind"] == "waiting" \
                else "Write the session a note"
            text = cut(f"{self.icons.pencil} {hint}", room)
            field = [Seg(text + " " * (room - width(text)), ON_FIELD, target=target, back=FIELD)]
            return [Line([*self.before_pencil(start, target), *field], target)]
        clear = chip("clear", "clear", number, *more)
        room -= width(FIELD_END) + cells([clear])
        draft = in_a_row(draft)
        text = f"{self.icons.pencil} " + (
            draft if width(draft) <= room - 2 else "…" + tail(draft, room - 3))
        return [Line([*self.before_pencil(start, target),
                      Seg(text + " " * (room - width(text)), WHITE, True, target, FIELD),
                      Seg(FIELD_END, YELLOW, False, target, FIELD), clear], target)]

    def has_room(self, ask: str, room: int) -> bool:
        return "\n" not in ask and width(clean(ask)) + 2 <= room

    def expand_chip(self, guide: int | None = None) -> list[Seg]:
        """Opens the window: the whole Tray, or one guide. A wide icon is trimmed as the pencil is, by a box
        that starts three eighths into its first cell."""
        button = chip(self.icons.expand, "window", guide)
        if not self.icons.is_wide:
            return [button]
        return [Seg("▍", None, target=button.target, back=button.back), button._replace(text=button.text[1:])]

    def before_pencil(self, columns: int, target: tuple) -> list[Seg]:
        """The pencil is a third wider than its cell and runs out of it on the right. Starting the
        field three eighths into the cell before it puts the pencil in the middle again."""
        if not self.icons.is_wide:
            return [Seg(" " * columns)]
        return [Seg(" " * (columns - 1)), Seg("▍", None, target=target, back=FIELD)]

    def unsent_rows(self, item: dict, columns: int, indent: int, acts: list[str] | None = None) -> list[Line]:
        """What he typed where no field is for it now, as on an item that is folded away. acts: what for, or all."""
        out = []
        for act in self.unsent(item) if acts is None else acts:
            here = (item["id"], *((act,) if act else ()))
            out.append(Line(spread([Seg(" " * indent + "not sent: ", YELLOW), Seg(in_a_row(self.draft(item, act)), TEXT)],
                                   [chip("copy", "copy draft", *here), chip("clear", "clear", *here)],
                                   columns), ("at", item["id"])))
        return out

    # ---- the boxes
    def for_him(self, items: list[dict], columns: int, indent: int = 0) -> list[Line]:
        out = []
        for item in needs_him(items):
            if out and out[-1].segs and (not indent or item["kind"] == "guide"):
                out.append(Line([]))
            if out and item["kind"] == "guide" and self.is_open(("open", item["id"])):
                out.append(Line([]))  # its title is as quiet as the end of what stands over it
            out += self.item_rows(item, columns, indent)
        for item in on_the_session(items):
            out += [*([Line([])] if out else []), *self.item_rows(item, columns, indent)]
        return out

    def checked_rows(self, items: list[dict], lane: str, columns: int, indent: int = 0):
        done, target = being_checked(items), ("checked", lane)
        if not done:
            return []
        is_open, pad = self.is_open(target), " " * indent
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
        is_open = self.is_open(("closed",))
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
        count = sum(bool(self.unsent(i)) for item in items for i in (item, *(item.get("steps") or ())))
        return [Seg(f" · {count} not sent", YELLOW)] if count else []

    def lanes_shown(self, board: dict) -> list[dict]:
        """The lanes with items, and those that have stopped on a dialog."""
        stopped = self.dialogs.keys() - {lane["lane"] for lane in board["lanes"]}
        return sorted([*board["lanes"], *({"lane": name, "items": []} for name in stopped)],
                      key=lambda lane: lane["lane"])

    def begun_notes(self, items: list[dict], columns: int, indent: int = 0) -> list[Line]:
        """The notes of a lane that he writes on or has begun to. Its others show on its own Tray only."""
        return [row for item in items if item["kind"] == "note" and (self.unsent(item) or self.field == item["id"])
                for row in self.item_rows(item, columns, indent)]

    def lane_rows(self, lanes: list[dict], columns: int) -> list[Line]:
        shown = [lane for lane in lanes if needs_him(lane["items"]) or lane["lane"] in self.dialogs
                 or self.unsent_mark(lane["items"]) or self.is_open(("lane", lane["lane"]))]
        if not shown:
            return []
        size = min(18, max(12, *(width(lane["lane"]) + 2 for lane in shown)))
        out = []
        for lane in shown:
            target, need = ("lane", lane["lane"]), needs_him(lane["items"])
            is_open, dialog = self.is_open(target), self.dialogs.get(lane["lane"])
            name = cut(clean(lane["lane"]), size - 2)
            first = Seg("") if is_open else Seg(dialog.short, YELLOW) if dialog \
                else Seg(clean(need[0]["title"]), DIM) if need else Seg("")
            out.append(Line(spread(
                [Seg(f"{self.fold(is_open)} ", DIM), Seg(name + " " * (size - width(name)), WHITE, True),
                 first], [*([] if is_open else self.unsent_mark(lane["items"])), Seg(" "), Seg(f" {len(need) + bool(dialog)} ", PAGE, True, back=YELLOW)], columns), target))
            if is_open and dialog:
                out.append(Line([Seg("    "), Seg(dialog.long, YELLOW)]))
            if is_open:
                out += [*self.begun_notes(lane["items"], columns, 2), *self.for_him(lane["items"], columns, 2),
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
        out += self.lane_boxes(board, columns)
        if closed := self.closed_rows(board["closed"], columns):
            out.append(Box("closed", closed))
        return out

    def lane_boxes(self, board: dict, columns: int) -> list[Box]:
        if not (rows := self.lane_rows(self.lanes_shown(board), columns)):
            return []
        count = len(self.dialogs.keys() | {lane["lane"] for lane in board["lanes"] if needs_him(lane["items"])})
        return [Box("lanes", rows, PURPLE, "Lanes", right=f"{count} need you")]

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
                back = mix(self.ground, colour, 0.3)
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
        return self.drawn(board, lambda: self.small(columns, lines) if columns < SMALL
                          else self.full(board, columns, lines))

    def drawn(self, board: dict | None, draw) -> list[str]:
        """What draw returns, with what is on the screen by it kept, and for a moment what was before."""
        is_news, self.board = board is not self.board, board
        self.stops, self.boxes = [], []
        last = Frame(self.clock(), self.hits, self.revs, self.latest)
        self.hits, self.revs = [], {i["id"]: i["rev"] for i in self.all_items(board)}
        if is_news:  # one that is open again has nothing left to take back
            self.did = [n for n in self.did if not (item := self.item(n)) or item["state"] != "open"]
            starts = {i["id"]: self.starts_open(("open", i["id"])) for i in self.all_items(board) if i["kind"] == "guide"}
            # one that he unfolded on a lane, and that is the lead's own now, stays unfolded
            self.opened -= {("open", n) for n, is_open in starts.items() if is_open and not self.starts.get(n, True)}
            self.starts = starts
        done = [n for n in self.did if self.item(n)] or [i["id"] for i in being_checked(self.all_items(board))]
        self.latest = done[-1] if done else None
        if board:
            self.forget(board, is_news)
        rows = draw()
        if self.hover and self.pointer and self.hit(self.hits, *self.pointer) != self.hover:
            self.hover = None  # the row went from under it, and only what is under it may be lit
            self.stops, self.boxes, self.hits = [], [], []
            rows = draw()
        aim, self.aimed = self.aimed, self.aim()
        if is_news and aim != self.aimed and self.led is None:
            self.turned = self.clock()
        self.look_at_steps()
        self.frames = [f for f in self.frames if last.until - f.until < STILL]
        if (self.hits, self.revs, self.latest) != last[1:]:
            self.frames.append(last)
        return rows

    def aim(self) -> int | None:
        """What his letters are for: the item of the selected row, or of a guide the step it shows."""
        item = self.shown_step(self.selected_row())
        return item["id"] if item else None

    def look_at_steps(self) -> None:
        """Notes when a guide goes to a different step by itself, as when a session took the one that showed."""
        guides = [i for i in self.all_items(self.board) if i["kind"] == "guide" and i["steps"]]
        shown = {guide["id"]: self.step_of(guide)["id"] for guide in guides}
        for guide, step in shown.items():
            if self.at_steps.get(guide, step) != step and guide != self.led:
                self.moved[guide] = self.clock()
        self.at_steps, self.led = shown, None

    def small(self, columns: int, lines: int) -> list[str]:
        board = self.board or {"items": [], "lanes": []}
        count = sum(len(needs_him(items)) for items in
                    (board["items"], *(lane["items"] for lane in board["lanes"]))) + len(self.dialogs)
        text = str(count) if count < 100 else "99+"
        self.hide()
        out = []
        for n in range(lines):
            seg = Seg(f" {self.icons.left}", DIM, True) if n == 0 else \
                Seg(text.center(columns), PAGE, True, back=YELLOW) if n == 1 and count else Seg("")
            self.add(out, self.painter().put([seg], columns, target=("small",)))
        return out

    def hide(self) -> None:
        """There is nothing to see of the items at this size, so no key may reach one."""
        self.selected = None
        self.cut_off()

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
            [Seg("  "), *self.expand_chip(), Seg(f" Tray · {name}" if name else " Tray", WHITE, True)],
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
        self.deselect_hidden()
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

    def find_stops(self, box: Box, start: int = 0, name: str = "") -> None:
        """Rows in a row with the same target are one stop, and rows with none belong to it too. start: how
        many rows come before them in what scrolls. name: the box's own, where a few scroll as one."""
        stops: list[list] = []
        for n, line in enumerate(box.body):
            if line.target and not (stops and stops[-1][0] == line.target):
                stops.append([line.target, n, n])
            elif stops and line.segs:
                stops[-1][2] = n
        self.stops += [Stop(box.key, target, start + first, start + last, name or box.key)
                       for target, first, last in stops]

    def scroll(self) -> None:
        for key, (size, there) in self.heights.items():
            self.offsets[key] = max(0, min(there - size, self.offsets.get(key, 0)))
        stop = self.stop_of(self.reveal)
        self.reveal = None
        if stop:
            size, _ = self.heights[stop.scrolled]
            offset = self.offsets[stop.scrolled]
            last = min(stop.last, stop.first + size - 1)
            self.offsets[stop.scrolled] = min(stop.first, max(offset, last - size + 1))

    def deselect_hidden(self) -> None:
        if self.selected and not self.is_shown(self.selected):
            self.selected, self.turned = None, self.clock()

    def is_shown(self, target: tuple) -> bool:
        """Whether any row of it is on the screen."""
        if not (stop := self.stop_of(target)):
            return False
        offset = self.offsets[stop.scrolled]
        return stop.first < offset + self.heights[stop.scrolled][0] and stop.last >= offset

    def stop_of(self, target: tuple | None) -> Stop | None:
        return next((s for s in self.stops if s.target == target), None) if target else None

    def box(self, out: list[str], box: Box, size: int, columns: int, lines: int) -> None:
        self.add(out, self.edged(len(out), lines).put([], columns))
        for paint in self.box_rows(box, size, self.offsets[box.key], columns - 2):
            row = self.edged(len(out), lines).put([], 1)
            paint(row)
            self.add(out, row.put([], 1), box.key)

    def box_rows(self, box: Box, size: int, offset: int, columns: int) -> list:
        """The rows of a box with `size` of its lines, each as a function that paints it."""
        colour, there = box.colour, len(box.body)
        hidden = there - size
        out = []
        if colour:
            more = f"↓{hidden - offset} more " if offset < hidden else f"↑{offset} more "
            right = [Seg(f"{more}", DIM)] * bool(hidden) + [Seg(f"{box.right} ", colour)] * bool(box.right)
            left = [Seg("╭─ ", colour), Seg(box.title, colour, True)]
            if box.count:
                left += [Seg(" "), Seg(f" {box.count} ", PAGE, True, back=colour)]
            left.append(Seg(" ", colour))
            line = "─" * (columns - 2 - cells(left) - cells(right)) + (" " if right else "─")
            top = [*left, Seg(line, colour), *right, Seg("╮", colour)]
            out.append(lambda row: row.put(top, columns))

        def body(n: int):
            is_thumb = hidden and offset * size // there <= n < -(-(offset + size) * size // there)

            def paint(row: Painter) -> None:
                row.put([Seg("│ ", colour)] if colour else [], 2)
                row.line(box.body[offset + n], columns - 4)
                row.put([Seg(" "), Seg("┃" if is_thumb else "│", colour)] if colour else [], 2)
            return paint
        out += map(body, range(size))
        if colour:
            out.append(lambda row: row.put([Seg("╰" + "─" * (columns - 2) + "╯", colour)], columns))
        return out

    def hints(self, columns: int) -> str:
        """The keys that do something where he is."""
        kind, *rest = self.selected or ("",)  # no key acts on what is only under the pointer
        item = self.shown_step(self.item(number_of(self.selected)))
        if self.cut is not None:
            parts = ["your words are kept", "Esc stop writing"]
        elif self.field is not None:
            parts = ["Enter send", "Esc keep for later"]
        elif self.is_talking:
            parts = ["This isn't Claude's pane", "Esc goes there"]
        elif item and item.get("parent") and self.in_sight(item):
            steps = self.item(item["parent"])["steps"]
            parts = [*(["space tick"] if kind == "part" else ["Enter open or close"] if kind == "fold" else []),
                     *trayguide.keys(item, steps)]
            while len(parts) > 1 and width(" · ".join(parts)) > columns:
                parts.pop()
        elif kind == "open" and (row := self.item(rest[0])) and row["kind"] == "guide":
            parts = ["Enter open or close", "x remove"]
        elif kind in ("open", "tick", "copy", "type", "remove") and item:
            parts = ["Enter open", *(["space tick"] if item["kind"] != "note" else []),
                     *(["c copy"] if self.copy_chip(item) else []), "a write", "x remove"]
        elif kind in ("checked", "closed", "lane", "fold"):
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
                self.turned = self.clock() if self.selected else self.turned  # what he had selected is no longer
                self.hover, self.selected, self.is_from_h = self.hit(self.hits, x, y), None, False
                self.pointer = x, y
            case Mouse("press", x, y):
                return self.press(self.hit(self.hits, x, y), x, y)
            case Mouse(("wheel up" | "wheel down") as way, x, y):
                if key := self.box_at(x, y):  # scroll() keeps it in range
                    self.offsets[key] = self.offsets.get(key, 0) + (WHEEL if way == "wheel down" else -WHEEL)
            case Key("blur"):
                self.hover = self.cut = None
                self.is_talking = False
            case Key("focus"):
                self.cut = None  # the item was closed while he was elsewhere, so nothing goes on here
            case Key("ctrl-f"):
                return self.act(("window", None))
            case Key(name) if self.typing_on() is not None:
                return self.field_key(name)
            case Text(text) if self.typing_on() is not None:
                return self.typed(text)
            case Key(name):
                return self.key(name)
            case Text(text, is_paste):
                # Letters that come in one go are a word, but for a key held down, which counts for nothing.
                is_word = is_paste or bool(set(text) - LETTERS) or len(set(text)) > 1 and text[0] != "a"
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
        self.cut, self.is_talking, self.is_from_h = None, False, False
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
        self.is_clicked = target[0] in ("type", "say")
        # Whatever he types next is for Claude, unless he is about to go on here.
        is_here = target[0] in ("open", "type", "checked", "closed", "lane", "step", "say", "fold", "window")
        return acts if is_here else [*acts, ("leave",)]

    def recent(self) -> list[Frame]:
        return [f for f in self.frames if self.clock() - f.until < STILL]

    def has_new_words(self, target: tuple | None) -> bool:
        """Whether its item came or changed too short a while ago for him to have read it."""
        number = number_of(target)
        return any(f.revs.get(number) != self.revs.get(number) for f in self.recent())

    def box_at(self, x: int, y: int) -> str | None:
        return self.boxes[y] if 0 <= y < len(self.boxes) else None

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
            case "open" | "checked" | "closed" | "lane" | "fold":
                self.opened ^= {target}
                item = self.item(rest[0]) if kind == "open" else None
                # a guide starts open, so he has seen it also when he closes it
                return self.seen(item) if item and (item["kind"] == "guide" or self.is_open(target)) else []
            case "window":  # he goes on there: the store has his words, and a row that stays selected here
                self.field = self.selected = None  # would be what he types to Claude acts on afterwards
                return [*self.seen(self.item(rest[0])), (kind, rest[0])]
        if not (item := self.item(number_of(target))):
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
                return [target]
            case "step":
                return self.go_to(item)
            case "part":  # nothing moves when he ticks one, so a double click has to be told by itself
                was, self.parted = self.parted, (target, self.clock())
                if was[0] == target and self.clock() - was[1] < STILL:
                    return []
                return [("part", number, rev, rest[1], rest[1] not in item["parts"])]
            case "fine":
                return [("item", "fine", number, rev)]
            case "say":
                return self.act(("type", number, rest[0]))
            case "copy draft":
                return [("text", self.draft(item, *rest[1:]), target)]
            case "clear":
                return self.keep(number, "", *rest[1:] or ("",))
            case "type":
                self.doing = rest[1] if rest[1:] else ""
                if item.get("parent"):
                    self.steps[item["parent"]] = number  # so that no other takes its place while he writes
                elif not self.is_open(("open", number)):
                    self.opened ^= {("open", number)}
                draft = self.draft(item, self.doing)
                self.field, self.at, self.rev = number, len(draft), rev
                self.drafts[slot(number, self.doing)] = draft  # also if the item goes before he types
                self.is_clicked = False
                self.selected, self.reveal = None, ("typing", number)
                return self.seen(item)
        return []

    def resume(self, number: int, act: str, at: int, rev: int) -> None:
        """Goes on where he was typing in a window that had to open again. at: where in the text. rev: the item's
        as he began."""
        item = self.item(number)
        if item and item["state"] != "closed":
            self.act(("say", act, number) if act else ("type", number))
            self.at, self.rev = min(at, self.at), rev
        else:
            self.talk()

    def unsaved(self) -> list[tuple[int, str, str]]:
        """What he typed that the store couldn't take, as when it was locked: item, text, what for. Not all that
        differs from the store: he may have gone on with the same text in a different Tray."""
        return [(at[0], text, at[1]) if type(at) is tuple else (at, text, "") for at, text in self.missed.items()]

    @staticmethod
    def row_of(item: dict) -> tuple:
        return "at" if item.get("parent") else "open", item["id"]

    def keep(self, item: int, text: str, act: str | None = None) -> list[tuple]:
        """act: what the words are for, when it isn't what he is typing."""
        act = self.doing if act is None else act
        self.reveal = ("typing", item)
        self.drafts[slot(item, act)] = text
        self.missed.pop(slot(item, act), None)  # the program saves the new text at once, or it is missed again
        return [("draft", item, text, *((act,) if act else ()))]

    # ---- the field
    def typing_on(self) -> int | None:
        return self.cut if self.field is None else self.field

    def cut_off(self) -> None:
        """The field goes away, and not by his doing. He may not see that at once: until he ends it,
        what he types is still part of his text, and no key."""
        if self.field is not None:
            self.cut, self.field = self.field, None

    def forget(self, board: dict, is_news: bool) -> None:
        """The store's word counts again for what he typed, unless it hasn't been read since. What it couldn't
        take is no part of this. The item he is typing on may have gone meanwhile."""
        there = {slot(i["id"], act): text for i in self.all_items(board) for act, text in (
            ("", i["draft"]), *((act, i.get("asides", {}).get(act, "")) for act in trayguide.SAYS))}
        kept, number = {}, None if self.typing_on() is None else slot(self.typing_on(), self.doing)
        for n, text in self.drafts.items():
            if n not in there:
                if n == number:
                    kept[n] = text
            elif not is_news or n in self.missed:
                kept[n] = text
            elif n == number:
                kept[n] = there[n]
                if there[n] != text:  # he went on with it in a different Tray
                    self.at = len(there[n])
        self.drafts = kept
        if self.field is None:
            return
        item = self.item(self.field)
        is_about = item and item.get("parent") and self.doing and item["state"] != "closed"
        is_unasked = item and item.get("parent") and not self.doing and "ask" not in item["body"]
        if item is None or is_unasked or item["state"] != "open" and not is_about:  # he can ask about a finished step too
            why = "it is gone" if item is None else "it asks for no value any more." if item["state"] == "open" \
                else f"it was {item['state']} while you wrote."
            kept = item and self.draft(item, self.doing)
            self.said(self.field, why + (" Your words are kept with it, not sent." if kept else ""))
            self.cut_off()

    def field_key(self, name: str) -> list[tuple]:
        number = self.typing_on()
        text = self.words(number)
        match name:
            case "enter" if self.cut is None:
                return self.send(self.item(number), text.strip())
            case "esc" | "ctrl-c" | "enter":
                item = self.item(number)
                self.selected = None if self.is_clicked or self.cut is not None or not item else self.row_of(item)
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
        item = self.item(number)
        if item and not self.doing and (item.get("parent") or item["kind"] == "waiting") and traysteps.SECRET.search(new):
            self.said(number, f"Not taken: {traysteps.NO_SECRETS}")  # here, so that what he had typed before it stays
            return []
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
        self.selected = None if self.is_clicked else self.row_of(item)
        leave = [("leave",)] if self.is_clicked else []
        if item.get("parent"):
            act = self.doing or "value"
        else:
            act = "answer" if item["kind"] == "waiting" else "note"
        if not text and act not in ("problem", "failed"):  # which say enough without a word
            return [*self.keep(item["id"], ""), *leave]
        if act == "answer":
            self.opened.discard(("open", item["id"]))
        return [("item", act, item["id"], item["rev"], text), *leave]

    # ---- keys
    def key(self, name: str) -> list[tuple]:
        if name in ("up", "down", "tab", "back tab", "enter", "esc"):
            self.is_talking = False
        match name:
            case "up" | "down":
                self.letter_was, self.is_from_h = "", False  # he has chosen what the next letter is for
                self.move(1 if name == "down" else -1)
                self.go_there()
            case "tab" | "back tab":
                self.letter_was, self.is_from_h = "", False
                self.next_box(1 if name == "tab" else -1)
                self.go_there()
            case "enter" if self.selected:
                self.entered = self.clock()
                item = self.item(self.selected[1]) if self.selected[0] == "type" else None
                if not item and self.has_new_words(self.selected):  # a field says so itself (begin)
                    return []
                return self.begin(item, "", *self.selected[2:]) if item else [] if self.selected[0] in PLACES else self.act(self.selected)
            case ("left" | "right") if self.selected and self.selected[0] in (
                    "open", "checked", "closed", "lane", "fold"):
                if self.is_open(self.selected) == (name == "left"):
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
        kind = self.selected[0] if self.selected else ""
        row = self.selected_row()
        item = self.shown_step(row)
        step = item if item and item.get("parent") else None
        was, self.letter_was = self.letter_was, text
        is_again = text == was and text in "hc" or {text, was} <= {"m", "w"} \
            or text[0] == "a" and was in (" ", "x")  # on to the next item
        is_word = was and self.clock() - self.acted < STILL and not (is_again and self.was_key)
        self.was_key = not (is_word or self.is_talking)
        self.acted = self.clock()
        if self.is_talking:
            pass
        elif step and self.clock() - self.moved.get(step["parent"], float("-inf")) < STILL \
                or self.clock() - self.turned < STILL and text not in ("h", "m", "w"):
            if text[0] == "a":  # he meant what was there, and so do the words he goes on with
                self.talk()
        elif step and not self.in_sight(step) and text != "x":  # its guide's row is selected, which ends at the edge
            self.reveal = "at", step["id"]
            if text[0] == "a":
                self.talk()
        elif text[0] == "a" and (kind or item):
            if item and not is_word:
                return self.begin(item, text[1:], "question" if step else "")
            self.talk()  # so that the words he goes on with are no keys here, and Enter sends none
            if not item:
                self.say("There is nothing to write on in that row. Select an open item first.")
        elif is_word or len(text) > 1:
            pass
        elif text in ("m", "w"):
            return self.act(("small" if text == "m" else "width",))
        elif text == "h" and self.board and self.board["closed"]:
            self.reveal = self.selected = ("closed",)
            self.is_from_h = True
            return self.act(("closed",))
        elif self.has_new_words(self.selected) or self.has_new_words(("at", item["id"]) if item else None):
            pass
        elif text == "u" and (kind or item or self.is_free_to_undo()) and not (self.is_from_h and kind == "closed"):
            number = self.undone_by_u(kind, step)
            if (step or kind == "step") and not number:
                self.say("There is nothing to take back in this guide.")
                return []
            return self.undo_last(number)
        elif text == "x" and row and not row.get("parent"):
            return self.ask("remove", row["id"])
        elif step:
            return self.step_letter(text, step)
        elif text == "c" and item and self.copy_chip(item):
            return self.act(("copy", item["id"]))
        elif text == " " and item and item["kind"] != "note":
            return self.ask("tick", item["id"])
        return []

    def in_sight(self, step: dict) -> bool:
        """Whether he sees the step that a letter would be for: any row of it, such as its buttons, but not its row in
        the list of steps."""
        if self.selected and self.selected[0] != "open":
            return True
        return any(stop.target[0] != "step" and number_of(stop.target) == step["id"] and self.is_shown(stop.target)
                   for stop in self.stops)

    def selected_row(self) -> dict | None:
        """The item his letters are about. A finished or closed one has a place and no more, but for a
        step, which has one in its guide."""
        kind = self.selected[0] if self.selected else ""
        item = self.item(number_of(self.selected)) if kind in ROWS else None
        return None if kind == "at" and item and not item.get("parent") else item

    def step_letter(self, text: str, step: dict) -> list[tuple]:
        """Space is for the part he is on, or else as d, for the step. A step that asks for a value is done
        with that, so there both open its field. Any letter that isn't one of these does nothing."""
        if text not in STEP_LETTERS:
            return []
        kind = self.selected[0] if self.selected else ""
        if kind == "copy" and text == "c" or kind in ("part", "fold") and text == " ":
            return self.act(self.selected)
        if text == "c":
            blocks = traysteps.blocks(step["body"])
            return self.act(("copy", step["id"], 0 if blocks else None)) if blocks or "file" in step["body"] else []
        if text == "l" and step["wrong"]:
            return self.act(("fine", step["id"]))
        if traysteps.is_done(step):
            return []
        if text != "l" and (why := traysteps.why_paused(step, self.item(step["parent"])["steps"])):
            self.said(step["id"], f"Not saved: {why}")  # and no word to the store, where the pause may have ended
            return []
        if text in "pl":
            return self.begin(step, "", "failed" if text == "p" else "problem")
        if "ask" in step["body"]:
            return self.begin(step, "")
        return self.ask("tick", step["id"])

    def go_there(self) -> None:
        item = self.item(number_of(self.selected))
        self.went = (item.get("parent") or item["id"]) if item else None

    def is_chosen(self) -> bool:
        """Whether what `u` would be for here is what he went to last, and he has done nothing since."""
        item = self.item(number_of(self.selected)) if self.selected else self.item(self.aim())
        return bool(item) and self.went == (item.get("parent") or item["id"])

    def is_free_to_undo(self) -> bool:
        """Whether `u` works with nothing selected. Not in the pane, where he may be typing to Claude."""
        return False

    def last_did(self) -> int | None:
        """What he ticked, answered or removed here last and hasn't taken back."""
        return next((n for n in reversed(self.did) if self.item(n)), None)

    def undone_by_u(self, kind: str, step: dict | None) -> int | None:
        """What `u` takes back, or None: then it is what he did last in any Tray. It is what he did last here, or after
        a slip on one item it would cost him the tick on a different one, unless he has gone somewhere since."""
        if not self.is_chosen() and (last := self.last_did()):
            return last
        if not step and kind == "step":  # the row of one that isn't open
            step = self.item(self.selected[1])
        if step:
            done = step if traysteps.is_done(step) else trayguide.last_done(self.item(step["parent"])["steps"])
            return done and done["id"]
        return self.selected[1] if kind == "at" else None

    def begin(self, item: dict, words: str, act: str = "") -> list[tuple]:
        """A key opens the field, with his first words if they came along. If the item changed too
        short a while ago for him to have read it, Enter says so first. act: what the words are for."""
        number = item["id"]
        seen = next((f.revs[number] for f in self.recent() if number in f.revs), item["rev"])
        acts = self.act(("say", act, number) if act else ("type", number))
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
        rest = [s.target for s in self.stops if number_of(s.target) != number]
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
        size, _ = self.heights[stop.scrolled]
        offset = self.offsets[stop.scrolled]
        if stop.last >= offset + size if way > 0 else stop.first < offset:
            self.offsets[stop.scrolled] = offset + way * max(1, size - 1)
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
