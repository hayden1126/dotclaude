"""PreToolUse(Bash) gate: a PR goes ready, merges or opens non-draft only after a current
handoff; hooks/handoff-gate.sh runs it.

Gated calls, read through hooks/bash_words.py (chains, `cd x &&`, wrappers, substitutions and
literal `bash -c` scripts) with gh_publish_check.py's gh_calls and parse_flags:
  ready   `gh pr ready` (not `--undo`); GraphQL markPullRequestReadyForReview
  merge   `gh pr merge` (not `--disable-auto`); GraphQL mergePullRequest,
          enablePullRequestAutoMerge, enqueuePullRequest; REST `PUT repos/o/r/pulls/N/merge`
  create  `gh pr create|new` without `--draft`/`-d` (and not `--dry-run`); GraphQL
          createPullRequest without `draft: true`; REST `POST repos/o/r/pulls` without
          `draft=true`
A GraphQL query is read inline, from `-F query=@file` or from `--input`, with JSON escapes
decoded. A gh alias is expanded from `gh alias list`.

Rules:
  lane    In a lanes repo, when the PR's head branch is a lane's (its row in `lane ls --json`,
          run from the cwd's checkout, by `branch` or `registered_branch`): ready, merge and
          create refuse while `handoff-check -C <lane path>` fails or the row's handoff_why is
          set. From the lane and from the main checkout alike.
  plain   Any other PR: ready and create refuse while handoff-check fails in the worktree (`git
          worktree list`) that has the head branch checked out; for ready that worktree's HEAD
          must be the PR's headRefOid. No such worktree refuses. Merge isn't gated here.
  fork    When the gh login can't push to the base repo (viewerPermission not ADMIN, MAINTAIN
          or WRITE), ready and create also refuse a PR that changes STATUS.md: the PR's files for
          ready, the local diff <remote>/<base>...<head> for create.
  repo    A --repo, URL or GH_REPO naming a repo no remote of the cwd's checkout points at
          refuses: run it from a checkout of that repo.
The status file is the root STATUS.md (.lane/STATUS.md in a lane), as handoff-check reads it;
an untracked one (in .git/info/exclude) is fine. There is no setting and no off switch.

Fails closed: a gh failure, a timeout, an unreadable file, or a call this can't parse that names
gh plus ready, merge, create, new or api refuses with the reason. The shim refuses the same
text when Python fails or prints non-JSON.

gh runs from GH_PATHS with cwd / and --repo spelled out, in the environment child_env() builds
(tests patch it and run_gh). local_denies(event) is the part that needs no network, for
hooks/practices_check.py. Stdlib only.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time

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
REPO_NAME = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.][\w.-]*", re.A)
PR_SELECTOR = re.compile(r"\w[\w./-]*", re.A)
PR_URL = re.compile(r"https?://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)(?:[/?#]\S*)?")
REMOTE_URL = re.compile(r"(?:https://(?:[^/@\s]+@)?|ssh://git@|git@)github\.com[:/]"
                        r"([^/\s]+/[^/\s]+?)(?:\.git)?/?")
MUTATIONS = {"markPullRequestReadyForReview": "ready", "mergePullRequest": "merge",
             "enablePullRequestAutoMerge": "merge", "enqueuePullRequest": "merge",
             "createPullRequest": "create"}
MUTATION = re.compile(r"(?<!\w)(" + "|".join(MUTATIONS) + r")(?!\w)")
NODE_ID = re.compile(r"(?<![\w])(PR_[A-Za-z0-9_-]{4,}|MDExOlB1bGxSZXF1ZXN0[A-Za-z0-9+/=]*)")
DRAFT_TRUE = re.compile(r"""\bdraft["']?\s*[:=]\s*["']?true\b""")
NODE_QUERY = ("query($id: ID!) { node(id: $id) { ... on PullRequest { number repository "
              "{ nameWithOwner } } } }")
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


def bash_words():
    return gh_publish().load_bash_words()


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
    return run(["git", *args], cwd)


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


def handoff_fails(path, session=None):
    """handoff-check's FAIL lines for the checkout at path ([] when it passes)."""
    env = child_env()
    if session:
        env["CLAUDE_CODE_SESSION_ID"] = session
    p = run([sys.executable, "-I", HANDOFF_CHECK, "-C", path], path, env)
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


def remotes(top):
    """{remote name: (owner/name or None, gh-resolved or None)} from the checkout's config."""
    key = ("remotes", top)
    if key not in _CACHE:
        p = git(["config", "--get-regexp", r"^remote\..*\.(url|gh-resolved)$"], top)
        if p.returncode not in (0, 1):
            raise Refuse(f"git config can't be read in {top}")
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
    upstream, github and origin remotes in gh's order (practices_check.base_repo_name's)."""
    found = remotes(top)
    marked = [r for _, r in found.values() if r]
    if marked and marked[0] != "base":
        return marked[0]
    order = [n for n, (_, r) in found.items() if r == "base"]
    for name in (*order, "upstream", "github", "origin"):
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


def has_lanes(top):
    repo = lanelib().resolve(top)
    return bool(repo and repo.has_lanes)


def local_lane_rows(top):
    """lane rows from the records alone (no gh): each lane's checked-out branch from `git
    worktree list`, lane.json's branch as registered_branch, and no handoff_why."""
    repo = lanelib().resolve(top)
    trees = {os.path.realpath(p): b for p, _, b in worktrees(top)}
    return [{"id": lane["id"], "path": lane["path"], "registered_branch": lane["branch"],
             "branch": trees.get(os.path.realpath(lane["path"])) or lane["branch"],
             "handoff_why": None} for lane in repo.lanes()]


# --- reading the command ----------------------------------------------------------------------

def unreadable(word):
    return gh_publish().unreadable(word)


def truthy(value):
    return value is None or value in TRUE


def short_bools(words, value, boolean):
    """The boolean short flags parse_flags passes over in silence, as [(long, value or None)]:
    `-d`, and each in a bundle such as `-dt x`, walked as parse_flags walks it."""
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
                    out.append((longs[c], a[j + 2:] if a[j + 1:j + 2] == "=" else None))
                if a[j + 1:j + 2] == "=":
                    break
                j += 1
        i += 1
    return out


def read_flags(words, value, boolean, how):
    """({long flag: [values]} for value and boolean flags alike, [positional words]). Refuse on
    a flag the tables don't hold: it may take a value and move the selector."""
    gp = gh_publish()
    opts, pos = gp.parse_flags(words, value, boolean)
    flags = {}
    for name, v, _ in opts:
        flags.setdefault(name, []).append(v)
    for name, v in short_bools(words, value, boolean):
        flags.setdefault(name, []).append(v)
    unknown = [n for n in flags if n not in value and n not in boolean]
    if unknown and "--help" not in flags:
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
    """[(index, word)] of the words before the first flag-free word after it, skipping -R/--repo
    pairs, and the last -R value seen: (words, repo)."""
    out, repo, i = [], None, 0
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
        elif not a.startswith("-"):
            out.append((i, a))
            if a != "pr":
                break
        i += 1
    return out, repo


def gh_repo_prefixes(command):
    """[(args, GH_REPO)] for each gh call bash_words.segments finds with a GH_REPO= prefix."""
    bw, found = bash_words(), []
    try:
        for words in bw.segments(command):
            name, args, prefix = bw.command_words(words, {"gh"})
            if name == "gh" and dict(prefix).get("GH_REPO") is not None:
                found.append((args, dict(prefix)["GH_REPO"]))
    except (ValueError, IndexError, RecursionError):
        pass
    return found


def read_actions(event, command, local=False):
    """The gated actions in command. local: aliases and gh api calls are left out (each needs
    gh), so nothing runs but the parser."""
    gp, bw = gh_publish(), bash_words()
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    calls = []
    if len(command) > CMD_MAX:
        if VERBS.search(command):
            raise Refuse(f"the command is over {CMD_MAX} characters, too long to read in time")
        return []
    try:
        gp.gh_calls(command, cwd, bw, calls)
    except (ValueError, RecursionError) as e:
        if VERBS.search(command):
            raise Refuse(f"the command can't be parsed ({type(e).__name__})") from None
        return []
    prefixes = gh_repo_prefixes(command)
    actions = []
    for call in calls:
        env_repo = next((r for args, r in prefixes if args == call.args), None)
        actions += call_actions(call, env_repo, local, 0)
    return actions


def call_actions(call, env_repo, local, depth):
    args = call.args
    head, pre_repo = first_words(args)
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
    if w1 in BUILTINS or local:
        return []
    expanded = expand_alias(w1, args[i + 1:], call)
    if not expanded:
        return []
    if depth >= ALIAS_DEPTH:
        raise Refuse(f"gh alias {w1} expands through more than {ALIAS_DEPTH} aliases")
    out = []
    for c in expanded:
        out += call_actions(c, env_repo, local, depth + 1)
    return out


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
    if "--help" in flags:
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

def decoded(texts):
    """texts plus every string a JSON text holds (escapes decoded), joined."""
    out = list(texts)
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
                out += [str(k) for k in d]
                stack += [f"{k}={json.dumps(v)}" if not isinstance(v, (dict, list)) else v
                          for k, v in d.items()]
            elif isinstance(d, list):
                stack += d
            elif isinstance(d, str):
                out.append(d)
    return "\n".join(out)


def rest_segments(endpoint):
    """The path segments of a REST endpoint. Swap for gh_publish_check's api_method,
    endpoint_paths and merge_path once lane gh-merge-ask merges."""
    e = re.sub(r"^https?://[^/]+/(?:api/v3/)?", "", endpoint)
    e = e.split("?", 1)[0].split("#", 1)[0]
    return [s for s in e.split("/") if s]


def api_actions(rest, call, env_repo):
    gp = gh_publish()
    form = ("api",)
    words = list(enumerate(rest))
    text = " ".join(rest)
    opts, pos = gp.parse_flags(words, gp.VALUE_FLAGS[form], gp.BOOL_FLAGS[form])
    known = gp.VALUE_FLAGS[form].keys() | gp.BOOL_FLAGS[form].keys()
    unknown = [n for n, _, _ in opts if n not in known]
    gated_text = MUTATION.search(text) or re.search(r"pulls", text)
    if unknown:
        if gated_text:
            raise Refuse(f"`{unknown[0]}` is a flag this gate doesn't know for `gh api`")
        return []
    if not pos:
        return []
    endpoint = pos[0][1]
    fields = [(n, v) for n, v, _ in opts if n in ("--field", "--raw-field") and v is not None]
    inputs = [v for n, v, _ in opts if n == "--input" and v is not None]
    methods = [v for n, v, _ in opts if n == "--method" and v is not None]
    graphql = endpoint.strip("/") == "graphql" or endpoint.endswith("/graphql")
    if not graphql and not re.search(r"pulls", endpoint) and not unreadable(endpoint):
        return []
    v = gp.Verdict([], None)
    texts = []
    for name, value in fields:
        if name == "--field" and value.partition("=")[2][:1] == "@":
            got = gp.file_read(v, call, name, value)
            texts += [got[1]] if got else []
        else:
            texts.append(value)
    for value in inputs:
        got = gp.file_read(v, call, "--input", value)
        texts += [got[1]] if got else []
    if graphql:
        return graphql_actions(decoded(texts), v.denies, call, env_repo)
    if unreadable(endpoint):
        if gated_text or methods:
            raise Refuse("`gh api`'s endpoint is built by an expansion: write it out")
        return []
    segs = rest_segments(endpoint)
    if methods and unreadable(methods[-1]):
        raise Refuse("`gh api`'s --method is built by an expansion: write it out")
    method = methods[-1].upper() if methods else ("POST" if fields or inputs else "GET")
    is_merge = (len(segs) == 6 and segs[0].lower() == "repos" and segs[3].lower() == "pulls"
                and segs[5].lower() == "merge")
    is_create = len(segs) == 4 and segs[0].lower() == "repos" and segs[3].lower() == "pulls"
    if not ((is_merge and method == "PUT") or (is_create and method == "POST")):
        return []
    if v.denies:
        raise Refuse("a file this `gh api` call sends can't be read: " + "; ".join(v.denies))
    repo = None if segs[1:3] == ["{owner}", "{repo}"] else f"{segs[1]}/{segs[2]}"
    repo = repo or env_repo
    how = f"gh api {method} {endpoint}"
    if is_merge:
        if not segs[4].isdigit():
            raise Refuse(f"`{how}` names its PR by something other than a number")
        return [Action("merge", how, call.cwd, selector=segs[4], repo=repo, local=False)]
    body = decoded(texts)
    if DRAFT_TRUE.search(body):
        return []
    heads = re.findall(r"(?m)^head=(\S+)$|\"head\":\s*\"([^\"]+)\"", body)
    head = next((h or j for h, j in reversed(heads)), None)
    if not head or unreadable(head):
        raise Refuse(f"`{how}` names no head branch this gate can read")
    return [Action("create", how, call.cwd, repo=repo, head=head.rpartition(":")[2],
                   base=None, local=False)]


def graphql_actions(text, denies, call, env_repo):
    found = dict.fromkeys(MUTATIONS[m] for m in MUTATION.findall(text))
    if not found:
        if denies:
            raise Refuse("the GraphQL query can't be read: " + "; ".join(denies))
        return []
    actions = []
    for kind in found:
        how = {"ready": "gh pr ready", "merge": "gh pr merge", "create": "gh pr create"}[kind]
        if kind == "create":
            if DRAFT_TRUE.search(text):
                continue
            raise Deny(f"{TAG} {RULES['create']}. A GraphQL createPullRequest without draft: "
                       f"true names its head and repo by node ids this gate doesn't read: open "
                       f"the PR with `gh pr create` instead (add --draft, or run the handoff "
                       f"skill first), then rerun.")
        ids = list(dict.fromkeys(NODE_ID.findall(text)))
        if not ids:
            raise Refuse(f"this GraphQL mutation names its PR by a variable or a node id this "
                         f"gate can't read: use `{how} <number>` instead")
        for node in ids:
            data = gh_json(["api", "graphql", "-f", f"query={NODE_QUERY}", "-f", f"id={node}"],
                           f"look up node {node}")
            pr = (data.get("data") or {}).get("node") or {}
            number = pr.get("number")
            repo = (pr.get("repository") or {}).get("nameWithOwner")
            if not isinstance(number, int) or not isinstance(repo, str):
                raise Refuse(f"node {node} isn't a pull request gh can read: use `{how} "
                             "<number>` instead")
            actions.append(Action(kind, f"gh api graphql ({how[3:]})", call.cwd,
                                  selector=str(number), repo=repo, local=False))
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
    """The gh calls alias name runs with rest, or None when it isn't one. A `!` alias is a
    shell script, read with its $1.. and $@ filled in; any other is gh's own words, each $N
    filled in and the rest of the arguments appended, as gh expands it."""
    table = alias_table()
    if name not in table:
        return None
    text = table[name]
    if text is None:
        raise Refuse(f"gh alias {name} can't be read from `gh alias list`")
    gp, bw = gh_publish(), bash_words()
    if text.startswith("!"):
        script = re.sub(r"\$@|\$\*", " ".join(shlex.quote(a) for a in rest), text[1:])
        script = re.sub(r"\$\{?([1-9])\}?",
                        lambda m: shlex.quote(rest[int(m.group(1)) - 1])
                        if int(m.group(1)) <= len(rest) else "", script)
        calls = []
        try:
            gp.gh_calls(script, call.cwd, bw, calls)
        except (ValueError, RecursionError) as e:
            if VERBS.search(script):
                raise Refuse(f"gh alias {name} can't be parsed ({type(e).__name__})") from None
            return []
        return calls
    try:
        words = shlex.split(text)
    except ValueError:
        raise Refuse(f"gh alias {name} can't be parsed") from None
    extra = []
    for n, arg in enumerate(rest, 1):
        if any(f"${n}" in w for w in words):
            words = [w.replace(f"${n}", arg) for w in words]
        else:
            extra.append(arg)
    return [gp.Call(words + extra, call.cwd)]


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


def plain_check(a, rule, top, repo, head, pr, session, local):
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
    fails = handoff_fails(path, session if path == top else None)
    if fails:
        raise Deny(stale(rule, f"{path} (branch {head})", fails))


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
        p = git(["diff", "--name-only", "--end-of-options", f"{ref}...refs/heads/{head}"], top)
        if p.returncode != 0:
            raise Refuse(f"git diff {ref}...{head} failed in {top}")
        files = p.stdout.splitlines()
    if "STATUS.md" in files:
        raise Deny(f"{TAG} {rule}. This PR goes to {repo}, which this gh login can't push to (a "
                   "fork PR), and it changes STATUS.md. Keep the handoff out of it: `git rm "
                   f"--cached STATUS.md`, add STATUS.md to {exclude_path(top)}, and commit. Then "
                   "rerun the same command.")


def check(a, session, local=False):
    """Raise Deny when a rule refuses action a; Refuse when it can't be judged. local: no gh
    runs, and what needs it (the PR's head by number, handoff_why, the HEAD match, the fork
    rule) is skipped."""
    rule = RULES[a.kind]
    top = toplevel(a.cwd)
    repo = resolve_repo(a, top)
    lanes = has_lanes(top)
    if a.kind == "merge" and not lanes:
        return
    pr = None
    if a.kind == "create":
        head = a.head or current_branch(a.cwd, a)
    elif local:
        head = a.selector or current_branch(a.cwd, a)
    else:
        pr = pr_info(a.selector or current_branch(a.cwd, a), repo)
        head = pr["headRefName"]
    rows = []
    if lanes:
        board = local_lane_rows(top) if local else lane_rows(top)
        rows = [r for r in board if head in (r.get("branch"), r.get("registered_branch"))]
    for row in rows:
        lane_check(a, rule, row)
    if not rows:
        if a.kind == "merge":
            return
        plain_check(a, rule, top, repo, head, pr, session, local)
    if not local:
        fork_check(a, rule, top, repo, head, pr)


def session_of(event):
    sid = event.get("session_id")
    return sid if isinstance(sid, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",
                                                        sid) else None


def command_of(event):
    if event.get("tool_name") not in (None, "Bash"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    return command if isinstance(command, str) and GH_WORD.search(command) else None


def judge(event):
    """("deny", reason) for a Bash event with a gated gh call a rule refuses or that can't be
    judged, else None."""
    command = command_of(event)
    if command is None:
        return None
    reset()
    _DEADLINE[0] = time.monotonic() + BUDGET
    try:
        reasons = []
        for a in read_actions(event, command):
            try:
                check(a, session_of(event))
            except Deny as e:
                reasons.append(str(e))
        return ("deny", "\n\n".join(dict.fromkeys(reasons))) if reasons else None
    except Deny as e:
        return "deny", str(e)
    except Refuse as e:
        return "deny", f"{TAG} The handoff gate can't check this call, so it refuses it: {e}."
    except Exception as e:  # noqa: BLE001 (fail closed for the gated verbs)
        if not VERBS.search(command):
            return None
        return "deny", (f"{TAG} The handoff gate failed ({type(e).__name__}: {e}), so it "
                        "refuses this call.")
    finally:
        _DEADLINE[0] = None


def local_denies(event, budget=1.5):
    """The deny reason judge would give that needs no network, or None: `gh pr ready|merge|
    create` with no selector or a branch selector, judged by parse, the local lane records,
    `git worktree list` and handoff-check. Aliases, gh api, handoff_why, the HEAD match and the
    fork rule are left to judge. Any failure returns None: the hook fails closed on its own."""
    command = command_of(event)
    if command is None:
        return None
    reset()
    _DEADLINE[0] = time.monotonic() + budget
    try:
        for a in read_actions(event, command, local=True):
            if not a.local:
                continue
            try:
                check(a, session_of(event), local=True)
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
