"""PreToolUse(ExitPlanMode) hook, the research gate; hooks/plan-check.sh runs it.

Every plan carries a `## Research` section whose first line is either a path to the saved
research file or `none needed: <why>`. This hook checks that before the plan dialog shows.

What it checks, in order:
  missing  The plan (tool_input.plan) has no heading whose text is "Research" (any level, case
           ignored, outside fenced code), or its first non-blank line is neither form: a
           `none needed` with no letter in its why, or a path that isn't a non-empty regular
           file. Denied every time, marker [practices:RESEARCH:missing], until the plan is fixed.
           A section runs from its heading to the next heading of any level. Its first line may
           carry a quote or list marker (`>`, `-`, `1.`) and backticks around it; a skip may
           carry emphasis (`**none needed:** why`), and its label may end in `:`, `-`, an en or
           em dash, `,`, `;`, `.`, `(` or a plain space (`None needed - a typo fix`). A path may
           also be a markdown link's target; it is absolute, `~/...`, or relative to the project
           dir (CLAUDE_PROJECT_DIR, else the payload's cwd). A bare path may carry trailing words
           (`<path> (the record below)`): when the whole line is no file, its first
           whitespace-delimited token is tried when it looks like a path (absolute, `~`, `./`, or
           holding a `/`), less one trailing `.`, `,`, `;` or `:`, and a deny names that token. A
           link or backticked path may lead trailing words too. So a path with spaces holds bare
           only as the whole line, else in backticks or as a link with its target in `<...>`
           (`[notes](<my notes.md>)`). Known limits of that fallback: a root file with no `/`
           (`NOTES.md (x)`) isn't tried, so name it bare or in backticks; and prose that starts with
           an existing file's path (`hooks/x.py: pending`) allows, as a bare existing path always
           has. Only the first line counts, so with several paths the first must hold. With several
           Research sections, only those at the shallowest Research heading level count (a step's
           own `### Research` under the plan's `## Research` is plan text): a valid path in any of
           them allows, else the last valid skip is a skip, else the last one's problem is the
           reason. One exception: a plan whose first heading is an H1 "Research" that is no valid
           section, with an H2 Research below, is titled Research, and that H1 is dropped first.
  skip     The section says `none needed: <why>`, and the plan text outside the section names a
           scope trigger (TRIGGERS): denied once, marker [practices:RESEARCH:skip], listing the
           words found. The model researches and links the file, or resends unchanged to confirm
           the skip. The window runs back to the latest typed prompt (a user row that is not
           isMeta and whose content is a string or holds a text block and no tool_result) or the
           latest ExitPlanMode result that isn't this hook's deny, so a later, different plan is
           checked again. An is_error ExitPlanMode result (or one whose tool_use isn't in the
           window) is this hook's deny only when its marker sits on the result's first line,
           after Claude Code's own "PreToolUse:ExitPlanMode hook error: " prefix (its wording
           is never matched, since a release may change it):
           a skip deny lets the plan through, a missing deny neither ends the window nor counts.
           Every other ExitPlanMode result ends it: an approval (not is_error, and it repeats
           the plan, which may quote a marker) or a rejection with feedback (whose text may
           paste one further in). No readable transcript: allowed (logged).
  path     A valid path: allowed, with no trigger check.

Measured on Claude Code 2.1.334 (a spike in plan mode, Haiku at medium):
  - A PreToolUse deny on ExitPlanMode reaches the model as "PreToolUse:ExitPlanMode hook error:
    <reason>" before any plan dialog; the model edits the plan file and resends in the same turn.
  - At the resend's PreToolUse the deny's tool_result row is already in the transcript, so the
    deny-once needs no state file. The call's own tool_use row is not in the transcript yet.
  - The payload carries session_id, transcript_path, cwd, permission_mode ("plan"),
    hook_event_name, tool_name "ExitPlanMode", tool_use_id and tool_input {"plan": the plan
    file's text at call time, "planFilePath": its absolute path}. The plan is read from
    tool_input.plan, never from the file.

The triggers trade precision for recall on purpose: a false positive costs one resend, while a
missed new dependency or auth change ships a decision nobody researched. Generic words that this
repo's own plans use for other things (session, token, role, table) only count in a narrower
phrase (a session cookie, an access token, a user role, a database table).

Off switch: the practices off file (bin/practices-gate, read through practices_check
.off_entries), never a repo setting. An engine-wide entry for the project, or a rule entry
RESEARCH or research-discipline:RESEARCH, turns both checks off.

Known limits: a path is checked for existence and size only, never its content or whether it
belongs to this plan. Setext headings (a line of === under "Research") don't count. A deny's
marker in an is_error tool_result whose tool_use isn't in the window counts as this hook's.
Rejection feedback that pastes a marker counts as a deny only if Claude Code ever puts the
feedback on the rejection's first line (on 2.1.334 it follows "the user said:" and a newline). A
task notification is a user row with string content, so one
arriving between the skip deny and the resend opens a new window and costs one more resend.

Subagent payloads (agent_id) and other tools are skipped; a missing plan is logged and allowed.
Fails open but loud: an exception is logged to the practices errors.log (kind "crash", which the
next session start reports) and allows the plan; if python3 can't run this module at all the
launcher prints a systemMessage saying the research gate is down.
"""
import importlib.util
import json
import os
import re
import stat
import sys


def _load_engine():
    """hooks/practices_check.py beside this file's real path, loaded by its path and compiled
    from its source: the hooks dir never joins sys.path and no cached .pyc is read, as
    practices_check loads bash_words."""
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "practices_check.py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(
        importlib.util.spec_from_file_location("practices_check", path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
    return mod


pc = _load_engine()

MISSING = "[practices:RESEARCH:missing]"
SKIP = "[practices:RESEARCH:skip]"
RULE_IDS = {"RESEARCH", "research-discipline:RESEARCH"}
FORMS = ("Every plan carries a `## Research` heading followed by a line `none needed: <why>` or "
         "a path to the saved research file (absolute, `~/...`, or relative to the project).")
PLAN_MAX = 1 << 20  # characters of the plan read; past this the rest is ignored
QUOTE_MAX = 200
TRIGGERS_SHOWN = 6

# The scope triggers, each case-insensitive with word boundaries. Expect false positives: each
# costs one resend, after which the skip stands. Kept in this one constant so the list is easy
# to read and tune.
TRIGGERS = re.compile("|".join((
    # a decision record
    r"\bdecision records?\b", r"\bADRs?\b",
    # a new dependency
    r"\bnew (?:dependency|dependencies|deps?|packages?|librar(?:y|ies))\b",
    r"\b(?:npm|pnpm|yarn|bun|pip3?|uv|poetry|cargo|gem|bundle|composer|go)\s+"
    r"(?:install|add|i|get|require)\b",
    r"\bpackage\.json\b", r"\brequirements[\w.-]*\.txt\b", r"\bpyproject\.toml\b",
    r"\bCargo\.(?:toml|lock)\b", r"\bGemfile(?:\.lock)?\b", r"\bgo\.(?:mod|sum)\b",
    r"\b(?:package-lock\.json|pnpm-lock\.yaml|yarn\.lock|poetry\.lock|uv\.lock|bun\.lockb?"
    r"|composer\.(?:json|lock))\b", r"\blockfiles?\b",
    # a new service, endpoint, route or webhook
    r"\bnew (?:[\w-]+ ){0,2}?(?:micro)?services?\b", r"\bendpoints?\b", r"\bAPI routes?\b",
    r"\broute handlers?\b", r"\bwebhooks?\b",
    # the data model
    r"\b(?:create|alter|drop|new|database|db|sql|postgres|supabase)\s+tables?\b",
    r"\bschemas?\b", r"\bmigrations?\b",
    r"\b(?:add|new|drop|rename|alter)\s+(?:an?\s+|the\s+)?columns?\b",
    # sign-in and secrets
    r"\bsign[- ]?(?:in|up)s?\b", r"\blog[- ]?ins?\b",
    r"\bauth(?:n|z|entication|enticate|orization|orize)?\b", r"\bOAuth\d?\b",
    r"\bsession (?:cookie|token|id|store|storage|expiry|timeout)s?\b",
    r"\b(?:user|login|auth) sessions?\b",
    r"\b(?:access|refresh|auth|bearer|api|session|csrf|id)[ _-]?tokens?\b", r"\bJWTs?\b",
    r"\bpasswords?\b", r"\bAPI[ _-]?keys?\b", r"\bcredentials?\b",
    # permissions
    r"\bpermissions?\b", r"\b(?:user|admin|access|database|db|iam)\s+roles?\b",
    r"\brole[- ]based\b", r"\bRBAC\b", r"\bRLS\b", r"\brow[- ]level security\b",
    r"\b(?:RLS|row[- ]level|security|access|storage|bucket|IAM|CORS|CSP)\s+polic(?:y|ies)\b",
    r"\btrust boundar(?:y|ies)\b",
)), re.I)

HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?")  # greedy: linear, stripped after
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
# The label, emphasis, one separator (`:`, `-`, en or em dash, `,`, `;`, `.`, `(`, or none
# after a space), more emphasis, then the why.
NONE_NEEDED = re.compile(r"none[ -]needed(?![A-Za-z0-9-])(?:\*{1,2}|_{1,2})?\s*"
                         r"[:\-–—,;.(]?(?:\*{1,2}|_{1,2})?(.*)", re.I | re.S)
LEAD = re.compile(r"(?:(?:>|[-*+](?=\s)|\d{1,9}[.)](?=\s))\s*)+")  # linear: each starts non-space
# Linear: a bracketed target may hold spaces, a bare one can't (as in CommonMark), so no part
# of the target can also be read as the title's leading space.
LINK = re.compile(r'\[[^\]]*\]\(\s*(?:<([^<>\n]+)>|([^\s()<>"]+))(?:\s+"[^"]*")?\s*\)[.,;:]?')
LETTER = re.compile(r"[^\W\d_]")

# The transcript reader, as hooks/ask_check.py's: entries from the end back, until TAIL_MAX
# bytes of user and assistant rows or READ_MAX bytes in all. Claude Code's own bulk rows (an
# api-request-blob runs to 2.4 MB) never count toward TAIL_MAX.
CHUNK = 1 << 18
TAIL_MAX = 8 << 20
READ_MAX = 64 << 20
NOT_ENTRIES = (b'{"type":"api-request', b'{"type":"attachment"', b'{"type":"file-history')


# ---------------------------------------------------------------- the plan

def headings(lines):
    """(index, level, text) for each ATX heading outside fenced code."""
    out, fence = [], None
    for i, line in enumerate(lines):
        m = FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not m.group(2).strip():
                fence = None
            continue
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = m.group(1)
            continue
        h = HEADING.fullmatch(line)
        if h:
            text = closed(h.group(2) or "")
            out.append((i, len(h.group(1)), text))
    return out


def closed(text):
    """A heading's text without its closing run of `#`, which counts only after whitespace or
    alone. String methods, not a regex: a backtracking `[ \\t]+#+$` is quadratic on a long
    run of spaces."""
    text = text.strip()
    bare = text.rstrip("#")
    if bare != text and (not bare or bare[-1] in " \t"):
        text = bare.strip()
    return text


def is_research(text):
    return text.strip("*_ ").rstrip(":").strip("*_ ").casefold() == "research"


def sections(plan):
    """(first line, start, end, level) for each Research section, its lines [start, end): from
    its heading to the next heading of any level, so a sub-heading under it is plan text."""
    lines = plan.splitlines()
    hs = headings(lines)
    out = []
    for n, (i, level, text) in enumerate(hs):
        if is_research(text):
            end = hs[n + 1][0] if n + 1 < len(hs) else len(lines)
            first = next((line.strip() for line in lines[i + 1:end] if line.strip()), "")
            out.append((first, i, end, level))
    return out


def unwrap(line):
    """The line without its leading quote and list markers (`>`, `-`, `*`, `+`, `1.`, `1)`)
    or backticks around the whole of it as one span (so `a` and `b` keeps its backticks)."""
    m = LEAD.match(line)
    line = line[m.end():].strip() if m else line
    m = re.fullmatch(r"(`+)([^`]+)\1", line)
    return m.group(2).strip() if m else line


def none_needed(line):
    """None when line isn't a skip; else its why (empty when it gives none). Emphasis around
    the label or the whole line is dropped: `**none needed:** why`, `__none needed__: why`,
    `*none needed: why*`, and so are backticks around the label alone, its separator inside
    or out (`none needed`: why, `none needed:` why, **`none needed`**: why)."""
    line = re.sub(r"^(?:\*{1,2}|_{1,2})", "", line)
    line = re.sub(r"^`(none[ -]needed[ \t]?[:\-–—,;.]?)`", r"\1", line, flags=re.I)
    m = NONE_NEEDED.match(line)
    if not m:
        return None
    return re.sub(r"(?:\*{1,2}|_{1,2})$", "", m.group(1).strip())


def path_of(line):
    """(the paths the line may name, in the order tried, whether it is marked as one). A marked
    line, a link target or backticks around the whole line or leading it before trailing words,
    names one path. An unmarked line names itself, then its first whitespace-delimited token
    without one trailing `.`, `,`, `;` or `:` when that differs and looks like a path
    (looks_like_path), so `<path> (the record below)` names <path> and `TODO: later` doesn't
    name TODO, while a path with spaces holds only as the whole line, in backticks or as a
    link whose target is in `<...>`."""
    m = LINK.fullmatch(line)
    if m:
        return [m.group(1) or m.group(2)], True
    m = re.fullmatch(r"`([^`]+)`[.,;]?", line)
    if m:
        return [m.group(1).strip()], True
    # a link or backticked path that leads the line, words after it: the lead is the path
    m = LINK.match(line)
    if m and line[m.end():m.end() + 1].isspace():
        return [m.group(1) or m.group(2)], True
    m = re.match(r"`([^`]+)`[.,;:]?(?=\s)", line)
    if m:
        return [m.group(1).strip()], True
    words = line.split()
    token = words[0] if words else line
    if len(token) > 1 and token[-1] in ".,;:":
        token = token[:-1]
    return ([line, token] if token != line and looks_like_path(token) else [line]), False


def looks_like_path(path):
    return path.startswith(("/", "~", "./")) or ("/" in path and not re.search(r"\s", path))


def project_dir(event):
    d = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd")
    return d if isinstance(d, str) and d else None


def resolve(path, project):
    path = os.path.expanduser(path)
    if os.path.isabs(path):
        return path
    return os.path.join(project, path) if project else None


def is_research_file(path):
    """A regular non-empty file, links followed; never opened."""
    try:
        st = os.stat(path)
    except (OSError, ValueError):  # ValueError: a NUL in the path
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size > 0


def quote(text):
    return text if len(text) <= QUOTE_MAX else text[:QUOTE_MAX] + "..."


def judge_one(plan, found, project):
    """One Research section's verdict, as judge's. A path line allows when any path it names
    (path_of) is a research file; else the deny names the last one tried: on an unmarked line
    with trailing words, the first word when it looks like a path, else the whole line."""
    first, start, end, _ = found
    if not first:
        return "missing", "The plan's Research section is empty."
    line = unwrap(first)
    why = none_needed(line)
    if why is not None:
        if not LETTER.search(why):
            return "missing", ("The plan's Research section says none needed without a reason "
                               "(empty why).")
        lines = plan.splitlines()
        return "skip", "\n".join(lines[:start] + lines[end:])
    paths, marked = path_of(line)
    for path in paths:
        full = resolve(path, project)
        if full and is_research_file(full):
            return "allow", full
    path = paths[-1]
    if marked or looks_like_path(path):
        return "missing", ("The plan's Research section names a path that isn't a non-empty "
                           f"file (path not found: {quote(path)}).")
    return "missing", ("The plan's Research section's first line is neither `none needed: <why>` "
                       f"nor a path to an existing non-empty file; got: {quote(first)}")


def judge(plan, project):
    """("allow" | "missing" | "skip", detail): missing's detail says what was wrong, skip's
    is the plan text outside the section. Only the Research sections at the shallowest level
    count: the plan's own is the top one, and a step's sub-heading named Research is plan text.
    A plan whose first heading is an H1 "Research" that is no valid section, with an H2
    Research below, is titled Research: that H1 is dropped before the levels are compared.
    Among them a valid path in any allows; else the last valid skip is a skip; else the last
    one's problem, since a plan's real section is usually the later one."""
    found = sections(plan)
    if not found:
        return "missing", "The plan has no Research section."
    verdicts = [judge_one(plan, f, project) for f in found]
    title = found[0][3] == 1 and found[0][1] == headings(plan.splitlines())[0][0]
    if title and verdicts[0][0] == "missing" and any(f[3] == 2 for f in found):
        found, verdicts = found[1:], verdicts[1:]  # the plan's title, not its section
    top = min(f[3] for f in found)
    verdicts = [v for f, v in zip(found, verdicts) if f[3] == top]
    for kind in ("allow", "skip"):
        hits = [v for v in verdicts if v[0] == kind]
        if hits:
            return hits[-1]
    return verdicts[-1]


def triggers(text):
    """The trigger words in text, as first spelled, unique by case, in first-seen order."""
    seen = {}
    for m in TRIGGERS.finditer(text):
        seen.setdefault(m.group(0).lower(), m.group(0))
    return list(seen.values())


# ---------------------------------------------------------------- the transcript

def entry(line):
    """A main-chain user or assistant entry with a message object, or None."""
    if b'"user"' not in line and b'"assistant"' not in line:
        return None
    try:
        e = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if (not isinstance(e, dict) or e.get("type") not in ("user", "assistant")
            or e.get("isSidechain") or not isinstance(e.get("message"), dict)):
        return None
    return e


def newest_first(path):
    with open(path, "rb") as f:
        end = f.seek(0, os.SEEK_END)
        pos, carry, kept = end, b"", 0
        while pos > 0 and end - pos < READ_MAX and kept < TAIL_MAX:
            step = min(CHUNK, pos)
            pos -= step
            f.seek(pos)
            lines = (f.read(step) + carry).split(b"\n")
            carry = lines.pop(0) if pos > 0 else b""
            for line in reversed(lines):
                e = None if line.startswith(NOT_ENTRIES) else entry(line)
                if e:
                    kept += len(line)
                    if kept > TAIL_MAX:
                        return
                    yield e


def blocks(e):
    c = e["message"].get("content")
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


def typed(e):
    """A prompt the user typed: not isMeta, and string content or a text block with no
    tool_result."""
    if e["type"] != "user" or e.get("isMeta"):
        return False
    if isinstance(e["message"].get("content"), str):
        return True
    kinds = {b.get("type") for b in blocks(e)}
    return "text" in kinds and "tool_result" not in kinds


def result_text(b):
    c = b.get("content")
    if isinstance(c, list):
        return "\n".join(str(x.get("text") or "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def skip_denied(path):
    """Did this hook's skip deny already reach the model since the window opened? The window
    runs back to the last typed prompt or the last ExitPlanMode result that isn't this hook's
    deny, whichever is later: a plan after an approval (never is_error) or a rejection (is_error
    with none of this hook's markers on its first line) is a new plan. A missing deny neither
    ends the window nor counts. A result goes by its tool_use id's name (a ToolSearch result
    may name ExitPlanMode in its blocks); an id with no tool_use in the window counts as
    ExitPlanMode for the denies only."""
    rows = []
    for e in newest_first(path):
        if typed(e):
            break
        rows.append(e)
    names = {b.get("id"): b.get("name") for e in rows if e["type"] == "assistant"
             for b in blocks(e) if b.get("type") == "tool_use"}
    for e in rows:  # newest first
        if e["type"] != "user":
            continue
        for b in reversed(blocks(e)):
            if b.get("type") != "tool_result":
                continue
            name = names.get(b.get("tool_use_id"))
            if name not in (None, "ExitPlanMode"):
                continue
            if not b.get("is_error"):
                if name == "ExitPlanMode":  # an approval, whatever the plan it repeats says
                    return False
                continue
            text = result_text(b)
            mark = marker(text)
            if mark == SKIP:
                return True
            if mark == MISSING:
                continue
            if name == "ExitPlanMode":  # a rejection with feedback
                return False
    return False


def marker(text):
    """SKIP, MISSING or None: the first of this hook's markers anywhere on text's first line,
    which a deny's holds after Claude Code's prefix. A deny's reason opens with its own marker,
    so one it quotes later (a missing deny's bad line) never counts. A rejection's feedback
    starts on a later line, so a pasted marker there is no deny, whatever the prefix's length."""
    line = text.partition("\n")[0]
    i = line.find("[practices:RESEARCH:")
    for mark in (SKIP, MISSING):
        if i >= 0 and line.startswith(mark, i):
            return mark
    return None


# ---------------------------------------------------------------- the hook

def turned_off(project):
    entries, _ = pc.off_entries(project)
    return any("rule" not in e or e["rule"] in RULE_IDS for e in entries)


def deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def decide(event):
    """The hook's output for one event, or None to allow."""
    if (not isinstance(event, dict) or event.get("agent_id")
            or event.get("tool_name") != "ExitPlanMode"):
        return None
    plan = (event.get("tool_input") or {}).get("plan") \
        if isinstance(event.get("tool_input"), dict) else None
    if not isinstance(plan, str):
        pc.log("plan-missing", f"plan_check: no tool_input.plan sid={event.get('session_id')}")
        return None
    project = project_dir(event)
    verdict, detail = judge(plan[:PLAN_MAX], project)
    if verdict == "allow":
        return None
    if verdict == "missing":
        if turned_off(project):
            return None
        return deny(f"{MISSING} {detail} {FORMS} Edit the plan file and call ExitPlanMode again.")
    words = triggers(detail)
    if not words or turned_off(project):
        return None
    path = event.get("transcript_path")
    try:
        if not isinstance(path, str) or not os.path.isfile(path):
            raise FileNotFoundError("no transcript")
        if skip_denied(path):
            return None
    except OSError as e:
        pc.log("transcript-unread", f"plan_check: skip check allowed, {type(e).__name__}: {e}")
        return None
    return deny(f"{SKIP} The plan says no research is needed but names: "
                f"{', '.join(words[:TRIGGERS_SHOWN])}. Research is expected for a decision "
                "record, a new dependency, service, endpoint or table across a trust boundary, "
                "or a sign-in, permission or data-model change. Research it, save the file and "
                "put its path in the Research section, or resend the plan unchanged to confirm "
                "the skip.")


def main():
    out = decide(json.load(sys.stdin))
    if out:
        print(json.dumps(out))


def run():
    try:
        main()
    except Exception as e:  # noqa: BLE001  allow and loud: the next session start reports it
        pc.log("crash", f"plan_check: {type(e).__name__}: {e}")


if __name__ == "__main__":
    run()
