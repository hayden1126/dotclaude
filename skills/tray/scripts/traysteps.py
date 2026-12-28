"""The rules of a guide's steps: which are done, which are paused, and what a command reads once the
values he gave are filled in. The store refuses by them and the drawings show them.

A step is an item as traystore.board hands it over, with what its events say of it (`facts`). None of
that is stored, so it can't disagree with what happened."""
import json
import re

# What of his a command may be filled with. He runs it in a shell, so a value with anything in it that a
# shell acts on goes to the session alone.
PLAIN_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+=-]{0,199}")

# Keys and tokens by the marks their makers give them, the common ones of the hackathon skill's secret-scan.
# limit: a password, or a key with no mark of its own, passes: it looks like any other value.
SECRET = re.compile(
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_\w{22}|\bgl(?:pat|ptt|dt|rt)-[\w-]{16}"
    r"|\b(?:[sr]k_(?:live|test|prod)|whsec)_[A-Za-z0-9]{16}|\bsk-[\w-]{20}|\bAIza[\w-]{35}|\bya29\.[\w-]{20}"
    r"|\bGOCSPX-[\w-]{20}|\bxox[abeoprs]-[\w-]{10}|\bxapp-[\w-]{10}|\b(?:gsk|r8|npm)_[A-Za-z0-9]{20}|\bhf_[A-Za-z0-9]{30}"
    r"|\bSG\.[\w-]{16,}\.[\w-]{16}|\bsbp_[a-f0-9]{40}|\bsb_secret_[\w-]{16}|\bdo[por]_v1_[a-f0-9]{40}"
    r"|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY")


NO_SECRETS = "that looks like a key or a token, and those never go on the Tray. It wasn't kept"

NAME = r"<[A-Za-z][A-Za-z0-9 _-]{0,38}>"  # of a placeholder
ANSWERS = ("edited", "reply", "again", "closed")  # what a session does that settles what he said of a step


def facts(events: list, name) -> dict:
    """What a step's events say of it, oldest first. `wrong`: he says so, and the session hasn't answered.
    `asked`: he waits for an answer, and may go on. `again`: why it has to be done once more, or "".
    `was`: its details before the session changed them, until he has done something on the new ones.
    `talk`: (who, text). `at`: when a session last wrote it. `seq`: his last tick or answer.
    name: how a lane is called."""
    wrong = asked = False
    again, was, talk, at, seq = "", None, [], 0.0, 0
    for e in events:
        what, text = e["what"], e["data"] or ""
        if e["actor"] == "Hayden":
            was = None
            wrong = what == "problem" or wrong and what != "fine"
            asked = asked or what in ("question", "failed")
            if what in ("tick", "answer", "value"):
                seq = e["seq"]
            if what in ("problem", "failed", "question", "note"):
                talk.append(("Hayden", text or NO_WORDS.get(what, "")))
        elif what in ANSWERS:
            wrong = asked = False
            if what == "reply":
                talk.append((name(e["actor"]), text))
            elif what == "again":
                again = text
            elif what == "edited":
                was = json.loads(text) if was is None and text else was
                again = again if e["was"] == "open" else ""  # it had been done once more
        if what in ("added", "edited", "reply", "again"):
            at = e["t"]
    return {"wrong": wrong, "asked": asked, "again": again, "was": was or None, "talk": talk, "at": at,
            "seq": seq or max((e["seq"] for e in events), default=0)}


NO_WORDS = {"problem": "This looks wrong.", "failed": "It didn't work."}


def flaw(steps: list[dict]) -> str:
    """What is wrong with how a guide's steps refer to each other, or "". steps: also the closed ones, which
    an older `needs` may still name."""
    needs = {s["id"]: s["body"].get("needs", []) for s in steps}
    for step in steps:
        if strange := [n for n in needs[step["id"]] if n not in needs]:
            return f"needs names T{strange[0]}, which is no step of this guide"
        todo, seen = list(needs[step["id"]]), set()
        while todo:
            if (at := todo.pop()) == step["id"]:
                return "needs goes round in a circle"
            if at not in seen:
                seen.add(at)
                todo += needs[at]
    names = [s["body"]["fills"] for s in steps if s["state"] != "closed" and "fills" in s["body"]]
    for n, name in enumerate(names):
        if any(name in other for other in names[:n] + names[n + 1:]):
            return f"fills must differ from step to step, and two have {name}"
    gone = {s["body"]["fills"] for s in steps if s["state"] == "closed" and "fills" in s["body"]} - {*names}
    for step in steps:
        if step["state"] != "closed" and (left := gone & {*named_in(step)}):
            return f"copy: T{step['id']} has {min(left)}, and the step that filled it is withdrawn"
    return ""


def named_in(step: dict) -> list[str]:
    """What looks like a placeholder in a step's commands."""
    return re.findall(NAME, "\n".join(blocks(step["body"])))


def is_done(step: dict) -> bool:
    return step["state"] in ("ticked", "answered")


def is_finished(steps: list[dict]) -> bool:
    return bool(steps) and all(map(is_done, steps))


def progress(steps: list[dict]) -> str:
    return f"{sum(map(is_done, steps))} of {len(steps)} done"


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


def why_paused(step: dict, steps: list[dict]) -> str:
    """What he is told when he wants to do it all the same, or ""."""
    if step["wrong"]:
        return "it is being checked. Don't do it yet"
    held = held_by(step, steps)
    return f"it waits on step {number(held, steps)}" if held else ""


def is_paused(step: dict, steps: list[dict]) -> bool:
    return step["wrong"] or held_by(step, steps) is not None


def is_checked(step: dict, steps: list[dict]) -> bool:
    """Whether the session has to do something before he can go on with it: he called it wrong, or one it
    builds on. One that waits on a step to be done again waits on him."""
    held = held_by(step, steps)
    return step["wrong"] or held is not None and held["wrong"]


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
    """What there is to copy, one by one. An empty one is none, though a store may still hold it."""
    copy = body.get("copy", [])
    return [command for command in ([copy] if isinstance(copy, str) else copy) if command.strip()]
