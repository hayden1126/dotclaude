"""Stop hook for lane sessions: block a turn's end once when it ends with nothing to wait on.
hooks/stop-check.sh runs it with python3 -I; tests/setup/test_stop_check.py holds the cases.

Lane sessions went idle mid-plan (2026-11-08/09): a commit, a report, then a stop with no
question, no message and no job running, so nothing would ever wake them. This hook makes such a
stop continue once, telling the model its four ways out (continue the Next, pass, ask Hayden
through the record's Asks and a Waiting on you list, or send the lead `park me`).

The stop passes (prints nothing) when any of these holds, checked in this order:
1. It isn't a lane's main thread: a subagent's stop (a top-level agent_id), an unattended
   session (CLAUDE_CODE_SESSION_ATTENDED=0: `claude -p` or `--bg`, which no one reads), or a
   launch dir (the transcript's first cwd, not the payload's, which a Bash `cd` moves) that
   lanelib doesn't resolve to a registered lane (the main checkout, a plain dir, any error).
2. This turn was blocked already (checked last, so the record holds the full verdict):
   stop_hook_active, or this hook's record names the payload's prompt_id as blocked (a blocked
   stop and the stop of the turn it continues share it). Never loops.
3. Plan mode: the session can't act until Hayden approves anyway.
4. The last reply has a line opening "Waiting on" or "Waiting for" (after any markup), not one
   it only quotes (lanelib.unquote_heads: a fence, a blockquote, a code span): a Waiting on
   you list, or `Waiting on <who>: <what>` for a wait on a lane, the lead, a person or a job. Lanes are taught that line at session start (hooks/lane_identity.py) and in the
   block's reason. Hayden asked for the false blocks to be tuned (2026-11-09): in the replay
   they were fair waits on someone else, which no phrase match told apart (best: 3 of 9).
5. A background task the turn waits on is running: a subagent, shell (a background Bash or a
   Monitor watch), workflow, cloud session or teammate. The Artifact tool's live watch (a
   `monitor`) and a `dream` are not waits.
6. The turn sent a message to the lead or a lane (a successful SendMessage to a `uds:` address,
   what `lane addr` prints: `park me`, `merged #N`, a question), invoked the pass skill, ran
   pass-respawn from Bash (context_watch.runs_pass_respawn: the pass skill's own step, whose
   Skill call may sit turns back), or a pass is pending (context_watch.pass_pending).
7. Hayden started the turn: its first entry with an origin is his typed prompt (origin.kind
   human), or it starts with a typed slash command, and no ExitPlanMode in the turn came back
   approved. He reads the reply before anything moves on (Hayden's pick, 2026-11-09). The
   prompts pass-respawn and `lane open` type into a pane read as human too, so a prompt opening
   "Read your lane record " or "You are lane `" is not his. A plan approved in the turn, by him
   or by a hook, hands the session the whole plan, so that turn gets the test.

The turn is the transcript from the first user entry carrying the payload's prompt_id (Claude
Code stamps it on every user entry of the turn) to the end; that entry's line is found with one
byte search. When the prompt_id isn't in the transcript, the turn can't be read, so the stop
passes and a line is logged: blocking blind would miss a message or a pass.

Otherwise it blocks and logs one line to stop-check.log. Every lane stop writes
$XDG_STATE_HOME/dotclaude/stop-check/<sid>.json first (explain()), which the board's `stalled`
flag and `lane asks` read, so the three never disagree on what a lane waits for. Known limit:
a lead session that cd'd into a lane and then ran /clear starts a transcript there, so it reads
as that lane, as it does to the lane-identity hook. Two blocking Stop hooks both reach the model (probe,
2.1.319, 2026-11-09), so it needs no yielding to context-watch or watch-guard. Fails open: any
error passes the stop, and its traceback goes to stderr, which the shim appends to
stop-check.err.
"""
import functools
import glob
import json
import mmap
import os
import re
import sys
import time
import traceback

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import autopass_state as aps  # noqa: E402
import context_watch  # noqa: E402
import stop_ring  # noqa: E402

SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "lanes", "scripts")

MARKER = "[stop-check]"
WAIT_KINDS = {"subagent", "shell", "workflow", "cloud session", "teammate"}
WAITING = re.compile(r"^[\W_]*waiting (on|for)\b", re.IGNORECASE | re.MULTILINE)
WAIT_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)")
ITEMS_MAX, ITEM_MAX = 20, 300   # the record keeps at most this many items, each this long
PRUNE_AGE, PRUNE_EVERY = 7 * 86400, 86400
SLASH = "<command-message>"
PROMPT_ID = re.compile(r"[A-Za-z0-9-]{1,64}")
SID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

REASON = (MARKER + " This lane turn ends with nothing to wait on: no Waiting on you list, no "
          "message to the lead or a lane, no background job running, no pass. Before you stop:\n"
          "- If your record's Next or an approved plan has work left, continue it now.\n"
          "- {ctx}\n"
          "- If you need Hayden, name the decision, put it in your record's Asks for Hayden, "
          "and end your reply with a Waiting on you list.{tray}\n"
          "- If the lane is pushed and only waits its merge turn: when your Next names a next "
          "item (more PRs to come), plan that item now (plan mode; the lanes skill, Lifecycle step "
          "6); otherwise send the lead `park me` (to what a bare `lane addr lead` prints).\n"
          "- If you wait on another lane, the lead's reply, a person or a job outside this "
          "session, end with a line `Waiting on <who>: <what>` and stop.\n"
          "- If none applies, say so in one line and stop: this check blocks once per turn.")
# Said only where the repo has the Tray on (skills/tray). "Where": a headless session has no tool.
TRAY = (" Where you have the `tray` tool, a step only he can do or a value you need from him goes "
        "on the Tray instead, marked waits, and your reply ends with `Waiting on you: T7`, ids "
        "only, beside any approval on that same list. A question goes in the question dialog.")
CTX_PAST = ("Context is {n}, past the auto-pass soft tier ({soft}): run the pass skill instead "
            "of starting new work.")
CTX_SOFT = "If context is past the auto-pass soft tier ({soft}), run the pass skill instead."
CTX_ANY = "If context is heavy (past the auto-pass soft tier), run the pass skill instead."


def state_dir() -> str:
    return os.path.join(os.environ.get("XDG_STATE_HOME")
                        or os.path.expanduser("~/.local/state"), "dotclaude")


def log(line: str) -> None:
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(os.path.join(state_dir(), "stop-check.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def lanes_lib():
    """The lanes CLI's library, imported on first use: an import error stays inside the caller's
    try, so the hook still fails open."""
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import lanelib
    return lanelib


@functools.cache
def wait_heading() -> re.Pattern:
    """A Waiting on you (or Waiting on Hayden) heading line, group 2 the text after it. Built on
    lanelib.HAYDEN_WAIT_HEAD, the line lane done's turn gate reads, so the record `lane asks`
    and `stalled` read never disagrees with the gate on a line. (The gate weighs every reply
    after the record's write; this hook reads the turn's last, by design.)"""
    # "list" before a colon or only markup is the heading's ("**Waiting on you list:**",
    # "## Waiting on you list"), not its first item.
    return re.compile(lanes_lib().HAYDEN_WAIT_HEAD
                      + r"(?:[\W_]*lists?(?=[*_`]*:|[\W_]*$))?[\W_]*(.*)$", re.IGNORECASE)


@functools.cache
def repo_of(transcript):
    """The lanelib.Repo the session was launched in, or None. Kept, since a block asks twice and
    settings.json ends the hook at 5 s: a second git call could cost the block. The launch dir is
    the transcript's first recorded cwd: the payload's cwd follows a Bash `cd`, so a lead that cd'd
    into a lane would read as that lane."""
    lanelib = lanes_lib()
    cwd = lanelib.transcript_cwd(transcript) if isinstance(transcript, str) else None
    if not isinstance(cwd, str) or not os.path.isdir(cwd):
        return None
    return lanelib.resolve(cwd)


def lane_of(transcript) -> str | None:
    """The id of the registered lane the session was launched in, else None (any failure
    included)."""
    try:
        repo = repo_of(transcript)
        if repo is None:
            return None
        kind, lane = repo.identity()
    except Exception:
        return None
    return lane.get("id") if kind == "lane" and isinstance(lane, dict) else None


def tray_line(transcript) -> str:
    """TRAY where the session's repo has the Tray on, else "" (any failure included)."""
    try:
        repo = repo_of(transcript)
        return TRAY if repo is not None and repo.config().get("tray") is True else ""
    except Exception:
        return ""


def turn(path, prompt_id) -> list | None:
    """The turn's main-chain entries, from the first user entry carrying prompt_id to the end,
    or None when the transcript can't be read or doesn't hold it."""
    if not (isinstance(path, str) and isinstance(prompt_id, str)
            and PROMPT_ID.fullmatch(prompt_id)):
        return None
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size == 0:
                return None
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                pos = m.find(b'"promptId":"' + prompt_id.encode() + b'"')
                if pos < 0:
                    return None
                tail = m[m.rfind(b"\n", 0, pos) + 1:]
    except (OSError, ValueError):
        return None
    rows = []
    for line in tail.splitlines():
        try:
            d = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(d, dict) and not d.get("isSidechain"):
            rows.append(d)
    return rows


def blocks(entry, kind) -> list:
    """The entry's message content blocks of the given type."""
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind]


def text_of(entry) -> str:
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in blocks(entry, "text")
                   if isinstance(b.get("text"), str))


def tool_calls(rows) -> list:
    """(name, input, ok) per tool_use in the turn; ok is whether its result came back without
    is_error (False while no result is on disk)."""
    results = {}
    for d in rows:
        if d.get("type") == "user":
            for b in blocks(d, "tool_result"):
                results[b.get("tool_use_id")] = not b.get("is_error")
    calls = []
    for d in rows:
        if d.get("type") == "assistant":
            for b in blocks(d, "tool_use"):
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                calls.append((b.get("name"), inp, results.get(b.get("id"), False)))
    return calls


def hayden_started(rows, calls) -> bool:
    """Rule 7: the turn's first entry with an origin is Hayden's typed prompt (not one a tool
    typed), or the turn starts with a typed slash command, and no plan was approved in it."""
    if any(name == "ExitPlanMode" and ok for name, _, ok in calls):
        return False
    # The start: the turn's first user entry that isn't a tool result or an injected
    # reminder (isMeta with no origin). A typed slash command has no origin, and a task notice
    # later in the same turn mustn't take its place.
    start = next((d for d in rows if d.get("type") == "user" and not blocks(d, "tool_result")
                  and (isinstance(d.get("origin"), dict) or not d.get("isMeta"))), None)
    if start is None:
        return False
    text = text_of(start).lstrip()
    if isinstance(start.get("origin"), dict):
        # Not all of MACHINE_PROMPTS: its /compact, which a compact pass types, stays his here.
        return (start["origin"].get("kind") == "human"
                and not text.startswith(lanes_lib().LAUNCH_OPENINGS))
    return text.startswith(SLASH)


def waiting_tasks(tasks) -> list:
    if not isinstance(tasks, list):
        return []
    return [t for t in tasks if isinstance(t, dict) and t.get("type") in WAIT_KINDS]


def ctx_line(sid, transcript) -> str:
    try:
        rec = aps.read_ctx(sid)
        win = rec.get("window")
        tiers = aps.tiers(aps.window(transcript, win if aps.is_int(win) else None))
        if not tiers:
            return CTX_ANY
        tokens = rec.get("tokens")
        if aps.is_int(tokens) and tokens >= tiers["soft"]:
            return CTX_PAST.format(n=aps.kilo(tokens), soft=aps.kilo(tiers["soft"]))
        return CTX_SOFT.format(soft=aps.kilo(tiers["soft"]))
    except Exception:
        return CTX_ANY


def list_items(first: str, lines: list[str], is_loose: bool) -> list[str]:
    """The items of a list whose heading's own line holds first ("" for none), read from the lines
    below it up to the first other line. With neither there nor in a bullet, the first plain line
    with a word in it is the one item, past blank lines and markup. is_loose: blank lines and code
    blocks don't end the list, bullets may follow a plain first line, and an indented line goes on
    with the item above it."""
    items = [first] if first else []
    lib = lanes_lib()  # a stray fence quotes nothing, or it would hide every item below it
    code = lib.fenced(lines) if is_loose and lib.fences_ok(lines) else [False] * len(lines)
    for line, is_code in zip(lines, code):
        if is_code and items or not line.strip() and (is_loose or not items):
            continue
        m = WAIT_ITEM.match(line)
        if m:
            items.append(m.group(1).strip())
        elif items:
            if not (is_loose and line[:1].isspace()):
                break
            items[-1] += " " + line.strip()
        elif re.search(r"[^\W_]", line):  # else markup alone (a code fence, a rule)
            items.append(line.strip())
            if not is_loose:
                break
    return items


def hayden_waits(text) -> list[str]:
    """The items of the reply's last Waiting on you (or Waiting on Hayden) list: the text after
    the heading on its own line, then each bullet after it, up to the first other line
    (list_items). A heading the reply only quotes (in a fence, a blockquote or a code span:
    lanelib.unquote_heads) is none. A list that names an item of the Tray (skills/tray) is read
    loosely: an approval stands beside the ids there, and one lost to a blank line would be shown
    nowhere. Any other list ends at a blank line."""
    # On \n alone, as lanelib.waits_on_hayden splits (splitlines() also breaks on \r, \x85 and
    # the like): lane done's gate and this list must agree on every line.
    heading = wait_heading()
    lines = (lanes_lib().unquote_heads(text.split("\n"), heading)
             if isinstance(text, str) else [])
    start = next((i for i in range(len(lines) - 1, -1, -1) if heading.match(lines[i])), None)
    if start is None:
        return []
    rest = heading.match(lines[start]).group(2).rstrip().strip(" *_:")  # rstrip: a CRLF's \r
    items = list_items(rest, lines[start + 1:], is_loose=True)
    if not any(lanes_lib().TRAY_ITEM.search(item) for item in items):
        items = list_items(rest, lines[start + 1:], is_loose=False)
    # A lone surrogate would raise when `lane asks` prints it: make it "?", as stop_ring does.
    return [stop_ring.utf8(item[:ITEM_MAX]) for item in items[:ITEMS_MAX]]


def record_path(sid) -> str:
    return os.path.join(state_dir(), "stop-check", sid + ".json")


def load_record(sid) -> dict:
    try:
        with open(record_path(sid)) as f:
            rec = json.load(f)
    except (OSError, ValueError, RecursionError):
        return {}
    return rec if isinstance(rec, dict) else {}


def write_record(sid, rec: dict) -> None:
    d = os.path.dirname(record_path(sid))
    os.makedirs(d, exist_ok=True)
    tmp = record_path(sid) + ".%d.tmp" % os.getpid()
    with open(tmp, "w") as f:
        json.dump(rec, f)
    os.replace(tmp, record_path(sid))
    prune(d, time.time())  # wall clock: file mtimes


def prune(d: str, now: float) -> None:
    """Delete records older than PRUNE_AGE, at most once per PRUNE_EVERY (the .pruned stamp's
    mtime), except one whose session still has a session file (lanelib.session_files, live or
    stale): a lane idle past a week is the one stalled longest, and the board needs its
    verdict. Best-effort, and closed: a session file that won't read, or any error (lanelib's
    import included), prunes nothing."""
    stamp = os.path.join(d, ".pruned")
    try:
        if now - os.path.getmtime(stamp) < PRUNE_EVERY:
            return
    except OSError:
        pass
    try:
        with open(stamp, "a"):  # first: whatever follows, the next try waits a day
            pass
        os.utime(stamp, (now, now))
        scan = lanes_lib().session_scan()
        if scan.unread:  # outside the sandbox, a file still unread after the reread is a live
            return       # pid's (session_scan), whose record must stay: prune nothing
        keep = {s.get("sessionId") for s in scan.files}
    except Exception:
        return
    for path in glob.glob(os.path.join(d, "*.json")):
        try:
            if (os.path.basename(path)[:-len(".json")] not in keep
                    and now - os.path.getmtime(path) > PRUNE_AGE):
                os.unlink(path)
        except OSError:
            pass


def verdict(payload, sid, prompt_id, lane, rows) -> str:
    """Rules 3 to 7: the tag of the first that lets the stop through, else "block"."""
    if payload.get("permission_mode") == "plan":
        return "plan-mode"
    last = payload.get("last_assistant_message")
    if isinstance(last, str) and any(  # a wait line the reply only quotes is none
            WAITING.match(line)
            for line in lanes_lib().unquote_heads(last.split("\n"), WAITING)):
        return "waiting-list"
    if waiting_tasks(payload.get("background_tasks")):
        return "background"
    if rows is None:
        rows = turn(payload.get("transcript_path"), prompt_id)
    if rows is None:
        log(f"pass {sid} {lane}: no turn start for prompt {prompt_id} in the transcript")
        return "no-turn"
    calls = tool_calls(rows)
    for name, inp, ok in calls:
        if not ok:
            continue
        if name == "SendMessage" and str(inp.get("to", "")).startswith("uds:"):
            return "message"
        if name == "Skill" and inp.get("skill") == "pass":
            return "pass-skill"
        if name == "Bash" and context_watch.runs_pass_respawn(str(inp.get("command", ""))):
            return "pass-skill"
    if context_watch.pass_pending(sid):
        return "pass-pending"
    if hayden_started(rows, calls):
        return "hayden"
    return "block"


def explain(payload, lane, rows=None) -> tuple:
    """(the block to print or None, the tag of the rule that decided). lane is lane_of()'s;
    rows, when given, are the turn's entries (the replay passes them), else they are read from
    the transcript. Every lane stop, a continued one too, writes the session's record:
    {prompt_id, time, why (the verdict, before block-once), waits (the last reply's Waiting on
    you items), blocked (the prompt last blocked)}. The board's `stalled` flag and `lane asks`
    read it. A stop of the same prompt that has no reply text, or that a block (any Stop
    hook's) continued, keeps the earlier stop's wait list, and its waiting-list verdict, unless
    it names a wait of its own."""
    if not isinstance(payload, dict) or payload.get("agent_id") or not lane:
        return None, "not-lane"
    sid, prompt_id = payload.get("session_id"), payload.get("prompt_id")
    if not (isinstance(sid, str) and SID.fullmatch(sid) and isinstance(prompt_id, str)):
        return None, "bad-payload"
    prev = load_record(sid)
    why = verdict(payload, sid, prompt_id, lane, rows)
    last = payload.get("last_assistant_message")
    waits = hayden_waits(last)
    # The same turn going on: a stop with no text, or one that a block (any Stop hook's)
    # continued, keeps the list and the waiting-list verdict its earlier stop recorded, unless
    # it names a wait of its own.
    same = prev.get("prompt_id") == prompt_id and (
        payload.get("stop_hook_active") or not (isinstance(last, str) and last.strip()))
    if same and why == "block" and prev.get("why") == "waiting-list":
        why = "waiting-list"
    if same and not waits and isinstance(prev.get("waits"), list):
        waits = prev["waits"]
    blocked = prev.get("blocked") if isinstance(prev.get("blocked"), str) else None
    again = why == "block" and (payload.get("stop_hook_active") or blocked == prompt_id)
    if why == "block" and not again:
        blocked = prompt_id
    write_record(sid, {"prompt_id": prompt_id, "time": time.time(), "why": why,
                       "waits": waits, "blocked": blocked})
    if why != "block":
        return None, why
    if again:
        return None, "continued"
    log(f"block {sid} {lane} prompt {prompt_id}")
    transcript = payload.get("transcript_path")
    return {"decision": "block", "reason": REASON.format(ctx=ctx_line(sid, transcript),
                                                         tray=tray_line(transcript))}, "block"


def decide(payload, lane) -> dict | None:
    """The block to print, or None to let the stop through (explain() without the tag)."""
    return explain(payload, lane)[0]


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0" or not isinstance(payload, dict):
            return
        out = decide(payload, lane_of(payload.get("transcript_path"))
                     if not payload.get("agent_id") else None)
        if out is not None:
            print(json.dumps(out), flush=True)
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    main()
