"""PreToolUse(Bash) check for gh calls that publish text; hooks/gh-publish-check.sh runs it.

A publishing call is `gh pr create|new|edit|comment|review|merge|close|reopen`, `gh issue
create|new|edit|comment|close|reopen`, or `gh api` (any endpoint). Every other gh form gets no
output. For each publishing call in a Bash command (through chains, `cd x &&`, wrappers,
substitutions and literal `bash -c` scripts, read with hooks/bash_words.py), three checks:

1. Files the call reads: `-F/--body-file`, `--recover`, `-T/--template` (pr create only; issue
   create's -T names a template), api `--input`, and api `-F/--field key=@path`. Each resolves
   against the call's cwd, and passes only when its realpath lies under a write root and off
   the sandbox's read denies. The write roots (write_roots) are the realpath of
   $CLAUDE_PROJECT_DIR (ignored when unset, empty, relative, `/` or the passwd home itself)
   and of /tmp/claude-<uid> (the sandbox's $TMPDIR and the scratchpad live there; on macOS its
   realpath is under /private/tmp): gh runs outside the sandbox, so a file the session could
   never have written, a symlink in the project pointing out of it included, is refused. The
   read denies are filesystem.denyRead of the user, managed and project settings (the
   project's $CLAUDE_PROJECT_DIR/.claude/settings.json and settings.local.json, which can only
   add to the list) plus policy.toml's [protect] read_denied, and the project files' own
   `Read(...)` deny rules (rule_covers). A file that isn't regular, is
   over FILE_MAX or can't be read is refused too, and a settings or policy file that won't
   parse, or holds one of those lists in another shape, denies, since skipping it would drop its list. A value of `-` (stdin: `--body-file
   -`, api `--input -` or `-F key=@-`) always denies: a redirect or heredoc runs gh inside the
   sandbox, where it has no GitHub credential (probe 2, below).
2. Private denylists. The index is <passwd home>/.config/dotclaude/gh-denylists, never moved by
   $HOME or $XDG_CONFIG_HOME (a project's settings can set those for a hook): one denylist path
   per line, `~/` for the passwd home, `#` comments and blank lines skipped. Each list has the
   same format, one entry per line, matched as a case-insensitive substring of every argument
   word (titles, bodies, comments, api fields, the endpoint) and every file read, but for a
   `--match-head-commit` value that is a sha (7 to 40 hex digits). A missing
   index turns this check off. An index that can't be read or decoded, or that names a list
   that is missing or can't be read, DENIES every publishing call; that reason names the list
   by its line in the index, never by its own path. While a list is active, text this parser
   can't read also denies: an expansion, `$((...))` or an ANSI-C `$'...'` word (the endpoint
   is exempt). A `$(...)` or backtick in a publishing call's own words always denies, list or
   not: it runs gh inside the sandbox with no credential (probe 2). A deny never holds the
   matched word or a list's path: it names the field, the line in that text, the list's line
   in the index and the entry's line in the list.
3. Writes that need Hayden's click. The merge ask lives here, not in a settings rule, which
   matched any call whose text said "merge" and so prompted on reads (Hayden, 2026-12-02);
   `Bash(gh pr merge*)` stays in settings.json. A deny wins over an ask.
   - GraphQL (an endpoint built by an expansion, or a path whose last segment starts with
     `graphql`; told from the path's shape, never a substring of the URL): ASKS when a field value, the --input, a read file or the endpoint's own decoded text
     (a query may ride in `graphql?query=`; not scanned when an expansion builds the endpoint,
     since a GET mutation breaks the GraphQL-over-HTTP spec) holds the token `mutation`, or
     when one can't be read. GraphQL writes only through a mutation, so every merge mutation
     (mergePullRequest, mergeBranch, enqueuePullRequest, enablePullRequestAutoMerge) asks; the
     reason names the merge when the text calls one. An --input that parses as JSON is also
     read decoded, since an escape such as \\u006d can spell the token.
   - REST: ASKS when the method isn't GET and the path names a merge: under
     `repos/<owner>/<repo>/`, a later segment starting with `merge` (pulls/N/merge, merges,
     merge-upstream), or on any other path shape any segment that does. The method is gh's:
     the last -X/--method, else POST when a field or --input is given, else GET; only an exact
     `GET` reads, and a method built by an expansion or a method-override header is unknown.
     The path is judged with any scheme and host, query and fragment dropped, percent-decoded,
     casefolded, and both as written and with `..` resolved. An endpoint that can't be read
     ASKS whenever the method isn't GET; so does one gh or bash fills in later ({branch} or
     :branch, which may hold slashes, or any brace but {owner} and {repo}), and an {owner} or
     {repo} placeholder past the owner and repo slots counts as a merge segment.
   A flag before gh's command word other than -R/--repo DENIES when a later word is pr, issue or
   api: cobra hands it on to the command (`gh -X PUT api ...` runs api with -X PUT), and which
   word it takes can't be told. A GET (the "is it merged" read of pulls/N/merge, a
     timeline read naming merge_queue) passes; REST still has no allow rule, so it meets the
     usual prompt or classifier, never a forced ask.

judge(event) returns ("deny" | "ask", reason) or None, for in-process callers:
hooks/practices_check.py stands down where this check denies, since when two PreToolUse hooks
deny one call Claude Code shows only the reason of the last to finish (2.1.319, measured).

The shim FAILS CLOSED for gh: if this module exits non-zero or prints something that isn't
JSON, it denies a command whose text has the word gh followed later by the word pr, issue or
api (`cd x && gh pr edit 5` included), and allows the rest. Stdlib only, and the syntax stays
3.9's.

Probe 2 (2026-12-01, Claude Code 2.1.333; the control `gh auth status` ran logged in): only a
line that is one plain gh call runs outside the sandbox, so only such a line can publish.
`"g"h auth status`, `gh auth status --{active,hostname=github.com}`, `gh auth status <
/dev/null`, a heredoc or a here-string on it all ran sandboxed with no gh credential, and an
earlier probe found $(), <(), &&, ;, | and > sandboxed too. Chains are still parsed (cheap, and
robust if Claude Code changes that); re-probe after a Claude Code update.

Accepted limits (accidents, not an adversary, are the target): what bash_words can't read is
left to the sandbox (a gh run by xargs, eval, find -exec, a `bash -c` script with an
expansion, or a script on stdin; a quote-split `"g"h`, brace-expanded flags and other
spellings the parser can't read), since on 2.1.333 any line other than one plain gh call runs
sandboxed with no credential (probe 2); a function, an alias or a script file isn't seen;
`gh alias` names; a body gh builds itself (`--fill`, `--editor`, `--web`); a single-quoted
`$X` or a `\\$` reads as an expansion; an unquoted glob in a word is scanned as written.
tests/setup/test_gh_publish_check.py holds the cases.
"""
import glob
import json
import os
import re
import stat
import sys
import time
from urllib.parse import unquote, unquote_plus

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
ATTACH_MAX = 10 << 20  # an --attach upload, scanned whole: GitHub's cap for an image
LIST_MAX = 1 << 20  # the index, and each list
CMD_MAX = 64 << 10  # practices_check.py's CMD_MAX: a longer command can outlast the 5 s kill
SHOWN = 8  # problems listed in one deny
TAG = "[gh-publish]"

GH_WORD = re.compile(r"(?<![\w.-])gh(?![\w-])")
MUTATION = re.compile(r"\bmutation\b")
# A called field name, to spot one that merges or queues a merge (mergePullRequest, mergeBranch,
# enqueuePullRequest, enablePullRequestAutoMerge): it only names the case in the ask's reason.
# Anchored at a word start, so a long word run is tried once, never from each of its letters
# (review round 3: a leading \w* took 6 s on 30,000 letters, past the shim's 4 s kill).
CALLED_FIELD = re.compile(r"\b\w+(?=\s*\()")
# gh fills {owner}, {repo} and {branch} (and :owner, :repo, :branch) in the endpoint after this
# check reads it. An owner or repo placeholder outside its own slot, or any other brace (bash
# may expand {m..m} or {a,b} unquoted), leaves the path unknown; {branch} may hold slashes.
PLACEHOLDER = re.compile(r"\{(?:owner|repo)\}|:(?:owner|repo)\b")
UNKNOWN_FILL = re.compile(r"\{(?!(?:owner|repo)\})|:branch\b")
SCHEME_HOST = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/?#]*")
EXPANSION = re.compile(r"\$[A-Za-z_{(0-9@*#?!$]")
STDIN_REASON = ("gh can't read a body from stdin here: a redirect or heredoc runs gh inside the "
                "sandbox with no GitHub credential. Write the body to a file in the project or "
                "$TMPDIR and pass its literal path")
SUBST_REASON = ("a `$(...)` or backtick in a gh call's own words runs gh inside the sandbox with "
                "no GitHub credential. Write the body to a file in the project or $TMPDIR and "
                "pass its literal path")

# The flags of each publishing form, as gh 2.106.0's `gh help <form>` lists them (FLAGS and
# INHERITED FLAGS): VALUE_FLAGS the value-taking ones, BOOL_FLAGS the rest, each {long: short or
# None}. A flag in neither is refused: gh's next flag may take a file it uploads. The test pins
# both to the installed gh, each flag it lists in the right table (an older gh lists fewer). A
# bundle such as `-dF b.md` reads through them: d is a boolean, so b.md is F's value.
_PR_CREATE = {"--assignee": "-a", "--attach": None, "--base": "-B", "--body": "-b",
              "--body-file": "-F", "--head": "-H", "--label": "-l", "--milestone": "-m",
              "--project": "-p", "--recover": None, "--reviewer": "-r", "--template": "-T",
              "--title": "-t", "--repo": "-R"}
_EDIT = {"--add-assignee": None, "--add-label": None, "--add-project": None, "--attach": None,
         "--body": "-b", "--body-file": "-F", "--milestone": "-m", "--remove-assignee": None,
         "--remove-label": None, "--remove-project": None, "--title": "-t", "--repo": "-R"}
_COMMENT = {"--attach": None, "--body": "-b", "--body-file": "-F", "--repo": "-R"}
_ISSUE_LINKS = {"--blocked-by": None, "--blocking": None, "--parent": None, "--type": None}
VALUE_FLAGS = {
    ("pr", "create"): _PR_CREATE,
    ("pr", "edit"): dict(_EDIT, **{"--add-reviewer": None, "--base": "-B",
                                   "--remove-reviewer": None}),
    ("pr", "comment"): _COMMENT,
    ("pr", "review"): {"--body": "-b", "--body-file": "-F", "--repo": "-R"},
    ("pr", "merge"): {"--author-email": "-A", "--body": "-b", "--body-file": "-F",
                      "--match-head-commit": None, "--subject": "-t", "--repo": "-R"},
    ("pr", "close"): {"--comment": "-c", "--repo": "-R"},
    ("pr", "reopen"): {"--comment": "-c", "--repo": "-R"},
    ("issue", "reopen"): {"--comment": "-c", "--repo": "-R"},
    ("issue", "create"): dict({k: v for k, v in _PR_CREATE.items()
                               if k not in ("--base", "--head", "--reviewer")}, **_ISSUE_LINKS),
    ("issue", "edit"): dict(_EDIT, **{"--add-blocked-by": None, "--add-blocking": None,
                                      "--add-sub-issue": None, "--parent": None,
                                      "--remove-blocked-by": None, "--remove-blocking": None,
                                      "--remove-sub-issue": None, "--type": None}),
    ("issue", "comment"): _COMMENT,
    ("issue", "close"): {"--comment": "-c", "--duplicate-of": None, "--reason": "-r",
                         "--repo": "-R"},
    ("api",): {"--cache": None, "--field": "-F", "--header": "-H", "--hostname": None,
               "--input": None, "--jq": "-q", "--method": "-X", "--preview": "-p",
               "--raw-field": "-f", "--template": "-t"},
}
_HELP = {"--help": None}
_COMMENT_BOOLS = {"--create-if-none": None, "--delete-last": None, "--edit-last": None,
                  "--editor": "-e", "--web": "-w", "--yes": None, **_HELP}
BOOL_FLAGS = {
    ("pr", "create"): {"--draft": "-d", "--dry-run": None, "--editor": "-e", "--fill": "-f",
                       "--fill-first": None, "--fill-verbose": None,
                       "--no-maintainer-edit": None, "--web": "-w", **_HELP},
    ("pr", "edit"): {"--remove-milestone": None, **_HELP},
    ("pr", "comment"): _COMMENT_BOOLS,
    ("pr", "review"): {"--approve": "-a", "--comment": "-c", "--request-changes": "-r",
                       **_HELP},
    ("pr", "merge"): {"--admin": None, "--auto": None, "--delete-branch": "-d",
                      "--disable-auto": None, "--merge": "-m", "--rebase": "-r",
                      "--squash": "-s", **_HELP},
    ("pr", "close"): {"--delete-branch": "-d", **_HELP},
    ("pr", "reopen"): _HELP,
    ("issue", "reopen"): _HELP,
    ("issue", "create"): {"--editor": "-e", "--web": "-w", **_HELP},
    ("issue", "edit"): {"--remove-milestone": None, "--remove-parent": None,
                        "--remove-type": None, **_HELP},
    ("issue", "comment"): _COMMENT_BOOLS,
    ("issue", "close"): _HELP,
    ("api",): {"--allow-escape-sequences": None, "--include": "-i", "--paginate": None,
               "--silent": None, "--slurp": None, "--verbose": None, **_HELP},
}
# The flags whose value is a file gh reads and posts (api's --field reads one only for @path).
FILE_FLAGS = {form: {"--body-file"} & set(flags) for form, flags in VALUE_FLAGS.items()}
FILE_FLAGS[("pr", "create")] = {"--body-file", "--template", "--recover"}
FILE_FLAGS[("issue", "create")] = {"--body-file", "--recover"}
FILE_FLAGS[("api",)] = {"--input"}
for _form in (("pr", "create"), ("pr", "edit"), ("pr", "comment"), ("issue", "create"),
              ("issue", "edit"), ("issue", "comment")):
    FILE_FLAGS[_form] = FILE_FLAGS[_form] | {"--attach"}
# Flags that shape the request or its output, never text GitHub shows: scanned for an entry, but
# an expansion in them (a jq `$var`) doesn't refuse the call.
UNSENT = {"--jq", "--template", "--cache", "--hostname", "--method", "--preview", "--header",
          "--match-head-commit"}
# A --match-head-commit value that is a sha, whole or cut short: never scanned, since a short
# hex-only entry is a substring of some shas by chance, and GitHub shows the pin nowhere (gh
# sends it as expectedHeadOid). Any other value of that flag is scanned.
PINNED_SHA = re.compile(r"[0-9a-fA-F]{7,40}")
ALIASES = {"new": "create"}
PUBLISHING = {"pr": {"create", "edit", "comment", "review", "merge", "close", "reopen"},
              "issue": {"create", "edit", "comment", "close", "reopen"}}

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

def _read_object(path, what, reread_empty=True):
    """The JSON object in a settings file; {} when it is missing or empty (the sandbox mounts
    /dev/null over a protected path a project lacks). One reread after 0.1 s, since Claude Code
    rewrites settings in place; with reread_empty off, an empty file is {} at once (a project's
    files, where an empty one is usually that mount's leftover, and the wait would be paid on
    every call). Unusable for anything else. From delegation_common.read_object."""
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
            if not reread_empty:
                return {}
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
_RULES = []  # the paths of the project's own Read deny rules, set by read_denied()


def _part(obj, key, kind, path):
    """obj[key], an empty kind when it is missing or null; Unusable when it is anything else."""
    value = obj.get(key)
    if value is None:
        return kind()
    if not isinstance(value, kind):
        raise Unusable(f"{key} in settings file {path} is not "
                       f"{'a list' if kind is list else 'an object'}")
    return value


GLOB_TOKEN = re.compile(r"\*\*/|\*\*|\[[^\]/]+\]|.", re.S)
GLOB_AS = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}


def rule_covers(rule, path, *bases):
    """Whether a Read(rule) of a project's settings covers the absolute path. `//x` starts at the
    root, `~/x` at the passwd home and `/x` at the project, bases[0]; `x` and `./x` start at each
    of bases (the docs don't say which folder counts), at any depth when x is one name. `*` stays
    in one name and `**` doesn't, a rule for a folder covers what is in it, and `[...]` is read
    as any one character, so a doubt refuses."""
    rule = re.sub(r"\\(.)", r"\1", rule)  # an escaped space, as in .gitignore
    if rule.startswith("//"):
        bases, rule = ("/",), rule[2:]
    elif rule.startswith("~/"):
        bases, rule = (passwd_home() or "/",), rule[2:]
    elif rule.startswith("/"):
        bases, rule = bases[:1], rule[1:]
    else:
        rule = re.sub(r"^(\./)+", "", rule)
        if "/" not in rule.rstrip("/"):
            rule = "**/" + rule
    parts = [p for p in rule.split("/") if p not in ("", ".")]
    k = next((i for i, p in enumerate(parts) if re.search(r"[*?\[]", p)), len(parts))
    tail = "".join(GLOB_AS.get(t, "[^/]" if len(t) > 1 else re.escape(t))
                   for t in GLOB_TOKEN.findall("/".join(parts[k:])))
    for base in filter(None, bases):  # the literal folders first, links in them followed too
        folder = os.path.join(base, *parts[:k])
        for d in {os.path.normpath(folder), os.path.realpath(folder)}:
            for p in {os.path.normpath(path), os.path.realpath(path)}:
                if p != d and not p.startswith(d.rstrip("/") + "/"):
                    continue
                if not tail or re.fullmatch(tail + "(?:/.*)?", p[len(d.rstrip("/")) + 1:], re.S):
                    return True
    return False


def read_denied():
    """The sandbox's denyRead roots from the user, managed and project settings, plus
    policy.toml's [protect] read_denied, each as its expanded path and its realpath, with what a
    pattern matches now (delegation_common's sandbox_paths, read side only, plus the project's
    files, which can only add roots). `~/` is the passwd home, and a relative entry resolves against
    $CLAUDE_PROJECT_DIR. Fills _RULES with the project files' `Read(...)` deny rules on the way.
    Unusable when one of those files can't be read, or holds one of these keys in another shape,
    since its list can't be told."""
    if _DENIED:
        return _DENIED[0]
    home = passwd_home() or "/"
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home, ".claude")
    project = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    project = project if project.startswith("/") else None
    files = [os.path.join(config, "settings.json"), os.path.join(config, "settings.local.json"),
             MANAGED_SETTINGS]
    if project:
        files += [os.path.join(project, ".claude", "settings.json"),
                  os.path.join(project, ".claude", "settings.local.json")]
    entries = []
    del _RULES[:]
    for n, path in enumerate(files):
        settings = _read_object(path, "settings file", reread_empty=n < 3)
        fs = _part(_part(settings, "sandbox", dict, path), "filesystem", dict, path)
        entries += [p for p in _part(fs, "denyRead", list, path) if isinstance(p, str)]
        if n >= 3:  # the project's
            deny = _part(_part(settings, "permissions", dict, path), "deny", list, path)
            _RULES.extend("//**" if r == "Read" else r[len("Read("):-1] for r in deny
                          if isinstance(r, str) and re.fullmatch(r"Read(\(.+\))?", r))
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
        if p == "~" or p.startswith("~/"):
            p = home + p[1:]
        elif not p.startswith("/") and project:
            p = os.path.join(project, p)
        p = os.path.normpath(p)
        # The sandbox expands a pattern as each command starts, so its matches count here too, as
        # they are when this call is checked (delegation_common's with_matches).
        p = p.removesuffix("/**") or "/"  # the folder itself
        for q in [p, *(glob.glob(p, include_hidden=True) if glob.has_magic(p) else ())]:
            roots |= {q, os.path.realpath(q)}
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


def _lines(path, shown, index=False):
    """The decoded lines of the index or a list; None when the index is missing. shown names
    the file in an Unusable message: a list's own path may hold an entry, so never that."""
    try:
        raw = read_plain(path, LIST_MAX + 1)
    except (FileNotFoundError, NotADirectoryError):
        if index:
            return None
        raise Unusable(f"{shown} is missing") from None
    except OSError as e:
        raise Unusable(f"{shown} can't be read ({e.strerror or type(e).__name__})") from None
    if len(raw) > LIST_MAX:
        raise Unusable(f"{shown} is over {LIST_MAX} bytes")
    try:
        return raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        raise Unusable(f"{shown} isn't UTF-8") from None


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
    lines = _lines(index, f"the denylist index {index}", index=True) if index else None
    entries = []
    home = passwd_home()
    for n, name in _wanted(lines or ()):
        if (name == "~" or name.startswith("~/")) and home:
            name = home + name[1:]
        if not name.startswith("/"):
            raise Unusable(f"line {n} of the denylist index {index} isn't an absolute path")
        for k, entry in _wanted(_lines(name, f"the list on line {n} of {index}")):
            entries.append(Entry(entry.casefold(), (name, k), n))
    _LISTS.append((index, entries))
    return _LISTS[0]


def holds_entry(text, entries):
    folded = text.casefold()
    return any(e.key in folded for e in entries)


def first_hit(text, entries):
    """(line number in text, Entry) for the first entry text holds, or None."""
    folded = text.casefold()
    for e in entries:
        j = folded.find(e.key)
        if j >= 0:
            return folded.count("\n", 0, j) + 1, e
    return None


# --- reading the command ----------------------------------------------------------------------

class Call:
    """One gh call: its args, and the cwd it runs in (None when a cd can't be followed)."""

    def __init__(self, args, cwd):
        self.args, self.cwd = args, cwd


def gh_calls(command, cwd, bw, out, depth=0, stack=()):
    """Append a Call to out for each gh call in command. Mirrors bash_words.calls(): a cd, pushd
    and popd are followed, a subshell's ends at its `)`, and each substitution body and literal
    `bash -c` script is read from the cwd in force where it sits. Raises ValueError when the
    command can't be parsed."""
    if depth > bw.NEST_MAX:
        raise ValueError(f"substitutions nested over {bw.NEST_MAX} deep")
    bodies, outer, k = [], [], 0
    stack = None if stack is None else list(stack)
    for kind, words, n, _ in bw._split(bw.prepass(command, bodies)):
        if kind == "(":
            outer.append((cwd, stack))
            continue
        if kind == ")":
            cwd, stack = outer.pop() if outer else (cwd, stack)
            continue
        for body in bodies[k:k + n]:
            gh_calls(body, cwd, bw, out, depth + 1, stack)
        k += n
        if not words:
            continue
        dirs = []
        name, args, _ = bw.command_words(words, {"gh"} | bw.SHELLS, dirs)
        if name == "cd":
            cwd = bw.cd_target(args, cwd)
            continue
        if name in ("pushd", "popd"):
            cwd, stack = bw.dir_stack(name, args, cwd, stack)
            continue
        here = cwd
        for d in dirs:
            here = bw.cd_target([d], here) if not d.startswith("-") else None
        script = bw.shell_script(args) if name in bw.SHELLS else None
        if script is not None:
            gh_calls(script, here, bw, out, depth + 1, ())
        elif name == "gh":
            out.append(Call(args, here))
    for body in bodies[k:]:
        gh_calls(body, cwd, bw, out, depth + 1, stack)


def unreadable(text):
    """Whether text still holds something the shell would expand."""
    return bool(EXPANSION.search(text)) or any(p in text for p in (
        "%SUBST%", "%ANSI%", "%ARITH%"))


def endpoint_paths(endpoint):
    """The endpoint's path as two segment lists, as written and with `..` resolved: any
    `scheme://host` prefix, `?query` and `#fragment` dropped, percent-decoded, casefolded, empty
    and `.` segments dropped, and a leading `api/v3` (GHES) dropped. A check that asks on either
    list can't be dodged by a spelling GitHub or gh normalises."""
    path = SCHEME_HOST.sub("", endpoint, count=1)
    path = unquote(re.split(r"[?#]", path, maxsplit=1)[0]).casefold()
    raw = [s for s in path.split("/") if s and s != "."]
    resolved = []
    for s in raw:
        if s == "..":
            resolved = resolved[:-1]
        else:
            resolved.append(s)
    return [segs[2:] if segs[:2] == ["api", "v3"] else segs for segs in (raw, resolved)]


def graphql_path(segs):
    """Whether a path's last segment starts with graphql (graphql.json and graphql;x too, since
    GitHub's routing there is unprobed; review round 1). Told from the path's shape, never a
    substring of the URL. A fill gh makes later ({branch}) isn't counted: with a method other
    than GET a blind endpoint asks anyway, and a GET mutation needs both a crafted branch name
    and GitHub breaking the GraphQL-over-HTTP spec (review rounds 4 to 6; accepted limit)."""
    return bool(segs) and segs[-1].startswith("graphql")


def merge_path(segs):
    """Whether a path's segments name a merge: under `repos/<owner>/<repo>/`, a later segment
    starting with `merge` (pulls/N/merge, merges, merge-upstream); on any other shape, any
    segment that does (fail closed). Owner and repo are skipped: a repo may be named merge-x."""
    rest = segs[3:] if len(segs) >= 3 and segs[0] == "repos" else segs
    return any(s.startswith("merge") or PLACEHOLDER.search(s) for s in rest)


def api_method(opts):
    """gh api's HTTP method: the last -X/--method, else POST when a field or --input is given,
    else GET. None when it can't be read: an expansion, or a method-override header."""
    methods = [v for n, v, _ in opts if n == "--method" and v is not None]
    if any(n == "--header" and v and "method-override" in v.casefold() for n, v, _ in opts):
        return None
    if methods:
        return None if unreadable(methods[-1]) else methods[-1]
    if any(n in ("--field", "--raw-field", "--input") for n, _, _ in opts):
        return "POST"
    return "GET"


def merge_field(text):
    """Whether text calls a field whose name holds merge or enqueue."""
    return any(w in m.group().casefold() for m in CALLED_FIELD.finditer(text)
               for w in ("merge", "enqueue"))


def json_strings(value):
    """Every string in a decoded JSON value, keys included. A stack, not recursion: Python
    3.12's decoder takes nesting deeper than the interpreter's recursion limit (review round 1:
    a RecursionError here escaped judge, and the shim then denied every gh call)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def leading_flag(args):
    """The first flag before gh's command word, other than -R/--repo, when a later word is pr,
    issue or api; else None. Cobra hands it on to the command (gh 2.89.0, probed 2026-12-05:
    `gh -X POST api rate_limit` reached the auth step, and `gh -Z api rate_limit` read api as
    -Z's value), and form_of can't tell which word such a flag takes (review round 2)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-R", "--repo"):
            i += 2
            continue
        if a.startswith("--repo=") or (a.startswith("-R") and len(a) > 2):
            i += 1
            continue
        if a.startswith("-") and a != "-":
            return a if any(w in ("pr", "issue", "api") for w in args[i + 1:]) else None
        return None
    return None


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


def parse_flags(words, value, boolean=None):
    """pflag's reading of [(index, word)]: ([(long flag, value, index of the value's word)],
    [(index, positional word)]). --flag value, --flag=value, -f value, -fvalue, -f=value and
    bundles (-dF x, -dFx, -dF=x) are read through value ({long: short}); `--` ends the flags.
    A short letter neither value nor boolean ({long: short}) lists comes back as ("-x", None,
    index), for the caller to refuse."""
    shorts = {s[1]: long_ for long_, s in value.items() if s}
    bools = {s[1] for s in (boolean or {}).values() if s}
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
                if boolean is not None and c not in bools:
                    opts.append((f"-{c}", None, k))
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
        """Where an entry sits: the list's line in the index and the entry's line in the list.
        Never the list's own path, which is private (the index is the one known path)."""
        return f"the list on line {e.index_line} of {self.index}, its line {e.where[1]}"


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


def read_file(v, call, label, path_word, name_ok=False, limit=None):
    """The text of a file the call reads, or None after recording why it is refused. With
    name_ok (pr create's -T), a value that names no file passes as "": gh may read it as a
    template name, which it looks up in the repo's own template dirs."""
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
    if name_ok and not os.path.lexists(path):
        return ""
    try:
        root = path_conflict(path, read_denied())
    except Unusable as e:
        v.denies.append(f"{label}: the sandbox's read denies can't be checked ({v.safe(str(e))})")
        return None
    if root:
        v.denies.append(f"{label} ({shown}) lies under the sandbox read deny {v.safe(root)}")
        return None
    project = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    rule = next((r for r in _RULES if rule_covers(r, path, project, call.cwd)), None)
    if rule:
        v.denies.append(f"{label} ({shown}) lies under the project's read deny "
                        f"Read({v.safe(rule)})")
        return None
    if not path_conflict(path, write_roots()):
        v.denies.append(f"{label} ({shown}) lies outside the project and the session's temp "
                        "dir: copy the body into the project or $TMPDIR and pass that path")
        return None
    try:
        limit = FILE_MAX if limit is None else limit
        raw = read_plain(os.path.realpath(path), limit + 1)
    except OSError as e:
        v.denies.append(f"{label} ({shown}) can't be read ({e.strerror or e})")
        return None
    if len(raw) > limit:
        v.denies.append(f"{label} ({shown}) is over {limit} bytes")
        return None
    return raw.decode("utf-8", "replace")


def file_read(v, call, name, value):
    """(label, text, readable) for a flag whose value names a file, or None when the read is
    refused (recorded in v): `-` (stdin) always is. api's `-F key=@path` gives the key in the
    label."""
    key, target = "", value
    if name == "--field":
        key, _, target = value.partition("=")
        target = target[1:]
    label = f"`{name} {v.safe(key)}`" if key else f"`{name}`"
    if name == "--attach":
        return attach_read(v, call, label, value)
    if target == "-":
        v.denies.append(f"{label}: {STDIN_REASON}")
        return None
    text = read_file(v, call, label, target, name_ok=name == "--template")
    return None if text is None else (f"{label} ({v.safe(target)})", text, True)


def attach_read(v, call, label, value):
    """--attach's `<file>#<alt text>`: the file before the #. With one #, a file named the whole
    value is read too, since either may be the one gh uploads; with more, which # ends the name
    is unclear, so it is refused."""
    if value.count("#") > 1:
        v.denies.append(f"{label} ({v.safe(value)}) holds more than one #, so the file it names "
                        "is unclear: rename the file or drop the alt text")
        return None
    path = value.partition("#")[0]
    texts = []
    for word in dict.fromkeys((path, value)):
        if word != path and not os.path.lexists(os.path.join(call.cwd or "", word)):
            continue
        if word == "-":
            v.denies.append(f"{label}: {STDIN_REASON}")
            return None
        text = read_file(v, call, label, word, limit=ATTACH_MAX)
        if text is None:
            return None
        texts.append(text)
    return f"{label} ({v.safe(path)})", "\n".join(texts), True


def judge_call(v, call, bw):
    if any(bw.SUBST in a for a in call.args):
        v.denies.append(SUBST_REASON)
        return
    lead = leading_flag(call.args)
    if lead is not None:
        v.denies.append(f"`{v.safe(lead)}` comes before gh's command word, where this check "
                        "can't tell which word it takes: put every flag after the command "
                        "(`gh api -X PUT ...`, not `gh -X PUT api ...`)")
        return
    form, words = form_of(call.args)
    opts, pos = parse_flags(words, VALUE_FLAGS[form], BOOL_FLAGS[form])
    known = VALUE_FLAGS[form].keys() | BOOL_FLAGS[form].keys()
    unknown = [n for n in dict.fromkeys(n for n, _, _ in opts) if n not in known]
    for name in unknown:  # a short letter parse_flags couldn't place comes back as "-x"
        v.denies.append(f"`{v.safe(name)}` is a flag this check doesn't know for "
                        f"`gh {' '.join(form)}`, so it can't tell what gh reads or posts")
    if unknown:
        return
    api = form == ("api",)
    endpoint = pos[0][1] if api and pos else None
    blind = endpoint is not None and (unreadable(endpoint) or bool(UNKNOWN_FILL.search(endpoint)))
    shown_path = endpoint is not None and not unreadable(endpoint)  # braces and all
    paths = endpoint_paths(endpoint) if shown_path else []
    graphql = (endpoint is not None and not shown_path) or any(graphql_path(s) for s in paths)
    query = []  # (text, readable) of each field and input, for the graphql check
    # A query may ride in the URL (graphql?query=...), braces and all. An endpoint built by an
    # expansion isn't scanned: with a method other than GET it asks below, and a GET mutation
    # breaks the GraphQL-over-HTTP spec (unprobed against GitHub), so a GET read stays quiet.
    if graphql and shown_path:
        query.append((unquote_plus(endpoint), True))
    for name, value, _ in opts:
        if value is None or name == "--repo":  # where it goes, never what it says
            continue
        if name == "--match-head-commit" and PINNED_SHA.fullmatch(value):
            continue
        if name in FILE_FLAGS[form] or (
                api and name == "--field" and value.partition("=")[2][:1] == "@"):
            got = file_read(v, call, name, value)
            if got:
                check_text(v, *got)
                query.append(got[1:])
                if name == "--input":  # a JSON escape (backslash-u006d) can spell mutation
                    try:
                        decoded = json.loads(got[1])
                    except (ValueError, RecursionError):  # GitHub rejects it as sent
                        decoded = None
                    query.append(("\n".join(json_strings(decoded)), True))
            alt = value.partition("#")[2] if name == "--attach" else ""
            if alt:  # gh posts it as the image's alt text
                check_text(v, "`--attach` alt text", alt, not unreadable(alt))
            continue
        label = f"`{name}`"
        if api and name in ("--field", "--raw-field"):
            label = f"field `{v.safe(value.partition('=')[0])}`"
            query.append((value, not unreadable(value)))
        check_text(v, label, value, name in UNSENT or not unreadable(value))
    for n, (_, word) in enumerate(pos):
        first = api and n == 0
        check_text(v, "the endpoint" if first else f"argument {n + 1}", word,
                   first or not unreadable(word))
    if api:
        method = api_method(opts)
        shown = v.safe(endpoint or "")
        if method != "GET" and blind:
            v.asks.append(f"This `gh api` call's endpoint can't be read and its method is "
                          f"{method or 'unknown'}, so it may merge or queue a merge on GitHub")
        elif method != "GET" and any(merge_path(segs) for segs in paths):
            v.asks.append(f"This `gh api` call merges or queues a merge on GitHub "
                          f"(`{method or 'an unknown method'} {shown}`)")
    if graphql:
        mutations = [t for t, _ in query if MUTATION.search(t)]
        if any(merge_field(t) for t in mutations):
            v.asks.append("This `gh api graphql` call sends a mutation that merges or queues a "
                          "merge on GitHub")
        elif mutations:
            v.asks.append("This `gh api graphql` call sends a mutation, which writes to GitHub")
        elif any(not ok for _, ok in query):
            v.asks.append("This `gh api graphql` call's query can't be read, so it may be a "
                          "mutation, which writes to GitHub")


def publishing(call):
    return form_of(call.args) is not None or leading_flag(call.args) is not None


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
    calls = []
    try:
        gh_calls(command, cwd, bw, calls)
    except (ValueError, RecursionError) as e:
        return "deny", (f"{TAG} This command names gh but can't be parsed ({type(e).__name__}), "
                        "so its gh calls can't be checked.")
    calls = [c for c in calls if publishing(c)]
    if not calls:
        return None
    try:
        index, entries = denylist()
    except Unusable as e:
        return "deny", f"{TAG} The private denylists can't be read, so no gh call publishes: {e}."
    v = Verdict(entries, index)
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
