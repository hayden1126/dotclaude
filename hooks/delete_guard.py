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
    argument, and `"$d".txt` stays in the working directory, so neither widens. A `for` over a
    quoted substitution (`for e in "$(cmd)"`) runs once with an empty item, so its variable
    counts; over an unquoted one it doesn't run at all;
  - starts with the output of a command other than plain mktemp (`"$(pwd)"`, `d=$(cd "$x" &&
    pwd); rm -rf "$d"`), which can name any directory, the checkout included. `${d:?}` doesn't
    help, since the output isn't empty, and a later assignment doesn't either, since it may not
    run (`[ -n "$d" ] || d=/a/b`). mktemp names a path it has just made, so
    `d=$(mktemp -d); rm -rf "$d"` passes, and so does output after a literal start
    (`/tmp/x-$(date +%s)`), which stays inside it. An array filled by a command (`a=($(cmd))`)
    and a variable `read` or `mapfile` fills count as such output too. `rm "./${p:?}"` makes such
    a path relative (a `..` in it still climbs). The variable counts for the rest of the command,
    in a later loop over literal paths too: give that loop a name of its own;
  - is, after the command's own values, ~ and brace expansion, a catastrophic target: /, a
    top-level system directory, the home directory or one of its main trees (~/.claude, ~/code,
    ..., and a Windows home /mnt/c/Users/<name>; on macOS also /Users/<name>, /System, /Library,
    /Applications, /Volumes, /private and its tmp, var and etc, /opt/homebrew, and ~/Library,
    ~/Documents and the other home folders), or a glob matching everything directly inside
    one (`~/*`, `~/.*`, `/tmp/?*`; a narrower `/tmp/pytest-*` is ordinary cleanup). A relative
    path is read from the folder the shell is in, the event's cwd until a `cd`, and a path
    through a link also counts as where it leads (`rm link` takes only the link);
  - is relative, by its value (`for f in *; do rm -rf "$f"`), after a `cd` into an untrusted or
    possibly empty path (`cd "$TMPDIR" && rm -rf ./*`) or into a catastrophic target. An
    untrusted cd holds for the rest of the command, or of its ( ... ), since a later one may not
    run (`cd "$X" || cd /a/b`): spell out the absolute path.

A find with a filter (one of FIND_FILTERS: -name, -path, -mtime, ...) before each deleting action
is held only to the untrusted rules, the cd's included: `find ~/code -name __pycache__ -exec rm
-rf {} +` is ordinary cleanup. A filter after the action comes too late, and one on the other
side of an `-o` or a `,` narrows nothing (`find ~/code -name keep -prune -o -delete`). A negated
filter (`! -name x`, `-not`, bfs's `-exclude`) doesn't count, since it can take nearly everything,
and neither does a negated group or a filter negated twice. A plain filter beside one still does.

A delete inside a $(...) or `...` is judged too, by the variables and the cwd in force before the
simple command that holds it; what the body sets ends with it. After a ( ... ), a delete has to
be fine both with the values it gave and with those from before it (`cd ~; (cd /a/b && make);
rm -rf code` isn't).

Replayed over three months of transcripts (42,254 sandbox-off Bash calls, 1,629 with a delete,
2026-09-24 to 2026-12-25), it denies 51, none of them the cleanup of a plain `d=$(mktemp -d)`.
A sandboxed command is never judged, and neither is any other command: normal rm runs without
prompts.

How it reads a command (hooks/bash_words.py, shared with practices_check.py): one quote-aware
pre-pass joins backslash-newline continuations, drops `#` comments, skips heredoc bodies, and
replaces each $(...), `...`, $((...)) and $'...' with a placeholder; then shlex splits the result
into simple commands. Accepted limits (accidents, not an adversary, are the target): `xargs rm`
(its paths come from stdin), a delete inside `bash -c`, `eval`, a function or a script, a
single-quoted '$X' (read as a variable: it can only over-deny), a glob two levels down (`~/*/*`),
an array assigned from an unset variable (`a=($X)`), holding a literal home tree (`a=(~/code)`)
or filled by a command that prints nothing, an assignment a substitution later in the same simple
command reads (`d=~/code x=$(...)`), `$_`, a default assigned in place (`${d:=...}`), a
substitution inside arithmetic or an unquoted heredoc, a loop over a quoted variable that may be
empty, a `$((a; b) | c)` that comes back empty, more than 64 brace or loop values, a `)` inside
`$(case ...)`, a stray `)` in double quotes nested twice (it can only over-deny), and a value a
loop gives a variable after the delete that uses it, a `cd` that fails (the walk goes on in its
target).

Fails closed: on an error, or a command or substitution it can't parse, this module exits 3, and
the shim then denies a command that names a delete and passes any other. Errors, unparsable
commands and denies are logged to $XDG_STATE_HOME/dotclaude/delete-guard.log. Of 1,818 sandbox-off
commands naming a delete in this machine's transcripts (2026-12-25), none failed to parse.
"""
import functools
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
ASSIGN, SUBST, ARITH = bash_words.ASSIGN, bash_words.SUBST, bash_words.ARITH
OUTPUT = "%OUTPUT%"  # the placeholder of a substitution that runs anything but mktemp
SUBSHELL = "%SUBSHELL%"  # the same for `$((a; b) | c)`, whose value is read as arithmetic's
SUBSTITUTION = re.compile(f"{SUBST}|{OUTPUT}")

DELETERS = {"rm", "rmdir", "shred", "unlink"}
MKTEMPS = {"mktemp", "/usr/bin/mktemp", "/bin/mktemp"}
STABLE = {"HOME", "USER"}
TAINT = object()      # a value built from something untrusted
EMPTYABLE = object()  # a lone command substitution or a read, which can come back empty
UNKNOWN = object()    # set by the command, value unknown (a for over a substitution)
APPEND = re.compile(r"([A-Za-z_]\w*)\+=(.*)", re.S)
ELEMENT = re.compile(r"([A-Za-z_]\w*)?\[.*?\]\+?=(.*)", re.S)  # `a[0]=x`, and `[0]=x` in a list
ALL_OF = re.compile(r"\$\{([A-Za-z_]\w*)\[[@*]\]")
ARRAY = re.compile(r"([A-Za-z_]\w*)\+?=")  # `a=(...)`, which the split ends at the parenthesis
VAR = re.compile(r"\$(?:\{([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*)|([0-9@*#?!-]))")
FIND_FILTERS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename", "-regex",
                "-iregex", "-newer", "-mtime", "-mmin", "-user", "-size", "-empty"}
FIND_NOTS = {"!", "-not", "-exclude"}  # -exclude: bfs's, which takes all that doesn't match
FIND_FOLLOWS = {"-L", "-H", "-follow"}
FIND_EXECS = {"-exec", "-execdir", "-ok", "-okdir"}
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
    """The placeholder of a substitution: plain (SUBST or ARITH) when it runs mktemp (MKTEMPS: a
    program of that name elsewhere can print any path) and nothing else, which names a path it has just made (or prints nothing); OUTPUT or SUBSHELL otherwise,
    or when it won't parse. ARITH is left out of segments()' bodies, as arithmetic is, so a body
    that holds a substitution of its own never gets it."""
    other = OUTPUT if plain == SUBST else SUBSHELL
    if plain == ARITH and ("$(" in body or "`" in body):
        return other
    try:
        commands = list(bash_words.segments(body))
        names = [bash_words.command_words(words)[0] for words in commands]
    except ValueError:
        return other
    if any(os.path.basename(w) == "mktemp" and w not in MKTEMPS for words in commands for w in words):
        return other
    return plain if names and set(names) == {"mktemp"} else other


def segments(command, exact):
    """(words, bodies) for each simple command, bodies being (text, in double quotes?) for each
    substitution in its words and redirection targets; and ("(", ()) or (")", ()) for each
    parenthesis. exact is prepass's."""
    bodies, k = [], 0

    def record(body, plain, quoted):
        placeholder = mark(body, plain)
        if placeholder != ARITH:
            bodies.append((body, quoted))
        return placeholder

    text = bash_words.prepass(command, mark=record, exact=exact)
    for kind, words, n, _ in bash_words._split(text, (SUBST, OUTPUT, SUBSHELL)):
        if kind != "|":
            yield (words if kind == "words" else kind), bodies[k:k + n]
        k += n
    if k != len(bodies):  # a body went to the wrong command
        raise ValueError("the command holds a placeholder's own text, such as %SUBST%")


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


OUTPUT_WHY = ("the output of a command other than plain mktemp, or a line `read` took in, which "
              "can name any directory")


def problem(text, state):
    """Why text can't be trusted as a path, or None."""
    why = untrusted(text, state)
    if why is None and starts_anywhere(text, state):
        return OUTPUT_WHY
    return why


def starts_anywhere(text, state):
    """Whether text's first part that can't be empty is output other than mktemp's, in any of
    its brace expansions. A folder in front of "${a[@]}" holds only the first of its paths, so
    such an array counts anywhere in text."""
    if state["output"].intersection(ALL_OF.findall(text)):
        return True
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
    return trees_of(os.path.expanduser("~"), platform)


@functools.lru_cache(maxsize=None)
def trees_of(home, platform):
    """catastrophic() for a home, worked out once: a delete can name thousands of files."""
    tops = {"/", "/tmp", "/var", "/usr", "/etc", "/opt", "/bin", "/lib", "/boot", "/root",
            "/home", "/mnt", "/mnt/c", "/mnt/c/Users", "/srv", "/proc", "/sys", "/dev"}
    dirs = (".claude", ".config", ".local", ".local/share", ".local/state", ".ssh", "code",
            "dotclaude", "scratch", "vault", ".codex", ".cache")
    if platform == "darwin":
        tops |= DARWIN_TOPS
        dirs += DARWIN_HOME_TREES
    trees = {home} | {os.path.join(home, d) for d in dirs}
    return tops | trees | {os.path.realpath(t) for t in trees}


def real(target):
    """Where an absolute path leads: links in its folders followed, one in its last name not, since
    rm takes the link itself there (`link/` and `link/..` go through it)."""
    folder, name = os.path.split(target)
    return os.path.normpath(os.path.join(os.path.realpath(folder), name))


def is_catastrophic(target, platform=sys.platform):
    """A top-level or home tree itself (a Windows home, /mnt/c/Users/<name>, too; on macOS any
    /Users/<name>), or a glob that matches everything directly inside one (`~/*`, `~/.*`,
    `/tmp/?*`), by the path as written or by where it leads. A narrower glob (`/tmp/pytest-*`)
    is ordinary cleanup."""
    target = os.path.expanduser(target)
    return target.startswith("/") and (names_tree(target, platform)
                                       or names_tree(real(target), platform))


def names_tree(target, platform):
    """is_catastrophic() for one spelling of an absolute path."""
    target = "/" + os.path.normpath(target).lstrip("/")
    if re.fullmatch(r"[*?.\[\]!]*", os.path.basename(target)):
        target = os.path.dirname(target) or "/"
    return (target in catastrophic(platform)
            or bool(re.fullmatch(r"/mnt/[a-z]/Users/[^/]+", target))
            or (platform == "darwin" and bool(re.fullmatch(r"/Users/[^/]+", target))))


# --- The walk ---------------------------------------------------------------------------------

def judge(command, cwd=None):
    """None to allow, or (reason, note) to deny. cwd is the folder the shell starts in, None when
    that isn't known. The command is walked twice, and either walk can
    deny. The first is flat: it reads the words as bash_words' other callers do, and what a
    ( ... ) sets outlives it. The second is exact (prepass), and goes back to the cwd and values
    from before a ( ... ) when it closes. So a delete the flat walk denies stays denied, whatever
    the exact one learns to read. Raises ValueError when the command or a substitution's body
    can't be parsed, or bodies are nested too deep."""
    return walk(command, new_state(cwd), False) or walk(command, new_state(cwd), True)


def new_state(cwd=None):
    # cwd: None (unknown), a known path, or TAINT. $_ (the last argument) is set.
    # output: the variables that ever held a path from a command other than mktemp (store).
    return {"vars": {"_": UNKNOWN}, "cwd": cwd, "output": set()}


def copy_of(state):
    return {"vars": dict(state["vars"]), "cwd": state["cwd"], "output": set(state["output"])}


def walk(command, state, exact, depth=0):
    """judge()'s verdict from one walk, state being the one in force before the command. The body
    of a substitution is judged by the state where it sits, and what it sets ends with it."""
    if depth > bash_words.NEST_MAX:
        raise ValueError(f"substitutions nested over {bash_words.NEST_MAX} deep")
    outer = []  # exact: the state before each open ( ... ), None for an open case
    # For each open parenthesis, the array it lists or None (`a=(/b/!(c) d)`), and the variable
    # a `NAME=` just named. `a=; (x)` reads as an array too, which can only over-deny.
    arrays, last = [], None
    for words, bodies in segments(command, exact):
        for body, _ in bodies:
            verdict = walk(body, copy_of(state), exact, depth + 1)
            if verdict:
                return verdict
        if words in ("(", ")"):
            if words == "(":
                arrays.append(last)
            elif arrays:
                arrays.pop()
            last = None
            if exact and words == "(":
                outer.append(copy_of(state))
            elif outer and outer[-1]:  # the marks stay: an array's ( ... ) set some
                state = {**outer.pop(), "output": state["output"]}
            continue
        if not words:
            continue
        array = arrays[-1] if arrays else None
        for w in words:
            m = ELEMENT.fullmatch(w)
            filled, value = (m.group(1) or array, m.group(2)) if m else (array, w)
            if filled and starts_anywhere(value, state):
                state["output"].add(filled)
        m = ARRAY.fullmatch(words[-1])
        last = m and m.group(1)
        # An append may not run, so it only marks its variable and leaves its values alone.
        for m in filter(None, map(APPEND.fullmatch, words)):
            if starts_anywhere(f"${{{m.group(1)}}}{m.group(2)}", state):
                state["output"].add(m.group(1))
        name, args, prefix = command_words(words)
        if name is None:  # a pure assignment persists; a prefix one doesn't reach its command
            for var, val in prefix:
                store(state, var, value_of(val, state), [val])
            continue
        if name == "case":
            outer.append(None)  # until its esac, a ) with no ( closes a pattern
            continue
        if name == "esac":
            while outer and outer.pop():
                pass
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
            value = loop_value(items, state)
            if value is UNKNOWN and empty_item(items, bodies):
                value = EMPTYABLE  # `for e in "$(cmd)"` runs once with an empty item
            store(state, args[0], value, items)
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
                    state["output"].add(a)
            continue
        if name in ("cd", "pushd"):
            if not (exact and state["cwd"] is TAINT):  # a later cd may not run
                state["cwd"] = cd_target(args, state)
            continue
        filtered = False
        if name in DELETERS:
            paths = [a for a in args if not a.startswith("-") or a == "-"]
        elif name == "find" and any(deletes_at(args, k) for k in range(len(args))):
            paths = find_roots(args)
            filtered = all_filtered(args)
        else:
            continue
        verdict = check(name, paths, state, filtered, exact,
                        name == "find" and not FIND_FOLLOWS.isdisjoint(args))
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


def empty_item(items, bodies):
    """Whether one of a for's items is only substitutions in double quotes: the item stays, empty,
    when they print nothing. bodies are segments()', in the order the items hold them."""
    k = 0
    for w in items:
        n = len(re.findall(f"{SUBSTITUTION.pattern}|{SUBSHELL}", w))
        if n and not SUBSTITUTION.sub("", w) and any(quoted for _, quoted in bodies[k:k + n]):
            return True
        k += n
    return False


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
        if a.startswith(("-", "(", "!", bash_words.OPERAND, bash_words.OPEN)):
            break
        roots.append(a)
    return roots or ["."]


def deletes_at(find_args, k):
    """Whether find's word k starts an action that deletes."""
    return find_args[k] == "-delete" or (
        find_args[k] in FIND_EXECS and k + 1 < len(find_args)
        and os.path.basename(find_args[k + 1]) in DELETERS)


def all_filtered(find_args):
    """Whether find reaches every deleting action only through a filter. An `-o` or a `,` starts a
    branch that the tests before it don't narrow, and a group narrows what follows it when each
    of its branches holds a filter. A negated filter or group narrows nothing."""
    # every: each earlier branch had a filter. negated: a `!` is waiting for its test or group.
    outer, every, branch, words, negated = [], True, False, False, False
    for k, a in enumerate(find_args):
        if deletes_at(find_args, k) and not (branch or any(b for _, b, _ in outer)):
            return False
        if words:  # of an -exec, up to its `;` or `{} +`
            words = a != bash_words.END and find_args[k - 1:k + 1] != ["{}", "+"]
        elif a in FIND_EXECS:
            words = True
        elif a in FIND_FILTERS:
            branch = branch or not negated
        elif a in ("-o", "-or", ","):
            every, branch = every and branch, False
        elif a == bash_words.OPEN:
            outer.append((every, branch, negated))
            every, branch = True, False
        elif a == bash_words.CLOSE and outer:
            group = every and branch
            every, branch, inverted = outer.pop()
            branch = branch or group and not inverted
        # GNU find's -daystart is no test: a `!` before it negates what follows.
        negated = a in FIND_NOTS or negated and a == "-daystart"
    return True


def shown_real(target):
    """A path for a deny's reason, with where it leads when a link takes it elsewhere."""
    plain, led = os.path.normpath(target), real(os.path.expanduser(target))
    return plain if led == os.path.normpath(os.path.expanduser(target)) else f"{plain}, really {led}"


def check(name, paths, state, filtered, exact, follows=False):
    """A deny for the first untrusted or catastrophic path. A filtered find (the module docstring
    says which) is only held to the untrusted rules, the cwd's included in the exact walk. follows:
    a find that goes through a root that is a link, so its root is read with a slash too."""
    for p in paths:
        shown = SUBSTITUTION.sub("$(...)", p).replace(SUBSHELL, "$(...)")
        why = problem(p, state)
        if why:
            keep = (" put a literal folder in front of each path (`\"/a/b/${p:?}\"`, "
                    "`\"./${p:?}\"`),") if why is OUTPUT_WHY else ""
            return (f"delete-guard: this sandbox-off {name} deletes {shown}, built from {why}. "
                    f"Spell out the absolute path,{keep} or run the delete sandboxed.",
                    f"deny untrusted {name} {shown}")
        if filtered and not exact:
            continue
        cands = candidates(p, state)
        if follows:
            cands += [f"{c}/" for c in cands if c]
        for target in cands:
            if not filtered and is_catastrophic(target):
                return (f"delete-guard: this sandbox-off {name} would delete {p} "
                        f"({shown_real(target)}), a "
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
        if name in DELETERS:  # an empty path is none to rm, while find reads its folder
            relative = [c for c in relative if c]
        for rel in relative if isinstance(cwd, str) and not filtered else []:
            if is_catastrophic(os.path.join(cwd, rel)):
                return (f"delete-guard: this sandbox-off {name} would delete {p} inside {cwd} "
                        f"({shown_real(os.path.join(cwd, rel))}), a "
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
    cwd = event.get("cwd")
    try:
        verdict = judge(command, cwd if isinstance(cwd, str) and cwd.startswith("/") else None)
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
