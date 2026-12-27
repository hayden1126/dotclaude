"""The big window: the whole Tray, or one guide, in the middle of the tab. It is a tmux popup as big as the
tab, with the dimmed tab drawn behind it (trayback.py), so that a click beside it can close it."""
import trayguide
from traydraw import DIM, PLACES, PURPLE, RED, WHITE, WINDOW, YELLOW, Line, Painter, Seg, cells, chip, clean, cut, mix, number_of
from trayterm import Key, Text, width
from trayview import SMALL, STILL, Box, View, needs_him

WIDEST = 164        # columns of the whole Tray, and
WIDEST_GUIDE = 140  # of a guide
TWO = 110           # columns from which the whole Tray has two columns
LIST = 44           # columns of a guide's steps, where
WITH_LIST = 90      # the window has as many as this
GAP = 3
LOW = 8             # rows for a step, with fewer of which its title comes first
QUIET = 1.0         # seconds with no key after which letters are keys again
SILENT = "What you type goes nowhere · Esc close"
IN_WORDS = ("enter", "backspace", "delete", "left", "right", "home", "end")
ALONE = set("dplacu")  # the letters that act with nothing selected: not `x`, which would remove the guide


class WindowView(View):
    ground = WINDOW
    is_window = True

    def __init__(self, settings, is_whole: bool, guide: int | None):
        """is_whole: the whole Tray is open, under the guide if there is one."""
        super().__init__(settings)
        self.is_whole, self.guide = is_whole, guide
        self.areas: list[list[tuple[int, int, str]]] = []  # by row: from, to, what scrolls there
        self.is_led = True  # he has just gone to a step, so the list has to show it
        self.is_hidden = False  # whether there is no room for what a key would act on
        self.layered = float("-inf")  # when he last closed the guide over the whole Tray
        self.used: int | None = None  # the guide he last did something in
        self.is_alone = False  # whether his last letter came with nothing selected

    def starts_open(self, target: tuple) -> bool:
        """All that needs him is unfolded, and what is finished is folded."""
        return target[0] in ("open", "lane")

    def is_open(self, target: tuple) -> bool:
        """The guide on top is, also where he folded its row in the whole Tray."""
        return target == ("open", self.guide) or super().is_open(target)

    def box_at(self, x: int, y: int) -> str | None:
        areas = self.areas[y] if 0 <= y < len(self.areas) else ()
        return next((key for start, end, key in areas if start <= x < end), None)

    def shown_guide(self) -> dict | None:
        """The guide on top, as long as it is there to show."""
        guide = self.item(self.guide) if self.guide else None
        return guide if guide and guide["state"] == "open" and guide["steps"] else None

    # ---- what he does
    def on(self, event) -> list[tuple]:
        """What the window does differently from the pane. Nothing in it gives the focus away but closing."""
        self.rest()
        if self.is_hidden and isinstance(event, Text) and self.typing_on() is None:
            self.talk()  # he can't see what a letter would be for, also when there is room again
            return []
        guide, is_typing = self.shown_guide(), self.typing_on() is not None
        if self.is_talking and not is_typing and isinstance(event, Key) and event.name in IN_WORDS:
            self.acted = self.clock()  # he is still at it
            return []
        match event:
            case Key("ctrl-f"):
                return [("shut", "ctrl-f")]
            case Key("ctrl-c" | "esc" as name) if not is_typing:
                return self.shut(name)
            case Key("up" | "down" as name) if guide and not is_typing:
                return self.to_step(guide, 1 if name == "down" else -1)
            case Key("tab" | "back tab" as name) if guide and not is_typing:
                return self.to_part(1 if name == "tab" else -1)
            case Key("page up" | "page down" as name) if not is_typing:
                return self.turn_page(1 if name == "page down" else -1)
        return [act for act in super().on(event) if act != ("leave",)]

    def rest(self) -> None:
        """After a pause he is done with the words that were no keys, Enter and Backspace among them. The pane beside Claude stays silent."""
        if self.is_talking and self.clock() - self.acted >= QUIET:
            self.is_talking = False

    def act(self, target: tuple) -> list[tuple]:
        if (item := self.item(number_of(target))) and (item.get("parent") or item["kind"] == "guide"):
            self.used = item.get("parent") or item["id"]
        match target:
            case ("shut",):
                return self.shut("click")
            case ("window", guide):
                self.guide, self.selected, self.is_led, self.is_from_h = guide, None, True, False
                return self.seen(self.item(guide))
            case ("small" | "width",):  # the pane's sizes
                return []
        return super().act(target)

    def shut(self, by: str) -> list[tuple]:
        """Closes what is on top. The second click of two is for the layer that the first one closed."""
        if self.shown_guide() and self.is_whole:
            self.guide = self.selected = None
            self.layered = self.clock()
            return []
        if by == "click" and self.clock() - self.layered < STILL:
            return []
        return [("shut", by)]

    def to_step(self, guide: dict, way: int) -> list[tuple]:
        steps = guide["steps"]
        at = min(max(0, steps.index(self.step_of(guide)) + way), len(steps) - 1)
        self.selected, self.is_talking, self.letter_was, self.is_from_h = None, False, "", False
        return self.go_to(steps[at])

    def go_to(self, step: dict) -> list[tuple]:
        self.selected, self.is_led = None, True
        return super().go_to(step)

    def step_saved(self, do: str, step: dict) -> None:
        super().step_saved(do, step)
        self.is_led = True
        if self.guide or self.is_alone:  # then the step is what his keys act on, with nothing selected
            self.selected = None

    def to_part(self, way: int) -> list[tuple]:
        """To the next part, command or field of the step."""
        targets = [stop.target for stop in self.stops if stop.target[0] in ("part", "copy", "type")]
        self.is_talking, self.letter_was, self.is_from_h = False, "", False
        if targets:
            n = targets.index(self.selected) + way if self.selected in targets else 0 if way > 0 else -1
            self.selected = self.reveal = targets[n % len(targets)]
        return []

    def turn_page(self, way: int) -> list[tuple]:
        for key, (size, _) in self.heights.items():
            if key != "list":
                self.offsets[key] = self.offsets.get(key, 0) + way * max(1, size - 1)
        return []

    def selected_row(self) -> dict | None:
        return self.shown_guide() or super().selected_row()

    def only_guide(self) -> dict | None:
        """In the whole Tray with nothing selected, the guide whose step his letters are for: the one that is
        unfolded, and of several the one he last used. None while the row of something else is lit under his
        pointer, since that looks selected."""
        if self.selected or self.shown_guide():
            return None
        guides = [i for i in self.all_items(self.board) if i["kind"] == "guide" and i["state"] == "open" and self.shown_step(i)]
        guide = next((g for g in guides if g["id"] == self.used), guides[0] if len(guides) == 1 else None)
        own = guide and self.is_lit() and number_of(self.hover) not in (guide["id"], self.step_of(guide)["id"])
        return None if own else guide

    def is_lit(self) -> bool:
        """Whether something is lit under his pointer, now or in the rows drawn so far, but for what is only the
        window's."""
        return bool(self.hover) and self.hover[0] not in (*PLACES, "shut", "window", "command") \
            and any(target == self.hover for row in self.hits for *_, target in row)

    def aim(self) -> int | None:
        guide = self.only_guide()
        return self.step_of(guide)["id"] if guide else super().aim()

    def is_free_to_undo(self) -> bool:
        return not self.is_lit() and bool(self.last_did())

    def last_did(self) -> int | None:
        """In a guide's own window `u` takes back nothing outside it."""
        if not (guide := self.shown_guide()):
            return super().last_did()
        return next((n for n in reversed(self.did) if (item := self.item(n)) and item.get("parent") == guide["id"]), None)

    def in_sight(self, step: dict) -> bool:
        return bool(self.shown_guide()) or super().in_sight(step)

    def letter(self, text: str) -> list[tuple]:
        """With nothing selected, as after a click, a letter is for the step he sees, as if its guide's row were
        selected."""
        self.is_alone = not self.selected
        guide = self.only_guide() if text[0] in ALONE else None
        if not guide or not self.in_sight(self.step_of(guide)):
            return self.any_letter(text)
        self.selected = "open", guide["id"]
        self.hover = None  # that light goes out until the pointer moves, or it would be on a step he has left
        acts = self.any_letter(text)
        if self.selected == ("open", guide["id"]):
            self.selected = None
        return acts

    def any_letter(self, text: str) -> list[tuple]:
        guide = self.shown_guide()
        if text in ("m", "w") or guide and text in ("h", "x"):
            self.talk()  # no keys here, so what follows is a word too
            return []
        return super().letter(text)

    def step_letter(self, text: str, step: dict) -> list[tuple]:
        """The pointer takes the selection from a part, and Space then mustn't be for the whole step."""
        if text == " " and step["body"].get("parts") and not (self.selected and self.selected[0] == "part"):
            return []
        return super().step_letter(text, step)

    # ---- the frame
    def draw(self, board: dict | None, picture, columns: int, lines: int) -> list[str]:
        self.rest()
        return self.drawn(board, lambda: self.layer(board, picture, columns, lines))

    def layer(self, board: dict | None, picture, columns: int, lines: int) -> list[str]:
        self.is_hidden = columns < SMALL
        if self.is_hidden:  # no room for a window, and a click anywhere closes it
            self.hide()
            self.hits, self.areas = [[(0, columns, ("shut",))] for _ in range(lines)], []
            return [picture.cut(y, 0, columns) for y in range(lines)]
        if not board:  # the store couldn't be read yet, and the news says why
            size = self.width_in(columns, WIDEST)
            return self.framed(picture, columns, lines, size, "Tray", RED, [], self.news(size - 6, lines - 4), lambda: "Esc close",
                               picture.bar_rows + 1)
        if guide := self.shown_guide():
            return self.guide_window(guide, picture, columns, lines)
        if self.guide:
            is_open = (item := self.item(self.guide)) and item["state"] == "open"
            self.said(self.guide, "this guide has no steps yet." if is_open else "this guide was closed.")
            self.cut_off()
            self.guide, self.is_whole = None, True
        return self.whole(board, picture, columns, lines)

    def framed(self, picture, columns: int, lines: int, size: int, title: str, colour: str, right: list[Seg],
        body: list, hints, top: int,
    ) -> list[str]:
        """body: a function for each row, which paints `size` less 6 columns and may return areas. hints: gives the
        last row, once it is known what the others hold."""
        left, out = (columns - size) // 2, []
        title = cut(title, size - 6 - cells(right) - len(" close  "))
        self.hits, self.areas = [], []
        top = max(0, min(top, lines - len(body) - 4))

        def rule(first: str, start: list[Seg], end: list[Seg], last: str):
            end = [*end, Seg(" "), Seg(last, colour)] if end else [Seg(last, colour)]
            line = "─" * max(0, size - 1 - cells(start) - cells(end))
            return lambda row: row.put([Seg(first, colour), *start, Seg(line, colour), *end], size)

        def inside(paint):
            def whole_row(row: Painter):
                row.put([Seg("│", colour)], 3)
                areas = paint(row) if paint else row.put([], size - 6)
                row.put([Seg("  "), Seg("│", colour)], 3)
                return areas
            return whole_row
        rows = [rule("╭", [Seg("─ ", colour), Seg(title + " ", colour, True)],
                     [*right, Seg(" "), chip("close", "shut")], "╮"), inside(None), *map(inside, body), inside(None),
                lambda row: rule("╰", [Seg("─ ", colour), Seg(("Esc close" if self.is_hidden else hints()) + " ", DIM)], [], "╯")(row)]
        for y in range(lines):
            if not top <= y < top + len(rows):
                out.append(picture.cut(y, 0, columns))
                self.hits.append([(0, columns, ("shut",))])
                self.areas.append([])
                continue
            row = Painter(self.hover, self.selected, ground=WINDOW, x=left)
            areas = rows[y - top](row)
            out.append(picture.cut(y, 0, left) + "".join(row.out) + picture.cut(y, left + size, columns))
            self.hits.append([(0, left, ("shut",)), *row.hits, (left + size, columns, ("shut",))])
            self.areas.append(areas if isinstance(areas, list) else [])
        return out

    def news(self, columns: int, room: int) -> list:
        """What the Tray itself has to say, as rows for the top of the window: as many as leave the rest of it
        a row. Without even that, no key acts on what he can't see."""
        if room < 1:
            self.is_hidden = True
            self.hide()
        lines = self.bands(self.board, columns)[:max(0, room - 2)]
        return [lambda row, line=line: row.line(line, columns) for line in [*lines, *([Line([])] if lines else [])]]

    @staticmethod
    def width_in(columns: int, widest: int) -> int:
        return min(widest, columns - 6 if columns >= 70 else columns - 2)

    # ---- the whole Tray
    def lane_boxes(self, board: dict, columns: int) -> list[Box]:
        """A box for each lane that has something, where the pane has one for all."""
        out = []
        for lane in self.lanes_shown(board):
            dialog, name = self.dialogs.get(lane["lane"]), lane["lane"]
            body = [Line([Seg(dialog.long, YELLOW)])] if dialog else []
            for part in (self.begun_notes(lane["items"], columns), self.for_him(lane["items"], columns), self.checked_rows(lane["items"], name, columns)):
                body += [*([Line([])] if body and part else []), *part]
            if body:
                count = len(needs_him(lane["items"])) + bool(dialog)
                out.append(Box(f"lane {name}", body, PURPLE, clean(name), count))
        if (more := self.lanes - len(out)) > 0:
            text = f"{more} more lane{'s' if more > 1 else ''}, nothing for you"
            out.append(Box("rest", [Line([Seg(text, DIM)])]))
        return out

    def whole(self, board: dict, picture, columns: int, lines: int) -> list[str]:
        size = self.width_in(columns, WIDEST)
        is_two = size >= TWO
        each = (size - 6 - GAP) // 2 if is_two else size - 6
        boxes = self.content(board, each - 4) or [Box("none", [Line([Seg("Nothing for you right now.", DIM)])])]
        tall = [len(box.body) + 3 for box in boxes]
        split = min(range(1, len(boxes) + 1), key=lambda n: max(sum(tall[:n]), sum(tall[n:]))) if is_two else len(boxes)
        halves = [half for half in (boxes[:split], boxes[split:]) if half]
        self.stops, self.heights, columns_of = [], {}, []
        top = picture.bar_rows + 1 if lines > 30 else 0
        news = self.news(size - 6, lines - top - 6)  # a box has a rim
        room = max(1, lines - top - 4 - len(news))
        for key, half in zip(("left", "right"), halves):
            rows: list = []
            for box in half:
                rows += [lambda row: row.put([], each)] if rows else []
                self.find_stops(Box(key, box.body), len(rows) + bool(box.colour), box.key)
                rows += self.box_rows(box, len(box.body), 0, each)
            self.heights[key] = min(len(rows), room), len(rows)
            columns_of.append((key, rows))
        self.settle()
        shown = max(size for size, _ in self.heights.values())

        def paint(n: int):
            def row_of(row: Painter):
                start, areas = row.x, []
                for m, (key, rows) in enumerate(columns_of):
                    if m:
                        row.put([], GAP)
                    at = n + self.offsets[key]
                    areas.append((row.x, row.x + each, key))
                    rows[at](row) if at < len(rows) and n < self.heights[key][0] else row.put([], each)
                row.put([], size - 6 - (row.x - start))
                return areas
            return row_of
        name = clean(board["lane"])
        return self.framed(picture, columns, lines, size, "Lead" if name == "lead" else name, "#DCDFE4", self.more(),
                           [*news, *(paint(n) for n in range(shown))], lambda: self.hints(size - 6), top)

    def hints(self, columns: int) -> str:
        if self.is_talking:
            return SILENT
        guide = self.only_guide() if self.typing_on() is None else None
        if guide and self.in_sight(step := self.step_of(guide)):
            keys = trayguide.keys(step, guide["steps"], True)
            return self.keys_of(["Tab box", *keys, *(["u undo"] if self.last_did() and not self.is_chosen() and "u undo" not in keys else [])], columns)
        text = super().hints(columns).replace("w width", "Esc close")
        if not self.selected and self.typing_on() is None and self.is_free_to_undo():
            return self.keys_of([text.replace(" · Esc close", ""), "u undo"], columns)
        return text if "Esc" in text or width(text) + 12 > columns else f"{text} · Esc close"

    def more(self) -> list[Seg]:
        said = [f"↓{there - size - self.offsets[key]}" if self.offsets[key] < there - size else f"↑{self.offsets[key]}"
                for key, (size, there) in self.heights.items() if there > size]
        return [Seg(f" {' and '.join(said)} more", DIM)] if said else []

    def settle(self) -> None:
        """Scrolling, and what he is at, once it is known what there is."""
        self.scroll()
        if not self.stop_of(("typing", self.field)):
            self.cut_off()
        self.deselect_hidden()

    # ---- a guide
    def guide_window(self, guide: dict, picture, columns: int, lines: int) -> list[str]:
        steps, here = guide["steps"], self.step_of(guide)
        size = self.width_in(columns, WIDEST_GUIDE)
        listed = LIST if size >= WITH_LIST else 0
        page = size - 6 - (listed + 5 if listed else 0)
        rows = trayguide.steps_list(self, guide, listed) if listed else []
        pages = {s["id"]: trayguide.step_page(self, s, steps, page, not listed) for s in steps}
        body, foot = pages[here["id"]]
        # as tall as the tallest step, so that it keeps its size from one to the next
        tall = max(len(rows), *(len(top) + 1 + len(end) for top, end in pages.values()))
        top = picture.bar_rows + 2 if lines > 30 else 0
        if lines - top - 4 - len(foot) - len(self.bands(self.board, size - 6)) < LOW:
            body, foot = trayguide.step_page(self, here, steps, page, not listed, True)
        news = self.news(size - 6, lines - top - 4 - len(foot))
        shown = max(len(foot) + 1, min(tall, lines - top - 4 - len(news)))
        self.stops, self.heights = [], {"step": (shown - len(foot), len(body))}
        if self.is_led:
            self.offsets["step"], self.is_led = 0, False
            at = next((n for n, row in enumerate(rows) if row.target == ("step", here["id"])), 0)
            self.offsets["list"] = max(at - shown + 2, min(self.offsets.get("list", 0), at - 2))
        if listed:
            self.heights["list"] = shown, len(rows)
        self.find_stops(Box("step", body))
        self.settle()
        line = Seg("│", mix(WINDOW, WHITE, 0.18))

        def paint(n: int):
            def row_of(row: Painter):
                areas = []
                if listed:
                    at = n + self.offsets["list"]
                    areas.append((row.x, row.x + listed, "list"))
                    row.line(rows[at] if at < len(rows) else Line([]), listed)
                    row.put([Seg("  "), line], 5)
                room = shown - len(foot)
                at = n + self.offsets["step"]
                areas.append((row.x, row.x + page, "step"))
                row.line(foot[n - room] if n >= room else body[at] if at < len(body) else Line([]), page)
                return areas
            return row_of
        title = f"{clean(self.author(guide))}: {clean(guide['title'])}"
        count = [] if listed else [Seg(f"{trayguide.progress(steps)} ", DIM)]
        return self.framed(picture, columns, lines, size, title, YELLOW, [*count, *self.more()],
                           [*news, *(paint(n) for n in range(shown))], lambda: self.guide_hints(here, steps, size - 6), top)

    def guide_hints(self, step: dict, steps: list[dict], columns: int) -> str:
        if self.cut is not None:
            return "your words are kept · Esc stop writing"
        if self.field is not None:
            return "Enter sends · Esc keeps it for later"
        if self.is_talking:
            return SILENT
        keys = ["↑↓ step", *(["space tick"] if self.selected and self.selected[0] == "part" else []),
                *trayguide.keys(step, steps, True)]
        return self.keys_of(keys, columns)

    @staticmethod
    def keys_of(keys: list[str], columns: int) -> str:
        text = " · ".join([*keys, "Esc close"])
        while width(text) > columns and len(keys) > 1:  # Esc has to stay
            keys.pop()
            text = " · ".join([*keys, "Esc close"])
        return text
