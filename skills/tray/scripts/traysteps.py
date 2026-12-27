"""The rules of a guide's steps: which are done, which are paused, and what a command reads once the
values he gave are filled in. The store refuses by them and the drawings show them.

A step is an item as traystore.board hands it over, with what its events say of it: `wrong` (he says so
and the session hasn't answered), `asked` (he waits for an answer, and may go on), `again` (why it has
to be done once more, or ""), `talk`, `was` and `written`. None of these is stored."""
import re

# What of his a command may be filled with. He runs it in a shell, so a value with anything in it that a
# shell acts on goes to the session alone.
PLAIN_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+=-]{0,199}")


def is_done(step: dict) -> bool:
    return step["state"] in ("ticked", "answered")


def is_finished(steps: list[dict]) -> bool:
    return bool(steps) and all(map(is_done, steps))


def number(step: dict, steps: list[dict]) -> int:
    """What he knows it by: its place among those that are there."""
    return next(n for n, s in enumerate(steps, 1) if s["id"] == step["id"])


def held_by(step: dict, steps: list[dict]) -> dict | None:
    """The step this one waits on: one it builds on, at any depth, that is being checked or has to be
    done again."""
    known = {s["id"]: s for s in steps}
    seen, todo = {step["id"]}, list(step["body"].get("needs", []))
    while todo:
        found = known.get(todo.pop(0))
        if not found or found["id"] in seen:
            continue
        if found["wrong"] or found["again"] and not is_done(found):
            return found
        seen.add(found["id"])
        todo += found["body"].get("needs", [])
    return None


def is_paused(step: dict, steps: list[dict]) -> bool:
    return step["wrong"] or held_by(step, steps) is not None


def current(steps: list[dict]) -> dict | None:
    """The one to do now: what has to be done again first, then the next he can do. None: all are done."""
    left = [s for s in steps if not is_done(s)]
    free = [s for s in left if not is_paused(s, steps)]
    return next((s for s in free if s["again"]), None) or next(iter(free or left), None)


def waits_on_him(steps: list[dict]) -> bool:
    """Whether he can do anything in the guide. One whose open steps all wait on the session has nothing
    for him."""
    return any(not is_done(s) and not is_paused(s, steps) for s in steps)


def values(steps: list[dict]) -> dict[str, tuple[dict, str | None]]:
    """Each placeholder with its step, and what he gave there: None before he has."""
    return {s["body"]["fills"]: (s, s["answer"]) for s in steps if s["body"].get("fills")}


def filled(command: str, steps: list[dict]) -> tuple[str, str]:
    """The command with his values in it, and why it can't be copied as it is, or ""."""
    why = ""
    for name, (step, value) in values(steps).items():
        if name not in command:
            continue
        if value is None:
            why = why or f"needs step {number(step, steps)}"
        elif PLAIN_VALUE.fullmatch(value):
            command = command.replace(name, value)
        else:
            why = why or "ask for it"
    return command, why


def blocks(body: dict) -> list[str]:
    """What there is to copy, one by one."""
    copy = body.get("copy", [])
    return [copy] if isinstance(copy, str) else list(copy)
