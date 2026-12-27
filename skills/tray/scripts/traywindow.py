"""The big window: the whole Tray, or one guide, in the middle of the tab. It is a tmux popup as big as the
tab, with the dimmed tab drawn behind it (trayback.py), so that a click beside it can close it."""
import trayguide
import traysteps
from traydraw import DIM, PURPLE, WHITE, WINDOW, YELLOW, Line, Painter, Seg, cells, chip, clean, cut, mix
from trayterm import width
from trayview import Box, View, needs_him

WIDEST = 164        # columns of the whole Tray, and
WIDEST_GUIDE = 140  # of a guide
TWO = 110           # columns from which the whole Tray has two columns
LIST = 44           # columns of a guide's steps, where
WITH_LIST = 90      # the window has as many as this
GAP = 3


class WindowView(View):
    ground = WINDOW
    is_window = True

    def __init__(self, settings, is_whole: bool, guide: int | None):
        """is_whole: the whole Tray is open, under the guide if there is one."""
        super().__init__(settings)
        self.is_whole, self.guide = is_whole, guide
        self.areas: list[list[tuple[int, int, str]]] = []  # by row: from, to, what scrolls there

    def starts_open(self, target: tuple) -> bool:
        """All that needs him is unfolded, and what is finished is folded."""
        return target[0] in ("open", "lane")

    def box_at(self, x: int, y: int) -> str | None:
        areas = self.areas[y] if 0 <= y < len(self.areas) else ()
        return next((key for start, end, key in areas if start <= x < end), None)

    # ---- the frame
    def draw(self, board: dict, picture, columns: int, lines: int) -> list[str]:
        guide = self.item(self.guide) if self.guide else None
        return self.guide_window(guide, picture, columns, lines) if guide \
            else self.whole(board, picture, columns, lines)

    def framed(self, picture, columns: int, lines: int, size: int, title: str, colour: str, right: list[Seg],
        body: list, hints: str, top: int,
    ) -> list[str]:
        """body: a function for each row, which paints `size` less 6 columns and may return areas."""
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
                rule("╰", [Seg("─ ", colour), Seg(hints + " ", DIM)], [], "╯")]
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
            for part in (self.for_him(lane["items"], columns), self.checked_rows(lane["items"], name, columns)):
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
        room = lines - top - 4
        for key, half in zip(("left", "right"), halves):
            rows: list = []
            for box in half:
                rows += [lambda row: row.put([], each)] if rows else []
                self.find_stops(Box(key, box.body), len(rows) + bool(box.colour))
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
                           [paint(n) for n in range(shown)], self.hints(size - 6), top)

    def hints(self, columns: int) -> str:
        text = super().hints(columns).replace("w width", "Esc close")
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
        if self.selected and not self.is_shown(self.selected):
            self.selected = None

    # ---- a guide
    def guide_window(self, guide: dict, picture, columns: int, lines: int) -> list[str]:
        steps, here = guide["steps"], self.step_of(guide)
        size = self.width_in(columns, WIDEST_GUIDE)
        listed = LIST if size >= WITH_LIST else 0
        page = size - 6 - (listed + 5 if listed else 0)
        rows = trayguide.steps_list(self, guide, listed) if listed else []
        pages = {s["id"]: trayguide.step_page(self, s, steps, page) for s in steps}
        body, foot = pages[here["id"]]
        # as tall as the tallest step, so that it keeps its size from one to the next
        tall = max(len(rows), *(len(top) + 1 + len(end) for top, end in pages.values()))
        top = picture.bar_rows + 2 if lines > 30 else 0
        shown = min(tall, lines - top - 4)
        self.stops, self.heights = [], {"step": (shown - len(foot), len(body))}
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
                           [paint(n) for n in range(shown)], self.guide_hints(here, steps, size - 6), top)

    def guide_hints(self, step: dict, steps: list[dict], columns: int) -> str:
        if self.field is not None:
            return "Enter sends · Esc keeps it for later"
        is_done, is_paused = traysteps.is_done(step), traysteps.is_paused(step, steps)
        keys = ["↑↓ step"]
        if not is_done:
            keys += [*([] if is_paused or step["body"].get("ask") else ["d done"]),
                     *([] if is_paused else ["p didn't work"]), *([] if step["wrong"] else ["l looks wrong"]), "a ask"]
        if step["body"].get("copy") and not is_paused:
            keys.append("c copy")
        if trayguide.last_done(steps):
            keys.append("u undo")
        text = " · ".join([*keys, "Esc close"])
        while len(text) > columns and len(keys) > 1:  # Esc has to stay
            keys.pop()
            text = " · ".join([*keys, "Esc close"])
        return text
