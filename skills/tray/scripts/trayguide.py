"""How a guide looks: folded to a row, open at one step in the Tray, and as the two halves of its window.

Everything takes the view it is drawn for (trayview.View): its icons, its ground, what is unfolded and
what he is typing. traysteps.py has the rules."""
import traysteps
from traydraw import (
    BLUE, DIM, GREEN, LINK, PAGE, RED, TEXT, WHITE, YELLOW, Line, Seg, body_text, cells, chip, chop,
    clean, code_of, cut, in_a_row, mix, spread, wrap,
)
from trayterm import width

TEXT_MAX = 92  # columns of running text: longer lines are hard to read
LABELS = 10    # columns of the labels at the left of a step, and the fewest that it has with them beside its text
WITH_LABELS = 30
OLD = 86400    # seconds after which a step says how long ago it was written: by then it may be out of date
# What he can say of a step, by the act the store knows it by: the button, and what stands over the field.
SAYS = {"failed": ("didn't work", "Paste what you saw instead"),
        "problem": ("looks wrong", "What looks wrong? Leave it empty to have it checked"),
        "question": ("ask", "Your question goes with this step attached")}


def ago(seconds: float) -> str:
    for size, name in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{int(seconds // size)} {name} ago"
    return "just now"


def labelled(label: str, rows: list[Line], at: int, colour: str = DIM) -> list[Line]:
    """Rows of a step with what they are at their left, where there is room for it, or else above them. They have been
    drawn with blanks up to their text."""
    if not rows:
        return []
    first, *rest = rows
    lead = first.indent or len(first.segs[0].text) - len(first.segs[0].text.lstrip(" "))
    if lead < at + LABELS - 1:
        return [Line([Seg(" " * at), Seg(label, colour, True)]), *rows]
    segs = first.segs if first.indent else [first.segs[0]._replace(text=first.segs[0].text[lead:]), *first.segs[1:]]
    return [first._replace(segs=segs, indent=lead, label=Seg(" " * at + label, colour, True)), *rest]


def texts(text: str, columns: int, indent: int, colour: str = TEXT) -> list[Line]:
    return [Line([Seg(" " * indent), Seg(row, colour)]) for row in wrap(text, min(columns - indent, TEXT_MAX))]


def turn(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    """Whose turn it is, before anything else: his, the session's, or that of a different step."""
    who, talk, held = clean(view.author(step)), step["talk"], traysteps.held_by(step, steps)
    has_answer = bool(talk) and talk[-1][0] != "Hayden"
    lead, colour, text = "Your turn", GREEN, ""
    if step["wrong"]:  # also of a finished one
        lead, colour, text = f"{who}'s turn", YELLOW, "It checks what you wrote. Nothing to do here now."
    elif traysteps.is_finished(steps):
        lead, text = "All done", f"Now it's {who}'s turn."
    elif traysteps.is_done(step):
        lead = "Done"
    elif held:
        lead, colour = f"Waits on step {traysteps.number(held, steps)}", YELLOW
        text = "That one is being checked." if held["wrong"] else "That one has to be done again first."
    elif step["again"]:
        text = f"Do this again: {in_a_row(step['again'])}" + (f" ({who} is reading what you wrote.)" if step["asked"] else "")
    elif step["asked"]:
        text = f"{who} is reading what you wrote. You can go on."
    elif has_answer or step["was"]:
        text = f"{who} {'answered and changed' if has_answer and step['was'] else 'answered' if has_answer else 'changed'}" \
            + (" the step." if step["was"] else ".")
    first, here = [Seg(" " * indent), Seg(f"● {lead}", colour, True)], ("at", step["id"])  # so it shows with the title
    if text and width(f"● {lead}  {text}") <= columns - indent:
        return [Line([*first, Seg(f"  {text}")], here)]
    return [Line(first, here), *(row._replace(target=here) for row in (texts(text, columns, indent + 2) if text else []))]


def flag(step: dict, steps: list[dict]) -> Seg | None:
    """What a step's row says of it at the right, in the colours of whose turn it is."""
    if step["wrong"]:
        return Seg("checking", YELLOW)
    if traysteps.is_done(step):
        return None
    if held := traysteps.held_by(step, steps):
        return Seg(f"waits on {traysteps.number(held, steps)}", DIM)
    if step["again"]:
        return Seg("do again", GREEN)
    if step["asked"]:
        return Seg("asked", DIM)
    return Seg("changed", GREEN) if step["was"] else None


def last_done(steps: list[dict]) -> dict | None:
    return max(filter(traysteps.is_done, steps), key=lambda s: s["seq"], default=None)


def step_row(view, step: dict, steps: list[dict], is_here: bool, columns: int, indent: int) -> Line:
    done = traysteps.is_done(step)
    marks = [flag(step, steps), Seg("not sent", YELLOW) if view.unsent(step) and not is_here else None,
             chip(view.icons.undo, "undo", step["id"]) if done and not is_here else None]
    right = spaced([mark for mark in marks if mark], " ")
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


def talk(view, step: dict, columns: int, at: int, indent: int) -> list[list[Line]]:
    """What he wrote about it last, and the answer. All that came before is folded."""
    said = step["talk"]
    his = max((n for n, (who, _) in enumerate(said) if who == "Hayden"), default=None)
    newest = {n for n in (his, len(said) - 1 if said and said[-1][0] != "Hayden" else None) if n is not None}
    target, out = ("fold", step["id"], "talk"), []
    if len(said) > len(newest):
        is_open = view.is_open(target)
        out.append([Line([Seg(f"{' ' * at}{view.fold(is_open)} {len(said) - len(newest)} earlier", DIM)], target)])
        newest = set(range(len(said))) if is_open else newest
    for n in sorted(newest):
        who, text = said[n]
        rows = texts(text, columns, indent)
        if who == "Hayden" and len(rows) > HIS_ROWS + 1:
            rows, left = rows[:HIS_ROWS], len(rows) - HIS_ROWS
            rows.append(Line([Seg(f"{' ' * indent}{left} more rows of yours, which the session has", DIM)]))
        out.append(labelled("You" if who == "Hayden" else "Answer", rows, at))
    return out


def step_groups(view, step: dict, steps: list[dict], columns: int, at: int = 0) -> list[list[Line]]:
    """The step under its title, in groups that belong together, without its buttons. at: where the labels start."""
    indent = at + (LABELS if columns - at >= WITH_LABELS else 0)
    out = talk(view, step, columns, at, indent)
    is_paused, target = traysteps.is_paused(step, steps), ("fold", step["id"], "step")
    if is_paused:  # nothing to do now, so what he would do is out of the way
        name = f"{'hide' if view.is_open(target) else 'show'} the step"
        out.append([Line([Seg(f"{' ' * at}{view.fold(view.is_open(target))} {name}", DIM)], target)])
    if not is_paused or view.is_open(target):
        out += what_to_do(view, step, steps, columns, at, indent)
    out += fields(view, step, steps, columns, at, indent)  # always: his words are never folded away
    return [group for group in out if group]


def what_to_do(view, step: dict, steps: list[dict], columns: int, at: int, indent: int) -> list[list[Line]]:
    body, pad, room = step["body"], " " * indent, min(columns - indent, TEXT_MAX)
    is_done, out = traysteps.is_done(step), []
    if text := body_text(step, "stop"):
        out.append(labelled("Stop if", texts(text, columns, indent), at, RED))
    do = [texts(text, columns, indent)] if (text := body_text(step, "text")) else []
    parts = []
    for part in body.get("parts", []):
        is_on = is_done or part in step["parts"]
        box = Seg(f"{view.icons.done if is_on else view.icons.box} ", GREEN if is_on else YELLOW, True)
        parts += [Line([Seg(pad), Seg("  ") if n else box, Seg(row, DIM if is_on else TEXT)],
                       ("part", step["id"], part)) for n, row in enumerate(wrap(part, room - 2))]
    do.append(parts)
    old = [Line([Seg(pad), Seg(row, DIM)]) for block in (traysteps.blocks(step["was"]) if step["was"] and not is_done else [])
           if block not in traysteps.blocks(body) for row in folded(traysteps.filled(block, steps)[0], room)]
    paste = commands(view, step, steps, columns, indent)
    do += [] if old else paste
    if "file" in body:
        do.append(file_rows(view, step, steps, columns, indent))
    do = [group for group in do if group]
    out += [labelled("Do", do[0], at), *do[1:]] if do else []
    if old:
        out += [labelled("Was", old, at), *([labelled("Now", paste[0], at), *paste[1:]] if paste else [])]
    if text := body_text(step, "see"):
        out.append(labelled("Check", texts(text, columns, indent), at))
    return out


def file_rows(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    seen, target = view.files.get(step["id"]), ("copy", step["id"], None)
    can_copy = not (traysteps.blocks(step["body"]) or traysteps.is_paused(step, steps))
    right = [chip("copied", *target, colour=GREEN) if view.is_copied == target else chip("copy", *target)] \
        if can_copy else []
    rows = chop(seen.label if seen else body_text(step, "file"), columns - indent - cells(right) - 1)
    return [Line(spread([Seg(" " * indent), Seg(row, LINK)], right if n == 0 else [], columns),
                 target if can_copy else None) for n, row in enumerate(rows)]


def fields(view, step: dict, steps: list[dict], columns: int, at: int, indent: int) -> list[list[Line]]:
    """Where he types: the value the step asks for, or what he says of it once he has begun."""
    indent = max(indent, at + 1)  # the pencil's box starts in the cell before
    pad, out = " " * indent, []
    writes = view.doing if view.field == step["id"] else None
    for act, (_, hint) in SAYS.items():
        if act == writes or writes is None and view.draft(step, act):
            out.append(labelled("You", [*texts(hint, columns, indent, DIM), *view.typing_rows(step, columns, indent, act)], at))
    if writes:  # that field alone, and the others are back once he is done with it
        return out
    if step["body"].get("ask") and not traysteps.is_done(step) and (
            writes == "" or view.draft(step) or not traysteps.is_paused(step, steps)):
        ask = body_text(step, "ask")
        hint = texts(ask, columns, indent, DIM) if writes == "" or view.draft(step) or not view.has_room(ask, columns - indent) else []
        return [*out, labelled("Value", [*hint, *view.typing_rows(step, columns, indent)], at)]
    if view.draft(step):  # a value no field is for now: nothing asks for one any more, or a different one was given
        out.append([line._replace(target=None) for line in view.unsent_rows(step, columns, at, [""])])
    if step["body"].get("ask") and step["answer"]:
        out.append(labelled("Value", [Line([Seg(pad), Seg(f"{view.icons.done} ", GREEN), Seg(in_a_row(step["answer"]), WHITE)])], at))
    return out


def buttons(view, step: dict, steps: list[dict], columns: int, indent: int = 0) -> list[Line]:
    """One to press when all went well, and the rest as words beside it, or under it."""
    here, is_paused, pad = step["id"], traysteps.is_paused(step, steps), Seg(" " * indent)
    if step["wrong"]:
        return in_rows([chip("take it back", "fine", here), chip("write more", "say", "question", here)], columns, indent, " ")
    if traysteps.is_done(step):
        now = traysteps.current(steps)
        back = [chip(f"back to step {traysteps.number(now, steps)}", "step", now["id"])] if now and not view.is_window else []
        return in_rows([chip("undo", "undo", here), *back], columns, indent, " ")
    first = [] if is_paused or step["body"].get("ask") else [Seg("  done  ", PAGE, True, ("tick", here), GREEN)]
    links = [Seg(name, LINK, target=("say", act, here)) for act, (name, _) in SAYS.items()
             if act != "failed" or not is_paused]
    beside = [pad, *first, Seg("   "), *spaced([Seg("not right?", DIM), *links])]
    if first and cells(beside) <= columns:
        return [Line(beside)]
    return [*([Line([pad, *first]), Line([])] if first else []), *in_rows([Seg("not right?", DIM), *links], columns, indent)]


def spaced(segs: list[Seg], gap: str = "  ") -> list[Seg]:
    return [part for n, seg in enumerate(segs) for part in ([Seg(gap)] if n else []) + [seg]]


def in_rows(segs: list[Seg], columns: int, indent: int, gap: str = "  ") -> list[Line]:
    """In as many rows as they need."""
    rows: list[list[Seg]] = []
    for seg in segs:
        if rows and indent + cells(spaced([*rows[-1], seg], gap)) <= columns:
            rows[-1].append(seg)
        else:
            rows.append([seg])
    return [Line([Seg(" " * indent), *spaced(row, gap)]) for row in rows]


def elsewhere(view, here: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    """Where the other steps don't show: those with a text he hasn't sent, to go back to it."""
    return [Line([Seg(" " * indent), Seg(cut(f"not sent on step {traysteps.number(s, steps)}: {in_a_row(text)}", columns - indent), YELLOW)],
                 ("step", s["id"])) for s in steps if s is not here and (acts := view.unsent(s)) and (text := view.draft(s, acts[0]))]


def keys(step: dict, steps: list[dict], is_window: bool = False) -> list[str]:
    """What the letters do on it, the most useful first."""
    is_done, is_paused = traysteps.is_done(step), traysteps.is_paused(step, steps)
    out = []
    if step["wrong"]:
        out += ["l it's fine", "a ask"]
    elif not is_done:
        out += [*([] if is_paused or step["body"].get("ask") else ["d done"]),
                *([] if is_paused else ["p didn't work"]), "l looks wrong", "a ask"]
    if (traysteps.blocks(step["body"]) or "file" in step["body"]) and not is_paused:
        out.append("c copy")
    if is_done or is_window and last_done(steps):
        out.append("u undo")
    return [*out, "a ask"] if is_done and not step["wrong"] else out


# ---- in the Tray ------------------------------------------------------------------------------
def progress(steps: list[dict]) -> str:
    return f"{sum(map(traysteps.is_done, steps))} of {len(steps)}"


def rows(view, guide: dict, columns: int, indent: int = 0) -> list[Line]:
    """The guide as an item of the Tray: a row, and under it only the step he is at."""
    steps, target = guide["steps"], ("open", guide["id"])
    is_done, new = traysteps.is_finished(steps), [Seg("new ", YELLOW, True)] if guide["new"] else []
    if not view.is_open(target) or not steps:
        right = [*new, *([Seg("not sent ", YELLOW)] if any(map(view.unsent, steps)) else []),
                 Seg(f"{'checking' if is_done else progress(steps)} ", DIM)]
        right += window_chip(view, guide, columns - indent - 4 - cells(right) - 1)
        box = Seg(f"{view.icons.done if is_done else view.icons.box} ", GREEN if is_done else YELLOW, True)
        title = wrap(guide["title"], columns - indent - 4 - cells(right) - 1)
        return [Line(spread([Seg(" " * indent), Seg("  ") if n else box, Seg("  " if n else f"{view.fold(False)} ", DIM),
                             Seg(text, DIM if is_done else TEXT, not is_done)], [] if n else right, columns), target)
                for n, text in enumerate(title)]
    here, every = view.step_of(guide), ("fold", guide["id"], "steps")
    right = [Seg(" "), *new, Seg(f"step {traysteps.number(here, steps)} of {len(steps)}", LINK, target=every), Seg(" ")]
    right += window_chip(view, guide, columns - indent - cells(right) - 1)
    title = wrap(guide["title"], columns - indent - cells(right) - 1)
    out = [Line(spread([Seg(" " * indent), Seg(text, DIM)], [] if n else right, columns), target) for n, text in enumerate(title)]
    out.append(Line([Seg(" " * indent), *progress_line(view, steps, columns - indent)]))
    if view.is_open(every):
        out += [step_row(view, s, steps, s is here, columns, indent) for s in steps]
        if then := body_text(guide, "then"):
            out += [Line([]), *texts(f"Then {clean(view.author(guide))}: {then}", columns, indent, DIM)]
    else:
        out += elsewhere(view, here, steps, columns, indent)
    out += [Line([]), *turn(view, here, steps, columns, indent), Line([]), *head(view, here, steps, columns, indent)]
    for group in step_groups(view, here, steps, columns, indent):
        out += [Line([]), *group]
    return [*out, Line([]), *buttons(view, here, steps, columns, indent)]


def window_chip(view, guide: dict, room: int) -> list[Seg]:
    """Opens the guide's window: by its name where the title takes no more rows for it, or else by the icon."""
    name, icon = [chip("window", "window", guide["id"])], view.expand_chip(guide["id"])
    size = lambda right: len(wrap(guide["title"], max(1, room - cells(right))))
    return name if size(name) == size(icon) else icon


def progress_line(view, steps: list[dict], columns: int) -> list[Seg]:
    full = round(columns * sum(map(traysteps.is_done, steps)) / len(steps))
    return [Seg("━" * full, GREEN), Seg("━" * (columns - full), mix(view.ground, WHITE, 0.18))]


def head(view, step: dict, steps: list[dict], columns: int, indent: int) -> list[Line]:
    """Its number and title, and how old its text is once that matters."""
    lead = f"{traysteps.number(step, steps)}. "
    room = columns - indent - width(lead)
    title, when = wrap(step["title"], room), f"written {ago(step['written'])}" if step["written"] >= OLD else ""
    is_beside = when and len(title) == 1 and width(title[0]) + 2 + width(when) <= room
    out = [Line(spread([Seg(" " * indent), Seg(" " * width(lead) if n else lead, WHITE, True), Seg(row, WHITE, True)],
                       [Seg(when, DIM)] if is_beside else [], columns), ("at", step["id"])) for n, row in enumerate(title)]
    return out if is_beside or not when else [*out, Line([Seg(" " * (indent + width(lead)) + when, DIM)])]


# ---- in its window ----------------------------------------------------------------------------
def steps_list(view, guide: dict, columns: int) -> list[Line]:
    """The left half: how far he is, every step, and what the session does after the last."""
    steps, here = guide["steps"], view.step_of(guide)
    count = f"{progress(steps)} done"
    out = [Line([Seg(count + "  ", WHITE, True), *progress_line(view, steps, columns - len(count) - 2)]), Line([])]
    for step in steps:
        row = step_row(view, step, steps, step is here, columns - 2, 0)
        lead = Seg("▌", YELLOW) if step is here else Seg(" ")
        out.append(row._replace(segs=[lead, *row.segs, Seg(" ")],
                                back=mix(view.ground, YELLOW, 0.2) if step is here else None))
    if then := body_text(guide, "then"):
        out += [Line([]), Line([Seg(f" Then {clean(view.author(guide))}", BLUE, True)])]
        out += [Line([Seg(f" {row}", DIM)]) for row in wrap(then[:1].upper() + then[1:], columns - 2)]
    return out


def step_page(view, step: dict, steps: list[dict], columns: int, is_alone: bool, is_low: bool = False,
) -> tuple[list[Line], list[Line]]:
    """The right half: what scrolls, and the buttons, which stay. is_alone: there is no left half. is_low: there are few rows, so what his keys
    act on comes first, and the buttons take no more than they need."""
    title, whose = head(view, step, steps, columns, 0), turn(view, step, steps, columns, 0)
    top = [*title, *whose] if is_low else [*whose, Line([]), *title]
    for group in step_groups(view, step, steps, columns):
        top += [Line([]), *group]
    if is_alone and (others := elsewhere(view, step, steps, columns, 0)):
        top += [Line([]), *others]
    foot = buttons(view, step, steps, columns)
    if is_low:
        return top, [row for row in foot if row.segs]
    return top, [Line([Seg("─" * columns, mix(view.ground, WHITE, 0.18))]), *foot]
