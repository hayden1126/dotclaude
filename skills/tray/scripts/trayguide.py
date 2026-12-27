"""How a guide looks: folded to a row, open at one step in the Tray, and as the two halves of its window.

Everything takes the view it is drawn for (trayview.View): its icons, its ground, what is unfolded and
what he is typing. traysteps.py has the rules."""
import traysteps
from traydraw import (
    BLUE, DIM, GREEN, LINK, PAGE, RED, TEXT, WHITE, YELLOW, Line, Seg, body_text, cells, chip, chop,
    clean, code_of, in_a_row, mix, spread, wrap,
)
from trayterm import width

TEXT_MAX = 92  # columns of running text: longer lines are hard to read
# What he can say of a step, by the act the store knows it by: the button, and what stands over the field.
SAYS = {"failed": ("didn't work", "Paste what you saw instead"),
        "problem": ("looks wrong", "What looks wrong? Leave it empty to have it checked"),
        "question": ("ask", "Your question goes with this step attached")}


def ago(seconds: float) -> str:
    for size, name in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{int(seconds // size)} {name} ago"
    return "just now"


def band(view, lead: str, colour: str, text: str, columns: int, indent: int) -> list[Line]:
    """A line to act on or to check against, as a tinted row, so that it never reads as one more
    instruction."""
    out = []
    for n, row in enumerate(wrap(lead + text, columns - indent - 3)):
        first = lead if n == 0 else ""
        out.append(Line([Seg("▌ ", colour), Seg(first, colour, True), Seg(row[len(first):], TEXT)],
                        back=mix(view.ground, colour, 0.2), indent=indent))
    return out


def flag(step: dict, steps: list[dict]) -> Seg | None:
    """What a step's row says of it at the right."""
    if step["wrong"]:
        return Seg("checking", RED)
    if traysteps.is_done(step):
        return None
    if step["again"]:
        return Seg("do again", YELLOW)
    if held := traysteps.held_by(step, steps):
        return Seg(f"waits on {traysteps.number(held, steps)}", DIM)
    if step["asked"]:
        return Seg("asked", BLUE)
    return Seg("changed", YELLOW) if step["was"] else None


def last_done(steps: list[dict]) -> dict | None:
    return max(filter(traysteps.is_done, steps), key=lambda s: s["seq"], default=None)


def step_row(view, step: dict, steps: list[dict], is_here: bool, columns: int, indent: int) -> Line:
    done = traysteps.is_done(step)
    if step is last_done(steps) and not is_here:
        right = [chip(view.icons.undo, "undo", step["id"])]
    else:
        right = [said] if (said := flag(step, steps)) else []
    size = width(str(len(steps)))
    return Line(spread(
        [Seg(" " * indent), Seg(f"{view.icons.done} " if done else "  ", GREEN),
         Seg(f"{traysteps.number(step, steps):>{size}} ", YELLOW if is_here else DIM, is_here),
         Seg(clean(step["title"]), WHITE if is_here else DIM if done else TEXT, is_here)], right, columns),
        ("step", step["id"]))


# ---- one step, whole --------------------------------------------------------------------------
def commands(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[list[Line]]:
    """Each command as a block of its own, with a button of its own. One that can't be run now has none."""
    out, was = [], None if traysteps.is_done(step) or not step["was"] else traysteps.blocks(step["was"])
    is_paused = traysteps.is_paused(step, steps)
    code = code_of(view.ground)
    names = [name for name, (_, value) in traysteps.values(steps).items() if value is None]
    for n, command in enumerate(traysteps.blocks(step["body"])):
        text, why = traysteps.filled(command, steps)
        target = ("copy", step["id"], n)
        back = code if was is None or command in was else mix(code, YELLOW, 0.2)
        right = [] if is_paused else [Seg(why, YELLOW)] if why else [
            chip("copied", *target, colour=GREEN) if view.is_copied == target else chip("copy", *target)]
        room = columns - indent - 3 - (cells(right) or len("copied") + 2)
        rows = []
        for m, row in enumerate(folded(text, room)):
            segs = [Seg("│ ", YELLOW)]
            for part in split_at(row, names):
                segs.append(Seg(part, YELLOW if part in names else DIM if is_paused else WHITE))
            rows.append(Line(spread(segs, right if m == 0 else [], columns - indent),
                             None if is_paused or why else target, back, indent))
        out.append(rows)
    return out


def folded(text: str, columns: int) -> list[str]:
    """A command in rows. A long line breaks after a blank where there is one in the row's second half, with
    nothing left out, so that a word is cut only when it has to be. In a pane that he dragged very small,
    each row still takes a character, or this would never end."""
    out, columns = [], max(1, columns)
    for line in text.splitlines() or [""]:
        line = clean(line)
        while len(line) > columns * 4 or width(line) > columns:
            row = chop(line[:columns * 4], columns)[0]  # not all that is left, each time
            if (at := row.rfind(" ") + 1) > len(row) // 2:
                row = row[:at]
            out.append(row)
            line = line[len(row):]
        out.append(line)
    return out


HIS_ROWS = 8  # of a text of his, such as a log he pasted, so that the answer to it stays in sight


def split_at(text: str, names: list[str]) -> list[str]:
    parts = [text]
    for name in names:
        parts = [bit for part in parts for n, piece in enumerate(part.split(name))
                 for bit in ([name] if n else []) + [piece]] if name else parts
    return [part for part in parts if part]


def talk(view, step: dict, columns: int, indent: int) -> list[Line]:
    """What he and the session said about it."""
    out = []
    for who, text in step["talk"]:
        name, colour = ("You: ", GREEN) if who == "Hayden" else (f"{clean(who)}: ", BLUE)
        rows = wrap(name + text, columns)
        shown = HIS_ROWS if who == "Hayden" and len(rows) > HIS_ROWS + 1 else len(rows)
        for n, row in enumerate(rows[:shown]):
            lead = name if n == 0 else ""
            out.append(Line([Seg(" " * indent), Seg(lead, colour, True), Seg(row[len(lead):])]))
        if shown < len(rows):
            out.append(Line([Seg(f"{' ' * indent}{len(rows) - shown} more rows of yours, which the session has", DIM)]))
    if step["asked"] and not step["wrong"]:
        out.append(Line([Seg(f"{' ' * indent}{clean(view.author(step))} is reading it. You can go on.", DIM)]))
    return out


def step_groups(view, step: dict, steps: list[dict], columns: int, indent: int = 0) -> list[list[Line]]:
    """The step from top to bottom, in groups that belong together, without its buttons."""
    body, pad, room = step["body"], " " * indent, min(columns - indent, TEXT_MAX)
    held, is_done = traysteps.held_by(step, steps), traysteps.is_done(step)
    out: list[list[Line]] = [[]]
    if step["wrong"]:
        out[0] += band(view, "Paused. ", RED, f"{clean(view.author(step))} is checking this step. Don't do it yet.",
                       columns, indent)
    elif held:
        why = "That one is being checked." if held["wrong"] else "That one has to be done again first."
        out[0] += band(view, f"Waits on step {traysteps.number(held, steps)}. ", YELLOW, why, columns, indent)
    if step["again"] and not is_done:
        out[0] += band(view, "Do this again. ", YELLOW, step["again"], columns, indent)
    if text := body_text(step, "stop"):
        out.append(band(view, "Stop if ", RED, text, columns, indent))
    if text := body_text(step, "text"):
        out.append([Line([Seg(pad + row)]) for row in wrap(text, room)])
    parts = []
    for part in body.get("parts", []):
        is_on = is_done or part in step["parts"]
        box = Seg(f"{view.icons.done if is_on else view.icons.box} ", GREEN if is_on else YELLOW, True)
        parts += [Line([Seg(pad), Seg("  ") if n else box, Seg(row, DIM if is_on else TEXT)],
                       ("part", step["id"], part)) for n, row in enumerate(wrap(part, room - 2))]
    out.append(parts)
    if step["was"] and not is_done:
        out.append([Line([Seg(pad + "  " + row, DIM)]) for old in traysteps.blocks(step["was"])
                    if old not in traysteps.blocks(body)
                    for row in folded("was: " + traysteps.filled(old, steps)[0], room - 2)])
    out += commands(view, step, steps, columns, indent)
    if "file" in body:
        out.append(file_rows(view, step, steps, columns, indent))
    if text := body_text(step, "see"):
        out.append(band(view, "You should see ", GREEN, text, columns, indent))
    out.append(talk(view, step, room, indent))
    out.append(fields(view, step, steps, columns, indent))
    return [group for group in out if group]


def file_rows(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    seen, target = view.files.get(step["id"]), ("copy", step["id"], None)
    can_copy = not (traysteps.blocks(step["body"]) or traysteps.is_paused(step, steps))
    right = [chip("copied", *target, colour=GREEN) if view.is_copied == target else chip("copy", *target)] \
        if can_copy else []
    rows = chop(seen.label if seen else body_text(step, "file"), columns - indent - cells(right) - 1)
    return [Line(spread([Seg(" " * indent), Seg(row, LINK)], right if n == 0 else [], columns),
                 target if can_copy else None) for n, row in enumerate(rows)]


def fields(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    """Where he types: the value the step asks for, or what he says of it once he has begun."""
    indent = max(indent, 1)  # the pencil's box starts in the cell before
    pad, out = " " * indent, []
    writes = view.doing if view.field == step["id"] else None
    for act, (_, hint) in SAYS.items():
        if act == writes or writes is None and view.draft(step, act):
            out += [Line([Seg(pad + hint, DIM)]), *view.typing_rows(step, columns, indent, act)]
    if writes:  # that field alone, and the others are back once he is done with it
        return out
    if step["body"].get("ask") and not traysteps.is_done(step) and (
            writes == "" or view.draft(step) or not traysteps.is_paused(step, steps)):
        return [*out, *view.typing_rows(step, columns, indent)]
    if view.draft(step):  # a value no field is for now: nothing asks for one any more, or a different one was given
        out += [line._replace(target=None) for line in view.unsent_rows(step, columns, indent, [""])]
    if step["body"].get("ask") and step["answer"]:
        out.append(Line([Seg(f"{pad}{view.icons.done} ", GREEN), Seg(in_a_row(step["answer"]), WHITE)]))
    return out


def buttons(view, step: dict, steps: list[dict], columns: int, indent: int = 0) -> list[Line]:
    here, is_paused = step["id"], traysteps.is_paused(step, steps)
    if traysteps.is_done(step):
        now = traysteps.current(steps)
        row = [chip("undo", "undo", here)]
        if now and not view.is_window:
            row.append(chip(f"back to step {traysteps.number(now, steps)}", "step", now["id"]))
    else:
        row = []
        if not (is_paused or step["body"].get("ask")):
            row.append(Seg(" done ", PAGE, True, ("tick", here), GREEN))
        for act, (name, _) in SAYS.items():
            if act == "question" or act == "failed" and not is_paused or act == "problem" and not step["wrong"]:
                row.append(chip(name, "say", act, here))
        if step["wrong"]:
            row.insert(0, chip("it's fine", "fine", here))
    lines: list[list[Seg]] = [[]]
    for button in row:
        if lines[-1] and indent + cells(lines[-1]) + 1 + cells([button]) > columns:
            lines.append([])
        lines[-1] += [*([Seg(" ")] if lines[-1] else []), button]
    return [Line([Seg(" " * indent), *segs]) for segs in lines]


def keys(step: dict, steps: list[dict], is_window: bool = False) -> list[str]:
    """What the letters do on it, the most useful first."""
    is_done, is_paused = traysteps.is_done(step), traysteps.is_paused(step, steps)
    out = []
    if not is_done:
        out += [*([] if is_paused or step["body"].get("ask") else ["d done"]),
                *([] if is_paused else ["p didn't work"]),
                "l it's fine" if step["wrong"] else "l looks wrong", "a ask"]
    if traysteps.blocks(step["body"]) and not is_paused:
        out.append("c copy")
    return [*out, "u undo"] if is_done or is_window and last_done(steps) else out


# ---- in the Tray ------------------------------------------------------------------------------
def progress(steps: list[dict]) -> str:
    return f"{sum(map(traysteps.is_done, steps))} of {len(steps)}"


def rows(view, guide: dict, columns: int, indent: int = 0) -> list[Line]:
    """The guide as an item of the Tray: a row, and under it only the step he is at."""
    steps, target = guide["steps"], ("open", guide["id"])
    is_open, is_done = view.is_open(target), traysteps.is_finished(steps)
    right = [Seg(f"{'checking' if is_done else progress(steps)} ", DIM), *view.expand_chip(guide["id"])]
    box = Seg(f"{view.icons.done if is_done else view.icons.box} ", GREEN if is_done else YELLOW, True)
    room = columns - indent - 4 - cells(right) - 1
    title = wrap(guide["title"], room)
    back = mix(view.ground, YELLOW, 0.24) if guide["new"] else None
    out = [Line(spread([Seg(" " * indent), Seg("  ") if n else box,
                        Seg("  " if n else f"{view.fold(is_open)} ", DIM),
                        Seg(text, DIM if is_done else TEXT, not is_done)], [] if n else right, columns), target, back)
           for n, text in enumerate(title)]
    if not is_open or not steps:
        return out
    here = view.step_of(guide)
    at, prev = steps.index(here), last_done(steps)
    if prev and (prev is here or steps.index(prev) > at):
        prev = None
    before = [s for s in steps[:at] if s is not prev]
    left = sum(not traysteps.is_done(s) for s in before)
    out += part(view, guide, "before", before, f"earlier, {f'{left} not done' if left else 'all done'}", columns, indent)
    if prev:
        out.append(step_row(view, prev, steps, False, columns, indent + 2))
    out.append(Line([]))
    out += head(view, here, steps, columns, indent + 2)
    out += [line for group in step_groups(view, here, steps, columns, indent + 4) for line in group]
    out += [Line([]), *buttons(view, here, steps, columns, indent + 4), Line([])]
    out += part(view, guide, "after", steps[at + 1:], "after this", columns, indent)
    if then := body_text(guide, "then"):
        out += [Line([Seg(" " * (indent + 2) + row, DIM)])
                for row in wrap(f"Then {clean(view.author(guide))}: {then}", columns - indent - 2)]
    return out


def part(view, guide: dict, which: str, steps: list[dict], text: str, columns: int, indent: int) -> list[Line]:
    """The steps before or after the open one, folded into a row."""
    if not steps:
        return []
    target = ("fold", guide["id"], which)
    is_open = view.is_open(target)
    out = [Line([Seg(f"{' ' * (indent + 2)}{view.fold(is_open)} ", DIM), Seg(f"{len(steps)} {text}", DIM)], target)]
    if is_open:
        out += [step_row(view, s, guide["steps"], False, columns, indent + 2) for s in steps]
    return out


def head(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    """Its number and title, and how old its text is: beside it, or under it where that doesn't fit."""
    mark = f"{view.icons.done} " if traysteps.is_done(step) else ""
    lead = f"{traysteps.number(step, steps)} "
    room = columns - indent - width(mark + lead)
    title, when = wrap(step["title"], room), f"written {ago(step['written'])}"
    is_beside = len(title) == 1 and width(title[0]) + 2 + width(when) <= room
    out = []
    for n, row in enumerate(title):
        first = [Seg(mark, GREEN), Seg(lead, WHITE, True)] if n == 0 else [Seg(" " * width(mark + lead))]
        out.append(Line(spread([Seg(" " * indent), *first, Seg(row, WHITE, True)],
                               [Seg(when, DIM)] if is_beside else [], columns), ("at", step["id"])))
    if not is_beside:
        out.append(Line([Seg(" " * (indent + width(mark + lead)) + when, DIM)]))
    return out


# ---- in its window ----------------------------------------------------------------------------
def steps_list(view, guide: dict, columns: int) -> list[Line]:
    """The left half: how far he is, every step, and what the session does after the last."""
    steps, here = guide["steps"], view.step_of(guide)
    count = f"{progress(steps)} done"
    bar = columns - len(count) - 2
    full = round(bar * sum(map(traysteps.is_done, steps)) / len(steps))
    out = [Line([Seg(count + "  ", WHITE, True), Seg("━" * full, GREEN),
                 Seg("━" * (bar - full), mix(view.ground, WHITE, 0.18))]), Line([])]
    for step in steps:
        row = step_row(view, step, steps, step is here, columns - 2, 0)
        lead = Seg("▌", YELLOW) if step is here else Seg(" ")
        out.append(row._replace(segs=[lead, *row.segs, Seg(" ")],
                                back=mix(view.ground, YELLOW, 0.2) if step is here else None))
    if then := body_text(guide, "then"):
        out += [Line([]), Line([Seg(f" Then {clean(view.author(guide))}", BLUE, True)])]
        out += [Line([Seg(f" {row}", DIM)]) for row in wrap(then[:1].upper() + then[1:], columns - 2)]
    return out


def step_page(view, step: dict, steps: list[dict], columns: int) -> tuple[list[Line], list[Line]]:
    """The right half: what scrolls, and the buttons, which stay."""
    top = head(view, step, steps, columns, 0)
    for group in step_groups(view, step, steps, columns):
        top += [Line([]), *group]
    rule = Line([Seg("─" * columns, mix(view.ground, WHITE, 0.18))])
    return top, [rule, *buttons(view, step, steps, columns)]
