"""Shared core for lanes: repo and lane resolution, records, the lock and the relative-identity lint.

Used by the `lane` CLI (beside this file), hooks/lane_identity.py, hooks/lane_guard.py and
skills/handoff/scripts/handoff-check, each of which puts this directory on sys.path through its
own real path. Stdlib only. docs/lanes.md has the design.

Layout (PLAN.md "Layout"):
  <lane>/.lane/                 the lane's prose: STATUS.md (templates/LANE.md), PLAN.md, artifacts/
  <common-dir>/lanes/           CLI-owned: .lock, <id>/lane.json, <id>/mirror/, _closed/,
                                _locks/<name> (`lane lock`)
  <state-dir>/lanes/<repo>-<hash>.toml
                                the config, written only by a bare `lane init`: `new` and `adopt`
                                run its `setup` sandbox-off, so it lives where sandboxed Bash
                                can't write (state_dir())
  <state-dir>/lanes/<repo>-<hash>.lead.json
                                the lead record (read_lead): the main-checkout session that last
                                acted as lead, written only by bare commands
  <state-dir>/lanes/<repo>-<hash>.closing/<id>.json
                                the pane shells a `lane done` of lane <id> proved the lane's,
                                kept for a rerun until the close completes (Repo.closing_path);
                                `lane park` keeps its own there the same way
  <state-dir>/lanes/<repo>-<hash>.parked/<id>.json
                                lane <id>'s parked flag (Repo.parked_path): written by `lane park`,
                                removed by `lane open` and `lane done`
  <state-dir>/lanes/<repo>-<hash>.served/<id>/<port>.json
                                what `lane serve` started on a port (Repo.served_path), which
                                `serve --stop` ends by; `lane done` removes the dir once
                                nothing the records name still runs
"""
import contextlib
import datetime
import errno
import fcntl
import glob
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import NamedTuple

LANES = "lanes"
RECORD_DIR = ".lane"
CLOSED = "_closed"
LOCKS = "_locks"  # the leading '_' keeps it clear of every lane id, and of Repo.lanes()
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
BRANCH_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/+-]{0,199}")
SHA_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
CLAIM_RE = re.compile(r"#?[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")  # a session id; hooks/stop_ring.py SID

# The relative-identity lint, shared by the guard and handoff-check. Kept tight on purpose: each
# phrase names a session or lane only relative to the writer, which a reader in another lane
# resolves to itself or to the wrong peer (docs/lanes.md, the 2026-10-11 incident).
RELATIVE = re.compile(
    r"\b(?:(?:an)?other\s+(?:claude\s+)?session|this\s+session|the\s+other\s+(?:lane|session)"
    r"|my\s+(?:lane|session))\b", re.IGNORECASE)
RELATIVE_HINT = ("Write the lane id instead (`lane whoami`, `lane who #<n>`), or the session id; a "
                 "relative name reads as someone else in every other lane.")


def relative_phrases(text: str) -> list[str]:
    """The relative-identity phrases in text, lowercased, with spacing normalized."""
    return [" ".join(m.group(0).lower().split()) for m in RELATIVE.finditer(text or "")]


# A backtick fence's info string holds no backtick (```x``` is inline code, CommonMark). The
# indent stays loose (a tab too): under a list item a tab-indented fence is one, and the lint
# errs toward quoting.
FENCE = re.compile(r"\s{0,3}(`{3,}(?=[^`]*$)|~{3,})")
INLINE_CODE = re.compile(r"`[^`\n]*`")


def fenced(lines: list[str]) -> list[bool]:
    """Whether each line belongs to a fenced code block, its fence lines included.

    A fence opens with 3+ backticks or tildes and closes on a line of the same char, at least as
    long, with nothing after but whitespace. An unclosed fence runs to the end of the text, which
    errs toward passing quoted text, never toward denying prose."""
    out, fence = [], None
    for line in lines:
        m = FENCE.match(line)
        out.append(fence is not None or bool(m))
        if fence is None:
            if m:
                fence = m.group(1)
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                and not line[m.end():].strip():
            fence = None
    return out


def prose_only(text: str) -> str:
    """text without HTML comments, fenced code blocks (fenced) and inline code: what quotes an
    example rather than claiming anything. The one lint the guard and handoff-check share."""
    lines = re.sub(r"<!--.*?-->", " ", text or "", flags=re.DOTALL).splitlines()
    kept = [line for line, code in zip(lines, fenced(lines)) if not code]
    return INLINE_CODE.sub(" ", "\n".join(kept))


SECTION_BREAK = re.compile(r"#{1,2}\s")
# A code span as CommonMark reads one: a backtick run, closed by a run of the same length.
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")


UNCLOSED, STRAY = "an unclosed `<!--`", "a stray `-->` (a comment ended before it)"


def strip_comments(lines: list[str]) -> tuple[str, tuple[int, str] | None]:
    """One section's lines joined, each HTML comment cut out as markdown renders it, and its
    first flaw, (line index, UNCLOSED or STRAY), None without one. The one
    comment scan section() and comment_flaw share, so what the check passes is what the
    tools read: two scans that disagreed let a quoted `<!--` ... `-->` pair hide a `Keep open:`.

    Outside a comment, a fenced block or a code span (CODE_SPAN: ``<!--`` too) quotes a
    marker: it opens nothing. Inside one, the first `-->` ends it, backticks or not, and
    `<!-->` and `<!--->` are whole comments (CommonMark 0.31, HTML). A comment that starts its
    line takes the blanks around it along, so a `Keep open:` behind it still starts the line,
    not a wrap of the item before. A fence the section never closes
    counts as plain text, so a mistyped closer can't hide an opener after it. An unclosed
    comment's text is kept from its opener on: a `Keep open:` line in it still counts, and the
    check fails the record anyway. A `-->` outside code and comments is stray: a comment that
    quoted one ended there, and its tail reads as the record's."""
    plain: set[int] = set()  # fence lines read as plain text: fences the section never closed
    while True:
        out: list[str] = []
        opened = mark = stray = None
        fence = fence_at = None
        blank = True  # nothing but blanks kept since the last newline

        def keep(piece: str) -> None:
            nonlocal blank
            out.append(piece)
            tail = piece.rpartition("\n")
            blank = not tail[2].strip() if tail[1] else blank and not piece.strip()

        for i, line in enumerate(lines):
            m = FENCE.match(line) if opened is None else None
            if fence is not None:
                if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                        and not line[m.end():].strip():
                    fence = None
                keep(line + "\n")
                continue
            if m and i not in plain:
                fence, fence_at = m.group(1), i
                keep(line + "\n")
                continue
            pos = 0
            while True:
                if opened is not None:
                    end = line.find("-->", pos)
                    if end < 0:
                        break  # the comment runs on, newline and all
                    opened, pos = None, end + 3
                    if blank:  # it started its line: so does what follows it, unindented
                        pos = len(line) - len(line[pos:].lstrip())
                        kept = "".join(out)
                        out[:] = [kept[:kept.rfind("\n") + 1]]
                    continue
                start = line.find("<!--", pos)
                close = line.find("-->", pos)
                code = CODE_SPAN.search(line, pos)
                first = min((x for x in (start, close, code.start() if code else -1) if x >= 0),
                            default=-1)
                if code and code.start() == first:
                    keep(line[pos:code.end()])
                    pos = code.end()
                elif close == first >= 0:
                    stray = i if stray is None else stray
                    keep(line[pos:close + 3])
                    pos = close + 3
                elif start >= 0:
                    keep(line[pos:start])
                    opened, mark, pos = (i, start), len(out), start + 2  # `<!-->` closes itself
                else:
                    keep(line[pos:] + "\n")
                    break
        if fence is not None:
            plain.add(fence_at)
            continue
        if opened is not None:
            i, col = opened
            out[mark:] = ["\n".join([lines[i][col:], *lines[i + 1:]])]
            if stray is None or i < stray:
                return "".join(out), (i, UNCLOSED)
        return "".join(out), None if stray is None else (stray, STRAY)


def sections(text: str | None) -> list[tuple[int, list[str]]]:
    """(index of its first body line, body lines) for each section: split at every line
    section() ends a section at, the text before the first heading counting as one."""
    out: list[tuple[int, list[str]]] = [(0, [])]
    for i, line in enumerate((text or "").splitlines()):
        if SECTION_BREAK.match(line):
            out.append((i + 1, []))
        else:
            out[-1][1].append(line)
    return out


def comment_flaw(text: str | None) -> tuple[int, str] | None:
    """(1-based line, UNCLOSED or STRAY) for the first section whose comments don't parse
    cleanly, None when every one does: a `<!--` its own section never closes, or a stray `-->`.
    Either leaks a comment's text into what the tools read, where a `Keep open:` inside or
    after it can be missed. The same scan as section()'s (strip_comments)."""
    text = text or ""
    for first, body in sections(text):
        if (flaw := strip_comments(body)[1]) is not None:
            # splitlines also breaks at a form feed and the like, where an editor doesn't:
            # count the newlines before the flawed line instead.
            at = sum(len(x) for x in text.splitlines(keepends=True)[:first + flaw[0]])
            return text.count("\n", 0, at) + 1, flaw[1]
    return None


def added_phrases(old: str, new: str) -> list[str]:
    """The relative phrases new carries beyond those old already had (an Edit keeping one passes)."""
    left = relative_phrases(old)
    added = []
    for p in relative_phrases(new):
        if p in left:
            left.remove(p)
        else:
            added.append(p)
    return added


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def parse_iso(stamp) -> float | None:
    try:
        return datetime.datetime.fromisoformat(stamp).timestamp()
    except (TypeError, ValueError):
        return None


def git(args: list[str],
    cwd: str,
    check: bool = False,
    timeout: float = 60,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run git with C-locale output; check raises CalledProcessError on a non-zero exit.

    Without env, the caller's environment passes through whole: `done` sets GIT_COMMON_DIR for
    every git it runs, and the tests set GIT_AUTHOR_*. With env, every inherited GIT_* variable
    is dropped first and env's are set last: a GIT_DIR, GIT_INDEX_FILE, GIT_CONFIG_PARAMETERS or
    GIT_TRACE from the caller would redirect, reconfigure or log a sandbox-off call, so such a
    call names each GIT_* it wants."""
    if env is None:
        full = dict(os.environ, LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    else:
        full = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        full.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0")
        full.update(env)
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=full,
                          check=check, timeout=timeout)


# info/exclude's lines that the tools write: lane's own (add_exclude) and Claude Code's, for its
# runtime files. Matched whole, so a line of any other text is someone's own. limit: a line a later
# Claude Code adds reads as someone's until it is listed here, and refuses only a lane that has
# such a file.
RECORD_EXCLUDE = "/.lane/"
TOOL_EXCLUDES = frozenset({RECORD_EXCLUDE, "**/.claude/first-run"} | {f"**/.claude/{name}" for name in (
    "scheduled_tasks.lock", "scheduled_tasks.json", "routines/.state/", "worktrees/",
    "checkpoints/", "mailbox/", "agent-registry.json", "agent-memory-local",
    "assistant-daemon-state.json")})


# The global git ignore's lines for the sandbox's stubs (git/install-ignore.py puts them there).
# They hide the stub, and a real file of that name with it.
STUB_IGNORES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "git",
                            "sandbox-stubs.ignore")


def sandbox_stub(path: str) -> bool:
    """A character device: the Bash sandbox's /dev/null mount over a protected path the repo
    lacks (.claude/hooks, .bashrc). Never work, and gone outside the sandbox."""
    try:
        return stat.S_ISCHR(os.stat(path).st_mode)
    except OSError:
        return False


def same_file(path: str, twin: str, rel: str) -> bool:
    """Whether the checkout at twin holds the file rel as the one at path does: a regular file by
    its content, a link by its target (`lane new` makes a relative one absolute, copy_one).
    Runs sandbox-off over files a lane writes, so both sides go by dir fd: a link on the way (a
    dir of twin's that leads back into path, whose files go with it) or a FIFO is no twin, and
    nor is a file that is path's own."""
    parent, name = os.path.split(rel)
    with contextlib.ExitStack() as opened:
        def kept(fd: int) -> int:
            opened.callback(os.close, fd)
            return fd
        try:
            dirs = [kept(open_dir(root, parent)) for root in (path, twin)]
            mine, other = (os.stat(name, dir_fd=d, follow_symlinks=False) for d in dirs)
            if os.path.samestat(mine, other):
                return False
            if stat.S_ISLNK(mine.st_mode) and stat.S_ISLNK(other.st_mode):
                here, there = (os.readlink(name, dir_fd=d) for d in dirs)
                return here in (there, os.path.normpath(os.path.join(twin, parent, there)))
            if mine.st_size != other.st_size:
                return False
            fds = [kept(os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC,
                                dir_fd=d)) for d in dirs]
            if not all(stat.S_ISREG(os.fstat(fd).st_mode) for fd in fds):
                return False
            a, b = (open(fd, "rb", closefd=False) for fd in fds)
            while (chunk := a.read(1 << 20)) == b.read(1 << 20):
                if not chunk:
                    return True
        except OSError:
            pass
        return False


def held_work(path: str, twin: str | None, rel: str, known) -> str | None:
    """The first file at or under rel in the checkout at path that may hold work: no sandbox
    stub, not the same in twin, and not one known() says yes to. A dir that can't be read counts
    as one."""
    def work(name: str) -> bool:
        return not known(name) and not mount_stub(os.path.join(path, name)) and not (
            twin and same_file(path, twin, name))

    def unread(e: OSError):
        raise e
    top = os.path.join(path, rel.rstrip("/"))
    if known(rel) or not os.path.lexists(top):
        return None
    if os.path.islink(top) or not os.path.isdir(top):
        return rel if work(rel) else None
    try:
        for root, dirs, files in os.walk(top, onerror=unread):
            for name in sorted(files + [d for d in dirs if os.path.islink(os.path.join(root, d))]):
                if work(name := os.path.relpath(os.path.join(root, name), path)):
                    return name
    except OSError:
        return rel
    return None


def hidden_files(path: str, twin: str | None = None, tools: frozenset[str] = TOOL_EXCLUDES,
                 known=lambda name: False) -> list[tuple[str, str]]:
    """(repo-relative path, what hides it) for each file in the checkout at path that a clean
    `git status` says nothing about though it may hold work: one on disk whose index entry is
    flagged assume-unchanged or skip-worktree (an edit to it never shows); one only the shared
    info/exclude ignores, which every worktree reads, so a line one lane adds for itself hides
    the others' files too; and a real file that the global ignore's lines for the sandbox's
    stubs hide (STUB_IGNORES). A file a .gitignore or any other line of the global ignore covers
    isn't listed: that calls it disposable. Nor is a stub, what a line in tools hides, or an
    ignored file that is the same in twin, the checkout `lane` copied .worktreeinclude's files
    from (copy_includes takes them whatever ignores them): that one stays. Nor a name, a file's
    or its dir's, that known() says yes to.

    `lane done` runs it sandbox-off in the lane: ls-files and check-ignore compare no content, so
    no filter runs, nor a hook, fsmonitor or a submodule's status. OSError when git can't list
    them, since no list is no proof. A .gitignore counts tracked or not: tools write one holding
    `*` into their caches."""
    def run(args: list[str], data: bytes = b"", ok: tuple[int, ...] = (0,)) -> list[str]:
        # path names the checkout: never one the caller's environment names.
        env = {k: v for k, v in os.environ.items()
               if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
        env.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
        try:
            p = subprocess.run(["git", "-c", "core.fsmonitor=false", *args], cwd=path,
                               input=data, capture_output=True, env=env, timeout=60)
        except subprocess.TimeoutExpired:
            raise OSError(errno.ETIMEDOUT, f"git {args[0]} took over 60 s in {path}") from None
        if p.returncode not in ok:
            why = (os.fsdecode(p.stderr).strip().splitlines() or [f"exit {p.returncode}"])[-1]
            raise OSError(errno.EIO, f"git {args[0]} failed in {path}: {why}")
        return [os.fsdecode(x) for x in p.stdout.split(b"\0")[:-1]]

    out = []
    for entry in run(["ls-files", "-v", "-z"]):  # lower case: assume-unchanged; S: skip-worktree
        tag, name = entry[0], entry[2:]
        flags = [f for f, on in (("assume-unchanged", tag.islower()),
                                 ("skip-worktree", tag in "Ss")) if on]
        if flags and os.path.lexists(os.path.join(path, name)) and not known(name):
            out.append((name, "flagged: `git update-index "
                              f"{' '.join(f'--no-{f}' for f in flags)}` shows its edits"))
    # --directory names a dir that holds only ignored files, and lists what it holds unless a
    # pattern matches the dir itself (node_modules).
    ignored = run(["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"])
    if ignored:
        with open(STUB_IGNORES, encoding="utf-8") as f:
            stubs = {line for line in f.read().splitlines() if line.startswith("/")}
        # check-ignore reads a name as a pathspec and takes no --literal-pathspecs: `./` in
        # front keeps a leading `:(top)` a name, and --no-index keeps `[a].md` from passing for
        # a tracked `a.md`.
        fields = run(["check-ignore", "--no-index", "-v", "-z", "--stdin"],
                     b"".join(b"./" + os.fsencode(n) + b"\0" for n in ignored), ok=(0, 1))
        for source, _, pattern, name in zip(*[iter(fields)] * 4):
            name = name.removeprefix("./")
            # The repo's own come relative; a global ignore named .gitignore comes absolute.
            if os.path.basename(source) == ".gitignore" and not os.path.isabs(source):
                continue
            if source.endswith("/info/exclude"):
                # .lane/ by its name too: a later, wider line (`.*`) is the one git reports. And
                # NEXT_DIR, which such a line covers: next_gone judges it.
                if pattern in tools or RECORD_EXCLUDE in tools and name.startswith(
                        (".lane/", NEXT_DIR + "/")):
                    continue
                why = f"hidden by the line `{pattern}` in the shared info/exclude"
            elif pattern in stubs:
                why = (f"hidden by the line `{pattern}` in the global git ignore: add it with "
                       "`git add -f`")
            else:
                continue
            if work := held_work(path, twin, name, known):
                out.append((name, why if work == name else f"{why}; it holds {work}"))
    return sorted(out)


def hidden_words(hidden: list[tuple[str, str]]) -> str:
    """hidden_files' answer for a refusal: the first five, each with what hides it."""
    more = f" and {len(hidden) - 5} more" if len(hidden) > 5 else ""
    return printable("; ".join(f"{n} ({why})" for n, why in hidden[:5]) + more)


def printable(words: str) -> str:
    """words, with what isn't UTF-8 in a name replaced: print() raises on it otherwise."""
    return os.fsencode(words).decode(errors="replace")


CLOCK_SLACK = 10  # secs: WSL2's wall clock steps, and GitHub keeps another clock


def dated_ahead(mtime: float) -> bool:
    """Whether a status file's date is in the future: every turn, commit and merge until then
    would read as older than it, and pass."""
    return mtime > time.time() + CLOCK_SLACK


# A plain /pass respawns the pane, which kills every background task with it. So it goes ahead
# only after a Stop that listed no task but these: `dream` is memory upkeep, and an `artifact
# watch` is the live watch the Artifact tool arms on each publish (hooks/stop_ring.py
# artifact_url), a subscription for comments, not work in flight. The model never sees its id,
# so a session can't stop it, and it blocked every plain pass after a publish (incident
# e7cc7b9a, 2026-10-13). The respawn ends it, as quitting would. Teammates and
# monitors count, though stop-ring.sh rings past them (it asks "is the turn waiting on its
# result?", not "would a respawn kill it?"). pass-respawn refuses by this rule, and the autopass
# watcher (hooks/context_watch.py) says "compact mode" by it, so the two never disagree.
PLAIN_PASS_IGNORES = frozenset({"dream", "artifact watch"})


def plain_pass_ignores(entry: dict) -> bool:
    """Whether a plain pass lets the respawn end this task (a task_entries entry): a label
    PLAIN_PASS_IGNORES names, and for an artifact watch its page too. stop_ring writes `url`
    only for a description artifact_url matched, so a type merely spelled `artifact watch`
    still blocks."""
    return entry["label"] in PLAIN_PASS_IGNORES and (entry["label"] != "artifact watch"
                                                     or bool(entry.get("url")))
TASK_FIELDS = ("id", "description", "url")


def task_entries(tasks) -> list[dict] | None:
    """A stop record's `tasks` (or the Stop payload's labels) as entries, {label} plus the
    string fields of TASK_FIELDS it has; None when tasks isn't a list. An entry is a label or an
    object holding one; anything else, or an empty label, is `unlabeled`. Only strings survive:
    the record is data, and its text reaches tmux, the toast and pass.log."""
    if not isinstance(tasks, list):
        return None
    out = []
    for t in tasks:
        label = t if isinstance(t, str) else t.get("label") if isinstance(t, dict) else None
        e = {"label": label if isinstance(label, str) and label else "unlabeled"}
        if isinstance(t, dict):
            e.update({k: t[k] for k in TASK_FIELDS if isinstance(t.get(k), str)})
        out.append(e)
    return out


def plain_pass_blockers(tasks) -> list[dict]:
    """The entries (task_entries) that make a plain pass refuse, in order: every task but those
    plain_pass_ignores lets go. A list that isn't a list blocks, as `?`: with no task list the
    respawn can't be shown safe."""
    entries = task_entries(tasks)
    if entries is None:
        return [{"label": "?"}]
    return [e for e in entries if not plain_pass_ignores(e)]


TASK_NOUNS = {"unlabeled": "unlabeled task", "None": "unlabeled task"}


def describe_task(entry: dict, chars: int) -> str:
    """One task (a task_entries entry) as pass-respawn's refusal, pass.log, --tasks and the
    autopass nudge name it: its noun, then an artifact watch's page or else its description in
    double quotes (cut to chars), then its id in parentheses, each when the record has it:
    'monitor "deploy events" (b0fzd27l4)'."""
    text = TASK_NOUNS.get(entry["label"], entry["label"])
    if url := entry.get("url"):
        text += f" {url[:chars]}"
    elif desc := entry.get("description"):
        text += f' "{desc if len(desc) <= chars else desc[:chars - 3] + "..."}"'
    return text + (f" ({entry['id']})" if entry.get("id") else "")


def state_dir() -> str:
    """$XDG_STATE_HOME/dotclaude: readable but not writable from the Bash sandbox, and denied to
    delegated agents (policy.toml's {state_dir})."""
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                        "dotclaude")


MACHINE_CONFIG = "lanes-machine.toml"  # in the state dir, beside lanes/: no sandbox writes it
MACHINE_READ = 1 << 16  # bytes of the machine config read
# A coordination device's name: it names the branch device/<name> in the coordination repo and
# ends the recorded lead's title key (`<project>/lead/<name>`).
DEVICE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")


def machine_config_path() -> str:
    return os.path.join(state_dir(), MACHINE_CONFIG)


def read_machine_config() -> dict:
    """The machine config (written only by a bare `lane init`), parsed; {} when it is missing.
    OSError when it won't read or is no regular file (read_head: a FIFO never blocks), ValueError
    when it is too big or won't parse. `lane` and hooks/session-title.sh both read it here."""
    path = machine_config_path()
    raw = read_head(path, MACHINE_READ + 1)
    if raw is None:
        if not os.path.lexists(path):
            return {}
        raise OSError(f"{path}: unreadable, or no regular file")
    if len(raw) > MACHINE_READ:
        raise ValueError("too big")
    try:
        return tomllib.loads(raw.decode())
    except UnicodeDecodeError as e:
        raise ValueError(str(e))


def coord_device() -> str:
    """This device's coordination name: the machine config's device when it and coord-repo are
    both set (when `lane`'s coord_config finds a coordination repo), else ''. Raises as
    read_machine_config does, and ValueError on a device DEVICE_RE refuses."""
    cfg = read_machine_config()
    url, device = str(cfg.get("coord-repo", "")), str(cfg.get("device", ""))
    if not url or not device:
        return ""
    if not DEVICE_RE.fullmatch(device):
        raise ValueError(f"device {device!r}")
    return device


class Repo:
    """Where a directory sits: its checkout, the shared common dir and the main checkout."""

    def __init__(self, toplevel: str, common_dir: str):
        self.toplevel = os.path.realpath(toplevel)
        self.common_dir = os.path.realpath(common_dir)
        self.main = os.path.dirname(self.common_dir)  # toplevel == this means the main checkout
        self.lanes_dir = os.path.join(self.common_dir, LANES)
        self.rejected: list[tuple[str, str]] = []  # filled by lanes()
        self.twins: dict[str, list[str]] = {}  # by lanes(): realpath -> ids of 2+ records there

    @property
    def is_main(self) -> bool:
        return self.toplevel == self.main

    @property
    def key(self) -> str:
        """This repo's name in places other repos share: its config's in the state dir, its
        `lane trial` scratch dirs' names (in the lane's .lane-trial/, and the lead notes' index
        in the temp dir). 12 hex of the common dir's sha256."""
        return hashlib.sha256(self.common_dir.encode()).hexdigest()[:12]

    @property
    def config_path(self) -> str:
        """Out of the repo, where sandboxed Bash can't write (docs/lanes.md S3). One file per
        common dir."""
        return os.path.join(state_dir(), LANES, f"{os.path.basename(self.main)}-{self.key}.toml")

    @property
    def lead_path(self) -> str:
        """The lead record (read_lead), beside the config: only a bare command can write it, so
        no lane's sandboxed Bash can make itself the lead. tmux/tmux-tab-bar reads this path."""
        return self.config_path.removesuffix(".toml") + ".lead.json"

    @property
    def claim_path(self) -> str:
        """The lead claim (read_claim): when an explicit `lane lead` last ran on this device,
        which `lane sync` publishes so the other devices' `addr lead` can tell where the lead
        is. Beside the config, for the lead record's reason: no lane's sandboxed Bash may
        claim the lead."""
        return self.config_path.removesuffix(".toml") + ".claim.json"

    @property
    def notes_base_path(self) -> str:
        """The lead notes' base (read_notes_base): the sha256 of STATUS.md and PLAN.md as this
        device last published or pulled them, which an explicit `lane lead` compares both sides
        with. Beside the claim, for its reason: a lane that could write it could make another
        device's notes overwrite the lead's own."""
        return self.config_path.removesuffix(".toml") + ".lead-notes.json"

    def closing_path(self, lane_id: str) -> str:
        """Where `lane done` records the pane shells it proved lane lane_id's for a rerun (the
        CLI's save_proof), beside the config: `done` signals by it, so only a bare command may
        write it, never lane.json's sandbox-writable dir."""
        return os.path.join(self.config_path.removesuffix(".toml") + ".closing", lane_id + ".json")

    def parked_path(self, lane_id: str) -> str:
        """Lane lane_id's parked flag (`lane park`), beside the config: a parked lane gives up its
        cap slot, so only a bare command may write it. A lane.json field would let any lane's
        sandboxed Bash park itself out of the cap, or unpark another."""
        return os.path.join(self.config_path.removesuffix(".toml") + ".parked", lane_id + ".json")

    def private_fix_path(self, lane_id: str) -> str:
        """Lane lane_id's private-fix flag (`lane new --private-fix`), beside the config: while
        it stands, hooks/push_guard.py asks before every push from the repo, so only the
        lead's bare `lane new` may write it and only `lane done` clears it, never a lane's
        sandboxed Bash."""
        return os.path.join(self.config_path.removesuffix(".toml") + ".private-fix",
                            lane_id + ".json")

    @property
    def tickets_dir(self) -> str:
        """The lead's one-use lock tickets (`lane go`), beside the config: only a bare command
        may write them, so no lane's sandboxed Bash can issue itself one. Each ticket's spent
        mark lives in its lane's data dir instead (`lane lock` runs sandboxed)."""
        return self.config_path.removesuffix(".toml") + ".tickets"

    def served_dir(self, lane_id: str) -> str:
        """Lane lane_id's serve records, beside the config: `serve --stop` signals by them, so
        only a sandbox-off `lane serve` may write them, never a lane's sandboxed Bash. `lane
        done` removes the dir once nothing the records name still runs."""
        return os.path.join(self.config_path.removesuffix(".toml") + ".served", lane_id)

    def served_path(self, lane_id: str, port: int) -> str:
        """What `lane serve` started on port: its leader's pid, start and boot, and the token
        in the environment of everything it started."""
        return os.path.join(self.served_dir(lane_id), f"{port}.json")

    @property
    def has_lanes(self) -> bool:
        """A lanes repo: `lane init` wrote its config."""
        return os.path.isfile(self.config_path)

    def check_lanes_dir(self) -> None:
        """A linked <common-dir>/lanes would carry every lanes write (the lock, records, the
        mirror, archives) wherever it points."""
        if os.path.islink(self.lanes_dir):
            raise Untrusted(f"{self.lanes_dir} is a symlink")

    def lanes(self, shared: bool = False) -> list[dict]:
        """Every registered (not closed) lane's lane.json that passes record_problem, sorted by
        id. Records that fail, and every record of a path two records claim, are left out and
        listed in self.rejected as (id, why). shared=True keeps the latter: neither may name a
        session's lane or be acted in, but each still holds its claims, port and cap slot, or a
        planted twin would void the real lane's claims. A folder with no lane.json, a record
        that can't be opened and a lanes dir that can't be listed are left out the same way: the
        lane may well be live."""
        out, self.rejected, self.twins = [], [], {}
        if os.path.islink(self.lanes_dir):
            self.rejected.append(("*", f"{self.lanes_dir} is a symlink"))
            return out
        try:
            with os.scandir(self.lanes_dir) as entries:
                ids = sorted(e.name for e in entries if e.name[0] not in "._"
                             and (e.is_symlink() or e.is_dir()))
        except FileNotFoundError:  # no lane made yet
            return out
        except OSError as e:
            self.rejected.append(("*", f"{self.lanes_dir} can't be listed ({e.strerror or e})"))
            return out
        for lane_id in ids:
            try:
                out.append(read_record(self, lane_id))
            except Untrusted as e:
                # A name no lane can have, holding no record, is no lane's folder.
                if valid_id(lane_id) or os.path.lexists(self.lane_json(lane_id)):
                    self.rejected.append((lane_id, str(e)))
            except FileNotFoundError:
                if os.path.lexists(self.lane_dir(lane_id)):  # else closed meanwhile
                    self.rejected.append((lane_id, (
                        f"lanes/{lane_id} has no lane.json: put it back, or move that folder out "
                        f"of {self.lanes_dir} and run `lane adopt` on the lane's worktree")))
            except OSError as e:
                self.rejected.append((lane_id, f"lanes/{lane_id}/lane.json can't be read "
                                               f"({e.strerror or e})"))
        seen = {}
        for lane in out:
            seen.setdefault(os.path.realpath(lane["path"]), []).append(lane["id"])
        self.twins = {p: ids for p, ids in seen.items() if len(ids) > 1}
        for p, ids in self.twins.items():
            self.rejected += [(i, f"shares its path {p} with {', '.join(ids)}") for i in ids]
        return out if shared else [lane for lane in out
                                   if os.path.realpath(lane["path"]) not in self.twins]

    def lane_at(self, toplevel: str, lanes: list[dict] | None = None) -> dict | None:
        top = os.path.realpath(toplevel)
        for lane in self.lanes() if lanes is None else lanes:
            if os.path.realpath(lane.get("path") or "") == top:
                return lane
        return None

    def identity(self, lanes: list[dict] | None = None) -> tuple[str, dict | None]:
        """("lane", lane) | ("main", None) | ("unregistered", None) | ("plain", None). Untrusted
        for a checkout outside main that matches no record while one is rejected and may be
        its: a record that won't read or check out (its path can't be trusted), the symlinked
        lanes dir, or twins (two records of one path) on this checkout's path. Twins elsewhere
        name their own path, so they leave this checkout unregistered."""
        if not self.has_lanes:
            return "plain", None
        # Main first: sandboxed Bash can write any lane.json, so no record may name main (LR1).
        if self.is_main:
            return "main", None
        lane = self.lane_at(self.toplevel, lanes)
        if lane:
            return "lane", lane
        # self.rejected is the lanes() call's that lane_at matched against. A rejected record
        # may be this checkout's, so outside main it isn't told from one: Untrusted.
        top = os.path.realpath(self.toplevel)
        twin_at = {i: p for p, ids in self.twins.items() for i in ids}
        mine = [(i, why) for i, why in self.rejected if twin_at.get(i, top) == top]
        if mine and not inside(self.toplevel, self.main):
            lane_id, why = mine[0]
            raise Untrusted(f"{self.toplevel} matches no lane record, and lane {lane_id}'s is "
                            f"left out ({why}), so it may be this checkout's: fix or remove it")
        return "unregistered", None

    def config(self) -> dict:
        with open(self.config_path, "rb") as f:
            return tomllib.load(f)

    def lane_dir(self, lane_id: str) -> str:
        return os.path.join(self.lanes_dir, lane_id)

    def lane_json(self, lane_id: str) -> str:
        return os.path.join(self.lane_dir(lane_id), "lane.json")


# The env of the git `lane addr --repo` runs in a repo it was only handed. The excluded-command
# guard judged the cwd's git config, not that repo's, which any sandboxed session that can write
# it may have planted (one rooted at $HOME can write every repo's under it). So, as
# excluded_guard.git_read and install-state.py's commits_past run git: no GIT_* from the caller
# (git.env drops them, a GIT_DIR or the sandbox's safe.directory=* included), no system or global
# config, no transport. git's own ownership check stays on: a repo another user owns is refused.
HANDED_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
              "GIT_OPTIONAL_LOCKS": "0", "GIT_ALLOW_PROTOCOL": "none", "GIT_NO_LAZY_FETCH": "1"}


def resolve(cwd: str, env: dict[str, str] | None = None, timeout: float = 60) -> Repo | None:
    """The Repo holding cwd, or None outside a work tree (or when git fails, runs past timeout
    or prints a path that isn't UTF-8). env as git's: HANDED_ENV for a repo the
    excluded-command guard didn't judge."""
    try:
        p = git(["rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"], cwd,
                timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    lines = p.stdout.splitlines()
    if p.returncode != 0 or len(lines) != 2:
        return None
    return Repo(lines[1], lines[0])


def unresolved_reason(cwd: str) -> str | None:
    """Why resolve(cwd) may have failed, read without git: "<path> is not a regular file" for the
    first HEAD, config or commondir that isn't one, in the git dir of the checkout holding cwd or in
    its common dir (LR8); None when nothing there says. For a failure path only: the gitfile and
    commondir it follows are a lane's to write, so this names, never trusts."""
    d = os.path.abspath(cwd)
    while True:
        dot = os.path.join(d, ".git")
        if os.path.lexists(dot):
            break
        if (up := os.path.dirname(d)) == d:
            return None
        d = up
    git_dir = dot
    if not os.path.isdir(dot):
        text = (read_head(dot, 4096) or b"").decode(errors="replace").strip()
        if not text.startswith("gitdir: ") or "\0" in text:
            return None
        git_dir = os.path.join(d, text.removeprefix("gitdir: "))
    dirs = [git_dir]
    if (common := read_head(os.path.join(git_dir, "commondir"), 4096)) is not None:
        if "\0" in (common_text := common.decode(errors="replace").strip()):
            return None
        dirs.append(os.path.join(git_dir, common_text))
    for g in dirs:
        for name in ("HEAD", "config", "commondir"):
            path = os.path.normpath(os.path.join(g, name))
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                return f"{path} is not a regular file"
    return None


PROJECT_NAME_MAX = 100  # characters of a project name; a longer one is none
PROJECT_NAME_BAD = re.compile(r"[/\s\x00-\x1f\x7f-\x9f]")
PROJECT_GIT_WAIT = 5  # seconds for project_name's one git call


def project_name(repo: Repo) -> str | None:
    """The project's short name, as a session's title starts with it (`<name>/lead`,
    `<name>/<lane id>`): the last path component of the base remote's URL (its last url, as
    `git config --get` reads it), lowercased, minus a trailing .git. The base remote is the one `lane`'s base_parts picks, the longest remote name that
    prefixes the config's base. https, ssh:// and scp-like user@host:owner/name.git all work,
    and a local path. None with no lanes config, no such remote, no usable URL, or a name that
    is empty, holds a '/', whitespace or a control character, or runs past PROJECT_NAME_MAX.

    Cheap, since a UserPromptSubmit hook calls it on every prompt: the config file and one git
    call, which reads the common dir's config alone (no lane's sandbox can write it) with no
    inherited GIT_* and no global or system config (HANDED_ENV). Never raises."""
    try:
        base = repo.config().get("base", "origin/main")
    except (OSError, ValueError):  # tomllib.TOMLDecodeError is a ValueError
        return None
    if not isinstance(base, str):
        return None
    ref = base if base.startswith("refs/") else f"refs/remotes/{base}"
    if not ref.startswith("refs/remotes/"):
        return None
    rest = ref.removeprefix("refs/remotes/")
    try:
        p = git(["config", "-z", "--file", os.path.join(repo.common_dir, "config"),
                 "--get-regexp", r"^remote\."], repo.common_dir, timeout=PROJECT_GIT_WAIT,
                env=HANDED_ENV)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    if p.returncode != 0:
        return None
    remotes, urls = set(), {}
    for entry in p.stdout.split("\0"):
        key, _, value = entry.partition("\n")
        name, dot, var = key.removeprefix("remote.").rpartition(".")
        if key.startswith("remote.") and dot and name:
            remotes.add(name)  # as `git remote` lists them: any key of the section
            if var == "url":
                urls[name] = value  # the last, as `git config --get` (lane's remote_url) takes it
    remote = max((r for r in remotes if rest.startswith(r + "/") and len(rest) > len(r) + 1),
                 key=len, default=None)
    url = urls.get(remote or "", "").rstrip("/")
    if "://" in url:
        url = url.partition("://")[2].partition("/")[2]  # the path after the host
    elif re.match(r"[^/]*:", url):  # scp-like: the path after the colon
        url = url.partition(":")[2]
    # Lowercase: GitHub ignores case and lane's project_key lowercases, so a clone of DotClaude on
    # one device and of dotclaude on another give one key.
    name = url.rpartition("/")[2].lower().removesuffix(".git")
    if not name or len(name) > PROJECT_NAME_MAX or name in (".", "..") \
            or PROJECT_NAME_BAD.search(name):
        return None
    return name


def resolve_path(path: str) -> Repo | None:
    """The Repo holding a file path that may not exist yet: resolved from its nearest existing dir."""
    d = os.path.dirname(os.path.realpath(path))
    while d and not os.path.isdir(d):
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent
    return resolve(d) if d else None


def common_dir_of(path: str) -> str | None:
    """The git common dir for a path inside a .git dir, where --show-toplevel fails."""
    d = os.path.dirname(os.path.realpath(path))
    while d and not os.path.isdir(d):
        d = os.path.dirname(d)
    try:
        p = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], d)
    except (OSError, subprocess.SubprocessError):
        return None
    return os.path.realpath(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def is_live(lane: dict) -> bool:
    """A lane whose worktree still exists. A stale one's claims are void (invariant 3)."""
    return os.path.isdir(lane.get("path") or "")


def record_dir(lane: dict) -> str:
    return os.path.join(lane["path"], RECORD_DIR)


def record_is_link(lane: dict) -> bool:
    """A .lane that is itself a symlink (a repo can commit `.lane -> ..`): following it would
    mirror and archive its whole target, so the mirror, `done`, `new` and `adopt` refuse one and
    the guard denies writes through one."""
    return os.path.islink(record_dir(lane))


def record_path(lane: dict) -> str:
    return os.path.join(record_dir(lane), "STATUS.md")


def open_prompt(lane: dict) -> str:
    """The prompt `lane open` starts a lane's session with, unless --prompt names another. `park`
    knows a session that took no other input by it (launch_prompts)."""
    return (f"You are lane `{lane['id']}`. Read your lane record `{record_path(lane)}`, then plan "
            "the brief it holds.")


def resume_text(status_rel: str, in_lane: bool, approved: bool) -> str:
    """The prompt a /pass starts the next session with (pass-respawn's resume_prompt, before any
    compact-mode tail), status_rel the status file relative to the checkout."""
    step = "continue with the approved next step" if approved else "plan the next step"
    return (f"Read your lane record {status_rel}, then {step}." if in_lane
            else f"Read STATUS.md (and PLAN.md if present), then {step}.")


# How the prompts `lane open` (open_prompt) and a /pass in a lane (resume_text) type begin. The
# transcript marks them typed, as it does Hayden's own.
LAUNCH_OPENINGS = ("Read your lane record ", "You are lane `")
# The prompts that tools type into a lane, by how each begins: those, and the line a compact pass
# types first. One Hayden typed himself reads the same, so it counts as a tool's.
# limit: a /pass outside a lane types another (resume_text), and `lane open --prompt` any text;
# add the first here if plans ever start without a click outside lanes.
MACHINE_PROMPTS = (*LAUNCH_OPENINGS, "/compact ")


def launch_prompts(lane: dict) -> set[str]:
    """Every prompt a lane's session is launched with when nobody chose one: `lane open`'s, and a
    /pass's that respawns a new session, approved or not. A /pass that compacts keeps its
    session, so its prompt never opens one."""
    rel = os.path.join(RECORD_DIR, "STATUS.md")
    return {open_prompt(lane), resume_text(rel, True, False), resume_text(rel, True, True)}


def port_block(lane: dict) -> range | None:
    """The ports a lane holds: `block` ports from `port` (a lane.json without `block`, as the
    CLI wrote it before blocks, holds its one port), or None with no port."""
    port = lane.get("port")
    return None if port is None else range(port, port + lane.get("block", 1))


def block_text(lane: dict) -> str | None:
    """'5191' or '5191-5193', or None with no port."""
    block = port_block(lane)
    if block is None:
        return None
    return str(block[0]) if len(block) == 1 else f"{block[0]}-{block[-1]}"


def ports_text(lane: dict) -> str:
    """'port 5191', 'ports 5191-5193' or 'port none', for the CLI's lines and the hook's."""
    text = block_text(lane)
    return f"port{'s' if text and '-' in text else ''} {text or 'none'}"


def walk_record(src: str, rel: str = ""):
    """Yield (path, relative path, kind) under src, kind 'dir', 'file' or 'link'. A symlink is
    never followed, to a file or a dir, dangling or not: following one copied whatever it reached
    (`../..`, a home dir, its keys) into the mirror and every archive. Evidence is real files."""
    for entry in sorted(os.scandir(src), key=lambda e: e.name):
        path, sub = entry.path, os.path.join(rel, entry.name)
        if entry.is_symlink():
            yield path, sub, "link"
        elif entry.is_dir(follow_symlinks=False):
            yield path, sub, "dir"
            yield from walk_record(path, sub)
        else:
            yield path, sub, "file"


# How a dir is opened only to reach what is under it (openat, mkdirat, fstatat by its fd):
# O_PATH on Linux, O_SEARCH on macOS (which has no O_PATH; checked there on an execute-only
# dir), so an execute-only dir on the way still opens. O_RDONLY only where neither exists.
O_WALK = getattr(os, "O_PATH", getattr(os, "O_SEARCH", os.O_RDONLY))


CREATE_TRIES = 3  # opens of a name under a dir fd that create_at makes, on ENOENT


def regular_fd(fd: int, what: str) -> int:
    """fd, when it is a regular file's; otherwise closes it and raises (LR8)."""
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(errno.EINVAL, f"{what} is not a regular file")
    return fd


def create_at(name: str, flags: int, mode: int, dir_fd: int) -> int:
    """os.open(name, flags | O_CREAT, mode, dir_fd=dir_fd), without O_EXCL: open name, making it
    when missing. macOS's openat fails such an open with ENOENT for the loser of a race to make
    the name (on a Mac, 2026-12-01: the loser of each of 300 two-process races; an open by path
    never did), so two lane commands making one lock file at once lost one of them. The name
    exists by the retry, which opens it. An ENOENT every try (the dir itself gone) raises."""
    for attempt in range(CREATE_TRIES):
        try:
            return os.open(name, flags | os.O_CREAT, mode, dir_fd=dir_fd)
        except FileNotFoundError:
            if attempt == CREATE_TRIES - 1:
                raise
    raise AssertionError("unreachable")


def open_dir(root: str | int, rel: str, create: bool = False) -> int:
    """fd of the dir root/rel, opening each name below root by fd with O_NOFOLLOW: a symlink
    anywhere on the way, even one swapped in mid-walk, fails the open (ELOOP or ENOTDIR)
    instead of leading out of root. root, a path or a dir fd, is trusted as it stands: its
    parent must be one no sandbox can write. create makes missing dirs."""
    names = [d for d in rel.split("/") if d]
    if any(d in (".", "..") for d in names):  # O_NOFOLLOW stops links, never `..`
        raise OSError(errno.EINVAL, f"{rel!r} has a '.' or '..' in it")
    # O_WALK on the way down (an execute-only dir above a lane still opens), O_RDONLY at the end,
    # where callers list or read.
    way = O_WALK | os.O_DIRECTORY
    fd = (os.open(root, way if names else os.O_RDONLY | os.O_DIRECTORY) if isinstance(root, str)
          else os.dup(root) if not names else os.open(".", way, dir_fd=root))
    try:
        for i, d in enumerate(names):
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(d, dir_fd=fd)
            last = os.O_RDONLY | os.O_DIRECTORY if i == len(names) - 1 else way
            nxt = os.open(d, last | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
    except BaseException:
        os.close(fd)
        raise
    return fd


def common_fd(repo: "Repo", rel: str = "", create: bool = False) -> int:
    """fd of <common>/rel, walked from the common dir's parent, the main checkout, which no
    lane's sandbox can write. Sandboxed Bash can write the common dir, so worktrees/, lanes/
    or anything under them may be a symlink by now; a removal or write sandbox-off goes by name
    under this fd, never by a path through them."""
    parent, name = os.path.split(repo.common_dir)
    return open_dir(parent, f"{name}/{rel}" if rel else name, create)


def real_dir_at(dir_fd: int, name: str) -> bool:
    """name under dir_fd is a dir and not a link to one."""
    try:
        return stat.S_ISDIR(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


SHOWN = re.compile(r"[\x00-\x1f\x7f-\x9f]")  # C0, DEL and C1: masked in what lane tools print


def shown(text: str) -> str:
    """text with its control characters (SHOWN) masked, fit for a terminal."""
    return SHOWN.sub("?", text)


def git_tamper(common_dir: str) -> list[str]:
    """The tripwire for DA15/DA16: one plain reason per sign that the git common dir may make
    git serve content other than what the remote showed, [] when there is none. Sandboxed Bash
    in any lane can write the common dir. It flags any replace ref (loose under refs/replace/ or
    a packed-refs line), a non-blank objects/info/alternates (the file exists empty in a normal
    repo) or info/attributes (checkout conversions no config turns off), an info/grafts or
    shallow file existing at all, and a commondir of any type: a real common dir never holds
    one, and git follows one in any git dir, a main checkout's .git too, to name another dir as
    the common dir (so a caller handed git's answer would check that dir; repo_tamper checks the
    checkout's own .git as well). It also flags a symlink directly under worktrees/ (LR3: gc's
    `worktree prune` deletes through it) and one anywhere under logs/ or a worktree's logs/ (LR4: a
    reflog write follows it), a symlink directly in common_dir (LR5: a fetch writes FETCH_HEAD
    through it), and a symlink anywhere under refs/ (LR6: update-ref creates a ref file through it).
    Everywhere but git-lfs's store and lanes/ it flags a fifo, and a symlink no rule above judges
    (LR8: _type_walk), and in a git dir's objects/ anything but a regular file or a dir (LR9).
    Nothing below common_dir is followed: each name opens by fd with O_NOFOLLOW (open_dir), so a
    symlink is a finding in itself. Fails closed: whatever can't be read is a
    finding, never clean. `lane ls`, handoff-check and setup.sh (through this file's `git-tamper`
    command) call it. Each reason comes masked (shown): a replace ref's name and a packed-refs line
    are a lane's to choose."""
    return [shown(r) for r in _tamper(common_dir)]


def repo_tamper(repo: "Repo") -> list[str]:
    """git_tamper for repo's common dir and for the .git dir of its main checkout and of its
    toplevel where each is a dir: repo.common_dir is git's answer, which a commondir file planted
    in that .git redirects to a clean dir. A finding outside the common dir names its dir."""
    seen, reasons = set(), []
    for d in (repo.common_dir, os.path.join(repo.main, ".git"),
              os.path.join(repo.toplevel, ".git")):
        if d != repo.common_dir and not os.path.isdir(d):
            continue  # a worktree's gitfile, or no checkout there
        if (key := os.path.realpath(d)) in seen:
            continue
        seen.add(key)
        found = git_tamper(d)
        reasons += found if d == repo.common_dir else [f"{shown(d)}: {r}" for r in found]
    return reasons


def _tamper(common_dir: str) -> list[str]:
    try:
        root = os.open(common_dir, os.O_RDONLY | os.O_DIRECTORY)
    except OSError as e:
        return [f"the git common dir {common_dir} can't be opened ({e.strerror or e}): "
                "counted as tampered"]
    checks = (("", _top_links), ("refs/replace", _replace_refs), ("packed-refs", _packed_replace),
              ("objects/info/alternates", _nonblank), ("info/attributes", _nonblank),
              ("info/grafts", _exists), ("shallow", _exists), ("commondir", _exists),
              ("worktrees", _worktree_links), ("logs", _log_links), ("refs", _ref_links),
              ("", _type_walk))
    reasons = []
    try:
        for rel, check in checks:
            try:
                reasons += check(root, rel)
            except OSError as e:
                reasons.append(f"{rel or 'the top level'} can't be checked ({e.strerror or e}): "
                               "counted as tampered")
    finally:
        os.close(root)
    return list(dict.fromkeys(reasons))  # two checks of one path may give the same reason


def _parent(root: int, rel: str) -> tuple[int, str] | None:
    """(fd of rel's dir, rel's last name), the dir opened from root without following; None when
    a dir on the way is missing. The caller closes the fd."""
    head, name = os.path.split(rel)
    try:
        return open_dir(root, head), name
    except FileNotFoundError:
        return None


def _lstat(dir_fd: int, name: str) -> os.stat_result | None:
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def read_nofollow(root: int, rel: str) -> bytes | None:
    """rel's bytes, None when it is missing. A symlink or anything but a regular file raises."""
    if (at := _parent(root, rel)) is None:
        return None
    fd, name = at
    try:
        st = _lstat(fd, name)
        if st is None:
            return None
        if not stat.S_ISREG(st.st_mode):
            kind = "a symlink" if stat.S_ISLNK(st.st_mode) else "not a regular file"
            raise OSError(errno.EINVAL, f"it is {kind}")
        # O_NOFOLLOW: a link swapped in after the lstat fails; O_NONBLOCK: a fifo never hangs.
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)
    with open(f, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise OSError(errno.EINVAL, "it is not a regular file")
        return fh.read()


def _top_links(root: int, rel: str) -> list[str]:
    """LR5: each symlink directly in the common dir, which a real one never holds: git, run
    sandbox-off, writes FETCH_HEAD, ORIG_HEAD, packed-refs, index and the rest through a planted
    link. Only links: what else sits there is _type_walk's."""
    found = []
    for n in sorted(os.listdir(root)):
        st = _lstat(root, n)
        if st is not None and stat.S_ISLNK(st.st_mode):
            found.append(f"{n} is a symlink: git, run outside the sandbox, writes the files at "
                         "the common dir's top through a link")
    return found


# Not walked: git-lfs's store (no git-lfs on the PC to probe what it keeps there), and lanes/,
# the lane CLI's own store: git never reads it, and the CLI opens each file there non-blocking
# and checks its type (read_record, lock, open_regular, regular_fd) or makes it fresh (O_EXCL).
# A git dir's objects/ gets _store_walk's stricter rule instead.
TYPE_SKIP = ("lfs", "lanes")
# Read by another check, which already refuses anything but a regular file there.
TYPE_JUDGED = {("packed-refs",), ("shallow",), ("commondir",), ("info", "attributes"),
                ("info", "grafts")}


def _type_walk(root: int, rel: str) -> list[str]:
    """LR8: each fifo anywhere in the common dir but where _type_skipped says, and each
    symlink no other check judges (_link_judged), but in the hooks/ dir of the common dir or of
    a submodule's git dir (git only runs a hook, and the lane CLI's git none) or for an editor's
    lock link (.#name, which git never reads). A dir, a socket (git's fsmonitor keeps one there
    on macOS) and a char device (a sandbox mount over a missing protected path; only root can
    make one) pass. LR9: in the objects/ of the common dir or of a submodule's git dir, anything
    but a regular file or a dir (_store_walk)."""
    found = []
    _type_walk_in(root, [], found)
    return found


def _type_skipped(parts: list[str]) -> bool:
    return (len(parts) == 1 and parts[0] in TYPE_SKIP) or tuple(parts) in TYPE_JUDGED


def _module_git_dir(dir_fd: int, parts: list[str], base: int) -> bool:
    """dir_fd is a submodule's git dir: its path below the git dir that holds it (parts[:base]:
    the common dir, or a submodule's git dir) starts with modules/, and it holds a regular HEAD.
    A HEAD planted under refs/ or logs/ counts for nothing."""
    if len(parts) < base + 2 or parts[base] != "modules":
        return False
    st = _lstat(dir_fd, "HEAD")
    return st is not None and stat.S_ISREG(st.st_mode)


def _type_walk_in(dir_fd: int, parts: list[str], found: list[str],
                  in_hooks: bool = False, base: int = 0) -> None:
    if len(parts) > 32:
        raise OSError(errno.ELOOP, f"{'/'.join(parts)} is nested too deep")
    module = _module_git_dir(dir_fd, parts, base)
    if module or (len(parts) == 2 and parts[0] == "worktrees"):
        base = len(parts)  # below here, modules/ is this git dir's (a worktree keeps its own)
    git_dir = not parts or module
    for n in sorted(os.listdir(dir_fd)):
        here, path = parts + [n], "/".join(parts + [n])
        if _type_skipped(here):
            continue
        st = _lstat(dir_fd, n)
        if st is None:
            continue
        if git_dir and n == "objects" and stat.S_ISDIR(st.st_mode):
            _walk_sub(dir_fd, n, here, found, lambda sub: _store_walk(sub, here, found, here))
        elif stat.S_ISFIFO(st.st_mode):
            found.append(f"{path} is a fifo, which git never makes")
        elif stat.S_ISLNK(st.st_mode):
            if not (_link_judged(here) or in_hooks or n.startswith(".#")):
                found.append(f"{path} is a symlink: git, run outside the sandbox, reads "
                             "through it")
        elif stat.S_ISDIR(st.st_mode):
            _walk_sub(dir_fd, n, here, found,
                      lambda sub: _type_walk_in(sub, here, found, git_dir and n == "hooks", base))


def _walk_sub(dir_fd: int, name: str, parts: list[str], found: list[str], walk) -> None:
    """walk(fd) over the dir name under dir_fd, opened without following; a dir that can't be
    opened or walked is a finding, one removed since the listing is none."""
    path = "/".join(parts)
    try:
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    except FileNotFoundError:
        return
    except OSError as e:
        found.append(f"{path} can't be checked ({e.strerror or e}): counted as tampered")
        return
    try:
        walk(sub)
    except OSError as e:
        found.append(f"{path} can't be checked ({e.strerror or e}): counted as tampered")
    finally:
        os.close(sub)


def _store_walk(dir_fd: int, parts: list[str], found: list[str], store: list[str]) -> None:
    """LR9: each entry at or below a git dir's objects/ (store) that is neither a regular file
    nor a dir, which git never puts there. git, run sandbox-off, opens a loose object or a pack
    wherever a fetch or an update-ref needs it: a fifo there stalls it (and a fifo at the path
    of an object a fetch will bring stays, so every later run stalls too), and a symlink makes
    it read the object from elsewhere. A submodule store's info/alternates that is not blank is
    one too, as the common dir's is (_nonblank, which judges that one)."""
    if len(parts) > 32:
        raise OSError(errno.ELOOP, f"{'/'.join(parts)} is nested too deep")
    for n in sorted(os.listdir(dir_fd)):
        here = parts + [n]
        st = _lstat(dir_fd, n)
        if st is None:
            continue
        path = "/".join(here)
        if here == store + ["info", "alternates"]:
            if store == ["objects"]:
                continue  # the common dir's: _nonblank judges it, whatever its type
            if stat.S_ISREG(st.st_mode):
                if (read_nofollow(dir_fd, n) or b"").strip():
                    found.append(f"{path} is not empty: {NONBLANK['objects/info/alternates']}")
                continue
        if stat.S_ISREG(st.st_mode):
            continue
        if stat.S_ISDIR(st.st_mode):
            _walk_sub(dir_fd, n, here, found, lambda sub: _store_walk(sub, here, found, store))
        elif stat.S_ISFIFO(st.st_mode):
            found.append(f"{path} is a fifo in git's object store: git, run outside the "
                         "sandbox, stalls reading it")
        elif stat.S_ISLNK(st.st_mode):
            found.append(f"{path} is a symlink in git's object store: git, run outside the "
                         "sandbox, reads an object through it")
        else:
            found.append(f"{path} is neither a file nor a dir, which git never puts in its "
                         "object store")


def _link_judged(parts: list[str]) -> bool:
    """A symlink at parts is another check's finding already: at the top (_top_links), under
    refs/ or logs/, directly under worktrees/ or under an entry's logs/ (LR3, LR4, LR6)."""
    return (len(parts) == 1 or parts[0] in ("refs", "logs")
            or (parts[0] == "worktrees" and (len(parts) == 2 or parts[2] == "logs")))


def _replace_refs(root: int, rel: str) -> list[str]:
    if (at := _parent(root, rel)) is None:
        return []
    fd, name = at
    found = []
    try:
        _replace_walk(fd, name, rel, found)
    finally:
        os.close(fd)
    return found


def _replace_walk(dir_fd: int, name: str, path: str, found: list[str], depth: int = 0) -> None:
    """Each entry under refs/replace/ but an empty dir is a finding."""
    st = _lstat(dir_fd, name)
    if st is None:
        return
    if stat.S_ISLNK(st.st_mode):
        found.append(f"{path} is a symlink")
    elif not stat.S_ISDIR(st.st_mode):
        found.append(f"{path} exists: a replace ref makes git serve another object in place of "
                     "the one it names")
    elif depth > 32:
        raise OSError(errno.ELOOP, f"{path} is nested too deep")
    else:
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try:
            for n in sorted(os.listdir(sub)):
                _replace_walk(sub, n, f"{path}/{n}", found, depth + 1)
        finally:
            os.close(sub)


def _worktree_links(root: int, rel: str) -> list[str]:
    """LR3: each entry under worktrees/ that is a symlink (a real one is always a dir), and the
    links under each entry's logs/ (_link_walk). `git worktree prune`, which `gc --auto` runs,
    deletes the contents of what such a link points at."""
    if (at := _parent(root, rel)) is None:
        return []
    fd, name = at
    try:
        st = _lstat(fd, name)
        if st is None:
            return []
        if not stat.S_ISDIR(st.st_mode):
            kind = "a symlink" if stat.S_ISLNK(st.st_mode) else "not a dir"
            return [f"{rel} is {kind}: git worktree prune would delete through it"]
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
    finally:
        os.close(fd)
    found = []
    try:
        for n in sorted(os.listdir(sub)):
            st = _lstat(sub, n)
            if st is not None and stat.S_ISLNK(st.st_mode):
                found.append(f"{rel}/{n} is a symlink: an entry there is always a dir, and git "
                             "worktree prune deletes through a link")
            elif st is not None and stat.S_ISDIR(st.st_mode):
                try:
                    entry = os.open(n, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=sub)
                except FileNotFoundError:
                    continue  # removed since the listing: `lane done` or a prune
                try:
                    _link_walk(entry, "logs", f"{rel}/{n}/logs", found)
                finally:
                    os.close(entry)
    finally:
        os.close(sub)
    return found


def _log_links(root: int, rel: str) -> list[str]:
    """LR4: each symlink anywhere under logs/, through which git, run sandbox-off, would append
    a reflog line to whatever it points at."""
    if (at := _parent(root, rel)) is None:
        return []
    fd, name = at
    found = []
    try:
        _link_walk(fd, name, rel, found)
    finally:
        os.close(fd)
    return found


def _ref_links(root: int, rel: str) -> list[str]:
    """LR6: each symlink anywhere under refs/, through which update-ref or a fetch, run
    sandbox-off, would create or rewrite a ref file in whatever dir it points at (refs/replace/
    has its own check, which flags every entry)."""
    if (at := _parent(root, rel)) is None:
        return []
    fd, name = at
    found = []
    try:
        _link_walk(fd, name, rel, found, why="a ref write outside the sandbox would follow it")
    finally:
        os.close(fd)
    return found


REFLOG_WHY = "a reflog write outside the sandbox would follow it"


def _link_walk(dir_fd: int, name: str, path: str, found: list[str], depth: int = 0,
               why: str = REFLOG_WHY) -> None:
    """Each symlink at or below name is a finding (why says what follows it); a dir that can't
    be listed is one too."""
    try:
        st = _lstat(dir_fd, name)
        if st is None:
            return
        if stat.S_ISLNK(st.st_mode):
            found.append(f"{path} is a symlink: {why}")
            return
        if not stat.S_ISDIR(st.st_mode):
            return
        if depth > 32:
            raise OSError(errno.ELOOP, "nested too deep")
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    except OSError as e:
        found.append(f"{path} can't be checked ({e.strerror or e}): counted as tampered")
        return
    try:
        for n in sorted(os.listdir(sub)):
            _link_walk(sub, n, f"{path}/{n}", found, depth + 1, why)
    finally:
        os.close(sub)


def _packed_replace(root: int, rel: str) -> list[str]:
    data = read_nofollow(root, rel)
    return [f"{rel} line {n} names a replace ref: {line.decode(errors='replace')[:120]}"
            for n, line in enumerate((data or b"").splitlines(), 1) if b"refs/replace/" in line]


NONBLANK = {"objects/info/alternates": "git also reads objects from the stores it names",
            "info/attributes": "git converts the files it checks out by its rules"}


def _nonblank(root: int, rel: str) -> list[str]:
    data = read_nofollow(root, rel)
    return [f"{rel} is not empty: {NONBLANK[rel]}"] if data and data.strip() else []


def _exists(root: int, rel: str) -> list[str]:
    if (at := _parent(root, rel)) is None:
        return []
    fd, name = at
    try:
        st = _lstat(fd, name)
    finally:
        os.close(fd)
    if st is None:
        return []
    what = {"info/grafts": "git rewrites the parents of the commits it names",
            "shallow": "git treats the commits it names as having no parents",
            "commondir": "git takes the common dir from the path it names, so what git calls "
                         "the common dir may be another dir than this one"}[rel]
    return [f"{rel} exists{' (a symlink)' if stat.S_ISLNK(st.st_mode) else ''}: {what}"]


def copy_fd(src: int, out: int) -> None:
    os.lseek(src, 0, os.SEEK_SET)
    while chunk := os.read(src, 1 << 20):
        view = memoryview(chunk)
        while view:
            view = view[os.write(out, view):]


def copy_record(src: int, dest: int) -> None:
    """Copy the record dir open at fd src (a lane's .lane/, or its mirror) into the empty dir
    open at fd dest, by fd at every level. Both sides run sandbox-off and a lane's sandbox can
    write both (its record, and <common>/lanes): each name is opened under its parent's fd with
    O_NOFOLLOW and checked by fstat, so a file or dir swapped for a symlink mid-copy is copied
    as the link it became, never read through (a read-denied key landing where the sandbox can
    read it) or written through (a file outside the sandbox). Links stay links, dangling or
    not; regular files keep their mode and times; anything else (a FIFO, a socket) is left."""
    for name in sorted(os.listdir(src)):
        _copy_entry(src, dest, name)


def _copy_entry(src: int, dest: int, name: str, to: str | None = None) -> None:
    """copy_record's one entry, src's name into dest as to (name when None)."""
    to = to or name
    try:
        mode = os.stat(name, dir_fd=src, follow_symlinks=False).st_mode
    except FileNotFoundError:  # gone since the listing: nothing to copy
        return
    if stat.S_ISDIR(mode) or stat.S_ISREG(mode):
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a FIFO swapped in never blocks
        try:
            fd = os.open(name, flags | (os.O_DIRECTORY if stat.S_ISDIR(mode) else 0), dir_fd=src)
        except OSError as e:  # swapped for a link since the stat: copied as one, below
            if e.errno == errno.ENOENT:
                return
            if e.errno not in (errno.ELOOP, errno.ENOTDIR):
                raise
        else:  # fstat, not the stat: a swap between the two copies what the fd holds
            try:
                st = os.fstat(fd)
                if stat.S_ISDIR(st.st_mode):
                    os.mkdir(to, dir_fd=dest)
                    sub = os.open(to, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dest)
                    try:
                        copy_record(fd, sub)
                    finally:
                        os.close(sub)
                elif stat.S_ISREG(st.st_mode):
                    out = os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                  0o600, dir_fd=dest)
                    try:
                        copy_fd(fd, out)
                        os.fchmod(out, stat.S_IMODE(st.st_mode))
                        os.utime(out, ns=(st.st_atime_ns, st.st_mtime_ns))
                    finally:
                        os.close(out)
            finally:
                os.close(fd)
            return
    try:  # a link from the start, or one swapped in since the stat
        target = os.readlink(name, dir_fd=src)
    except OSError as e:
        if e.errno in (errno.EINVAL, errno.ENOENT):  # not a link (a FIFO, a socket), or gone
            return
        raise
    os.symlink(target, to, dir_fd=dest)


class _CutOff(Exception):
    """sync_record's deadline passed."""


def sync_record(src: int, dest: int, temps: int, deadline: float) -> tuple[bool, list[str]]:
    """Make the dir open at fd dest (a lane's mirror) match the record dir open at fd src, copying
    only what differs: a file whose size, mtime or mode does, a link whose target does. Returns
    (finished, skipped): finished is False when deadline (time.monotonic) cut it off, and the
    next call goes on from there; skipped names each entry that failed, and why.

    In each dir, what the source no longer has goes first: where names ignore case, a file's old
    name is the new copy's entry too. Then STATUS.md, which a reader needs most, the other files,
    and the subdirs. A cut-off call still gets one entry done besides STATUS.md, which changes most turns,
    so repeated calls finish. A file is copied into the dir open at fd temps (empty, on dest's
    filesystem) and renamed into place: dest holds the old copy or the new one, never half of one.
    A killed call leaves its half in temps, for the caller to clear.

    As in copy_record, a lane's sandbox can write both sides: names are opened under their
    parent's fd with O_NOFOLLOW, and a link planted in dest is replaced, never followed.

    limit: one entry is never cut off, so a single file too big for the caller's time still
    overruns it. An edit that keeps a file's size, mtime and mode is missed. Repeated
    calls finish only if the source lets them: entries that change before every call and take
    until deadline to compare and copy hold up the ones sorted after them. A source being deleted
    during the call reads as deletions."""
    skipped: list[str] = []
    acted = False
    full = math.inf  # the smallest file the disk had no room for

    def act(rel: str, name: str, do, size: int = 0) -> None:
        """do(), unless the deadline passed and an entry is done. Only success counts: an entry
        that fails every time must not use up the one each call is sure of. A file no smaller
        than one that filled the disk isn't tried: each try would fill it again."""
        nonlocal acted, full
        first = rel + name == "STATUS.md"
        if acted and not first and time.monotonic() >= deadline:
            raise _CutOff
        if size >= full:
            skipped.append(f"{rel}{name}: no space for it")
            return
        try:
            do()
        except (OSError, RecursionError) as e:  # Recursion: a dir nested past Python's limit
            skipped.append(f"{rel}{name}: {e}")
            if getattr(e, "errno", None) in (errno.ENOSPC, errno.EDQUOT):
                full = min(full, size or math.inf)
        else:
            acted = acted or not first

    def walk(src: int, dest: int, rel: str) -> None:
        want, have = _entries(src), _entries(dest)
        kept = {n: st for n, st in want.items()
                if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)}
        dirs = {n for n, st in want.items() if stat.S_ISDIR(st.st_mode)}
        for name in sorted(have):
            if name not in kept and not (name in dirs and stat.S_ISDIR(have[name].st_mode)):
                act(rel, name, lambda: remove_at(dest, name))
        for name in sorted(kept, key=lambda n: (n != "STATUS.md", n)):
            if name not in have or not _same(src, dest, name, kept[name], have[name]):
                act(rel, name, lambda: _replace(src, dest, temps, name), kept[name].st_size)
        for name in sorted(dirs):
            try:
                _in_both(src, dest, name, lambda a, b: walk(a, b, f"{rel}{name}/"))
            except (OSError, RecursionError) as e:
                skipped.append(f"{rel}{name}: {e}")

    try:
        walk(src, dest, "")
    except _CutOff:
        return False, skipped
    return True, skipped


def _entries(fd: int) -> dict[str, os.stat_result]:
    """name -> lstat of what is in the dir open at fd, less what went since the listing."""
    out = {}
    with os.scandir(fd) as entries:
        for e in entries:
            with contextlib.suppress(FileNotFoundError):
                out[e.name] = e.stat(follow_symlinks=False)
    return out


def _same(src: int, dest: int, name: str, a: os.stat_result, b: os.stat_result) -> bool:
    if stat.S_ISLNK(a.st_mode) and stat.S_ISLNK(b.st_mode):
        try:
            return os.readlink(name, dir_fd=src) == os.readlink(name, dir_fd=dest)
        except OSError:  # no longer a link, or gone: the copy finds out which
            return False
    return (a.st_mode, a.st_size, a.st_mtime_ns) == (b.st_mode, b.st_size, b.st_mtime_ns)


def remove_at(dir_fd: int, name: str) -> None:
    """Remove name, a dir with all under it; a link goes itself, never its target."""
    if real_dir_at(dir_fd, name):
        shutil.rmtree(name, dir_fd=dir_fd)
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=dir_fd)


def _replace(src: int, dest: int, temps: int, name: str) -> None:
    """Copy src's file or link name into temps, then rename it into place in dest."""
    try:
        _copy_entry(src, temps, name, "entry")
        if real_dir_at(dest, name):
            shutil.rmtree(name, dir_fd=dest)
        with contextlib.suppress(FileNotFoundError):  # nothing copied: gone from src by now
            os.replace("entry", name, src_dir_fd=temps, dst_dir_fd=dest)
    except BaseException:
        with contextlib.suppress(OSError):
            remove_at(temps, "entry")
        raise


def _in_both(src: int, dest: int, name: str, then) -> None:
    """then(fd, fd) for the dir name in src and in dest, made there when missing."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        a = os.open(name, flags, dir_fd=src)
    except FileNotFoundError:  # gone since the listing
        return
    try:
        with contextlib.suppress(FileExistsError):
            os.mkdir(name, dir_fd=dest)
        b = os.open(name, flags, dir_fd=dest)
        try:
            then(a, b)
        finally:
            os.close(b)
    finally:
        os.close(a)


def write_at(dir_fd: int, name: str, text: str) -> None:
    """write_text by fd: a fresh temp under dir_fd (O_EXCL, O_NOFOLLOW), fsynced, then renamed
    over name, so neither a link planted at name nor one swapped in for dir_fd's path is
    written through."""
    tmp = f".tmp-{os.getpid()}-{time.monotonic_ns()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                 dir_fd=dir_fd)  # 0600, as write_json's mkstemp
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp, dir_fd=dir_fd)
        raise


def record_digest(src: int) -> str:
    """A digest of every name under the record dir open at fd src with what sync_record compares
    (type, size, mtime, mode), by lstat: a link's own change counts, never its target's. Two equal
    digests mean nothing to copy. The newest mtime can't say that: one file dated ahead hides
    every later change. What can't be read counts as that, so it never stops the walk. Each dir is
    opened from src with O_NOFOLLOW (open_dir): one swapped for a link is never entered."""
    digest = hashlib.sha256()
    todo = [""]
    while todo:
        rel = todo.pop()
        try:
            fd = open_dir(src, rel)
            try:
                found = _entries(fd)
            finally:
                os.close(fd)
        except OSError as e:
            digest.update(f"{rel!r} {e.errno}\n".encode())
            continue
        for name, st in sorted(found.items()):
            if stat.S_ISDIR(st.st_mode):
                todo.append(f"{rel}{name}/")
                digest.update(f"{rel + name!r}/\n".encode())
            else:
                digest.update(f"{rel + name!r} {st.st_mode} {st.st_size} {st.st_mtime_ns}\n"
                              .encode())
    return digest.hexdigest()


def mirror_dir(repo: "Repo",
    lane_id: str,
    *,
    restore: bool,
) -> str | None:
    """lanes/<id>/mirror, the copy of a lane's .lane/ that outlives its worktree, or None. Hooks
    before 2026-12-23 swapped a whole new copy in, and one killed between its two renames left only
    mirror.old, the only copy, so no reader may miss it. restore=True puts it back as mirror,
    and only a caller holding the lanes lock (the hook,
    `done`) may ask, or it races another's rename; lock-free readers get mirror.old in place."""
    dest = os.path.join(repo.lane_dir(lane_id), "mirror")
    old = dest + ".old"

    def real_dir(p):  # a planted link here would have `done` archive whatever it points at
        return os.path.isdir(p) and not os.path.islink(p)

    if not restore:
        return dest if real_dir(dest) else old if real_dir(old) else None
    try:  # the rename goes by name under lanes/<id>, which a lane may have swapped for a link
        fd = common_fd(repo, f"{LANES}/{lane_id}")
    except OSError:
        return None
    try:
        if real_dir_at(fd, "mirror"):
            return dest
        if not real_dir_at(fd, "mirror.old"):
            return None
        remove_at(fd, "mirror")  # a link or a file planted there would fail the rename
        os.rename("mirror.old", "mirror", src_dir_fd=fd, dst_dir_fd=fd)
        return dest
    finally:
        os.close(fd)


def write_json(path: str, data) -> None:
    """Atomic write: a temp file in the same dir, fsynced, then renamed over path."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def write_text(path: str, text: str) -> None:
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


class LockTimeout(Exception):
    pass


@contextlib.contextmanager
def lock(repo: Repo, timeout: float | None = None):
    """flock on <common-dir>/lanes/.lock: every write to lanes data happens under it. timeout None
    blocks; a number raises LockTimeout after that many seconds (hooks use one)."""
    repo.check_lanes_dir()
    # By name under lanes/ opened with O_NOFOLLOW: a .lock planted as a link would have O_CREAT
    # make a file wherever it points.
    lanes = common_fd(repo, LANES, create=True)
    try:  # O_NONBLOCK: a FIFO planted there refuses (ENXIO) instead of hanging every command
        fd = regular_fd(create_at(".lock", os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW
                                  | os.O_NONBLOCK, 0o644, lanes), "lanes/.lock")
    except OSError as e:
        if e.errno != errno.ENXIO:
            raise
        raise OSError(errno.EINVAL, "lanes/.lock is not a regular file") from None
    finally:
        os.close(lanes)
    with os.fdopen(fd, "a") as f:
        if timeout is None:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise LockTimeout(repo.lanes_dir)
                    time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def update_lane(repo: Repo, lane_id: str, change) -> dict:
    """Read lane.json (checked: read_record), apply change(lane) in place, stamp updated, write
    it back. Call under lock."""
    lane = read_record(repo, lane_id)
    change(lane)
    lane["updated"] = now_iso()
    write_lane_json(repo, lane_id, lane)
    return lane


def write_lane_json(repo: Repo, lane_id: str, lane: dict) -> None:
    """lanes/<id>/lane.json, written by name under lanes/<id> opened from the main checkout with
    O_NOFOLLOW (common_fd): sandboxed Bash can swap lanes/<id> for a link between the read and
    the write, and a write by path would land a lane.json, whose path field the lane chose,
    wherever it points (another repo's lanes dir, say). A new lane's folder is made under a `_`
    name, which every reader skips, and renamed once it holds the record, so no failure leaves
    one without."""
    text = json.dumps(lane, indent=2) + "\n"
    lanes = common_fd(repo, LANES, create=True)
    try:
        if os.path.lexists(repo.lane_dir(lane_id)):
            fd = open_dir(lanes, lane_id)
            try:
                write_at(fd, "lane.json", text)
            finally:
                os.close(fd)
            return
        made = f"_new-{lane_id}-{os.getpid()}"
        try:
            fd = open_dir(lanes, made, create=True)
            try:
                write_at(fd, "lane.json", text)
            finally:
                os.close(fd)
            os.rename(made, lane_id, src_dir_fd=lanes, dst_dir_fd=lanes)
        except BaseException:
            shutil.rmtree(made, dir_fd=lanes, ignore_errors=True)
            raise
    finally:
        os.close(lanes)


def valid_id(lane_id: str) -> bool:
    """A lane id is a slug: no path separator, no '..', no leading '_' (that is _closed)."""
    return (isinstance(lane_id, str) and bool(ID_RE.fullmatch(lane_id)) and ".." not in lane_id
            and lane_id != "main")


def valid_branch(name) -> bool:
    """A branch name safe to hand git as an argument: it starts with a letter or digit, never
    '-' (git would read `--output=<file>` as an option and overwrite that file), from a plain
    charset, with none of the forms git refuses."""
    return (isinstance(name, str) and bool(BRANCH_RE.fullmatch(name)) and ".." not in name
            and "//" not in name and "/." not in name and not name.endswith((".lock", "/", ".")))


# What `claude --model` and `--effort` take (Claude Code 2.1.301's --help). `lane init` and
# `lane open` check a model against the aliases strictly: a typo reaches a detached window, where
# claude stays up and shows an API error nobody watches (docs/lanes.md, "Model and effort").
MODEL_ALIASES = ("default", "opus", "sonnet", "haiku", "fable", "opusplan")
# The aliases with a 1M form: default[1m] fails at its first request, and /model says haiku and
# opusplan have none (probed 2026-10-15).
ONE_M = ("opus", "sonnet", "fable")
# The model families (the id's second part, claude-<family>-...) each alias can run as; default
# is the account's own and can run as any.
FAMILIES = {"opus": ("opus",), "sonnet": ("sonnet",), "haiku": ("haiku",), "fable": ("fable",),
            "opusplan": ("opus", "sonnet")}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MODEL_ID = re.compile(r"claude-[a-z0-9]+(?:[.-][a-z0-9]+)*")  # a full name, as transcripts carry it
MODEL_ALIAS = re.compile(rf"(?:{'|'.join(ONE_M)})(?:\[1m\])?|default|haiku|opusplan")
MODEL_NAME = re.compile(rf"{MODEL_ALIAS.pattern}|{MODEL_ID.pattern}(?:\[1m\])?")
MODEL_SHAPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,99}")  # never a flag, no shell syntax


def model_problem(name) -> str | None:
    """Why name can't be a `lane init` or `lane open` model, or None."""
    if isinstance(name, str) and MODEL_NAME.fullmatch(name):
        return None
    return (f"{name!r} is not a model: give an alias ({', '.join(MODEL_ALIASES)}; "
            f"{', '.join(ONE_M)} also take [1m]) or a full name like claude-sonnet-5-5 or "
            "claude-sonnet-5-5[1m]")


def could_run(name: str, ran: str) -> bool:
    """Whether a session given --model name could have run as ran, a resolved id (MODEL_ID): a
    full name as itself or its dated id (claude-haiku-4-5 runs as claude-haiku-4-5-20251001), an
    alias as an id of its family (FAMILIES). A name of another shape (a Bedrock or Vertex id)
    can't be judged, so it is never contradicted."""
    base = name.removesuffix("[1m]")
    if MODEL_ID.fullmatch(base):
        return bool(re.fullmatch(re.escape(base) + r"(?:-\d{8})?", ran))
    if base == "default" or base not in FAMILIES:
        return True
    return ran.split("-")[1] in FAMILIES[base]


def effort_problem(level) -> str | None:
    """Why level can't be an effort, or None."""
    if level in EFFORTS:
        return None
    return f"{level!r} is not an effort: give one of {', '.join(EFFORTS)}"


def safe_model(name) -> bool:
    """Whether a --model value the old claude launched with can go on to the next one: it already
    ran, so only its shape is checked (it can't read as a flag or carry shell syntax)."""
    return isinstance(name, str) and bool(MODEL_SHAPE.fullmatch(name))


def pick_ok(flag: str, value) -> bool:
    """Whether value can go on to a claude as flag's (PICK_FLAGS): a safe_model for --model, one
    of EFFORTS for --effort."""
    if flag == "--model":
        return safe_model(value)
    return flag == "--effort" and value in EFFORTS


def stored_pick(entry: dict) -> dict[str, str]:
    """The launch flags an open-sessions or saved entry records (its `model` and `effort`, which
    hooks/session-registry.sh reads from the session's claude), as carried_pick takes them. Each
    is kept only in its shape (pick_ok), so a bad field costs its own flag and nothing else."""
    pick = {"--" + k: entry.get(k) for k in ("model", "effort")}
    return {flag: value for flag, value in pick.items() if pick_ok(flag, value)}


# The launch flags a plain pass carries to the respawned claude, and a tab restore or the shelf's
# Open to the resumed one (carried_pick), and the slash commands that change each mid-session:
# /model can move the effort too (each model keeps its own), and both save their pick as the
# default for new sessions, though the ANTHROPIC_MODEL pin overrides /model's.
PICK_FLAGS = ("--model", "--effort")
CHANGED_BY = {"/model": ("--model", "--effort"), "/effort": ("--effort",)}
COMMAND = re.compile(r"\s*<command-name>(/model|/effort)</command-name>")
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)


def pick_flags(argv: list[str] | None) -> dict[str, str]:
    """The session claude's own --model and --effort values, from its argv (`--model X` or
    `--model=X`); the last of each wins, as Claude Code's parser takes it. The scan goes past
    `--`: Claude Code's parser can take it as an option's value and still read a later flag."""
    found, args, i = {}, (argv or [])[1:], 0
    while i < len(args):
        name, eq, value = args[i].partition("=")
        i += 1
        if name not in PICK_FLAGS:
            continue
        if not eq:
            if i == len(args):
                break
            value, i = args[i], i + 1
        found[name] = value
    return found


def main_chain(line: bytes, kind: str) -> dict | None:
    """The transcript line as an entry of type kind on the main chain (not a subagent's) with a
    message object, or None."""
    try:
        entry = json.loads(line)
    except (ValueError, RecursionError):   # json recurses on nesting
        return None
    if (not isinstance(entry, dict) or entry.get("type") != kind or entry.get("isSidechain")
            or not isinstance(entry.get("message"), dict)):
        return None
    return entry


def command_run(line: bytes) -> tuple[str, str] | None:
    """The /model or /effort a transcript line runs, and its argument: the main-chain user entry
    Claude Code writes for the command (no origin, not meta), its text opening with the tag. Only
    an accepted command gets one: a refused `/model x` leaves no entry (probed 2026-10-15). A tool
    result quoting the tag, a prompt typed or sent by an agent (each has an origin) and a
    subagent's entry run nothing."""
    if b"<command-name>/" not in line:
        return None
    entry = main_chain(line, "user")
    if not entry or "origin" in entry or entry.get("isMeta"):
        return None
    text = entry["message"].get("content")
    if not isinstance(text, str) or not (m := COMMAND.match(text)):
        return None
    args = COMMAND_ARGS.search(text)
    return m.group(1), args.group(1).strip() if args else ""


def ran(line: bytes) -> dict[str, str | None] | None:
    """What a main-chain assistant entry ran with ({--model: id, --effort: level}, a value None
    when it can't be passed on), or None for any other line. A `<synthetic>` entry (an API error,
    an interrupt) ran no model, so it is None too."""
    entry = main_chain(line, "assistant") if b'"assistant"' in line else None
    if not entry or entry["message"].get("model") == "<synthetic>":
        return None
    model, effort = entry["message"].get("model"), entry.get("effort")
    return {"--model": model if isinstance(model, str) and MODEL_ID.fullmatch(model)
            else None, "--effort": effort if effort in EFFORTS else None}


def picks_since(path: str | None, need_last: bool = True) -> tuple[dict, dict, str | None] | None:
    """What the transcript says of the session's model and effort, as (since, last, chosen):
    since maps each pick flag a /model or /effort changed to what the last main-chain assistant
    entry after its last such command ran with (None: no usable entry since); last is what the
    transcript's last such entry ran with ({}: none); chosen is the last /model's argument (""
    for a pick from its menu; None: no /model). None when the transcript can't be read.
    need_last False skips parsing the replies before the first command, so last is then only
    what ran since it: a session with no launch --model has no use for it."""
    since, last, chosen = {}, {}, None
    try:
        with open(path, "rb") as f:
            for line in f:
                if run := command_run(line):
                    name, args = run
                    since.update(dict.fromkeys(CHANGED_BY[name]))
                    if name == "/model":
                        chosen = args
                elif (since or need_last) and (values := ran(line)):
                    last = values
                    since.update({flag: values[flag] for flag in since})
    except (OSError, TypeError, ValueError):
        return None
    return since, last, chosen


def carried_pick(launched: dict[str, str], transcript: str | None) -> list[str]:
    """The --model and --effort a plain pass gives the respawned claude, or a tab restore or the
    shelf's Open the resumed one (docs/lanes.md, "Model and effort"), for each flag the session
    launched with (launched, as pick_flags reads them), and the model after a /model even with no
    launch --model: a fresh claude takes the ANTHROPIC_MODEL pin, not the default a /model saved.
    - after a /model (for the effort, a /model or /effort) in the transcript, what the last entry
      since ran with. For the model, the /model's own argument when it is a name model_problem
      accepts and could have run as that entry's id (an id loses what an alias or a 1M form
      means), or when no usable entry followed; a pick from the menu has none, so it carries the
      id, or nothing. An effort with no usable entry since carries nothing: the default the
      command saved applies;
    - with no such command, the launch value, except a model the transcript's last entry can't
      have run as (could_run): a change the transcript can't show, such as one before a /clear,
      which starts a new transcript in the same process. Then the id that ran. An effort has no
      such check: it moves without a command (a level per model, a one-turn bump).
    A pass reads the transcript at act time, so a /model during the passing turn counts. None
    (no transcript yet) carries the launch flags."""
    since, last, chosen = picks_since(transcript, "--model" in launched) or ({}, {}, None)
    out = []
    for flag in PICK_FLAGS:
        if flag not in launched and not (flag == "--model" and flag in since):
            continue  # an effort it didn't launch with: the saved default applies
        value = launched.get(flag)
        if flag in since:
            value = since[flag]
            if (flag == "--model" and not model_problem(chosen)
                    and (not value or could_run(chosen, value))):
                value = chosen
        elif flag == "--model" and last.get(flag) and not could_run(value, last[flag]):
            value = last[flag]
        if value:
            out += [flag, value]
    return out


class Untrusted(ValueError):
    """A lanes file that sandboxed Bash could have planted, refused before sandbox-off code acts
    on it."""


def record_problem(lane, lane_id: str, main: str) -> str | None:
    """Why a lane.json can't be trusted, or None. Sandboxed Bash can write every lane.json (the
    sandboxed `claim` and `note` do), and sandbox-off code (the hooks, `ls`, `open`, `done`,
    `new`, `adopt`, `addr`) acts on its fields: the id becomes a path, the branch a git argument, the
    path a cwd. So each field is checked at load, and a record that fails is never used. main is
    the main checkout: a path that is it, holds it or sits in it names no lane (worktree_problem
    refuses one there), and would make main, or an agent worktree in it, count as that lane."""
    if not isinstance(lane, dict):
        return "not a JSON object"
    if lane.get("id") != lane_id or not valid_id(lane_id):
        return f"its id {lane.get('id')!r} is not its dir name"
    if not valid_branch(lane.get("branch")):
        return f"bad branch {lane.get('branch')!r}"
    path = lane.get("path")
    if (not isinstance(path, str) or "\0" in path or not os.path.isabs(path)
            or os.path.normpath(path) != path):
        return f"bad path {path!r}"
    if inside(path, main) or inside(main, path):
        return f"its path {path} is, holds or sits in the main checkout {main}"
    sha = lane.get("base_sha")
    if sha is not None and not (isinstance(sha, str) and SHA_RE.fullmatch(sha)):
        return f"bad base_sha {sha!r}"
    port = lane.get("port")
    if port is not None and (type(port) is not int or not 0 < port < 65536):
        return f"bad port {port!r}"
    block = lane.get("block")
    if block is not None and (type(block) is not int or block < 1 or port is None
                              or port + block > 65536):
        return f"bad block {block!r} for port {port!r}"
    claims = lane.get("claims", [])
    if not isinstance(claims, list) or not all(isinstance(c, str) and CLAIM_RE.fullmatch(c)
                                               for c in claims):
        return f"bad claims {claims!r}"
    sessions = lane.get("sessions", [])
    if not isinstance(sessions, list) or not all(isinstance(s, dict) for s in sessions):
        return "bad sessions"
    return None


def read_record(repo: "Repo", lane_id: str) -> dict:
    """lanes/<id>/lane.json, checked (record_problem); a linked lanes dir or <id> dir is refused,
    since a write under it would land wherever the link points. FileNotFoundError when absent."""
    repo.check_lanes_dir()
    if not valid_id(lane_id) or os.path.islink(repo.lane_dir(lane_id)):
        raise Untrusted(f"lanes/{lane_id} is not a lane dir")
    # O_NONBLOCK: a FIFO planted there would hang every command that lists lanes
    try:
        fd = os.open(repo.lane_json(lane_id), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        if e.errno == errno.ELOOP:
            raise Untrusted(f"lanes/{lane_id}/lane.json is a symlink")
        raise
    with open(fd) as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Untrusted(f"lanes/{lane_id}/lane.json is not a file")
        try:
            lane = json.load(f)
        except (ValueError, RecursionError):  # json recurses on nesting
            raise Untrusted(f"lanes/{lane_id}/lane.json is not JSON")
    if why := record_problem(lane, lane_id, repo.main):
        raise Untrusted(f"lanes/{lane_id}/lane.json: {why}")
    return lane


PARKED_MAX = 1 << 20  # bytes of a parked flag parked_stamp reads


def parked_stamp(repo: "Repo", lane: dict) -> str | None:
    """When the lane was parked (its flag at Repo.parked_path), or None. A flag that won't read,
    or whose lane, created stamp or path isn't the record's, counts as none: it fails toward
    the lane holding its cap slot, and no later lane of that id inherits an old flag."""
    try:
        rec = json.loads(read_head(repo.parked_path(lane["id"]), PARKED_MAX) or b"null")
    except (ValueError, RecursionError):  # json recurses on nesting
        return None
    if not (isinstance(rec, dict) and rec.get("lane") == lane["id"]
            and rec.get("created") == lane.get("created")
            and rec.get("path") == os.path.realpath(lane["path"])
            and isinstance(rec.get("parked"), str)):
        return None
    return rec["parked"]


def worktree_problem(repo: "Repo", path: str, lanes: list[dict]) -> str | None:
    """Why sandbox-off code must not act in path (a lane's cwd for `open` and the setup, the
    copy's destination, what `done` archives and removes), or None. Sandboxed Bash can write a
    lane.json's path, the main checkout and git's worktree list, so a path must be a real
    worktree of this repo (its .git file points into <common-dir>/worktrees/ and back), outside
    the main checkout and the common dir, and not inside another lane: else a planted dir with
    its own .claude/ config would get a sandbox-off `claude` or setup."""
    real = os.path.realpath(path)
    if real != path:
        return f"{path} is reached through a symlink"
    if inside(real, repo.main) or inside(real, repo.common_dir):
        return f"{path} is inside the main checkout"
    for other in lanes:
        if other["path"] != real and inside(real, other["path"]):
            return f"{path} is inside lane {other['id']}"
    # Both files read with read_head: the admin dir is wherever the .git file says, so either
    # can be a FIFO a plain open would wait on.
    dotgit = os.path.join(real, ".git")
    text = read_head(dotgit, GITDIR_MAX)
    if text is None:
        return f"{dotgit} is not a worktree's .git file"
    gitdir = text.decode(errors="replace").strip().removeprefix("gitdir: ")
    admin = os.path.realpath(os.path.join(real, gitdir)) if "\0" not in gitdir else ""
    back = read_head(os.path.join(admin, "gitdir"), GITDIR_MAX) if admin else None
    if back is None:
        return f"{path} is not a worktree (its admin dir's gitdir file can't be read)"
    back = back.decode(errors="replace").rstrip(" \t\n\r")  # git's strbuf_rtrim; and remove_worktree
    # git 2.48's worktree.useRelativePaths writes it relative to the admin dir
    back = os.path.realpath(os.path.join(admin, back)) if back and "\0" not in back else ""
    if os.path.dirname(admin) != os.path.join(repo.common_dir, "worktrees") or back != dotgit:
        return f"{path} is not a worktree of this repo"
    # git takes the config (core.fsmonitor runs a command on `git status`) from the dir commondir
    # names, and the admin dir is sandbox-writable: it must name this repo's common dir.
    common = read_head(os.path.join(admin, "commondir"), GITDIR_MAX)
    common = common.decode(errors="replace").strip() if common is not None else ""
    if not common or "\0" in common or (
            os.path.realpath(os.path.join(admin, common)) != os.path.realpath(repo.common_dir)):
        return f"{path} is not a worktree of this repo (its commondir names another git dir)"
    return None


GITDIR_MAX = 4096  # bytes read of a .git file or an admin dir's gitdir file


def git_top(path: str) -> str | None:
    """The nearest dir at or above path (real) that holds a .git, where git's own discovery
    stops, or None."""
    top = os.path.realpath(path)
    while not os.path.lexists(os.path.join(top, ".git")):
        if (parent := os.path.dirname(top)) == top:
            return None
        top = parent
    return top


def linked_worktree(repo: "Repo", cwd) -> str | None:
    """The linked worktree of this repo that holds cwd (a cwd from /proc or a session file), by
    the nearest .git at or above it: a regular file naming <common-dir>/worktrees/<x>, whose
    gitdir file names that .git back. Both are read with read_head: bounded, never through a
    link, never waiting on a FIFO. None for the main checkout (its .git is a dir), for another
    repo's checkout, and for anything else."""
    if not (isinstance(cwd, str) and "\0" not in cwd) or (top := git_top(cwd)) is None:
        return None
    dotgit = os.path.join(top, ".git")
    text = (read_head(dotgit, GITDIR_MAX) or b"").decode(errors="replace").strip()
    if not text.startswith("gitdir: ") or "\0" in text:
        return None
    admin = os.path.realpath(os.path.join(top, text[len("gitdir: "):]))
    if os.path.dirname(admin) != os.path.join(repo.common_dir, "worktrees"):
        return None
    back = (read_head(os.path.join(admin, "gitdir"), GITDIR_MAX) or b"").decode(
        errors="replace").strip()
    if not back or "\0" in back or os.path.realpath(os.path.join(admin, back)) != dotgit:
        return None
    return top


def norm_request(req: str) -> str:
    """'42' or '#42' -> '#42'; anything else is kept as given (a tracker key like ABC-7)."""
    req = req.strip()
    return "#" + req if req.isdigit() else req


COMMENT_MARKER = re.compile(r"<!--->|<!-->|<!--|-->")


LEADING_MARKER = re.compile(r"(?:<!--->|<!-->|<!--|-->)\s*")
LEADING_COMMENT = re.compile(r"(?:<!--->|<!-->|<!--.*?-->|<!--|-->)\s*")


def unmarked(line: str, drop: bool = False) -> str:
    """line with its comment markers deleted and the comments' text kept, or with drop, the
    whole comments that start it dropped, text and all (`<!-- c -->Keep open:`), and the other
    markers deleted. Markers that start the line go with the blanks around them, so the text
    behind them starts the line, unindented: a commented flag under a bullet is a flag."""
    rest = line.lstrip()
    if not (m := (LEADING_COMMENT if drop else LEADING_MARKER).match(rest)):
        return line[:len(line) - len(rest)] + COMMENT_MARKER.sub(" ", rest).rstrip()
    while m:
        rest = rest[m.end():]
        m = (LEADING_COMMENT if drop else LEADING_MARKER).match(rest)
    return COMMENT_MARKER.sub(" ", rest).rstrip()


def section(text: str,
    *names: str,
    prefixes: tuple[str, ...] = (),
    raw: bool = False,
) -> str | None:
    """The body of the first `## <heading>` section whose heading equals one of names or starts
    with one of prefixes (case-insensitive), with HTML comments (strip_comments: a marker quoted
    in code is no comment) and template placeholder lines (`- <...>`) removed. None when no such
    heading exists. raw: the lines as written, comments and all (kept_flag reads them), ended
    only by a `## ` heading outside a fence: a `# ` line is likelier a shell comment in a fence
    whose parity a comment or a malformed fence line upset than a section."""
    lines = (text or "").splitlines()
    wanted = {n.lower() for n in names}
    starts = tuple(p.lower() for p in prefixes)
    for i, line in enumerate(lines):
        m = re.match(r"##\s+(.+?)\s*$", line)
        heading = m.group(1).lower() if m else ""
        if not m or not (heading in wanted or (starts and heading.startswith(starts))):
            continue
        body = []
        rest = lines[i + 1:]
        # raw ends late, never early: a fence never closed runs on, which only lengthens it.
        quoted = fenced(rest) if raw else [False] * len(rest)
        for nxt, code in zip(rest, quoted):
            if re.match(r"##\s", nxt) and not code if raw else SECTION_BREAK.match(nxt):
                break
            body.append(nxt)
        cleaned = "\n".join(body) if raw else strip_comments(body)[0]
        # Not in raw: `<!-- Keep open: x -->` would read as a placeholder.
        kept = [ln for ln in cleaned.splitlines()
                if ln.strip() and (raw or not re.fullmatch(r"\s*(?:[-*]\s*)?<[^<>]*>\s*", ln))]
        return "\n".join(kept)
    return None


def next_block(text: str, raw: bool = False) -> str | None:
    """The status file's Next block: the first `## Next...` (or `## Notes for next session`)
    section, as section() cleans it (raw: as written, comments and all)."""
    return section(text, "Notes for next session", prefixes=("next",), raw=raw)


def status_path(repo: Repo, lane: dict | None) -> str:
    """The status file a handoff writes: the lane record in a lane, else the root STATUS.md.
    Built from the toplevel, never lane.json's sandbox-writable `path`: in the session's own lane
    the two name the same file (identity matches them by realpath)."""
    if lane:
        return os.path.join(repo.toplevel, ".lane", "STATUS.md")
    return os.path.join(repo.toplevel, "STATUS.md")


APPROVED, MALFORMED, UNAPPROVED, STALE = "approved", "malformed", "unapproved", "stale"
APPROVAL_OPEN = re.compile(r"\(approved by Hayden", re.IGNORECASE)
APPROVAL_DATE = re.compile(r" (\d{4}-\d{2}-\d{2})\)")
BULLET = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
# `Keep open: <why>`, `- **Keep open:** <why>`: a lane with more PRs to come after a merge.
# Spaces and tabs only: a match never runs past its own line.
KEEP_OPEN = re.compile(r"[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?[*_`]*keep open[*_`]*[ \t]*:",
                       re.IGNORECASE)


def next_items(block: str | None) -> list[str]:
    """The Next block's items: each a non-empty line (a bullet or not) with the wrapped
    continuation lines after it, up to the next bullet at any depth. A nested bullet is a step
    of its own, so it starts an item too. So does an unindented `Keep open:` line, which only
    indented lines continue (section() has dropped the blank lines): it is never folded into
    the step before it, nor a plain-text step after it into it. An indented plain line is a
    wrapped step, whose text may start with a mention of the flag. So the flag is written on
    one line, or as a bullet whose wrap is indented."""
    items: list[list[str]] = []
    kept = False
    for ln in (block or "").splitlines():
        if not ln.strip():
            continue
        if (not items or BULLET.match(ln) or (KEEP_OPEN.match(ln) and not ln[:1].isspace())
                or (kept and not ln[:1].isspace())):
            items.append([ln])
            kept = bool(KEEP_OPEN.match(ln))
        else:
            items[-1].append(ln)
    return ["\n".join(item) for item in items]


def kept_open(block: str | None) -> str | None:
    """The first `Keep open: <why>` item in the Next block, None without one. A lane with more
    PRs to come starts its Next with it, and `lane done` and `handoff-check --closing` refuse
    the lane while it stands. Any item counts, not only the first: a false hit only holds a
    close, while a miss would end a lane that has work left."""
    return next((item for item in next_items(block) if KEEP_OPEN.match(item)), None)


def kept_flag(text: str | None) -> str | None:
    """The status file's `Keep open:` item (kept_open), in its Next block as the tools read it,
    else as written (next_block raw) with each line's comment markers deleted, else with the
    comments that start a line dropped (unmarked): no comment hides the flag. Markdown dialects
    and browsers disagree on what is a comment (`<!--->`, a `--` inside one, one opened in a
    list item ends with the item), so a flag one renderer shows could sit inside what the scan
    takes for a comment, or behind one (`<!-- c -->Keep open:`). A flag commented out on
    purpose still holds: delete it, or close with --abandon. Each read only adds holds."""
    raw = next_block(text or "", raw=True) or ""
    lines = raw.splitlines()
    return (kept_open(next_block(text or ""))
            or kept_open("\n".join(unmarked(ln) for ln in lines))
            or kept_open("\n".join(unmarked(ln, drop=True) for ln in lines)))


def first_item(block: str | None) -> str:
    """The Next block's first step (next_items), "" without one. A `Keep open:` item is a flag
    about the lane, not a step, so the step after it counts."""
    return next((item for item in next_items(block) if not KEEP_OPEN.match(item)), "")


def approval_dates(block: str | None) -> list[datetime.date]:
    """The dates of the first item's approval markers (approval checks they parse first)."""
    first = first_item(block)
    return [datetime.date.fromisoformat(APPROVAL_DATE.match(first, m.end()).group(1))
            for m in APPROVAL_OPEN.finditer(first)]


def approval(block: str | None, since: datetime.date | None = None,
             today: datetime.date | None = None) -> str:
    """Whether a Next block pre-approves its next step, for /pass's resume mode. MALFORMED when
    any `(approved by Hayden` in the block lacks a real ISO date (the handoff skill writes the
    marker only for an approval given in the session, citing its date). Otherwise only a marker
    on the first item (first_item) counts, since an approval covers one step: APPROVED when it
    carries `(approved by Hayden YYYY-MM-DD)` dated within the session, UNAPPROVED when the
    first item has no marker. A first-item marker is STALE when it is dated before `since` (the
    session's start date, local time: the approval came from an earlier session), after `today`
    (no approval comes from the future), or when `since` is None (an unknown start can't confirm
    it). A same-day marker from an earlier session can't be told apart by its date, so it counts.
    A marker on a later item is ignored."""
    for m in APPROVAL_OPEN.finditer(block or ""):
        date = APPROVAL_DATE.match(block, m.end())
        try:
            datetime.date.fromisoformat(date.group(1) if date else "")
        except ValueError:
            return MALFORMED
    dates = approval_dates(block)
    if not dates:
        return UNAPPROVED
    today = today or datetime.date.today()
    return STALE if since is None or min(dates) < since or max(dates) > today else APPROVED


def config_dir() -> str:
    """Claude Code's config dir: $CLAUDE_CONFIG_DIR, else ~/.claude."""
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def sessions_dir() -> str:
    return os.path.join(config_dir(), "sessions")


SANDBOX_INITS = {"apply-seccomp", "bwrap"}


def sandboxed(proc: str = "/proc") -> bool:
    """Whether this process runs in the Bash sandbox, by its pid namespace's pid 1: there it is
    the sandbox's own launcher (cmdline argv0 `apply-seccomp`, measured on Claude Code 2.1.296,
    whose comm can read `3`), outside it is init. CLAUDE_PID can't tell: it is set in both."""
    names = set()
    try:
        with open(os.path.join(proc, "1", "cmdline"), "rb") as f:
            names.add(os.path.basename(f.read().split(b"\0")[0].decode(errors="replace")))
    except OSError:
        pass
    try:
        with open(os.path.join(proc, "1", "comm")) as f:
            names.add(f.read().strip())
    except OSError:
        pass
    return bool(names & SANDBOX_INITS)


def pids_visible(proc: str = "/proc") -> bool:
    """False inside the Bash sandbox: each sandboxed command runs in its own pid namespace, so
    other processes, the sessions in a lane among them, have no /proc entry. SANDBOX_RUNTIME=1,
    set only inside, says so too (as delegation_common.pids_visible reads it), on macOS as on
    Linux (measured there). On macOS, with no /proc, the default proc is True only when
    procmac.self_check() passes (it reads this process and its parent and checks they agree):
    a procmac that won't load, raises or misreads makes every destructive path refuse, as in
    the sandbox."""
    forced = os.environ.get("_LANE_TEST_SANDBOXED")  # tests/lanes only; they may run sandboxed
    if forced in ("0", "1"):
        return forced == "0"
    if os.environ.get("SANDBOX_RUNTIME") == "1":
        return False
    if _mac(proc):
        try:
            return _procmac().self_check() is True
        except Exception:  # CantTell (won't load) or anything else: can't vouch for itself
            return False
    return not sandboxed(proc)


def live_sessions() -> list[dict] | None:
    """Claude Code's per-process session files whose process exists (session_state), stopped or
    not: a stopped session still holds its lane, so `open` and seed_line leave it be. None when
    pids can't be seen, or when a session file won't read (session_scan): with pids in sight
    it lists none named for a pid that is gone, so each it lists may be a live session's."""
    if not pids_visible():
        return None
    files, unread = session_scan()
    if unread:
        return None
    return [s for s in files if session_state(s) is not None]


def inside(path: str, root: str) -> bool:
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def cwd_inside(value, root: str) -> bool:
    """inside() for a cwd read from a file: a string with no NUL (realpath raises on one)."""
    return isinstance(value, str) and "\0" not in value and inside(value, root)


def kernel_cwd_inside(cwd, root: str, resolved: bool = False) -> bool:
    """Whether a cwd the kernel reported (a readlink of /proc/<pid>/cwd) is root or under it
    (root realpath'd here, unless resolved says it already is). The kernel's path is already
    resolved, so it is compared as read, never through realpath: a removed cwd reads `<path>
    (deleted)`, and a lane can plant a symlink at that very name, which realpath would follow
    into any dir. The text is tried as read first (a live dir may be named so), then without
    the suffix, so a removed one counts by the path it had."""
    if not isinstance(cwd, str) or "\0" in cwd or not cwd.startswith("/"):
        return False
    real = root if resolved else os.path.realpath(root)
    under = real.rstrip(os.sep) + os.sep
    return any(c == real or c.startswith(under)
               for c in (cwd, *([cwd.removesuffix(" (deleted)")] if cwd.endswith(" (deleted)")
                                else [])))



# ---- processes ------------------------------------------------------------------------------
# `lane done` decides what to end from kernel facts (/proc) and Claude Code's own files (session
# files, transcripts), which sandboxed Bash can't write; never from lane.json, which it can. Any
# read here may race the process's exit, so an OSError means "gone or unknown", never a crash.

PROC = "/proc"

# macOS has no /proc, so there every reader below asks libproc and sysctl through procmac.py
# (beside this file) for the default proc only: a fake tree a test passes keeps the /proc reader
# on every OS. The one switch is DARWIN; the tests flip it and replace _procmac with a fake.
# What procmac can't tell (it raises Unavailable, an OSError, or won't import) raises CantTell,
# which is no OSError: no handler that reads an OSError as "gone" or "no process" catches it,
# so the command stops there (a refusal), unless a function's docstring names another choice.
# pids_visible() is False on macOS until procmac.self_check() passes, so every destructive path
# refuses there as it does in the sandbox. Linux reads /proc as it always has.
DARWIN = sys.platform == "darwin"
HERE = os.path.dirname(os.path.realpath(__file__))
MAX_PID = 2 ** 31 - 1  # libproc takes a C int; a larger pid names no process
CANT_READ_FILES = "(its open files can't be read)"
_PROCMAC = None


class CantTell(Exception):
    """macOS: procmac can't read the processes, so no answer (gone, absent, none) may be given."""


def _procmac():
    """procmac, loaded on the first call (only on macOS): the module already imported under
    that name (pass-respawn's, or a test's), else procmac.py beside this file by its path, never
    one found elsewhere on sys.path. Raises CantTell when it won't load (a Python too old)."""
    global _PROCMAC
    if _PROCMAC is None:
        if (mod := sys.modules.get("procmac")) is None:
            import importlib.util
            try:
                spec = importlib.util.spec_from_file_location(
                    "procmac", os.path.join(HERE, "procmac.py"))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception as e:
                raise CantTell(f"procmac won't load: {e}") from e
            sys.modules["procmac"] = mod
        _PROCMAC = mod
    return _PROCMAC


def _mac(proc: str) -> bool:
    """Whether a read of proc goes through procmac: on macOS, for the default proc only."""
    return DARWIN and proc == PROC


def _pm(read: str, *args):
    """procmac's `read` called with args. Raises CantTell for its Unavailable."""
    pm = _procmac()
    try:
        return getattr(pm, read)(*args)
    except pm.Unavailable as e:  # an OSError: caught here, before anything reads it as gone
        raise CantTell(str(e)) from e


def _mac_pid(pid) -> int | None:
    """pid as libproc takes it, or None for no pid at all (/proc lists no pid 0 either)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    return pid if 0 < pid <= MAX_PID else None


def _mac_read(read: str, pid):
    """procmac's `read` of pid: None when pid is gone, another user's or no pid. CantTell."""
    p = _mac_pid(pid)
    return None if p is None else _pm(read, p)


def proc_cwd(pid, proc: str = PROC) -> str | None:
    """pid's cwd as the kernel resolved it (a readlink of /proc/<pid>/cwd; procmac.cwd on
    macOS), or None when it can't be read (gone, a zombie, another user's). CantTell on macOS."""
    if _mac(proc):
        return _mac_read("cwd", pid)
    try:
        return os.readlink(os.path.join(proc, str(pid), "cwd"))
    except OSError:
        return None


def proc_cwd_inside(pid, root: str, proc: str = PROC, resolved: bool = False) -> bool:
    """kernel_cwd_inside for pid's cwd; False when it can't be read. CantTell on macOS."""
    cwd = proc_cwd(pid, proc)
    return cwd is not None and kernel_cwd_inside(cwd, root, resolved)
EXITED = ("Z", "X")  # /proc/<pid>/stat states of a process that has exited (zombie, dead)
STOPPED = ("T", "t")  # stopped (Ctrl+Z) and traced: tmux/claude-saved's stopped() reads the same
TRANSCRIPT_HEAD = 64 * 1024  # bytes of a transcript read for its first recorded cwd


class Proc(NamedTuple):
    """One process as a /proc scan saw it. (pid, start) names it: a pid alone may be reused."""
    pid: int
    ppid: int
    start: int  # /proc/<pid>/stat field 22, clock ticks since boot; macOS: epoch microseconds
    state: str  # field 3
    comm: str
    cwd: str | None  # None when unreadable (a zombie has none)
    argv: tuple[str, ...]


def proc_stat(pid: int, proc: str = PROC) -> tuple[str, str, int, int] | None:
    """(comm, state, ppid, start) from /proc/<pid>/stat, or None. The comm sits in parentheses
    and may hold spaces and ')' itself, so the fields are split after the last ')'. On macOS,
    procmac.bsdinfo's: start in integer microseconds since the epoch, state "Z" for a zombie or
    a process in exit(), and the comm of a claude is its version ("2.1.332"), never "claude".
    None there for a gone or another user's pid; CantTell when procmac can't tell."""
    if _mac(proc):
        return _mac_read("bsdinfo", pid)
    try:
        with open(os.path.join(proc, str(pid), "stat"), "rb") as f:
            raw = f.read().decode(errors="replace")
    except OSError:
        return None
    head, sep, rest = raw.rpartition(")")
    fields = rest.split()
    if not sep or "(" not in head or len(fields) < 20:
        return None
    try:
        return head.partition("(")[2], fields[0], int(fields[1]), int(fields[19])
    except ValueError:
        return None


def proc_start(pid: int, proc: str = PROC) -> int | None:
    """pid's start (proc_stat), or None. What lanes records of a live process is this value:
    `lane lock`'s tickets (LANE_LOCKS_HELD), serve records, the lead record's procStart
    (lead_record) and its tmux server's start (proc_tmux). On macOS it is procmac's integer
    microseconds since the epoch (bsdinfo(pid)[3]), the value tmux/tmux-tab-bar's proc_start
    reads there too; a record made under one OS is never read under the other."""
    st = proc_stat(pid, proc)
    return st[3] if st else None


def boot_id(proc: str = PROC) -> str:
    """This boot's id. (pid, start) names a process only within one boot, since pids and clock
    ticks both start over at each. Raises OSError when it can't be read. On macOS, sysctl
    kern.bootsessionuuid (procmac.boot_id), and CantTell, never an OSError, when it can't be
    read: callers that take an OSError for "an earlier boot" (this_boot) would end up calling a
    running serve gone."""
    if _mac(proc):
        return _pm("boot_id")
    with open(os.path.join(proc, "sys", "kernel", "random", "boot_id")) as f:
        return f.read().strip()


def proc_alive(p: Proc, proc: str = PROC) -> bool:
    """Whether p still runs: its pid names the same process (same start) and it hasn't exited."""
    st = proc_stat(p.pid, proc)
    return st is not None and st[3] == p.start and st[1] not in EXITED


def proc_env_sid(pid: int, proc: str = PROC) -> str | None:
    """The CLAUDE_CODE_SESSION_ID that pid was started with, when it is a session id (SID), else
    None. Raises OSError when the environment can't be read (gone, another user's). On macOS
    from procmac.procargs: ProcessLookupError when it reads None (gone, another user's, a
    zombie, or an environment the kernel withholds), CantTell when procmac can't tell."""
    if _mac(proc):
        got = _mac_read("procargs", pid)
        if got is None:
            raise ProcessLookupError(errno.ESRCH, f"the environment of {pid} can't be read")
        sid = got[1].get("CLAUDE_CODE_SESSION_ID")
        return sid if sid is not None and SID.fullmatch(sid) else None
    with open(os.path.join(proc, str(pid), "environ"), "rb") as f:
        raw = f.read()
    for entry in raw.split(b"\0"):
        if entry.startswith(b"CLAUDE_CODE_SESSION_ID="):
            sid = entry.partition(b"=")[2].decode(errors="replace")
            return sid if SID.fullmatch(sid) else None
    return None


def proc_cmdline(pid: int, proc: str = PROC) -> list[str] | None:
    """pid's argv (/proc/<pid>/cmdline, NUL-separated), or None when it can't be read. On macOS
    procmac.procargs's argv (None also when the kernel withholds the environment, since procmac
    reads argv and env as one), and CantTell when procmac can't tell."""
    if _mac(proc):
        got = _mac_read("procargs", pid)
        return list(got[0]) if got else None
    try:
        with open(os.path.join(proc, str(int(pid)), "cmdline"), "rb") as f:
            data = f.read()
    except (OSError, ValueError, TypeError):
        return None
    args = data.split(b"\0")
    if args and args[-1] == b"":
        args.pop()  # the terminating NUL
    return [a.decode("utf-8", "surrogateescape") for a in args]


def scan(proc: str = PROC, full: bool = True) -> dict[int, Proc]:
    """Every process, from one pass over /proc: pid -> Proc. One that exits mid-scan is left out.
    full=False reads only each stat (cwd None, argv empty): the process tree, faster. On macOS
    every pid procmac lists, read through bsdinfo, cwd and procargs (argv () when those read
    None); a pid it can't tell about, or a list it can't read, raises CantTell, never leaves a
    process out: `lane done` ends what a scan finds in a lane, so a hole would fail open."""
    if _mac(proc):
        return _mac_scan(full)
    out = {}
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for name in names:
        if not (name.isascii() and name.isdigit()):
            continue
        pid = int(name)
        st = proc_stat(pid, proc)
        if st is None:
            continue
        if not full:
            out[pid] = Proc(pid, st[2], st[3], st[1], st[0], None, ())
            continue
        base = os.path.join(proc, name)
        try:
            cwd = os.readlink(os.path.join(base, "cwd"))
        except OSError:
            cwd = None
        try:
            with open(os.path.join(base, "cmdline"), "rb") as f:
                raw = f.read().rstrip(b"\0")
            argv = tuple(a.decode(errors="replace") for a in raw.split(b"\0")) if raw else ()
        except OSError:
            argv = ()
        out[pid] = Proc(pid, st[2], st[3], st[1], st[0], cwd, argv)
    return out


def _mac_scan(full: bool) -> dict[int, Proc]:
    """scan on macOS (see scan)."""
    out = {}
    for pid in _pm("pids"):
        st = _pm("bsdinfo", pid)
        if st is None:  # gone since the list, or another user's
            continue
        if not full:
            out[pid] = Proc(pid, st[2], st[3], st[1], st[0], None, ())
            continue
        got = _pm("procargs", pid)
        out[pid] = Proc(pid, st[2], st[3], st[1], st[0], _pm("cwd", pid),
                        tuple(got[0]) if got else ())
    return out


TCP_LISTEN = "0A"  # /proc/net/tcp{,6} `st` of a listening socket


def listeners(port: int, proc: str = PROC) -> set[int]:
    """The inodes of the TCP sockets listening on port, IPv4 and IPv6, in this network
    namespace (the Bash sandbox has its own, so inside it these are only its own). On macOS,
    procmac's socket ids (tcp_listen_ports' soi_so, the same for every holder) of the sockets
    this user's processes hold listening on port: macOS shows no socket table, so a socket held
    only by another user's process isn't found at all, where Linux finds it and socket_pids
    maps it to no pid. CantTell when procmac can't tell about the pid list or any pid."""
    if _mac(proc):
        return {so for _, so, lport in _mac_listening() if lport == port}
    out = set()
    for name in ("tcp", "tcp6"):
        try:
            with open(os.path.join(proc, "net", name)) as f:
                lines = f.read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10 or fields[3] != TCP_LISTEN:
                continue
            local = fields[1].rpartition(":")[2]
            with contextlib.suppress(ValueError):
                if int(local, 16) == port and int(fields[9]) > 0:
                    out.add(int(fields[9]))
    return out


def socket_pids(inodes: set[int], proc: str = PROC) -> dict[int, set[int]]:
    """inode -> the pids with an fd on that socket, for each of inodes; a socket whose holders'
    fds can't be read (another user's process) maps to no pid. On macOS the inodes are
    listeners' socket ids, and each maps to the pids holding it listening; CantTell when
    procmac can't tell."""
    out = {i: set() for i in inodes}
    if not inodes:
        return out
    if _mac(proc):
        for pid, so, _ in _mac_listening():
            if so in out:
                out[so].add(pid)
        return out
    try:
        names = os.listdir(proc)
    except OSError:
        return out
    for name in names:
        if not (name.isascii() and name.isdigit()):
            continue
        fd_dir = os.path.join(proc, name, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(os.path.join(fd_dir, fd))
            except OSError:
                continue
            if target.startswith("socket:[") and (i := int(target[8:-1])) in out:
                out[i].add(int(name))
    return out


def _mac_listening() -> list[tuple[int, int, int]]:
    """macOS: (pid, socket id, port) for each listening TCP socket each pid holds
    (procmac.tcp_listen_ports; a gone or another user's pid holds none). CantTell."""
    return [(pid, so, lport) for pid in _pm("pids")
            for so, lport in _pm("tcp_listen_ports", pid).items()]


def children(procs: dict[int, Proc]) -> dict[int, list[int]]:
    """ppid -> the pids of its children that haven't exited, from one scan."""
    out = {}
    for p in procs.values():
        if p.state not in EXITED:
            out.setdefault(p.ppid, []).append(p.pid)
    return out


def ancestors(pid: int, procs: dict[int, Proc]) -> list[int]:
    """pid's parent chain in one scan, nearest first; it stops at a pid the scan lacks."""
    out, seen = [], {pid}
    while (p := procs.get(pid)) and p.ppid > 0 and p.ppid not in seen:
        out.append(p.ppid)
        seen.add(p.ppid)
        pid = p.ppid
    return out


ANCESTRY_MAX = 64  # ppid hops ancestry() walks: a session's hook sits a handful below it


def ancestry(pid: int, proc: str = PROC, limit: int = ANCESTRY_MAX) -> list[tuple[int, int]]:
    """(pid, start) of pid's ancestors, nearest first, by each one's stat alone: no scan, so a
    hook can afford it on every turn. It stops at limit hops, init, or a stat it can't read
    (gone, another user's). On macOS a stat procmac can't tell about raises CantTell rather
    than ending the walk early, so a lock holder above is never taken for absent by mistake;
    heavyguard and the hooks that call it catch that and refuse or skip."""
    out, seen, st = [], {pid}, proc_stat(pid, proc)
    while st and st[2] > 0 and st[2] not in seen and len(out) < limit:
        pid = st[2]
        seen.add(pid)
        if (st := proc_stat(pid, proc)) is None:
            break
        out.append((pid, st[3]))
    return out


def boot_time(proc: str = PROC) -> int | None:
    """The boot time in epoch seconds (/proc/stat's btime), or None. On macOS sysctl
    kern.boottime (procmac.boot_time), None when it answers short; CantTell when procmac
    won't load."""
    if _mac(proc):
        return _pm("boot_time")
    for line in (read_head(os.path.join(proc, "stat"), 1 << 20) or b"").splitlines():
        if line.startswith(b"btime "):
            value = line[6:].strip()
            return int(value) if NUMBER.fullmatch(value.decode(errors="replace")) else None
    return None


def proc_epoch(ticks: int, proc: str = PROC) -> float | None:
    """A process's start (stat field 22, clock ticks since boot) in epoch seconds, or None. The
    boot time is whole seconds, so this runs up to a second early. On macOS a start is already
    epoch microseconds (proc_start), so it converts exactly and needs no boot time."""
    if _mac(proc):
        return ticks / 1_000_000
    boot = boot_time(proc)
    return None if boot is None else boot + ticks / os.sysconf("SC_CLK_TCK")


def descendants(pid: int, kids: dict[int, list[int]]) -> list[int]:
    """Every process whose parent chain reaches pid (children())."""
    out, todo, seen = [], list(kids.get(pid, [])), {pid}
    while todo:
        child = todo.pop()
        if child not in seen:
            seen.add(child)
            out.append(child)
            todo.extend(kids.get(child, []))
    return out


def open_under(pid: int, root: str, proc: str = PROC) -> str | None:
    """A file pid holds open under root (by its /proc fd links), "(its open files can't be
    read)" when they can't be listed while it runs, or None. On macOS from procmac.open_paths:
    when it reads None, None if bsdinfo too says the pid is gone, else the can't-be-read text;
    and the can't-be-read text, not CantTell, when procmac can't tell, so `lane done` names
    the process it won't end. (bsdinfo can't tell gone from another user's; the processes a
    lane's scan finds are all this user's.)"""
    prefix = os.path.realpath(root).rstrip(os.sep) + os.sep
    if _mac(proc):
        try:
            paths = _mac_read("open_paths", pid)
            if paths is None:
                return None if _mac_read("bsdinfo", pid) is None else CANT_READ_FILES
        except CantTell:
            return CANT_READ_FILES
        return next((p for p in paths if p.startswith(prefix)), None)
    fd_dir = os.path.join(proc, str(pid), "fd")
    try:
        fds = os.listdir(fd_dir)
    except FileNotFoundError:
        return None
    except OSError:
        return CANT_READ_FILES
    for fd in fds:
        try:
            target = os.readlink(os.path.join(fd_dir, fd))
        except OSError:
            continue
        if target.startswith(prefix):
            return target
    return None


def read_head(path: str, limit: int) -> bytes | None:
    """Up to limit bytes of a regular file, or None: gone, unreadable, or no regular file (a
    FIFO's open would wait for a writer)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        chunks, left = [], limit
        while left > 0 and (chunk := os.read(fd, left)):
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)


# The dir in a lane that holds `lane next`'s second checkout: tree/ (the files) and git/ (its own
# HEAD and index, naming the shared common dir in a commondir file, as `lane trial`'s trees do),
# hidden from the lane's git status by its own .gitignore of `*`.
NEXT_DIR = ".lane-next"


def next_branch(lane_path: str) -> str | None:
    """The branch `lane next`'s checkout in the lane at lane_path has checked out: '' when the
    lane has none (next_gone), None when NEXT_DIR is there but names no valid branch (a link
    on the way, or a detached or unreadable HEAD). The lane writes it: read bounded, never
    through a link."""
    top = os.path.join(lane_path, NEXT_DIR)
    if next_gone(lane_path):
        return ""
    if os.path.islink(top) or os.path.islink(os.path.join(top, "git")):
        return None
    ref = (read_head(os.path.join(top, "git", "HEAD"), 4096) or b"").decode(
        errors="replace").strip()
    name = ref.removeprefix("ref: refs/heads/")
    return name if name != ref and valid_branch(name) else None


# Marks in NEXT_DIR. NEXT_REMOVING: its removal began, after adopt's or drop's clean check passed,
# and was cut short (a kill, a dir it couldn't delete in); `lane next drop` finishes it.
# NEXT_REMOVED: it ended, and what is left are files the Bash sandbox holds mounted, which nothing
# in it can delete: this mark names each, NUL-terminated.
NEXT_REMOVING, NEXT_REMOVED = "removing", "removed"


def next_removing(lane_path: str) -> bool:
    """Whether the lane's NEXT_DIR is a removal cut short: it holds the mark. Never through a
    link."""
    top = os.path.join(lane_path, NEXT_DIR)
    mark = os.path.join(top, NEXT_REMOVING)
    return not os.path.islink(top) and not os.path.islink(mark) and os.path.isfile(mark)


def next_gone(lane_path: str) -> bool:
    """Whether the lane has no second checkout (next_file)."""
    return next_file(lane_path) is None


def next_file(lane_path: str) -> str | None:
    """A file that makes the lane's NEXT_DIR stand, by its path in the lane (its own .gitignore
    only when there is no other), or None: no
    NEXT_DIR, or one that holds no file but the sandbox's own. Once Claude Code has listed the checkout among a session's protected paths (a
    settings change while the session's cwd is in it), each sandboxed command of that session
    makes an empty NEXT_DIR again, or one of stubs, until the session ends. Files a finished
    removal had to leave count as none while NEXT_REMOVED names them; a file written since
    doesn't. What can't be read, or is a link, is not gone: it is named itself (Hayden's pick,
    2026-12-26)."""
    top = os.path.join(lane_path, NEXT_DIR)
    try:
        if not stat.S_ISDIR(os.lstat(top).st_mode):
            return NEXT_DIR
    except FileNotFoundError:
        return None
    except OSError:
        return NEXT_DIR
    left, ignore = next_left(top), None

    def unread(e: OSError):
        raise e
    try:
        for root, dirs, files in os.walk(top, onerror=unread):
            for name in files + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
                path = os.path.join(root, name)
                if (rel := os.path.relpath(path, top)) in left or mount_stub(path):
                    continue
                if rel != ".gitignore":
                    return os.path.relpath(path, lane_path)
                ignore = os.path.relpath(path, lane_path)
    except OSError as e:
        return os.path.relpath(e.filename, lane_path) if e.filename else NEXT_DIR
    return ignore


def next_no_branch(lane_path: str) -> str:
    """What to say, and do, of a NEXT_DIR that names no branch (next_branch is None): a tree
    with a detached HEAD, a file written there after its removal, or a dir broken by hand. A file
    goes to .lane/artifacts/, never the lane's top, where a `.git` would replace the lane's."""
    top, git_dir = os.path.join(lane_path, NEXT_DIR), os.path.join(lane_path, NEXT_DIR, "git")
    head = (read_head(os.path.join(git_dir, "HEAD"), 4096) or b"").decode(errors="replace").strip()
    if SHA_RE.fullmatch(head) and not os.path.islink(top) and not os.path.islink(git_dir):
        return (f"{NEXT_DIR} names no branch, since its tree's HEAD is detached: in "
                f"{NEXT_DIR}/tree, finish or abort the rebase or bisect under way, or `git branch "
                "<name>` what was committed there and `git switch` to the branch (if there is "
                f"none, a `lane next start` was cut short: delete {NEXT_DIR})")
    says = f"{NEXT_DIR} names no branch, and holds {next_file(lane_path) or 'no file now'}: "
    if next_left(top):  # what NEXT_REMOVED names, and that mark, must stay
        return printable(says + "move that one to .lane/artifacts/, or delete it, and nothing "
                                "else there")
    return printable(says + f"move what is work there to .lane/artifacts/, then delete {NEXT_DIR}")


def next_left(top: str) -> set[str]:
    """The files under NEXT_DIR, at top, that NEXT_REMOVED counts as none: those it names, itself
    and the .gitignore that hides them. Empty without that mark."""
    left = {os.fsdecode(n) for n in
            (read_head(os.path.join(top, NEXT_REMOVED), 1 << 20) or b"").split(b"\0")[:-1]}
    return left | {NEXT_REMOVED, ".gitignore"} if left else left


def work_paths(lane_path: str, paths: list[str]) -> list[str]:
    """paths, as `git status` names them in the lane, less NEXT_DIR's while next_gone: a stub the
    sandbox leaves there shows as untracked."""
    if not any(p.startswith(NEXT_DIR + "/") for p in paths) or not next_gone(lane_path):
        return paths
    return [p for p in paths if not p.startswith(NEXT_DIR + "/")]


def mount_stub(path: str) -> bool:
    """A stub the sandbox puts at a protected path: its /dev/null mount, or the empty read-only
    file that mount point leaves on the disk."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISCHR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_size == 0
                                        and not st.st_mode & 0o222)


SESSION_MAX = 1 << 20  # bytes of a session file
REREAD_WAIT = 0.1  # seconds before an unread session file is read again: a torn rewrite


class Sessions(NamedTuple):
    """session_scan's result."""
    files: list[dict]  # each a JSON object
    unread: list[str]  # paths that exist but don't read as one: junk, too deep, unreadable


def read_session(path: str) -> dict | None:
    """One session file as a JSON object, else None (gone, unreadable, junk or too deep)."""
    try:
        s = json.loads(read_head(path, SESSION_MAX) or b"null")
    except (ValueError, RecursionError):  # json recurses on nesting
        return None
    return s if isinstance(s, dict) else None


def session_scan() -> Sessions:
    """Claude Code's per-process session files (<config>/sessions/<pid>.json), live or stale,
    and the paths of those that exist yet don't read as a JSON object, each read once more
    after REREAD_WAIT. They outlive their process, so a pid in one proves nothing alone. Where
    pids_visible(), an unread file named for a pid that isn't present (file_pid, pid_present)
    hides no live session, so it is ruled out at once: not read again, not listed. Sandboxed,
    every pid looks absent, so none is. A caller that trusts what it finds rules out each unread
    path that is left (file_pid) or fails closed. On macOS, pid_present raising CantTell ends
    the scan with it, as no pid is ruled out on a read that can't tell."""
    files, unread = [], glob.glob(os.path.join(sessions_dir(), "*.json"))
    for wait in (0, REREAD_WAIT):
        if not unread:
            break
        time.sleep(wait)
        paths, unread = unread, []
        for path in paths:
            if (s := read_session(path)) is not None:
                files.append(s)
            elif os.path.lexists(path):  # a missing file is no session
                unread.append(path)
        if unread and pids_visible():
            unread = [p for p in unread if (pid := file_pid(p)) is None or pid_present(pid)]
    return Sessions(unparked(files), unread)


def unparked(files: list[dict]) -> list[dict]:
    """files, with each parked host's status replaced by its job's. A session moved to the
    background with ← (Claude Code 2.1.353) forks into a background job (`kind: bg`, `jobId`)
    and leaves its interactive process up as a front end, its file naming the job
    (`parkedJobId`). That file's own status freezes at the move (busy, in the mac-tests close
    of 2026-12-19) and stays frozen: what is typed in that pane runs in the job, and
    parkedJobId outlives the job's stop. So the host's status is its job's, and with no job
    file left, idle. Its frozen value is kept as parkedStatus. Lane lane-bg's repro on the Mac
    showed each step (its .lane/artifacts/repro-mac). A job file whose process is gone (a crash
    left it) is no job, where pids are in sight; one that can't be told counts as live, so its
    status, busy or not, still holds the host."""
    jobs = {}  # jobId -> its files
    for s in files:
        if s.get("kind") == "bg" and isinstance(s.get("jobId"), str):
            jobs.setdefault(s["jobId"], []).append(s)
    out = []
    for s in files:
        job = s.get("parkedJobId")
        if isinstance(job, str) and SID.fullmatch(job) and s.get("kind") != "bg":
            live = None
            for cand in jobs.get(job, []):  # a live one over a stale one with the same id
                if not pids_visible():
                    live = live or cand
                    continue
                try:
                    if session_state(cand) is not None:
                        live = cand
                        break
                except CantTell:
                    live = live or cand
            s = dict(s, parkedStatus=s.get("status"),
                     status=live.get("status") if live else "idle")
        out.append(s)
    return out


def session_files() -> list[dict]:
    """session_scan's files alone, for a caller a skipped file only costs proof."""
    return session_scan().files


def file_pid(path: str) -> int | None:
    """The pid a session file's name gives (<pid>.json), or None for another name."""
    m = re.fullmatch(r"([1-9][0-9]{0,9})\.json", os.path.basename(path))
    return int(m.group(1)) if m else None


def pid_present(pid: int, proc: str = PROC) -> bool:
    """Whether a process with pid exists (stopped or not) and hasn't exited."""
    st = proc_stat(pid, proc)
    return st is not None and st[1] not in EXITED


CTIME_MAX = 64  # characters of a macOS procStart ("Mon Nov 30 19:02:03 2026") proc_start_of keeps


def proc_start_of(session: dict) -> int | str | None:
    """A session file's procStart (an int, or the digit string Claude Code writes on Linux), or
    None. On macOS Claude Code writes it as a ctime string in UTC ("Mon Nov 30 19:02:03 2026"),
    which is returned as read (printable, at most CTIME_MAX characters): so the type widens to
    str there, and a str never equals a live start. Compare it with one only through
    start_matches. A lead record's procStart is always an int (lead_record)."""
    v = session.get("procStart")
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,20}", v):
        return int(v)
    if DARWIN and isinstance(v, str) and v.strip() and v.isprintable() and len(v) <= CTIME_MAX:
        return v
    return v if type(v) is int else None


def start_matches(stored, live) -> bool:
    """Whether a stored start (proc_start_of of a session file or lead record) names the process
    whose live start (proc_start, Proc.start) is live. Every such compare in lanes goes through
    here. On macOS a non-digit string is a session file's ctime procStart, matched against the
    live microseconds by procmac.procstart_matches (whole seconds, UTC, runs of spaces and
    leading zeros alike); anything else compares as it always has: equal, and never None."""
    if DARWIN and isinstance(stored, str) and not stored.isdigit():
        return type(live) is int and _procmac().procstart_matches(stored, live)
    return stored is not None and stored == live


def session_start(session: dict, proc: str = PROC) -> int | None:
    """The start lanes records for a session's process: its procStart on Linux (stat ticks, as
    proc_start reads them); on macOS, where the file holds a ctime string, the live start of its
    pid (proc_start, epoch microseconds) when that procStart matches it, else None."""
    stored = proc_start_of(session)
    if not (DARWIN and isinstance(stored, str)):
        return stored if type(stored) is int else None
    pid = session.get("pid")
    live = proc_start(pid, proc) if type(pid) is int and pid > 0 else None
    return live if start_matches(stored, live) else None


def session_state(session: dict, proc: str = PROC) -> str | None:
    """The /proc/<pid>/stat state of a session file's process while it exists: its pid names the
    same process (procStart is stat field 22, so a reused pid fails; start_matches) and it
    hasn't exited; else None. A file without a procStart can't be told from a reused pid, so it
    counts as gone. On macOS CantTell when procmac can't tell: never None, which reads as
    "gone"."""
    pid, start = session.get("pid"), proc_start_of(session)
    if type(pid) is not int or pid <= 0 or start is None:
        return None
    st = proc_stat(pid, proc)
    return (st[1] if st is not None and start_matches(start, st[3]) and st[1] not in EXITED
            else None)


def sessions_above(pid: int | None = None) -> list[tuple[dict, Proc]]:
    """The Claude sessions above pid (this process by default), nearest first, each with its
    process: an ancestor whose pid has a session file recording its procStart, so a stale file
    of a reused pid never counts. One stat-only scan finds the chain, and only a matched pid's
    real cwd is read (Proc.cwd, None when it can't be). Sandboxed, no ancestor is in sight: an
    empty list. `done`'s lead_only checks each one; a lead act takes the nearest, and the lead
    heal (lead_relink) times a /pass by it. Untrusted when a session file that won't read
    (session_scan) may be an ancestor's: one not named for a pid outside the chain. On macOS a
    claude's comm is its version, so this match by session file and procStart (start_matches)
    is what finds it there; CantTell when procmac can't tell about the scan or a cwd."""
    procs = scan(full=False)
    chain = ancestors(os.getpid() if pid is None else pid, procs)
    files, unread = session_scan()
    for path in unread:
        if (named := file_pid(path)) is None or named in chain:
            raise Untrusted(f"session file {path} can't be read as a JSON object, so the "
                            "Claude sessions above this command can't be told")
    by_pid = {}
    for s in files:
        if type(s.get("pid")) is int:
            by_pid.setdefault(s["pid"], []).append(s)
    out = []
    for a in chain:
        p = procs.get(a)
        for s in by_pid.get(a, []):
            if p is None or not start_matches(proc_start_of(s), p.start):
                continue
            out.append((s, p._replace(cwd=proc_cwd(a))))
    return out


def session_running(session: dict, proc: str = PROC) -> bool:
    """Whether a session file's process exists (session_state) and isn't stopped. A stopped
    claude (Ctrl+Z) answers nothing until it is continued, but its socket still accepts
    connections, so a send to it waits out its timeout."""
    state = session_state(session, proc)
    return state is not None and state not in STOPPED


def session_stopped(session: dict, proc: str = PROC) -> bool:
    """Whether a session file's process exists (session_state) and is stopped: present, so no
    second session starts beside it, yet deaf until `fg` continues it."""
    return session_state(session, proc) in STOPPED


def socket_of(session: dict) -> str | None:
    """A session file's messagingSocketPath when it names a socket this user owns: absolute,
    printable (it is printed as an address, so no control characters or line breaks), and still
    on disk. A stale file's socket is usually gone, but a crash can leave one behind:
    session_running decides liveness."""
    path = session.get("messagingSocketPath")
    if not isinstance(path, str) or not os.path.isabs(path) or not path.isprintable():
        return None
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return path if stat.S_ISSOCK(st.st_mode) and st.st_uid == os.getuid() else None


def transcript_cwd(path: str) -> str | None:
    """The first cwd a transcript records, from its first TRANSCRIPT_HEAD bytes, or None: also
    when a line ahead of it that won't parse holds the bytes `"cwd"`."""
    for line in (read_head(path, TRANSCRIPT_HEAD) or b"").splitlines():
        try:
            rec = json.loads(line)
        except (ValueError, RecursionError):  # cut at the limit, not JSON, or too deep
            if b'"cwd"' in line:  # it may hold the first cwd: a later one proves nothing
                return None
            continue
        if isinstance(rec, dict) and isinstance(rec.get("cwd"), str):
            return rec["cwd"]
    return None


class TurnUnread(ValueError):
    """read_transcript can't say when a transcript's last turn or reply was: `done` refuses."""


# A line that may be a turn holds one of these; one that may be a reply holds "assistant" and
# a text block or string content. Any other line is never parsed (most assistant lines are tool
# calls alone).
TURN_BYTES = (b'"user"', b'"queued_command"')
REPLY_BYTES = re.compile(rb'"text"|"content"\s*:\s*"')
# A line of a reply that waits on Hayden: the Waiting on you list CLAUDE.md asks for (or
# "Waiting on Hayden"), after any markup. "Waiting on the lead:" is no wait on him. No colon is
# required: replies ask in prose too ("Waiting on Hayden to upload the files."). Prose about the
# convention ("Waiting on you lists now paint green.") reads as one unless it quotes the line
# (unquote_heads): three review rounds each found a real heading that a "list" rule hid
# (Hayden dropped it, 2026-12-01). The stop-check hook builds its list reader from the same
# head and reads unquote_heads' lines, so the two never disagree on a line.
HAYDEN_WAIT_HEAD = r"^[\W_]*waiting on (you|hayden)(?![^\W_])"  # no \b: "_you_" is a heading
HAYDEN_WAIT = re.compile(HAYDEN_WAIT_HEAD, re.IGNORECASE | re.MULTILINE)
# A wait that only names items on the Tray (skills/tray): "T7, T9 and T12".
TRAY_IDS = re.compile(r"[\W_]*T[0-9]+(?:(?:[\W_]|\band\b)+T[0-9]+)*[\W_]*")
TRAY_ITEM = re.compile(r"(?<![^\W_])T[0-9]+(?![^\W_])")  # the id of one, anywhere in a text
BLOCKQUOTE = re.compile(r"\s{0,3}>")


def fences_ok(lines: list[str]) -> bool:
    """Whether the text's fences pair up soundly: it doesn't end inside one, and no fence line
    with an info string (```bash) falls inside an open block. Such a line only ever opens one,
    so meeting it inside a block means an earlier opener was stray (CommonMark would pair that
    opener with the later block's closing fence)."""
    fence = None
    for line in lines:
        m = FENCE.match(line)
        if fence is None:
            if m:
                fence = m.group(1)
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
            if line[m.end():].strip():
                return False
            fence = None
    return fence is None


def unquote_heads(lines: list[str], head: re.Pattern) -> list[str]:
    """lines with each one that head matches only as a quote blanked: in a fenced block or a
    blockquote. One it matches only inside a code span (CODE_SPAN) is kept with its spans
    removed, so the rest of the line still counts. Other lines stay: a fenced command under a
    real heading is still that heading's item. When the fences aren't sound (fences_ok), none
    quotes anything: which opener is the stray one can't be told, and pairing it with a later
    block's fence would hide a real list between them from lane done's gate. A head in such a
    reply's code counts, which errs toward a question kept open."""
    code = fenced(lines) if fences_ok(lines) else [False] * len(lines)
    out = []
    for line, quoted in zip(lines, code):
        if head.match(line):
            if quoted or BLOCKQUOTE.match(line):
                line = ""
            else:
                unspanned = CODE_SPAN.sub(" ", line)
                if not head.match(unspanned):
                    line = unspanned
        out.append(line)
    return out


def waits_on_hayden(text: str) -> bool:
    """Whether a reply has a Waiting on you (or Waiting on Hayden) line it doesn't only quote,
    read on \\n-split lines as stop_check.hayden_waits reads them."""
    return any(HAYDEN_WAIT.match(line)
               for line in unquote_heads(text.split("\n"), HAYDEN_WAIT))


def plan_was_haydens(rec: dict) -> bool:
    """Whether an accepted plan's record (ExitPlanMode's result) holds Hayden's own accept, not a
    hook's or a rule's: Claude Code words the result "User has approved your plan" either way,
    and only permissionDecision.source tells (`user_temporary` for his click, `hook` for a
    hook's, 2026-12-26). A record with no permissionDecision, as older versions wrote it, is
    his; one that names no source is not."""
    decided = rec.get("permissionDecision")
    return decided is None or (isinstance(decided, dict)
                               and str(decided.get("source")).startswith("user"))


def turn_kind(rec) -> tuple[bool, str | None]:
    """(whether the transcript record starts a turn, its origin kind or None). A turn is any input
    (Hayden's pick, 2026-11-16): a main-chain user record, or a queued_command attachment (a
    prompt, peer message or task notice that arrived mid-turn). Not a turn: a compaction summary,
    a subagent's record, an isMeta record with no origin (a loaded skill's body, Stop-hook
    feedback, a reminder), and a tool's result (one may carry an image beside it), except
    Hayden's answer to a question dialog, his approval of a plan (ExitPlanMode's result, which
    holds the plan; not an agent's, `isAgent`) or his refusal of a tool call, which are his
    input. A plan that started without his click (plan_was_haydens) is a turn too, of kind
    "plan-start": he gave nothing, but the work began there. An input of a shape not
    seen yet counts."""
    if not isinstance(rec, dict) or rec.get("isSidechain"):
        return False, None
    if rec.get("type") == "attachment":
        att = rec.get("attachment")
        if not (isinstance(att, dict) and att.get("type") == "queued_command"):
            return False, None
        origin = att.get("origin")
    elif rec.get("type") == "user":
        origin = rec.get("origin")
        if rec.get("isCompactSummary") or (rec.get("isMeta") and not origin):
            return False, None
        msg = rec.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            result = rec.get("toolUseResult")
            if isinstance(result, dict) and "answers" in result:
                return True, "answer"
            if isinstance(result, dict) and "plan" in result and result.get("isAgent") is not True:
                return True, "approval" if plan_was_haydens(rec) else "plan-start"
            if rec.get("toolDenialKind") == "user-rejected":
                return True, "refusal"
            return False, None
    else:
        return False, None
    kind = origin.get("kind") if isinstance(origin, dict) else None
    return True, kind if isinstance(kind, str) else None


def reply_text(rec) -> str | None:
    """The text of a main-chain assistant record, or None: not one, or one with no text (a tool
    call alone)."""
    if not isinstance(rec, dict) or rec.get("type") != "assistant" or rec.get("isSidechain"):
        return None
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content
    texts = [b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text"
             and isinstance(b.get("text"), str)] if isinstance(content, list) else []
    return "\n".join(texts) if texts else None


class Transcript(NamedTuple):
    """What read_transcript found: the newest turn as (when, origin kind), and when the newest
    reply that waits on Hayden (waits_on_hayden) was; None for either when there is none. Also
    how many turns it holds, how many of them are later than read_transcript's `since`, the text
    of the first in file order (turn_text) and the oldest turn's time, for `park`'s check that a
    session took no input but its launch prompt."""
    turn: tuple[float, str | None] | None
    waits: float | None
    turns: int = 0
    first: str | None = None
    began: float | None = None
    after: int = 0


def turn_text(rec) -> str | None:
    """A turn record's (turn_kind) text: a user record's string content, or its text blocks
    joined; a queued_command attachment's prompt. None when it holds none."""
    if rec.get("type") == "attachment":
        prompt = (rec.get("attachment") or {}).get("prompt")
        return prompt if isinstance(prompt, str) else None
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return content
    texts = [b.get("text") for b in content if isinstance(b, dict) and b.get("type") == "text"
             and isinstance(b.get("text"), str)] if isinstance(content, list) else []
    return "\n".join(texts) if texts else None


def transcript_records(path: str, wanted):
    """Yield (line number, record) for each line of the transcript at path that wanted(line)
    keeps, streamed; nothing when there is no file. Raises TurnUnread when a kept line won't
    parse, the path is no regular file, or a read fails. Opened without following a link or
    waiting on a FIFO, as read_head is."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return
    except OSError as e:
        raise TurnUnread(f"can't be opened ({e.strerror or e})")
    try:
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise TurnUnread("is no regular file")
            for n, line in enumerate(f, 1):
                if not wanted(line):
                    continue
                try:
                    rec = json.loads(line)
                except (ValueError, RecursionError):
                    raise TurnUnread(f"line {n} won't parse, and it may be a turn or a reply")
                yield n, rec
    except OSError as e:
        raise TurnUnread(f"can't be read ({e.strerror or e})")


def may_be_turn(line: bytes) -> bool:
    return any(b in line for b in TURN_BYTES)


def read_transcript(path: str, since: float | None = None) -> Transcript:
    """The newest turn (turn_kind) in the transcript at path, and the newest reply (reply_text)
    that waits on Hayden, newest by stamp, not by line: the wall clock steps. Any such reply
    counts, not only the last: a turn can go on past a Waiting on you list (a Stop hook's
    block) with a reply that drops it, and his question is still open. `done` weighs both
    against the record's last write (Hayden's pick, 2026-11-16, after review round 4). No file is
    Transcript(None, None): Claude Code writes none before a session's first input. The whole
    file is read,
    streamed (0.3 s for a 129 MB transcript, 2026-11-16). Raises TurnUnread when a turn's or a
    reply's time can't be told: transcript_records can't read it, or one has no readable
    timestamp."""
    turn = waits = first = began = None
    turns = after = 0
    for n, rec in transcript_records(path, lambda line: may_be_turn(line) or (
            b'"assistant"' in line and REPLY_BYTES.search(line))):
        is_turn, kind = turn_kind(rec)
        text = None if is_turn else reply_text(rec)
        if not is_turn and text is None:
            continue
        when = parse_iso(rec.get("timestamp"))
        if when is None:
            raise TurnUnread(f"line {n} is a {'turn' if is_turn else 'reply'}, but its "
                             "timestamp can't tell when")
        if is_turn:
            turns += 1
            if since is not None and when > since:
                after += 1
            if turns == 1:
                first = turn_text(rec)
            if began is None or when < began:
                began = when
            if turn is None or when > turn[0]:
                turn = (when, kind)
        elif HAYDEN_WAIT.search(text) and waits_on_hayden(text) and (waits is None or when > waits):
            waits = when
    return Transcript(turn, waits, turns, first, began, after)


def commanded(rec) -> bool:
    """Whether a turn is a slash or ! command queued while the model worked. One typed at rest has
    no human origin, but a queued one has it: its mode tells, or its text."""
    att = rec.get("attachment")
    return isinstance(att, dict) and bool(att.get("commandMode") != "prompt" or
                                      re.match(r"\s*(?:!|/[A-Za-z][\w:.-]*(?:\s|$))", turn_text(rec) or ""))


def plan_unclicked(path: str) -> bool:
    """Whether the newest accepted plan in the transcript at path started without Hayden's click
    and he has given no input of his own since: a prompt he typed (not one a tool typed,
    MACHINE_PROMPTS) or a dialog he answered. A slash or ! command and a refused call say
    nothing about the plan, so they don't count, nor does a prompt that he sent before the start
    and that waited for the model. By file order but for that one, since the wall clock steps.
    False with no file; raises TurnUnread as transcript_records does."""
    unclicked, began = False, ""
    for _, rec in transcript_records(path, may_be_turn):
        is_turn, kind = turn_kind(rec)
        if not is_turn:
            continue
        if kind == "plan-start":
            unclicked, began = True, str(rec.get("timestamp") or "~")
        elif rec.get("type") == "attachment" and str(rec.get("timestamp") or "") <= began:
            continue  # stamps of one form, which sort as text
        elif kind in ("approval", "answer") or kind == "human" and not commanded(rec) and not (
                turn_text(rec) or "").lstrip().startswith(MACHINE_PROMPTS):
            unclicked = False
    return unclicked


def last_turn(path: str) -> tuple[float, str | None] | None:
    """read_transcript's newest turn alone."""
    return read_transcript(path).turn


def transcripts_of(sid: str) -> list[str]:
    """Every <config>/projects/*/<sid>.jsonl: Claude Code's own, which sandboxed Bash can't write."""
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        return []
    return sorted(glob.glob(os.path.join(config_dir(), "projects", "*", sid + ".jsonl")))


def lane_sid(sid, path: str, files: list[dict]) -> bool:
    """Whether Claude Code's own records place session sid in the lane at path: a session file
    (session_files(), live or stale) with that sessionId and a cwd inside it, or a transcript
    <config>/projects/*/<sid>.jsonl whose first recorded cwd is inside it. lane.json's
    sessions[] is never proof: sandboxed Bash can write it."""
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        return False
    if any(s.get("sessionId") == sid and cwd_inside(s.get("cwd"), path) for s in files):
        return True
    return any(cwd_inside(transcript_cwd(t), path)
               for t in glob.glob(os.path.join(config_dir(), "projects", "*", sid + ".jsonl")))


# ---- what an idle session waits for (lane stop-check) ----------------------------------------
# The board's `stalled` flag and `lane asks`'s chat waits read the record hooks/stop_check.py
# writes at every lane Stop (stop-check/<session>.json: the hook's verdict and the last reply's
# Waiting on you items), so the hook, the flag and the list never disagree on what a lane waits
# for. The `unanswered` flag reads the transcript's tail, found through stop-ring's stop record
# (stops/<session>.json). The lanes CLI stores none of it (invariant 4).
STOP_RECORD_MAX = 1024 * 1024      # stop_ring caps replies at 128 KiB; the rest is small
TRANSCRIPT_TAIL = 256 * 1024       # bytes of a transcript's end read for `unanswered`
UNANSWERED_GRACE = 120             # seconds a prompt may wait before an idle session's status
PROMPT_KINDS = ("human", "peer", "task-notification")


def _state_json(kind: str, sid) -> dict | None:
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        return None
    raw = read_head(os.path.join(state_dir(), kind, sid + ".json"), STOP_RECORD_MAX)
    try:
        rec = json.loads(raw) if raw else None
    except (ValueError, RecursionError):
        return None
    return rec if isinstance(rec, dict) else None


def stop_record(sid) -> dict | None:
    """stop-ring's record for the session (stops/<sid>.json), or None."""
    return _state_json("stops", sid)


def stop_check(sid) -> dict | None:
    """The stop-check hook's record for the session (stop-check/<sid>.json): `why` is its
    verdict at the session's last Stop ("block" when that Stop had nothing to wait on), `waits`
    the last reply's Waiting on you items, `time` the Stop's. None when it never ran there."""
    return _state_json("stop-check", sid)


def read_tail(path, limit: int) -> bytes | None:
    """Up to the last limit bytes of a regular file, or None (read_head's rules)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (OSError, TypeError, ValueError):
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None
        os.lseek(fd, max(0, st.st_size - limit), os.SEEK_SET)
        chunks, left = [], limit
        while left > 0 and (chunk := os.read(fd, left)):
            chunks.append(chunk)
            left -= len(chunk)
        data = b"".join(chunks)
        return data.split(b"\n", 1)[1] if st.st_size > limit and b"\n" in data else data
    except OSError:
        return None
    finally:
        os.close(fd)


def transcript_for(sid, rec) -> str | None:
    """The session's transcript: the stop record's transcript_path, else the one
    <config>/projects/*/<sid>.jsonl (a session that never stopped has no stop record)."""
    tp = rec.get("transcript_path") if isinstance(rec, dict) else None
    if isinstance(tp, str) and tp:
        return tp
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        return None
    found = glob.glob(os.path.join(config_dir(), "projects", "*", sid + ".jsonl"))
    return found[0] if len(found) == 1 else None


def unanswered(path, now: float) -> bool:
    """Whether the transcript's last main-chain user or assistant entry is a prompt (typed, a
    peer's message, a task notice) at least UNANSWERED_GRACE old, with no reply after it. A
    compaction summary, a tool result, an interrupt or a local command's echo is no prompt."""
    raw = read_tail(path, TRANSCRIPT_TAIL)
    for line in reversed((raw or b"").splitlines()):
        try:
            d = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
            return False
        if d.get("type") == "assistant":
            return False
        if d.get("type") != "user":
            continue
        origin = d.get("origin")
        if d.get("isCompactSummary") or not isinstance(origin, dict) \
                or origin.get("kind") not in PROMPT_KINDS:
            return False
        when = parse_iso(d.get("timestamp"))
        return when is not None and now - when >= UNANSWERED_GRACE
    return False


# ---- the lead -------------------------------------------------------------------------------
# The lead is the main-checkout session that last acted as lead (a bare `lane init`, `new`,
# `adopt`, `open` or `done`, or `lane lead`), recorded at Repo.lead_path. `lane addr lead`, the
# board's main-checkout footer and tmux/tmux-tab-bar only read the record, so a look never takes
# the lead; the lane-identity hook runs `lane lead` for a proven continuation of it (the heal,
# below). Its tmux facts come from the claude process's own environment, never its session
# file's `tmux` field: that names a tmux session, not a server, and pane ids restart at %0 on
# every server.

ENVIRON_MAX = 1 << 20  # bytes of /proc/<pid>/environ read for TMUX and TMUX_PANE
LEAD_MAX = 4096  # bytes of a lead record; a longer one is no record
PANE = re.compile(r"%[0-9]{1,9}")
NUMBER = re.compile(r"[0-9]{1,20}")


def proc_env(pid: int, key: str, proc: str = PROC) -> str | None:
    """The value of key in the environment pid started with, or None: unset, or unreadable
    (gone, another user's). Read bounded, never through a link or waiting on a FIFO. On macOS
    from procmac.procargs (None also for a withheld environment), CantTell when it can't tell."""
    if _mac(proc):
        got = _mac_read("procargs", pid)
        return got[1].get(key) if got else None
    raw = read_head(os.path.join(proc, str(pid), "environ"), ENVIRON_MAX)
    want = key.encode() + b"="
    for entry in (raw or b"").split(b"\0"):
        if entry.startswith(want):
            return entry[len(want):].decode(errors="replace")
    return None


def env_hidden(pid: int, proc: str = PROC) -> bool:
    """Whether pid runs but the kernel won't show its environment, which proc_env then reads
    as every key unset, as for a gone pid. macOS's KERN_PROCARGS2 withholds it (and argv with
    it, as procmac reads them) for Apple's own binaries (/bin/sh, /bin/sleep) even from their
    own user: True when procmac.bsdinfo reads pid running, not exited, both before and after a
    procargs that reads None. False on Linux, where /proc shows every same-user environment,
    and for a pid gone, exited, another user's or restarted meanwhile. CantTell on macOS."""
    if not _mac(proc):
        return False
    st = _mac_read("bsdinfo", pid)
    if st is None or st[1] in EXITED or _mac_read("procargs", pid) is not None:
        return False
    again = _mac_read("bsdinfo", pid)  # one that exited mid-read reads None too
    return again is not None and again[3] == st[3] and again[1] not in EXITED


SERVE_ENV = "LANE_SERVE"  # a serve's token, in the environment of all it starts
SERVED_MAX = 1 << 20  # bytes of a serve record load_served reads


def load_served(repo: "Repo", lane_id: str, port: int) -> dict | None:
    """The record `lane serve` wrote for port, or None: gone, or no record of the right shape.
    Only sandbox-off serve writes the dir (Repo.served_dir), but the shape is checked anyway."""
    try:
        rec = json.loads(read_head(repo.served_path(lane_id, port), SERVED_MAX) or b"null")
    except (ValueError, RecursionError):
        return None
    ok = (isinstance(rec, dict) and rec.get("lane") == lane_id and rec.get("port") == port
          and all(type(rec.get(k)) is int and rec[k] > 0 for k in ("pid", "start"))
          and all(isinstance(rec.get(k), str) and rec[k] for k in ("boot", "token")))
    return rec if ok else None


def served_records(repo: "Repo", lane_id: str) -> list[dict]:
    """Every record of lane lane_id's serves that reads, by port."""
    try:
        names = os.listdir(repo.served_dir(lane_id))
    except FileNotFoundError:
        return []
    ports = [int(n[:-5]) for n in names if n.endswith(".json") and n[:-5].isdigit()]
    return [rec for port in sorted(ports) if (rec := load_served(repo, lane_id, port))]


def this_boot(rec: dict) -> bool:
    """Whether rec's serve ran in this boot; a record from an earlier one names nothing alive."""
    try:
        return rec["boot"] == boot_id()
    except OSError:
        return False


def serve_state(rec: dict, root: str, deadline: float, proc: str = PROC) -> str | None:
    """What still runs of rec's serve in the lane's dir root, for the session-start line:
    'listening' when one of its processes holds a listening socket on its port, 'running' when
    some run but none does, None when none runs (or the record is from an earlier boot). A
    process counts only while its cwd is in root (kernel_cwd_inside) and it carries the serve's
    token, as `serve`'s own proof has it, so one another lane starts elsewhere with the readable token counts for
    nothing. Each process costs one readlink, and only those in root an environ read; past
    deadline (time.monotonic) it raises TimeoutError, so a lane that starts many can only cost
    the line its serves part. On macOS the pids and each carrier's listening ports come from
    procmac (tcp_listen_ports), and CantTell when it can't tell: never None, which reads as
    "nothing runs"."""
    if not this_boot(rec):
        return None
    root = os.path.realpath(root)  # once, not per process
    carriers = []
    for name in ([str(p) for p in _pm("pids")] if _mac(proc) else os.listdir(proc)):
        if time.monotonic() > deadline:
            raise TimeoutError("the serve scan ran out of time")
        if not (name.isascii() and name.isdigit()):
            continue
        if proc_cwd_inside(name, root, proc, resolved=True) \
                and proc_env(int(name), SERVE_ENV, proc) == rec["token"]:
            carriers.append(name)
    if not carriers:
        return None
    if _mac(proc):
        for name in carriers:
            if time.monotonic() > deadline:
                raise TimeoutError("the serve scan ran out of time")
            if rec["port"] in _pm("tcp_listen_ports", int(name)).values():
                return "listening"
        return "running"
    sockets = {f"socket:[{inode}]" for inode in listeners(rec["port"], proc)}
    for name in carriers:
        try:  # scandir, not listdir: a carrier with a huge fd table meets the deadline too
            with os.scandir(os.path.join(proc, name, "fd")) as fds:
                for fd in fds:
                    if time.monotonic() > deadline:
                        raise TimeoutError("the serve scan ran out of time")
                    with contextlib.suppress(OSError):
                        if os.readlink(fd.path) in sockets:
                            return "listening"
        except TimeoutError:  # an OSError too: never taken for an unreadable fd dir
            raise
        except OSError:
            continue
    return "running"


def serve_text(rec: dict, cap: int) -> str:
    """The command rec's serve started, masked (shown) and cut to cap characters."""
    argv = rec.get("argv")
    ok = isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)
    text = shown(shlex.join(argv)) if ok else "?"
    return text if len(text) <= cap else text[:cap - 1] + "…"


def proc_tmux(pid: int, proc: str = PROC) -> tuple[str, int, int, str] | None:
    """(socket, serverPid, serverStart, pane) from the TMUX and TMUX_PANE pid was started with,
    or None outside tmux or when a part is missing or malformed. TMUX is `socket,pid,session`,
    split from the right as tmux-tab-bar's server_key splits it (a socket path may hold a comma).
    serverStart is the server pid's stat field 22, so a server pid reused after a tmux restart
    fails a match. Read bounded, never through a link or waiting on a FIFO (read_head). On
    macOS the environment is procmac.procargs's and serverStart is proc_start's epoch
    microseconds, as tmux/tmux-tab-bar reads a server's start there; CantTell when procmac
    can't tell."""
    env = {}
    if _mac(proc):
        got = _mac_read("procargs", pid)
        for key in ("TMUX", "TMUX_PANE"):
            if got and key in got[1]:
                try:  # procmac decodes with surrogateescape: bytes that aren't UTF-8 fail here
                    got[1][key].encode()
                except UnicodeEncodeError:
                    return None
                env[key.encode()] = got[1][key]
    else:
        raw = read_head(os.path.join(proc, str(pid), "environ"), ENVIRON_MAX)
        for entry in (raw or b"").split(b"\0"):
            key, sep, value = entry.partition(b"=")
            if sep and key in (b"TMUX", b"TMUX_PANE"):
                try:
                    env[key] = value.decode()
                except UnicodeDecodeError:
                    return None
    parts = env.get(b"TMUX", "").rsplit(",", 2)
    pane = env.get(b"TMUX_PANE", "")
    if len(parts) != 3 or not PANE.fullmatch(pane) or not NUMBER.fullmatch(parts[1]):
        return None
    socket, server = parts[0], int(parts[1])
    if not (os.path.isabs(socket) and socket.isprintable()) or server <= 0:
        return None
    start = proc_start(server, proc)
    return None if start is None else (socket, server, start, pane)


def lead_record(session: dict, tmux: tuple[str, int, int, str] | None) -> dict:
    """The record naming a session (a session file whose process runs) with its proc_tmux. Its
    procStart is an int on every OS (session_start): on macOS the live start of the session's
    pid in procmac's epoch microseconds (bsdinfo(pid)[3]), which start_matches compares with a
    session file's ctime procStart. CantTell there when that start can't be confirmed (the
    process ended since it was found), rather than a record that names no process."""
    start = session_start(session)
    if DARWIN and start is None:
        raise CantTell(f"the start of session process {session.get('pid')} can't be confirmed")
    return {"pid": session["pid"], "procStart": start,
            "sessionId": session.get("sessionId"), "tmux": list(tmux) if tmux else None,
            "at": now_iso()}


def write_lead(repo: Repo, record: dict) -> None:
    """Atomic. The state dir is out of the sandbox's reach, so only a bare command gets here."""
    write_json(repo.lead_path, record)


CLAIM_MAX = 256  # bytes of a lead claim; a longer one is no claim
STAMP_MAX = 40  # characters of a time stamp read from a claim or a ledger


def claim_stamp(stamp) -> str | None:
    """stamp when it is a time stamp of a sane length (parse_iso reads it), else None."""
    if isinstance(stamp, str) and len(stamp) <= STAMP_MAX and parse_iso(stamp) is not None:
        return stamp
    return None


def write_claim(repo: Repo, at: str) -> None:
    """Atomic, as write_lead: the state dir is out of the sandbox's reach."""
    write_json(repo.claim_path, {"at": at})


def read_claim(repo: Repo) -> str | None:
    """When this device's last explicit `lane lead` ran (the claim's at), or None when the claim
    is missing, a link, too long, not JSON, nested past json's reach or of another shape."""
    data = read_head(repo.claim_path, CLAIM_MAX + 1)
    if data is None or len(data) > CLAIM_MAX:
        return None
    try:
        rec = json.loads(data)
    except (ValueError, RecursionError):
        return None
    return claim_stamp(rec.get("at")) if isinstance(rec, dict) else None


NOTES_FILES = ("STATUS.md", "PLAN.md")  # the lead's notes, which travel with the lead
NOTES_BASE_MAX = 512  # bytes of a notes base; a longer one is no base
SHA256_RE = re.compile(r"[0-9a-f]{64}")


def write_notes_base(repo: Repo, hashes: dict) -> None:
    """Atomic, as write_claim. hashes: each of NOTES_FILES to its sha256 hex, or None (no such
    file)."""
    write_json(repo.notes_base_path, {name: hashes.get(name) for name in NOTES_FILES})


def read_notes_base(repo: Repo) -> dict | None:
    """The notes this device last published or pulled ({name: sha256 hex or None} for each of
    NOTES_FILES), or None when the base is missing, a link, too long, not JSON, nested past
    json's reach or of another shape."""
    data = read_head(repo.notes_base_path, NOTES_BASE_MAX + 1)
    if data is None or len(data) > NOTES_BASE_MAX:
        return None
    try:
        rec = json.loads(data)
    except (ValueError, RecursionError):
        return None
    if not isinstance(rec, dict) or set(rec) != set(NOTES_FILES):
        return None
    if not all(v is None or (isinstance(v, str) and SHA256_RE.fullmatch(v))
               for v in rec.values()):
        return None
    return {name: rec[name] for name in NOTES_FILES}


def read_lead(repo: Repo) -> dict | None:
    """The lead record with its shape checked ({pid, procStart, sessionId, tmux, at}, tmux a
    tuple or None), or None when it is missing, too long, not JSON, nested deeper than json
    parses (RecursionError: before 3.12, or in pure Python, near the recursion limit of 1000
    levels, which LEAD_MAX bytes reach) or of another shape. Only bare commands write it, but
    it is read as data all the same: a bad one names no lead."""
    data = read_head(repo.lead_path, LEAD_MAX + 1)
    if data is None or len(data) > LEAD_MAX:
        return None
    try:
        rec = json.loads(data)
    except (ValueError, RecursionError):  # json recurses on nesting, as tmux-tab-bar knows
        return None
    if not isinstance(rec, dict):
        return None
    pid, start, sid, tmux, at = (rec.get(k) for k in ("pid", "procStart", "sessionId", "tmux",
                                                      "at"))
    if type(pid) is not int or pid <= 0 or type(start) is not int or start < 0:
        return None
    if not (isinstance(sid, str) and SID.fullmatch(sid)) or not isinstance(at, str):
        return None
    if tmux is not None:
        if not (isinstance(tmux, list) and len(tmux) == 4):
            return None
        socket, server, server_start, pane = tmux
        if not (isinstance(socket, str) and os.path.isabs(socket) and socket.isprintable()
                and type(server) is int and server > 0 and type(server_start) is int
                and server_start >= 0 and isinstance(pane, str) and PANE.fullmatch(pane)):
            return None
        tmux = (socket, server, server_start, pane)
    return {"pid": pid, "procStart": start, "sessionId": sid, "tmux": tmux, "at": at}


def main_sessions(repo: Repo) -> list[dict]:
    """The live sessions in the main checkout, by pid: interactive session files (a background
    session has a socket too, but the lead is one Hayden talks to, as `lane lead` requires)
    whose process runs (session_running: a stopped one answers nothing), with a socket
    (socket_of: a `claude -p` has none, so it never counts) and a cwd inside repo.main, agent
    worktrees under it included. `lane addr lead`, the board's footer and lead_of share this
    one set. Call it only where pids_visible()."""
    return sorted((s for s in session_files() if s.get("kind") == "interactive"
                   and cwd_inside(s.get("cwd"), repo.main) and session_running(s)
                   and socket_of(s)), key=lambda s: s["pid"])


def lead_unknown(repo: Repo, proc: str = PROC) -> str | None:
    """A session file that won't read (session_scan) and may hide a main-checkout session, so
    the lead can't be told: named for a present pid that is the lead record's (read_lead),
    wherever it runs (a Bash `cd` moves a process's cwd out of main, and beside it the one other
    main session would pass for the lead), or whose real cwd is inside repo.main or can't be
    read. Its path, or None. lead_of and lead_relink check it; `lane addr lead` and the board
    name it. On macOS a pid procmac can't tell about counts as such a file: its path."""
    rec = read_lead(repo)
    for path in session_scan().unread:
        if (pid := file_pid(path)) is None:
            continue
        try:
            if not pid_present(pid, proc):
                continue
            cwd = proc_cwd(pid, proc)
        except CantTell:
            return path
        if rec is not None and pid == rec["pid"]:
            return path
        if cwd is None or cwd_inside(cwd, repo.main):
            return path
    return None


def lead_of(repo: Repo, sessions: list[dict]) -> dict | None:
    """The lead among main_sessions(repo), which run (a stopped one is out of reach): the one
    whose pid and procStart the record holds (a /clear keeps both); else the record's one
    continuation, a session with the record's session id (a resume: in the same tab, another,
    or a tmux restart's restored tab) or, once the recorded process is gone, one whose own
    environment names the record's tmux server (socket, pid and start) and pane (a /pass
    successor: `respawn-pane -k` ends the old claude and keeps the pane; beside one that is
    only stopped, a claude in its pane is a fresh one). Two continuations (a resume beside a
    fresh claude in the old pane, two resumes, a child claude that inherits TMUX_PANE) give
    None. With none, one session is the lead, as long as the recorded process isn't stopped
    (Ctrl+Z): beside a lead that `fg` brings back, the one running is likely a side chat
    (Hayden's call, 2026-10-17). Else None, as beside a session file lead_unknown names."""
    if not sessions or lead_unknown(repo):
        return None
    rec = read_lead(repo)
    if rec is not None:
        for s in sessions:
            if s["pid"] == rec["pid"] and start_matches(proc_start_of(s), rec["procStart"]):
                return s
        on = {s["pid"]: s for s in continuations(repo, rec, sessions)}
        if len(on) == 1:
            return next(iter(on.values()))
    if len(sessions) == 1 and (rec is None or stopped_lead(repo, rec) is None):
        return sessions[0]
    return None


def continuations(repo: Repo, rec: dict, sessions: list[dict]) -> list[dict]:
    """The sessions among sessions (main_sessions) that carry on the recorded lead (rec): one
    with its session id (a resume), or, once the recorded process is gone and no stopped lead
    remains (stopped_lead: the original a heal moved the record off may still sit stopped in
    that pane), one whose own environment names its tmux server (socket, pid and start) and
    pane (a /pass successor: `respawn-pane -k` ends the old claude and keeps the pane; beside
    one only stopped, a claude in its pane is a fresh one). lead_of picks one only when it is
    the one, and lead_relink heals only then."""
    gone = session_state(rec) is None and stopped_lead(repo, rec) is None
    pane = rec["tmux"] if gone else None
    return [s for s in sessions if s.get("sessionId") == rec["sessionId"]
            or (pane is not None and proc_tmux(s["pid"]) == pane)]


def stopped_lead(repo: Repo, rec: dict | None = None) -> dict | None:
    """The recorded lead (rec, else read_lead) when it is stopped (Ctrl+Z): the recorded
    process, by its session file (pid and procStart) or {"pid"} when none names it; or, with
    the recorded process gone, an interactive main-checkout session that holds the recorded
    session id and is stopped (the original a heal moved the record off, to a resume that has
    since ended). Else None. The refusals and the board footer name it, so Hayden knows which
    tab to `fg` in, and lead_of hands no side chat the lead beside it."""
    rec = rec or read_lead(repo)
    if rec is None:
        return None
    files = session_files()
    if session_stopped(rec):
        return next((s for s in files if type(s.get("pid")) is int and s["pid"] == rec["pid"]
                     and start_matches(proc_start_of(s), rec["procStart"])),
                    {"pid": rec["pid"]})
    if session_state(rec) is not None:
        return None  # the recorded process runs
    return next((s for s in files if s.get("sessionId") == rec["sessionId"]
                 and s.get("kind") == "interactive" and cwd_inside(s.get("cwd"), repo.main)
                 and session_stopped(s)), None)


# ---- the heal --------------------------------------------------------------------------------
# hooks/lane_identity.py runs lead_relink on every SessionStart and Stop in the main checkout,
# and on proof runs a bare `lane lead`, which applies every lead check and writes the record.

PASS_LAST_MAX = 1 << 20  # bytes of a pass-last marker: its replies hold up to 128 KiB of text
PASS_TTL = 120  # hooks/pass_banner.py's TTL: a claude started later than this isn't the respawn
PASS_SLACK = 2  # seconds a marker may postdate the start: proc_epoch runs up to 1 s early


def pass_marker(rec: dict) -> float | None:
    """When the pass-last marker in the record's pane (pass-last/<pane number>.json, which
    skills/pass/scripts/pass-respawn's write_last writes right before it respawns the pane)
    names the recorded session passing in the recorded tab (socket, server pid and pane): its
    written_at, else None. The tab's server_start is tmux's #{start_time}, epoch seconds where
    the record holds stat ticks; it isn't compared, as the caller's proc_tmux match already
    names the live server by its start. The state dir is out of the sandbox's reach, and the
    marker is read as data all the same: bounded, never through a link, each field's type
    checked."""
    socket, server, _, pane = rec["tmux"]
    raw = read_head(os.path.join(state_dir(), "pass-last", pane[1:] + ".json"), PASS_LAST_MAX + 1)
    if raw is None or len(raw) > PASS_LAST_MAX:
        return None
    try:
        marker = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(marker, dict) or not isinstance(tab := marker.get("tab"), dict):
        return None
    at = marker.get("written_at")
    if not (isinstance(marker.get("from_session"), str)
            and marker["from_session"] == rec["sessionId"] and tab.get("socket") == socket
            and type(tab.get("server_pid")) is int and tab["server_pid"] == server
            and tab.get("pane") == pane and type(at) in (int, float) and math.isfinite(at)):
        return None
    return float(at)


def lead_relink(repo: Repo, sid: str, pid: int | None = None, proc: str = PROC) -> str | None:
    """Why the session whose hook runs as pid (this process by default) continues the recorded
    lead, or None. The hook inherits its claude's environment, and its claude is an ancestor.
    Every proof is about the session `lane lead` then records, the nearest above the hook
    (sessions_above), whose own file must hold sid: before a claude's file is written, the
    nearest is whatever ran it (a `claude -p` from a side chat), which holds another id.
      "clear"   the recorded process runs and is that session: a /clear keeps the process and
                starts a new id, which its file already holds (else the next Stop).
      "resume"  the recorded process is gone or stopped (Ctrl+Z), and sid is the record's: a
                resume keeps the id, in the same tab, another, or a tmux restart's restored one.
      "pass"    the recorded process is gone, pid runs in the recorded tmux pane on the recorded
                server (proc_tmux), and that pane's pass-last marker (pass_marker) names the
                recorded session passing there at most PASS_TTL before that session's claude
                started. A claude started by hand in the old tab has no such marker, nor has a
                pass whose session left no reply text (pass-respawn's write_last skips it).
    A resume or a pass heals only as lead_of's one continuation (continuations): beside another,
    a second resume or a successor in the recorded pane, neither does, and Hayden picks. A
    running lead is never displaced. Nearly every call costs one read and one stat: the
    recorded process runs and sid is the record's."""
    rec = read_lead(repo)
    if rec is None:
        return None
    me = os.getpid() if pid is None else pid
    state = session_state(rec, proc)
    written = None
    # The cheap checks first: past them, sessions_above scans /proc and the session files.
    if state is not None and state not in STOPPED:
        if sid == rec["sessionId"] or (rec["pid"], rec["procStart"]) not in ancestry(me, proc):
            return None
        why = "clear"
    elif sid == rec["sessionId"]:
        why = "resume"
    elif state is None and rec["tmux"] is not None and proc_tmux(me, proc) == rec["tmux"] \
            and (written := pass_marker(rec)) is not None:
        why = "pass"
    else:
        return None
    above = sessions_above(me)
    if not above or above[0][0].get("sessionId") != sid:
        return None
    nearest = (above[0][1].pid, above[0][1].start)
    if why == "clear":
        return why if nearest == (rec["pid"], rec["procStart"]) else None
    if why == "pass":
        started = proc_epoch(nearest[1], proc)
        if started is None or not started - PASS_TTL <= written <= started + PASS_SLACK:
            return None
    # As lead_of: beside another continuation (a second resume, a successor in the recorded
    # pane), or a session file that may hide one (lead_unknown), none is the lead, so neither
    # heals ahead of the other and Hayden picks.
    others = [s for s in continuations(repo, rec, main_sessions(repo))
              if not (s["pid"] == nearest[0] and start_matches(proc_start_of(s), nearest[1]))]
    return None if others or lead_unknown(repo, proc) else why


def main(argv: list[str]) -> int:
    """`lanelib.py git-tamper <common_dir>`: git_tamper's reasons, one a line; exit 1 on any,
    0 on none, 2 on bad usage. setup.sh runs it (python3 -I) to refuse an install."""
    if len(argv) != 2 or argv[0] != "git-tamper":
        print("usage: lanelib.py git-tamper <common_dir>", file=sys.stderr)
        return 2
    reasons = git_tamper(argv[1])
    for r in reasons:
        print(r)
    return 1 if reasons else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
