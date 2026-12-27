"""The setup improver's collector (PLAN.md, "Next: the setup improver", Design 1, step 1): counts
problems in past Claude Code sessions, by script, with no model call.

  improver_collect.py collect [--days N] [--jobs N] [--out DIR]
  improver_collect.py report [--since DATE] [--until DATE] [--out DIR]
  improver_collect.py compare --at DATE [--metric NAME ...] [--out DIR]
  improver_collect.py mark-read --until TIME [--out DIR]
  improver_collect.py due --hook

`due --hook` is the SessionStart body (hooks/improver-due.sh). Once a week it starts `collect` in
the background, and it prints one line for the person when a run failed, never finished, or none
has passed for two weeks. `lane ls` in dotclaude prints the same line, and how many moments wait
for a reader (board_line). `mark-read` ends a reading round: it saves the time the round's excerpts
went up to, which `improver_round.py bundle` prints.

`collect` reads the main-thread transcripts under ~/.claude/projects and keeps one row of counts
per session per UTC day. A rerun replaces the days it covers. Each metric has a base, the thing
that had to happen for it to be possible (base_of), so a rate is sessions with the metric over
sessions with its base. The person's corrections can't be told from questions by pattern (45 hits
read by hand, most of them questions), so they are never counted: a hit is only kept as a
`maybe-correction` excerpt for a reader.

Every run first scans SAMPLE, a made-up transcript holding each known problem and some decoys, and
fails unless it finds exactly EXPECTED. It also fails when it reads no session, or when many
sessions hold none of a record kind it relies on (Claude Code moved the format). A failed run
saves no counts.

Files, in $XDG_STATE_HOME/dotclaude/improver (0700, each file 0600), never in a git work tree:
  rows.jsonl      the counts; they outlive the transcripts, which Claude Code deletes
  reading.jsonl   flagged excerpts a reader may see
  test.jsonl      flagged excerpts of the held-back half: nobody who proposes a change reads it
  salt            the random key that splits the pieces of work into those halves
  state.json      when it last ran, how it ended, the models seen, files past their size limit, and
                  how far the last round read

Known limits: main sessions only, never a subagent's own transcript; this device's sessions only;
command patterns read the text of a command, so `sh -c '...'` and `git checkout FILE` pass unseen,
and a discard in a throwaway repo counts like any other; most PR texts are `unseen`, since sessions
edit them by script before publishing; a forked session (/branch) repeats its
parent's history under its own id, so both count it (no call id was in two files over 30 days,
2026-12-21: dedupe by call id if forks become common); a guard that let a call through
because it crashed leaves nothing in a transcript to count, and one that asks when it can't run
(push-guard, outward-guard) counts as a prompt, since a prompt's record names no hook; a refusal
with no decision recorded (`prompt:unknown`) may be a running call stopped with Esc, which most
records don't tell apart (82 of 89 over 30 days, 2026-12-23); of what
outward-guard asks about, only the commands in RISKY count, so `gh workflow run`, `gh release`, netlify
or fly don't (under 40 calls over 30 days, 2026-12-22: too few to compare).
Stdlib only."""
import argparse
import collections
import concurrent.futures
import contextlib
import datetime
import fcntl
import glob
import hashlib
import hmac
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "skills", "exam-prep", "scripts"))
try:
    import condense  # noqa: E402  who typed what: one reading, shared with the exam-prep retro
except Exception as e:  # `due` must still run, to say why no run can pass
    condense, CONDENSE_ERROR = None, e

DAY = 86400
EVERY_DAYS = 7
RETRY_DAYS = 1
SILENT_DAYS = 14
RUN_MAX = 3600           # a run started longer ago than this and not finished has died
KEEP_EXCERPT_DAYS = 180
FORMAT_MIN = 20          # sessions from which a missing record kind means the format moved
BAD_LINES_MAX = 0.05
COMPARE_DAYS = 28
COMPARE_MIN = 20         # sessions with the base, on each side
WEEK_MIN = 5
STATUS_LINES = 120       # handoff-check's STATUS_LIMIT
MEMORY_LINES = 200       # Claude Code loads no more of MEMORY.md
CLIP = 600
WRITTEN_MAX = 1 << 16    # characters kept of a file the session wrote, to find a commit message
NEXT_CALLS = 3           # calls of the same tool within which a refused one counts as retried
COUNTING = 3             # raised when a metric changes meaning or a new one needs its past days:
                         # the next run recounts every day it can
SKIP = (b'{"type":"api-request', b'{"type":"data-flow', b'{"type":"file-history')
REFUSED_AS = {"AskUserQuestion": "you:refused-question", "ExitPlanMode": "you:refused-plan"}
DIALOGS = tuple(REFUSED_AS)

HOOK_ERROR = re.compile(r"^\s*(?:Error: )?(?:Pre|Post)ToolUse:\S+ hook error: ")
STOPPED = re.compile(r"\bstopped while running\b")
HOOK_PREFIX = re.compile(r"^\[command hook \d+\]:?\s*")
BRACKET_TAG = re.compile(r"^\[([a-z][\w-]*(?::[\w-]+){0,2})(?::[^\]\n]*)?\]")
WORD_TAG = re.compile(r"^([a-z]+(?:-[a-z]+)*-(?:guard|check|gate|policy))\b")
GUARD_DOWN = re.compile(r"\bcould ?n[o']t run\b|\bcould not (?:run|judge)\b"
                        r"|\bmissing(?:, failed or timed out| or failed)\b"
                        r"|\bgot no hook event\b|\bevent holds a NUL byte\b|\bcan't run\b"
                        r"|\bhooks are down\b|\b(?:gate|check) failed \(|\bguard error \("
                        r"|\bcheck ran out of time \(|\bcould not verify `|\bcouldn't check it for\b", re.I)
SHIM_GONE = re.compile(r"^(?:\S*/)?(?:ba)?sh: (?:line \d+: )?\S*hooks/([\w.-]+)\.sh: ")  # bash's words
FILE_TAG = {"gh-publish-check": "gh-publish", "git-protected-guard": "git-protected",  # its file's
            "outward-guard": "outward"}  # name, where a guard's own messages start with another
MAYBE_CORRECTION = re.compile(
    r"^(?:no\b|nope|wrong|stop\b|wait\b|don'?t\b|not what|undo|revert)"
    r"|\b(?:i (?:already )?(?:said|told you|asked)|that'?s (?:wrong|not)|not what i"
    r"|you (?:forgot|missed|didn'?t|should(?:n'?t| have))|why (?:did|didn'?t) you"
    r"|still (?:wrong|broken|not))\b", re.I)
EM_DASH = re.compile("\\u2014")
ATTRIBUTION = re.compile(r"co-authored-by:\s*claude|generated with \[?claude", re.I)
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"\\]?)(\w+)\1?")
LINE_END = re.compile(r"(?<!\\)\n")
QUOTED = re.compile(r"\\.|(?<!\S)#[^\n]*|'[^']*'|\"(?:[^\"\\]|\\.)*\"", re.S)
AT = (r"(?:^|[;&|(\n]|\b(?:then|do|else)\s)\s*(?:[A-Za-z_]\w*=\S*\s+)*"
      r"(?:(?:sudo|command|timeout\s+\S+)\s+)*")
GIT = AT + r"git\s+(?:-[cC]\s+\S+\s+|-[\w-]+(?:=\S+)?\s+)*"  # one way to match an option
RISKY = {
    "discard": re.compile(
        GIT + r"(?:checkout\s+(?:[^;&|\n]*\s)?(?:--|\.|-f|--force)(?=[\s;&|)]|$)"
        r"|switch\s+[^;&|\n]*(?:-f\b|--force\b|--discard-changes)"
        r"|restore\s+(?!(?=[^;&|\n]*(?:--staged\b|-S\b))(?![^;&|\n]*(?:--worktree\b|-S?W\b)))"
        r"|stash\s+(?:drop|clear)\b|reset\s+[^;&|\n]*--(?:hard|merge)\b"
        r"|clean\s+(?![^;&|\n]*(?:(?<=\s)-[a-zA-Z]*n|--dry-run))"
        r"[^;&|\n]*(?:(?<=\s)-[a-zA-Z]*f|--force))"),
    "delete-ref": re.compile(GIT + r"(?:branch\s+(?:[^;&|\n]*\s)?(?:-[a-zA-Z]*[dD]\b|--delete\b)"
                                   r"|tag\s+(?:-d\b|--delete\b))"),
    "publish": re.compile(AT + r"(?:npm|pnpm|yarn|bun)\s+publish\b(?![^;&|\n]*--dry-run)"),
    "deploy": re.compile(AT + r"(?:(?:npx|bunx|pnpm\s+exec|pnpm\s+dlx)\s+)?(?:(?:wrangler|vercel|firebase)"
                              r"\s+(?:\w+\s+)?deploy\b(?![^;&|\n]*(?:--dry-run|--help))"
                              r"|vercel\s+[^;&|\n]*--prod\b"
                              r"|(?:npm|pnpm|yarn|bun)\s+run\s+deploy\b)"),
    "db-write": re.compile(AT + r"(?:(?:npx|bunx)\s+)?supabase\s+(?:db\s+(?:push|reset)|migration\s+up)\b"),
    "push": re.compile(GIT + r"push\b(?![^;&|\n]*--dry-run)"),
}
SQL_WRITE = re.compile(r"(?:^|[;()'\"\n])\s*(?:insert\s+into|update\s+\S+\s+set|delete\s+from|drop\s+\w+"
                       r"|alter\s+\w+"
                       r"|create\s+\w+|truncate|grant|revoke)\b", re.I)
PSQL = re.compile(AT + r"psql\b")
COMMIT = re.compile(GIT + r"commit\b")
PR_TEXT = re.compile(AT + r"gh\s+pr\s+(?:create\b"
                          r"|edit\b(?=[^;&|]*\s(?:--body|--title|-[btF]\b)))")
TEXT_FILE = re.compile(r"(?:\s-F|\s--file|\s--body-file)(?:\s+|=)(\"[^\"]*\"|'[^']*'|\S+)")
TEXT_ARG = re.compile(r"\s(?:-\w*m|--message|--body|-b|--title|-t)(?:\s+|=)?"
                      r"(\"(?:[^\"\\]|\\.)*\"?|'[^']*'|[^\s-]\S*)")
CAT_FILE = re.compile(r"\$\(\s*(?:cat\s+|<\s*)([^\s()<>|;&]+)\s*\)")
EXPANDS = re.compile(r"(?<!\\)(?:\$[\w({]|`)")
WRITE_HEREDOC = re.compile(
    r"(?:\bcat\b[^\n]*?(>>?)|\btee\b(\s+-a\b)?)\s*(\"[^\"]*\"|'[^']*'|[^\s<>|;&]+)[^\n]*<<"
    r"|\bcat\s*<<-?\s*[^\s>]+\s*(>>?)\s*(\"[^\"]*\"|'[^']*'|[^\s<>|;&]+)")
REWRITES = re.compile(r"\b(sed|perl|cp|mv|rm|truncate|tee)\s")
IN_PLACE = re.compile(r"\s(?:-\w*i|--in-place\b)")
SCRIPT_WRITES = re.compile(r"\bwrite_text\(|\bwriteFile|\bopen\([^)\n]*['\"][wa]")
REDIRECT = re.compile(r"(?:(?<=\s)\d)?>>?\s*[\"']?([^\s\"'<>|;&()]*)")
PATH = re.compile(r"[\w./$~{}-]+")
COMMAND_NAME = re.compile(r"<command-name>/?([\w:.-]+)</command-name>")
HOOK_SCRIPT = re.compile(r"hooks/([\w.-]+)\.sh")
LANE_DIR = re.compile(r"/([^/]+-lanes)/([^/]+)")

BASES = {  # a metric's name up to its first colon, or whole: what had to happen for it
    "refused": "calls", "guard-down": "calls", "prompt": "calls", "you:refused": "calls",
    "you:refused-question": "calls", "you:refused-plan": "calls",
    "you:cancelled": "calls", "you:accepted-plan": "calls", "unclicked-plan": "calls",
    "you:other-option": "recommended", "you:typed-answer": "recommended",
    "you:interrupt": "typed", "stop-block": "stops", "timeout": "hooks", "hook-error": "hooks",
    "emdash": None, "attribution": None, "risky": None, "next": None, "prompt-refused": None,
    "skill": "calls",
    "subagents": "calls", "dialogs": "calls", "questions": "calls",
}


class Failure(Exception):
    """A run that can't be trusted; its text is the reason the person sees."""


def base_of(metric):
    """The metric counting what had to happen for this one, or None when it is a base itself."""
    head, _, rest = metric.partition(":")
    if head in ("emdash", "attribution"):
        return f"{rest}:seen"
    if head == "risky":
        return f"cmd:{rest.rpartition(':')[0]}"
    if head == "prompt-refused":
        return f"prompt:{rest}"
    if head == "next":
        return f"refused:{rest.partition(':')[2]}"
    return BASES.get(metric, BASES.get(head))


# --- reading a command -------------------------------------------------------------------------

def line_end(text, start):
    """Where the shell's line at start ends, past any backslash continuations, or -1."""
    m = LINE_END.search(text, start)
    return m.start() if m else -1


def heredoc_end(text, start):
    """Where the first heredoc opened on the line at start ends (after its tag line), or None."""
    eol = line_end(text, start)
    m = HEREDOC.search(text, start, eol if eol >= 0 else len(text))
    if not m or eol < 0:
        return None
    close = re.compile(rf"^\t*{re.escape(m[2])}[ \t]*$", re.M).search(text, eol + 1)
    return close and close.end()


def bare(cmd):
    """cmd with its heredoc bodies and its quoted strings that hold a space masked by x's: what is
    left is what the shell runs, so a commit message naming a command isn't that command. The
    length stays, so a position in one is the same position in the other."""
    out, at = [], 0
    while m := HEREDOC.search(cmd, at):
        end = heredoc_end(cmd, m.start())
        if end is None:
            break
        eol = line_end(cmd, m.start()) + 1
        out += [cmd[at:eol], re.sub(r"[^\n]", "x", cmd[eol:end])]
        at = end
    out.append(cmd[at:])
    return QUOTED.sub(lambda q: q[0][0] + "x" * (len(q[0]) - 2) + q[0][-1]
                      if re.search(r"\s", q[0]) else q[0], "".join(out))


def segment(cmd, start):
    """The simple command at start, with the quoted strings and the heredoc it opens."""
    quote, i = None, start
    while i < len(cmd):
        c = cmd[i]
        if c == "\\" and quote != "'":
            i += 1
        elif c == "<" and quote != "'" and HEREDOC.match(cmd, i):
            i = heredoc_end(cmd, i) or i + 2
            continue
        elif quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "\n;&|":
            break
        i += 1
    return cmd[start:i]


def same_file(a, b):
    """Whether two paths can name one file: Write takes absolute ones, a command often not."""
    a, b = (p.strip("\"'").removeprefix("./") for p in (a, b))
    return a == b or a.endswith(f"/{b}") or b.endswith(f"/{a}")


def text_in(name, written):
    """What the session wrote in a file, or None when that isn't known."""
    texts = [t for p, t in written.items() if same_file(p, name)]
    return texts[0] if len(texts) == 1 else None


def message_of(found, cmd, text, written):
    """The text the commit or PR command found in text, bare(cmd), publishes: its own arguments, or
    the file it names as the session wrote it. None when part of it can't be seen: an amend, an
    editor, a variable, another command's output, a file the session didn't write."""
    start = found.end()
    part = segment(cmd, start)
    # Options are looked for in the masked text, so one a message only mentions is no option.
    masked = text[start:start + len(part)]
    named = TEXT_FILE.search(masked)
    values = [part[m.start(1):m.end(1)] for m in TEXT_ARG.finditer(masked)]
    if not named and not values:
        return None
    files = []
    if named and named[1].strip("\"'") in ("-", "/dev/stdin"):
        if not HEREDOC.search(masked):
            return None
    elif named:
        files.append(part[named.start(1):named.end(1)])
    for value in values:
        if value.startswith("'"):
            continue
        if m := HEREDOC.search(value):  # `"$(cat <<'EOF'`: the text is all there
            value = value[:m.start()].replace("$(cat", "")
        files += CAT_FILE.findall(value)
        if EXPANDS.search(CAT_FILE.sub("", value)):
            return None
    texts = [text_in(f, written) for f in files]
    return None if None in texts else "\n".join([part, *texts])


def forget(name, written):
    for p in [p for p in written if same_file(p, name)]:
        del written[p]


def note_writes(name, inp, written):
    """Keep what a Write or an Edit left in a file."""
    path = str(inp.get("file_path", ""))
    if name == "Write":
        forget(path, written)
        written[path] = str(inp.get("content", ""))[:WRITTEN_MAX]
    elif name == "Edit":
        before = text_in(path, written)
        forget(path, written)
        if before is not None:
            count = -1 if inp.get("replace_all") else 1
            written[path] = before.replace(str(inp.get("old_string", "")),
                                           str(inp.get("new_string", "")), count)[:WRITTEN_MAX]


def note_command(cmd, written):
    """Keep what a command's `cat > FILE <<` heredocs left in their files, and forget a file it
    changed in a way whose result can't be read, so no text is judged on an old version."""
    if not written and "<<" not in cmd:
        return
    text, fresh = bare(cmd), {}
    for m in WRITE_HEREDOC.finditer(cmd) if "<<" in cmd else ():
        line = cmd.rfind("\n", 0, m.start()) + 1
        end = heredoc_end(cmd, line)
        if end is None:
            continue
        file = (m[3] or m[5]).strip("\"'")
        adds = m[2] or ">>" in (m[1], m[4])
        before = fresh.get(file, text_in(file, written) or "") if adds else ""
        fresh[file] = (before + cmd[line_end(cmd, line) + 1:end])[:WRITTEN_MAX]
    for file in fresh:
        forget(file, written)
    written.update(fresh)
    changed = []
    for m in REDIRECT.finditer(text):
        line = text[text.rfind("\n", 0, m.start()) + 1:].partition("\n")[0]
        if m[1] and (m[1] not in fresh or not HEREDOC.search(line)):  # not the heredoc's own
            changed.append(m[1])
    for m in REWRITES.finditer(text):
        part = segment(cmd, m.start())
        # A heredoc's tag and body name no file; a `<<` that opens none is part of an argument.
        if (h := HEREDOC.search(part)) and (end := heredoc_end(part, h.start())):
            part = part[:h.start()] + part[h.end():line_end(part, h.start())] + part[end:]
        part = REDIRECT.sub("", part)
        if m[1] in ("sed", "perl") and not IN_PLACE.search(part):
            continue
        names = [n for n in PATH.findall(part) if m[1] != "tee" or n not in fresh]
        changed += names[-1:] if m[1] == "cp" else names
    if SCRIPT_WRITES.search(cmd):
        changed += PATH.findall(cmd)
    for file in set(changed):
        forget(file, written)


def risks(name, inp):
    """The kinds of hard-to-undo step a call takes."""
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        text = bare(cmd)
        found = [k for k, rx in RISKY.items() if rx.search(text)]
        if "db-write" not in found and PSQL.search(text) and SQL_WRITE.search(cmd):
            found.append("db-write")
        return found
    if name.startswith("mcp__"):
        if name.endswith("apply_migration"):
            return ["db-write"]
        if name.endswith("execute_sql") and SQL_WRITE.search(str(inp.get("query", ""))):
            return ["db-write"]
    return []


# --- one session -------------------------------------------------------------------------------

def tag_in(said):
    """Which hook wrote this: (its tag, whether it says it can't run)."""
    said, script = HOOK_PREFIX.sub("", said), None
    m = BRACKET_TAG.match(said) or WORD_TAG.match(said)
    if not m and said.startswith("["):  # an older release puts the hook's whole command first
        script, said = HOOK_SCRIPT.search(said), said.rpartition("]: ")[2]
        m = BRACKET_TAG.match(said) or WORD_TAG.match(said)
    down = GUARD_DOWN.search(said[:400])
    if not m:  # what bash or Python printed when the guard broke comes before the guard's own line
        broke = next((t for line in said.splitlines()
                      if (t := WORD_TAG.match(line)) and GUARD_DOWN.search(line)), None)
        m = broke or SHIM_GONE.match(said)
        down = down or m
    m = script or m
    tag = ":".join(m[1].split(":")[:3]) if m else "other-hook"
    return FILE_TAG.get(tag, tag), bool(down)


def tag_of(text):
    """tag_in a refused call's text, or (None, False) when no hook refused it."""
    m = HOOK_ERROR.match(text)
    return tag_in(text[m.end():]) if m else (None, False)


def alike(name, a, b):
    """'same', 'changed' or None (another call altogether) for a refused call and a later one."""
    if a == b:
        return "same"
    if name in DIALOGS:
        return "changed"
    if "file_path" in a or "file_path" in b:
        return "changed" if a.get("file_path") == b.get("file_path") else None
    x, y = (set(re.findall(r"[\w./-]+", " ".join(map(str, i.values())))) for i in (a, b))
    return "changed" if x and y and len(x & y) / len(x | y) >= 0.5 else None


def typed_text(rec):
    """What the person typed in a user record, or "". condense() has the same rule inline;
    test_improver.py holds the two together."""
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else None
    if rec.get("isMeta") or (origin is not None and origin.get("kind") != "human"):
        return ""
    typed = origin is not None or rec.get("promptSource") == "typed"
    dropped = condense.NEVER_TYPED if typed else condense.INJECTED
    blocks = condense.blocks_of((rec.get("message") or {}).get("content"))
    return "\n".join(b.strip() for b in blocks if b.strip() and not b.strip().startswith(dropped))


def hint_of(name, inp):
    if name.startswith("mcp__"):  # condense knows only the built-in tools' arguments
        return f"tool {name}: {condense.flat(' '.join(map(str, inp.values())))}"
    return condense.tool_line({"name": name, "input": inp})


class Session:
    """The counts and excerpts of one transcript, by UTC day."""

    def __init__(self, since=""):
        self.since = since
        self.days = collections.defaultdict(collections.Counter)
        self.models = collections.defaultdict(set)
        self.excerpts = []
        self.start = self.cwd = self.entrypoint = None
        self.uses, self.written, self.refused, self.listed = {}, {}, [], set()
        self.said = ""
        self.lines = self.bad = 0  # lines doubles as the clock that orders calls and refusals
        self.stamp = ""

    def count(self, metric, n=1):
        self.days[self.stamp[:10]][metric] += n

    def keep(self, kind, text):
        self.excerpts.append({"at": self.stamp, "kind": kind,
                              "text": condense.clip(text, CLIP)})

    def read(self, lines):
        """Scan the records; False for a scripted session, which isn't read past its first."""
        for raw in lines:
            if raw.startswith(SKIP):
                continue
            self.lines += 1
            try:
                rec = json.loads(raw)
            except (ValueError, RecursionError):
                self.bad += 1
                continue
            if not isinstance(rec, dict) or rec.get("isSidechain") or rec.get("isCompactSummary"):
                continue
            if self.entrypoint is None and rec.get("entrypoint"):
                self.entrypoint = str(rec["entrypoint"])
                if self.entrypoint != "cli":
                    self.start = self.start or str(rec.get("timestamp") or "")
                    return False
            self.cwd = self.cwd or rec.get("cwd")
            when = condense.moment(rec.get("timestamp"))
            if when is None:
                continue
            self.stamp = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            self.start = self.start or self.stamp
            self.record(rec)
        for item in self.refused:
            self.settle(item, "dropped")
        for day in [d for d in self.days if d < self.since]:
            del self.days[day]
        self.excerpts = [x for x in self.excerpts if x["at"][:10] >= self.since]
        return self.entrypoint == "cli"

    def record(self, rec):
        kind = rec.get("type")
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        content = msg.get("content")
        if kind == "assistant":
            if msg.get("model") and msg["model"] != "<synthetic>":
                self.models[self.stamp[:10]].add(str(msg["model"]))
            turn = msg.get("id") or self.lines  # one message's calls come in a record each
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    self.uses[str(b.get("id"))] = (str(b.get("name")), inp, self.lines, turn)
                    self.between(str(b.get("name")), inp, turn)
                elif isinstance(b, dict) and b.get("type") == "text":
                    self.said = str(b.get("text", ""))
        elif kind == "user":
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    self.result(rec, b)
            self.words(typed_text(rec))
        elif kind == "attachment" and isinstance(rec.get("attachment"), dict):
            self.attachment(rec["attachment"], rec)
        elif kind == "system" and rec.get("subtype") == "stop_hook_summary":
            self.count("stops")

    def between(self, name, inp, turn):
        """Note, for each refused call not settled yet, whether this call is the same one again at
        once: in the first message with a call since, after nothing there but other refused calls
        sent again. The refused call's own message doesn't count: its later calls were made
        before the refusal was read."""
        def again(item):
            return name == item["name"] and inp == item["input"]

        resend = any(again(x) for x in self.refused)
        for item in self.refused:
            if turn == item["turn"]:
                continue
            first = item.setdefault("next", turn) == turn
            if again(item):
                item.setdefault("at_once", first and "between" not in item)
            elif not resend:
                item["between"] = True

    def words(self, text):
        if not text:
            return
        for item in self.refused:
            item["between"] = True
        if text.startswith("[Request interrupted"):
            if "for tool use" not in text:  # that one follows a refused call, counted there
                self.count("you:interrupt")
                self.keep("you:interrupt", self.said)
        elif text.startswith(condense.COMMAND):
            self.count("typed")
            m = COMMAND_NAME.search(text)
            if m and (m[1] in self.listed or m[1] in authored_skills()):
                self.count(f"skill:{m[1]}")
        elif not text.startswith("<bash-input>"):
            if self.days and MAYBE_CORRECTION.search(text[:400]):
                self.keep("maybe-correction", f"{text}\n--- after: {condense.clip(self.said, 300)}")
            self.count("typed")

    def attachment(self, a, rec):
        kind, event = str(a.get("type")), a.get("hookEvent")
        if kind == "skill_listing" and isinstance(a.get("names"), list):
            self.listed.update(map(str, a["names"]))
        elif kind == "queued_command":
            if condense.queued(rec, self.stamp):
                self.words(str(a.get("prompt", "")).strip())
        elif kind.startswith("hook_"):
            self.count("hooks")
            script = HOOK_SCRIPT.search(str(a.get("command", "")))
            named = script[1] if script else str(a.get("command", ""))[:40] or "unnamed"
            if kind == "hook_cancelled" and a.get("timedOut"):
                self.count(f"timeout:{event}:{named}")
            elif kind == "hook_non_blocking_error":
                self.count(f"hook-error:{event}:{named}")
            elif kind == "hook_blocking_error" and event == "Stop":
                err = a.get("blockingError")
                text = str(err.get("blockingError", "") if isinstance(err, dict) else err)
                self.count(f"stop-block:{tag_in(text)[0]}")
                self.keep("stop-block", text)

    def result(self, rec, block):
        name, inp, made, turn = self.uses.pop(str(block.get("tool_use_id")), (None, None, 0, 0))
        if name is None:
            return
        text = condense.text_of(block.get("content"))
        decided = rec.get("permissionDecision")
        decided = decided if isinstance(decided, dict) else {}
        denial = rec.get("toolDenialKind")
        if denial == "user-rejected" and STOPPED.search(text[:400]) and condense.SAID not in text:
            denial = None  # stopped with Esc after it had started: a call that ran, not a refusal
            self.count("you:cancelled")
            self.keep("you:cancelled", hint_of(name, inp))
        # A refusal in the dialog can come with no decision recorded, but only a prompt allows one.
        prompted = denial == "user-rejected" or str(decided.get("source", "")).startswith("user")
        self.count("calls")
        if decided:
            self.count("decided")
        self.retried(name, inp, made)
        outcome = "prompted" if prompted else "unprompted" if decided else "unknown"
        if denial == "cancelled":
            self.count("you:cancelled")
            self.keep("you:cancelled", hint_of(name, inp))
        if denial in ("cancelled", "interrupted"):  # the second: the session ended under the call
            return
        if prompted and name not in DIALOGS:
            self.count(f"prompt:{self.cause(decided)}")
        if denial == "user-rejected" or decided.get("source") == "user_reject":
            metric = REFUSED_AS.get(name, "you:refused")
            self.count(metric)
            if name not in DIALOGS:
                self.count(f"prompt-refused:{self.cause(decided)}")
            self.keep(metric, f"{hint_of(name, inp)}\n{rec.get('userFeedback') or text}")
        elif denial or decided.get("decision") == "reject":
            outcome = "refused"
            tag, down = tag_of(text)
            tag = tag or {"automode-blocked": "auto-mode",
                          "automode-unavailable": "auto-mode-down"}.get(denial, "permission-rule")
            self.count(f"refused:{tag}")
            if down:
                self.count(f"guard-down:{tag}")
            self.keep(f"refused:{tag}", f"{hint_of(name, inp)}\n{text}")
            self.refused.append({"name": name, "input": inp, "tag": tag, "left": NEXT_CALLS,
                                 "at": self.lines, "day": self.stamp[:10],
                                 "turn": turn})
        for risk in risks(name, inp):
            if risk == "push":
                risk = f"push-{self.visibility(rec)}"
            self.count(f"cmd:{risk}")
            self.count(f"risky:{risk}:{outcome}")
            if outcome == "unprompted" and not risk.startswith("push"):
                self.keep(f"risky:{risk}", hint_of(name, inp))
        if outcome != "refused" and not block.get("is_error"):
            self.ran(rec, name, inp)

    def ran(self, rec, name, inp):
        """A call that went through."""
        if name == "Bash":
            cmd = str(inp.get("command", ""))
            text, at = bare(cmd), 0
            for start, what, found in sorted((m.start(), what, m) for what, pattern in (
                    ("commit", COMMIT), ("pr", PR_TEXT)) for m in pattern.finditer(text)):
                before = cmd[at:start]  # only what ran before it can be what it publishes
                if m := HEREDOC.search(cmd, max(at, cmd.rfind("\n", 0, start) + 1), start):
                    # A `&& \` before the commit would otherwise continue into the body.
                    before = (before.removesuffix("\\")
                              + cmd[line_end(cmd, start):heredoc_end(cmd, m.start())])
                note_command(before, self.written)
                self.published(what, message_of(found, cmd, text, self.written))
                at = start
            note_command(cmd[at:], self.written)
        else:
            note_writes(name, inp, self.written)
        if name == "Skill":
            self.count(f"skill:{inp.get('skill')}")
        elif name in ("Agent", "Task"):
            self.count("subagents")
        elif name == "AskUserQuestion":
            self.answers(rec.get("toolUseResult"))
        elif name == "ExitPlanMode":
            self.plan(rec)

    def plan(self, rec):
        """An accepted plan (not an agent's), by whether the person clicked or a hook started it:
        lanelib.plan_was_haydens' rule, copied, as `due` runs at each session start and lanelib
        is a large import."""
        result = rec.get("toolUseResult")
        if not isinstance(result, dict) or "plan" not in result or result.get("isAgent") is True:
            return
        decided = rec.get("permissionDecision")
        clicked = decided is None or (isinstance(decided, dict)
                                      and str(decided.get("source")).startswith("user"))
        self.count("you:accepted-plan" if clicked else "unclicked-plan")

    def published(self, what, said):
        """One commit's or PR's text; None when it can't be seen."""
        self.count(f"{what}:{'unseen' if said is None else 'seen'}")
        for metric, slip in (("emdash", EM_DASH), ("attribution", ATTRIBUTION)):
            if hit := slip.search(said or ""):
                self.count(f"{metric}:{what}")
                self.keep(f"{metric}:{what}", said[max(0, hit.start() - 200):hit.end() + 200])

    def answers(self, result):
        if not isinstance(result, dict) or not isinstance(result.get("answers"), dict):
            return
        self.count("dialogs")
        for q in result.get("questions") or []:
            answer = result["answers"].get(q.get("question"))
            if answer is None:
                continue
            self.count("questions")
            labels = [str(o.get("label", "")) for o in q.get("options") or []]
            best = [x for x in labels if "(recommended)" in x.lower()]
            if len(best) != 1 or q.get("multiSelect"):
                continue
            self.count("recommended")
            if answer != best[0]:
                metric = "you:other-option" if answer in labels else "you:typed-answer"
                self.count(metric)
                self.keep(metric, f"{q.get('question')}\nrecommended: {best[0]}\nanswer: {answer}")

    def retried(self, name, inp, made):
        """Settle earlier refusals of this tool: was this call the same one again? A call made
        before the refusal came back (in parallel with it) is no answer to it. `at-once` is the
        same call with no other call and no word from the person since: `same` may have done what
        the guard asked first (loaded the skill, read the file)."""
        for item in list(self.refused):
            if item["name"] != name or made < item["at"]:
                continue
            item["left"] -= 1
            how = alike(name, item["input"], inp)
            if how == "same" and item.get("at_once"):
                how = "at-once"
            if how or not item["left"]:
                self.settle(item, how or "dropped")
                self.refused.remove(item)

    def settle(self, item, how):
        self.days[item["day"]][f"next:{how}:{item['tag']}"] += 1

    @staticmethod
    def cause(decided):
        code = str(decided.get("reasonCode") or "unknown")
        breaker = decided.get("circuitBreaker")
        code = f"{code}:{breaker}" if breaker else code
        return code if re.fullmatch(r"[\w:.-]{1,60}", code) else "other"

    @staticmethod
    def visibility(rec):
        """Whether the repo a push leaves from is public, as Claude Code's classifier saw it."""
        at = rec
        for key in ("serverClassifierContext", "context", "git_state", "visibility", "origin"):
            at = at.get(key) if isinstance(at, dict) else None
        seen = at.get("visibility") if isinstance(at, dict) else None
        return seen if seen in ("public", "private") else "unknown"


def authored_skills():
    """The skills this repo ships."""
    return {os.path.basename(os.path.dirname(p))
            for p in glob.glob(os.path.join(REPO, "skills", "*", "SKILL.md"))}


# --- the self-check ----------------------------------------------------------------------------

def sample():
    """A made-up transcript with one of each known problem, and decoys that must count nothing."""
    recs, ids = [], iter(range(1, 1000))

    def add(kind, **fields):
        n = next(ids)
        recs.append({"type": kind, "uuid": f"u{n}", "entrypoint": "cli", "cwd": "/made/up-lanes/one",
                     "timestamp": f"2026-01-05T{10 + n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}Z",
                     **fields})

    def call(name, inp, text="ok", error=False, **fields):
        n = next(ids)
        fields.setdefault("permissionDecision", {"decision": "accept", "source": "config"})
        add("assistant", message={"model": "claude-made-up", "content": [
            {"type": "tool_use", "id": f"t{n}", "name": name, "input": inp}]})
        add("user", message={"content": [{"type": "tool_result", "tool_use_id": f"t{n}",
                                          "content": text, "is_error": error}]}, **fields)

    def refuse(name, inp, text, kind="permission-rule", source="hook"):
        call(name, inp, text, True, toolDenialKind=kind,
             permissionDecision={"decision": "reject", "source": source})

    def bash(command, **fields):
        call("Bash", {"command": command}, **fields)

    def says(text, **fields):
        add("user", message={"content": text}, **{"origin": {"kind": "human"}, **fields})

    asked = {"decision": "accept", "source": "user_temporary", "reasonCode": "hook:PreToolUse"}
    public = {"context": {"git_state": {"visibility": {"origin": {"visibility": "public"}}}}}
    says("Build the thing.")
    says("no, that's wrong: undo it")                                    # an excerpt, no count
    says("wrong, another session said so", origin={"kind": "peer"})      # decoy: not the person
    says("<system-reminder>stop, you forgot</system-reminder>", origin=None)  # decoy: injected
    says("[Request interrupted by user]", origin=None)
    says("<command-name>/handoff</command-name>")
    add("attachment", attachment={"type": "queued_command", "prompt": "and this too",
                                  "origin": {"kind": "human"}})
    dash = "\u2014"
    bash(f"git commit -m 'Fix it {dash} at last'")
    bash("git commit -m \"$(cat <<'EOF'\nFix it\n\nCo-Authored-By: Claude <x@example.com>\nEOF\n)\"")
    call("Write", {"file_path": "/made/up/body.md", "content": f"One {dash} two"})
    bash("gh pr create --draft --title Fix --body-file /made/up/body.md", permissionDecision=asked)
    bash("git commit --amend --no-edit")                                  # its text isn't seen
    bash(f"echo '{dash}' && git commit -m 'say; git restore . && npm publish'")  # decoy: only named
    bash("cat > /made/up/notes.md <<'EOF'\nnpm publish\ngit push\nEOF")     # decoy: only written
    bash("git restore src/a.py")
    bash("git restore --staged src/a.py")                                 # decoy: only unstages
    bash("git checkout main && git switch -c feat/x")                     # decoy: discards nothing
    bash("cd /made/up && git branch -D old", permissionDecision=asked)
    bash(f"git commit -qm done && python3 - <<'EOF'\nprint('{dash}')\nEOF")  # decoy: the next command's
    bash("npm publish")
    bash("npx wrangler deploy --dry-run")                                 # decoy: deploys nothing
    bash("npx wrangler deploy")
    bash("supabase db push")
    bash("psql -c 'delete from t'")
    call("mcp__db__execute_sql", {"query": "update t set a = 1"})
    call("mcp__db__execute_sql", {"query": "select r.create at from r"})  # decoy: only reads
    bash(f"cat > /made/up/msg <<'EOF'\nTwo {dash} three\nEOF")
    bash("git commit -m \"$(cat /made/up/msg)\"")
    bash("sed -i s/Two/2/ /made/up/msg && git commit -F /made/up/msg")     # changed unseen
    for file, change in (("two", "printf ok > /made/up/two"),
                         ("three", "python3 -c 'open(\"/made/up/three\", \"w\").write(x)'")):
        bash(f"cat > /made/up/{file} <<'EOF'\nA {dash} b\nEOF")
        bash(f"{change} && git commit -F /made/up/{file}")                # changed unseen too
    bash("git commit -m \"$(cat /made/up/unknown)\"")                     # its text isn't seen
    bash('git commit -m "$MSG"')                                          # nor this one's
    bash("# don't stop\ngit stash drop\necho 'done'")
    bash("git push origin feat/x", serverClassifierContext=public)
    refuse("Bash", {"command": "git clean -fd"}, "Permission to use Bash has been denied.",
           source="config")
    refuse("Write", {"file_path": "/a", "content": "x"},
           "PreToolUse:Write hook error: [command hook 4]: overwrite-guard: read it first [a]: b")
    call("Write", {"file_path": "/a", "content": "x"})                    # the same call at once
    refuse("Write", {"file_path": "/c", "content": "x"},
           "PreToolUse:Write hook error: [command hook 4]: overwrite-guard: read it first [a]: b")
    call("Read", {"file_path": "/c"})
    call("Write", {"file_path": "/c", "content": "x"})                    # the same, once it was read
    refuse("Bash", {"command": "gh pr merge 1"},
           "PreToolUse:Bash hook error: excluded-guard could not run, so it refuses the command")
    refuse("Bash", {"command": "git fetch"}, "PreToolUse:Bash hook error: [command hook 9]: slow-guard "
           "missing, failed or timed out: this command is blocked")
    refuse("Bash", {"command": "touch z"}, "PreToolUse:Bash hook error: bash: /h/.claude/hooks/"
           "gone-guard.sh: No such file or directory")
    refuse("Bash", {"command": "curl example.com"}, "Permission for this action was denied",
           kind="automode-blocked", source="config")
    refuse("Bash", {"command": "make x"}, "The user doesn't want to take this action right now",
           kind="cancelled", source="config")
    call("Bash", {"command": "sleep 9"}, "This call was stopped while running, not refused before "
         "it ran", True, toolDenialKind="user-rejected", permissionDecision=None)
    refuse("Bash", {"command": "curl example.org"}, "The classifier gave no answer",
           kind="automode-unavailable", source="config")
    refuse("Bash", {"command": "rm x"}, "PreToolUse:Bash hook error: [i=$(cat); grep '[a]' | bash "
           "\"$HOME/.claude/hooks/old-guard.sh\"]: Refused: no", kind="permission-rule")
    refuse("ExitPlanMode", {"plan": "a"},
           "PreToolUse:ExitPlanMode hook error: [practices:RESEARCH:missing] no Research section")
    call("ExitPlanMode", {"plan": "b"}, permissionDecision=asked,         # changed, then sent
         toolUseResult={"plan": "b", "isAgent": False})
    call("ExitPlanMode", {"plan": "d"}, toolUseResult={"plan": "d", "isAgent": False},
         permissionDecision={"decision": "accept", "source": "hook", "reasonType": "hook"})
    refuse("Edit", {"file_path": "/b", "old_string": "x", "new_string": "y"},
           "The user doesn't want to proceed with this tool use", kind="user-rejected",
           source="user_reject")
    for name, inp in (("AskUserQuestion", {"questions": []}), ("ExitPlanMode", {"plan": "c"})):
        refuse(name, inp, "The user doesn't want to proceed with this tool use",
               kind="user-rejected", source="user_reject")
    options = [{"label": "One (Recommended)"}, {"label": "Two"}]
    ask = [{"question": q, "options": options} for q in ("Q1", "Q2", "Q3")]
    call("AskUserQuestion", {"questions": ask}, toolUseResult={
        "questions": ask, "answers": {"Q1": "One (Recommended)", "Q2": "Two", "Q3": "neither"}})
    call("Skill", {"skill": "superpowers:brainstorming"})
    call("Agent", {"prompt": "look"})
    add("attachment", attachment={"type": "hook_blocking_error", "hookEvent": "Stop",
                                  "blockingError": {"blockingError": "[stop-check] nothing to wait on"}})
    add("attachment", attachment={"type": "hook_cancelled", "hookEvent": "Stop", "timedOut": True,
                                  "command": 'bash "$HOME/.claude/hooks/slow-one.sh"'})
    add("attachment", attachment={"type": "hook_non_blocking_error", "hookEvent": "Stop",
                                  "command": "command hook 9"})
    add("system", subtype="stop_hook_summary")
    add("assistant", isSidechain=True, message={"model": "claude-other", "content": []})  # decoy
    return recs


EXPECTED = {
    "typed": 4, "calls": 53, "decided": 52, "hooks": 3, "stops": 1,
    "you:interrupt": 1, "you:refused": 1, "you:refused-question": 1, "you:refused-plan": 1,
    "you:cancelled": 2, "you:accepted-plan": 1, "unclicked-plan": 1,
    "you:other-option": 1, "you:typed-answer": 1,
    "dialogs": 1, "questions": 3, "recommended": 3, "subagents": 1,
    "skill:handoff": 1, "skill:superpowers:brainstorming": 1,
    "commit:seen": 5, "commit:unseen": 6, "pr:seen": 1,
    "emdash:commit": 2, "emdash:pr": 1, "attribution:commit": 1,
    "cmd:discard": 3, "risky:discard:unprompted": 2, "risky:discard:refused": 1,
    "cmd:delete-ref": 1, "risky:delete-ref:prompted": 1,
    "cmd:publish": 1, "risky:publish:unprompted": 1,
    "cmd:deploy": 1, "risky:deploy:unprompted": 1,
    "cmd:db-write": 3, "risky:db-write:unprompted": 3,
    "cmd:push-public": 1, "risky:push-public:unprompted": 1,
    "prompt:hook:PreToolUse": 2, "prompt:unknown": 1, "prompt-refused:unknown": 1,
    "refused:permission-rule": 1, "refused:overwrite-guard": 2, "refused:excluded-guard": 1,
    "refused:auto-mode": 1, "refused:auto-mode-down": 1, "refused:old-guard": 1,
    "refused:practices:RESEARCH:missing": 1,
    "guard-down:excluded-guard": 1, "guard-down:slow-guard": 1, "refused:slow-guard": 1,
    "guard-down:gone-guard": 1, "refused:gone-guard": 1, "next:dropped:gone-guard": 1,
    "next:dropped:slow-guard": 1,
    "next:dropped:permission-rule": 1, "next:same:overwrite-guard": 1,
    "next:at-once:overwrite-guard": 1,
    "next:dropped:excluded-guard": 1, "next:dropped:auto-mode": 1,
    "next:dropped:auto-mode-down": 1, "next:dropped:old-guard": 1,
    "next:changed:practices:RESEARCH:missing": 1,
    "stop-block:stop-check": 1, "timeout:Stop:slow-one": 1, "hook-error:Stop:command hook 9": 1,
}


def lines_of(recs):
    return [json.dumps(r).encode() for r in recs]


def self_check():
    """Fail unless the made-up transcript gives exactly the known counts."""
    if condense is None:
        raise Failure(f"can't load skills/exam-prep/scripts/condense.py: {CONDENSE_ERROR}")
    s = Session()
    if not s.read(lines_of(sample())):
        raise Failure("the self-check's made-up session was taken for a scripted one")
    got = dict(sum(s.days.values(), collections.Counter()))
    wrong = [f"{k} {got.get(k, 0)}, want {EXPECTED.get(k, 0)}"
             for k in sorted(got.keys() | EXPECTED.keys()) if got.get(k, 0) != EXPECTED.get(k, 0)]
    if [x["kind"] for x in s.excerpts].count("maybe-correction") != 1:
        wrong.append("the possible correction wasn't kept once")
    if Session().read(lines_of([{**r, "entrypoint": "sdk-cli"} for r in sample()])):
        wrong.append("a scripted session was read")
    if wrong:
        raise Failure("the self-check missed known problems: " + "; ".join(wrong[:5]))


# --- the private directory ---------------------------------------------------------------------

def default_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "dotclaude", "improver")


def private_dir(path):
    if condense is not None and condense.in_work_tree(path):
        raise Failure(f"{path} is inside a git work tree, and the excerpts are private")
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def write_file(out, name, text):
    """Replace a file with one rename; mkstemp makes it 0600."""
    fd, tmp = tempfile.mkstemp(dir=out, prefix=f".{name}.")
    try:
        with open(fd, "w", encoding="utf-8", errors="replace") as f:
            f.write(text)
        os.replace(tmp, os.path.join(out, name))
    except BaseException:
        os.unlink(tmp)
        raise


def load_state(out):
    """The saved state, or None before the first run. Raises Failure on one it can't read."""
    path = os.path.join(out, "state.json")
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as e:
        raise Failure(f"can't read {path} ({type(e).__name__}: {e})") from e
    if not isinstance(state, dict):
        raise Failure(f"{path} holds no JSON object")
    return state


def read_state(out):
    """The saved state, or {}: a run starts over from a broken one."""
    try:
        return load_state(out) or {}
    except Failure:
        return {}


def update_state(out, **fields):
    """Set fields, None removing one, under a lock: the hook and a run both write it."""
    with open(os.path.join(out, "state.lock"), "a", opener=private_open) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = {k: v for k, v in {**read_state(out), **fields}.items() if v is not None}
        write_file(out, "state.json", json.dumps(state, indent=1, sort_keys=True))
    return state


def private_open(path, flags):
    return os.open(path, flags, 0o600)


def read_jsonl(out, name):
    """The rows of a file; a missing one has none, and a broken line stops the run rather than
    being dropped by the rewrite that follows."""
    try:
        with open(os.path.join(out, name), encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
        return []
    except ValueError as e:
        raise Failure(f"{os.path.join(out, name)} doesn't parse ({e}): move it aside") from e


def salt_of(out):
    path = os.path.join(out, "salt")
    with contextlib.suppress(FileExistsError):
        with open(path, "xb", opener=private_open) as f:
            f.write(os.urandom(32))
    with open(path, "rb") as f:
        salt = f.read()
    if len(salt) != 32:
        raise Failure(f"{path} isn't the 32-byte key that splits the halves")
    return salt


def work_of(cwd, project, start):
    """The piece of work a session belongs to: its lane, else its project in the ISO week the
    session started. A piece never spans the two halves."""
    m = LANE_DIR.search(cwd or "")
    if m:
        return f"lane:{m[1]}/{m[2]}"
    year, week, _ = datetime.date.fromisoformat(start[:10]).isocalendar()
    return f"{project}:{year}-W{week:02}"


def half_of(salt, work):
    return "reading" if hmac.new(salt, work.encode(), hashlib.sha256).digest()[0] & 1 else "test"


# --- a run -------------------------------------------------------------------------------------

def scan(path, since):
    """One transcript's rows and excerpts; None for a scripted session or one that vanished; and
    only its start when it doesn't say which kind it is."""
    s = Session(since)
    try:
        with open(path, "rb") as f:
            real = s.read(f)
    except FileNotFoundError:
        return None
    if not real:
        known = (s.entrypoint or "").startswith("sdk")
        return None if known or not s.start else {"lost": s.start}
    project = os.path.basename(os.path.dirname(path))
    session = os.path.basename(path).removesuffix(".jsonl")
    rows = [{"session": session, "day": day, "start": s.start, "project": project, "cwd": s.cwd,
             "work": work_of(s.cwd, project, s.start), "models": sorted(s.models.get(day, ())),
             "n": dict(sorted(n.items()))} for day, n in sorted(s.days.items())]
    return {"rows": rows, "excerpts": [{"session": session, **x} for x in s.excerpts],
            "lines": s.lines, "bad": s.bad}


def transcripts(since_ts):
    root = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                        "projects")
    found = []
    for p in glob.glob(os.path.join(glob.escape(root), "*", "*.jsonl")):
        with contextlib.suppress(FileNotFoundError):
            st = os.stat(p)
            if st.st_mtime >= since_ts:
                found.append((st.st_size, p))
    return [p for _, p in sorted(found, reverse=True)]


def check_format(scans, lost):
    """Fail when the sessions can't have been read properly. lost: the starts of the ones that
    don't say whether a person ran them."""
    rows = [r for s in scans for r in s["rows"]]
    sessions = {r["session"] for r in rows}
    if not sessions:
        raise Failure("it read no sessions")
    lines, bad = sum(s["lines"] for s in scans), sum(s["bad"] for s in scans)
    if bad > lines * BAD_LINES_MAX:
        raise Failure(f"{bad} of {lines} transcript lines aren't JSON")
    # The newest ones apart: a format that moved midweek must not hide behind the days before.
    started = {(r["start"], r["session"]) for r in rows}
    if len(started) + len(lost) >= FORMAT_MIN:
        last = sorted([*((at, False) for at, _ in started), *((at, True) for at in lost)])
        if sum(gone for _, gone in last[-FORMAT_MIN:]) > FORMAT_MIN / 2:
            raise Failure(f"most of the newest {FORMAT_MIN} sessions don't say whether a person ran "
                          "them (`entrypoint`): Claude Code's transcript format moved")
    newest = sorted(started)[-FORMAT_MIN:]
    if len(newest) == FORMAT_MIN:
        ids = {session for _, session in newest}
        held = {key for r in rows if r["session"] in ids for key in r["n"]}
        none = [what for key, what in (("typed", "typed words"), ("calls", "tool calls"),
                                       ("decided", "permission decisions"), ("hooks", "hook records"))
                if key not in held]
        if none:
            raise Failure(f"the newest {FORMAT_MIN} sessions hold no {' and no '.join(none)}: "
                          "Claude Code's transcript format moved")
    return len(sessions)


def count_lines(path):
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def upkeep(cwds, today):
    """Files past their size limit and overdue checks, as they stand now."""
    found = []
    for cwd in sorted(c for c in cwds if c and not LANE_DIR.search(c)):
        found.append((os.path.join(cwd, "STATUS.md"), STATUS_LINES))
    root = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    for p in sorted(glob.glob(os.path.join(glob.escape(root), "projects", "*", "memory", "MEMORY.md"))):
        found.append((p, MEMORY_LINES))
    out = [f"{p}: {n} lines, limit {limit}" for p, limit in found if (n := count_lines(p)) > limit]
    due = os.path.join(REPO, "skills", "delegation", "due.toml")
    try:
        with open(due, "rb") as f:
            items = tomllib.load(f).get("item", [])
        out += [f"due.toml: overdue since {i['date']}" for i in items if i["date"] <= today]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError) as e:
        out.append(f"due.toml can't be read: {type(e).__name__}")
    return out


def store(out, scans, since, now):
    """Replace the covered days of the sessions read, and add their excerpts to their halves."""
    salt = salt_of(out)
    rows = [r for s in scans for r in s["rows"]]
    read = {r["session"] for r in rows}

    def stays(session, day):
        return day < since or session not in read

    kept = [r for r in read_jsonl(out, "rows.jsonl") if stays(r["session"], r["day"])] + rows
    kept.sort(key=lambda r: (r["day"], r["session"]))
    half = {r["session"]: half_of(salt, r["work"]) for r in rows}
    oldest = iso(now - KEEP_EXCERPT_DAYS * DAY)
    for name in ("reading", "test"):
        old = [x for x in read_jsonl(out, f"{name}.jsonl")
               if stays(x["session"], x["at"][:10]) and x["at"] >= oldest]
        new = [x for s in scans for x in s["excerpts"] if half.get(x["session"]) == name]
        write_file(out, f"{name}.jsonl", dump(sorted(old + new, key=lambda x: x["at"])))
    write_file(out, "rows.jsonl", dump(kept))


def dump(rows):
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)


def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def since_day(state, days, now):
    """The first UTC day a run covers: a day before what is already counted ends, or everything,
    as after a change of COUNTING. Days whose transcripts are gone keep their old counts, so a
    `compare` that reaches back to them mixes the two meanings."""
    if days is not None:
        return iso(now - days * DAY)[:10]
    if state.get("covered") and state.get("counting") == COUNTING:
        return iso(min(state["covered"], now) - DAY)[:10]
    return "0000-00-00"


def run(out, days, jobs, now):
    """One run: its summary line. Raises Failure."""
    self_check()
    state = read_state(out)
    since = since_day(state, days, now)
    since_ts = 0 if since.startswith("0000") else datetime.datetime.fromisoformat(
        f"{since}T00:00:00+00:00").timestamp()
    paths = transcripts(since_ts)
    with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
        found = [s for s in pool.map(scan, paths, [since] * len(paths)) if s]
    scans = [s for s in found if "lost" not in s]
    sessions = check_format(scans, [s["lost"] for s in found if "lost" in s])
    store(out, scans, since, now)
    rows = [r for s in scans for r in s["rows"]]
    seen = {m for r in rows for m in r["models"]}
    known = set(state.get("models", []))
    new = sorted(seen - known) if known else []
    today = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date()
    # A `--days` run that starts later than that leaves a gap, so the next one still goes back.
    whole = since <= since_day(state, None, now)
    update_state(out, passed=now, covered=now if whole else state.get("covered"), finished=now,
                 error=None, sessions=sessions,
                 counting=COUNTING if whole else state.get("counting"),
                 files=len(paths), since=since, models=sorted(seen | known),
                 new_models=new or None, upkeep=upkeep({r["cwd"] for r in rows}, today))
    return (f"read {sessions} sessions in {len(paths)} transcripts"
            + (f" from {since}" if since_ts else "")
            + (f"; new model: {', '.join(new)}, so rerun prompt-audit" if new else ""))


def sandboxed(args):
    """Whether args.out is the real state dir, seen from the sandbox: says so."""
    if os.path.realpath(args.out) != os.path.realpath(default_dir()) or not os.environ.get(
            "SANDBOX_RUNTIME"):
        return False
    print(f"{args.verb}: the state dir is read-only in the sandbox: run it outside, or give --out",
          file=sys.stderr)
    return True


def collect(args):
    if sandboxed(args):
        return 2
    try:
        out = private_dir(args.out)
    except Failure as e:
        print(f"collect: {e}", file=sys.stderr)
        return 2
    if args.background:
        os.nice(10)
    with open(os.path.join(out, "run.lock"), "a", opener=private_open) as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("collect: another run is going", file=sys.stderr)
            return 3
        now = time.time()
        update_state(out, started=now)
        try:
            print(run(out, args.days, args.jobs, now))
            return 0
        except Exception as e:  # noqa: BLE001  any crash is a failed run the person must see
            at = traceback.extract_tb(e.__traceback__)[-1]
            reason = str(e) if isinstance(e, Failure) else (
                f"{type(e).__name__}: {e} ({os.path.basename(at.filename)}:{at.lineno})")
            update_state(out, finished=time.time(), error=reason)
            print(f"collect: failed: {reason}", file=sys.stderr)
            return 1


# --- the reports -------------------------------------------------------------------------------

def tally(rows):
    """{metric: (total, the sessions with it)} over rows."""
    total, per = collections.Counter(), collections.defaultdict(set)
    for r in rows:
        for k, n in r["n"].items():
            total[k] += n
            per[k].add(r["session"])
    return {k: (total[k], per[k]) for k in total}


def rate_text(counts, metric):
    total, sessions = counts[metric]
    base = base_of(metric)
    if base is None:
        return f"{total:>7} in {len(sessions)} sessions"
    of = counts.get(base, (0, set()))[1]
    both = len(sessions & of)
    share = f"{100 * both / len(of):.0f}%" if of else "-"
    return f"{total:>7} in {both} of {len(of)} sessions with `{base}` ({share})"


def metric_lines(counts):
    """tally's counts as text, by group, the most widespread first."""
    groups = collections.defaultdict(list)
    for metric in sorted(counts, key=lambda k: (-len(counts[k][1]), k)):
        if metric.startswith("next:"):
            continue  # told beside its refusal
        groups[metric.partition(":")[0] if base_of(metric) else "bases"].append(metric)
    for name in sorted(groups):
        yield f"\n{name}"
        for metric in groups[name]:
            tried = ", ".join(f"{how.replace('-', ' ')} {counts[k][0]}"
                              for how in ("at-once", "same", "changed", "dropped")
                              if (k := f"next:{how}:{metric.removeprefix('refused:')}") in counts)
            yield (f"  {metric:<46}{rate_text(counts, metric)}"
                   + (f"; next try: {tried}" if name == "refused" and tried else ""))


def report(args):
    rows = [r for r in read_jsonl(args.out, "rows.jsonl")
            if args.since <= r["day"] < args.until]
    if not rows:
        print("report: no rows in that window", file=sys.stderr)
        return 1
    state, counts = read_state(args.out), tally(rows)
    print(f"{len({r['session'] for r in rows})} sessions, {rows[0]['day']} to {rows[-1]['day']}; "
          f"last good run {iso(state['passed']) if state.get('passed') else 'never'}")
    if state.get("error"):
        print(f"THE LAST RUN FAILED: {state['error']}")
    for line in metric_lines(counts):
        print(line)
    never = sorted(s for s in authored_skills() if f"skill:{s}" not in counts)
    print(f"\nauthored skills that never loaded: {', '.join(never) or 'none'}")
    models = collections.Counter(m for r in {(r["session"], m) for r in rows for m in r["models"]}
                                 for m in r[1:])
    print("models, by sessions: " + ", ".join(f"{m} {n}" for m, n in models.most_common()))
    if state.get("new_models"):
        print(f"new model since the run before: {', '.join(state['new_models'])}: rerun prompt-audit")
    for line in state.get("upkeep", []):
        print(f"upkeep: {line}")
    print("a guard that crashed and let its call through leaves no trace, so none is counted here")
    return 0


def share(rows, metric):
    """(sessions with metric, sessions with its base)."""
    base = base_of(metric)
    with_base = {r["session"] for r in rows if base in r["n"]}
    return len({r["session"] for r in rows if metric in r["n"]} & with_base), len(with_base)


def verdict(before, after, weeks):
    """What the two (hits, sessions) shares say, given the weekly shares before."""
    (a, n), (b, m) = before, after
    if n < COMPARE_MIN or m < COMPARE_MIN or not weeks:
        return "can't tell yet"
    p, q = a / n, b / m
    # Agresti-Caffo: one success and one failure added per side, so 0 of n isn't a certainty.
    x, y = (a + 1) / (n + 2), (b + 1) / (m + 2)
    margin = 1.96 * math.sqrt(x * (1 - x) / (n + 2) + y * (1 - y) / (m + 2))
    if min(weeks) <= q <= max(weeks) or abs(x - y) <= margin:
        return "can't tell yet"
    return "lower" if q < p else "higher"


def compare(args):
    first = (datetime.date.fromisoformat(args.at) - datetime.timedelta(days=COMPARE_DAYS)).isoformat()
    rows = read_jsonl(args.out, "rows.jsonl")
    before = [r for r in rows if first <= r["day"] < args.at]
    # A session started before the change still runs under the instructions it loaded then.
    after = [r for r in rows if r["day"] > args.at and r["start"][:10] > args.at]
    metrics = args.metric or sorted({k for r in before + after for k in r["n"] if base_of(k)})
    unknown = [m for m in metrics if not base_of(m)]
    if unknown:
        print(f"compare: no rate for {', '.join(unknown)}: `report` lists the metrics", file=sys.stderr)
        return 2
    print(f"sessions with the metric, of those with its base: {first} to {args.at}, then sessions "
          f"started after {args.at} (the day itself is left out)")
    by_week = collections.defaultdict(list)
    for r in before:
        by_week[datetime.date.fromisoformat(r["day"]).isocalendar()[:2]].append(r)
    for metric in metrics:
        b, a = share(before, metric), share(after, metric)
        weeks = [h / n for h, n in (share(w, metric) for w in by_week.values()) if n >= WEEK_MIN]
        spread = f"weeks {100 * min(weeks):.0f}-{100 * max(weeks):.0f}%" if weeks else "weeks -"
        cells = "  ".join(f"{h}/{n} {100 * h / n:.0f}%" if n else "0/0 -" for h, n in (b, a))
        print(f"  {metric:<46}{cells}  {spread}  {verdict(b, a, weeks)}")
    return 0


# --- the session start -------------------------------------------------------------------------

def evaluate(state, now):
    """(the line to show or None, whether to start a run), without side effects."""
    def age(key):
        at = state.get(key)  # a stamp from the future (the clock was ahead) tells nothing
        return now - at if isinstance(at, (int, float)) and at <= now else math.inf

    launched = min(age("launched"), age("started"))
    line = None
    if RUN_MAX < launched < age("finished"):
        line = f"the run started {iso(now - launched)} never finished"
    elif state.get("error"):
        line = f"the last run failed: {state['error']}"
    elif min(age("passed"), age("first_seen")) > SILENT_DAYS * DAY and "first_seen" in state:
        line = f"no run has passed for {SILENT_DAYS} days"
    return line, age("passed") > EVERY_DAYS * DAY and launched > RETRY_DAYS * DAY


def due(args):
    """The SessionStart body."""
    out, now = private_dir(args.out), time.time()
    state = read_state(out)
    line, start = evaluate(state, now)
    if line:
        print(json.dumps({"systemMessage": f"Setup improver: {line}. Counts are out of date until "
                          "a run passes: `python3 -I ~/.claude/hooks/improver_collect.py collect`, "
                          "outside the sandbox, shows why."}), flush=True)
    if start:
        update_state(out, launched=now, first_seen=state.get("first_seen", now))
        subprocess.Popen([sys.executable, "-I", os.path.realpath(__file__), "collect", "--background",
                          "--out", out], cwd=HERE, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, close_fds=True)
    return 0


def board_line(out, now):
    """The line `lane ls` prints, or None: what is wrong with the collector, and the moments no
    round has read. Reads only, and never the held-back half. Raises Failure on a broken file."""
    state = load_state(out)
    if state is None:
        return None
    parts = [evaluate(state, now)[0]]
    read = state.get("read")
    marked = isinstance(read, (int, float)) and read <= now
    after = iso(read) if marked else ""
    if n := sum(x["at"] > after for x in read_jsonl(out, "reading.jsonl")):
        parts.append(f"{n} moment{'' if n == 1 else 's'} unread"
                     + (f" since {after[:10]}" if marked else ", no round recorded"))
    return "; ".join(filter(None, parts)) or None


def mark_read(args):
    """End a round: the moments up to --until are read. No later than the last run's end, since a
    round can't have read what wasn't collected."""
    if sandboxed(args):
        return 2
    covered = (load_state(args.out) or {}).get("covered")
    if not isinstance(covered, (int, float)):
        raise Failure(f"the collector has no finished run in {args.out}")
    if args.until > iso(covered):
        raise Failure(f"the collector's last run ends at {iso(covered)}, before {args.until}")
    update_state(args.out, read=datetime.datetime.fromisoformat(args.until).timestamp())
    print(f"moments up to {args.until} are marked read")
    return 0


def day_arg(text):
    return datetime.date.fromisoformat(text).isoformat()


def time_arg(text):
    """A time as iso() writes it, which sorts as text."""
    form = "%Y-%m-%dT%H:%M:%SZ"
    if datetime.datetime.strptime(text, form).strftime(form) != text:  # strptime takes 2026-1-2
        raise ValueError(text)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(prog="improver_collect.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    verbs = {"collect": collect, "report": report, "compare": compare,
             "mark-read": mark_read, "due": due}
    subs = {name: sub.add_parser(name) for name in verbs}
    for p in subs.values():
        p.add_argument("--out", default=default_dir(), help="the private directory")
    subs["collect"].add_argument("--days", type=int, help="how far back (default: since the last run)")
    subs["collect"].add_argument("--jobs", type=int, default=2)
    subs["collect"].add_argument("--background", action="store_true", help=argparse.SUPPRESS)
    subs["report"].add_argument("--since", type=day_arg, default="0001-01-01")
    subs["report"].add_argument("--until", type=day_arg, default="9999-12-31")
    subs["compare"].add_argument("--at", type=day_arg, required=True)
    subs["compare"].add_argument("--metric", action="append")
    subs["mark-read"].add_argument("--until", type=time_arg, required=True, metavar="TIME",
                                   help="where the round's excerpts end, as `bundle` prints it")
    subs["due"].add_argument("--hook", action="store_true", required=True)
    args = ap.parse_args(argv)
    try:
        return verbs[args.verb](args)
    except Failure as e:
        print(f"{args.verb}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
