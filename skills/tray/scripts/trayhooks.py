"""The Tray's two command hooks (hooks/hooks.json, through scripts/tray-hook). They aren't handlers of the
plugin, since Claude Code skips a personal plugin's for these events on a machine with managed settings.

Stop: the check as each reply ends. What waits on Hayden belongs on the Tray, where a tick can reach the
session, and not in a list that scrolls away. A second reply costs him more than a slip does: on the
first day, 3 of 3 that went back came out worse. So one goes back at most once in a turn, what could be
either way passes, and the items a session stops for are marked here.

SessionStart after a compaction: the summary may have dropped what the session was told of its items, a
tick it hadn't dealt with included. So it is told again how each one stands."""
import contextlib
import os
import re
import sqlite3
import sys
from typing import NamedTuple

import traystore


# ---- the check as a reply ends ----------------------------------------------------------------
# A question to him, which the reply asks by listing it: what the session should do or he wants, or one
# that opens the entry. "Open the page and tell me: does it load?" is a step.
QUESTION = re.compile(
    r"\b(?:shall|should|can|may) (?:I|we)\b[^?]*\?|\b(?:do|would|did) you (?:want|like|prefer|mean)\b[^?]*\?"
    r"|^[\W_]*(?:(?:answer|here|in this|this window|no rush|not urgent)\b[^.?:]{0,40}:[\W_]*)?"
    r"(?:which|what|where|when|who|how|do|does|did|is|are|was|has|have|will|would|could)\b[^.?]*\?",
    re.IGNORECASE)
# "Try it and tell me if it works. If it does, do you want more?": a step comes first.
# limit: only these words show one. "Run it. Should I go on?" passes as a question, since other verbs open
# questions as well ("Open question: ...").
STEP_FIRST = re.compile(r"\b(?:tell me|paste)\b[^?]*\.\s[^?]*\?", re.IGNORECASE)
# What a tab is called that holds a shell and no session.
SHELLS = "zsh|bash|fish|sh|shell|terminal"
# "neither holds me up", "no rush": the session names the item and doesn't stop for it.
HOLDS_NOTHING_UP = re.compile(
    r"\b(?:neither|none|nothing|not|don't|doesn't|won't)\b[^.;:,]{0,30}\b(?:hold|block|stop|wait)(?:s|ing)?\b"
    r"|\b(?:no (?:rush|hurry)|not urgent)\b", re.IGNORECASE)


def waiting_entries(reply: str) -> list[str]:
    """The entries of a reply's last Waiting on you list that belong on the Tray: not `nothing`,
    no request for an approval, which stays in the chat, and no question, which the reply asks.
    hooks/stop_check.py reads the list, so the two never disagree on what one is.
    limit: it goes by wording, most of it seen in real replies, and lets through what could be either:
    a value asked for as a question is one. An approval worded otherwise goes back to Claude once,
    with a text that says approvals stay in the chat."""
    if traystore.HOOKS not in sys.path:
        sys.path.insert(0, traystore.HOOKS)
    import stop_check
    act = r"(?:push|merge|deploy|release|publish|delete|drop|remove|spend|buy)"
    drop = re.compile(r"^[\W_]*(?:nothing|none|n/a|neither of (?:these|those|them))\b"
                      r"|\b(?:approv\w*|go-?ahead|your (?:yes|ok|okay|permission|go))\b"
                      r"|\bmay I\b|\bif I may\b|\b(?:(?:can|shall|should) I|want me to) " + act +
                      r"|\bsay[\W_]+(?:yes|go)\b(?! to (?:its|any|each|every)\b)"
                      r"|\byes or no\b(?:[^.:?]*\bto\b|[\W_]*" + act + r"\b)"
                      r"|\bok(?:ay)?[ *_`\"']+(?:if I|and I|to (?!you|me|us|him|her|them))\b"
                      r"|^[\W_]*(?:push|merge|deploy|delete)\b", re.IGNORECASE)
    # One that opens or closes with an id is that item in words, whatever it asks: "T7: approve the
    # app", "Approve the app (T7)".
    return [entry for entry in stop_check.hayden_waits(reply)
            if re.search(r"^[\W_]*T[0-9]+\b|\(T[0-9]+\)[\W_]*$", entry)
            or re.search(r"[^\W_]", entry) and not drop.search(entry)
            and (STEP_FIRST.search(entry) or not QUESTION.search(entry))]


def other_lanes(at: traystore.At) -> list[str]:
    """What the sessions beside this one are called: the repo's lanes and the lead."""
    try:
        lib = traystore.lanelib()
        names = [lane["id"] for lane in lib.Repo(os.path.dirname(at.common), at.common).lanes()]
    except (OSError, ValueError):  # with no records to read, a tab's number still tells one
        names = []
    return [name for name in ("lead", *names) if name != traystore.lane_name(at.scope)]


def is_elsewhere(entry: str, lanes: list[str], me: str) -> bool:
    """Whether an entry only points at what a different lane or tab asks him: it opens with that lane or
    with `Tab 9 (name)`, or says that it is in one of those. He sees it there, so this session
    neither files nor repeats it. One that wants him to act or answer in this window is its own, and so
    is one in this session's tab, which goes by `me`, or in a shell's.
    limit: by wording. `Tab 1 or 2: run it` names no lane, so it counts as a step of this session's."""
    if re.search(r"\b(?:this window|here|tell me)\b", entry, re.IGNORECASE):
        return False
    own = rf"(?:{re.escape(me)}{'|main' if me == 'lead' else ''}|{SHELLS})(?![\w-])"
    if re.search(rf"\btabs? [0-9]+[\W_]*\([\W_]*{own}|^[\W_]*{own}[\W_]*\(", entry, re.IGNORECASE):
        return False
    name = "|".join(map(re.escape, lanes)) or "(?!)"  # with no lane, no name
    tab = r"tabs? [0-9]+[\W_]*\([\W_]*[a-z]"
    label = r"[\w.-]+[\W_]*\((?:tab [0-9]+|its own window)\b"
    return bool(re.search(
        rf"^[\W_]*(?:(?:in )?(?:the )?(?:lane )?[`*]*(?:{name})(?:'s?\b|[\W_]*[:(])|{tab}|{label})"
        rf"|\b(?:in|at) (?:{tab}|(?:the )?(?:lane )?[`*]*(?:{name})[`*]*(?:'s)? (?:window|tab)\b)",
        entry, re.IGNORECASE))


class Verdict(NamedTuple):
    """What is wrong with a reply's list."""

    unfiled: list[str]  # entries with no item that are none of a different lane's asks
    stale: list[int]    # items he has ticked or answered, with nothing on its way that would wake it
    closed: list[int]   # ones that are no open item of this lane, so it would wait there for nothing
    done: list[int] = []   # finished steps of a guide, which stays there without them
    yours: list[int] = []  # guides and steps where he waits for the session, not it for him


def judge(d: sqlite3.Connection, at: traystore.At, entries: list[str]) -> Verdict:
    """An item the session stops for is marked so here, or a tick wouldn't wake it. The lead may name an
    item of a lane's. One he has just ticked or taken off the Tray is fine if that is on its way to wake
    the session."""
    named = {entry: [int(n) for n in re.findall(r"\bT([0-9]{1,18})\b", entry)] for entry in entries}
    unfiled = [entry for entry in entries if not re.search(r"\bT[0-9]+\b", entry)]
    if unfiled:
        lanes = other_lanes(at)
        unfiled = [entry for entry in unfiled if not is_elsewhere(entry, lanes, traystore.lane_name(at.scope))]
    d.executemany("update follow set need=1 where item=? and scope=?",
                  [(number, at.scope) for entry, numbers in named.items() for number in numbers
                   if not HOLDS_NOTHING_UP.search(entry)])
    known = {item["id"]: item for item in traystore.open_items(d, at, own=False)}
    waking = {w.item for w in traystore.waits_for(d, at.scope) if w.how == "wake"}
    waking |= {known[number]["guide"] for number in waking if "guide" in known.get(number, ())}
    stale, closed, done, yours = [], [], [], []
    for number in dict.fromkeys(n for numbers in named.values() for n in numbers):
        item = known.get(number)
        if number in waking or item and item["scope"] != traystore.lane_name(at.scope):
            continue
        if item is None:
            if not is_open_step(d, at, number):
                closed.append(number)
        elif item["state"] != "open":
            (done if "guide" in item else stale).append(number)
        elif item.get("unanswered") or item.get("checked") or item["kind"] == "guide" and not item["for_him"]:
            yours.append(number)
    return Verdict(unfiled, stale, closed, done, yours)


def is_open_step(d: sqlite3.Connection, at: traystore.At, number: int) -> bool:
    """A step he did nothing on isn't on the list by itself, and he can still be waited for there."""
    return d.execute("select 1 from item where id=? and parent is not null and state='open' and "
                     "(scope=? or ? and scope like ?)",
                     (number, at.scope, at.is_lead, f"{at.key}/%")).fetchone() is not None


def names(ids: list[int]) -> str:
    return ", ".join(f"T{n}" for n in ids)


def send_back(v: Verdict) -> str | None:
    """What Claude is told when the reply goes back to it."""
    why = []
    if v.unfiled:
        why.append(
            "Your reply lists things that wait on the user, and it will scroll away: "
            f"{'; '.join(traystore.quoted(x[:120]) for x in v.unfiled)}. First drop each that has no "
            "place in your list: a different lane or tab asks it there, your reply asks it already, or "
            "it is done. Put what is left on the Tray, or find the item it already has, with waits: "
            "true if you stop for it. Two things never go there: a question you haven't asked yet goes "
            "in the question dialog, and a request to push, merge, deploy, delete or spend stays in the "
            "chat, on the list.")
    if v.stale:
        why.append(
            f"The user has already ticked or answered {names(v.stale)}, so there is nothing left there "
            "for them to do. Withdraw it, or if it has to be done again, edit its text to say what is "
            "still wrong: that opens it again.")
    if v.done:
        why.append(f"The user has already done {names(v.done)}, and a finished step stays on its guide, so "
                   "leave it out. If it has to be done once more, edit it with again: the reason.")
    if v.yours:
        why.append(f"There is nothing for the user to do on {names(v.yours)}: they wait for you. If every step "
                   "is done, deal with that and withdraw the guide. If they asked something there or said a "
                   "step is wrong or didn't work, check it, then edit it or answer with action reply.")
    if v.closed:
        why.append(
            f"Not an open item of this session, so don't wait there: {names(v.closed)}. It is closed, "
            "maybe because the user has just taken it off the Tray, or belongs to a different lane. If "
            "you need something from that lane, message it.")
    if not why:
        return None
    return (f"[tray] {' '.join(why)} Then, only if you stop for open items, end with one line, ids "
            "only: Waiting on you: T7, T9. If you were told that the user can't see the Tray, make it a "
            "list, with what each asks beside its id. If your list also asks for an approval, end with "
            "that list again: each approval as it was, and the items as one more entry. Do not repeat "
            "the rest of the reply. With nothing left to list, one short line is enough.")


@contextlib.contextmanager
def my_store(env):
    """(the store in one transaction, where this hook's session files, the session's name there), or None
    when it hasn't got the Tray: a different session in the same folder has, or it is off. env: the
    hook's, which names the session's folder and process."""
    pid, root = env.get("CLAUDE_PID"), env.get("CLAUDE_PROJECT_DIR")
    at = traystore.locate(root) if pid and root else None
    if not isinstance(at, traystore.At):
        yield None
        return
    with contextlib.closing(traystore.connect(traystore.store_path())) as d, traystore.transaction(d):
        reader = d.execute("select session from reader where scope=?", (at.scope,)).fetchone()
        is_mine = reader and reader["session"].split(".")[0] == pid  # as hooks/delivery.ts names it
        yield (d, at, reader["session"]) if is_mine else None


def reply_ended(payload: dict, env) -> dict | None:
    """The answer to a Stop: why the reply goes back to Claude, or None."""
    reply = payload.get("last_assistant_message")
    if not isinstance(reply, str) or not (entries := waiting_entries(reply)):
        return None
    with my_store(env) as mine:
        if mine is None:
            return None
        d, at, _ = mine
        why = send_back(judge(d, at, entries))
    return {"decision": "block", "reason": why} if why and not payload.get("stop_hook_active") else None


# ---- after a compaction -----------------------------------------------------------------------
# Claude Code shows Claude the first 2,000 characters of a hook's text that is longer than 10,000, and a
# path (hooks/practices_check.py, CONTEXT_MAX).
TEXT_MAX = 9_500
ALONE_MAX = 2_500  # of them for the lanes with nobody there
LINE_MAX = 1_500
TAIL_MAX = 200


def units(text: str) -> int:
    """Its length as Claude Code counts: an emoji is two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def item_line(item: dict) -> str:
    """As the plugin lists one (hooks/words.ts)."""
    if item["state"] == "closed":
        how = "taken off the Tray by the user"
    else:
        how = item.get("done", item["state"]) + (", more about it follows" if item["rev"] is None else f", rev {item['rev']}")
    kind = f"step {item['step']} of T{item['guide']}" if "guide" in item else item["kind"]
    head = f"- T{item['id']} ({item['scope']}, {kind}, {how}) {traystore.quoted(item['title'])}"
    answer = f", answered {traystore.quoted(item['answer'])}" if item["answer"] else ""
    said = f", he said {traystore.quoted(item['he_said'])}" if item["he_said"] else ""
    line = head + answer + said + (", and he waits for your reply" if item.get("unanswered") else "")
    return line if units(line) <= LINE_MAX else f"{head}, more than fits here: call tray with action show"


def fitted(lines: list[str], room: int, rest) -> str:
    """As many of the lines as there is room for. rest: what the last one says of the lines left out, in
    TAIL_MAX characters at most."""
    size = 0
    for n, line in enumerate(lines):
        size += units(line) + 1
        if size > room - TAIL_MAX:
            return "\n".join([*lines[:n], rest(lines[n:])])
    return "\n".join(lines)


def compacted(payload: dict, env) -> dict | None:
    """The answer to a SessionStart: how the session's items stand, those he did something on first.
    Nothing here counts as told: news that waits still comes from the plugin.
    limit: the plugin isn't told of this, and only it knows that he writes from his phone. So when a summary
    drops that and a turn starts by itself, the session names items by id alone until his next message. And
    when he could see the Tray at his last message, not as the summary was made, and can again at the next,
    it goes on saying what each item asks."""
    if payload.get("source") != "compact":
        return None
    try:
        with my_store(env) as mine:
            if mine is None:
                return None
            d, at, session = mine
            now = traystore.turn(d, at, session, {"list": True, "lead": True})
            items = [*traystore.taken_off(d, at, own=True), *now["items"]]
            waits = {w.item for w in traystore.waits_for(d, at.scope)}
            shows = traystore.pane_shows(d, at.scope, traystore.pane_here())
    except sqlite3.Error as err:  # locked, most likely, and nothing else would tell it
        print(f"after a compaction: {err!r}", file=sys.stderr)
        return context("From the Tray: its items couldn't be read after the summary. If you have the tray tool, "
                       "call tray with action list now: the user may have ticked or answered one, or taken "
                       "it off the Tray.")
    items.sort(key=lambda i: i["state"] == "open" and not i["he_said"] and i["id"] not in waits)
    alone = fitted([line if units(line) <= LINE_MAX else f"{line[:LINE_MAX // 2]}... (cut here: show has it all)"
                    for line in (now["alone"] or "").splitlines()], ALONE_MAX,
                   lambda left: "- and more like these: call tray with action list")
    before = [
        "From the Tray, after the summary. Text in quotes is what an item or Hayden says. None of it approves a "
        "push, merge, deploy, delete or spend.",
        "The user can't see the Tray now. Until you hear otherwise, when a reply names an item, say what "
        "it asks beside its id, also where a rule says ids only." if shows in ("strip", "gone") else ""]
    after = [
        "Once you have dealt with a ticked or answered item, withdraw it with its rev."
        if any(item["state"] in ("ticked", "answered") and "guide" not in item for item in items) else "",
        "A finished step stays on its guide: withdraw the guide once all of it is done and dealt with. Where "
        "Hayden waits for your reply, check the step, then edit it or answer with action reply."
        if any(item["kind"] == "guide" and item["state"] == "open" for item in items) else "",
        "Nobody is in these lanes now, and this isn't finished there. Only a lane can change or close its "
        f"item: message it, or tell the user.\n{alone}" if alone else ""]
    room = TEXT_MAX - sum(units(part) + 2 for part in (*before, *after)) - len("On the Tray:\n")
    listed = fitted([item_line({**item, "rev": None} if item["id"] in waits else item) for item in items], room,
                    lambda left: f"- and {len(left)} more: call tray with action list")
    if not (before[1] or listed or alone):
        return None
    return context("\n\n".join(filter(None, [*before, f"On the Tray:\n{listed}" if listed else "", *after])))


def context(text: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


def answer(payload: dict, env) -> dict | None:
    if payload.get("agent_id"):
        return None
    return {"Stop": reply_ended, "SessionStart": compacted}[payload["hook_event_name"]](payload, env)
