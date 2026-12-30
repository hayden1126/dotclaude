"""Reading a Bash command as simple commands, shared by delete_guard.py and practices_check.py.

One quote-aware pre-pass joins backslash-newline continuations, drops `#` comments, skips
heredoc bodies, replaces each $(...), `...`, $((...)) and $'...' with a placeholder, and marks
each redirection (`>`, `>>`, `<`, `2>&1`, `&>`, `<<<`, an fd digit before one); then shlex splits
the result into simple commands (segments), leaving out each redirection and its target, so a
command's positional words stay its own (`git push 2>&1` names no remote "2"). command_words()
finds the command a segment runs through prefix assignments, shell keywords and wrappers
(`sudo -u x`, `env -i`, `timeout 30`, `time -p`), and cd_target() follows a `cd`. git_call()
reads a git command's global options (-C, --git-dir, --work-tree, a GIT_DIR= prefix) and its
subcommand.

calls() (practices_check) goes further: it reads the body of each $(...), `...`, <(...) and
>(...) as commands, from the cwd in force where it sits (nested up to NEST_MAX deep), and a
`bash -c`, `sh -c` or `zsh -c` script the outer shell passes as written; it follows `env -C`
and `sudo -D` for their command alone, a `cd` inside `( ... )` ends at the `)`, and pushd and
popd are followed through dir_stack. With rest, it hands back what it left unread (the arguments of commands other than the caller's heads and
grep or rg, each heredoc body a shell runs, each body that won't parse), so its caller can log
a command it names but can't read. segments() keeps the old shape: a substitution is
one placeholder, and a process substitution's parentheses split its body into segments.
delete_guard reads that shape too, with its own placeholders (prepass's mark), and judges each
body itself.

Accepted limits (accidents, not an adversary, are the target): a command run by `eval`, an
alias, a function (its body's `cd` is read as if it ran) or a script file; one a launcher
runs (`xargs`, `find -exec`, `git submodule foreach`, `ssh host`), a `bash -c` script with
an expansion in it, or one fed on stdin (`bash <<EOF`), which calls() leaves to rest; a
command inside an unquoted heredoc's $(...); a `)` inside `$(case ...)`; a literal `%SUBST%`
in the command, which can give a substitution the wrong cwd. Stdlib only.
"""
import os
import re
import shlex

# Words that can precede the command itself: the shell keywords that open a body, and wrappers.
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{"}
WRAPPERS = {"sudo", "doas", "command", "nohup", "env", "builtin", "exec", "timeout", "nice",
            "ionice", "stdbuf", "chronic", "time"}  # time: bash's keyword (-p) or GNU time
# The short options of each wrapper known to take an argument (`sudo -u x`, `sudo -R /x`). They
# tell `-uroot` (the argument attached) from `-Eu` (the next word is the argument). The walk is
# conservative: any other option, and any long one without `=value`, may take the next word too,
# so that word is skipped unless it names a command the caller looks for (`sudo -E git`).
WRAPPER_ARGS = {"sudo": "RcaDghprtTUuC", "doas": "aCu", "env": "uCS", "timeout": "ks",
                "nice": "n", "ionice": "cnp", "stdbuf": "ioe", "exec": "a", "time": "fo"}
# The short option that names the dir a wrapper runs the command in (also --chdir).
CHDIR = {"env": "C", "sudo": "D"}
# The shells whose `-c 'script'` calls() reads as commands, and the options that take a word.
SHELLS = {"bash", "sh", "zsh"}
SHELL_ARG_OPTS = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}
# Placeholders. They start with a character no variable name can hold, so `$p$(date)` stays two
# parts; shlex keeps % inside a word.
SUBST, ANSI, ARITH, REDIR, DOC = "%SUBST%", "%ANSI%", "%ARITH%", "%REDIR%", "%HEREDOC%"
# With prepass's exact: escaped or quoted operator characters that are a word of their own. A lone
# `\(`, `\)` or `\;` has a placeholder of its own, so that find's groups can be followed.
OPERAND, OPEN, CLOSE, END = "%OPERAND%", "%OPEN%", "%CLOSE%", "%END%"
OPERANDS = {"(": OPEN, ")": CLOSE, ";": END}
HERESTR = "%HERESTR%"  # a `<<<` redirection, whose word is the command's stdin
# Commands whose arguments are text, never a command they run (`grep -rn "git push" .`).
TEXT_COMMANDS = {"grep", "egrep", "fgrep", "rg"}
ASSIGN = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
COUNT = re.compile(r"\d+(\.\d+)?[smhd]?")  # `timeout 30s`, `nice -n 5`
HEREDOC = re.compile(r"<<(-?)\s*(?:'([^']*)'|\"([^\"]*)\"|\\?([A-Za-z_0-9.-]+))")
# Operator characters, escaped or quoted, as a word of their own (`\(`, `'|'`, `"))"`), read from
# the word's start.
LONE = re.compile(r"""(?:(?:\\[();&|])+|'[();&|]+'|"[();&|]+")(?=[\s;&|)<>]|$)""")
# A redirection: an fd digit (only at a word start) before <<<, <>, <&, >>, >&, >|, < or >; or
# &> and &>>. A heredoc's << has its own branch, and <( and >( are process substitutions.
REDIRECT = re.compile(r"(\d*)(?:<<<|<>|<&|>>|>&|>\||<(?![<(])|>(?!\())|&>>?")


def skip_quoted(s, i, quote, escapes=None):
    """Index just past the quote that closes one opened before i. Backslash escapes count except
    in single quotes; $'...' passes escapes=True, since there \\' is an escaped quote."""
    escapes = quote != "'" if escapes is None else escapes
    while i < len(s):
        if s[i] == "\\" and escapes:
            i += 2
            continue
        if s[i] == quote:
            return i + 1
        i += 1
    return i


def closing(s, i):
    """Index just past the `)` that closes a `$(` opened before i: nested parentheses count,
    while quotes, comments, escapes and heredoc bodies are skipped."""
    depth, pending = 1, []
    while i < len(s) and depth:
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c in "'\"`":
            i = skip_quoted(s, i + 1, c)
            continue
        if c == "#" and (s[i - 1] in " \t\n;&|("):
            while i < len(s) and s[i] != "\n":
                i += 1
            continue
        if s.startswith("<<<", i):
            i += 3
            continue
        if s.startswith("<<", i):
            m = HEREDOC.match(s, i)
            if m:
                pending.append(delimiter(m))
                i = m.end()
                continue
        if c == "\n" and pending:
            i = skip_bodies(s, i + 1, pending)
            pending = []
            continue
        depth += c == "("
        depth -= c == ")"
        i += 1
    return i


def delimiter(m):
    return next(g for g in m.groups()[1:] if g is not None)


def skip_bodies(s, i, pending, found=None):
    """Index just past the heredoc bodies that start at i, one per pending delimiter: each runs
    to a line holding only its delimiter. With found (a list), each body (its delimiter line
    left out) is appended to it, in order."""
    for end in pending:
        start = stop = i
        while i < len(s):
            j = s.find("\n", i)
            stop = i
            line, i = (s[i:], len(s)) if j == -1 else (s[i:j], j + 1)
            if line.strip() == end:
                break
            stop = i
        if found is not None:
            found.append(s[start:stop])
    return i


def _body(s, start, end, close):
    """The text from start to the closing character just before end, or to end when the text
    ran out first (an unclosed substitution)."""
    return s[start:end - 1] if end - 1 >= start and s[end - 1:end] == close else s[start:end]


def prepass(command, bodies=None, heredocs=None, mark=None, exact=False, filled=None):
    """The command with continuations joined, comments dropped, heredoc bodies skipped, and each
    $(...), `...`, $((...)) and $'...' replaced by a placeholder, all outside single quotes.
    With bodies (a list), the text inside each $(...), `...`, <(...) and >(...) is appended to
    it in order, one per SUBST placeholder, and a process substitution is replaced too; without,
    a process substitution stays in the text, where its parentheses split the segments
    (delete_guard reads its body that way). With heredocs (a list), each heredoc operator
    becomes a DOC placeholder and each skipped body is appended to it, in the same order; filled (a
    list) gets, for each, whether the shell fills in the body (its delimiter isn't quoted). With
    mark (a function), the placeholder of a $(...) or `...` is mark(the text inside it, the
    placeholder it gets without mark, whether it sits in double quotes): SUBST, or ARITH for
    `$((a; b) | c)`, a subshell in a $(...), which mark sees whole. In backticks in double
    quotes, mark sees `\\"` as the quote it stands for.

    With exact, three forms are read as the shell reads them, and not as the rest of this file's
    callers have them: what follows the subshell in `$((a; b) | c)` no longer stays in the text;
    the operands of `find . \\( -name x \\)` and `-exec x {} \\;` become OPERAND or
    one of OPERANDS, where shlex would hand _split an operator; and the parentheses of a
    `((n = 1))` command become `;`, since they are no subshell."""
    s, out, i, quote, pending = command, [], 0, None, []
    arith = -1  # exact: where the `))` of the `((` command being read is
    while i < len(s):
        c = s[i]
        if quote == "'":
            quote = None if c == "'" else quote
            out.append(c)
            i += 1
            continue
        if exact and quote is None and s.startswith("((", i) and i > arith and \
                s[(end := closing(s, i + 2)):end + 1] == ")":
            arith = end - 1
            out.append(";")
            i += 2
            continue
        if i == arith:
            out.append(";")
            i += 2
            continue
        if exact and quote is None and (i == 0 or s[i - 1] in " \t\n;&|(") and \
                (m := LONE.match(s, i)):
            out.append(OPERANDS.get(m.group(0).strip("\\'\""), OPERAND))
            i = m.end()
            continue
        if c == "\\":
            if s[i + 1:i + 2] == "\n":
                i += 2
                continue
            out.append(s[i:i + 2])
            i += 2
            continue
        if c == '"':
            quote = None if quote == '"' else '"'
        elif quote is None and c == "'":
            quote = "'"
        elif quote is None and s.startswith("$'", i):
            i = skip_quoted(s, i + 2, "'", escapes=True)
            out.append(ANSI)
            continue
        elif quote is None and c == "#" and (i == 0 or s[i - 1] in " \t\n;&|("):
            while i < len(s) and s[i] != "\n":
                i += 1
            continue
        elif quote is None and bodies is not None and s.startswith(("<(", ">("), i):
            end = closing(s, i + 2)
            bodies.append(_body(s, i + 2, end, ")"))
            out.append(SUBST)
            i = end
            continue
        elif quote is None and (m := REDIRECT.match(s, i)) and (
                not m.group(1) or i == 0 or s[i - 1] in " \t\n;&|()"):
            # segments() drops it and its target word; calls() keeps a here-string's word
            here = heredocs is not None and m.group(0).endswith("<<<")
            out.append(f" {HERESTR if here else REDIR} ")
            i = m.end()
            continue
        elif quote is None and s.startswith("<<", i):
            line = "".join(out).rsplit("\n", 1)[-1]
            shift = i < arith or line.count("((") > line.count("))")
            m = None if shift else HEREDOC.match(s, i)
            if m:
                pending.append(delimiter(m))
                if filled is not None:
                    filled.append(m[4] is not None and "\\" not in m[0])
                out.append(f" {DOC} " if heredocs is not None else " ")
                i = m.end()
                continue
        elif quote is None and c == "\n" and pending:
            out.append("\n")
            i, pending = skip_bodies(s, i + 1, pending, heredocs), []
            continue
        if s.startswith("$((", i):
            end = closing(s, i + 3)
            if s[end:end + 1] == ")":
                out.append(ARITH)
                i = end + 1
            else:  # $( and a subshell, `$((a; b) | c)`: what follows it stays in the text
                whole = closing(s, i + 2)
                body = _body(s, i + 2, whole, ")")
                out.append(mark(body, ARITH, quote == '"') if mark else ARITH)
                i = whole if exact else end
            continue
        if s.startswith("$(", i):
            end = closing(s, i + 2)
            body = _body(s, i + 2, end, ")")
            if bodies is not None:
                bodies.append(body)
            out.append(mark(body, SUBST, quote == '"') if mark else SUBST)
            i = end
            continue
        if c == "`":
            end = skip_quoted(s, i + 1, "`")
            # Inside backticks, \\, \` and \$ stand for the character; in double quotes, so
            # does \", which only mark's callers read so.
            escaped = r"\\([\\`$\"])" if mark and quote == '"' else r"\\([\\`$])"
            body = re.sub(escaped, r"\1", _body(s, i + 1, end, "`"))
            if bodies is not None:
                bodies.append(body)
            out.append(mark(body, SUBST, quote == '"') if mark else SUBST)
            i = end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _split(text, counted=(SUBST,)):
    """Pre-passed text as ("words", words, n, feeds) for each simple command, n being how many
    counted placeholders its words and redirection targets hold, and feeds what its stdin gets in
    order: None for each DOC placeholder (a heredoc, its body in prepass's list) and the word of
    each HERESTR one (`<<< "text"`). Then ("(", None, 0, ()), (")", None, 0, ()) or
    ("|", None, 0, ()) for each parenthesis and pipe, in order. Each redirection and its target
    word, and each heredoc operator, are left out of the words. Raises ValueError (from shlex)
    on an unbalanced quote."""
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()")
    lex.whitespace = " \t\r"
    lex.wordchars += "$-./~*?[]{}=:+@%,^!#"
    lex.commenters = ""
    seg, target, n, feeds = [], False, 0, []
    for tok in lex:
        if tok == "\n" or (tok and set(tok) <= set(";&|()")):
            if seg or n or feeds:
                yield "words", seg, n, feeds
            seg, target, n, feeds = [], False, 0, []
            pipe = tok.replace("(", "").replace(")", "") in ("|", "|&")
            yield from ((c, None, 0, ()) for c in tok if c in "()" or (c == "|" and pipe))
        elif tok in (REDIR, HERESTR):
            target = tok
        elif tok == DOC:
            feeds.append(None)
        elif target:
            if target == HERESTR:
                feeds.append(tok)
            target = False  # the redirection's file or fd (`>out`, `2>&1`, `<<< "$msg"`)
            n += sum(map(tok.count, counted))
        else:
            seg.append(tok)
            n += sum(map(tok.count, counted))
    if seg or n or feeds:
        yield "words", seg, n, feeds


def segments(command):
    """Simple commands as word lists, split at ; && || | & ( ) and newlines, each redirection
    and its target word left out. Raises ValueError (from shlex) on an unbalanced quote."""
    for kind, words, *_ in _split(prepass(command)):
        if kind == "words" and words:
            yield words


def _option_takes_arg(wrapper, w):
    """Whether a wrapper's option word w may take the next word as its argument: every option
    may, except one whose argument is attached (`--user=x`, `-uroot`, `-R/x`)."""
    if w.startswith("--"):
        return "=" not in w
    letters = WRAPPER_ARGS.get(wrapper, "")
    cluster = w[1:]
    for k, c in enumerate(cluster):
        if c in letters:
            return k == len(cluster) - 1  # `-uroot` carries its own argument
    return True  # an option the table doesn't know may take one (`sudo --foo /x rm`)


def _chdir(wrapper, w):
    """(the dir a wrapper's option word runs the command in, or None; whether the next word is
    that dir): `env -C dir`, `env -Cdir`, `sudo -D dir`, `--chdir=dir`, `--chdir dir`."""
    letter = CHDIR.get(wrapper)
    if letter is None or (w.startswith("--") and not w.startswith("--chdir")):
        return None, False
    if w == "--chdir":
        return None, True
    if w.startswith("--chdir="):
        return w.split("=", 1)[1], False
    cluster = w[1:]
    for k, c in enumerate(cluster):
        if c in WRAPPER_ARGS.get(wrapper, ""):
            if c != letter:
                return None, False  # another option takes the rest of the cluster
            return (cluster[k + 1:], False) if cluster[k + 1:] else (None, True)
    return None, False


def command_words(words, heads=frozenset(), dirs=None):
    """(name, args, prefix assignments) of a simple command; name is None for a pure assignment.
    Through wrappers (`sudo -u x git`, `env -i git`, `timeout 60 git`, `nice git`), the wrapped
    command counts: options, assignments and counts are skipped, and so is the word after an
    option (its argument, _option_takes_arg) unless that word names one of heads, the commands
    the caller looks for. An option word is never taken as another option's argument. With
    dirs (a list), each dir a wrapper runs the command in (`env -C d`, `sudo -D d`) is
    appended to it, in order."""
    prefix, i = [], 0
    while i < len(words) and (ASSIGN.match(words[i]) or words[i] in KEYWORDS):
        if ASSIGN.match(words[i]):
            prefix.append(ASSIGN.match(words[i]).groups())
        i += 1
    if i >= len(words):
        return None, [], prefix
    while os.path.basename(words[i]) in WRAPPERS:
        wrapper = os.path.basename(words[i])
        j, wants_arg, wants_dir = i + 1, False, False
        while j < len(words):
            w, base = words[j], os.path.basename(words[j])
            if w == "--":
                j += 1
                break
            if wants_dir and not (w.startswith("-") and len(w) > 1):
                if dirs is not None:
                    dirs.append(w)  # `env -C git git push`: the dir, whatever it is named
                wants_arg = wants_dir = False
            elif w.startswith("-") and len(w) > 1:
                wants_arg = _option_takes_arg(wrapper, w)
                d, wants_dir = _chdir(wrapper, w)
                if d is not None and dirs is not None:
                    dirs.append(d)
            elif ASSIGN.match(w):
                wants_arg = False
                if wrapper in ("env", "time"):  # `env GIT_DIR=x git` sets it for the command
                    prefix.append(ASSIGN.match(w).groups())
            elif COUNT.fullmatch(w):
                wants_arg = False
            elif wants_arg and base not in heads | WRAPPERS:
                wants_arg = False  # the option's own argument (`-u x`)
            else:
                break
            j += 1
        if j >= len(words):
            break
        i = j
    return os.path.basename(words[i]), words[i + 1:], prefix


def literal(word):
    """[word's one value] when it has no expansion (variable, substitution, glob), with ~
    expanded; [] otherwise."""
    if "$" in word or any(p in word for p in (SUBST, ANSI, ARITH)) or re.search(r"[*?\[]", word):
        return []
    return [os.path.expanduser(word)]


def cd_arg(args):
    """The directory word a `cd` or `pushd` goes to ("~" for none), or None for `cd -`."""
    target = next((a for a in args if not a.startswith("-") or a == "-"), "~")
    return None if target == "-" else target


def cd_target(args, cwd, values=literal):
    """The cwd after a `cd` with these args: a normalized absolute path, or None when it can't
    be told. values(word) lists the word's possible values (literal() by default: the word
    itself when nothing in it expands). A relative target joins cwd when cwd is a path; any
    other cwd (a caller's sentinel, or None) comes back unchanged."""
    target = cd_arg(args)
    if target is None:
        return None
    known = values(target)
    if len(known) != 1:
        return None
    if known[0].startswith("/"):
        return os.path.normpath(known[0])
    return os.path.normpath(os.path.join(cwd, known[0])) if isinstance(cwd, str) else cwd


# --- git ---------------------------------------------------------------------------------------

# git's main-level options (git 2.43), the one list the hooks share; tests pin it equal to
# skills/delegation/scripts/subagent-policy's. GIT_GLOBAL_VALUE take a value as the next word or
# attached with `=`; GIT_GLOBAL_FLAG take no next word (--exec-path and --list-cmds take theirs
# attached only). git matches these exactly and rejects any other, so git_call treats any other
# as unreadable: a value option missing here would have its value read as the subcommand.
GIT_GLOBAL_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix",
                    "--config-env", "--attr-source", "--shallow-file"}
GIT_GLOBAL_FLAG = {"-p", "--paginate", "-P", "--no-pager", "--no-replace-objects", "--bare",
                   "--literal-pathspecs", "--no-literal-pathspecs", "--glob-pathspecs",
                   "--noglob-pathspecs", "--icase-pathspecs", "--no-optional-locks",
                   "--no-advice", "--no-lazy-fetch", "--exec-path", "--html-path",
                   "--man-path", "--info-path", "--list-cmds", "-v", "--version", "-h",
                   "--help"}


class Unreadable(Exception):
    """A git call this parser can't read: a variable or a substitution in its location, or an
    option git doesn't take before its subcommand."""


def git_call(args, prefix, cwd):
    """(subcommand, its args, {"cwd", "git_dir", "work_tree"}) for git's argv after `git`, given
    its prefix assignments and the cwd it starts in (None when unknown), or None when there is
    no subcommand. Each -C applies in order, and --git-dir, --work-tree and GIT_DIR resolve
    against the cwd after them. Raises Unreadable when one of those holds an expansion, or for
    an option before the subcommand that isn't one of git's main-level options (git rejects it,
    and its value could be read as the subcommand)."""
    where = {"cwd": cwd, "git_dir": None, "work_tree": None}
    env = dict(prefix)
    i = 0
    while i < len(args):
        a = args[i]
        if a in GIT_GLOBAL_VALUE or (a.startswith("--") and a.split("=", 1)[0] in
                                     GIT_GLOBAL_VALUE):
            if "=" in a and a.startswith("--"):
                opt, val = a.split("=", 1)
                i += 1
            elif i + 1 < len(args):
                opt, val = a, args[i + 1]
                i += 2
            else:
                return None
            if opt == "-C":
                if not literal(val):
                    raise Unreadable(f"git -C {val}")
                where["cwd"] = cd_target([val], where["cwd"]) if val else where["cwd"]
            elif opt in ("--git-dir", "--work-tree"):
                if not literal(val):
                    raise Unreadable(f"git {opt} {val}")
                where[opt[2:].replace("-", "_")] = val
            continue
        if a.startswith("-C") and len(a) > 2:  # `-Cdir`
            args = [*args[:i], "-C", a[2:], *args[i + 1:]]
            continue
        if a.startswith("-"):
            if a.split("=", 1)[0] not in GIT_GLOBAL_FLAG:
                raise Unreadable(f"git {a}, not an option git takes before its subcommand")
            i += 1
            continue
        break
    if i >= len(args):
        return None
    for name in ("GIT_DIR", "GIT_WORK_TREE"):
        if name in env:
            if not literal(env[name]):
                raise Unreadable(f"{name}={env[name]}")
            key = "git_dir" if name == "GIT_DIR" else "work_tree"
            where[key] = where[key] or env[name]
    base = where["cwd"]
    for key in ("git_dir", "work_tree"):
        v = where[key]
        if v is not None:
            v = os.path.expanduser(v)
            if not v.startswith("/"):
                v = os.path.join(base, v) if isinstance(base, str) else None
                if v is None:
                    raise Unreadable(f"a relative {key} from an unknown cwd")
            where[key] = os.path.normpath(v)
    return args[i], args[i + 1:], where


def shell_script(args):
    """The script of `bash -c 'script'` (also sh and zsh, `-lc`, `-e -c`, `-o x -c`) when the
    outer shell passes it as written: no $, backtick or substitution placeholder in it. None
    otherwise, or when there is no -c."""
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
            c = c or (a[0] == "-" and not a.startswith("--") and "c" in a[1:])
            i += 1
            continue
        break
    if not c or i >= len(args):
        return None
    script = args[i]
    if "$" in script or "`" in script or any(p in script for p in (SUBST, ANSI, ARITH)):
        return None
    return script


def reads_stdin(args):
    """Whether a shell with these args runs its stdin as a script: no -c, and -s or no script
    file named (`bash`, `sh -s x`, `bash -e -`), so a heredoc or a pipe into it is code."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            break
        if a in SHELL_ARG_OPTS:
            i += 2
            continue
        if a.startswith(("-", "+")) and len(a) > 1:
            if a[0] == "-" and not a.startswith("--") and "c" in a[1:]:
                return False
            if a[0] == "-" and not a.startswith("--") and "s" in a[1:]:
                return True
            i += 1
            continue
        break
    return i >= len(args) or args[i] == "-"


NEST_MAX = 8  # substitutions nested this deep are read; deeper is an unparsable command


def dir_stack(name, args, cwd, stack):
    """(cwd, stack) after a pushd or popd, stack being the dirs pushd saved in this command
    (None once it can't be told). `pushd dir` saves the cwd and goes to dir, `popd` goes back
    to the last one saved, and `pushd` alone swaps the two. A form this doesn't follow (+N, -N,
    -n, more than one dir), or a popd or swap with nothing saved in this command (the stack
    from before it can't be seen), makes the cwd unknown (None), never a guess."""
    if stack is None or len(args) > 1 or any(a.startswith(("+", "-")) for a in args):
        return None, None
    if name == "pushd" and args:
        return cd_target(args, cwd), stack + [cwd]
    if not stack:
        return None, None
    if name == "pushd":
        return stack[-1], stack[:-1] + [cwd]
    return stack[-1], stack[:-1]


def calls(command, heads, cwd, rest=None, depth=0, stack=(), check=None):
    """[(name, args, prefix, cwd)] for each simple command whose name is in heads, with the cwd
    each starts in (None once a cd can't be followed). A cd is followed, and so are pushd and
    popd (dir_stack; stack is the dirs saved before the command, None when unknown). The body of
    each $(...), `...`, <(...) and >(...) is read as commands too, from the cwd and stack in
    force where it sits, before the command holding it (it runs first), and so is a literal
    `bash -c` script (shell_script), which starts with no saved dirs; a cd inside either stays
    inside. With rest (a list), what the reader leaves unread is appended
    to it, so a caller can tell a command it can't read (`xargs git push`) from no command at
    all: the words after each simple command's name, joined, except for a command in heads
    (the caller judges those) or in TEXT_COMMANDS; each heredoc body or here-string a shell
    runs, fed to it directly or through a pipe (`bash <<EOF`, `sh <<< "..."`, `cat <<EOF | sh`),
    never one a command only reads (`cat > f <<EOF`); and each body or script that can't be
    parsed (a shlex error, or
    nested deeper than NEST_MAX), whole, while the rest of the command is still read. Raises
    ValueError when the command itself can't be parsed, and, without rest, when a body or
    script can't. check, when given, runs before each body or script is parsed (the caller's
    time budget), and whatever it raises goes up."""
    if depth > NEST_MAX:
        raise ValueError(f"substitutions nested over {NEST_MAX} deep")
    bodies, out, k, outer = [], [], 0, []
    docs = [] if rest is not None else None  # the heredoc bodies, one per DOC placeholder
    kd, piped, last = 0, [], []
    stack = None if stack is None else list(stack)

    def inner(text, where, saved):
        if check:
            check()
        try:
            return calls(text, heads, where, rest, depth + 1, saved, check)
        except ValueError:
            if rest is None:
                raise
            rest.append(text)  # unread: the caller's log sees any call it names
            return []

    for kind, words, n, feeds in _split(prepass(command, bodies, docs)):
        if kind == "|":  # the last command's heredocs flow on into the next one
            piped = last
            continue
        piped = piped if kind == "words" else []
        if kind == "(":  # a subshell: a cd, pushd or popd inside it ends with it
            outer.append((cwd, stack))
            continue
        if kind == ")":
            cwd, stack = outer.pop() if outer else (cwd, stack)  # a case pattern's ) opens nothing
            continue
        for body in bodies[k:k + n]:
            out += inner(body, cwd, stack)
        k += n
        last = []  # what this command's stdin gets: heredoc bodies and here-string words
        for f in feeds:
            if f is None:
                last.append(docs[kd] if kd < len(docs) else "")
                kd += 1
            else:
                last.append(f)
        feed, piped = last + piped, []
        if not words:
            continue
        dirs = []
        name, args, prefix = command_words(words, set(heads) | SHELLS, dirs)
        if name == "cd":
            cwd = cd_target(args, cwd)
            continue
        if name in ("pushd", "popd"):
            cwd, stack = dir_stack(name, args, cwd, stack)
            continue
        here = cwd
        for d in dirs:  # `env -C d`, `sudo -D d`: this command only
            here = cd_target([d], here) if not d.startswith("-") else None
        script = shell_script(args) if name in SHELLS else None
        if script is not None:
            out += inner(script, here, ())
            continue
        if rest is not None:
            if name in SHELLS and reads_stdin(args):
                rest += feed
            if name not in heads and name not in TEXT_COMMANDS:
                rest.append(" ".join(args))
        if name in heads:
            out.append((name, args, prefix, here))
    for body in bodies[k:]:  # a literal %SUBST% in the command leaves the count short
        out += inner(body, cwd, stack)
    return out
