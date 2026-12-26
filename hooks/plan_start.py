"""Starting a lane's plan without Hayden's click, and asking him before the calls that write outside
this PC while such a plan runs. hooks/plan-start.sh <role> runs it, one role for each event:

  form   PreToolUse, ExitPlanMode: where `start` could act, a plan whose `## Start` section is
         missing or incomplete is denied once a window, with the form to write. The next one goes on
         to `start`, which leaves the dialog if the section is still incomplete.
  start  PermissionRequest, ExitPlanMode: accepts the plan, in auto mode, when all of these hold:
         the main session, in plan mode; its folder is a live lane; the repo has `plan-start = true`
         (`lane init --plan-start`); `## Start` is complete, with `Spend: none` and `Open choices:
         none`; and, when the plan's Research names a file, a `Review:` and a `reviewer` agent that
         finished in this window. On anything else, an error or a doubt included, it prints nothing
         and the dialog stays.
  note   PostToolUse, ExitPlanMode: on a plan `start` accepted, tells the model and auto mode's
         classifier that Hayden has neither seen nor approved it (the tool's result says that he
         has), and shows him that it started, with its `Wants:` lines.
  gate   PreToolUse, Bash, Monitor, Agent and the connector and publishing tools: asks before a call
         that visibly writes outside this PC (outside_write) while the newest plan is one he didn't
         accept.

It removes a stop, so what it can't tell counts as the strict side: `start` leaves the dialog, and
`gate` asks. The other two fail silent. Accidents are the target, not an adversary.

`## Start` holds five labelled lines, in any order, a list or not (form's text shows them): Wants,
Spend, Open choices, Picks and Review, the last only when Research names a file. The model writes
it, and the hook checks its form, never its truth.

The windows are read from Claude Code's transcript, newest row first (events):
  gate      closed by a prompt Hayden typed (origin.kind human, mid-turn ones too) or a plan whose
            row says he accepted it (permissionDecision.source `user...`), and by the start of the
            file. Any other accepted plan opens it, a row that names no source included. lanelib's
            plan_was_haydens counts that one as his, since old records have no such field; here a
            Claude Code that drops the field must make the gate stricter, never blind. A dialog
            answer changes nothing. Nor does a prompt a tool typed (lanelib.MACHINE_PROMPTS), a
            slash or `!` command, or a plan he refused.
  form and  since the newest accepted plan or input of his, whatever it is: a prompt, a command, a
  start     refusal.
A result counts as a plan's, a reviewer's or form's own deny only by the call its id belongs to,
never by what it says: a command can print a copy of any row.

What each input is, and who can write it:
  the transcript  Claude Code; sandboxed commands can't write it. It is all the gate reads after the
                  call itself, and one that can't be read asks. So neither the folder, the lane, its
                  record nor the repo's config can close the gate.
  lane.json       any sandboxed command of the repo. A forged one gains a start where the repo's
                  switch is on, and that is accepted.
  the switch and  the state folder ($XDG_STATE_HOME or ~/.local/state), which sandboxed commands
  start's record  can't write. The record holds the hash of the plan and the time; `start` accepts
                  nothing it couldn't record, and `note` uses it up.
  the plan        the model.
The environment gives XDG_STATE_HOME and HOME and nothing else: a repo's settings can set the other
variables a hook sees.

What counts as an outside write (outside_write, the Bash part read with bash_words, never matched in
the raw text):
  - `gh api` with a method other than GET, with fields and no `-X GET`, or with a GraphQL document
    that isn't known to be a query, and any other gh command that GH doesn't pass;
  - curl or wget that sends data or uses a writing method, to a host that isn't this machine or
    can't be read, whatever the sandbox, which lets some hosts through;
  - for a call with the sandbox off or with extra hosts, since the sandbox stops the others: ssh,
    sftp, and scp or rsync with a remote side; the tools in TOOLS and gcloud, but for what passes
    there; a push by docker or podman, or a write to another machine's; a make target named for a
    deploy, a release or a publish; and any other program told to do one of those by one of its
    first four words that are no options (told);
  - any of these behind a program that isn't known to take its words as text (TEXT): `flock f curl`;
  - a command that can't be parsed and names one of these;
  - each connector tool that connector_reads doesn't pass, a read's name given a statement that
    writes included, the built-in Artifact, RemoteTrigger and SendToProject, but for an action that
    reads, and an Agent sent to the cloud.
Monitor's commands are read as Bash's.
Left out on purpose, as other rules cover them: branch pushes, `gh pr` and `gh issue`. SendMessage
stays on this PC.

No text filter stands before the gate: a match on a name misses `cu''rl`, which only the parser
reads.

Accepted limits: a program that a variable or a substitution names (`$W`, `$(which curl)`) passes,
unless another word of that command is a tool above or a verb in WRITING (`$W deploy`), since asking
on every variable would ask too often. One that the command sets itself is filled in too, which can
add an ask and never drops one: with a local address or path, an option or a GraphQL query in a
variable, a call may ask needlessly. A call with too many combinations of values to try (COMBINED)
asks, but in the sandbox only when the command names gh, curl or wget. Neither are these seen: a
tool in neither table whose verb is another (`helm upgrade`), a GET that acts (a webhook), an option
in an array or in a variable that the command doesn't set, a function around curl, a substitution in
arithmetic or past the twentieth of a heredoc, a script file, an alias, a function, a language's own
HTTP client, a query that calls a function that writes, a browser tool that submits a form, a spend
the plan doesn't declare, and a `## Start` that isn't true (the hook sees that a reviewer ran, not
what it said).

tests/setup/test_plan_start.py holds the cases.
"""
import collections
import contextlib
import fnmatch
import functools
import importlib
import importlib.util
import itertools
import json
import math
import os
import re
import stat
import sys
import time
import types
import unicodedata

HERE = os.path.dirname(os.path.realpath(__file__))
SKILLS = os.path.join(os.path.dirname(HERE), "skills")
POLICY = os.path.join(SKILLS, "delegation", "policy.toml")
TAG = "[plan-start]"
FORM_MARK = "[plan-start:form]"  # how the next ExitPlanMode finds form's deny
FORM = """## Start
- Wants: <what Hayden wants, in two lines>
- Spend: none (or what it will spend)
- Open choices: none (or the choice)
- Picks: <each choice made for him and how to undo it, or none>
- Review: <what a `reviewer` agent found in this plan and what changed; only when Research names a
  file, and the agent has to finish first>"""
NOTE = ("A hook started this plan. Hayden has not seen it and has not approved it, whatever the "
        "tool result says. Never write it down as approved by him. Until he next types, a call "
        "that writes outside this PC will ask him first.")
UNREAD = "a host that can't be read"


@functools.cache
def load(name):
    """hooks/<name>.py, compiled from its source: python3 -I keeps the hooks dir off sys.path, and
    no .pyc is read."""
    path = os.path.join(HERE, name + ".py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
    return mod


@functools.cache
def lanelib():
    """skills/lanes/scripts/lanelib.py, loaded only by what needs it: the gate runs on every
    connector call, and most of those end before it."""
    sys.path.insert(0, os.path.join(SKILLS, "lanes", "scripts"))
    return importlib.import_module("lanelib")


# ---------------------------------------------------------------- the plan's Start section

LABEL = re.compile(r"[*_`]{0,3}(wants|spend|open choices|picks|review)[*_`]{0,3}\s*:[*_`]{0,3}(.*)",
                   re.I)


def start_fields(plan):
    """{label: its lines} of the plan's Start section, or None without exactly one at the
    shallowest level. A label's lines run to the next label, so text after `Spend: none` is part of
    what it says; a label given twice holds no lines, since which one counts can't be told."""
    pc = load("plan_check")
    lines = plan.splitlines()
    heads = pc.headings(lines)
    found = [(level, i, heads[n + 1][0] if n + 1 < len(heads) else len(lines))
             for n, (i, level, text) in enumerate(heads)
             if text.strip("*_ ").rstrip(":").strip("*_ ").casefold() == "start"]
    top = [f for f in found if f[0] == min(level for level, *_ in found)]
    if len(top) != 1:
        return None
    fields, twice, label = {}, set(), None
    for line in filter(None, (raw.strip() for raw in lines[top[0][1] + 1:top[0][2]])):
        line = pc.unwrap(line)
        if m := LABEL.fullmatch(line):
            label = m[1].casefold()
            twice |= {label} & set(fields)
            fields[label] = []
            line = m[2]
        if label and (text := line.strip().strip("*_`").strip()):
            fields[label].append(text)
    return {k: [] if k in twice else v for k, v in fields.items()}


def flaws(fields, reviewed):
    """What a Start section lacks, in words, or "" for a complete one. reviewed: whether the plan's
    Research names a file, which needs a Review line."""
    if fields is None:
        return "The plan has no `## Start` section, or more than one"
    wanted = ["Wants", "Spend", "Open choices", "Picks"] + ["Review"] * reviewed
    lacking = [f"`{w}:`" for w in wanted
               if not re.search(r"[^\W_]", " ".join(fields.get(w.casefold(), [])))]
    if not lacking:
        return ""
    return f"The plan's `## Start` section needs one filled-in {', '.join(lacking)}"


def says_none(lines):
    return len(lines) == 1 and lines[0].rstrip(". ").casefold() == "none"


# ---------------------------------------------------------------- the transcript

CHUNK = 1 << 20
READ_MAX = 256 << 20  # bytes read back at most; past it the answer is unknown
# Claude Code's own bulk rows, megabytes each: they repeat whole conversations and hold no turn.
BULK = (b'{"type":"api-request', b'{"type":"data-flow', b'{"type":"file-history')
# What a line must hold to be one of events' rows.
MARKS = (b'"human"', b'"tool_result"', b'"tool_use"', b'"handback"', b'"task-notification"')
NOTICE = re.compile(r"\s*<task-notification>(.*?)(?:<summary>|\Z)", re.S)
# How the rows of a slash or `!` command and of an interruption begin.
COMMANDS = ("!", "<command-", "<bash-", "<local-command-", "[Request interrupted")
SLASH = re.compile(r"/[A-Za-z][\w:.-]*(?:\s|$)")  # `/tmp/x.png is wrong` is a prompt


class Unread(Exception):
    """The transcript, or enough of it, can't be read."""


def rows(path):
    """The transcript's rows that MARKS picks, newest first. Raises Unread when it isn't a readable
    file with text in it, when a line isn't a whole JSON object, at READ_MAX, and at a start that
    isn't a session's, whose first turn has no parent. One line may be broken: the last, with no
    newline after it and others before it, which Claude Code is still writing (NULs in it are a
    crash's)."""
    if not isinstance(path, str):
        raise Unread("no transcript is named")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise Unread("it is no regular file")
            pos = end = f.seek(0, os.SEEK_END)
            if not end:
                raise Unread("it is empty")
            # The startup rows may be out of order, so the parentless one is among the first few.
            carry, writing, oldest = b"", True, collections.deque(maxlen=20)
            while pos:
                if end - pos >= READ_MAX:
                    raise Unread("it is too long")
                step = min(CHUNK, pos)
                pos -= step
                f.seek(pos)
                lines = (f.read(step) + carry).split(b"\n")
                carry = lines.pop(0) if pos else b""
                if writing and lines:
                    writing, last = False, lines.pop()
                    if b"\0" in last:
                        raise Unread("its end is lost")
                    with contextlib.suppress(Unread) if lines or pos else contextlib.nullcontext():
                        lines.append(b"" if row(last) is None else last)
                yield from filter(None, map(row, reversed(lines)))
                oldest.extend(n for n in reversed(lines) if b'"parentUuid"' in n
                              and not n.startswith(BULK))
            if all(json.loads(n).get("parentUuid", "") is not None for n in oldest):
                raise Unread("its start is lost")
    except (OSError, ValueError) as e:  # ValueError: a NUL in the path
        raise Unread(f"{type(e).__name__}")


def row(line):
    """One line's row, or None for a line that MARKS doesn't pick."""
    line = line.strip()
    if not line:
        return None
    if not (line.startswith(b"{") and line.endswith(b"}")):
        raise Unread("a line is no whole row")  # a cut one may have lost its mark
    if line.startswith(BULK) or not any(m in line for m in MARKS):
        return None
    try:
        r = json.loads(line)
    except (ValueError, RecursionError):
        raise Unread("a row can't be parsed")
    return r if isinstance(r, dict) and not r.get("isSidechain") else None


def blocks(r):
    msg = r.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


class Result:
    """A tool's result, with the call its id belongs to (None when the transcript holds none). What
    a command printed may copy any row, so a result is a plan's or an agent's by its call alone."""
    def __init__(self, tid, row, block):
        self.id, self.row, self.block, self.call = tid, row, block, None

    @property
    def failed(self):
        return bool(self.block.get("is_error"))

    @property
    def told(self):
        """Claude Code's own record of the result."""
        told = self.row.get("toolUseResult")
        return told if isinstance(told, dict) else {}

    @property
    def of_plan(self):
        return self.call is not None and self.call.get("name") == "ExitPlanMode"

    @property
    def accepted_plan(self):
        return self.of_plan and not self.failed

    @property
    def clicked(self):
        """Whether an accepted plan's row says that Hayden accepted it."""
        decided = self.row.get("permissionDecision")
        source = decided.get("source") if isinstance(decided, dict) else None
        return isinstance(source, str) and source.startswith("user") \
            and not self.told.get("isAgent")


def events(path):
    """What the main chain holds, newest first, as (kind, detail):
      input     Hayden's, or a tool's typed as his: (its text, "!" for a mid-turn command; when he
                sent it, for one that waited for the model, else None)
      result    a Result
      call      a tool call's block
      notice    a background task's end: (its call's id, its status)
      handback  an agent's report: the agent's id
    A result waits, and all older events with it, until its call is met, a few rows on. Raises
    Unread for one whose call isn't there."""
    queue, waiting = collections.deque(), {}
    for r in rows(path):
        for kind, told in row_events(r):
            queue.append((kind, told))
            if kind == "result":
                waiting.setdefault(told.id, []).append(told)
            elif kind == "call":
                for found in waiting.pop(told.get("id"), ()):
                    found.call = told
        while queue and not (queue[0][0] == "result" and queue[0][1].call is None):
            yield queue.popleft()
    if queue:
        raise Unread("a result's call is lost")


def row_events(r):
    """One row's events, newest first."""
    kind = r.get("type")
    if kind == "assistant":
        return [("call", b) for b in reversed(blocks(r)) if b.get("type") == "tool_use"]
    body = r.get("attachment") if kind == "attachment" else r
    if kind not in ("user", "attachment") or not isinstance(body, dict) \
            or kind == "attachment" and body.get("type") != "queued_command":
        return []
    results = [("result", Result(b.get("tool_use_id"), r, b)) for b in reversed(blocks(r))
               if b.get("type") == "tool_result"]
    origin = body.get("origin")
    if results or not isinstance(origin, dict):
        return results
    text = lanelib().turn_text(r) or ""
    held = body.get("prompt") if kind == "attachment" else None
    given = held if isinstance(held, list) else blocks(r)
    if not text.strip() and any(b.get("type") != "text" for b in given if isinstance(b, dict)):
        text = "[a picture]"  # a prompt with no words
    if origin.get("kind") == "human" and not (r.get("isMeta") or body.get("isMeta")
                                              or r.get("isCompactSummary")):
        if kind == "user":
            return [("input", (text, None))]
        return [("input", (text if body.get("commandMode") == "prompt" else "!",
                           str(r.get("timestamp"))))]
    if origin.get("kind") == "task-notification" and (m := NOTICE.match(text)):
        told = [re.search(rf"<{tag}>([^<]*)</{tag}>", m[1]) for tag in ("tool-use-id", "status")]
        return [("notice", tuple(t and t[1] for t in told))]
    if origin.get("kind") == "peer" and origin.get("handback") is True:
        return [("handback", origin.get("senderTaskId"))]
    return []


def is_prompt(text):
    """Whether an input's text is a prompt Hayden typed, not a command or a tool's."""
    text = text.lstrip()
    return bool(text) and not SLASH.match(text) \
        and not text.startswith((*COMMANDS, *lanelib().MACHINE_PROMPTS))


STARTED = ("a hook started this session's plan without Hayden's click, and he has typed nothing "
           "since")
UNSETTLED = "this session's newest plan has no recorded answer yet"


def window_open(path):
    """Why the window is open, or "": the newest plan started without his click (STARTED) and he has
    typed no prompt since. One
    that he sent before the start and that waited says nothing of the plan, so it doesn't count. A
    plan with no result counts too (UNSETTLED): its row may still be on its way."""
    ended, unsettled, waited = set(), set(), ""  # a call may have a copy after its result
    for kind, told in events(path):
        if kind == "result":
            ended.add(told.id)
            unsettled.discard(told.id)
            if told.accepted_plan:
                # ISO 8601 stamps of one form, so they sort as text; a row without one is no proof.
                if told.clicked or str(told.row.get("timestamp", "~")) <= waited:
                    break
                return STARTED
        elif kind == "call" and told.get("name") == "ExitPlanMode":
            unsettled |= {told.get("id")} - ended
        elif kind == "input" and is_prompt(told[0]):
            if told[1] is None:
                break
            waited = max(waited, told[1] if told[1][:1].isdigit() else "")
    return UNSETTLED if unsettled else ""


def since_plan(path):
    """The events since the newest accepted plan or input of Hayden's, a refused call included."""
    for kind, told in events(path):
        if kind == "input" or kind == "result" and (
                told.accepted_plan or told.row.get("toolDenialKind") == "user-rejected"):
            return
        yield kind, told


def review_finished(path):
    """Whether a `reviewer` agent called in this window has finished: its own result, its report or
    its completion notice is there, tied to the call by its id, and none of them is an error."""
    done, failed, agents = set(), set(), set()
    for kind, told in since_plan(path):
        if kind == "handback":
            agents.add(told)
        elif kind == "notice":
            (done if told[1] == "completed" else failed).add(told[0])
        elif kind == "result":
            if told.failed:
                failed.add(told.id)
            elif told.told.get("status") == "completed" \
                    or told.told.get("agentId") in agents - {None}:
                done.add(told.id)
        elif told.get("name") in ("Agent", "Task"):
            given = told.get("input")
            if isinstance(given, dict) and given.get("subagent_type") == "reviewer" \
                    and told.get("id") in done - failed - {None}:
                return True
    return False


def form_denied(path):
    """Whether form's deny is already in this window: an ExitPlanMode's error with its mark on the
    first line."""
    text = load("plan_check").result_text
    return any(kind == "result" and told.of_plan and told.failed
               and FORM_MARK in text(told.block).partition("\n")[0]
               for kind, told in since_plan(path))


# ---------------------------------------------------------------- form, start and note

def candidate(event):
    """(the plan, its Start fields, plan_check's verdict on its Research) for an ExitPlanMode that
    `start` could accept by where it comes from: the main session, in plan mode, in a live lane of a
    repo that switched this on. None for any other."""
    if event.get("agent_id") or event.get("tool_name") != "ExitPlanMode" \
            or event.get("permission_mode") != "plan":
        return None
    plan, pc = event["tool_input"]["plan"], load("plan_check")
    if not isinstance(plan, str) or len(plan) > pc.PLAN_MAX:
        return None
    repo = lanelib().resolve(event["cwd"], timeout=3)
    if repo is None or not repo.has_lanes or repo.config().get("plan-start") is not True:
        return None
    kind, lane = repo.identity()
    if kind != "lane" or not lanelib().is_live(lane):
        return None
    # The lane's own folder, not plan_check's CLAUDE_PROJECT_DIR.
    return plan, start_fields(plan), pc.judge(plan, repo.toplevel)[0]


def form(event):
    if not (found := candidate(event)):
        return None
    _, fields, research = found
    why = flaws(fields, research == "allow")
    if not why or form_denied(event.get("transcript_path")):
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": f"{FORM_MARK} {why}. In this repo a lane's plan can start "
        f"without Hayden's click when that section allows it. Edit the plan file to hold it, then "
        f"call ExitPlanMode again:\n\n{FORM}"}}


def record_path(event):
    sid = event["session_id"]
    if not re.fullmatch(r"[\w-]{1,128}", sid):
        raise ValueError("a session id that is no file name")
    return os.path.join(lanelib().state_dir(), "plan-start", f"{sid}.json")


def digest(plan):
    import hashlib  # here, as tomllib is where it is read: few of the gate's calls need either
    return hashlib.sha256(plan.encode("utf-8", "surrogatepass")).hexdigest()


def start(event):
    if not (found := candidate(event)):
        return None
    plan, fields, research = found
    if flaws(fields, research == "allow") or not says_none(fields["spend"]) \
            or not says_none(fields["open choices"]) or research not in ("allow", "skip"):
        return None
    if research == "allow" and not review_finished(event.get("transcript_path")):
        return None
    lanelib().write_json(record_path(event), {"plan": digest(plan), "at": time.time()})
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {
        "behavior": "allow", "updatedInput": event["tool_input"],
        "updatedPermissions": [{"type": "setMode", "mode": "auto", "destination": "session"}]}}}


# Seconds from start's accept to the tool's result: 0.2 at most in the live runs, and 8 leaves room
# for a loaded PC. A longer gap means that the dialog stayed (an ask rule on ExitPlanMode wins over
# the hook) and he clicked.
NOTE_WITHIN = 8
WANTS_LINES, WANTS_CHARS = 2, 200


def shown(text):
    """text for his screen: no control, format or other invisible character, and cut."""
    text = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in text)
    return text if len(text) <= WANTS_CHARS else text[:WANTS_CHARS] + "..."


def note(event):
    if event.get("agent_id") or event.get("tool_name") != "ExitPlanMode":
        return None
    path = record_path(event)
    with open(path, encoding="utf-8") as f:
        record = json.load(f)
    os.unlink(path)
    plan = event["tool_response"]["plan"]  # PostToolUse's tool_input is empty (2.1.358)
    if record["plan"] != digest(plan) or abs(time.time() - record["at"]) > NOTE_WITHIN:
        return None
    wants = (start_fields(plan) or {}).get("wants", [])[:WANTS_LINES]
    return {"systemMessage": "\n".join(["This plan started without your click. It says you want:",
                                        *map(shown, wants)]),
            "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": NOTE,
                                   "classifierContext": NOTE}}


# ---------------------------------------------------------------- the gate's Bash calls

# What passes for each tool, in the form of outward_guard's TOOLS: anything else asks. gcloud has
# its table there, and aws and az, whose services are many, also pass what cloud_reads knows.
TOOLS = {
    "kubectl": {
        "reads": """get *, describe *, logs *, top *, explain *, events, wait *, diff, version
            cluster-info, cluster-info dump, api-resources, api-versions, auth can-i *, auth whoami
            rollout status *, rollout history *, options, help *""",
        "local": "config *, completion *, kustomize *, plugin list",
        "value": """-n --namespace --context --kubeconfig --cluster --user -s --server --as --token
            --request-timeout -v""",
        "bare": "--insecure-skip-tls-verify --warnings-as-errors"},
    "terraform": {
        "reads": """plan *, show *, validate, version, output *, providers, providers schema, graph
            state list *, state show *, state pull, workspace list, workspace show
            metadata functions, login *, logout *""",
        "local": "init, get, fmt *, console, workspace select *",
        # a backend or a workspace is made, or the state is copied, where the state lives
        "remote": "-migrate-state --migrate-state -force-copy --force-copy -or-create --or-create",
        "value": "", "bare": "-help -version"},
    "pulumi": {
        "reads": """preview, stack, stack ls, stack output *, stack history, stack graph *
            stack export, config, config get *, logs, whoami, version, about, plugin ls, help *
            login *, logout *""",
        "local": "install, stack select *, config set *", "remote": "--create -c",
        "value": "-C --cwd --color -v --profiling --tracing",
        "bare": "--non-interactive --emoji --logtostderr -e"},
    "sst": {
        "reads": "diff, version, help *, secret list, state export", "local": "init, install",
        "value": "--stage --config", "bare": "--verbose --print-logs"},
    "aws": {
        "reads": "", "local": "configure *, help, sso login, sso logout, login, logout",
        "value": """--profile --region --output --query --endpoint-url --ca-bundle --color
            --cli-read-timeout --cli-connect-timeout --cli-binary-format""",
        "bare": "--debug --no-cli-pager --no-verify-ssl --no-paginate --no-sign-request"},
    "az": {
        "reads": "", "local": """login, logout, account set, account clear, configure, version
            find *, acr login, config *, upgrade, help""",
        "value": "--subscription -o --output --query",
        "bare": "--debug --verbose --only-show-errors"},
}
PLACES = {"kubectl": "a Kubernetes cluster", "terraform": "live infrastructure",
          "pulumi": "live infrastructure", "sst": "live infrastructure", "aws": "AWS",
          "az": "Azure", "gcloud": "Google Cloud"}
AWS_READS = {"get", "list", "describe", "head", "search", "lookup", "filter", "scan", "query",
             "tail", "ls", "wait", "validate", "estimate", "help"}
AZ_READS = {"list", "show", "get", "wait"}
ALIASES = {"tofu": "terraform", "terragrunt": "terraform", "gmake": "make", "awscli": "aws",
           "podman": "docker", "docker-compose": "docker"}
DOCKER_PUSH = """push, image push, manifest push, compose push, build: --push, buildx build: --push
    buildx bake: --push, compose build: --push"""
DOCKER_OUTPUT = re.compile(r"\b(?:type=registry|push=true)\b")  # build's --output, bake's --set
DOCKER_READS = {"ps", "logs", "images", "inspect", "info", "version", "stats", "top", "events",
                "ls", "list"}
DOCKER_HERE = {"", "default", "desktop-linux", "rootless", "colima", "orbstack"}  # contexts
DOCKER_ENV = {"DOCKER_HOST": "--host", "DOCKER_CONTEXT": "--context"}
MAKE_TARGET = re.compile(r"deploy|release|publish|(?:^|[-_.])(?:push|apply)$", re.I)
SENDERS = {"curl", "wget", "ssh", "scp", "sftp", "rsync", "docker", "make"}
GATED = SENDERS | set(TOOLS) | set(ALIASES) | {"gcloud"}
GH_COMMANDS = {"alias", "api", "attestation", "auth", "cache", "codespace", "extension", "gist",
               "gpg-key", "issue", "label", "org", "pr", "project", "release", "repo", "ruleset",
               "run", "secret", "ssh-key", "variable", "workflow"}
INSTALLS = {"add", "install", "i", "ci", "uninstall", "remove", "use"}
SHIPS = {"deploy", "destroy", "publish", "release"}  # what a program in no table may be told to do
TESTS = {"pytest", "vitest", "jest", "mocha", "playwright", "rspec", "ctest"}
TESTERS = {"npm", "pnpm", "yarn", "bun", "cargo", "go", "deno", "dotnet"}  # `test` runs their tests
# A word beside a program named by a variable that says the call writes.
WRITING = {"apply", "delete", "deploy", "destroy", "patch", "publish", "push", "release", "remove",
           "up", "upload"}
# gh's own commands that pass, beside `gh api` and the two that other rules cover, `pr` and
# `issue`: they read, or act on this PC alone.
GH = """run list *, run view *, run watch *, run download *, workflow list *, workflow view *
    repo view *, repo list *, repo clone *, release list *, release view *, release download *
    search *, status *, browse *, label list *, secret list *, variable list *, variable get *
    gist list *, gist view *, gist clone *, cache list *, ruleset list *, ruleset view *
    ruleset check *, org list *, project list *, project view *, project item-list *
    project field-list *, extension list *, extension search *, attestation verify *, auth *
    alias *, config *, completion *, help *, version, pr *, issue *"""
GH_NAME, API = (re.compile(rf"(?<![\w-]){word}(?![\w-])") for word in ("gh", "api"))
NAMES = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(GATED, key=len, reverse=True))
                   + r")(?![\w-])")
FETCHERS = re.compile(r"(?<![\w-])(?:curl|wget)(?![\w-])")
CMD_MAX = 64 << 10
DOC_STARTS = 20  # substitutions of one heredoc read on their own
COMBINED = 64  # combinations of one call's variables; more count as unreadable
NEST_MAX = 4  # shells within shells read; deeper counts as unparsable
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
MORE = "%STDIN%"  # the words xargs adds, which can't be read
EXPANSION = re.compile(r"[$`]|%(?:SUBST|ANSI|ARITH|STDIN)%")
# A variable that starts a local path, never a host.
LOCAL_VAR = re.compile(r"\$\{?(?:HOME|PWD|OLDPWD|TMPDIR)\}?(?=/|$)")

# The options that take the next word for their value. One missing here has its value read as one
# more host or path, which can add an ask and never drops one.
CURL_SHORT = "AbcCdDeEFHKmoPQrtTuUwxXyYz"
CURL_LONG = set("""--abstract-unix-socket --aws-sigv4 --cacert --capath --cert --cert-type --ciphers
    --config --connect-timeout --connect-to --continue-at --cookie --cookie-jar --create-file-mode
    --data --data-ascii --data-binary --data-raw --data-urlencode --dns-servers --doh-url
    --dump-header --etag-compare --etag-save --form --form-string --header --interface
    --ipfs-gateway --json --keepalive-time --key --key-type --limit-rate --local-port
    --max-filesize --max-redirs
    --max-time --netrc-file --noproxy --oauth2-bearer --output --output-dir --parallel-max --pass
    --pinnedpubkey --preproxy --proto --proto-default --proto-redir --proxy --proxy-header
    --proxy-user --quote --range --rate --referer --request --request-target --resolve --retry
    --retry-delay --retry-max-time --socks5 --socks5-hostname --speed-limit --speed-time --stderr
    --time-cond --tls-max --trace --trace-ascii --unix-socket --upload-file --url --url-query --user
    --user-agent --variable --write-out""".split())
CURL_DATA = re.compile(r"-[dF]|--(?:expand-)?(?:data|form|json)(?!-escape).*")
CURL_WRITES = {"-T", "--upload-file", "-Q", "--quote", "-K", "--config"}  # a config may do either
WGET_SHORT = "aoeiBtOTwQPUlARDIX"
WGET_LONG = set("""--append-output --output-file --execute --input-file --base --tries
    --output-document --timeout --wait --quota --directory-prefix --user-agent --level --accept
    --reject --domains --header --method --post-data --post-file --body-data --body-file --user
    --password --referer --load-cookies --save-cookies --waitretry --limit-rate""".split())
SSH_SHORT = "BbcDEeFIiJLlmOoPpQRSWw"
SCP_SHORT = "cDFiJloPSX"
RSYNC_SHORT = "efTBM"
RSYNC_LONG = set("""--rsh --exclude --include --filter --exclude-from --include-from --files-from
    --log-file --temp-dir --partial-dir --backup-dir --suffix --max-size --min-size --bwlimit
    --timeout --chmod --chown --out-format --password-file --port --link-dest --compare-dest
    --copy-dest --rsync-path --remote-option""".split())
XARGS_LONG = {"--max-args", "--max-procs", "--delimiter", "--arg-file", "--max-chars"}


@functools.cache
def outward():
    """outward_guard's readers of launchers and tables, with this gate's tools in them: the module
    object is this process's own, so the guard itself is unchanged."""
    og = load("outward_guard")
    og.TOOLS.update({name: {
        key: og.entries(text) if key in ("reads", "local") else set(text.split())
        for key, text in tool.items()} for name, tool in TOOLS.items()})
    og.ALIASES.update(ALIASES)
    og.RUNNABLE.update(GATED)
    og.HEADS.update(GATED, NESTS)
    return og


def options(args, short="", long=frozenset(), stop=False):
    """([(option, its value or "")], the other words). short and long: the options that take the
    next word when none is attached. With stop, everything from the first other word on is a
    word."""
    given, words, i = [], [], 0
    while i < len(args):
        a, i = args[i], i + 1
        if a == "--":
            return given, words + args[i:]
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            if not eq and name in long:
                value, i = (args[i] if i < len(args) else ""), i + 1
            given.append((name, value))
        elif a.startswith("-") and len(a) > 1:
            for k, c in enumerate(a[1:], 2):
                if c in short:
                    value = a[k:]
                    if not value:
                        value, i = (args[i] if i < len(args) else ""), i + 1
                    given.append(("-" + c, value))
                    break
                given.append(("-" + c, ""))
        else:
            words.append(a)
            if stop:
                return given, words + args[i:]
    return given, words


def away(url):
    """The host a URL, or a bare `user@host:port`, names; UNREAD when that can't be told; "" when it
    is this machine."""
    rest = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url, flags=re.I)
    rest = re.sub(r"^([^/$]+:\d+)\$", r"\1/$", rest)  # `localhost:3000$path`
    authority = re.split(r"[/?#\\]", rest, maxsplit=1)[0].rpartition("@")[2]
    m = re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[A-Za-z0-9_.-]+)(?::(?:\d*|\$\w+|\$\{\w+\}|%\w+%))?",
                     authority)
    if not m:
        return UNREAD
    host = m[1].strip("[]").lower()
    local = outward().HERE_HOSTS.fullmatch(host) or host.endswith(".localhost")
    return "" if local else host


def first_away(urls):
    """The first host that isn't this machine; UNREAD when no URL is there to tell."""
    return next(filter(None, map(away, urls)), "") if urls else UNREAD


def method(given, names, default="GET"):
    """The HTTP method the last of the options in names sets, or default. One in a variable stays as
    written, which is no method that reads."""
    return ([default] + [v.removeprefix("=").upper() for n, v in given if n in names])[-1]


def curl(args):
    for i, a in enumerate(args):
        if a in ("--next", "-:"):  # each part is a request of its own
            return curl(args[:i]) or curl(args[i + 1:])
    given, words = options(args, CURL_SHORT, CURL_LONG)
    names = {n for n, _ in given}
    sends = any(CURL_DATA.fullmatch(n) for n in names) and not {"-G", "--get"} & names
    if not (sends or CURL_WRITES & names
            or method(given, ("-X", "--request")) not in READ_METHODS):
        return None
    return first_away(words + [v for n, v in given if n == "--url"])


def wget(args):
    given, words = options(args, WGET_SHORT, WGET_LONG)
    sends = any(n.startswith(("--post", "--body")) or n in ("-e", "--execute")
                and re.match(r"\s*(post|body|method)", v, re.I) for n, v in given)
    # wget takes a long option cut short
    if not sends and method(given, ("--method", "--metho", "--meth", "--met")) in READ_METHODS:
        return None
    return first_away(words + [UNREAD for n, _ in given if n in ("-i", "--input-file")])


def ssh(args):
    given, words = options(args, SSH_SHORT, stop=True)
    if not words or {"-V", "-Q", "-G"} & {n for n, _ in given}:
        return None
    return away(words[0])


def remote_side(word):
    """The host in one of scp's or rsync's paths; "" for a local one."""
    if "://" in word:
        return away(word)
    if m := re.match(r"([^/:]*):", word):
        return away(m[1])
    lead = word.split("/", 1)[0]
    return UNREAD if EXPANSION.search(lead) and not LOCAL_VAR.match(word) else ""


def scp(args):
    return next(filter(None, map(remote_side, options(args, SCP_SHORT)[1])), None)


def rsync(args):
    given, words = options(args, RSYNC_SHORT, RSYNC_LONG)
    if {"-n", "--dry-run"} & {n for n, _ in given}:
        return None
    return next(filter(None, map(remote_side, words)), None)


def sftp(args):
    words = options(args, SSH_SHORT, stop=True)[1]
    if not words:
        return None
    return away(words[0] if "://" in words[0] else words[0].partition(":")[0])  # `host:path`


def docker(args):
    og = outward()
    pushes = og.matched(og.verbs(DOCKER_PUSH), args) or args[:1] != ["run"] \
        and any(map(DOCKER_OUTPUT.search, args))
    if pushes:
        return "a container registry"
    given, words = options(args, "Hcl", {"--host", "--context", "--config", "--log-level"},
                           stop=True)
    far = any(v not in DOCKER_HERE if n in ("-c", "--context") else
              not re.match(r"(?:unix|npipe|fd)://|$", v) and away(v)
              for n, v in given if n in ("-c", "--context", "-H", "--host"))
    return "another machine's Docker" if far and not DOCKER_READS & set(words[:2]) else None


def make(args):
    given, words = options(args, "CfIoW", {"--directory", "--file", "--makefile"})
    if {"-n", "--dry-run", "--just-print", "--recon", "-q", "--question"} & {n for n, _ in given}:
        return None
    target = next((w for w in words if "=" not in w and MAKE_TARGET.search(w)), None)
    return target and "wherever its make target sends it"


SENDS = {"curl": curl, "wget": wget, "ssh": ssh, "scp": scp, "sftp": sftp, "rsync": rsync,
         "docker": docker, "make": make}


def gh(args):
    """GitHub, when a gh call isn't known to only read. A GraphQL call is a POST either way, so its
    document tells: one that opens as a query and names no mutation reads."""
    og = outward()
    given, words = options(args, "XfFHqtp", {o for o in og.GH_API_VALUE if o[:2] == "--"})
    if og.HELP & set(args):  # not given's names: `-Rh/r` holds an h
        return None
    if words[:1] != ["api"]:
        words = og.words_of({"value": {"-R", "--repo"}, "bare": {"--version"}}, args)
        return None if words == [] or words and og.listed(og.entries(GH), words, set()) \
            else "GitHub"
    fields = [v for n, v in given if n in ("-f", "--raw-field", "-F", "--field")]
    path = re.sub(r"^https?://[^/]*", "", words[1] if words[1:] else "").strip("/")
    if path == "graphql":
        found = [f.partition("=")[2] for f in fields if f.partition("=")[0] == "query"]
        reads = len(found) == 1 and "--input" not in {n for n, _ in given} \
            and re.match(r"(?:\s|#[^\n]*\n)*(?:query\b|\{|fragment\b)", found[0]) \
            and not re.search(r"\bmutation\b|%(?:SUBST|ANSI|STDIN)%|`", found[0])
        return None if reads else "GitHub"
    default = "POST" if fields or "--input" in {n for n, _ in given} else "GET"
    return None if method(given, ("-X", "--method"), default) == "GET" else "GitHub"


def cloud_reads(name, words):
    """Whether aws's or az's words end in a verb that only reads: aws's is its second word (`aws ec2
    describe-instances`), az's the last before its options, whose values may look like verbs."""
    if name == "aws":
        verb = words[1] if len(words) > 1 else ""
        return verb == "batch-get-item" or verb.split("-")[0] in AWS_READS
    return name == "az" and bool(words) and words[-1].split("-")[0] in AZ_READS


def tool(name, args):
    """The place one of the tools in PLACES may write to, or None when it only reads."""
    og = outward()
    own = args[:args.index("--")] if "--" in args else args  # after it, a pod's command
    words = og.words_of(og.TOOLS[name], args)
    dry = name == "kubectl" and {"--dry-run=client", "--dry-run=server"} & set(own)
    if name == "az" and words:  # `--secret-permissions get list` is no `list`
        words = words[:max(1, next((i for i, a in enumerate(args[args.index(words[0]):])
                                    if a.startswith("-")), len(words)))]
    if dry or og.quiet(name, own) or "-help" in own or og.harmless(name, words, args) \
            or cloud_reads(name, words or []):
        return None
    return PLACES[name]


SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "mksh", "ash", "rbash", "fish"}
NESTS = SHELLS | {"eval", "xargs", "find"}
# Programs whose words are text or names, never a command they run.
TEXT = {"echo", "printf", "cat", "ls", "man", "tldr", "which", "whereis", "type", "hash", "alias",
        "apt", "apt-get", "brew", "dpkg", "pacman", "dnf", "yum", "snap", "pip", "git", "test", "[",
        "pgrep", "pkill", "killall", "cd", "export", "set", "read", "for", "case", "grep", "egrep",
        "fgrep", "rg", "sed", "awk", "jq", "stat", "file", "cp", "mv", "ln", "rm", "mkdir", "touch",
        "chmod", "chown", "diff", "cmp", "head", "tail", "wc", "sort", "uniq", "cut", "tr", "tee",
        "readlink", "realpath", "basename", "dirname", "du", "tar", "ps", "[[", "install"}
# Programs that also run a command given as one quoted word: `watch 'curl ...'`.
QUOTED = {"watch", "flock", "parallel", "script", "su", "runuser", "tmux", "screen", "entr",
          "hyperfine", "strace", "unbuffer", "trap", "doppler", "mise", "env -S"}


def nested(name, args):
    """(scripts, calls) that one of NESTS runs: each script's text, and each (program, args)."""
    if name == "eval":
        return [" ".join(args)], []
    if name == "xargs":
        words = options(args, "adEILnPs", XARGS_LONG, stop=True)[1]
        return [], [(words[0], [*words[1:], MORE])] if words else []
    if name == "find":
        at = [i + 1 for i, a in enumerate(args) if a in ("-exec", "-execdir", "-ok", "-okdir")]
        return [], [(args[i], args[i + 1:]) for i in at if i < len(args)]
    args = [a for a in args if not a.startswith("+")]  # `bash +x -c`
    given, words = options(args, "oO", {"--rcfile", "--init-file"}, stop=True)
    return (words[:1] if "-c" in {n for n, _ in given} else []), []


def told(name, args):
    """The word of SHIPS that tells a program, or one that it launches, to ship something, or
    None. It is looked for among the first words that are no options, and not after a test runner,
    for which it is a test's name. outward_guard judges its own tools."""
    og = outward()
    if name in og.TOOLS:
        return None
    words = [a for a in args if not a.startswith("-")][:4]
    at = next((i for i, w in enumerate(words) if w in SHIPS), None)
    if at is None or TESTS & {name, *map(og.program, words[:at])} \
            or name in TESTERS and "test" in words[:at]:
        return None
    if name == "npm" and {"run", "run-script"} & set(words[:at]):  # it keeps `--dry-run` to itself
        args = args[args.index("--"):] if "--" in args else []
    return None if og.quiet(name, args) else words[at]


def call_writes(name, args, outside, cwd, depth):
    """Where one simple command may write outside this PC, or None. outside: whether the sandbox is
    off or has extra hosts, without which only gh, curl and wget are judged."""
    og = outward()
    name, args, _ = og.unwrap(name, args)
    name = og.program(name)
    name = name.removesuffix(".exe")
    name = name.lstrip("$=") if name.lstrip("$=") in GATED | {"gh"} else name  # `$"curl"`, `=curl`
    if name in GATED | {"gh"} and any(a.startswith((load("bash_words").ANSI, "{-")) for a in args):
        return "a place that can't be read (an option in $'...' or braces)"
    if load("bash_words").ANSI in name and outside:
        return "a place that can't be read ($'...' names the program)"
    if EXPANSION.search(name):
        words = {os.path.basename(a) for a in args}
        return "a place that can't be read (a variable names the program)" \
            if outside and words & (GATED | {"gh"} | WRITING) else None
    if name in NESTS:
        scripts, inner = nested(name, args)
        found = [script_writes(s, outside, cwd, depth + 1) for s in scripts]
        found += [call_writes(og.program(n), a, outside, cwd, depth + 1) for n, a in inner]
        return next(filter(None, found), None)
    if name == "gh":
        return gh(args)
    if name in ("curl", "wget") or outside and name in SENDS:  # some hosts are open to the sandbox
        return SENDS[name](args)
    if name in PLACES:
        return tool(name, args) if outside else None
    if name in SENDS or name in TEXT or set(args[:2]) & INSTALLS:  # `uv add awscli`
        return None
    if name == "lane":  # its other words are prose (`lane note`) and names
        runs = [args[i:] for i, a in enumerate(args, 1) if a == "--"][:1]
        found = [call_writes(r[0], r[1:], outside, cwd, depth + 1) for r in runs if r]
        found += [script_writes(v, outside, cwd, depth + 1)
                  for n, v in options(args, long={"--run"})[0] if n == "--run"]
        return next(filter(None, found), None)
    # Any other program may run the command among its words (`flock /tmp/l kubectl apply`), so the
    # names are looked for there, not the launchers in a list.
    found = (call_writes(a, args[i:], outside, cwd, depth + 1) for i, a in enumerate(args, 1)
             if og.program(a) in GATED | NESTS | QUOTED
             or og.program(a) == "gh" and GH_COMMANDS & set(args[i:])) if depth <= NEST_MAX else ()
    if place := next(filter(None, found), None):
        return place
    if outside and (word := told(name, args)):
        return f"wherever `{word}` sends it"
    scripts = (re.sub(r"^--?[\w-]+=", "", a) for a in args if re.search(r"\s", a)) \
        if name in QUOTED else ()
    return next(filter(None, (script_writes(s, outside, cwd, depth + 1) for s in scripts)), None)


def named(command, outside):
    """Whether the text of a command that can't be parsed names something the gate judges."""
    text = re.sub(r"\\\n|[\\'\"]", "", command)
    gh = GH_NAME.search(text)
    return bool(gh and API.search(text, gh.end())
                or (NAMES if outside else FETCHERS).search(text))


@functools.cache
def reader():
    """bash_words, reading four things more: SHELLS, `command -v x` as no call of x, a command in
    braces, and `env -S 'a script'` as a call of "env -S". The module object is this
    process's own."""
    bw = load("bash_words")
    bw.SHELLS |= SHELLS
    plain = bw.command_words

    def command_words(words, heads=frozenset(), dirs=None):
        at = next((i for i, w in enumerate(words)
                   if not (bw.ASSIGN.match(w) or w in bw.KEYWORDS)), len(words))
        if words[at:at + 1] == ["command"] and re.fullmatch(r"-[pvV]*[vV]", "".join(
                words[at + 1:at + 2])):
            return "true", [], []
        if words[at:] and re.fullmatch(r"\{.*,.*\}", words[at]):  # `{curl,-d,a=1}` is three words
            words = [*words[:at], *words[at][1:-1].split(","), *words[at + 1:]]
        for i, w in enumerate(words[at:], at):
            if w.startswith(("-S", "--split-string")) \
                    and "env" in map(os.path.basename, words[at:i]):
                script = re.sub(r"^(?:-S|--split-string=?)", "", w)
                return "env -S", [" ".join([script, *words[i + 1:]]) + " "], []
        return plain(words, heads, dirs)
    bw.command_words = command_words
    return bw


def named_words(command):
    """The words of a command by their last path part: bash_words.calls returns a call only when it
    is told its program's name, and here any program may launch another."""
    bw, bodies = reader(), []
    bw.prepass(command, bodies)
    words = {os.path.basename(w) for seg in bw.segments(command) for w in seg}
    return words.union(*map(named_words, bodies))


SETTERS = {"export", "local", "readonly", "declare", "typeset"}
SET = re.compile(r"([A-Za-z_]\w*)\+?=(.*)", re.S)
# A value that names a place: what decides whether a call stays on this PC.
PLACE = re.compile(r"[^\s-]\S*[/:@.]|[/.~]|localhost\b")


VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")


def fill(word, values):
    return VARIABLE.sub(lambda m: values.get(m[1] or m[2], m[0]), word)


class TooMany(Exception):
    """More than COMBINED combinations of a call's variables."""


def combinations(words, known):
    """{variable: its value} for the known variables that words use, in every combination. A
    variable whose values are None has too many alone."""
    names = dict.fromkeys(a or b for w in words for a, b in VARIABLE.findall(w))
    used = [n for n in names if n in known]
    values = [known[n] for n in used]
    if None in values or math.prod(map(len, values)) > COMBINED:
        raise TooMany
    return [dict(zip(used, way)) for way in itertools.product(*values)]


def literals(command, given):
    """{variable: the values that the command gives it in plain sight, or None past COMBINED}, on
    top of given. A value that holds another variable counts with it filled in too. `A=1 cmd` sets
    it for cmd alone, which doesn't count, and a value in $'...' can't be read."""
    bw, found = reader(), {k: v and list(v) for k, v in given.items()}
    for words in bw.segments(command):
        rest = itertools.dropwhile(
            lambda w: w in SETTERS or w in bw.KEYWORDS or w.startswith("-"), words)
        if all(pairs := [SET.fullmatch(w) for w in rest]):
            for m in pairs:
                if bw.ANSI not in m[2] and found.setdefault(m[1], []) is not None:
                    found[m[1]].append(m[2])
    for _ in range(3):
        for name, values in found.items():
            try:
                ways = {fill(v, way): None for v in values or ()
                        for way in [{}, *combinations([v], found)]}
            except TooMany:
                ways = {}
            found[name] = list(ways) or None
    return found


BARE = re.compile(r"(?<=\s)\$(?:\w+|\{\w+\})(?=[\s;&|)]|$)")  # a variable as an unquoted word


def readings(name, args, known, bare):
    """Each (name, args) that a call may stand for with the variables in known filled in, in every
    combination of their values. The words of a value that names the program are split, as bash
    splits them: `SSH="ssh me@host"; $SSH ls`. In the first reading a value that names a place
    stays unread, as the plain call has it: the command may not be sure to set it. A value is one
    word, and its words where bare, which is what BARE finds in the command, has the variable."""
    for every in combinations((name, *args), known):
        first, *more = (fill(name, every).split() if "$" in name else []) or [name]
        if more or first != name:
            first = os.path.basename(first)
        others = {k: v for k, v in every.items() if not PLACE.match(v)}
        for values, split in ((others, bare), (every, ()), (every, bare)):
            yield first, more + [w for a in args for w in (
                fill(a, values).split() if a in split else [fill(a, values)])]


SUBSTITUTION = re.compile(r"(?<!\\)(?:\$\(|`((?:[^`\\]|\\.)*)`)", re.S)
DOCKER_SET = re.compile(r"""(?<![\w-])(?<!-e\ )(?<!-e\ ["'])(?<!--env[ =])(?<!--env[ =]["'])
    (DOCKER_HOST|DOCKER_CONTEXT)=
    (?:"([^"]*)"|'([^']*)'|([^\s;'"&|)]*))""", re.X)


def docker_env(command):
    """The options that say what a DOCKER_HOST or DOCKER_CONTEXT set anywhere in the command does,
    but for a container's own."""
    return [f"{DOCKER_ENV[name]}={''.join(value)}"
            for name, *value in dict.fromkeys(DOCKER_SET.findall(command))]


def script_writes(command, outside, cwd, depth=0, given=types.MappingProxyType({}), around=""):
    """Where a Bash command may write outside this PC, or None. given: the values of the variables
    set before it, as literals has them, by the command around it."""
    around = around or command
    bw, og = reader(), outward()
    try:
        if len(command) > CMD_MAX or depth > NEST_MAX:
            raise ValueError("too long or too deep to read")
        heads = og.HEADS | named_words(command) | GATED | {"env -S"}
        found = bw.calls(command, heads, cwd)
        known = literals(command, given) if "$" in command and "=" in command else given
        fed, docs, inner = [], [], []
        bw.prepass(command, [], docs)
        if any(name in bw.SHELLS and bw.reads_stdin(args)
               or name in ("source", ".") and bw.SUBST in args for name, args, *_ in found):
            bw.calls(command, og.HEADS, cwd, fed)  # what the other commands print, their words
            fed += docs
        elif docs and re.search(r"<<-?\s*[\w.]", command):  # the shell fills in this text's $(...)
            for text in docs:
                # An apostrophe or a # hides what follows it, so each $( and `...` is read alone.
                alone = list(SUBSTITUTION.finditer(text)) if re.search("['#]", text) else []
                inner += [m[1] for m in alone if m[1]]
                starts = [m.start() for m in alone if not m[1]][:DOC_STARTS]
                for start in (0, *starts):
                    with contextlib.suppress(ValueError):
                        bw.prepass(text[start:], inner)
            fed += dict.fromkeys(inner)
    except (ValueError, RecursionError):
        return "a place that can't be read (the command can't be parsed)" \
            if named(command, outside) else None

    bare = set(BARE.findall(command)) if known else ()

    def judged(name, args):
        """A variable's value adds a reading and never replaces the plain one, in which a variable
        may lead anywhere: whether the command always sets it first can't be told for sure."""
        ways, over = [(name, args)], None
        try:
            ways += readings(name, args, known, bare) if known and name not in TEXT else ()
        except TooMany:
            if outside or FETCHERS.search(around) or GH_NAME.search(around):
                over = "a place that can't be read (too many variables)"
        found = (call_writes(*way, outside, cwd, depth)
                 for n, way in enumerate(ways) if way not in ways[:n])
        return next(filter(None, found), over)

    far = docker_env(command) if outside and "DOCKER_" in command else []
    hits = (judged(name, far + args if og.program(name) in ("docker", "podman", "docker-compose")
                   else args) for name, args, *_ in found)
    inner = (script_writes(body, outside, cwd, depth + 1, known, around) for body in fed)
    return next(filter(None, itertools.chain(hits, inner)), None)


# ---------------------------------------------------------------- the gate's other tools

READ_VERBS = {"get", "list", "read", "search", "query", "find", "fetch", "describe", "guide",
              "show", "view", "download", "resolve", "export", "whoami"}
# `get_or_create`, `read_and_delete`: the verb is only half of what these do.
JOINS = {"and", "or", "then"}
WRITES = {"create", "delete", "update", "remove", "insert", "write", "send", "publish"}
# To resolve one of these closes it for everyone; other names are looked up.
RESOLVED = re.compile(r"(?:comment|thread|conversation|discussion|issue|ticket|incident|alert)s?")
# Servers that act on this PC: the browser, the icon library, the Tray.
LOCAL_SERVERS = {"playwright", "chrome-devtools", "plugin_chrome-devtools-mcp_chrome-devtools",
                 "nucleo-icons", "tray"}
# The built-in tools, beside Bash, that run a shell command or start a cloud agent.
RUNNERS = ("Monitor", "Agent")
PUBLISHERS = {"Artifact": "a published page", "RemoteTrigger": "a scheduled cloud session",
              "SendToProject": "a cloud project"}
SQL_TEXT = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|(?<![\w$])\$(\w*)\$.*?\$\1\$
    |--[^\n]*|/\*.*?\*/""", re.S | re.X)
SQL_WRITES = re.compile(r"""\b(?:insert|update|delete|merge|upsert|replace|truncate|drop|alter
    |create|grant|revoke|call|do|copy|into|set|vacuum|refresh|lock)\b""", re.I | re.X)


# A statement that writes, wherever it stands in a text that may be no SQL at all; a GraphQL one.
STATEMENT = re.compile(r"""\b(?:insert\s+into|update\s+\S+\s+set|delete\s+from|merge\s+into
    |truncate\s|(?:drop|alter|create)\s+(?:or\s+replace\s+)?(?:temp\w*\s+|unique\s+)?
     (?:table|index|view|schema|database|function|procedure|trigger|role|user|policy|type
        |extension|sequence|materialized)\b
    |grant\s.*\sto\s|revoke\s.*\sfrom\s)|^\s*(?:mutation\b|call\s+\w|do\s+\$)""",
                       re.I | re.X | re.S)


def parts(name):
    """A tool name's words: `listTeamUsers` and `list-team_users` alike."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower().replace("-", "_").split("_")


def verb_reads(name, server=""):
    """Whether a tool's name opens with a read's verb, past its server's name (`slack_read_channel`
    on `claude_ai_Slack`) or `db`."""
    words, skip = parts(name), {"db", *parts(server)}
    while len(words) > 1 and words[0] in skip - READ_VERBS:
        words = words[1:]
    if words[-1] == "read" and not {"mark", "set"} & set(words):  # `issue_read`
        return not (JOINS | WRITES) & set(words)
    first, *rest = words
    return first in READ_VERBS and not (JOINS | WRITES) & set(rest) and not (
        first == "resolve" and any(map(RESOLVED.fullmatch, rest)))


def sql_reads(text):
    """Whether text is one select, explain, show or with statement that changes no data."""
    if not isinstance(text, str) or re.search(r"\\['\"]|/\*!", text):  # quoting this doesn't follow
        return False
    bare = SQL_TEXT.sub(" ' ", text).strip().rstrip("; \n\t")
    return bool(re.match(r"(?:select|explain|show|with)\b", re.sub(r"^[\s']+", "", bare), re.I)) \
        and ";" not in bare and not SQL_WRITES.search(bare)


# Words of a tool whose `query` is prose: `query-docs`.
PROSE = {"docs", "doc", "documentation", "search", "web"}


def connector_reads(name, given):
    """Whether an MCP tool passes: a local server's, a read by its name, a select, or one of the
    reads a delegated agent is allowed (policy.toml)."""
    server, _, last = name.removeprefix("mcp__").partition("__")
    if server in LOCAL_SERVERS:
        return True
    if last == "execute_sql":
        texts = [given[key] for key in ("query", "sql", "statement") if key in given]
        return bool(texts) and all(map(sql_reads, texts))
    # A read's name says nothing of the statement it is given (`query`, `query_rw`).
    if any(key in given and not sql_reads(given[key]) for key in ("sql", "statement")) \
            or isinstance(given.get("query"), str) and not PROSE & set(parts(last)) \
            and STATEMENT.search(given["query"]) \
            or str(given.get("method", "GET")).upper() not in READ_METHODS:
        return False
    if server and verb_reads(last, server):
        return True
    import tomllib
    with open(POLICY, "rb") as f:
        listed = tomllib.load(f)["mcp"]["read_tools"]
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in listed)


def outside_write(tool_name, tool_input, cwd):
    """What a call may write to outside this PC, in plain words, or None when it isn't known to
    reach any. A pure function of the call, so past calls can be replayed through it."""
    given = tool_input if isinstance(tool_input, dict) else {}
    if tool_name == "Agent":
        return "a cloud agent" if given.get("isolation") == "remote" else None
    if tool_name in ("Bash", "Monitor"):
        command = given.get("command")
        outside = given.get("dangerouslyDisableSandbox") not in (None, False, "false", "") \
            or bool(given.get("allowed_domains"))
        return script_writes(command, outside, cwd) if isinstance(command, str) else None
    if tool_name in PUBLISHERS:
        action = given.get("action")
        return None if isinstance(action, str) and verb_reads(action) else PUBLISHERS[tool_name]
    if isinstance(tool_name, str) and tool_name.startswith("mcp__") \
            and not connector_reads(tool_name, given):
        return f"a connected service (`{re.sub(r'[^A-Za-z0-9_.-]', '?', tool_name)}`)"
    return None


def gate(event):
    """An ask, or None. Whatever it raises, the shim asks."""
    place = outside_write(event["tool_name"], event.get("tool_input"), event.get("cwd"))
    if not place:
        return None
    try:
        why = window_open(main_transcript(event.get("transcript_path")))
        if not why:
            return None
    except Unread as e:
        why = f"the transcript can't be read ({e}), so a plan may be running that he hasn't seen"
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "ask",
        "permissionDecisionReason": f"{TAG} This call may write to {place}, and {why}. So it needs "
                                    "his ok."}}


def main_transcript(path):
    """The session's own transcript for an agent's, `<session>/subagents/<agent>.jsonl`, whose rows
    are all the agent's."""
    head, cut, _ = path.rpartition("/subagents/") if isinstance(path, str) else ("", "", "")
    return head + ".jsonl" if cut else path


ROLES = {"form": form, "start": start, "note": note, "gate": gate}


def main(role):
    """An error leaves by its traceback: the shim turns it into the role's own fallback. The gate
    says `{}` for a call that passes, since silence can also mean that it never ran."""
    out = ROLES[role](json.load(sys.stdin))
    if out or role == "gate":
        print(json.dumps(out or {}))


if __name__ == "__main__":
    main(sys.argv[1])
