"""PreToolUse(Bash) check for gh calls that publish text; hooks/gh-publish-check.sh runs it.

A publishing call is `gh pr create|new|edit|comment|review|merge|close`, `gh issue
create|new|edit|comment|close`, or `gh api` (any endpoint). Every other gh form gets no output.
For each publishing call in a Bash command (through chains, `cd x &&`, wrappers, substitutions
and literal `bash -c` scripts, read with hooks/bash_words.py), three checks:

1. Files the call reads: `-F/--body-file`, `--recover`, `-T/--template` (pr create only; issue
   create's -T names a template), api `--input`, and api `-F/--field key=@path`. Each resolves
   against the call's cwd, and passes only when its realpath lies under a write root and off
   the sandbox's read denies. The write roots (write_roots) are the realpath of
   $CLAUDE_PROJECT_DIR (ignored when unset, empty, relative, `/` or the passwd home itself)
   and of /tmp/claude-<uid> (the sandbox's $TMPDIR and the scratchpad live there; on macOS its
   realpath is under /private/tmp): gh runs outside the sandbox, so a file the session could
   never have written, a symlink in the project pointing out of it included, is refused. The
   read denies are filesystem.denyRead of the user and managed settings plus policy.toml's
   [protect] read_denied. A file that isn't regular, is over FILE_MAX or can't be read is
   refused too, and a settings or policy file that won't parse denies, since skipping it would
   drop its list. `-` is stdin: the
   heredoc or here-string written on the gh call itself is read, anything else (a pipe, a `<
   file`) denies.
2. Private denylists. The index is <passwd home>/.config/dotclaude/gh-denylists, never moved by
   $HOME or $XDG_CONFIG_HOME (a project's settings can set those for a hook): one denylist path
   per line, `~/` for the passwd home, `#` comments and blank lines skipped. Each list has the
   same format, one entry per line, matched as a case-insensitive substring of every argument
   word (titles, bodies, comments, api fields, the endpoint), every file read, and every stdin
   body. A missing index turns this check off. An index that can't be read or decoded, or that
   names a list that is missing or can't be read, DENIES every publishing call. While a list is
   active, text this parser can't read also denies: an expansion, a substitution other than
   `$(cat <<'EOF' ... EOF)`, or an ANSI-C `$'...'` word (the endpoint is exempt). A deny never
   holds the matched word: it names the field, the line in that text, and the list's
   `<path>:<line>` (or the list's index line, when the list's own path holds an entry).
3. GraphQL: `gh api graphql` ASKS when a field value, the --input or a read file holds the
   token `mutation`, or when one can't be read. A deny wins over an ask.

judge(event) returns ("deny" | "ask", reason) or None, for in-process callers:
hooks/practices_check.py stands down where this check denies, since when two PreToolUse hooks
deny one call Claude Code shows only the reason of the last to finish (2.1.319, measured).

The shim FAILS CLOSED for gh: if this module exits non-zero or prints something that isn't
JSON, it denies a command whose text has the word gh followed later by the word pr, issue or
api (`cd x && gh pr edit 5` included), and allows the rest. Stdlib only, and the syntax stays
3.9's.

Accepted limits (accidents, not an adversary, are the target): what bash_words can't read (a
gh run by xargs, eval, find -exec, or a `bash -c` script with an expansion is denied only when
its text names gh and a publishing word; a function, an alias or a script file isn't seen);
`gh alias` names; a body
gh builds itself (`--fill`, `--editor`, `--web`); a single-quoted `$X` or a `\\$` reads as an
expansion; an unquoted glob in a word is scanned as written. tests/setup/test_gh_publish_check.py
holds the cases.
"""
import json
import os
import re
import stat
import sys
import time

try:
    import tomllib
except ImportError:  # python3 < 3.11: policy.toml can't be read, so a file read denies
    tomllib = None

HERE = os.path.dirname(os.path.realpath(__file__))
INDEX = None  # tests patch it in process; None: <passwd home>/.config/dotclaude/gh-denylists
INDEX_REL = os.path.join(".config", "dotclaude", "gh-denylists")
# The repo's policy.toml, by this file's real path. $DELEGATION_POLICY is not honoured here: a
# project's settings can set it for a hook, and it would drop the [protect] lists.
POLICY = os.path.join(os.path.dirname(HERE), "skills", "delegation", "policy.toml")
# Same table as skills/delegation/scripts/delegation_common.py's MANAGED_SETTINGS.
MANAGED_SETTINGS = os.path.join(
    {"darwin": "/Library/Application Support/ClaudeCode"}.get(sys.platform, "/etc/claude-code"),
    "managed-settings.json")
# The dir that holds the sandbox's $TMPDIR and the scratchpad; tests patch it, and WRITE_ROOTS.
TMP_ROOT = f"/tmp/claude-{os.getuid()}"
WRITE_ROOTS = None  # None: write_roots() computes them
FILE_MAX = 1 << 20  # a file gh would post; GitHub caps a body at 65536 characters
LIST_MAX = 1 << 20  # the index, and each list
CMD_MAX = 64 << 10  # practices_check.py's CMD_MAX: a longer command can outlast the 5 s kill
SHOWN = 8  # problems listed in one deny
TAG = "[gh-publish]"

GH_WORD = re.compile(r"(?<![\w.-])gh(?![\w-])")
# Unread text (a launcher's words, a shell script this can't read) that may run a publishing gh.
HIDDEN = re.compile(r"(?<![\w.-])gh(?![\w-]).*?(?<![\w-])(?:api|create|new|edit|comment|review"
                    r"|merge|close)(?![\w-])", re.S)
MUTATION = re.compile(r"\bmutation\b")
EXPANSION = re.compile(r"\$[A-Za-z_{(0-9@*#?!$]")
LAUNCHERS = {"eval", "xargs", "parallel", "find", "watch"}  # they run their words as a command

# The value-taking flags of each publishing form, {long: short or None}, as gh 2.89.0's `gh
# help <form>` lists them (FLAGS and INHERITED FLAGS); every other flag is a boolean. The test
# pins this to the installed gh. A bundle such as `-dF b.md` reads through it: d is a boolean,
# so b.md is F's value.
_PR_CREATE = {"--assignee": "-a", "--base": "-B", "--body": "-b", "--body-file": "-F",
              "--head": "-H", "--label": "-l", "--milestone": "-m", "--project": "-p",
              "--recover": None, "--reviewer": "-r", "--template": "-T", "--title": "-t",
              "--repo": "-R"}
_EDIT = {"--add-assignee": None, "--add-label": None, "--add-project": None, "--body": "-b",
         "--body-file": "-F", "--milestone": "-m", "--remove-assignee": None,
         "--remove-label": None, "--remove-project": None, "--title": "-t", "--repo": "-R"}
_COMMENT = {"--body": "-b", "--body-file": "-F", "--repo": "-R"}
VALUE_FLAGS = {
    ("pr", "create"): _PR_CREATE,
    ("pr", "edit"): dict(_EDIT, **{"--add-reviewer": None, "--base": "-B",
                                   "--remove-reviewer": None}),
    ("pr", "comment"): _COMMENT,
    ("pr", "review"): _COMMENT,
    ("pr", "merge"): {"--author-email": "-A", "--body": "-b", "--body-file": "-F",
                      "--match-head-commit": None, "--subject": "-t", "--repo": "-R"},
    ("pr", "close"): {"--comment": "-c", "--repo": "-R"},
    ("issue", "create"): {k: v for k, v in _PR_CREATE.items()
                          if k not in ("--base", "--head", "--reviewer")},
    ("issue", "edit"): _EDIT,
    ("issue", "comment"): _COMMENT,
    ("issue", "close"): {"--comment": "-c", "--duplicate-of": None, "--reason": "-r",
                         "--repo": "-R"},
    ("api",): {"--cache": None, "--field": "-F", "--header": "-H", "--hostname": None,
               "--input": None, "--jq": "-q", "--method": "-X", "--preview": "-p",
               "--raw-field": "-f", "--template": "-t"},
}
# The flags whose value is a file gh reads and posts (api's --field reads one only for @path).
FILE_FLAGS = {form: {"--body-file"} & set(flags) for form, flags in VALUE_FLAGS.items()}
FILE_FLAGS[("pr", "create")] = {"--body-file", "--template", "--recover"}
FILE_FLAGS[("issue", "create")] = {"--body-file", "--recover"}
FILE_FLAGS[("api",)] = {"--input"}
# Flags that shape the request or its output, never text GitHub shows: scanned for an entry, but
# an expansion in them (a jq `$var`) doesn't refuse the call.
UNSENT = {"--jq", "--template", "--cache", "--hostname", "--method", "--preview", "--header",
          "--match-head-commit"}
ALIASES = {"new": "create"}
PUBLISHING = {"pr": {"create", "edit", "comment", "review", "merge", "close"},
              "issue": {"create", "edit", "comment", "close"}}

_BASH_WORDS = []


def load_bash_words():
    """hooks/bash_words.py beside this file, loaded by its path and compiled from its source, as
    practices_check.py loads it: the hooks dir never joins sys.path, and no .pyc is read."""
    if not _BASH_WORDS:
        import importlib.util  # noqa: PLC0415
        path = os.path.join(HERE, "bash_words.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
            "bash_words", path))
        exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
        _BASH_WORDS.append(mod)
    return _BASH_WORDS[0]


def passwd_home():
    """The home in the passwd entry, never $HOME (copied from practices_check.py)."""
    try:
        import pwd  # noqa: PLC0415 (Unix only)
    except ImportError:
        return os.path.expanduser("~")
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return None


def read_plain(path, cap):
    """Up to cap bytes of a regular file; OSError for anything else, so a FIFO can't block
    (copied from practices_check.py)."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        return os.read(fd, cap)
    finally:
        os.close(fd)


class Unusable(Exception):
    """A settings, policy, index or list file that exists but can't be used: deny."""


# --- the sandbox's read denies (after delegation_common.sandbox_paths and path_conflict) ------

def _read_object(path, what):
    """The JSON object in a settings file; {} when it is missing or empty (the sandbox mounts
    /dev/null over a protected path a project lacks). One reread after 0.1 s, since Claude Code
    rewrites settings in place. Unusable for anything else. From delegation_common.read_object."""
    err = None
    for wait in (0, 0.1):
        if wait:
            time.sleep(wait)
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except FileNotFoundError:
            if err:
                break
            return {}
        except (OSError, ValueError) as e:  # a decode error is a ValueError
            err = f"unreadable {what} {path} ({type(e).__name__})"
            continue
        if not text.strip():
            continue
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError) as e:
            err = f"unreadable {what} {path} ({type(e).__name__})"
            continue
        if not isinstance(obj, dict):
            raise Unusable(f"{what} {path} is not a JSON object")
        return obj
    if err is None:
        return {}
    raise Unusable(err)


_DENIED = []


def read_denied():
    """The sandbox's denyRead roots from the user and managed settings, plus policy.toml's
    [protect] read_denied, each as its expanded path and its realpath (delegation_common's
    sandbox_paths, read side only). Unusable when one of those files can't be read."""
    if _DENIED:
        return _DENIED[0]
    home = passwd_home() or "/"
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home, ".claude")
    entries = []
    for path in (os.path.join(config, "settings.json"),
                 os.path.join(config, "settings.local.json"), MANAGED_SETTINGS):
        settings = _read_object(path, "settings file")
        try:
            fs = (settings.get("sandbox") or {}).get("filesystem") or {}
            entries += [p for p in fs.get("denyRead") or [] if isinstance(p, str)]
        except AttributeError:  # a sandbox or filesystem that isn't an object holds none
            continue
    try:
        with open(POLICY, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        raw = None
    except OSError as e:
        raise Unusable(f"unreadable policy file {POLICY} ({type(e).__name__})") from None
    if raw is not None:
        if tomllib is None:
            raise Unusable(f"policy file {POLICY} needs python3 3.11+ (tomllib) to read")
        try:
            protect = tomllib.loads(raw.decode("utf-8")).get("protect") or {}
            entries += [p for p in protect.get("read_denied") or [] if isinstance(p, str)]
        except (ValueError, AttributeError) as e:
            raise Unusable(f"unreadable policy file {POLICY} ({type(e).__name__})") from None
    roots = set()
    for p in entries:
        p = p.replace("{uid}", str(os.getuid()))
        p = os.path.normpath(home + p[1:] if p == "~" or p.startswith("~/") else p)
        roots |= {p, os.path.realpath(p)}
    _DENIED.append(sorted(roots))
    return _DENIED[0]


def write_roots():
    """The realpaths a file gh reads may lie under: $CLAUDE_PROJECT_DIR's (unless it is unset,
    empty, relative, / or the passwd home itself) and TMP_ROOT's."""
    if WRITE_ROOTS is not None:
        return WRITE_ROOTS
    roots = []
    project = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    if project.startswith("/"):
        real = os.path.realpath(project)
        home = passwd_home()
        if real != "/" and not (home and real == os.path.realpath(home)):
            roots.append(real)
    roots.append(os.path.realpath(TMP_ROOT))
    return roots


def path_conflict(path, roots):
    """The root that path's realpath is or lies under, or None (delegation_common's)."""
    p = os.path.realpath(path)
    for r in roots:
        if p == r or p.startswith(r.rstrip("/") + "/"):
            return r
    return None


# --- the denylists ----------------------------------------------------------------------------

class Entry:
    def __init__(self, key, where, index_line):
        self.key, self.where, self.index_line = key, where, index_line  # where: (path, line)


def index_path():
    if INDEX is not None:
        return INDEX
    home = passwd_home()
    return os.path.join(home, INDEX_REL) if home else None


def _lines(path, what):
    """The decoded lines of an index or list; None when the file is missing (an index only)."""
    try:
        raw = read_plain(path, LIST_MAX + 1)
    except (FileNotFoundError, NotADirectoryError):
        if what == "index":
            return None
        raise Unusable(f"the denylist {path} is missing") from None
    except OSError as e:
        raise Unusable(f"the denylist {what} {path} can't be read ({e.strerror or e})") from None
    if len(raw) > LIST_MAX:
        raise Unusable(f"the denylist {what} {path} is over {LIST_MAX} bytes")
    try:
        return raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise Unusable(f"the denylist {what} {path} isn't UTF-8") from None


def _wanted(lines):
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if s and not s.startswith("#"):
            yield n, s


_LISTS = []


def denylist():
    """(index path, [Entry]) for the lists the index names; [] entries when there is no index.
    Unusable when the index or a list it names fails."""
    if _LISTS:
        return _LISTS[0]
    index = index_path()
    lines = _lines(index, "index") if index else None
    entries = []
    home = passwd_home()
    for n, name in _wanted(lines or ()):
        if (name == "~" or name.startswith("~/")) and home:
            name = home + name[1:]
        if not name.startswith("/"):
            raise Unusable(f"line {n} of the denylist index {index} isn't an absolute path")
        for k, entry in _wanted(_lines(name, "list")):
            entries.append(Entry(entry.casefold(), (name, k), n))
    _LISTS.append((index, entries))
    return _LISTS[0]


def holds_entry(text, entries):
    folded = text.casefold()
    return any(e.key in folded for e in entries)


def first_hit(text, entries):
    """(line number in text, Entry) for the first entry text holds, or None. An unquoted
    heredoc joins a backslash-newline, so that joined form is searched too."""
    for variant in (text, text.replace("\\\n", "")) if "\\\n" in text else (text,):
        folded = variant.casefold()
        for e in entries:
            j = folded.find(e.key)
            if j >= 0:
                return folded.count("\n", 0, j) + 1, e
    return None


# --- reading the command ----------------------------------------------------------------------

class Call:
    """One gh call: its args, the cwd it runs in (None when a cd can't be followed), the text of
    each substitution in its args ([] per word, None when they can't be mapped), and what its
    stdin gets: [(text, readable)] from its own heredocs and here-strings, or piped."""

    def __init__(self, args, cwd, substs, stdin, piped):
        self.args, self.cwd, self.substs, self.stdin, self.piped = args, cwd, substs, stdin, piped


def quoted_heredocs(text, bw):
    """Whether every heredoc operator in text quotes its delimiter, so no body expands."""
    return all(m.group(2) is not None or m.group(3) is not None or "\\" in m.group(0)
               for m in bw.HEREDOC.finditer(text))


def doc_readable(body, quoted):
    return quoted or not ("$" in body or "`" in body)


def cat_heredoc(body, bw):
    """The text `$(cat <<'EOF' ... EOF)` prints, or None for any other substitution."""
    docs = []
    try:
        segs = [s for s in bw._split(bw.prepass(body, [], docs)) if s[0] == "words"]
    except ValueError:
        return None
    if len(segs) != 1 or len(docs) != 1:
        return None
    _, words, n, feeds = segs[0]
    if words != ["cat"] or n or feeds != [None]:
        return None
    return docs[0] if doc_readable(docs[0], quoted_heredocs(body, bw)) else None


def gh_calls(command, cwd, bw, out, unread, depth=0, stack=()):
    """Append a Call to out for each gh call in command, and to unread the text of each launcher
    or shell script that names gh but can't be read. Mirrors bash_words.calls(): a cd, pushd and
    popd are followed, a subshell's ends at its `)`, and each substitution body and literal
    `bash -c` script is read from the cwd in force where it sits. Raises ValueError when the
    command can't be parsed."""
    if depth > bw.NEST_MAX:
        raise ValueError(f"substitutions nested over {bw.NEST_MAX} deep")
    bodies, docs, outer = [], [], []
    k = kd = 0
    piped = False
    stack = None if stack is None else list(stack)
    quoted = quoted_heredocs(command, bw)
    for kind, words, n, feeds in bw._split(bw.prepass(command, bodies, docs)):
        if kind == "|":
            piped = True
            continue
        if kind == "(":
            outer.append((cwd, stack))
            continue
        if kind == ")":
            cwd, stack = outer.pop() if outer else (cwd, stack)
            continue
        mine, k = bodies[k:k + n], k + n
        for body in mine:
            gh_calls(body, cwd, bw, out, unread, depth + 1, stack)
        stdin = []
        for f in feeds:
            if f is None:
                body = docs[kd] if kd < len(docs) else ""
                kd += 1
                stdin.append((body, doc_readable(body, quoted)))
            else:
                stdin.append((f, not unreadable(f)))
        was_piped, piped = piped, False
        if not words:
            continue
        dirs = []
        name, args, _ = bw.command_words(words, {"gh"} | bw.SHELLS | LAUNCHERS, dirs)
        if name == "cd":
            cwd = bw.cd_target(args, cwd)
            continue
        if name in ("pushd", "popd"):
            cwd, stack = bw.dir_stack(name, args, cwd, stack)
            continue
        here = cwd
        for d in dirs:
            here = bw.cd_target([d], here) if not d.startswith("-") else None
        if name in bw.SHELLS:
            script = bw.shell_script(args)
            if script is not None:
                gh_calls(script, here, bw, out, unread, depth + 1, ())
                continue
            unread.append(" ".join(args))
            if bw.reads_stdin(args):
                unread += [t for t, _ in stdin]
            continue
        if name in LAUNCHERS:
            unread.append(" ".join(args))
            continue
        if name != "gh":
            continue
        substs = None
        if sum(w.count(bw.SUBST) for w in words) == n:
            it = iter(mine[sum(w.count(bw.SUBST) for w in words[:len(words) - len(args)]):])
            substs = [[next(it) for _ in range(a.count(bw.SUBST))] for a in args]
        out.append(Call(args, here, substs, stdin, was_piped))
    for body in bodies[k:]:
        gh_calls(body, cwd, bw, out, unread, depth + 1, stack)


def unreadable(text):
    """Whether text still holds something the shell would expand."""
    return bool(EXPANSION.search(text)) or any(p in text for p in (
        "%SUBST%", "%ANSI%", "%ARITH%"))


def form_of(args):
    """((group, sub) or ("api",), [(index, word)] after it), or None for a form that publishes
    nothing. A -R/--repo before the subcommand is dropped."""
    out, i = [], 0
    while i < len(args) and len(out) < 2:
        a = args[i]
        if a in ("-R", "--repo"):
            i += 2
            continue
        if a.startswith("--repo=") or (a.startswith("-R") and len(a) > 2):
            i += 1
            continue
        if not a.startswith("-"):
            out.append(a)
            if a == "api":
                break
        i += 1
    if out[:1] == ["api"]:
        return ("api",), list(enumerate(args))[i + 1:]
    if len(out) < 2 or out[0] not in PUBLISHING:
        return None
    sub = ALIASES.get(out[1], out[1])
    if sub not in PUBLISHING[out[0]]:
        return None
    return (out[0], sub), list(enumerate(args))[i:]


def parse_flags(words, value):
    """pflag's reading of [(index, word)]: ([(long flag, value, index of the value's word)],
    [(index, positional word)]). --flag value, --flag=value, -f value, -fvalue, -f=value and
    bundles (-dF x, -dFx, -dF=x) are read through value ({long: short}); `--` ends the flags."""
    shorts = {s[1]: long_ for long_, s in value.items() if s}
    opts, pos, i = [], [], 0
    while i < len(words):
        k, a = words[i]
        if a == "--":
            pos += words[i + 1:]
            break
        if a.startswith("--"):
            name, eq, v = a.partition("=")
            if name in value and not eq and i + 1 < len(words):
                i += 1
                opts.append((name, words[i][1], words[i][0]))
            else:
                opts.append((name, v if eq else None, k))
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                c = a[j]
                if c in shorts:
                    rest = a[j + 1:]
                    if rest:
                        opts.append((shorts[c], rest[1:] if rest.startswith("=") else rest, k))
                    elif i + 1 < len(words):
                        i += 1
                        opts.append((shorts[c], words[i][1], words[i][0]))
                    break
                if a[j + 1:j + 2] == "=":  # -d=true: the rest is the boolean's value
                    break
                j += 1
        else:
            pos.append((k, a))
        i += 1
    return opts, pos


# --- judging one call -------------------------------------------------------------------------

class Verdict:
    def __init__(self, entries, index):
        self.entries, self.index = entries, index
        self.denies, self.asks = [], []

    def safe(self, s):
        """s, or a stand-in when s itself holds a denylist entry (a path or a field key)."""
        return "(a name that holds a denylist entry)" if holds_entry(s, self.entries) else s

    def at(self, e):
        path, line = e.where
        if holds_entry(path, self.entries):
            return f"the list on line {e.index_line} of {self.index}, its line {line}"
        return f"{path}:{line}"


def resolve(call, k, text, bw):
    """text (the word at k, or part of it) with each `$(cat <<'EOF' ...)` replaced by what it
    prints; other substitutions stay as placeholders, so unreadable() sees them."""
    if bw.SUBST not in text or call.substs is None:
        return text
    word = call.args[k]
    skip = word[:len(word) - len(text)].count(bw.SUBST) if word.endswith(text) else 0
    parts = text.split(bw.SUBST)
    bodies = call.substs[k][skip:]
    out = [parts[0]]
    for n, part in enumerate(parts[1:]):
        printed = cat_heredoc(bodies[n], bw) if n < len(bodies) else None
        out.append((bw.SUBST if printed is None else printed) + part)
    return "".join(out)


def check_text(v, label, text, readable):
    """Scan one text: a denylist hit, or (while a list is active) text that can't be read."""
    if not v.entries:
        return
    hit = first_hit(text, v.entries)
    if hit:
        v.denies.append(f"{label}, line {hit[0]}, matches the entry at {v.at(hit[1])}")
    elif not readable:
        v.denies.append(f"{label} is built by an expansion or substitution this check can't "
                        "read while denylists are active: write the text to a file and pass "
                        "its path")


def read_file(v, call, label, path_word):
    """The text of a file the call reads, or None after recording why it is refused."""
    if unreadable(path_word):
        v.denies.append(f"{label} names a path built by an expansion: write the path out")
        return None
    path = path_word
    if path == "~" or path.startswith("~/"):
        path = (passwd_home() or "/") + path[1:]
    elif path.startswith("~"):
        v.denies.append(f"{label} names another user's home: write the path out")
        return None
    if not path.startswith("/"):
        if call.cwd is None:
            v.denies.append(f"{label} is relative, and a cd before it can't be followed: "
                            "write an absolute path")
            return None
        path = os.path.join(call.cwd, path)
    shown = v.safe(path)
    try:
        root = path_conflict(path, read_denied())
    except Unusable as e:
        v.denies.append(f"{label}: the sandbox's read denies can't be checked ({e})")
        return None
    if root:
        v.denies.append(f"{label} ({shown}) lies under the sandbox read deny {v.safe(root)}")
        return None
    if not path_conflict(path, write_roots()):
        v.denies.append(f"{label} ({shown}) lies outside the project and the session's temp "
                        "dir: copy the body into the project or $TMPDIR and pass that path")
        return None
    try:
        raw = read_plain(os.path.realpath(path), FILE_MAX + 1)
    except OSError as e:
        v.denies.append(f"{label} ({shown}) can't be read ({e.strerror or e})")
        return None
    if len(raw) > FILE_MAX:
        v.denies.append(f"{label} ({shown}) is over {FILE_MAX} bytes")
        return None
    return raw.decode("utf-8", "replace")


def file_read(v, call, name, value, k, bw):
    """(label, text, readable) for a flag whose value names a file or `-` (stdin), or None when
    the read is refused (recorded in v). api's `-F key=@path` gives the key in the label."""
    key, target = "", value
    if name == "--field":
        key, _, target = value.partition("=")
        target = target[1:]
    label = f"`{name} {v.safe(key)}`" if key else f"`{name}`"
    if target == "-":
        if not call.stdin:
            v.denies.append(f"{label} reads stdin, which this check reads only from a heredoc "
                            "on the gh call itself: write the body to a file and pass its path")
            return None
        text, readable = call.stdin[-1]  # the last redirection is the one stdin gets
        return f"{label} (stdin)", text, readable
    text = read_file(v, call, label, resolve(call, k, target, bw))
    return None if text is None else (f"{label} ({v.safe(target)})", text, True)


def judge_call(v, call, bw):
    form, words = form_of(call.args)
    opts, pos = parse_flags(words, VALUE_FLAGS[form])
    api = form == ("api",)
    endpoint = resolve(call, pos[0][0], pos[0][1], bw) if api and pos else None
    graphql = endpoint is not None and (unreadable(endpoint) or endpoint.lstrip("/") == "graphql"
                                        or endpoint.endswith("/graphql"))
    query = []  # (text, readable) of each field and input, for the graphql check
    for name, value, k in opts:
        if value is None or name == "--repo":  # where it goes, never what it says
            continue
        if name in FILE_FLAGS[form] or (
                api and name == "--field" and value.partition("=")[2][:1] == "@"):
            got = file_read(v, call, name, value, k, bw)
            if got:
                check_text(v, *got)
                query.append(got[1:])
            continue
        text = resolve(call, k, value, bw)
        label = f"`{name}`"
        if api and name in ("--field", "--raw-field"):
            label = f"field `{v.safe(value.partition('=')[0])}`"
            query.append((text, not unreadable(text)))
        check_text(v, label, text, name in UNSENT or not unreadable(text))
    for n, (k, word) in enumerate(pos):
        text = resolve(call, k, word, bw)
        first = api and n == 0
        check_text(v, "the endpoint" if first else f"argument {n + 1}", text,
                   first or not unreadable(text))
    if graphql:
        if any(MUTATION.search(t) for t, _ in query):
            v.asks.append("This `gh api graphql` call sends a mutation, which writes to GitHub")
        elif any(not ok for _, ok in query):
            v.asks.append("This `gh api graphql` call's query can't be read, so it may be a "
                          "mutation, which writes to GitHub")


def publishing(call):
    return form_of(call.args) is not None


def deny_reason(problems):
    shown = problems[:SHOWN]
    more = len(problems) - len(shown)
    return (f"{TAG} This gh call would publish text this check refuses. Fix each and resend:\n"
            + "\n".join(f"- {p}" for p in shown)
            + (f"\n- and {more} more" if more > 0 else ""))


def judge(event):
    """("deny" | "ask", reason) for a Bash event whose command has a publishing gh call that
    fails a check, else None."""
    if event.get("tool_name") not in (None, "Bash"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(command, str) or not GH_WORD.search(command):
        return None
    if len(command) > CMD_MAX:
        return "deny", (f"{TAG} This command names gh and is over {CMD_MAX} characters, too long "
                        "to check in time: write any body to a file and pass its path.")
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    bw = load_bash_words()
    calls, unread = [], []
    try:
        gh_calls(command, cwd, bw, calls, unread)
    except (ValueError, RecursionError) as e:
        return "deny", (f"{TAG} This command names gh but can't be parsed ({type(e).__name__}), "
                        "so its gh calls can't be checked.")
    hidden = [t for t in unread if HIDDEN.search(t)]
    calls = [c for c in calls if publishing(c)]
    if not calls and not hidden:
        return None
    try:
        index, entries = denylist()
    except Unusable as e:
        return "deny", f"{TAG} The private denylists can't be read, so no gh call publishes: {e}."
    v = Verdict(entries, index)
    if hidden:
        v.denies.append("a gh call runs through a launcher or a shell script this check can't "
                        "read (xargs, eval, find -exec, a `bash -c` with an expansion, a script "
                        "on stdin): run gh directly")
    for call in calls:
        judge_call(v, call, bw)
    if v.denies:
        return "deny", deny_reason(v.denies)
    if v.asks:
        return "ask", f"{TAG} " + "; ".join(dict.fromkeys(v.asks)) + "."
    return None


def output(verdict):
    decision, reason = verdict
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    verdict = judge(event) if isinstance(event, dict) else None
    if verdict:
        print(json.dumps(output(verdict)))


if __name__ == "__main__":
    main()
