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
deep for json) is skipped and proves nothing. Any other failure allows the call (fail open) and is
logged to $XDG_STATE_HOME/dotclaude/overwrite-guard.log, as is every deny.

The search maps the transcript and jumps between occurrences of the file's basename and of the
matching tool_use ids, so a 100 MB transcript costs milliseconds. Recovery after the fact is
claude-file-history (bin/): Claude Code backs up a file before each tool write.

Bash (deny once). On 2026-11-11 a session replaced a tracked file with `cat > <path> <<EOF`, which
the Write rules never see. A Bash write that empties a file first is judged: the redirections
`>`, `>|`, `>!`, `&>` (and their `|`/`!` forms) and `>&` onto a word, with any fd, and each file
of a `tee` without -a/--append. Not `>>` or its forms, `<>`, or `>&2`. Its target is denied when
it is an existing, non-empty regular file with no read-proof (above), and passes when it lies in
a temp dir: spelled from $TMPDIR, set from $(mktemp), or under /tmp/claude-*, /tmp/claude or
/private/tmp/claude (the sandbox's TMPDIR and the scratchpad). Plain /tmp is judged. No shrink
rule: the new size can't be known.
  Commands are read with excluded_guard.py's ShellLexer (zsh's words and operators), loaded by
  path: heredoc bodies are skipped, quotes removed, and each subshell, $(...) and backtick body
  read too, as is a `bash -c 'script'` with no expansion (3 deep). $((...)) is read as 0. A
  literal `cd` is followed in order; a cd it can't follow, pushd or popd makes the cwd unknown,
  and a subshell or substitution starts at the event's cwd only when the command holds no cd. A
  variable set in the command to a literal path is that path; $HOME is the env's.
  A target it can't work out (a variable, a substitution, a glob, a relative path in an unknown
  cwd) is denied once per command (rule bash-unresolved), and a command the lexer can't read is
  denied once when its raw text shows a truncating write or a tee (bash-unparsed): Hayden's pick,
  2026-12-02, fail toward a deny once, not an allow.
  Deny once: each reason carries a marker per key, `[overwrite-guard bash <sha1[:12]>]`, keyed
  by the file's real path (one deny per file per session) or by the command (unresolved,
  unparsed). A call passes when every key it would deny sits in an earlier tool_result of the
  transcript, which is where Claude Code records a deny's reason. There is no state file: when
  two hooks deny one call Claude Code shows one reason, and with the marker alone a swallowed
  reason is shown on the next try instead of lost. No transcript allows (logged no-transcript).
  Cost: the shim and may_write() skip python, then the lexer, when no `>` is left once appends,
  fd duplications and /dev/null are cut. Measured in a sandboxed shell: 19 ms for a command with
  no write, 90 ms past the shim, about 150 ms through the lexer (excluded_guard.py's load).
  Known limits (accidents, not an adversary, are the target): Python's open(p, "w") or
  write_text, cp, mv, dd of=, sed -i, truncate, install and git checkout write files unseen; so
  do a heredoc or pipe fed to a shell (`bash <<EOF`), eval, aliases, functions, script files and
  a `bash -c` script holding an expansion. A single-quoted '$x' target reads as a variable.
"""
import fnmatch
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
            named = b.get("name") == "Bash" and names_path(
                str(inp.get("command") or ""), paths, entry.get("cwd") or cwd)
        if named:
            yield b["id"]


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
SET = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", re.S)
WRAPPERS = {"sudo", "doas", "env", "command", "builtin", "nohup", "time", "stdbuf", "nice",
            "ionice", "timeout", "exec", "noglob", "chronic"}
SHELLS = {"bash", "sh", "zsh"}
DEPTH = 3  # `bash -c` scripts nested this deep are read; deeper is unreadable
TEMP, UNKNOWN = "", None  # a target that is a temp path, or one this can't work out
# The raw-text fallback when the lexer can't read a command: a truncating redirection with its
# target word, or a tee.
RAW_WRITE = re.compile(r"(?<![<>&])(?:>[|!]?|&>[|!]?|>&[|!]?)(?![>&(|!])\s*(['\"]?)([^\s;&|<>()'\"]+)")
RAW_TEE = re.compile(r"(?:^|[\s;&|(])tee\b(?![^;&|\n]*\s(?:-[A-Za-z]*a|--append)\b)")
MARK = "[overwrite-guard bash {}]"
# The `>` forms that never truncate a file, cut before deciding whether to lex at all: appends,
# fd duplications and /dev/null. A command left with no `>` and no tee is skipped.
HARMLESS = re.compile(r"[0-9&]*>>[|!&]?|[0-9]*[<>]&[0-9-]+|[0-9&]*>[|!]?\s*/dev/null\b|<>")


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
        def expansion(self):
            m = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}").match(self.s, self.i)
            if m:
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
    """Whether an absolute path lies in a temp dir: a TEMP_ROOTS dir or below it."""
    roots = (env or {}).get(TEMP_ROOTS_ENV)
    roots = roots.split(":") if roots else TEMP_ROOTS
    path = os.path.normpath(path)
    for real in {path, os.path.realpath(path)}:
        d = real
        while d not in ("/", ""):
            if any(fnmatch.fnmatchcase(d, r) for r in roots):
                return True
            d = os.path.dirname(d)
    return False


class Writes:
    """The truncating writes of one Bash command, as [(word, target)]: target is an absolute path,
    TEMP for a temp one, or UNKNOWN. Raises ValueError when the lexer can't read the command."""

    def __init__(self, command, cwd, env, lexer):
        self.raw, self.env, self.lexer, self.out = command, env, lexer, []
        self.read(command, cwd, {}, 0)

    def read(self, command, cwd, vars_, depth):
        Lexer, Op, redirects, _ = self.lexer
        try:
            lex = Lexer(command)
            top = lex.command()
        except ValueError:
            lex = Lexer(strip_arithmetic(command))
            top = lex.command()
        moved = self.stream(top, cwd, vars_, depth)
        for sub in lex.subs:  # a subshell or substitution: its cwd is known if no cd came first
            self.stream(sub, None if moved else cwd, dict(vars_), depth)

    def stream(self, tokens, cwd, vars_, depth):
        """Walk one token stream piece by piece; True when a cd, pushd or popd ran in it."""
        _, Op, redirects, command_words = self.lexer
        moved, words, redirs, i = False, [], [], 0
        pieces = []
        while i < len(tokens):
            t = tokens[i]
            i += 1
            if not isinstance(t, Op):
                words.append(t)
            elif t in redirects:
                if i < len(tokens) and not isinstance(tokens[i], Op):
                    redirs.append((t, tokens[i]))
                    i += 1
            else:
                pieces.append((words, redirs))
                words, redirs = [], []
        pieces.append((words, redirs))
        for words, redirs in pieces:
            for op, target in redirs:  # each redirection opens before the command runs
                if op in TRUNCATE and not (op.startswith(">&") and FD_TARGET.fullmatch(target)):
                    self.out.append((target, self.resolve(target, cwd, vars_)))
            k = 0
            while k < len(words) and words[k] in command_words:
                k += 1
            words = words[k:]
            if words and all(SET.fullmatch(w) for w in words):
                for w in words:
                    name, value = SET.fullmatch(w).groups()
                    vars_[name] = self.value(name, value, cwd, vars_)
                continue
            while words and SET.fullmatch(words[0]):  # `A=1 cmd`: for cmd only
                words = words[1:]
            name, args = self.head(words)
            if name == "cd":
                moved = True
                dest = next((a for a in args if not a.startswith("-")), "~")
                cwd = self.resolve(dest, cwd, vars_)  # TEMP or UNKNOWN carry on to relative targets
            elif name in ("pushd", "popd"):
                moved, cwd = True, None
            elif name == "tee":
                self.tee(args, cwd, vars_)
            elif name in SHELLS:
                script = self.script(args)
                if script is not None:
                    if depth >= DEPTH:
                        raise ValueError("bash -c nested too deep")
                    self.read(script, cwd, dict(vars_), depth + 1)
        return moved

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
            elif a != "-":
                files.append(a)
        self.out += [(f, self.resolve(f, cwd, vars_)) for f in files]

    @staticmethod
    def script(args):
        """The script word of `bash -c script` (also `-lc`, `-e -c`), or None."""
        for k, a in enumerate(args):
            if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
                rest = [w for w in args[k + 1:] if not w.startswith("-")]
                return rest[0] if rest else None
            if not a.startswith(("-", "+")):
                return None
        return None

    def value(self, name, value, cwd, vars_):
        """What a variable set to value holds: a path, TEMP or UNKNOWN."""
        if re.search(r"(^|[\s;&|])" + re.escape(name) + r"=[\"']?\$\(\s*mktemp\b", self.raw):
            return TEMP
        if value == "$(…)" or "…" in value:
            return UNKNOWN
        return self.resolve(value, cwd, vars_) if value else UNKNOWN

    def resolve(self, word, cwd, vars_):
        """The absolute path a target word names, TEMP, or UNKNOWN. cwd may be TEMP or UNKNOWN
        too, after a cd this can't follow into a path."""
        m = VAR.match(word)
        if m and (m.group(1) in TEMP_VARS or (m.group(1) in vars_ and vars_[m.group(1)] == TEMP)):
            return TEMP
        def sub(m):
            name = m.group(1)
            if name in vars_:
                v = vars_[name]
                if not v:
                    raise LookupError(name)
                return v
            if name == "HOME" and self.env.get("HOME"):
                return self.env["HOME"]
            raise LookupError(name)
        try:
            word = VAR.sub(sub, word)
        except LookupError:
            return UNKNOWN
        if "$" in word or "…" in word or "`" in word or re.search(r"[*?\[]", word):
            return UNKNOWN
        if word == "~" or word.startswith("~/"):
            home = self.env.get("HOME")
            if not home:
                return UNKNOWN
            word = home + word[1:]
        if not word.startswith("/"):
            if cwd is UNKNOWN or cwd == TEMP:
                return cwd
            word = os.path.join(cwd, word)
        path = os.path.normpath(word)
        return TEMP if temp_path(path, self.env) else path


def raw_writes(command, env):
    """For a command the lexer can't read: whether its text may hold a truncating write to a
    file (not a /dev path, an fd or a temp dir) or a tee without -a."""
    for m in RAW_WRITE.finditer(command):
        word = m.group(2)
        if FD_TARGET.fullmatch(word) or word.startswith(("/dev/", "$TMPDIR", "${TMPDIR}")):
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
    """The keys whose marker sits in a tool_result of this session's transcript (an earlier deny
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
    for _, entry in lines_with(m, marker.encode()):
        for b in content(entry):
            if b.get("type") != "tool_result":
                continue
            c = b.get("content")
            texts = [c] if isinstance(c, str) else [
                x.get("text") for x in c if isinstance(x, dict)] if isinstance(c, list) else []
            if any(isinstance(t, str) and marker in t for t in texts):
                return True
    return False


def bash(event):
    command = (event.get("tool_input") or {}).get("command")
    if not isinstance(command, str) or not may_write(command):
        return
    cwd = event.get("cwd") or os.getcwd()
    env = dict(os.environ)
    who = f"session={str(event.get('session_id'))[:8]}" + (
        f" agent={event['agent_id']}" if event.get("agent_id") else "")
    denies = []  # (key, rule, what the reason names)
    try:
        writes = Writes(command, cwd, env, load_lexer()).out
    except ValueError:
        if raw_writes(command, env):
            denies.append((key("cmd", command), "bash-unparsed", None))
        writes = []
    unresolved = []
    for word, target in writes:
        if target == TEMP:
            continue
        if target is UNKNOWN:
            unresolved.append(word)
            continue
        if target.startswith(("/dev/", "/proc/")):
            continue
        real = os.path.realpath(target)
        try:
            st = os.stat(real)
        except OSError:
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_size == 0:
            continue
        proof = read_proof(event, real, cwd, {target, real})
        if proof is None:
            log(f"no-transcript {who} path={real}")
        elif not proof and all(k != key("path", real) for k, *_ in denies):
            denies.append((key("path", real), "bash-read-proof", (word, real, st.st_size)))
    if unresolved:
        denies.append((key("cmd", command), "bash-unresolved", unresolved))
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
    except Exception as e:  # fail open: a broken guard must never block a Write
        log(f"error {type(e).__name__}: {e}")
