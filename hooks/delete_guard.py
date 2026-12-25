"""PreToolUse(Bash) guard for deletes that run outside the sandbox; hooks/delete-guard.sh runs it.

Inside the sandbox a delete can only reach the working directory and $TMPDIR. A command run with
dangerouslyDisableSandbox can reach everything, and its variables can mean something else:
$TMPDIR is the sandbox's own directory only inside the sandbox, and plain /tmp outside it, so
there `rm -rf "$TMPDIR"/x` aims at /tmp/x (2026-10-06). So, for a sandbox-off command only, a
delete (rm, rmdir, shred, unlink, or find with -delete or -exec/-execdir/-ok rm) is denied when
one of its paths

  - uses a variable the command didn't set before the delete (`X=...`, `export X=`, `for X in`,
    `read X`, `set --` for $1 and $@), or one whose value was built from such a variable
    (`D="$TMPDIR/x"`). HOME and USER count as set unless the command reassigns them;
  - uses an operator expansion (`${X:-/tmp}`, `${X%/*}`), whose result can differ from how it
    reads. `${X:?}` (bash stops on an empty X) and `${X[@]}` read as plain X;
  - would widen if a command substitution, a `read` line, or a variable holding one came back
    empty: to a directory (`"$HOME/$d"` becomes `$HOME/`), an absolute path (`"$d"/x` becomes
    `/x`), a bare glob (`"$d"/*` becomes `/*`) or `.`/`..`. A lone `"$d"` only empties the
    argument, and `"$d".txt` stays in the working directory, so neither widens;
  - starts with the output of a command other than plain mktemp (`"$(pwd)"`, `d=$(cd "$x" &&
    pwd); rm -rf "$d"`), which can name any directory, the checkout included. `${d:?}` doesn't
    help, since the output isn't empty, and a later assignment doesn't either, since it may not
    run (`[ -n "$d" ] || d=/a/b`). mktemp names a path it has just made, so
    `d=$(mktemp -d); rm -rf "$d"` passes, and so does output after a literal start
    (`/tmp/x-$(date +%s)`), which stays inside it;
  - is, after the command's own values, ~ and brace expansion, a catastrophic target: /, a
    top-level system directory, the home directory or one of its main trees (~/.claude, ~/code,
    ..., and a Windows home /mnt/c/Users/<name>; on macOS also /Users/<name>, /System, /Library,
    /Applications, /Volumes, /private and its tmp, var and etc, /opt/homebrew, and ~/Library,
    ~/Documents and the other home folders), or a glob matching everything directly inside
    one (`~/*`, `~/.*`, `/tmp/?*`; a narrower `/tmp/pytest-*` is ordinary cleanup);
  - is relative, by its value (`for f in *; do rm -rf "$f"`), after a `cd` into an untrusted or
    possibly empty path (`cd "$TMPDIR" && rm -rf ./*`) or into a catastrophic target.

A find that filters what it deletes (-name, -path, -mtime, ...) is held only to the untrusted
rule: `find ~/code -name __pycache__ -exec rm -rf {} +` is ordinary cleanup.

Replayed over three months of transcripts (42,092 sandbox-off Bash calls, 1,613 with a delete,
2026-09-24 to 2026-12-25), it denies 50, none of them the cleanup of a plain `d=$(mktemp -d)`.
A sandboxed command is never judged, and neither is any other command: normal rm runs without
prompts.

How it reads a command (hooks/bash_words.py, shared with practices_check.py): one quote-aware
pre-pass joins backslash-newline continuations, drops `#` comments, skips heredoc bodies, and
replaces each $(...), `...`, $((...)) and $'...' with a placeholder; then shlex splits the result
into simple commands. Accepted limits (accidents, not
an adversary, are the target): `xargs rm` (its paths come from stdin), a delete inside
`bash -c`, `eval`, a function or a script, a single-quoted '$X' (read as a variable: it can only
over-deny), a glob two levels down (`~/*/*`), an array assigned from an unset variable
(`a=($X)`) or a command substitution, more than 64 brace or loop values, a `)` inside `$(case ...)`,
and a value a loop gives a variable after the delete that uses it.

Fails closed: on an error or an unparsable command this module exits 3, and the shim then denies a
command that names a delete and passes any other. Errors, unparsable commands and denies are logged
to $XDG_STATE_HOME/dotclaude/delete-guard.log. Of 1,672 sandbox-off commands naming a delete in this
machine's transcripts (2026-12-21), none failed to parse.
"""
import importlib.util
import itertools
import json
import os
import re
import sys
import time


def load_bash_words():
    """hooks/bash_words.py beside this file, loaded by its path and compiled from its source.
    python3 -I leaves this file's dir off sys.path, and it stays off: a planted shlex.py there
    would run outside the sandbox when bash_words imports shlex. No cached .pyc is read."""
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "bash_words.py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location("bash_words",
                                                                                 path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
    return mod


bash_words = load_bash_words()
ASSIGN, SUBST = bash_words.ASSIGN, bash_words.SUBST
OUTPUT = "%OUTPUT%"  # the placeholder of a substitution that runs anything but mktemp
SUBSHELL = "%SUBSHELL%"  # the same for `$((a; b) | c)`, whose value is read as arithmetic's
SUBSTITUTION = re.compile(f"{SUBST}|{OUTPUT}")

DELETERS = {"rm", "rmdir", "shred", "unlink"}
STABLE = {"HOME", "USER"}
TAINT = object()      # a value built from something untrusted
EMPTYABLE = object()  # a lone command substitution or a read, which can come back empty
UNKNOWN = object()    # set by the command, value unknown (a for over a substitution)
APPEND = re.compile(r"([A-Za-z_]\w*)\+=(.*)", re.S)
VAR = re.compile(r"\$(?:\{([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*)|([0-9@*#?!-]))")
FIND_FILTERS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex",
                "-iregex", "-newer", "-mtime", "-mmin", "-user", "-size", "-empty"}
MAX_CANDIDATES = 64


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "delete-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


# --- Reading the command ----------------------------------------------------------------------
# bash_words.py has the pre-pass, the segment split and the wrapper walk.

def mark(body, plain):
    """The placeholder of a substitution: plain (SUBST or ARITH) when it runs mktemp and nothing
    else, which names a path it has just made (or prints nothing); OUTPUT or SUBSHELL otherwise,
    or when it won't parse."""
    other = OUTPUT if plain == SUBST else SUBSHELL
    try:
        names = [bash_words.command_words(words)[0] for words in bash_words.segments(body)]
    except ValueError:
        return other
    return plain if names and set(names) == {"mktemp"} else other


def segments(command):
    return bash_words.segments(command, mark)


def command_words(words):
    """(name, args, prefix assignments) of a simple command, through wrappers: an option's
    argument is skipped unless it names a deleter or find."""
    return bash_words.command_words(words, DELETERS | {"find"})


# --- Judging values ---------------------------------------------------------------------------

PLAIN_BRACE = re.compile(r"([A-Za-z_]\w*)(:?\?[^}]*|\[[^\]]*\])?")


def key_of(brace, name, special):
    """The variable a reference reads: $1, $@ map to #pos; ${X:?} and ${X[@]} read X."""
    if special:
        return "#pos" if special.isdigit() or special in "@*" else "$" + special
    if brace:
        m = PLAIN_BRACE.fullmatch(brace)
        return m.group(1) if m else re.match(r"[A-Za-z_]\w*|", brace).group()
    return name


def refs(text):
    """The variables text reads: (key, operator expansion?, guarded?) per reference. ${X:?} is
    guarded (bash stops on an empty X, so it can't widen a path), ${X?} isn't (bash stops only on
    an unset X) and reads as plain X; ${X[@]} reads the array X; any
    other operator (${X:-/tmp}, ${X%/*}) can come back other than it reads."""
    out = []
    for brace, name, special in VAR.findall(text):
        m = PLAIN_BRACE.fullmatch(brace) if brace else None
        out.append((key_of(brace, name, special), bool(brace) and not m,
                    bool(m and m.group(2) and m.group(2).startswith(":?"))))
    return out


def problem(text, state):
    """Why text can't be trusted as a path, or None."""
    why = untrusted(text, state)
    if why is None and starts_anywhere(text, state):
        return "the output of a command other than plain mktemp, which can name any directory"
    return why


def starts_anywhere(text, state):
    """Whether text's first part that can't be empty is output other than mktemp's, in any of
    its brace expansions."""
    for t in itertools.islice(braces(text), MAX_CANDIDATES):
        while t:
            m = VAR.match(t)
            key = key_of(*m.groups()) if m else None
            value = state["vars"].get(key)
            if t.startswith((OUTPUT, SUBSHELL)) or key in state["output"] or \
                    (m and (OUTPUT in m.group() or SUBSHELL in m.group())):
                return True
            if t.startswith(SUBST):
                t = t[len(SUBST):]
            elif m and can_be_empty(key, value) and not refs(m.group())[0][2]:  # not ${X:?}
                t = t[m.end():]
            else:
                break
    return False


def can_be_empty(key, value):
    """Whether a variable with this value (None when the command didn't set it) can be empty."""
    if value is None:
        return key not in STABLE
    return value is EMPTYABLE or value is TAINT or (isinstance(value, tuple) and "" in value)


def untrusted(text, state):
    """Why a variable or an empty substitution makes text unsafe as a path, or None."""
    vals = state["vars"]
    empty = []
    for key, operator, guarded in refs(text):
        if operator:
            return f"an expansion with an operator, ${{{key}...}}, whose result can differ from how it reads"
        if key.startswith("$") and key not in ("$$",):
            return f"{key}, which this command doesn't set"
        if key in STABLE and key not in vals:
            continue
        if key not in vals:
            if key == "#pos":
                return "a positional parameter ($1, $@) this command doesn't set"
            hint = " (outside the sandbox $TMPDIR is plain /tmp)" if key == "TMPDIR" else ""
            return f"${key}, which this command doesn't set{hint}"
        if vals[key] is TAINT:
            return (f"${key if key != '#pos' else '1'}, whose value was built from an untrusted "
                    "part (a variable this command doesn't set)")
        if vals[key] is EMPTYABLE and not guarded:
            empty.append(key)
    has_subst = SUBSTITUTION.search(text)
    if (empty or has_subst) and widens(text, empty, state):
        what = "a command substitution" if has_subst and not empty else \
            f"${empty[0]}, which holds a command substitution,"
        return f"{what} that can come back empty and widen this path to {residue(text, empty)!r}"
    return None


def residue(text, empty):
    """The path as it reads if every emptyable part comes back empty."""
    text = SUBSTITUTION.sub("", text)
    for key in empty:
        pat = r"\$(?:[0-9@*]|\{[0-9@*]\})" if key == "#pos" else \
            r"\$(?:\{%s(?:\?[^}]*)?\}|%s(?![A-Za-z0-9_]))" % (re.escape(key), re.escape(key))
        text = re.sub(pat, "", text)
    return text


def widens(text, empty, state):
    rest = residue(text, empty)
    if not rest:
        return False  # the argument itself becomes empty, which rm refuses
    starts_empty = SUBSTITUTION.match(text) or (empty and re.match(r"\$\{?(%s)(?![A-Za-z0-9_])" % "|".join(
        re.escape(k) if k != "#pos" else r"[0-9@*]" for k in empty), text))
    for cand in candidates(rest, state) or [rest]:
        first = cand.split("/")[0]
        if (cand.endswith("/") or (starts_empty and cand.startswith(("/", "~")))
                or first in (".", "..") or re.fullmatch(r"[*?.\[\]]*", os.path.basename(cand))
                or is_catastrophic(cand)):
            return True
    return False


def store(state, key, value, texts):
    """Set the variable key, built from texts. Once one of them starts with another command's
    output, key counts as output for the rest of the command: a later assignment may not run
    (`[ -n "$d" ] || d=...`, an else branch), or may end with its subshell."""
    if any(starts_anywhere(t, state) for t in texts):
        state["output"].add(key)
    state["vars"][key] = value


def value_of(text, state):
    """What an assignment stores: TAINT, EMPTYABLE, UNKNOWN, or the candidate values of its
    text."""
    if untrusted(text, state):
        return TAINT
    kinds = [state["vars"].get(k) for k, _, _ in refs(text)]
    has_subst = SUBSTITUTION.search(text)
    if (has_subst and not SUBSTITUTION.sub("", text)) or EMPTYABLE in kinds:
        return EMPTYABLE
    if has_subst or UNKNOWN in kinds:
        return UNKNOWN
    return tuple(candidates(text, state, expand_home=False)) or UNKNOWN


def candidates(text, state, expand_home=True):
    """Every value text can take with the command's known values, brace expansion and ~; empty
    when some part is unknown."""
    vals = state["vars"]
    options = [text]
    for _ in range(8):  # values can name other variables
        nxt = []
        for t in options:
            m = VAR.search(t)
            if not m:
                nxt.append(t)
                continue
            brace, name, special = m.groups()
            key = key_of(brace, name, special)
            if key in STABLE and key not in vals:
                values = [os.environ.get(key, "")]
            else:
                v = vals.get(key)
                if not isinstance(v, tuple):
                    return []
                values = list(v)
                if special and special.isdigit() and special != "0":
                    k = int(special) - 1
                    values = [v[k]] if k < len(v) else [""]
            nxt += [t[:m.start()] + x + t[m.end():] for x in values]
        options = nxt[:MAX_CANDIDATES]
    if any(VAR.search(t) for t in options):
        return []
    expanded = itertools.chain.from_iterable(map(braces, options))
    return [os.path.expanduser(b) if expand_home else b
            for b in itertools.islice(expanded, MAX_CANDIDATES)]


def braces(text):
    """Bash brace expansion of the simple comma form: `~/{code,vault}` -> two paths. Lazy: a
    JSON body can hold millions, and callers take MAX_CANDIDATES."""
    stack = [text]
    while stack:
        t = stack.pop()
        m = re.search(r"\{([^{},]*,[^{}]*)\}", t)
        if m:
            stack += [t[:m.start()] + part + t[m.end():]
                      for part in reversed(m.group(1).split(","))]
        else:
            yield t


# macOS's own top-level dirs, and the real paths behind /tmp, /var and /etc (links into /private,
# which normpath doesn't follow). Darwin only, so Linux's list stays as it was.
DARWIN_TOPS = {"/Users", "/Users/Shared", "/System", "/Library", "/Applications", "/Volumes",
               "/private", "/private/tmp", "/private/var", "/private/etc", "/sbin", "/cores",
               "/opt/homebrew"}
DARWIN_HOME_TREES = ("Library", "Desktop", "Documents", "Downloads", "Applications", "Pictures",
                     "Movies", "Music")


def catastrophic(platform=sys.platform):
    home = os.path.expanduser("~")
    tops = {"/", "/tmp", "/var", "/usr", "/etc", "/opt", "/bin", "/lib", "/boot", "/root",
            "/home", "/mnt", "/mnt/c", "/mnt/c/Users", "/srv", "/proc", "/sys", "/dev"}
    dirs = (".claude", ".config", ".local", ".local/share", ".local/state", ".ssh", "code",
            "dotclaude", "scratch", "vault", ".codex", ".cache")
    if platform == "darwin":
        tops |= DARWIN_TOPS
        dirs += DARWIN_HOME_TREES
    trees = {home} | {os.path.join(home, d) for d in dirs}
    return tops | trees


def is_catastrophic(target, platform=sys.platform):
    """A top-level or home tree itself (a Windows home, /mnt/c/Users/<name>, too; on macOS any
    /Users/<name>), or a glob that matches everything directly inside one (`~/*`, `~/.*`,
    `/tmp/?*`). A narrower glob (`/tmp/pytest-*`) is ordinary cleanup."""
    target = os.path.expanduser(target)
    if not target.startswith("/"):
        return False
    target = "/" + os.path.normpath(target).lstrip("/")
    if re.fullmatch(r"[*?.\[\]!]*", os.path.basename(target)):
        target = os.path.dirname(target) or "/"
    return (target in catastrophic(platform)
            or bool(re.fullmatch(r"/mnt/[a-z]/Users/[^/]+", target))
            or (platform == "darwin" and bool(re.fullmatch(r"/Users/[^/]+", target))))


# --- The walk ---------------------------------------------------------------------------------

def judge(command):
    """None to allow, or (reason, note) to deny."""
    # cwd: None (unchanged or unknown), TAINT, or a known path. $_ (the last argument) is set.
    # output: the variables that ever held a path from a command other than mktemp (store).
    state = {"vars": {"_": UNKNOWN}, "cwd": None, "output": set()}
    for words in segments(command):
        # An append may not run, so it only marks its variable and leaves its values alone.
        for m in filter(None, map(APPEND.fullmatch, words)):
            if starts_anywhere(f"${{{m.group(1)}}}{m.group(2)}", state):
                state["output"].add(m.group(1))
        name, args, prefix = command_words(words)
        if name is None:  # a pure assignment persists; a prefix one doesn't reach its command
            for var, val in prefix:
                store(state, var, value_of(val, state), [val])
            continue
        vals = state["vars"]
        if name in ("export", "local", "declare", "readonly", "typeset"):
            for a in args:
                m = ASSIGN.match(a)
                if m:
                    store(state, m.group(1), value_of(m.group(2), state), [m.group(2)])
            continue
        if name == "for" and args:
            items = args[2:] if len(args) > 1 and args[1] == "in" else ["$@"]
            store(state, args[0], loop_value(items, state), items)
            continue
        if name == "set" and args and (args[0] == "--" or not args[0].startswith(("-", "+"))):
            items = args[1:] if args[0] == "--" else args
            value = loop_value(items, state)
            if value is UNKNOWN and any(value_of(w, state) is EMPTYABLE or SUBSTITUTION.search(w)
                                        for w in items):
                value = EMPTYABLE  # `set -- $(cmd)` leaves $1 empty when cmd prints nothing
            store(state, "#pos", value, items)
            continue
        if name in ("read", "mapfile", "readarray"):
            for a in args:
                if re.fullmatch(r"[A-Za-z_]\w*", a):
                    vals[a] = EMPTYABLE  # a blank line reads as empty
            continue
        if name in ("cd", "pushd"):
            state["cwd"] = cd_target(args, state)
            continue
        filtered = False
        if name in DELETERS:
            paths = [a for a in args if not a.startswith("-") or a == "-"]
        elif name == "find" and deletes(args):
            paths = find_roots(args)
            filtered = any(a in FIND_FILTERS for a in args)
        else:
            continue
        verdict = check(name, paths, state, filtered)
        if verdict:
            return verdict
    return None


def cd_target(args, state):
    """The cwd after a cd: TAINT into an untrusted or possibly empty path (`cd "$(mktemp -d)"`
    stays put when mktemp prints nothing), a known path, or None when it can't be told."""
    target = bash_words.cd_arg(args)
    if target is not None:
        keys = [k for k, _, _ in refs(target)]
        if problem(target, state) or SUBSTITUTION.search(target) or \
                any(state["vars"].get(k) is EMPTYABLE for k in keys):
            return TAINT
    return bash_words.cd_target(args, state["cwd"], lambda w: candidates(w, state))


def loop_value(items, state):
    """The value a for variable (or $1, $@ after set --) takes over items."""
    if any(untrusted(w, state) for w in items):
        return TAINT
    values = []
    for w in items:
        c = candidates(w, state, expand_home=False)
        if not c or SUBSTITUTION.search(w):
            return UNKNOWN
        values += c
    return tuple(values)


def find_roots(args):
    roots, k = [], 0
    while k < len(args) and args[k] in ("-L", "-H", "-P", "-D", "-O") or \
            (k < len(args) and re.fullmatch(r"-O\d", args[k])):
        k += 2 if args[k] == "-D" else 1
    for a in args[k:]:
        if a.startswith(("-", "(", "!")):
            break
        roots.append(a)
    return roots or ["."]


def deletes(find_args):
    for k, a in enumerate(find_args):
        if a == "-delete":
            return True
        if a in ("-exec", "-execdir", "-ok", "-okdir") and k + 1 < len(find_args) \
                and os.path.basename(find_args[k + 1]) in DELETERS:
            return True
    return False


def check(name, paths, state, filtered=False):
    """A deny for the first untrusted or catastrophic path. A find that filters what it deletes
    (`-name`, `-path`, ...) is only held to the untrusted rule: `find ~/code -name __pycache__
    -exec rm -rf {} +` is ordinary cleanup."""
    for p in paths:
        shown = SUBSTITUTION.sub("$(...)", p).replace(SUBSHELL, "$(...)")
        why = problem(p, state)
        if why:
            return (f"delete-guard: this sandbox-off {name} deletes {shown}, built from {why}. "
                    "Spell out the absolute path, or run the delete sandboxed.",
                    f"deny untrusted {name} {shown}")
        if filtered:
            continue
        cands = candidates(p, state)
        for target in cands:
            if is_catastrophic(target):
                return (f"delete-guard: this sandbox-off {name} would delete {p} ({target}), a "
                        "top-level or home tree. Name the specific path inside it.",
                        f"deny catastrophic {name} {target}")
        # Relative paths, judged by their values: `for f in *; do rm -rf "$f"` deletes relative ones.
        relative = [c for c in cands if not c.startswith("/")] if cands else \
            ([p] if not p.startswith(("/", "~", "$")) else [])
        cwd = state["cwd"]
        if relative and cwd is TAINT:
            return (f"delete-guard: this sandbox-off {name} deletes {shown} relative to a cd into "
                    "a path this command doesn't set, or one that can come back empty or name "
                    "any directory. Spell out the absolute path.",
                    f"deny untrusted-cwd {name} {shown}")
        for rel in relative if isinstance(cwd, str) else []:
            if is_catastrophic(os.path.join(cwd, rel)):
                return (f"delete-guard: this sandbox-off {name} would delete {p} inside {cwd}, a "
                        "top-level or home tree. Name the specific path inside it.",
                        f"deny catastrophic {name} {os.path.join(cwd, rel)}")
    return None


def main():
    event = json.load(sys.stdin)
    if event.get("tool_name") != "Bash":
        return
    inp = event.get("tool_input") or {}
    if inp.get("dangerouslyDisableSandbox") is not True:
        return
    command = inp.get("command")
    if not isinstance(command, str):
        return
    try:
        verdict = judge(command)
    except ValueError as e:  # shlex: an unbalanced quote
        log(f"unparsed {type(e).__name__}: {e}: {command[:200]!r}")
        sys.exit(3)  # the shim denies it if it names a delete
    if verdict:
        reason, note = verdict
        log(f"{note} session={str(event.get('session_id'))[:8]}")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # no verdict: the shim denies a command that names a delete
        log(f"error {type(e).__name__}: {e}")
        sys.exit(3)
