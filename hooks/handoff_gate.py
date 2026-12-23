"""PreToolUse(Bash) gate: a PR goes ready, merges or opens non-draft only after a current
handoff; hooks/handoff-gate.sh runs it.

What it judges: what can log in. Claude Code runs a sandboxed Bash command outside the sandbox,
where gh has its login, when the line matches an excludedCommands pattern. Probed 2026-12-05 on
Claude Code 2.1.337 (the shell is zsh): a bare `gh auth status` was logged in, and so were
`\\ngh auth status` (a leading newline), `# comment\\ngh auth status` (a leading comment line)
and `gh auth status $HANDOFF_GATE_PROBE_UNSET` (a `$` expansion in a gh-first line);
`"g"h auth status | head -3`, `eval gh auth status`, a backslash continuation (`gh auth \\` then
`status`), a brace word (`--hostname={github.com,github.com}`) and `gh auth status >! /dev/null;
echo ...` (a chain) were not. Nor were a quoted, escaped, pathed or env-prefixed gh, each alone
(`"g"h auth status`, `\\gh auth status`, `/usr/bin/gh auth status`, `GH_REPO=o/r gh auth
status`; review 7's probes): Claude Code exempts only a first word that is literally gh, which
is what gh_first tests. The session env held no GH_TOKEN, GITHUB_TOKEN or
GH_ENTERPRISE_TOKEN. gh_publish_check.py's probe 2 found the same on 2.1.333. The gh
excludedCommands patterns (settings.json) are gh pr, run, issue, api and search, gh repo view
and list, gh auth status and gh release list and view: `gh <alias>` and `gh <extension>` never
run exempt. Re-probe after a Claude Code update. So (route):
  where       The strict rule applies wherever gh can run with its login: any sandbox-off
              command, and a sandboxed one whose first word, after leading blank and comment
              lines, is literally gh. Any other sandboxed command is allowed: gh there has no
              login, so it can't publish.
  strict      The command must read under a fixed alphabet (strict_segments), else it refuses,
              since its flat text (flat: backslash-newlines, then quotes and backslashes taken
              out, so `g\\<newline>h`, which zsh joins, reads as gh) names gh. Outside quotes a
              word holds only [A-Za-z0-9_./:,@%+=-] (no `=` first); single-quoted text is literal;
              double-quoted text holds no `$`, backtick or backslash. Commands are split at `|`,
              `||`, `&&`, `;` and newlines; a redirect is `>`, `>>`, `1>` or `2>` with a target
              of word characters, which may start with a bare `$NAME` or `${NAME}` (`>
              $TMPDIR/b.md`: zsh neither splits nor globs it, and a redirect can't change gh's
              argv), or `2>&1` or `>&2`; a line starting with `#` is a comment. Nothing else
              reads: `$` in any other place or form, a backtick, parentheses, braces, `!`,
              a glob, `~`, `^`, a `#` mid-line, a lone `&`, any `<` (zsh reads `<1-1>` as a
              numeric-range glob: review 6), a backslash, a character outside printable ASCII
              outside quotes (an NBSP or \\r is a blank to some readers and part of a word to
              zsh).
  segments    A segment whose first word is a bare gh is a gh call, judged in full, below.
              Sandbox-off, a first word that is no gh builtin or alias is an extension, which
              runs with gh's login: it refuses, as does `gh extension exec <ext>`, and so does
              `gh config set` of browser, pager, editor, prompt or http_unix_socket, or of a key
              it can't read: a later exempt call (`gh pr view --web`) would run what it names
              with the login (config_or_exec). Sandboxed, gh config is no exempt pattern and
              gh's config dir is unwritable. A `cd <literal>` sets the cwd of the gh calls
              after it when it starts its and-or list or follows only `&&`s in it, and `&&`, `;`,
              a newline or the end follows it; any other cd leaves the cwd unknown, which refuses
              a gated call (zsh runs a cd in a pipeline in a subshell). Any other segment refuses
              when a word, quotes taken out, is gh or ends in /gh (a prefix, wrapper or
              precommand such as env, sudo, repeat or noglob, a quoted or pathed gh), or when it
              runs a script given as text or changes how later commands run (runs_text: a shell,
              eval or xargs as the first word or after a launcher such as env, nice or find
              -exec, but not as a plain argument (`| grep bash`); a state builtin, `read`,
              `let`, `print -v`, a reserved word, an assignment; a wrapper or interpreter that
              names gh). gh named only inside a quoted argument (`git commit -m
              "fix the gh docs"`) is text.
  too long    Over CMD_MAX, such a command refuses unread.
The refusal names the fix: spell values out (no $ or other expansion) and run gh as plain calls;
with a brace outside quotes it adds: quote the word, as in 'repos/{owner}/{repo}/pulls'. A
command that can't be read is often a wait loop, so that refusal ends with the two bare calls
that wait (WAIT).

Gated calls in a gh call, read with gh_publish_check.py's parse_flags (argv order kept, so
pflag's last spelling wins). A flag that turns a call off (`--undo`, `--disable-auto`,
`--draft`/`-d`, `--dry-run`, `--help`) counts by its last value as pflag's ParseBool reads it,
never by its presence: gh runs a command given --help=false (review 8, gh 2.89.0), and a value
ParseBool rejects reads as off, the stricter reading.
  ready   `gh pr ready` (not `--undo`); GraphQL markPullRequestReadyForReview
  merge   `gh pr merge` (not `--disable-auto`); GraphQL mergePullRequest,
          enablePullRequestAutoMerge, enqueuePullRequest, mergeBranch; REST: a non-GET whose
          path has `pulls`, a number, then a segment starting `merge`, or ends in `merges` (a
          branch merge, its head from the body's literal `head`). A branch merge's head of
          refs/heads/<b> is read as <b>; a SHA or another refs/ form names no branch and
          refuses in a repo with lanes (branch_head)
  create  `gh pr create|new` without `--draft`/`-d` (and not `--dry-run`); GraphQL
          createPullRequest, always; REST: a non-GET whose path ends in `pulls`, unless the
          body's own `draft` is true. Under the plain or fork rule the head branch must be
          pushed as it stands (check_pushed), else "push first".
A `gh api` call is read as gh_publish_check.py reads it (api_method, endpoint_paths,
graphql_path): the method is the last -X/--method, else POST with a field or --input, else GET,
and `GET` in any case reads (a lowercase get is GET or a method GitHub rejects); a method built
by an expansion or a method-override header can't be read, and refuses when the call names
pulls, merges or a gated mutation. A REST path is read without host, query and fragment,
percent-decoded and casefolded, from `repos/<o>/<r>/` or `repositories/<id>/`; a non-GET path
with a `.` or `..` segment or a `%2e` in any case refuses. The body is --input's top-level JSON
when there is one (gh then sends -f/-F fields in the query string), else the -f/-F fields. A
gated call that sets one field key twice (across -f and -F, in either order; a `key[]` array
aside) refuses: gh 2.89.0 refuses it too ("unexpected override existing field"), and the gate
never picks a winner. Any endpoint whose path's last segment starts with `graphql`
(`graphql.json` too) is GraphQL, unless it is not a GET and its path also names a REST merge or
`pulls`, which refuses; its query is read inline, from `-F query=@file` or from `--input`, with
JSON escapes decoded. Each GraphQL pullRequestId must be a literal node id or a
`$var` bound to one, every literal PR node id is judged, and a mutation with any part this can't
read refuses. A gh alias (sandbox-off only) is expanded from `gh alias list` (expand_alias). An
alias whose expansion holds any `$` (a $N placeholder) refuses, and so does one with a flag
before its name (`gh -R o/x rdy 5`): how gh hands such an alias its arguments isn't modelled
(review 7). Any other alias has its arguments appended, as gh does, and its expansion must
read as one command of words under the strict rule (alias_words: gh's google/shlex split drops
a `#` comment and keeps `|`, `;` and `>` in a word, so none of those reads); a `!` alias, a
shell script gh runs with its login, must read under the strict rule (its gh calls judged) or
refuses when it names gh. A flag before gh's command word, a non-GET endpoint built by an
expansion or holding a placeholder gh fills itself other than {owner}/{repo}, refuses.

Rules:
  lane    When the PR's repo has lanes on this machine (a lanes config in the state dir whose
          `# repo:` common dir has a remote pointing at it; from any clone) and the head branch
          is a lane's (its row in that repo's `lane ls --json`, by `branch` or
          `registered_branch`, read once per call): ready, merge and create refuse while
          `handoff-check --gate -C <lane path>` fails or the row's handoff_why is set. A lane record
          `lane ls` leaves out (lanelib's rejected) refuses every gated call in that repo. A
          config that can't be read or names no repo refuses ("can't tell").
  plain   Any other PR: ready and create refuse while `handoff-check --gate` fails in the
          worktree (`git worktree list`) that has the head branch checked out, or while a
          tracked STATUS.md there differs from HEAD's (its content hashed, so assume-unchanged
          and skip-worktree can't hide an edit); for ready that worktree's HEAD must be the PR's headRefOid. No
          such worktree refuses. Merge isn't gated here.
  fork    When the gh login can't push to the base repo (viewerPermission not ADMIN, MAINTAIN
          or WRITE), ready and create also refuse a PR that changes STATUS.md: the PR's files for
          ready, the local diff <remote>/<base>...<head> for create.
  repo    A --repo, URL or GH_REPO (the hook's environment, which a bare gh call inherits)
          naming a repo no remote of the cwd's checkout points at refuses: run it from a
          checkout of that repo.
The status file is the root STATUS.md (.lane/STATUS.md in a lane), as handoff-check reads it;
an untracked one (in .git/info/exclude) is fine. handoff-check runs as `--gate`: the record may
come from an earlier session of the lane (lane.json sessions[]), and outside a lane HEAD's commit
alone dates it, so the new session a /pass starts doesn't make the handoff it carries stale.
There is no setting and no off switch.

Fails closed: a gh failure, a timeout, an unreadable file, or an exception on a command whose
flat text names gh plus ready, merge, create, new or api refuses with the reason. The shim
refuses the same flat text when Python fails or prints non-JSON.

Every child runs in child_env() (the passwd home, a fixed PATH, the state and config dirs; no
GIT_* or other hook env). Every git gets --no-optional-locks and core.fsmonitor=false, the diff
--no-ext-diff --no-textconv, hash-object --no-filters: the gate runs sandbox-off in a repo whose
config the session can write. gh runs from GH_PATHS with cwd / and --repo spelled out (tests
patch run_gh). local_denies(event) is the part that needs no network, for
hooks/practices_check.py. Stdlib only.

Known limits:
- An upstream repo that tracks its own STATUS.md can't take a fork PR through this gate: the
  fork rule refuses any PR that changes STATUS.md, and handoff-check needs one in the checkout.
- `gh alias list`'s output format is unmeasured (the sandbox hides gh's config): the parser
  reads `name: expansion` lines with YAML single or double quoted values; a line it can't read
  makes that alias refuse when used.
- The model rests on the probes: if Claude Code ran a command whose first word isn't gh outside
  the sandbox, it could publish unjudged.
- Sandbox-off, gh the text never names passes: a gh hidden from the text (`${x}h pr ready 5`), a
  script file (`sh go.sh`), a shell alias or function from the session's shell snapshot (`g pr
  ready 5` with `alias g=gh`), or a program not in runs_text's lists that runs a script given
  as text (`git -c alias.x='!gh pr ready 5' x`, sed's `e`, make). Claude Code shows every
  sandbox-off call to the owner or the auto-mode classifier first.
- Sandbox-off, a file write can set what gh runs later: config_or_exec refuses gh's own
  `gh config set browser ...`, but `printf 'browser: x' >> $HOME/.config/gh/config.yml` (any
  program writing any file) isn't a gh call, and a gate on gh can't see it.
- The reader is checked against `zsh -f` by a differential over random commands built from a
  fixed set of about 50 atoms (words, quotes, redirects, operators, `<1-1>`, `%1`, `a:b` and
  the like): about 3,100 readable ones on 2026-12-05 gave gh the same args, with a file `1` in
  the cwd. That covers those atoms only: round 5's run had no `<n-m>` atom and missed the
  numeric-range glob review 6 found. An option set in the user's shell snapshot that changes
  word splitting, quoting or globbing other than rc_quotes (whose `''` is refused) isn't
  modelled. A cd's
  relative target is joined to the cwd: CDPATH and cdable_vars aren't read.
- STATUS.md is compared with HEAD's blob by content, CRLF read as LF; another eol or filter
  conversion reads as an uncommitted edit and refuses.
- With no selector, the PR is the cwd's current branch's by name; gh itself also follows the
  branch's push and merge config.
- The fork rule reads `gh pr view --json files`, which may stop short on a very large PR.
- lane.json's `path` (sandbox-writable) names the lane checkout handoff-check runs in.
- Lanes homes read only `<common>/config` for remotes (no includes, no config.worktree).
- A remote's repo is read from any https, ssh or scp-like URL whose path is <owner>/<repo>
  [.git], on any host (an ssh host alias such as `git@github-work:o/r.git` included), and the
  default repo falls back to any remote by name as gh's does: a remote on another host with
  the same path matches too, which only widens what is judged.
- Merges outside gh aren't seen: the web UI, a push to the base, a `PATCH .../git/refs/...`
  through gh api, and curl with a token.
- A `!` line runs no hook, so `! gh pr ready` bypasses (Hayden's escape, by design).
"""
import glob
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
LANES_SCRIPTS = os.path.join(ROOT, "skills", "lanes", "scripts")
LANE = os.path.join(LANES_SCRIPTS, "lane")
HANDOFF_CHECK = os.path.join(ROOT, "skills", "handoff", "scripts", "handoff-check")
GH_PATHS = ("/usr/bin/gh", "/usr/local/bin/gh", "/opt/homebrew/bin/gh")
TAG = "[handoff-gate]"
BUDGET = 12.0  # seconds for every child together; settings.json kills the shim at 14
CMD_MAX = 64 << 10
WRITERS = {"ADMIN", "MAINTAIN", "WRITE"}
AGAIN = "Run the handoff skill, then rerun the same command."
RULES = {"ready": "A PR goes ready for review only after a current handoff",
         "merge": "A lane's PR merges only after a current handoff",
         "create": "A PR opens without --draft only after a current handoff"}

GH_WORD = re.compile(r"(?<![\w.-])gh(?![\w-])")
VERBS = re.compile(GH_WORD.pattern + r"[\s\S]*?(?<![\w-])(ready|merge|create|new|api)(?![\w-])")
LITERAL_ARG = r'\s*:\s*(?:"([^"\\]*)"|\$([A-Za-z_]\w*)|(\S))'
# An argument's use inside the input object; `$pullRequestId: ID!` declares a variable instead.
PR_ID_ARG = re.compile(r"(?<![\w$])pullRequestId" + LITERAL_ARG)
HEAD_ARG = re.compile(r"(?<![\w$])head" + LITERAL_ARG)
REPO_ID_ARG = re.compile(r"(?<![\w$])repositoryId" + LITERAL_ARG)
# Every git the gate runs: it runs sandbox-off, in a repo whose config the session can write.
GIT_SAFE = ["--no-optional-locks", "-c", "core.fsmonitor=false"]
PLACEHOLDERS = {"{owner}", "{repo}", ":owner", ":repo"}
REPO_NAME = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.][\w.-]*", re.A)
PR_SELECTOR = re.compile(r"\w[\w./-]*", re.A)
PR_URL = re.compile(r"https?://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)(?:[/?#]\S*)?")
# An https, ssh or scp-like URL on any host (an ssh host alias such as github-work included)
# whose path is <owner>/<repo>[.git]: matching more remotes only widens what is judged (review
# 8, finding 6).
REMOTE_URL = re.compile(r"(?:(?:https?|ssh|git)://(?:[^/@\s]+@)?[^/\s]+/|(?:[^/@\s:]+@)?[^/\s:]+:)"
                        r"([^/\s:]+/[^/\s]+?)(?:\.git)?/?")
MUTATIONS = {"markPullRequestReadyForReview": "ready", "mergePullRequest": "merge",
             "enablePullRequestAutoMerge": "merge", "enqueuePullRequest": "merge",
             "createPullRequest": "create", "mergeBranch": "branch"}
MUTATION = re.compile(r"(?<!\w)(" + "|".join(MUTATIONS) + r")(?!\w)")
NODE_ID = re.compile(r"(?<![\w])(PR_[A-Za-z0-9_-]{4,}|MDExOlB1bGxSZXF1ZXN0[A-Za-z0-9+/=]*)")
NODE_QUERY = ("query($id: ID!) { node(id: $id) { ... on PullRequest { number repository "
              "{ nameWithOwner } } ... on Repository { nameWithOwner } } }")
PR_FIELDS = "number,headRefName,headRefOid,isCrossRepository,files"
# gh's own top-level commands; any other first word may be an alias.
BUILTINS = {"agent-task", "agent-tasks", "agent", "agents", "alias", "api", "at", "attestation",
            "auth", "browse", "cache", "codespace", "cs", "completion", "config", "copilot",
            "extension", "extensions", "ext", "gist", "gpg-key", "help", "issue", "label", "org",
            "pr", "preview", "project", "release", "repo", "ruleset", "rs", "run", "search",
            "secret", "ssh-key", "status", "variable", "version", "workflow", "accessibility",
            "a11y", "skill", "skills"}
ALIAS_DEPTH = 3
PR_VALUE = {"ready": {"--repo": "-R"}}
PR_BOOL = {"ready": {"--undo": None, "--help": None}}
TRUE = {"1", "t", "T", "TRUE", "true", "True"}  # pflag's ParseBool


class Refuse(Exception):
    """The gate can't judge the call: it refuses, with this reason."""


class Deny(Exception):
    """A rule refuses the call: the whole message."""


class Action:
    """One gated call: kind (ready, merge or create), how it was spelled, its cwd, and what names
    the PR: a selector, a repo (from a flag, a URL or GH_REPO) and, for create, head and base."""

    def __init__(self, kind, how, cwd, selector=None, repo=None, head=None, base=None,
                 local=True):
        self.kind, self.how, self.cwd = kind, how, cwd
        self.selector, self.repo, self.head, self.base = selector, repo, head, base
        self.local = local  # whether its PR can be found without gh (a `gh pr` call)
        self.head_owner = None  # create: the owner in --head owner:branch


# --- modules, loaded by path ------------------------------------------------------------------

_MODS = {}
_CACHE = {}
_DEADLINE = [None]


def reset():
    """Drop what one judge call cached (tests run many in one process)."""
    _CACHE.clear()
    if "gh_publish_check" in _MODS:
        _MODS["gh_publish_check"]._DENIED.clear()


def gh_publish():
    """hooks/gh_publish_check.py beside this file, loaded as practices_check.py loads it: by
    its path, compiled from its source, read-only."""
    if "gh_publish_check" not in _MODS:
        import importlib.util  # noqa: PLC0415
        path = os.path.join(HERE, "gh_publish_check.py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
            "gh_publish_check", path))
        exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
        _MODS["gh_publish_check"] = mod
    return _MODS["gh_publish_check"]


def lanelib():
    """skills/lanes/scripts/lanelib.py, imported as hooks/lane_guard.py imports it."""
    if LANES_SCRIPTS not in sys.path:
        sys.path.insert(0, LANES_SCRIPTS)
    import lanelib as mod  # noqa: PLC0415
    return mod


# --- children ---------------------------------------------------------------------------------

def gh_path():
    return next((g for g in GH_PATHS if os.path.isfile(g) and os.access(g, os.X_OK)), None)


def child_env():
    """The environment of every child (gh, git, lane, handoff-check): the passwd home, a fixed
    PATH (gh's dir first, so `lane ls` finds the same gh), and the state and config dirs lanes
    and handoff-check read. Nothing else from the hook's environment, which a project's
    settings can set. Tests patch this function."""
    home = gh_publish().passwd_home() or "/"
    gh = gh_path()
    dirs = ([os.path.dirname(gh)] if gh else []) + ["/usr/bin", "/bin"]
    env = {"HOME": home, "PATH": ":".join(dict.fromkeys(dirs)), "LC_ALL": "C.UTF-8"}
    for key in ("XDG_STATE_HOME", "CLAUDE_CONFIG_DIR"):
        if os.environ.get(key):
            env[key] = os.environ[key]
    return env


def remaining():
    left = BUDGET if _DEADLINE[0] is None else _DEADLINE[0] - time.monotonic()
    if left <= 0:
        raise Refuse(f"its checks ran past {BUDGET:.0f} s")
    return left


def run(argv, cwd, env=None):
    """argv's CompletedProcess, run with child_env() (or env) and the time left. Refuse when it
    can't start or runs out of time."""
    try:
        return subprocess.run(argv, cwd=cwd, env=env or child_env(), capture_output=True,
                              text=True, timeout=remaining(), stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Refuse(f"`{os.path.basename(argv[0])}` ran out of time") from None
    except (OSError, subprocess.SubprocessError, ValueError) as e:  # ValueError: not UTF-8
        raise Refuse(f"`{os.path.basename(argv[0])}` didn't run ({type(e).__name__})") from None


def last_line(text, fallback):
    lines = (text or "").strip().splitlines()
    return lines[-1][:200] if lines else fallback


def run_gh(args):
    """(exit code, stdout, stderr) of the system gh, run from / so it reads no local git. Tests
    patch this function."""
    gh = gh_path()
    if not gh:
        raise Refuse(f"no gh at {', '.join(GH_PATHS)}")
    p = run([gh, *args], "/")
    return p.returncode, p.stdout, p.stderr


def gh_json(args, what):
    code, out, err = run_gh(args)
    if code != 0:
        raise Refuse(f"gh couldn't {what} ({last_line(err, f'exit {code}')})")
    try:
        data = json.loads(out)
    except (ValueError, RecursionError):
        raise Refuse(f"gh's answer to {what} isn't JSON") from None
    if not isinstance(data, dict):
        raise Refuse(f"gh's answer to {what} isn't an object")
    return data


def git(args, cwd):
    """git, with GIT_SAFE first (no fsmonitor, no optional lock), in child_env."""
    return run(["git", *GIT_SAFE, *args], cwd)


def lane_rows(toplevel):
    """The rows of `lane ls --json`, run from toplevel: the board `lane ls --check` and the
    lead's hand-back gate read. Tests patch this function."""
    p = run([sys.executable, "-I", LANE, "ls", "--json"], toplevel)
    if p.returncode != 0:
        raise Refuse(f"`lane ls --json` failed ({last_line(p.stderr, f'exit {p.returncode}')})")
    try:
        rows = json.loads(p.stdout)
    except (ValueError, RecursionError):
        raise Refuse("`lane ls --json` printed something that isn't JSON") from None
    if not (isinstance(rows, list) and all(isinstance(r, dict) for r in rows)):
        raise Refuse("`lane ls --json` printed something that isn't a list of lanes")
    return rows


def handoff_fails(path):
    """`handoff-check --gate`'s FAIL lines for the checkout at path ([] when it passes). --gate:
    the record may come from any session of the lane (outside a lane, HEAD alone dates it), so a
    /pass, whose new session starts after the handoff, doesn't refuse the next ready or merge."""
    p = run([sys.executable, "-I", HANDOFF_CHECK, "--gate", "-C", path], path, child_env())
    if p.returncode == 0:
        return []
    fails = [line.strip() for line in p.stdout.splitlines() if line.strip().startswith("FAIL")]
    if p.returncode != 1 or not fails:
        raise Refuse(f"handoff-check didn't run in {path} "
                     f"({last_line(p.stderr, f'exit {p.returncode}')})")
    return fails


# --- the checkout -----------------------------------------------------------------------------

def toplevel(cwd):
    """The checkout holding cwd, or None outside one."""
    if cwd is None:
        raise Refuse("a cd before the gh call can't be followed, so its checkout is unknown")
    if not os.path.isdir(cwd):
        return None
    p = git(["rev-parse", "--show-toplevel"], cwd)
    return os.path.realpath(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def remotes(top, common=None):
    """{remote name: (owner/name or None, gh-resolved or None)} from the checkout's config, or
    with common from <common>/config alone (a lanes repo's, wherever its checkout is)."""
    key = ("remotes", top, common)
    if key not in _CACHE:
        where = ["--file", os.path.join(common, "config")] if common else []
        p = git(["config", *where, "--get-regexp", r"^remote\..*\.(url|gh-resolved)$"],
                top or "/")
        if p.returncode not in (0, 1):
            raise Refuse(f"git config can't be read in {common or top}")
        out = {}
        for line in p.stdout.splitlines():
            k, _, value = line.partition(" ")
            name, _, field = k[len("remote."):].rpartition(".")
            entry = out.setdefault(name, [None, None])
            if field == "url":
                m = REMOTE_URL.fullmatch(value.strip())
                entry[0] = entry[0] or (m.group(1) if m else None)
            else:
                entry[1] = value.strip()
        _CACHE[key] = {n: tuple(e) for n, e in out.items()}
    return _CACHE[key]


def default_repo(top):
    """The owner/name gh would use from this checkout: a `gh repo set-default` mark, else the
    upstream, github and origin remotes in gh's order (practices_check.base_repo_name's), else
    any other remote, in config order, as gh's `*` does (review 8, finding 6)."""
    found = remotes(top)
    marked = [r for _, r in found.values() if r]
    if marked and marked[0] != "base":
        return marked[0]
    order = [n for n, (_, r) in found.items() if r == "base"]
    for name in (*order, "upstream", "github", "origin", *found):
        if found.get(name, (None,))[0]:
            return found[name][0]
    return None


def norm_repo(name):
    n = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", name.strip()).rstrip("/")
    n = n[:-4] if n.endswith(".git") else n
    if not REPO_NAME.fullmatch(n):
        raise Refuse(f"{name!r} isn't an owner/repo this gate reads")
    return n


def remote_for(top, repo):
    for name, (url_repo, _) in remotes(top).items():
        if url_repo and url_repo.lower() == repo.lower():
            return name
    return None


def resolve_repo(a, top):
    """The PR's repo, owner/name: the one the call names (which a remote of top must point
    at), else the checkout's default."""
    if a.repo:
        name = norm_repo(a.repo)
        if top is None or remote_for(top, name) is None:
            where = f"no remote of {top} points at it" if top else "the cwd is in no checkout"
            raise Deny(f"{TAG} `{a.how}` names {name}, but {where}, so the PR's branch and its "
                       f"handoff can't be found here: run it from a checkout of {name}.")
        return remotes(top)[remote_for(top, name)][0]
    if top is None:
        raise Deny(f"{TAG} `{a.how}` runs outside a git checkout, so the PR's branch and its "
                   "handoff can't be found: run it from the checkout that holds the branch.")
    name = default_repo(top)
    if not name:
        raise Refuse(f"no remote of {top} points at a GitHub repo")
    return name


def current_branch(cwd, a):
    p = git(["symbolic-ref", "--short", "-q", "HEAD"], cwd)
    if p.returncode != 0 or not p.stdout.strip():
        raise Refuse(f"HEAD is detached in {cwd}, so `{a.how}` names no branch: name the PR")
    return p.stdout.strip()


def worktrees(top):
    """[(path, HEAD sha, branch or None)] from `git worktree list --porcelain`."""
    key = ("worktrees", top)
    if key not in _CACHE:
        p = git(["worktree", "list", "--porcelain"], top)
        if p.returncode != 0:
            raise Refuse(f"git worktree list failed in {top}")
        out, cur = [], None
        for line in p.stdout.splitlines() + [""]:
            if line.startswith("worktree "):
                cur = [line[len("worktree "):], None, None]
            elif cur and line.startswith("HEAD "):
                cur[1] = line[5:]
            elif cur and line.startswith("branch refs/heads/"):
                cur[2] = line[len("branch refs/heads/"):]
            elif not line and cur:
                out.append(tuple(cur))
                cur = None
        _CACHE[key] = out
    return _CACHE[key]


def lanes_homes(repo):
    """[lanelib.Repo] of each lanes repo on this machine whose remotes point at repo (owner/name):
    a lanes config in the state dir, by the `# repo: <common dir>` line `lane init` writes,
    which must hash to the config's own name (lanelib.Repo.key). No git runs through lanelib:
    the remotes come from <common>/config, read with child_env's git. Refuse when a config can't
    be read or names no repo: whether this PR's repo has lanes can't be told then. A config
    whose common dir is gone names no repo here."""
    key = ("homes", repo.lower())
    if key in _CACHE:
        return _CACHE[key]
    lib, homes = lanelib(), []
    for path in sorted(glob.glob(os.path.join(lib.state_dir(), lib.LANES, "*.toml"))):
        try:
            head = gh_publish().read_plain(path, 4096).decode("utf-8", "replace")
        except OSError as e:
            raise Refuse(f"the lanes config {path} can't be read ({e.strerror or e}), so it "
                         "can't tell whether this PR's repo has lanes") from None
        m = re.search(r"(?m)^# repo: (/.*)$", head)
        name = os.path.basename(path)[:-len(".toml")].rpartition("-")[2]
        if not m or hashlib.sha256(m.group(1).encode()).hexdigest()[:12] != name:
            raise Refuse(f"the lanes config {path} names no repo this gate can read, so it can't "
                         "tell whether this PR's repo has lanes")
        common = m.group(1)
        if not os.path.isdir(common):
            continue
        if any(r and r.lower() == repo.lower() for r, _ in remotes(None, common).values()):
            homes.append(lib.Repo(os.path.dirname(common), common))
    _CACHE[key] = homes
    return homes


def left_out(home, rule):
    """Deny when the lanes repo holds a lane record `lane ls` leaves out: it may be this PR's."""
    home.lanes()
    if home.rejected:
        shown = "; ".join(f"lanes/{i} ({why})" for i, why in home.rejected[:3])
        raise Deny(f"{TAG} {rule}. {home.main} holds lane records `lane ls` leaves out, so "
                   f"whether this PR is a lane's can't be told: {shown}. Fix or remove them, "
                   "then rerun the same command.")


def local_lane_rows(home):
    """lane rows from the records alone (no gh): each lane's checked-out branch from `git
    worktree list`, lane.json's branch as registered_branch, and no handoff_why."""
    trees = {os.path.realpath(p): b for p, _, b in worktrees(home.main)}
    return [{"id": lane["id"], "path": lane["path"], "registered_branch": lane["branch"],
             "branch": trees.get(os.path.realpath(lane["path"])) or lane["branch"],
             "handoff_why": None} for lane in home.lanes()]


# --- reading the command ----------------------------------------------------------------------

def unreadable(word):
    return gh_publish().unreadable(word)


def truthy(value):
    """A boolean flag's value as pflag reads it: bare is true, else ParseBool's true spellings;
    anything else (false, or a value ParseBool rejects) is false, the stricter reading for a
    flag that turns a gated call off."""
    return value is None or value in TRUE


def short_bools(words, value, boolean):
    """The boolean short flags parse_flags passes over in silence, as [(long, value or None,
    index of the word)]: `-d`, and each in a bundle such as `-dt x`, walked as parse_flags walks
    it."""
    shorts = {s[1] for s in value.values() if s}
    longs = {s[1]: name for name, s in boolean.items() if s}
    out, i = [], 0
    while i < len(words):
        a = words[i][1]
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, _ = a.partition("=")
            if name in value and not eq:
                i += 1
        elif a.startswith("-") and len(a) > 1:
            j = 1
            while j < len(a):
                c = a[j]
                if c in shorts:
                    if not a[j + 1:]:
                        i += 1
                    break
                if c in longs:
                    out.append((longs[c], a[j + 2:] if a[j + 1:j + 2] == "=" else None,
                                words[i][0]))
                if a[j + 1:j + 2] == "=":
                    break
                j += 1
        i += 1
    return out


def read_flags(words, value, boolean, how):
    """({long flag: [values]} for value and boolean flags alike, in argv order, [positional
    words]). Refuse on a flag the tables don't hold: it may take a value and move the selector.
    Argv order keeps pflag's last-wins reading: `-d --draft=false` is no draft."""
    gp = gh_publish()
    opts, pos = gp.parse_flags(words, value, boolean)
    flags = {}
    # sorted is stable: a bundle's own flags keep their order (`-dF x`: F's value word is later).
    for name, v, _ in sorted(opts + short_bools(words, value, boolean), key=lambda o: o[2]):
        flags.setdefault(name, []).append(v)
    unknown = [n for n in flags if n not in value and n not in boolean]
    if unknown and not flag_on(flags, "--help"):
        raise Refuse(f"`{unknown[0]}` is a flag this gate doesn't know for `{how}`, so it can't "
                     "tell which PR the call names")
    return flags, [w for _, w in pos]


def flag_on(flags, name):
    """Whether a boolean flag is set, its last spelling read as pflag reads it."""
    return name in flags and truthy(flags[name][-1])


def last_value(flags, name, how):
    values = [v for v in flags.get(name, []) if v is not None]
    if not values:
        return None
    if unreadable(values[-1]):
        raise Refuse(f"`{how}`'s {name} is built by an expansion: write it out")
    return values[-1]


def first_words(args):
    """([(index, word)] of gh's command words: the first flag-free word, and after `pr` the
    next; the last -R/--repo value before them; the first other flag before them, or None).
    gh hands such a flag on to the command, so it can't be read as gh's own."""
    out, repo, leading, i = [], None, None, 0
    while i < len(args) and len(out) < 2:
        a = args[i]
        if a in ("-R", "--repo"):
            repo = args[i + 1] if i + 1 < len(args) else None
            i += 2
            continue
        if a.startswith("--repo="):
            repo = a[len("--repo="):]
        elif a.startswith("-R") and len(a) > 2:
            repo = a[2:].removeprefix("=")
        elif a.startswith("-"):
            leading = leading or a
        else:
            out.append((i, a))
            if a != "pr":
                break
        i += 1
    return out, repo, leading


def flat(text):
    """text with each backslash-newline, then quotes and backslashes, taken out: `g''h`, `\\gh`
    and `g\\<newline>h` (which zsh joins; review 8) read as gh."""
    return re.sub(r"[\"'\\]", "", text.replace("\\\n", ""))


def strip_lead(command):
    """command without its leading whitespace, blank lines and comment-only lines: Claude Code
    still runs a gh call after them outside the sandbox (the probes in the docstring)."""
    lines = command.split("\n")
    while lines and (not lines[0].strip() or lines[0].lstrip().startswith("#")):
        lines.pop(0)
    return "\n".join(lines).lstrip(" \t")


def gh_first(command):
    """Whether the first word, after leading blank and comment lines, is literally gh."""
    return bool(re.match(r"gh(?![^\s;&|()<>])", strip_lead(command)))


# The strict alphabet (review 5): outside quotes only these make up a word.
WORD_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./:,@%+=-")
# A segment whose command runs a script given as text, or changes how a later command runs,
# can't be read when the command names gh. SHELLS count where they would run: as the first
# word, or as any word after a LAUNCHER (which takes options before the command it runs, as in
# `xargs -n1 sh` or `find . -exec sh -c ...`), so `| grep bash` reads (review 7, finding 4).
# They refuse whenever the command names gh: a script can reach them on stdin (`echo '...' |
# sh`). WRAPPERS and interpreters (WRAPPER_RE)
# count as any word too, but refuse only when their own segment names gh, so `gh api user |
# python3 -m json.tool` reads. SETTERS (state builtins, precommands and reserved words) count as
# the first word, as does an assignment.
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "mksh", "fish", "csh", "tcsh", "busybox", "eval",
          "xargs", "parallel"}
LAUNCHERS = {"xargs", "parallel", "env", "sudo", "doas", "su", "ssh", "nohup", "time", "timeout",
             "nice", "ionice", "chrt", "taskset", "stdbuf", "command", "exec", "builtin",
             "noglob", "nocorrect", "-", "repeat", "coproc", "setsid", "flock", "unbuffer",
             "script", "watch", "nsenter", "chroot", "unshare", "systemd-run", "find",
             "busybox", "strace", "ltrace", "fakeroot", "eatmydata"}
WRAPPERS = {"env", "sudo", "doas", "su", "ssh", "watch", "script", "flock", "setsid", "unbuffer",
            "nsenter", "chroot", "systemd-run", "find", "awk", "gawk", "nohup", "timeout"}
WRAPPER_RE = re.compile(r"(python|perl|ruby|node|php|lua)[\d.]*")
SETTERS = {".", "source", "exec", "command", "builtin", "noglob", "nocorrect", "repeat", "-",
           "time", "coproc", "trap", "fc", "r", "alias", "unalias", "export", "typeset", "declare",
           "local", "readonly", "integer", "float", "set", "setopt", "unsetopt", "emulate", "unset",
           "hash", "unhash", "enable", "disable", "functions", "autoload", "zmodload", "pushd",
           "popd", "rehash", "read", "getopts", "let", "vared",
           # Reserved words: a cd after one (`if x; then cd /d; fi`) isn't followed.
           "if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "foreach",
           "end", "case", "esac", "select", "function"}
CHAINS = ("&&", "||", "|")
TARGET_PARAM = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\})")
# An assignment word: NAME=, NAME+= or NAME[...]= (review 6).
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*(\[[^\]]*\])?\+?=")


def strict_segments(command, one=False):
    """command split into [(words, op)] when it reads under the strict alphabet, else None.
    words: [(text, bare)], quotes taken out, bare when the word had none; op: the `|`, `||`,
    `&&`, `;` or newline after it ("" at the end). Outside quotes a word holds only WORD_CHARS
    (no `=` first); single-quoted text is literal (but `''` right after a closing quote, which
    zsh's rc_quotes reads as a quote, isn't read), double-quoted text holds no `$`, backtick or
    backslash; blanks are spaces and tabs. A redirect is `>`, `>>`, `1>` or `2>` with a target
    of WORD_CHARS alone, which isn't a word, or `2>&1` or `>&2`. No `<` reads: zsh reads `<1-1>`
    as a numeric-range glob (review 6), and gh needs no input redirect. A line whose first
    non-blank is `#` is a comment. Newlines after `|`, `||` or `&&` continue the command, as in
    the shell. Anything else ($ in any form, a backtick, parentheses, braces, `!`, a glob, `~`,
    `^`, a `#` mid-line, a lone `&`, a heredoc, a backslash, a character outside printable ASCII,
    an operator with an empty side) can't be read. one: words alone, with no operator,
    redirect, comment or newline (a gh alias's expansion, which gh splits itself)."""
    segs, words, word = [], [], []
    inword, bare, target, at_line, chained = False, True, False, True, False
    i, n = 0, len(command)

    def close():
        nonlocal word, inword, bare, target
        if inword:
            if not target:
                words.append(("".join(word), bare))
            target = False
        word, inword, bare = [], False, True

    def cut(op):
        nonlocal words, chained
        close()
        if target or (not words and (op in CHAINS or chained)):
            return False
        segs.append((words, op))
        words, chained = [], op in CHAINS
        return True

    while i < n:
        c = command[i]
        if c == "'":
            j = command.find("'", i + 1)
            if j < 0 or command.startswith("'", j + 1) or target:
                return None
            word.append(command[i + 1:j])
        elif c == '"':
            j = command.find('"', i + 1)
            if j < 0 or any(ch in command[i + 1:j] for ch in "$`\\") or target:
                return None
            word.append(command[i + 1:j])
        elif c in WORD_CHARS:
            if c == "=" and not inword:
                return None
            word.append(c)
            inword, i, at_line = True, i + 1, False
            continue
        elif c in "#\n;|&>" and one:
            return None
        elif c == "#" and at_line and not inword:
            j = command.find("\n", i)
            i = n if j < 0 else j
            continue
        elif c in " \t":
            close()
            i += 1
            continue
        elif c == "\n":
            if chained and not words and not inword:
                at_line, i = True, i + 1  # `a &&` then a newline: the command goes on
                continue
            if not cut("\n"):
                return None
            at_line, chained, i = True, False, i + 1
            continue
        elif c == ">":
            text = "".join(word)
            fd = inword and bare and text.isdigit()
            if fd and text not in ("1", "2"):
                return None  # another fd: zsh reads it as one, the args would differ
            if fd:
                word, inword = [], False
            close()
            if target:
                return None
            if command.startswith(">&", i):
                pair = (text if fd else "") + command[i:i + 3]
                if pair not in ("2>&1", ">&2") or not re.match(r"[ \t\n;|&]|$",
                                                                command[i + 3:i + 4]):
                    return None
                i += 3
                continue
            k = 2 if command.startswith(">>", i) else 1
            nxt = command[i + k:i + k + 1]
            if k == 2 and fd:
                return None  # `2>>` and `1>>` aren't in the alphabet
            if nxt and nxt in "<>|!&(":
                return None
            target, i, at_line = True, i + k, False
            continue
        elif c == "$" and target and not inword:
            # A redirect target may start with a bare $NAME or ${NAME}: zsh neither splits nor
            # globs it, and a redirect can't change gh's argv (review 9). $ anywhere else, or
            # in any other form, doesn't read.
            m = TARGET_PARAM.match(command, i)
            if not m:
                return None
            word.append(m.group(0))
            inword, i, at_line = True, m.end(), False
            continue
        elif c in ";|&":
            if c == "&" and not command.startswith("&&", i):
                return None
            if c == "|" and command.startswith("|&", i):
                return None
            op = command[i:i + 2] if command.startswith(("&&", "||"), i) else c
            if not cut(op):
                return None
            i += len(op)
            at_line = False
            continue
        else:
            return None
        # a quoted part: it joins the word
        inword, bare, at_line, i = True, False, False, j + 1
    if not cut(""):
        return None
    return segs


def cd_target(words, cwd):
    """The dir a `cd <one literal>` goes to, or None: no argument, an option, `-`, a stack
    entry or a second word (zsh's replace form) isn't followed. zsh's CDPATH and cdable_vars
    aren't read."""
    if len(words) != 2 or not words[1][0] or words[1][0][0] in "-+":
        return None
    t = words[1][0]
    if os.path.isabs(t):
        return os.path.normpath(t)
    return os.path.normpath(os.path.join(cwd, t)) if cwd else None


def runs_text(words):
    """Whether a segment's command runs a script given as text or changes how a later command
    runs: SHELLS where they would run, SETTERS, `print -v` or `printf -v`, an assignment, or
    WRAPPERS when the segment names gh."""
    first = words[0][0]
    if first in SETTERS or ASSIGNMENT.match(first):
        return True
    if first in ("print", "printf") and any(re.fullmatch(r"-[A-Za-z]*v[A-Za-z]*", w)
                                             for w, _ in words[1:]):
        return True  # -v assigns the output to a variable
    names = [os.path.basename(w) for w, _ in words]
    launched = False
    for k, n in enumerate(names):
        if n in SHELLS and (k == 0 or launched):
            return True
        launched = launched or n in LAUNCHERS
    return (any(n in WRAPPERS or WRAPPER_RE.fullmatch(n) for n in names)
            and bool(GH_WORD.search(" ".join(w for w, _ in words))))


def strict_calls(command, cwd):
    """[Call] for each gh call in command when it reads under the strict rule, else None.
    Segments come from strict_segments. One whose first word is a bare gh is a gh call, judged
    in full, in the cwd the cds before it leave. A `cd <literal>` sets that cwd when it starts
    its and-or list (start, `;` or newline before it) or follows only `&&`s in it, and `&&`,
    `;`, a newline or the end follows it; then for the rest of the command, or of its list when
    `&&` came before it. Any other cd leaves the cwd unknown (None): zsh runs a cd in a pipeline
    in a subshell, and one after `&&` or `||` may not run. Any other segment can't be read when
    one of its words, quotes taken out, is gh or ends in /gh (a prefix, a wrapper or
    precommand, a quoted or pathed gh), or when runs_text says it runs text. gh inside a quoted
    argument is text: `grep "gh pr ready" README.md`.

    No second count against gh_publish_check.gh_calls: under this alphabet there is no
    expansion, nesting or continuation for two readers to differ on, and every word of every
    other segment is checked for gh already."""
    segs = strict_segments(command)
    if segs is None:
        return None
    gp = gh_publish()
    calls, before, list_ops, reset_at_end = [], "", [], False
    for words, op in segs:
        starts = before in ("", ";", "\n")
        if starts:
            list_ops = []
        if words:
            first, bare = words[0]
            if first == "gh" and bare:
                calls.append(gp.Call([w for w, _ in words[1:]], cwd))
            elif any(w == "gh" or w.endswith("/gh") for w, _ in words) or runs_text(words):
                return None
            elif first in ("cd", "chdir"):
                to = cd_target(words, cwd)
                sure = op in ("&&", ";", "\n", "") and all(o == "&&" for o in list_ops)
                cwd = to if sure else None
                reset_at_end = reset_at_end or (sure and not starts)
        list_ops.append(op)
        if op in (";", "\n", "") and reset_at_end:
            cwd, reset_at_end = None, False
        before = op
    return calls


def sandbox_off(event):
    inp = event.get("tool_input")
    return isinstance(inp, dict) and inp.get("dangerouslyDisableSandbox") is True


TOO_LONG = (f"This command names gh and is over {CMD_MAX} characters, too long to read in "
            "time: run gh as plain calls, with any body in a file")
UNREAD = ("The gate can't read this command, and gh in it may run with your login: spell "
          "values out (no $ or other expansion) and run gh as plain calls")
BRACES = ("; a word with braces must be quoted, as in 'repos/{owner}/{repo}/pulls' (still "
          "refused unquoted, since zsh may expand it)")
# Printed last, after BRACES, which continues UNREAD's sentence.
WAIT = ("To wait, run one bare call with no loop or `echo $?`: `gh pr checks <n> --watch`, or "
        "`gh run watch <id> --exit-status`.")


def route(event, command):
    """(refusal or None, [Call] to judge). Wherever gh can run with its login (sandbox-off: any
    command; sandboxed: one whose first word, after leading blank and comment lines, is gh) the
    command must read under the strict rule (strict_calls), and each gh call in it is judged;
    one that can't be read refuses when its flat text names gh.
    A sandboxed command whose first word isn't gh is allowed: gh there has no login. Over
    CMD_MAX, such a command refuses unread."""
    if not sandbox_off(event) and not gh_first(command):
        return None, []
    if len(command) > CMD_MAX:
        return f"{TAG} {TOO_LONG}.", []
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    calls = strict_calls(command, cwd)
    if calls is None:
        if not GH_WORD.search(flat(command)):
            return None, []
        return f"{TAG} {UNREAD}{BRACES if unquoted_brace(command) else ''}. {WAIT}", []
    return None, calls


def unquoted_brace(command):
    """Whether command holds a brace outside quotes."""
    quote = None
    for c in command:
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "{}":
            return True
    return False

def read_actions(event, call, local=False):
    """The gated actions of one gh call. local: aliases and gh api calls are left out (each
    needs gh), so nothing runs but the parser."""
    env_repo = os.environ.get("GH_REPO") or None  # a bare gh call inherits the session's
    return call_actions(call, env_repo, local, 0, sandbox_off(event))


def call_actions(call, env_repo, local, depth, off=False):
    """The gated actions of one gh call. A first word that is no gh builtin is an alias or an
    extension: neither matches an excludedCommands pattern, so sandboxed it has no login and is
    left alone; sandbox-off an alias is expanded and an extension refuses."""
    args = call.args
    head, pre_repo, leading = first_words(args)
    if leading and VERBS.search(flat("gh " + " ".join(args))):
        raise Refuse(f"`{leading}` stands before gh's command word, and gh hands it on to the "
                     "command: put it after the command")
    if not head:
        return []
    i, w1 = head[0]
    if unreadable(w1):
        if VERBS.search("gh " + " ".join(args)):
            raise Refuse(f"`gh {w1}` is built by an expansion: write the command out")
        return []
    if w1 == "api":
        return [] if local else api_actions(args[i + 1:], call, env_repo)
    if w1 == "pr":
        if len(head) < 2:
            return []
        j, sub = head[1]
        if unreadable(sub) and VERBS.search(" ".join(args)):
            raise Refuse(f"`gh pr {sub}` is built by an expansion: write the command out")
        return pr_actions(sub, args[j + 1:], call, pre_repo, env_repo)
    if off and w1 in ("extension", "extensions", "ext", "config"):
        config_or_exec(w1, args[i + 1:])
    if w1 in BUILTINS or local or not off:
        return []
    if i > 0 and w1 in alias_table():
        raise Refuse(f"`{' '.join(args[:i])}` stands before the alias name {w1}, and what gh "
                     "does with a flag there isn't modelled: put it in the alias, or run the gh "
                     "call written out")
    expanded = expand_alias(w1, args[i + 1:], call)
    if expanded is None:
        raise Deny(f"{TAG} `gh {w1}` is no gh command or alias, so it is an extension, which runs "
                   "outside the sandbox with gh's login where the gate can't judge it. Run it "
                   "sandboxed, or run the gh calls it makes as plain gh calls.")
    if depth >= ALIAS_DEPTH:
        raise Refuse(f"gh alias {w1} expands through more than {ALIAS_DEPTH} aliases")
    out = []
    for c in expanded:
        out += call_actions(c, env_repo, local, depth + 1, off)
    return out


# gh config keys whose value is a command or socket a later gh call uses: a call exempt from the
# sandbox, such as `gh pr view --web`, would run it with gh's login (review 9, finding 3).
CONFIG_RUNS = {"browser", "pager", "editor", "prompt", "http_unix_socket"}


def config_or_exec(w1, rest):
    """Sandbox-off: deny `gh extension exec <ext>`, which runs an extension with gh's login,
    and `gh config set` of a CONFIG_RUNS key or a key that can't be read. Sandboxed, gh config
    is no exempt pattern and gh's config dir is unwritable, so neither is judged there."""
    words = [w for w in rest if not w.startswith("-")]
    sub = words[0] if words else None
    if w1 != "config" and sub == "exec":
        raise Deny(f"{TAG} `gh {w1} exec` runs an extension, which runs outside the sandbox "
                   "with gh's login where the gate can't judge it. Run it sandboxed, or run "
                   "the gh calls it makes as plain gh calls.")
    if w1 == "config" and rest and rest[0].startswith("-"):
        raise Deny(f"{TAG} A flag before `gh config`'s subcommand hides which one runs (cobra "
                   "takes an unknown flag's value as its own), so the gate can't tell a `set` "
                   "that names a command. Put the subcommand first: `gh config set ...`.")
    if w1 != "config" or sub != "set":
        return
    after = rest[rest.index("set") + 1:]
    key, j = None, 0
    while j < len(after):
        a = after[j]
        if a in ("-h", "--host"):
            j += 2
            continue
        if a.startswith(("--host=", "-h")) or a == "--":
            j += 1
            continue
        if a.startswith("-"):
            break  # a flag this doesn't know may take a value: the key can't be read
        key = a
        break
    if key is None or unreadable(key) or key in CONFIG_RUNS:
        what = f"sets {key}, which names a command or socket" if key in CONFIG_RUNS else \
            "sets a key the gate can't read, which may name a command"
        raise Deny(f"{TAG} This `gh config set` {what} a later gh call outside the sandbox "
                   "would run with gh's login. Set it yourself, outside Claude Code.")


def pr_actions(sub, rest, call, pre_repo, env_repo):
    kind = {"ready": "ready", "merge": "merge", "create": "create", "new": "create"}.get(sub)
    if kind is None:
        return []
    gp = gh_publish()
    how = f"gh pr {sub}"
    form = ("pr", kind)
    value = PR_VALUE.get(kind) or gp.VALUE_FLAGS[form]
    boolean = PR_BOOL.get(kind) or gp.BOOL_FLAGS[form]
    flags, pos = read_flags(list(enumerate(rest)), value, boolean, how)
    # Each flag that turns the call off counts by its last value, never by its presence: gh
    # runs a command given --help=false (review 8, gh 2.89.0). A value pflag's ParseBool
    # rejects reads as off, the stricter reading (gh then fails, and nothing runs).
    if flag_on(flags, "--help"):
        return []
    if kind == "ready" and flag_on(flags, "--undo"):
        return []
    if kind == "merge" and flag_on(flags, "--disable-auto"):
        return []
    if kind == "create" and (flag_on(flags, "--draft") or flag_on(flags, "--dry-run")):
        return []
    if pre_repo is not None and unreadable(pre_repo):
        raise Refuse(f"`{how}`'s --repo is built by an expansion: write it out")
    repo = last_value(flags, "--repo", how) or pre_repo or env_repo
    if repo is not None and unreadable(repo):
        raise Refuse(f"`{how}`'s GH_REPO is built by an expansion: write it out")
    a = Action(kind, how, call.cwd, repo=repo)
    if kind == "create":
        head = last_value(flags, "--head", how)
        a.head = head.rpartition(":")[2] if head else None
        a.head_owner = head.rpartition(":")[0] if head else None
        a.base = last_value(flags, "--base", how)
        return [a]
    if pos:
        sel = pos[0]
        if unreadable(sel):
            raise Refuse(f"`{how}` names its PR by an expansion: write the number out")
        url = PR_URL.fullmatch(sel)
        if url:
            a.repo, sel = url.group(1), url.group(2)
        sel = sel.lstrip("#")
        if not PR_SELECTOR.fullmatch(sel):
            raise Refuse(f"`{how}`'s PR {sel!r} isn't a number, URL or branch this gate reads")
        a.selector = sel
        a.local = not sel.isdigit() and not url
    return [a]


# --- gh api -----------------------------------------------------------------------------------

def pieces(texts):
    """The texts as GraphQL and field text: each JSON text's strings (its escapes decoded), and
    any other text with its \\u escapes decoded."""
    out = []
    for t in texts:
        try:
            data = json.loads(t)
        except (ValueError, RecursionError):
            out.append(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), t))
            continue
        stack = [data]
        while stack:
            d = stack.pop()
            if isinstance(d, dict):
                stack += list(d.values())
            elif isinstance(d, list):
                stack += d
            elif isinstance(d, str):
                out.append(d)
    return out


def odd_placeholder(segs):
    """A segment gh fills itself other than {owner} and {repo} ({branch}, :branch), or None."""
    return next((s for s in segs if ("{" in s or "}" in s or s.startswith(":"))
                 and s.casefold() not in PLACEHOLDERS), None)


def api_actions(rest, call, env_repo):
    gp = gh_publish()
    form = ("api",)
    words = list(enumerate(rest))
    text = flat(" ".join(rest))
    opts, pos = gp.parse_flags(words, gp.VALUE_FLAGS[form], gp.BOOL_FLAGS[form])
    known = gp.VALUE_FLAGS[form].keys() | gp.BOOL_FLAGS[form].keys()
    unknown = [n for n, _, _ in opts if n not in known]
    if unknown:
        if MUTATION.search(text) or re.search(r"(?i)pulls|%", text):
            raise Refuse(f"`{unknown[0]}` is a flag this gate doesn't know for `gh api`")
        return []
    if not pos:
        return []
    endpoint = pos[0][1]
    fields = [(n, v) for n, v, _ in opts if n in ("--field", "--raw-field") and v is not None]
    inputs = [v for n, v, _ in opts if n == "--input" and v is not None]
    # gh_publish_check's reading: None for an expansion or a method-override header. GET in
    # any case reads here: a lowercase get is GET or a method GitHub rejects, never a write
    # (review 10, finding 1).
    method = gp.api_method(opts)
    if method is not None and method.upper() == "GET":
        method = "GET"
    if unreadable(endpoint):
        if method != "GET":
            raise Refuse("`gh api`'s endpoint is built by an expansion: write it out")
        return []
    # Both of gh_publish_check's readings (as written, `..` resolved), casefolded: owner and
    # repo compare case-blind downstream. A dot segment refuses below, so past it they agree.
    paths = gp.endpoint_paths(endpoint)
    graphql = any(gp.graphql_path(segs) for segs in paths)
    if method == "GET" and not graphql:
        return []
    path = re.split(r"[?#]", gp.SCHEME_HOST.sub("", endpoint, count=1), maxsplit=1)[0]
    if re.search(r"(?i)%2e", path) or any(s in (".", "..") for s in
                                           urllib.parse.unquote(path).split("/")):
        raise Refuse("`gh api`'s endpoint path holds a dot segment (`.`, `..` or an encoded dot, "
                     "%2e), which can hide what it names: write the path out plainly")
    keys = [value.partition("=")[0] for _, value in fields]
    twice = next((k for k in keys if keys.count(k) > 1 and not k.endswith("[]")), None)
    if twice is not None:
        raise Refuse(f"this `gh api` call sets the field {twice} twice, which gh refuses "
                     "(\"unexpected override existing field\", gh 2.89.0), and the gate won't "
                     "pick a winner either: set it once")
    v = gp.Verdict([], None)
    texts, named, jsons = [], {}, []
    for name, value in fields:
        key, _, val = value.partition("=")
        if name == "--field" and val[:1] == "@":
            got = gp.file_read(v, call, name, value)
            texts += [got[1]] if got else []
        else:
            texts.append(value)
            named[key] = val
    for value in inputs:
        got = gp.file_read(v, call, "--input", value)
        if got:
            texts.append(got[1])
            try:
                data = json.loads(got[1])
            except (ValueError, RecursionError):
                data = None
            if isinstance(data, dict):
                jsons.append(data)
    low = paths[0]
    if graphql and method != "GET" and (gp.merge_path(low) or "pulls" in low):
        # graphql_path takes any last segment starting graphql; a REST merge or PR path under
        # it must not pass as GraphQL with no mutation (review 10, finding 2).
        raise Refuse(f"`gh api`'s endpoint {endpoint} reads as both GraphQL and a REST PR or "
                     "merge path: write the endpoint out as one or the other")
    if graphql:
        return graphql_actions(texts, {} if inputs else named, jsons, v.denies, call)
    sent = "\n".join(pieces(texts))
    if method is None:
        if "pulls" in low or "merges" in low or MUTATION.search(sent):
            raise Refuse("`gh api`'s method can't be read (an expansion builds --method, or a "
                         "method-override header is set): write the method out, with no "
                         "override header")
        return []
    odd = odd_placeholder(low)
    if odd:
        raise Refuse(f"`gh api {method}`'s endpoint holds the placeholder {odd}, which gh fills "
                     "itself, so whether it merges or opens a PR can't be read: write it out")
    repo, tail = "?", low
    if low[:1] == ["repos"] and len(low) >= 3:
        repo = (None if f"{low[1]}/{low[2]}" in ("{owner}/{repo}", ":owner/:repo")
                else f"{low[1]}/{low[2]}")
        tail = low[3:]
    elif low[:1] == ["repositories"] and len(low) >= 2:
        repo, tail = ("id", low[1]), low[2:]
    merge = next((tail[k + 1] for k in range(len(tail) - 2) if tail[k] == "pulls"
                  and tail[k + 1].isdigit() and tail[k + 2].startswith("merge")), None)
    create = bool(tail) and tail[-1] == "pulls"
    branch = tail == ["merges"]  # a branch merged into another, no PR
    if not (merge or create or branch):
        m = MUTATION.search(sent)
        if m:
            raise Refuse(f"this `gh api` call sends the PR mutation {m.group(1)} to {endpoint}, "
                         "an endpoint this gate doesn't read")
        return []
    how = f"gh api {method} {endpoint}"
    if v.denies:
        raise Refuse("a file this `gh api` call sends can't be read: " + "; ".join(v.denies))
    if repo == "?":
        raise Refuse(f"`{how}` names no repo this gate can read")
    if isinstance(repo, tuple):
        if not repo[1].isdigit():
            raise Refuse(f"`{how}` names a repository id that isn't a number")
        data = gh_json(["api", f"repositories/{repo[1]}"], f"read repository {repo[1]}")
        if not isinstance(data.get("full_name"), str):
            raise Refuse(f"gh's answer for repository {repo[1]} names no repo")
        repo = data["full_name"]
    repo = repo or env_repo
    if merge:
        return [Action("merge", how, call.cwd, selector=merge, repo=repo, local=False)]
    # Only the request body's own draft and head count. With --input the body is the file and
    # gh sends -f/-F fields in the query string (gh api --help), so only its top-level keys
    # count; without, the -f/-F fields of those names. Text in a title or body never does.
    body = jsons if inputs else [named]
    draft = any(d.get("draft") is True or d.get("draft") == "true" for d in body)
    if create and draft:
        return []
    heads = [d["head"] for d in body if isinstance(d.get("head"), str)]
    head = heads[-1] if heads else None
    if not head or unreadable(head):
        raise Refuse(f"`{how}` names no head branch this gate can read: write it out as the "
                     "body's head field")
    kind = "create" if create else "merge"
    name, named = head.rpartition(":")[2], True
    if branch:
        name, named = branch_head(name)
    action = Action(kind, how, call.cwd, repo=repo, head=name, base=None, local=False)
    action.head_owner = head.rpartition(":")[0]
    action.unnamed = not named
    return [action]


def branch_head(head):
    """(branch, named) for a branch merge's head: refs/heads/<b> is <b>; a SHA (7 to 40 hex
    characters) or another refs/ form names no branch (review 8, finding 3), which check
    refuses in a repo with lanes, since no lane can be found by it."""
    if head.startswith("refs/heads/"):
        return head[len("refs/heads/"):], True
    if head.startswith("refs/") or re.fullmatch(r"[0-9a-fA-F]{7,40}", head):
        return head, False
    return head, True


def literal_args(pattern, ps, bindings, what, how):
    """Each value pattern's argument takes in the GraphQL pieces: a literal, or a `$var` bound
    to a literal. Refuse on anything else."""
    out = []
    for p in ps:
        for m in pattern.finditer(p):
            literal, var = m.group(1), m.group(2)
            if var is not None:
                literal = bindings.get(var)
                if not isinstance(literal, str) or not literal:
                    raise Refuse(f"{what} ${var} is bound to no literal value: bind it with "
                                 f"-f {var}=<value>, or use `{how}`")
            if not literal:
                raise Refuse(f"a {what} isn't a literal or a $variable: use `{how}`")
            out.append(literal)
    return out


def node(node_id, how):
    data = gh_json(["api", "graphql", "-f", f"query={NODE_QUERY}", "-f", f"id={node_id}"],
                   f"look up node {node_id}")
    found = (data.get("data") or {}).get("node")
    if not isinstance(found, dict):
        raise Refuse(f"node {node_id} isn't one gh can read: use `{how}` instead")
    return found


def graphql_actions(texts, named, jsons, denies, call):
    """The actions a GraphQL call's mutations take. A createPullRequest always refuses. For the
    rest, nothing may be read from a part this can't read; every pullRequestId must be a literal
    or a `$var` bound to a literal (a -f/-F field without --input, or --input's variables), and
    every literal PR node id anywhere in the call is judged. A mergeBranch's head and
    repositoryId must be read the same way."""
    ps = pieces(texts)
    found = {}
    for p in ps:
        for m in MUTATION.finditer(p):
            found.setdefault(MUTATIONS[m.group(1)], []).append(m.group(1))
    if not found:
        if denies:
            raise Refuse("the GraphQL query can't be read: " + "; ".join(denies))
        return []
    if "create" in found:
        raise Deny(f"{TAG} {RULES['create']}. A GraphQL createPullRequest names its head and repo "
                   "by node ids this gate doesn't read: open the PR with `gh pr create --draft` "
                   "instead, then rerun.")
    how = "gh pr ready <number>" if "ready" in found and len(found) == 1 else "gh pr merge <number>"
    if denies or any(p in a for a in call.args for p in ("%SUBST%", "%ANSI%", "%ARITH%")):
        raise Refuse(f"this GraphQL call sends a PR mutation, and part of it can't be read "
                     f"({'; '.join(denies) or 'a substitution'}): write each value out, or use "
                     f"`{how}`")
    bindings = dict(named)
    for d in jsons:
        if isinstance(d.get("variables"), dict):
            bindings.update(d["variables"])
    actions = []
    if "branch" in found:
        heads = literal_args(HEAD_ARG, ps, bindings, "head", "gh api repos/<o>/<r>/merges")
        repos = literal_args(REPO_ID_ARG, ps, bindings, "repositoryId",
                             "gh api repos/<o>/<r>/merges")
        if len(heads) < len(found["branch"]) or len(repos) < len(found["branch"]):
            raise Refuse("a mergeBranch names its head or repository other than by a literal: "
                         "write them out")
        names = [node(r, "gh api repos/<o>/<r>/merges").get("nameWithOwner") for r in repos]
        if not all(isinstance(n, str) for n in names):
            raise Refuse("a mergeBranch's repositoryId isn't a repository gh can read")
        for n in dict.fromkeys(names):
            for h in dict.fromkeys(heads):
                name, named = branch_head(h.rpartition(":")[2])
                a = Action("merge", "gh api graphql (mergeBranch)", call.cwd, repo=n, head=name,
                           local=False)
                a.unnamed = not named
                actions.append(a)
    kinds = [k for k in found if k != "branch"]
    if not kinds:
        return actions
    ids = literal_args(PR_ID_ARG, ps, bindings, "pullRequestId", how)
    if len(ids) < sum(len(found[k]) for k in kinds):
        raise Refuse(f"this GraphQL mutation names its PR other than by a pullRequestId this "
                     f"gate can read: use `{how}` instead")
    for p in ps:
        ids += NODE_ID.findall(p)
    for s in (str(val) for val in bindings.values()):
        ids += NODE_ID.findall(s)
    for node_id in dict.fromkeys(ids):  # each id under each mutation kind the call holds
        pr = node(node_id, how)
        number = pr.get("number")
        repo = (pr.get("repository") or {}).get("nameWithOwner")
        if not isinstance(number, int) or not isinstance(repo, str):
            raise Refuse(f"node {node_id} isn't a pull request gh can read: use `{how}` instead")
        actions += [Action(k, f"gh api graphql (pr {k})", call.cwd, selector=str(number),
                           repo=repo, local=False) for k in kinds]
    return actions


# --- aliases ----------------------------------------------------------------------------------

def alias_table():
    """{name: expansion or None (a line this can't read)} from `gh alias list`, whose lines read
    `name: expansion`, the value YAML-quoted when it needs it."""
    if "aliases" not in _CACHE:
        code, out, err = run_gh(["alias", "list"])
        if code != 0 and "no aliases" not in (err or ""):
            raise Refuse(f"gh can't list its aliases ({last_line(err, f'exit {code}')})")
        table, last = {}, None
        for line in (out if code == 0 else "").splitlines():
            m = re.fullmatch(r"([^\s:'\"]+):\s+(.*)", line)
            if not m:
                if last is not None and line.strip():
                    table[last] = None
                continue
            last, value = m.group(1), m.group(2).strip()
            try:
                if value.startswith("'"):
                    value = value[1:-1].replace("''", "'") if value.endswith("'") else None
                elif value.startswith('"'):
                    value = json.loads(value)
            except (ValueError, RecursionError):
                value = None
            table[last] = value
        _CACHE["aliases"] = table
    return _CACHE["aliases"]


def expand_alias(name, rest, call):
    """The gh calls alias name runs with rest, or None when it isn't one. An expansion holding
    any `$` (a $N placeholder, or a shell expansion in a `!` alias) refuses: gh fills $N and
    hands on the arguments no $N took by a rule this doesn't model (review 7, finding 1). A
    `!` alias is a shell script gh runs with its login, which must read under the strict rule
    (strict_calls) for its gh calls to be judged, and otherwise refuses when it names gh. Any
    other alias is read as one command of words (alias_words) with the arguments appended, as
    gh does."""
    table = alias_table()
    if name not in table:
        return None
    text = table[name]
    if text is None:
        raise Refuse(f"gh alias {name} can't be read from `gh alias list`")
    if "$" in text:
        raise Refuse(f"gh alias {name} holds a $ (a placeholder or an expansion), and how gh "
                     "hands such an alias its arguments isn't modelled: run the gh call it "
                     "stands for written out")
    if text.startswith("!"):
        script = text[1:]
        calls = strict_calls(script, call.cwd)
        if calls is not None:
            return calls
        if GH_WORD.search(flat(script)):
            raise Deny(f"{TAG} gh alias {name} runs a shell script with gh's login, and the "
                       "gate can't read it: spell values out (no $ or other expansion) and run "
                       "gh as plain calls.")
        return []
    return [gh_publish().Call(alias_words(name, text) + list(rest), call.cwd)]


def alias_words(name, text):
    """The words of a gh alias's expansion (which holds no `$`), read by the strict reader as one
    command: gh splits it with google/shlex, which drops a `#` comment and keeps `|`, `;` and
    `>` in a word, so any of those, or anything else the reader can't read, refuses (review 6,
    finding 2)."""
    segs = strict_segments(text, one=True)
    if segs is None or len(segs) != 1:
        raise Refuse(f"gh alias {name}'s expansion can't be read (gh splits it its own way): "
                     "run the gh call it stands for written out")
    return [w for w, _ in segs[0][0]]


# --- the rules --------------------------------------------------------------------------------

def repo_meta(repo):
    key = ("meta", repo)
    if key not in _CACHE:
        data = gh_json(["repo", "view", repo, "--json", "viewerPermission,defaultBranchRef"],
                       f"read {repo}'s permission")
        _CACHE[key] = data
    return _CACHE[key]


def is_fork(repo):
    return repo_meta(repo).get("viewerPermission") not in WRITERS


def exclude_path(top):
    p = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], top)
    common = p.stdout.strip() if p.returncode == 0 else os.path.join(top, ".git")
    return os.path.join(common, "info", "exclude")


def pr_info(selector, repo):
    pr = gh_json(["pr", "view", selector, "--repo", repo, "--json", PR_FIELDS],
                 f"read PR {selector} of {repo}")
    if not (isinstance(pr.get("headRefName"), str) and isinstance(pr.get("headRefOid"), str)):
        raise Refuse(f"gh's answer for PR {selector} of {repo} has no head branch")
    return pr


def stale(rule, where, fails):
    return (f"{TAG} {rule}. handoff-check fails in {where}:\n"
            + "\n".join(f"  {f}" for f in fails) + f"\n{AGAIN}")


def lane_check(a, rule, row):
    path, lane_id = row.get("path"), row.get("id")
    if not isinstance(path, str) or not os.path.isdir(path):
        raise Refuse(f"lane {lane_id}'s checkout {path!r} isn't there")
    fails = handoff_fails(path)
    if fails:
        raise Deny(stale(rule, f"lane {lane_id} ({path})", fails))
    why = row.get("handoff_why")
    if why:
        raise Deny(f"{TAG} {rule}. Lane {lane_id}'s board shows handoff? {why}.\n{AGAIN}")


def plain_check(a, rule, top, repo, head, pr, local):
    tree = next((t for t in worktrees(top) if t[2] == head), None)
    if tree is None:
        raise Deny(f"{TAG} {rule}. No worktree of {top} has branch {head} checked out, so its "
                   f"handoff can't be checked: check it out (`git switch {head}`, or `git "
                   f"worktree add <dir> {head}`), run the handoff skill there, then rerun the "
                   "same command.")
    path = os.path.realpath(tree[0])
    if not os.path.isfile(os.path.join(path, "STATUS.md")):
        fork = "" if local else (
            f", then keep it out of the PR: `echo STATUS.md >> {exclude_path(top)}`"
            if is_fork(repo) else "")
        raise Deny(f"{TAG} {rule}, and {path} has no STATUS.md. Create it with `cp "
                   f"~/.claude/templates/STATUS.md {path}/STATUS.md`{fork}. {AGAIN}")
    if pr is not None and tree[1] != pr["headRefOid"]:
        raise Deny(f"{TAG} {rule}. {path} is at {(tree[1] or '?')[:12]} but the PR's head is "
                   f"{pr['headRefOid'][:12]}, so its STATUS.md isn't the one in the PR: push or "
                   "pull first, then rerun the same command.")
    # A tracked STATUS.md with uncommitted edits: handoff-check passes when the record names
    # itself as a leftover, but the PR carries the committed one. The file's own content is
    # hashed against HEAD's blob, so assume-unchanged and skip-worktree can't hide an edit.
    tracked = git(["ls-files", "--error-unmatch", "--", "STATUS.md"], path).returncode == 0
    if tracked:
        blob = git(["rev-parse", "--verify", "-q", "HEAD:STATUS.md"], path)
        here = git(["hash-object", "--no-filters", "--", "STATUS.md"], path)
        if here.returncode != 0:
            raise Refuse(f"git hash-object of STATUS.md failed in {path}")
        if (blob.returncode != 0 or blob.stdout.strip() != here.stdout.strip()) and not (
                blob.returncode == 0 and same_but_line_ends(path, blob.stdout.strip())):
            raise Deny(f"{TAG} {rule}. {path}/STATUS.md has changes that aren't committed, so the "
                       "PR carries the old one: commit STATUS.md, then push, then rerun the same "
                       "command.")
    fails = handoff_fails(path)
    if fails:
        raise Deny(stale(rule, f"{path} (branch {head})", fails))


def same_but_line_ends(path, blob):
    """Whether the work tree's STATUS.md and HEAD's blob differ only in line ends: an
    eol=crlf or core.autocrlf checkout writes CRLF over an LF blob. Both are read as bytes
    (cat-file runs no filter or textconv) and compared with CRLF turned into LF."""
    try:
        p = subprocess.run(["git", *GIT_SAFE, "cat-file", "blob", blob], cwd=path,
                           env=child_env(), capture_output=True, timeout=remaining(),
                           stdin=subprocess.DEVNULL)
        fd = os.open(os.path.join(path, "STATUS.md"),
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):  # LR8
                raise OSError("STATUS.md is not a regular file")
            here = f.read(gh_publish().FILE_MAX + 1)
    except (OSError, subprocess.SubprocessError):
        raise Refuse(f"STATUS.md in {path} can't be compared with HEAD's") from None
    if p.returncode != 0:
        raise Refuse(f"git cat-file of HEAD's STATUS.md failed in {path}")
    return p.stdout.replace(b"\r\n", b"\n") == here.replace(b"\r\n", b"\n")


def check_pushed(a, rule, top, repo, head):
    """Deny a non-draft create (plain or fork rule) whose head branch isn't pushed as it stands:
    a remote-tracking ref of a remote that points at the head repo must exist and equal the
    branch's tip. The head repo is the --head owner's; else the remote git pushes the branch to
    (branch.<b>.pushRemote, then remote.pushDefault, then branch.<b>.remote; review 6, finding
    6), any remote with that remote's URL repo counting too; with none of them set, any remote
    counts, as gh looks for the pushed branch on every remote (review 5, finding 7: a fork
    checkout pushed to its own remote). A push remote no remote section names (a URL) has no
    remote-tracking ref, so it refuses. gh opens the PR on the pushed branch, so a handoff after
    the last push isn't in it."""
    found = remotes(top)
    owner = getattr(a, "head_owner", None)
    if owner:
        names = [n for n, (r, _) in found.items()
                 if r and r.split("/")[0].lower() == owner.lower()]
    else:
        conf = ""
        for key in (f"branch.{head}.pushRemote", "remote.pushDefault", f"branch.{head}.remote"):
            p = git(["config", "--get", key], top)
            if p.returncode == 0 and p.stdout.strip():
                conf = p.stdout.strip()
                break
        if conf:
            url = found.get(conf, (None, None))[0]
            names = [conf] + [n for n, (r, _) in found.items()
                              if n != conf and url and r and r.lower() == url.lower()]
        else:
            names = list(found)
    tip = git(["rev-parse", "--verify", "-q", "--end-of-options", f"refs/heads/{head}^{{commit}}"],
              top)
    refs = [f"refs/remotes/{n}/{head}" for n in names]
    pushed = [git(["rev-parse", "--verify", "-q", "--end-of-options", f"{ref}^{{commit}}"], top)
              for ref in refs]
    if tip.returncode or not any(p.returncode == 0 and p.stdout.strip() == tip.stdout.strip()
                                 for p in pushed):
        where = ", ".join(refs) or "no remote that points at its head repo"
        raise Deny(f"{TAG} {rule}. Branch {head} isn't pushed as it stands ({where}), so the PR "
                   "wouldn't carry its last commits and handoff: push first, then rerun the "
                   "same command.")


def fork_check(a, rule, top, repo, head, pr):
    if a.kind not in ("ready", "create") or not is_fork(repo):
        return
    if a.kind == "ready":
        files = [f.get("path") for f in pr.get("files") or [] if isinstance(f, dict)]
    else:
        remote = remote_for(top, repo)
        base = a.base or (repo_meta(repo).get("defaultBranchRef") or {}).get("name")
        ref = f"refs/remotes/{remote}/{base}"
        if not remote or not base or git(["rev-parse", "--verify", "-q", ref], top).returncode:
            raise Deny(f"{TAG} {rule}. This fork PR's base {ref} isn't fetched, so its change "
                       f"to STATUS.md can't be read: run `git fetch {remote or '<remote>'}` "
                       "first, then rerun the same command.")
        p = git(["diff", "--no-ext-diff", "--no-textconv", "--name-only", "--end-of-options",
                 f"{ref}...refs/heads/{head}"], top)
        if p.returncode != 0:
            raise Refuse(f"git diff {ref}...{head} failed in {top}")
        files = p.stdout.splitlines()
    if "STATUS.md" in files:
        raise Deny(f"{TAG} {rule}. This PR goes to {repo}, which this gh login can't push to (a "
                   "fork PR), and it changes STATUS.md. Keep the handoff out of it: `git rm "
                   f"--cached STATUS.md`, add STATUS.md to {exclude_path(top)}, and commit. Then "
                   "rerun the same command.")


def check(a, local=False):
    """Raise Deny when a rule refuses action a; Refuse when it can't be judged. local: no gh
    runs, and what needs it (the PR's head by number, handoff_why, the HEAD match, the fork
    rule) is skipped."""
    rule = RULES[a.kind]
    top = toplevel(a.cwd)
    repo = resolve_repo(a, top)
    homes = lanes_homes(repo)  # by the PR's repo: the call may run from any clone of it
    for home in homes:
        left_out(home, rule)
    if getattr(a, "unnamed", False) and homes:
        raise Deny(f"{TAG} {rule}. `{a.how}` merges {a.head}, which names no branch, so no "
                   "lane can be found by it: name the branch (its name or refs/heads/<name>), "
                   "then rerun.")
    if a.kind == "merge" and not homes:
        return
    pr = None
    if a.kind == "create" or a.head:  # a branch merge names its head itself
        head = a.head or current_branch(a.cwd, a)
    elif local:
        head = a.selector or current_branch(a.cwd, a)
    else:
        pr = pr_info(a.selector or current_branch(a.cwd, a), repo)
        head = pr["headRefName"]
    rows = []
    for home in homes:
        key = ("board", home.main, local)  # read once per call, however many actions it holds
        if key not in _CACHE:
            _CACHE[key] = local_lane_rows(home) if local else lane_rows(home.main)
        rows += [r for r in _CACHE[key] if head in (r.get("branch"), r.get("registered_branch"))]
    for row in rows:
        lane_check(a, rule, row)
    if not rows:
        if a.kind == "merge":
            return
        plain_check(a, rule, top, repo, head, pr, local)
    if not local:
        fork_check(a, rule, top, repo, head, pr)
    if a.kind == "create" and (not rows or (not local and is_fork(repo))):
        check_pushed(a, rule, top, repo, head)


def command_of(event):
    if event.get("tool_name") not in (None, "Bash"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    return command if isinstance(command, str) and GH_WORD.search(flat(command)) else None


def judge(event):
    """("deny", reason) for a Bash event with a gated gh call a rule refuses or that can't be
    judged, else None."""
    command = command_of(event)
    if command is None:
        return None
    reset()
    _DEADLINE[0] = time.monotonic() + BUDGET
    try:
        refusal, calls = route(event, command)
        if refusal:
            return "deny", refusal
        reasons = []
        for a in [a for call in calls for a in read_actions(event, call)]:
            try:
                check(a)
            except Deny as e:
                reasons.append(str(e))
        return ("deny", "\n\n".join(dict.fromkeys(reasons))) if reasons else None
    except Deny as e:
        return "deny", str(e)
    except Refuse as e:
        return "deny", f"{TAG} The handoff gate can't check this call, so it refuses it: {e}."
    except Exception as e:  # noqa: BLE001 (fail closed for the gated verbs)
        if not VERBS.search(flat(command)):
            return None
        return "deny", (f"{TAG} The handoff gate failed ({type(e).__name__}: {e}), so it "
                        "refuses this call.")
    finally:
        _DEADLINE[0] = None


def local_denies(event, budget=1.5):
    """The deny reason judge would give that needs no network, or None. The same model (route):
    its refusals of a command the strict rule can't read, or over CMD_MAX, come back as they
    are; each `gh pr ready|merge|create` read with no selector or a branch selector is judged
    by parse, the local lane records, `git worktree list` and handoff-check. Aliases, gh api,
    handoff_why, the HEAD match and the fork rule are left to judge. Any failure returns None:
    the hook fails closed on its own."""
    command = command_of(event)
    if command is None:
        return None
    reset()
    _DEADLINE[0] = time.monotonic() + budget
    try:
        refusal, calls = route(event, command)
        if refusal:
            return refusal
        for a in [a for call in calls for a in read_actions(event, call, local=True)]:
            if not a.local:
                continue
            try:
                check(a, local=True)
            except Deny as e:
                return str(e)
    except Exception:  # noqa: BLE001 (Refuse included: judge refuses these itself)
        return None
    finally:
        _DEADLINE[0] = None
    return None


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    verdict = judge(event) if isinstance(event, dict) else None
    if verdict:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": verdict[0],
                                                 "permissionDecisionReason": verdict[1]}}))


if __name__ == "__main__":
    main()
