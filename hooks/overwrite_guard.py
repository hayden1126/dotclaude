"""PreToolUse(Write|Bash) guard against blind overwrites; hooks/overwrite-guard.sh runs it.

A Write over an existing, non-empty file is denied when:
  read-proof  this session's transcript holds no successful Read, Write, Edit, MultiEdit or
              NotebookEdit of the same path, no successful Bash command naming the file's path
              (a `cat`, a heredoc patch; see names_path), no @-mention of it (a `file`
              attachment) and no instructions file with its path. The Write tool's own "File has not been read
              yet" check last fired in 2.1.285 (Edit's still fires); on 2.1.289 a Write of
              `PLACEHOLDER` replaced an unread 6 KB memory file (docs/blind-overwrite-brief.md).
              A tool call this hook (or any other) denied ends in an is_error result, so it is
              no proof on a retry. The Bash rule is loose on purpose (an `ls` naming the file
              counts too): replayed over 292 real overwrites, it cut would-be denies from 34 to
              16, and the incident is still denied.
  shrink      the file is at least MIN_OLD bytes and the new content is under SHRINK of it, even
              after a Read: a stub written "to fill in later" is the incident's shape.

Accepted limit: a path is compared by where it points now, so a link retargeted after a Read
(`ln -sf`) proves its new target. A same-named Bash token in quotes (`"my notes.md copy"`) can
also prove `my notes.md`. Both need an unusual sequence, and the shrink rule still applies.

A subagent (agent_id) is judged by its own transcript, <session dir>/subagents/agent-<id>.jsonl,
since the parent's reads are not in its context. A transcript that can't be found or read skips
read-proof; the shrink rule still applies. A transcript line that doesn't parse (or nests too
deep for json) is skipped and proves nothing. Any other failure is logged to
$XDG_STATE_HOME/dotclaude/overwrite-guard.log, as is every deny, and exits 3: the shim then denies a
call that may overwrite a file and passes any other (fail closed).

The search maps the transcript and jumps between occurrences of the file's basename and of the
matching tool_use ids, so a 100 MB transcript costs milliseconds. Recovery after the fact is
claude-file-history (bin/): Claude Code backs up a file before each tool write.

Bash (deny once). On 2026-11-11 a session replaced a tracked file with `cat > <path> <<EOF`, which
the Write rules never see. A Bash write that empties a file first is judged: the redirections
`>`, `>|`, `>!`, `&>` (and their `|`/`!` forms) and `>&` onto a word, with any fd, and each file
of a `tee` without -a/--append. Not `>>` or its forms, `<>`, or `>&2`. Its target is denied when
it is an existing, non-empty regular file with no read-proof (above), and passes when it lies in
a temp dir: spelled from $TMPDIR, set from $(mktemp), or leading (links followed) under
/tmp/claude-*, /tmp/claude or /private/tmp/claude (the sandbox's TMPDIR and the scratchpad).
$TMPDIR counts only in the sandbox, where the command doesn't set it and no `..` climbs out of
it: one the command sets is followed like any variable, and with the sandbox off it is the
hook's own, or /tmp. Plain /tmp is judged. No shrink rule: the new size can't be known.
  Commands are read with excluded_guard.py's ShellLexer (zsh's words and operators), loaded by
  path: heredoc bodies are skipped, quotes removed, and each subshell, $(...) and backtick body
  read too, as is a `bash -c 'script'` with no expansion (3 deep). $((...)) is read as 0. A
  literal `cd` is followed in order; a cd it can't follow, pushd or popd makes the cwd unknown.
  Each subshell, $(...), <(...) and >(...) is read from the cwd where it sits, a nested one inside
  its own; where a `${...}` hides a marker, a stream's bodies are read after it, from its first
  cwd if no cd ran in it (else unknown), with no mkdir counted. A backtick or heredoc body starts
  at the event's cwd only when the command holds no cd, pushd or popd. `cd -` goes back to the cwd
  before (unknown at first, and after a chdir, pushd, popd or dir-stack cd, whose outcome can't be
  seen), or after a cd that may have failed also to the one before that. A cd may fail and leave
  the shell where it was when its dir isn't there at hook time (no mkdir before it made it) or is
  a temp dir the hook can't check (its own env has no TMPDIR; a mktemp dir is there):
  `cd missing; echo x > f` is judged in both dirs, `cd missing && echo x > f` in the new one (in
  the old one if negated: `! cd missing && ...`), the old one joining after the list. A cd to a
  variable that may be unset succeeds either way: `cd ""` stays, `cd $D` goes home. CDPATH and
  zsh's AUTO_CD are not followed. A cd word that is no command's head (inside a function or case
  arm) makes the cwd unknown.
  The cwd is a set of the dirs the shell may be in, and a target is judged in each: a cd that may
  be skipped (after && or || in its list, in a pipeline, in a branch of an if or case, in a loop)
  leaves both its dir and the one before (Writes.stream says how), a background list's cd stays in
  its subshell, and setting OLDPWD makes `cd -` unknown. A mkdir lets a later cd into its dir be
  followed only where it surely ran first. A variable the command sets once holds that value from
  there on, joined with the cwd where it is used, if the assignment surely ran (straight code, not
  after &&); else that value or the one before it (its value in an enclosing stream, or the
  environment's, or unset), each judged, through any variable set from it too. Where it may be
  unset it reads as "" inside a word, and a target that is only that variable writes nothing. One
  set more than once, with +=, or through export, local, read and the like with a value, is
  unknown, unless every value is a temp path. $HOME, $PWD and `$_` resolve too, a `for` variable
  over plain words is each of them, `${NAME}` and `${NAME:?word}` read as $NAME (and
  `${TMPDIR:-word}` as $TMPDIR, with the sandbox off only for the word /tmp), any other default is an unknown part, and a relative target in a
  temp cwd is temp whatever it holds. A path with an unknown part (a variable this can't follow, a
  substitution, a glob) is judged by globbing it, each unknown part a `*`: no existing, non-empty
  file matches, so nothing can be emptied, and it passes. The lexer drops quotes, so a path that
  exists as written (`app/[id]/page.tsx`) is that file, not a glob. A word over PATH_MAX or
  holding a newline is no path.
  A target it can't work out (one whose glob matches a file, or whose dir itself is unknown) is
  denied once per command (rule bash-unresolved), and a command the lexer can't read is
  denied once when its raw text shows a truncating write or a tee (bash-unparsed): Hayden's pick,
  2026-12-02, fail toward a deny once, not an allow.
  Deny once: each reason carries a marker per key, `[overwrite-guard bash <sha1[:12]>]`, keyed
  by the file's real path (one deny per file per session) or by the command (unresolved,
  unparsed). A call passes when every key it would deny sits in an earlier errored result of a
  Bash call in the transcript, which is where Claude Code records a deny's reason. There is no state file: when
  two hooks deny one call Claude Code shows one reason, and with the marker alone a swallowed
  reason is shown on the next try instead of lost. No transcript allows (logged no-transcript).
  A call the practices hook also denies (a git commit or a package install with a write) shows
  one reason, and the practices hook's warning, kept in its state file, can then pass unseen:
  57 of the replay's 415 denies. Hayden accepted that overlap over deferring to it (2026-12-02),
  which would let those overwrites through.
  Replayed over this machine's transcripts on 2026-12-03 (289,579 Bash calls in 6,155 sessions;
  a target counted as existing only if born over 5 s before the call; no TMPDIR, as in the
  hook's own env): 415 would-be denies (0.14%) in 201 sessions; by rule, one call can hold
  several: 172 read-proof, 261 unresolved, 16 unparsed. Judging a command past the prefilter
  took 0.8 ms at the median and 21 ms at p95.
  Cost: the shim and may_write() skip python, then the lexer, when no `>` is left once appends,
  fd duplications and /dev/null are cut. Measured in a sandboxed shell: 19 ms for a command with
  no write, 90 ms past the shim, about 150 ms through the lexer (excluded_guard.py's load).
  Known limits (accidents, not an adversary, are the target): Python's open(p, "w") or
  write_text, cp, mv, dd of=, sed -i, truncate, install and git checkout write files unseen; so
  do a heredoc or pipe fed to a shell (`bash <<EOF`), eval, aliases, functions, script files and
  a `bash -c` script holding an expansion. A single-quoted '$x' target reads as a variable.
"""
import fnmatch
import glob
import hashlib
import importlib.util
import json
import mmap
import os
import re
import stat
import sys
import time

TOOLS = {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit"}
MIN_OLD = 1024
SHRINK = 0.2


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "overwrite-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def same(path, target, cwd):
    if not isinstance(path, str) or not path:
        return False
    return os.path.realpath(os.path.join(cwd, path)) == target


def lines_with(m, needle, start=0):
    """Yield (end, parsed entry) for each line of m holding needle, from start on."""
    pos = start
    while (i := m.find(needle, pos)) != -1:
        s = m.rfind(b"\n", 0, i) + 1
        e = m.find(b"\n", i)
        e = len(m) if e == -1 else e
        try:
            yield e, json.loads(m[s:e])
        except (ValueError, RecursionError):   # json recurses on nesting
            pass
        pos = e + 1


def content(entry):
    msg = entry.get("message") if isinstance(entry, dict) else None
    c = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


def proven(m, target, cwd, paths):
    """True when the transcript in m shows the file's content reached the model. paths holds the
    file's absolute paths: the one the Write gave and, through a symlink, the real one. Only lines
    holding one of their basenames are parsed (raw UTF-8: transcripts don't ASCII-escape). When
    that finds nothing, every line naming a file_path or filename is checked, which catches a
    Read through a link with yet another name; it runs only on the way to a deny."""
    names = {os.path.basename(p) for p in paths}
    names |= {n.replace(" ", "\\ ") for n in names}  # a shell-escaped space, `cat my\ notes.md`
    needles = [json.dumps(n, ensure_ascii=False)[1:-1].encode() for n in sorted(names)]
    for needle in needles + [b'"file_path"', b'"filename"']:
        for end, entry in lines_with(m, needle):
            try:
                if shown(entry, target, cwd) or any(
                        succeeded(m, t, end) for t in calls_naming(entry, target, cwd, paths)):
                    return True
            except (AttributeError, TypeError, ValueError):
                continue  # one malformed entry is no proof, and no reason to skip the rest
    return False


def shown(entry, target, cwd):
    """An attachment that put the file's content in context: an @-mention or an instructions
    file (CLAUDE.md, MEMORY.md)."""
    att = entry.get("attachment") if isinstance(entry, dict) else None
    if not isinstance(att, dict):
        return False
    if att.get("type") == "file":
        return same(att.get("filename"), target, cwd)
    return att.get("type") == "instructions" and any(
        isinstance(f, dict) and same(f.get("path"), target, cwd) for f in att.get("files") or [])


def calls_naming(entry, target, cwd, paths):
    """The ids of the entry's tool calls that read or wrote the file, or a Bash command naming it."""
    for b in content(entry):
        if b.get("type") != "tool_use" or not isinstance(b.get("id"), str):
            continue
        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
        if b.get("name") in TOOLS:
            named = same(inp.get("file_path") or inp.get("notebook_path"), target, cwd)
        else:
            command = str(inp.get("command") or "")
            if inp.get("dangerouslyDisableSandbox") is True and not SETS_TMPDIR.search(command):
                command = TMPDIR_WORD.sub(lambda _: plain_tmpdir(os.environ), command)
            named = b.get("name") == "Bash" and names_path(command, paths, entry.get("cwd") or cwd)
        if named:
            yield b["id"]


# $TMPDIR at the start of a path, its quotes included when they close before the slash.
SETS_TMPDIR = re.compile(r"\bTMPDIR\+?=")
TMPDIR_WORD = re.compile(r"(\"?)\$(?:TMPDIR|\{TMPDIR(?::-/tmp)?\})\1(?=/)")


def names_path(command, paths, cwd):
    """Whether a shell command names the file as a whole token: its absolute path, a ~/ path, or
    its path relative to the cwd the command ran in (../ included). A bare basename counts only
    for a file in that cwd, so `cat README.md` in one repo is no proof for another repo's
    README.md. A space may be backslash-escaped. A ../ form comes from the cwd's real path, since
    the shell resolves .. there. Case counts, on a Windows drive (/mnt/c) too: a mismatch costs
    one Read."""
    if not isinstance(cwd, str):
        return False
    home = os.path.expanduser("~")
    real_cwd = os.path.realpath(cwd)
    forms = set()
    for p in paths:
        forms.add(p)
        if p.startswith(home + os.sep):
            forms.add("~" + p[len(home):])
        for base in {cwd, real_cwd}:
            rel = os.path.relpath(p, base)
            if base == real_cwd or not rel.startswith(".."):
                forms.update({rel, "./" + rel})
    forms |= {f.replace(" ", "\\ ") for f in forms}
    # A path character, or an escaped space, on either side means a longer name.
    return any(re.search(r"(?<![\w./~-])(?<!\\ )" + re.escape(f) + r"(?![\w./~\\-])", command)
               for f in forms)


def succeeded(m, tool_id, start):
    for _, entry in lines_with(m, tool_id.encode(), start):
        for b in content(entry):
            if b.get("type") == "tool_result" and b.get("tool_use_id") == tool_id:
                return not b.get("is_error")
    return False


def transcript_of(event):
    path = event.get("transcript_path")
    agent = event.get("agent_id")
    if not agent:
        return path
    if event.get("agent_transcript_path"):
        return event["agent_transcript_path"]
    if not path or not path.endswith(".jsonl"):
        return None
    return os.path.join(path[:-len(".jsonl")], "subagents", f"agent-{agent}.jsonl")


def read_proof(event, target, cwd, paths):
    """True, False, or None when there is no transcript to judge by."""
    path = transcript_of(event)
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size == 0:
                return False
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                return proven(m, target, cwd, paths)
    except (OSError, TypeError):  # no transcript, or no transcript_path in the event
        return None


def deny(reason, note):
    log(note)
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


# --- Bash ----------------------------------------------------------------------------------------

# zsh's redirections that empty their target first. `>&` and its forms write to a file only when
# the target is a word, not an fd (`>&2`) or `-`; `>>` and its forms append, `<>` doesn't truncate.
TRUNCATE = {">", ">|", ">!", "&>", "&>|", "&>!", ">&", ">&|", ">&!"}
FD_TARGET = re.compile(r"[0-9]+|-")
TEMP_ROOTS = ("/tmp/claude-*", "/tmp/claude", "/private/tmp/claude")
TEMP_ROOTS_ENV = "OVERWRITE_GUARD_TEMP_ROOTS"  # tests only: replaces TEMP_ROOTS, `:`-separated
TEMP_VARS = {"TMPDIR"}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
VAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
SET = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)", re.S)  # `+=` appends: never followed
WRAPPERS = {"sudo", "doas", "env", "command", "builtin", "nohup", "time", "stdbuf", "nice",
            "ionice", "timeout", "exec", "noglob", "chronic"}
SHELLS = {"bash", "sh", "zsh"}
PIPE_OPS = {"|", "|&"}
# Words that make a piece part of a compound command or group: from one on, the cwd is reach()'s.
COMPOUND = {"if", "then", "else", "elif", "fi", "while", "until", "for", "select", "do", "done",
            "case", "esac", "{", "function", "repeat", "foreach"}
CD_COMMANDS = {"cd", "pushd", "popd", "chdir"}
LOOPS = {"while", "until", "for", "select", "repeat", "foreach"}
CHAIN_OPS = {"&&", "||"}
BACKGROUND = {"&", "&|", "&!"}
CWD_MAX = 8  # possible cwds kept; more is unknown
NOWHERE, ANYWHERE = frozenset(), frozenset([None])  # no cwd yet; the unknown one (UNKNOWN)
DECLARES = {"export", "declare", "typeset", "local", "readonly", "unset"}
STACK_ENTRY = re.compile(r"[-+][0-9]+")
SHELL_ARG_OPTS = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}  # each takes the next word
DEPTH = 3  # `bash -c` scripts nested this deep are read; deeper is unreadable
PATH_MAX = 4096  # a longer word is no path (Linux's PATH_MAX)
GLOB_MAX = 20000  # dir entries a glob check scans before it gives up (UNKNOWN)
LOOP_MAX = 64  # a target's combinations of `for` values judged; more is unresolved
TEMP, UNKNOWN = "", None  # a target that is a temp path, or one this can't work out
NEW = "\0new"  # a target with an unknown part that matches no existing file
WILD = "\0"  # an unknown part of a word, while it is resolved
UNSET = "\0unset"  # a variable's value where the command never set it and it isn't in env
EMPTY = "\0empty"  # a variable that is unset, where a word uses it as part: it reads as ""
PIPES = {"<(…)", ">(…)"}  # a process substitution: a pipe to a command, never a file
# Expansion markers ShellLexer leaves in a word ($(…), <(…), (…), ${…}, `…`, $'…') and the
# special parameters ($1, $@, $?, ...): each an unknown part.
SPECIAL = re.compile(r"[$<>]?\(…\)|\$\{…\}|`…`|\$'…'|\$[0-9@*#?$!-]")
# The raw-text fallback when the lexer can't read a command: a truncating redirection with its
# target word, or a tee.
RAW_WRITE = re.compile(r"(?<![<>&])(?:>[|!]?|&>[|!]?|>&[|!]?)(?![>&(|!])\s*(['\"]?)([^\s;&|<>()'\"]+)")
RAW_TEE = re.compile(r"(?:^|[\s;&|(])tee\b(?![^;&|\n]*\s(?:-[A-Za-z]*a|--append)\b)")
MARK = "[overwrite-guard bash {}]"
# The `>` forms that never truncate a file, cut before deciding whether to lex at all: appends,
# fd duplications and /dev/null. A command left with no `>` and no tee is skipped.
HARMLESS = re.compile(r"[0-9&]*>>[|!&]?|[0-9]*[<>]&(?:[0-9]+|-)(?![^\s;&|)])"
                      r"|[0-9&]*>[|!]?\s*/dev/null\b|<>")  # `>&1.log`, `>&2026-12-21`: files, kept


class Maybe:
    """A variable that holds value or prior: one set once in a place that may not run (after
    && or ||, in a pipeline, branch, loop or background list), where prior is what it held
    before, or one set from such a variable (a chain of each value it may get)."""

    def __init__(self, value, prior):
        self.value, self.prior = value, prior

    def alternatives(self):
        return [a for v in (self.value, self.prior)
                for a in (v.alternatives() if isinstance(v, Maybe) else [v])]


def load_lexer():
    """excluded_guard.py's ShellLexer (zsh's words and operators), from the file beside this one,
    loaded by its path and compiled from source: python3 -I keeps this dir off sys.path, and no
    cached .pyc is read. Subclassed so `${NAME}` keeps its name (the base marks it `${…}`)."""
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "excluded_guard.py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location("excluded_guard",
                                                                                 path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)

    class Lexer(mod.ShellLexer):
        """Also keeps the bodies a `(` opens (a subshell, $(...), <(...), >(...)) as a tree:
        top_subs at the command's own level and children[id(body)] inside each, in the order
        their `(…)` markers appear, so each is read from the cwd in force where it sits.
        Backtick and heredoc bodies are not in the tree."""

        def __init__(self, text, off=False):
            super().__init__(text)
            self.off = off
            self.stack, self.top_subs, self.children = [], [], {}

        def nested(self):
            self.stack.append([])
            try:
                sub = self.command(nested=True)
            finally:
                kids = self.stack.pop()
            self.subs.append(sub)
            self.children[id(sub)] = kids
            (self.stack[-1] if self.stack else self.top_subs).append(sub)

        def expansion(self):
            # `${NAME}` and `${NAME:?word}` read as $NAME (the second fails when NAME is
            # unset), as does TMPDIR's `${TMPDIR:-word}`: in the sandbox it is set, and outside
            # it only the word /tmp says the same as plain_tmpdir(). Any other
            # default or alternative (`${OUT:-notes.md}`) may name its word: an unknown part.
            m = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:?[-=+?][^}'\"$`\\]*)?\}").match(
                self.s, self.i)
            if m and (not m.group(2) or "?" in m.group(2)[:2]
                      or (m.group(1) in TEMP_VARS and "+" not in m.group(2)[:2]
                          and (not self.off or m.group(2).lstrip(":-=") == "/tmp"))):
                self.i = m.end()
                return "$" + m.group(1)
            return super().expansion()

    return Lexer, mod.Op, set(mod.REDIRECT_OPS), mod.COMMAND_WORDS


def strip_arithmetic(text):
    """text with each $((...)) and $[...] replaced by 0, which the lexer refuses to read."""
    out, i = [], 0
    while i < len(text):
        if text.startswith("$((", i) or text.startswith("$[", i):
            close, opener = ("]", "[") if text[i + 1] == "[" else (")", "(")
            depth, j = 0, i + 1
            while j < len(text):
                depth += (text[j] == opener) - (text[j] == close)
                j += 1
                if depth == 0:
                    break
            out.append("0")
            i = j
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def temp_path(path, env):
    """Whether an absolute path leads into a temp dir: a TEMP_ROOTS dir or below it. Links are
    followed, in a root too (/tmp is one on macOS)."""
    roots = (env or {}).get(TEMP_ROOTS_ENV)
    roots = roots.split(":") if roots else TEMP_ROOTS
    roots = {*roots, *map(os.path.realpath, roots)}
    d = os.path.realpath(os.path.normpath(path))
    while d not in ("/", "", os.path.dirname(d)):  # `//` is its own dirname
        if any(fnmatch.fnmatchcase(d, r) for r in roots):
            return True
        d = os.path.dirname(d)
    return False


def climbs(rest):
    """Whether the part of a word after its variable leaves the variable's dir by a `..`."""
    return os.path.normpath("./" + rest).split("/")[0] == ".."


def plain_tmpdir(env):
    """$TMPDIR outside the sandbox: the hook runs there too, so its own, or /tmp."""
    return (env.get("TMPDIR") or "").rstrip("/") or "/tmp"


class Writes:
    """The truncating writes of one Bash command, as [(word, target)]: target is an absolute path,
    TEMP for a temp one, or UNKNOWN. off: it runs outside the sandbox. Raises ValueError when the
    lexer can't read the command."""

    def __init__(self, command, cwd, env, lexer, off=False):
        self.raw, self.env, self.lexer, self.off, self.out = command, env, lexer, off, []
        self.made = set()  # dirs a mkdir in the command surely makes
        self.chain_made = set()  # dirs a mkdir after && makes: sure for the rest of its list
        self.read(command, frozenset([cwd]), {}, 0)

    def read(self, command, cwd, vars_, depth):
        Lexer, Op, redirects, _ = self.lexer
        try:
            lex = Lexer(command, self.off)
            top = lex.command()
        except ValueError:
            lex = Lexer(strip_arithmetic(command), self.off)
            top = lex.command()
        # Each body is read where its marker sits (stream). A backtick or heredoc body is in
        # no tree: it is read last, from the cwd only when the command holds no cd, pushd or
        # popd anywhere.
        seen = set()
        self.stream(top, cwd, vars_, depth, lex.top_subs, lex.children, seen)
        moved = re.search(r"(^|[^\w-])(cd|chdir|pushd|popd)\b", command)
        for sub in lex.subs:
            if id(sub) not in seen:
                self.stream(sub, ANYWHERE if moved else cwd, dict(vars_), depth)

    def stream(self, *args):
        """_stream with its own copy of the dirs mkdir made: a body (a subshell, $(...)) may
        not run, and its list starts no new one in the stream around it."""
        outer = self.made, self.chain_made
        self.made, self.chain_made = set(self.made), set(self.chain_made)
        try:
            self._stream(*args)
        finally:
            self.made, self.chain_made = outer

    def _stream(self, tokens, cwd, vars_, depth, bodies=None, children=None, seen=None):
        """Walk one token stream piece by piece. cwd is a frozenset of the dirs the shell may be
        in (each a path, TEMP or UNKNOWN), and a target is judged in each. With bodies, the b-th
        `(…)` marker's body is read before its piece runs, from the cwd then, and its own bodies
        (children) likewise; each body read so is added to seen. When the markers and bodies
        don't pair up (a $(...) inside ${...} leaves no marker of its own), the bodies are read
        after the stream, from its first cwd if no cd ran in it, else from UNKNOWN.

        While the stream is a straight sequence (pieces joined by ;, a newline or &&, with no
        compound command, group, pipe or background list), each cd is followed: one after && may
        be skipped, so at the list's end the dir before it joins. From the first piece that is
        anything else (after ||, in a pipeline, sent to the background, or starting with a
        compound word such as if, for, case or `{`), the cwd is fixed at every dir the shell can
        reach from where it is (or where its list began) by the stream's cds from there on, each
        run or skipped in order, or in any order and number when the stream has a loop
        (reach()). That is sound for any control flow, at the price of judging a write in a dir
        it may not reach; a loop's relative cd grows it past CWD_MAX, which is unknown."""
        _, Op, redirects, command_words = self.lexer
        words, redirs, i, n, pieces = [], [], 0, 0, []
        while i < len(tokens):
            t = tokens[i]
            i += 1
            if not isinstance(t, Op):
                words.append(t)
                n += t.count("(…)")
            elif t in redirects:
                if i < len(tokens) and not isinstance(tokens[i], Op):
                    redirs.append((t, tokens[i]))
                    n += tokens[i].count("(…)")
                    i += 1
            else:
                pieces.append((words, redirs, n, t))  # t: the operator that ends the piece
                words, redirs, n = [], [], 0
        pieces.append((words, redirs, n, None))
        unpaired = []
        if bodies is not None and sum(p[2] for p in pieces) != len(bodies):
            unpaired, bodies = bodies, None
        start, moved, prev = cwd, False, ANYWHERE  # prev: where `cd -` goes (OLDPWD)
        heads = [self.command_of(p[0], command_words) for p in pieces]
        # A cd word that is no piece's command (a function body `f() { cd x; }`, a case arm
        # `(a) cd x`) moves the cwd where this can't follow: unknown throughout.
        if any(sum(os.path.basename(w) in CD_COMMANDS for w in p[0])
               > (h[0] in CD_COMMANDS) for p, h in zip(pieces, heads)):
            cwd, moved = ANYWHERE, True  # unpaired bodies too
        b, before, chain, alt, straight, at_list = 0, None, [], None, True, cwd
        made_at_start = set(self.made)
        # A variable this stream sets more than once is unknown throughout (unless every value
        # is temp): which assignment ran last can't be told without following every branch.
        # One set once holds that value from there on when it surely ran (straight code, not
        # after &&), else that value or the one before it (Maybe), whatever the control flow.
        multi = self.multi(pieces, command_words)
        for name in multi:
            vars_[name] = UNKNOWN
        for k, (words, redirs, n, end) in enumerate(pieces):
            if not (words or redirs or n) and end == "\n" and before in CHAIN_OPS | PIPE_OPS:
                continue  # `a &&⏎b`: the list goes on past the line break
            if straight:
                if before == "&&":
                    chain.append(before)
                elif before not in PIPE_OPS | {"||"}:  # a new and-or list starts here
                    if alt is not None:
                        cwd, prev = joined(cwd, alt), ANYWHERE
                    chain, alt, at_list = [], None, cwd
                    if before is not None:  # a body's first list goes on its parent's
                        self.chain_made = set()
                if (before in PIPE_OPS | BACKGROUND | {"||"} or end in PIPE_OPS | BACKGROUND
                        or any(w in COMPOUND for w in self.leading(words, command_words))):
                    straight = False  # the list's start joins: it may run in the background
                    self.chain_made = set()  # after ||, the mkdir may have failed
                    cds = [h for h in heads[k:] if h[0] in CD_COMMANDS]
                    loops = any(w in LOOPS for p in pieces[k:] for w in p[0])
                    cwd = self.reach(joined(cwd, alt or NOWHERE, at_list), cds, vars_, loops)
                    prev = ANYWHERE
            before = end
            negated = "!" in self.leading(words, command_words)  # `! cd x && ...`
            for body in (bodies or [])[b:b + n]:
                seen.add(id(body))
                self.stream(body, cwd, dict(vars_), depth, children.get(id(body)), children, seen)
            b += n
            for op, target in redirs:  # each redirection opens before the command runs
                if op in TRUNCATE and not (op.startswith(">&") and FD_TARGET.fullmatch(target)) \
                        and target not in PIPES:
                    self.out += [(target, t) for t in self.targets(target, cwd, vars_)]
            k = 0
            while k < len(words) and words[k] in command_words:
                k += 1
            words = words[k:]
            if len(words) > 2 and words[0] == "for" and words[2] == "in":
                values = words[3:]  # `for f in a b c`: f is each in turn, if all are plain
                vars_[words[1]] = ("for", values) if values and all(
                    plain(v) for v in values) and words[1] not in multi else UNKNOWN
                continue
            if words and all(SET.fullmatch(w) for w in words):
                for w in words:
                    name, value = SET.fullmatch(w).groups()
                    prev = ANYWHERE if name == "OLDPWD" else prev  # where `cd -` goes
                    v = UNKNOWN if name in multi else self.value(name, value, cwd, vars_)
                    vars_[name] = v if straight and not chain else Maybe(v, self.prior(
                        name, cwd, vars_))
                continue
            given = {}
            while words and SET.fullmatch(words[0]):  # `A=1 cmd`: for cmd only
                var, value = SET.fullmatch(words[0]).groups()
                if var in TEMP_VARS:  # what a `bash -c` script reads as $TMPDIR
                    given[var] = self.value(var, value, cwd, vars_)
                words = words[1:]
            name, args = self.head(words)
            for w in words[:len(words) - len(args) - 1]:  # `env TMPDIR=x bash -c`
                if (m := SET.fullmatch(w)) and m.group(1) in TEMP_VARS:
                    given[m.group(1)] = self.value(*m.groups(), cwd, vars_)
            if name in DECLARES and any(a.split("=")[0] == "OLDPWD" for a in args):
                prev = ANYWHERE  # `export OLDPWD=x`, `unset OLDPWD`
            if name in CD_COMMANDS:
                moved = True
                if straight:  # once not, reach() already holds every dir it can go to
                    new, new_prev, stay = self.cd(name, args, cwd, prev, vars_)
                    if chain:  # after &&: sure for the rest of this list only
                        alt = joined(alt or NOWHERE, cwd)
                    if end == "&&" and not negated:  # the list goes on only if it worked;
                        alt = joined(alt or NOWHERE, stay) if stay else alt  # if not, the next
                    elif stay:  # starts there. A failed cd leaves OLDPWD (`cd -`) as it was.
                        new, new_prev = joined(new, stay), joined(new_prev, prev)
                    cwd, prev = new, new_prev
            elif name == "tee":
                self.tee(args, cwd, vars_)
            elif name == "mkdir" and straight:  # a later cd into what it makes works
                parents = any(a == "--parents" or (a.startswith("-") and not a.startswith("--")
                                                   and "p" in a) for a in args)
                made = {r for a in args if not a.startswith("-") for c in cwd
                        if (r := self.resolve(a, c, vars_, new_ok=False, concrete=True))
                        and (parents or os.path.isdir(os.path.dirname(r))
                             or os.path.dirname(r) in self.made | self.chain_made)}
                # After &&, only a cd later in the same list surely follows it.
                (self.chain_made if chain else self.made).update(made)
            elif name in SHELLS:
                script = self.script(args)
                if script is not None:
                    if depth >= DEPTH:
                        raise ValueError("bash -c nested too deep")
                    self.read(script, cwd, {**vars_, **given}, depth + 1)
            if words and "$_" in self.raw:  # the last word before (`mkdir -p d && cd $_`)
                vars_["_"] = self.value("_", words[-1], cwd, vars_)
        self.made, self.chain_made = made_at_start, set()  # unpaired bodies: where they sit is
        for body in unpaired:                               # unknown, so no mkdir counts
            seen.add(id(body))
            self.stream(body, ANYWHERE if moved else start, dict(vars_), depth,
                        children.get(id(body)), children, seen)

    def command_of(self, words, command_words):
        """(name, args) of a piece's command, past compound words and assignments."""
        k = 0
        while k < len(words) and words[k] in command_words:
            k += 1
        words = words[k:]
        while words and SET.fullmatch(words[0]):
            words = words[1:]
        return self.head(words)

    @staticmethod
    def leading(words, command_words):
        """A piece's words up to and including its first that is no shell keyword."""
        for w in words:
            yield w
            if w not in command_words:
                return

    def multi(self, pieces, command_words):
        """The variables the stream's pieces assign more than once: by assignment words, as a
        `for` variable, or through export, declare, typeset, local, readonly or read with a
        value, unset or read (each of those counts as two, as its value isn't followed). Not one
        whose every assignment is a temp path (`f=$TMPDIR/a.json; ...; f=$TMPDIR/b.json`)."""
        count, values = {}, {}
        for words, *_ in pieces:
            k = 0
            while k < len(words) and words[k] in command_words:
                k += 1
            words = words[k:]
            if words and all(SET.fullmatch(w) for w in words):
                names = [(m.group(1), 2 if w.startswith(m.group(1) + "+=") else 1, m.group(2))
                         for w in words if (m := SET.fullmatch(w))]
            elif len(words) > 1 and words[0] == "for":
                names = [(words[1], 1, None)]
            else:
                while words and SET.fullmatch(words[0]):
                    words = words[1:]
                name, args = self.head(words)
                # `export OUT` keeps OUT's value; `local OUT` (in a function) empties it
                names = [(re.split(r"\+?=", a)[0], 2, None) for a in args
                         if NAME.fullmatch(re.split(r"\+?=", a)[0])
                         and ("=" in a or name in ("unset", "local", "read"))
                         ] if name in DECLARES | {"read"} else []
            for name, n, value in names:
                count[name] = count.get(name, 0) + n
                values.setdefault(name, []).append(value)
        return {name for name, n in count.items() if n > 1
                and not all(v is not None and not v.startswith("$(…)")
                            and self.value(name, v, ANYWHERE, {}) == TEMP
                            for v in values[name])}

    def reach(self, cwd, cds, vars_, loops):
        """Every dir the shell may be in from cwd after cds (name, args). With no loop each runs
        at most once, in order, and may be skipped: one pass. With loops, any order and number:
        applied to every dir found until nothing new turns up, or ANYWHERE past CWD_MAX dirs (a
        relative cd in a loop). `cd -` is ANYWHERE: its OLDPWD can't be told."""
        if any(("$" in a or "…" in a) and self.cd(name, args, cwd, ANYWHERE, vars_)[0] != {TEMP}
               for name, args in cds for a in args):
            return ANYWHERE  # a variable's value where that cd runs can't be told here
        found = cwd
        if not loops:
            for name, args in cds:
                found = joined(found, self.cd(name, args, found, ANYWHERE, vars_)[0])
            return found
        for _ in range(CWD_MAX + 1):
            more = joined(found, *(self.cd(name, args, found, ANYWHERE, vars_)[0]
                                   for name, args in cds))
            if more == found:
                return found
            found = more
        return ANYWHERE

    def cd(self, name, args, cwd, prev, vars_):
        """(the cwds after a cd, pushd, popd or chdir that runs, and OLDPWD's). chdir is zsh's cd
        but no command in bash or sh (`bash -c 'chdir d'` stays put), pushd or popd on an empty
        stack fails, and zsh's `cd -2`, `cd +1` (a dir-stack entry) and `cd old new` (a
        substitution in the cwd) go where this can't follow: unknown, OLDPWD too. A third set
        holds the dirs it may fail in and stay: where its dir isn't there when the hook runs
        (and no mkdir made it), or is a temp dir this can't check (all but a mktemp one)."""
        if name != "cd":
            return ANYWHERE, ANYWHERE, NOWHERE
        dirs = [a for a in args if not a.startswith("-") or a == "-" or STACK_ENTRY.fullmatch(a)]
        dest = dirs[0] if dirs else "~"
        if STACK_ENTRY.fullmatch(dest) or len(dirs) > 1:
            return ANYWHERE, ANYWHERE, NOWHERE
        if dest == "-":
            return prev, cwd, NOWHERE
        new, stay = set(), set()
        for word, values in self.variants(dest, vars_):
            if values is None:
                return ANYWHERE, ANYWHERE, NOWHERE
            for c in cwd:  # a cd into a dir that isn't there fails, and the shell stays put
                if word is None:  # `cd "$D"` with D unset: `cd ""` stays, `cd $D` goes home
                    new |= {c, self.resolve("~", c, {}, new_ok=False)}  # both succeed
                    continue
                r = self.resolve(word, c, values, new_ok=False)
                new.add(r)
                real = self.resolve(word, c, values, new_ok=False, concrete=True)
                if (r == TEMP and real is UNKNOWN) or (real and not os.path.isdir(real)
                                                       and real not in self.made | self.chain_made):
                    stay.add(c)
        return joined(frozenset(new)), cwd, frozenset(stay)

    def head(self, words):
        """(command name, its args), through wrappers and their options."""
        i = 0
        while i < len(words) and os.path.basename(words[i]) in WRAPPERS:
            i += 1
            while i < len(words) and (words[i].startswith("-") or SET.fullmatch(words[i])
                                      or re.fullmatch(r"\d+(\.\d+)?[smhd]?", words[i])):
                i += 1
        if i >= len(words):
            return None, []
        return os.path.basename(words[i]), words[i + 1:]

    def tee(self, args, cwd, vars_):
        files, options = [], True
        for a in args:
            if options and a == "--":
                options = False
            elif options and a.startswith("--"):
                if "--append".startswith(a.split("=")[0]) and len(a) > 3:
                    return
            elif options and a.startswith("-") and len(a) > 1:
                if "a" in a[1:]:
                    return
            elif a != "-" and a not in PIPES:
                files.append(a)
        self.out += [(f, t) for f in files for t in self.targets(f, cwd, vars_)]

    @staticmethod
    def script(args):
        """The script word of `bash -c script` (also `-lc`, `-e -c`, `-o pipefail -c`): the
        first word after the options when one of them holds c; None otherwise."""
        c, i = False, 0
        while i < len(args):
            a = args[i]
            if a == "--":
                i += 1
                break
            if a in SHELL_ARG_OPTS:
                i += 2
                continue
            if a.startswith(("-", "+")) and len(a) > 1:
                letters = "" if a.startswith("--") else a[1:]
                c = c or (a[0] == "-" and "c" in letters)
                i += 1 + sum(letters.count(x) for x in "oO")  # `-euo pipefail`: o takes a word
                continue
            break
        return args[i] if c and i < len(args) else None

    def value(self, name, value, cwds, vars_):
        """What a variable set to value holds: a path (with WILD for each unknown part past its
        start, `log=out/run-$(date +%s).log`), TEMP or UNKNOWN; a Maybe of several when its
        variables have several values (variants()), UNSET among them where it is only one. A
        relative value stays relative: the shell joins it with the cwd where it is used, not
        where it was set."""
        if value.startswith("$(…)") and self.mktemp(name):
            return TEMP  # only an assignment from a substitution, for a name mktemp sets
        if not value or value == "$(…)":
            return UNKNOWN
        found = []  # one per variant of its variables (variants()) and per cwd
        for word, values in self.variants(value, vars_):
            if values is None:
                return UNKNOWN
            found += [UNSET] if word is None else [
                self.resolve(word, c, values, new_ok=False, pattern=True) for c in cwds]
        found = list(dict.fromkeys(found))
        if UNKNOWN in found or not found:
            return UNKNOWN
        v = found.pop()
        while found:  # several: a Maybe of each
            v = Maybe(found.pop(), v)
        return v

    def mktemp(self, name):
        """Whether the command sets name from $(mktemp ...)."""
        return bool(re.search(r"(^|[\s;&|])" + re.escape(name) + r"=[\"']?\$\(\s*mktemp\b",
                              self.raw))

    def variants(self, word, vars_):
        """[(word, vars)] for each value its variables may hold: each `for` variable's words put
        in the word, each Maybe's alternatives in vars. A variable that may be unset is "" where
        the word uses it as a part, and the whole word (`> "$OUT"`) is then None: an empty name
        writes nothing. Past LOOP_MAX combinations, [(None, None)] (unknown)."""
        out = [(word, vars_)]
        for n in dict.fromkeys(VAR.findall(word)):
            v = vars_.get(n)
            if not isinstance(v, (tuple, Maybe)):
                continue
            more = []
            for w, values in out:
                if w is None or "$" + n not in w:
                    more.append((w, values))
                elif isinstance(v, tuple):  # ("for", words)
                    more += [(re.sub(r"\$" + n + r"(?![A-Za-z0-9_])", lambda _: x, w), values)
                             for x in v[1]]
                else:
                    for alt in v.alternatives():
                        if isinstance(alt, tuple):
                            alt = UNKNOWN
                        whole = alt == UNSET and VAR.fullmatch(w) is not None
                        more.append((None if whole else w, {**values, n: EMPTY if alt == UNSET
                                                            else alt}))
            out = list({(w, id(values)): (w, values) for w, values in more}.values())
            if len(out) > LOOP_MAX:
                return [(None, None)]
        return out

    def targets(self, word, cwds, vars_):
        """What a target word may name: one resolve() answer per dir in cwds and per variant of
        its variables (variants()); none for a variant that writes nothing."""
        variants = self.variants(word, vars_)
        if variants == [(None, None)]:
            return [UNKNOWN]
        found = [self.resolve(w, c, values, physical=p) for w, values in variants if w is not None
                 for c in cwds for p in ((False, True) if ".." in w else (False,))]
        return [UNKNOWN] if UNKNOWN in found else list(dict.fromkeys(found))

    def prior(self, name, cwds, vars_):
        """What a variable holds before the command sets it: its value in this stream so far,
        else its environment value, else UNSET. PWD and OLDPWD are unknown (the env's are the
        hook's)."""
        if name in vars_:
            return vars_[name]
        if name in ("PWD", "OLDPWD"):
            return UNKNOWN
        if name in TEMP_VARS:
            return plain_tmpdir(self.env) if self.off else TEMP
        if name in self.env:
            return self.value(name, self.env[name], cwds, {})
        return UNSET

    def resolve(self, word, cwd, vars_, new_ok=True, pattern=False, concrete=False,
                physical=False):
        """The absolute path a target word names, TEMP, NEW or UNKNOWN. cwd may be TEMP or
        UNKNOWN too, after a cd this can't follow into a path. A relative word is TEMP in a temp
        cwd whatever its variables hold. A word with an unknown part (a variable, a
        substitution, a glob) after its start is judged by unseen(), each unknown part a `*`;
        one that starts with an unknown part, or any without new_ok, is UNKNOWN. With pattern
        (a variable's value), such a path comes back as it is, WILD and all. With concrete (to
        check a dir on disk), a temp path comes back as a path where it can ($TMPDIR as its
        value, when the hook's env has one); a mktemp variable or a temp cwd stays TEMP (it is
        there), and any other temp variable is UNKNOWN. With physical, a `..` after a link goes up
        from where the link leads, as the write itself does."""
        if len(word) > PATH_MAX or "\n" in word:
            return UNKNOWN  # no path: a script or text passed as a word
        m = VAR.match(word)
        if m and ((m.group(1) in TEMP_VARS and m.group(1) not in vars_ and not self.off)
                  or (m.group(1) in vars_ and vars_[m.group(1)] == TEMP)
                  or (m.group(1) == "PWD" and cwd == TEMP)):
            if m.group(1) in TEMP_VARS and climbs(word[m.end():]):
                return UNKNOWN  # where the sandbox's TMPDIR sits isn't known here
            if not concrete:
                return TEMP
            v = vars_.get(m.group(1))
            v = v if isinstance(v, str) and v.startswith("/") else self.env.get(m.group(1))
            if not (m.group(1) in TEMP_VARS and v):
                # mktemp made its dir; any other temp value (or TMPDIR, unset in the hook's own
                # env) can't be checked on disk
                return TEMP if self.mktemp(m.group(1)) else UNKNOWN
            word = v + word[m.end():]
        if cwd == TEMP and not pattern and not word.startswith(("$", "~", "/")):
            return TEMP

        def sub(m):
            name = m.group(1)
            v = vars_.get(name)
            if v == EMPTY:
                return ""
            if isinstance(v, str) and v:
                return v
            if name in vars_:
                return WILD
            if name == "PWD" and isinstance(cwd, str) and cwd:
                return cwd
            if name in TEMP_VARS and self.off:
                return plain_tmpdir(self.env)
            if name == "HOME" and self.env.get("HOME"):
                return self.env["HOME"]
            return WILD

        word = SPECIAL.sub(WILD, VAR.sub(sub, word))
        if word.startswith(WILD):
            return UNKNOWN  # the dir itself comes from an expansion
        if word == "~" or word.startswith("~/"):
            home = self.env.get("HOME")
            if not home:
                return UNKNOWN
            word = home + word[1:]
        if not word.startswith("/"):
            if pattern:  # a variable's value: placed where it is used
                return os.path.normpath(word) if word else UNKNOWN
            if cwd is UNKNOWN or cwd == TEMP:
                return cwd
            word = os.path.join(cwd, word)
        path = re.sub(r"^//+", "/", os.path.normpath(word))  # normpath keeps a leading `//`
        if WILD in path or re.search(r"[*?\[]", path):
            return path if pattern else self.unseen(path) if new_ok else UNKNOWN
        if physical and WILD not in word:
            path = os.path.realpath(word)
        return TEMP if temp_path(path, self.env) and not concrete else path

    def unseen(self, path):
        """For a path with unknown parts (WILD) or glob characters: the path itself when it
        exists as written (the lexer drops quotes, so `app/[id]/page.tsx` may be literal); TEMP
        when the part before the first unknown lies in a temp dir; NEW when no existing,
        non-empty regular file matches it (each unknown part a `*`, the rest literal), so the
        write can't empty one; UNKNOWN when one does, or past GLOB_MAX dir entries scanned (a
        glob from / can take seconds, past the shim's 4 s limit)."""
        if WILD not in path and os.path.lexists(path):
            return TEMP if temp_path(path, self.env) else path
        fixed = re.split(r"[\0*?\[]", path, maxsplit=1)[0]
        if temp_path(os.path.dirname(fixed) or "/", self.env):
            return TEMP
        pattern = "*".join(glob.escape(p) for p in path.split(WILD)) if WILD in path else path
        found, scanned = ["/"], 0
        parts = [p for p in pattern.split("/") if p]
        for k, part in enumerate(parts):  # glob.iglob, one level at a time, with a budget
            more = []
            for d in found:
                if not glob.has_magic(part):
                    if os.path.lexists(os.path.join(d, part)):
                        more.append(os.path.join(d, part))
                    continue
                try:
                    with os.scandir(d) as entries:
                        for e in entries:
                            scanned += 1
                            if scanned > GLOB_MAX:
                                return UNKNOWN
                            if (fnmatch.fnmatchcase(e.name, part)
                                    and (part.startswith(".") or not e.name.startswith("."))
                                    and (k == len(parts) - 1 or is_dir(e))):
                                more.append(os.path.join(d, e.name))
                except OSError:  # the dir itself can't be read
                    continue
            found = more
        return UNKNOWN if any(file_size(m) for m in found) else NEW

def is_dir(entry):
    """Whether a scandir entry is a dir, following links; False when that can't be told (a link
    loop, a target it can't search), as glob skips that entry alone."""
    try:
        return entry.is_dir()
    except OSError:
        return False


def joined(*sets):
    """The union of sets of possible cwds, or ANYWHERE past CWD_MAX of them."""
    out = frozenset().union(*sets)
    return ANYWHERE if len(out) > CWD_MAX else out


def plain(word):
    """Whether a word holds no expansion: no variable, substitution, backtick or glob."""
    return not ("$" in word or "…" in word or "`" in word or re.search(r"[*?\[]", word))


def raw_writes(command, env, off=False):
    """For a command the lexer can't read: whether its text may hold a truncating write to a
    file (not a /dev path, an fd or a temp dir) or a tee without -a."""
    tmpdir = not off and not SETS_TMPDIR.search(command)  # it means the sandbox's own
    for m in RAW_WRITE.finditer(command):
        word = m.group(2)
        if FD_TARGET.fullmatch(word) or word.startswith("/dev/"):
            continue
        t = re.match(r"\$(?:TMPDIR|\{TMPDIR\})", word)
        if t and tmpdir and not climbs(word[t.end():]):
            continue
        if word.startswith("/") and temp_path(word, env):
            continue
        return True
    return bool(RAW_TEE.search(command))


def may_write(command):
    """Whether the command may hold a truncating write: a `>` outside the HARMLESS forms, or a
    tee. False skips loading the lexer, the hook's main cost."""
    return "tee" in command or ">" in HARMLESS.sub(" ", command)


def key(kind, value):
    return hashlib.sha1(f"{kind}\0{value}".encode()).hexdigest()[:12]


def told(event, keys):
    """The keys whose marker sits in an errored Bash result of this session's transcript (a deny
    of this guard reached the model), or None when there is no transcript."""
    path = transcript_of(event)
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size == 0:
                return set()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                return {k for k in keys if marked(m, MARK.format(k))}
    except (OSError, TypeError):
        return None


def marked(m, marker):
    """Whether an errored result of a Bash call holds marker, which is how a deny is recorded. A
    call whose own row is gone (a compaction dropped it) counts, so no deny repeats forever."""
    for _, entry in lines_with(m, marker.encode()):
        for b in content(entry):
            if b.get("type") != "tool_result" or not b.get("is_error") or \
                    call_name(m, b.get("tool_use_id")) not in (None, "Bash"):
                continue
            c = b.get("content")
            texts = [c] if isinstance(c, str) else [
                x.get("text") for x in c if isinstance(x, dict)] if isinstance(c, list) else []
            if any(isinstance(t, str) and marker in t for t in texts):
                return True
    return False


def call_name(m, tool_id):
    """The tool of the call with this id, or None when no row holds it."""
    for _, entry in lines_with(m, str(tool_id).encode()):
        for b in content(entry):
            if b.get("type") == "tool_use" and b.get("id") == tool_id:
                return b.get("name")
    return None


def file_size(real):
    """The size of an existing, non-empty regular file, else None."""
    try:
        st = os.stat(real)
    except OSError:
        return None
    return st.st_size if stat.S_ISREG(st.st_mode) and st.st_size else None


def judge_bash(command, cwd, env, proof, size=file_size, lexer=None, off=False):
    """[(key, rule, what the reason names)] for the writes of a command that would be denied,
    before deny-once. proof(real, paths) is read_proof's answer for a target (True, False, or
    None when there is no transcript); size(real) is file_size or a stand-in (the replay's); off:
    the command runs outside the sandbox."""
    denies, unresolved = [], []
    try:
        writes = Writes(command, cwd, env, lexer or load_lexer(), off).out
    except ValueError:
        if raw_writes(command, env, off):
            denies.append((key("cmd", command), "bash-unparsed", None))
        writes = []
    for word, target in writes:
        if target == TEMP or target == NEW:
            continue
        if target is UNKNOWN:
            unresolved.append(word)
            continue
        if target.startswith(("/dev/", "/proc/")):
            continue
        real = os.path.realpath(target)
        n = size(real)
        if n is None or any(k == key("path", real) for k, *_ in denies):
            continue
        if proof(real, {target, real}) is False:
            denies.append((key("path", real), "bash-read-proof", (word, real, n)))
    if unresolved:
        denies.append((key("cmd", command), "bash-unresolved", unresolved))
    return denies


def bash(event):
    inp = event.get("tool_input") or {}
    command, off = inp.get("command"), inp.get("dangerouslyDisableSandbox") is True
    if not isinstance(command, str) or not may_write(command):
        return
    cwd = event.get("cwd") or os.getcwd()
    who = f"session={str(event.get('session_id'))[:8]}" + (
        f" agent={event['agent_id']}" if event.get("agent_id") else "")

    def proof(real, paths):
        p = read_proof(event, real, cwd, paths)
        if p is None:
            log(f"no-transcript {who} path={real}")
        return p

    denies = judge_bash(command, cwd, dict(os.environ), proof, off=off)
    if not denies:
        return
    seen = told(event, [k for k, *_ in denies])
    if seen is None:
        log(f"no-transcript {who} bash")
        return
    if all(k in seen for k, *_ in denies):
        log(f"pass bash-once {who} keys={','.join(k for k, *_ in denies)}")
        return
    parts, notes = [], []
    for k, rule, what in denies:
        if rule == "bash-read-proof":
            word, real, size = what
            word = word if word == real else f"{word} ({real})"
            parts.append(f"{word} exists ({size} bytes) and this session has not read it "
                         f"{MARK.format(k)}")
            notes.append(f"deny {rule} {who} size={size} path={real}")
        elif rule == "bash-unresolved":
            parts.append(f"{', '.join(what)} is a target the guard can't work out (a variable, a "
                         f"substitution, a glob or an unknown cwd) {MARK.format(k)}")
            notes.append(f"deny {rule} {who} key={k}")
        else:
            parts.append(f"this command holds a > or tee write the guard can't read "
                         f"{MARK.format(k)}")
            notes.append(f"deny {rule} {who} key={k}")
    for note in notes[1:]:
        log(note)
    deny("overwrite-guard: this Bash command would overwrite a file: " + "; ".join(parts) +
         ". A > or tee without -a empties the file first, replacing content you have not seen. "
         "Read the file first, append with >>, or write a new file. If the overwrite is "
         "intended, send the same command again: it passes the second time.",
         notes[0])


def main():
    event = json.load(sys.stdin)
    if event.get("tool_name") == "Bash":
        bash(event)
        return
    if event.get("tool_name") != "Write":
        return
    inp = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    raw = inp.get("file_path")
    if not isinstance(raw, str) or not raw:
        return
    target = os.path.realpath(os.path.join(cwd, raw))
    try:
        old = os.stat(target)
    except OSError:
        return
    if not stat.S_ISREG(old.st_mode) or old.st_size == 0:
        return
    who = f"session={str(event.get('session_id'))[:8]}" + (
        f" agent={event['agent_id']}" if event.get("agent_id") else "")

    paths = {os.path.abspath(os.path.join(cwd, raw)), target}
    proof = read_proof(event, target, cwd, paths)
    if proof is None:
        log(f"no-transcript {who} path={target}")
    elif not proof:
        deny(f"overwrite-guard: {raw} exists ({old.st_size} bytes) and this session has not "
             "read it, so this Write would replace content you have not seen. Read it first, "
             "or use Edit.",
             f"deny read-proof {who} size={old.st_size} path={target}")
        return

    new = len(str(inp.get("content") or "").encode())
    if old.st_size >= MIN_OLD and new < old.st_size * SHRINK:
        deny(f"overwrite-guard: this Write would shrink {raw} from {old.st_size} to {new} bytes. "
             "Use Edit to change part of it. If the shrink is intended, tell the user, then "
             "delete the file and Write it again.",
             f"deny shrink {who} old={old.st_size} new={new} path={target}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # no verdict: the shim denies a call that may overwrite a file
        log(f"error {type(e).__name__}: {e}")
        sys.exit(3)
