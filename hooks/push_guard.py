"""PreToolUse(Bash) guard for the standing push OKs; hooks/push-guard.sh runs it.

In a repo opted in with `lane init --push-ok` (the `push-ok = true` line of its lanes config, in
the state dir no sandboxed command can write), CLAUDE.md lets two pushes run without Hayden's
ok in chat, and this guard checks each:

1. The lead branch, from the main checkout: `git push origin <b>` where <b>'s own STATUS.md has
   the line "Lead branch: `<b>`", and both `git diff --name-only <base>...<b>` (the lanes
   config's base, origin/main by default) and each commit in <base>..<b> (a merge by `--cc`)
   touch only STATUS.md and PLAN.md, the lead's docs (lane's SYNC_CARRY): a file committed and
   then deleted is still published. A stale base can only add paths, so it errs toward the ask.
2. A shared lane's own branch, from that lane: a shared lane is a registered lane whose record
   names the branch `lane/<its id>` (lane ids carry no machine name, so a lane keeps its branch
   when it moves between devices or people). `git push origin lane/<id>` passes while the lane
   has lane/<id> checked out and carries no private-fix flag (`lane new --private-fix`, in the
   state dir beside the config; `lane done` clears it); any other push from it asks.

Both take only `<b>`, `<b>:<b>` or `<b>:refs/heads/<b>` as the one refspec, to `origin` named
once, with no option, as the whole command in plain words (the one form that runs outside the
sandbox), and never main, master, HEAD, a name in the protected-branches list, or the remote's
default branch (excluded_guard's F4 sources, unreadable ones included).

Config the real push reads (system, global and the repo's) can send that plain push elsewhere
or add refs to it, so these ask: a remote.origin.push refmap, push.default upstream or tracking
with an upstream of another name, push.followTags, submodule pushes, and a push URL that isn't
the one fetch URL (pushurl, pushInsteadOf, a second url).

When the push's own remote isn't private on GitHub (asked of `gh api repos/<o>/<n>` at each
push; a non-GitHub URL, any error or a timeout counts as public), the pushed range (`<b> --not
--remotes=origin`: a second remote's commits go public too) is scanned with gh_publish_check's
private denylists: every commit message, author and committer, every added line of each
commit's patch (file names included; UTF-16 text read with its NULs dropped too; a merge shows only the lines it adds over every parent, `--cc`, which runs no merge
driver and covers octopus merges), and the branch name. A hit is refused ("deny"), naming the commit, the
field, its line and the entry's place, never the word; a list that can't be read is refused
too. Removed lines are skipped: they were added in the range (scanned there) or are already
published.

From the main checkout or such a lane, every other `git push` (another branch, a flag, a
second command, a `cd`, `git -C`), any call with the sandbox off whose text holds a push
command (a push in a one-liner, a pipe into a shell or git-push publishes only from such a
call: inside the sandbox it has no GitHub login, so it gets no output there; push text is the
word git with the word push anywhere after it, so prose naming both asks too, and a PR body
goes by --body-file), and any check
that fails or can't run (git failing to say where the push runs, or a lanes config or lane
record that exists but can't be read, included), gets "ask": the
standing OK becomes a permission prompt, never a silent run. A passing push gets no output, so
settings' `Bash(git push origin *)` allow runs it and its asks (`*main*`, `*HEAD*`, `*+*`, a
leading flag) still win. A repo not opted in, a lane not on its lane/<id> branch, or a cwd
outside a repo gets no output: CLAUDE.md's prose rule stands there. The one exception is a
lane with the private-fix flag: each of its pushes asks, shared lane or not, and while any lane
is flagged, a push from any checkout asks when what it sends holds commits of a flagged lane's
branch that origin lacks (resolved by commit, so HEAD, heads/<b> or a renamed branch count;
Hayden's pick, 2026-12-05), or when its branch can't be read or resolved. Known limit: a
rebased or cherry-picked copy has new commit ids and passes.

Reuse by path, never by sys.path: excluded_guard's zsh lexer, git option table and branch
checks, and gh_publish_check's denylist reader and matcher. Every git call runs a system git
with no GIT_* variable from the hook's env, no system or global config, no transport, no
external diff, textconv, signature check or fsmonitor, and a timeout.

The shim FAILS CLOSED: if this module exits non-zero or prints something that isn't JSON, any
command whose text has the word git followed later by the word push asks.

Accepted limits (accidents, not an adversary, are the target): the range's lower bound is
origin's remote-tracking refs, which sandboxed git can write, so a planted refs/remotes/origin/x
could hide commits from the scan and from the private-fix check (which also trusts lane records
under the git dir, equally writable); config from the Bash command's own env (GIT_CONFIG_PARAMETERS,
GIT_CONFIG_COUNT) never reaches the hook; a sandbox-off call that runs a script file holding
a push isn't seen; the sandbox-off rule assumes the sandbox is on (it is on both machines),
since with it off every call holds the login; a UTF-16 file is matched for ASCII entries only; the state dir is <passwd home>/.local/state/dotclaude, so a lane CLI
run with $XDG_STATE_HOME set writes a config this guard never reads (opt-in reads as off);
gh's host and token come from the hook's environment. tests/setup/test_push_guard.py holds
the cases.
"""
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
TAG = "[push-guard]"
STATE = None  # tests patch it; None: <passwd home>/.local/state/dotclaude
GH = None  # tests patch it; None: the first of SYSTEM_GHS that exists
SYSTEM_CONFIG = True  # tests patch it off, to keep the runner's /etc/gitconfig out
SYSTEM_GITS = ("/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git")
SYSTEM_GHS = ("/usr/bin/gh", "/usr/local/bin/gh", "/opt/homebrew/bin/gh")
REMOTE = "origin"
LEAD_DOCS = ("STATUS.md", "PLAN.md")  # lane's SYNC_CARRY
LEAD_LINE = re.compile(r"^Lead branch: `([^`\n]+)`", re.MULTILINE)  # lane's LEAD_LINE_RE
LANE_BRANCH = "lane/"  # a shared lane's branch is lane/<its id>
PUSH_OK = re.compile(r"^push-ok[ \t]*=[ \t]*true[ \t]*$", re.MULTILINE)
BASE_LINE = re.compile(r'^base[ \t]*=[ \t]*"([^"\\\n]+)"[ \t]*$', re.MULTILINE)
# the words git and, anywhere after it, push (or git-push): what makes the guard look at a
# command, and what a sandbox-off call must hold to ask (Hayden's pick, 2026-12-05: the loose
# rule, since a command-shape pattern drew findings three review rounds running). Read in one
# pass (push_words): a `.*` between the words rescanned the text from each git, 5 s at 64 KiB.
GIT_WORD = re.compile(r"(?<![\w.-])git(?![\w-])")
PUSH_WORD = re.compile(r"(?<![\w-])push(?![\w-])")
GIT_PUSH_WORD = re.compile(r"(?<![\w.-])git-push(?![\w-])")
SHA_START = re.compile(r"(?:^|\n)\x01([0-9a-f]{40}|[0-9a-f]{64})\n")
GIT_WAIT = 5
GH_WAIT = 6
CMD_MAX = 64 << 10
FILE_MAX = 64 << 10
TEXT_MAX = 16 << 20
SHOWN = 6
STANDING = ("The standing push OK covers only a lone `git push origin <branch>` of the lead "
            "branch from the main checkout, or of a shared lane's own lane/<id> branch from that "
            "lane (CLAUDE.md, push rule); this push needs Hayden's ok.")

_MODS = {}


def _load(name):
    """hooks/<name>.py beside this file, loaded by its path and compiled from its source (no
    .pyc is read), once per process."""
    if name not in _MODS:
        path = os.path.join(HERE, name + ".py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, path))
        exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
        _MODS[name] = mod
    return _MODS[name]


def excluded_guard():
    return _load("excluded_guard")


def publish_check():
    return _load("gh_publish_check")


def push_words(text):
    """Whether text holds the word git with the word push somewhere after it, or git-push."""
    if GIT_PUSH_WORD.search(text):
        return True
    git_word = GIT_WORD.search(text)
    return bool(git_word and PUSH_WORD.search(text, git_word.end()))


class Ask(Exception):
    """The push gets a permission prompt; the message says why."""


class Deny(Exception):
    """The push is refused; the message says why."""


class Unsure(Exception):
    """A file that says where the push runs exists but can't be read: the push asks."""


class GitFail(Exception):
    def __init__(self, message, code=None, stderr=""):
        super().__init__(message)
        self.code, self.stderr = code, stderr


# --- places -----------------------------------------------------------------------------------

def state_dir():
    if STATE is not None:
        return STATE
    home = publish_check().passwd_home()
    return os.path.join(home, ".local", "state", "dotclaude") if home else None


def config_path(common):
    """lanelib.Repo.config_path for the repo whose (real) git common dir is common."""
    state = state_dir()
    if not state:
        return None
    key = hashlib.sha256(common.encode()).hexdigest()[:12]
    name = f"{os.path.basename(os.path.dirname(common))}-{key}.toml"
    return os.path.join(state, "lanes", name)


def private_fix_path(common, lane_id):
    """lanelib.Repo.private_fix_path: lane lane_id's private-fix flag."""
    path = config_path(common)
    return path and os.path.join(path.removesuffix(".toml") + ".private-fix", lane_id + ".json")


def read_small(path):
    """A regular file's text, at most FILE_MAX bytes; None when missing. OSError otherwise."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        data = os.read(fd, FILE_MAX + 1)
    finally:
        os.close(fd)
    if len(data) > FILE_MAX:
        raise OSError("too big")
    return data.decode("utf-8", "replace")


def git_env(real_config=False, system=None):
    """The env for a git call: no GIT_* from the hook's env, and with real_config False no
    system or global config either. real_config keeps them for the config and URL reads, since
    the push itself reads them; reading config runs nothing. system (SYSTEM_CONFIG when None)
    False drops system config from a real_config read: the tests' switch."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="none", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1",
               GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_ATTR_NOSYSTEM="1", LC_ALL="C")
    if not real_config:
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    elif not (SYSTEM_CONFIG if system is None else system):
        env.update(GIT_CONFIG_NOSYSTEM="1")
    return env


def git(cwd, *args, ok=(0,), real_config=False):
    """git's stdout as bytes; GitFail on a failure, a timeout or no system git."""
    exe = next((g for g in SYSTEM_GITS if os.path.isfile(g)), None)
    if not exe:
        raise GitFail("no system git")
    cmd = [exe, "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
           "-c", "log.showSignature=false", "-c", "core.quotePath=false", *args]
    try:
        p = subprocess.run(cmd, cwd=cwd, env=git_env(real_config), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=GIT_WAIT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitFail(f"git {args[0]}: {type(e).__name__}") from None
    if p.returncode not in ok:
        text = p.stderr.decode("utf-8", "replace")
        err = text.strip().splitlines()
        raise GitFail(f"git {args[0]} exited {p.returncode}" + (f": {err[-1]}" if err else ""),
                      p.returncode, text)
    return p.stdout


class Place:
    """Where a push runs from, when the standing OK can apply there: the main checkout of an
    opted-in repo ("lead"), or a registered lane of one ("lane"; shared when its record names
    lane/<its id>, the only kind with a standing OK)."""

    def __init__(self, kind, top, common, lane_id=None, branch=None, config="", shared=True):
        self.kind, self.top, self.common, self.shared = kind, top, common, shared
        self.lane_id, self.branch, self.config = lane_id, branch, config


def place(cwd):
    """The Place for cwd, or None (not a repo, or not opted in): "lead" for the main checkout,
    "lane" inside a registered lane's folder, "other" for any other checkout of the repo.
    GitFail when git can't say."""
    try:
        out = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel",
                  "--git-common-dir").decode("utf-8", "surrogateescape").splitlines()
    except GitFail as e:
        # git's own words (LC_ALL=C) for no repo and a bare one; any other 128, such as a config
        # git refuses to load, can't say where the push runs
        if e.code == 128 and re.search(r"^fatal: (?:not a git repository|this operation must "
                                       r"be run in a work tree)", e.stderr, re.MULTILINE):
            return None
        raise
    if len(out) != 2:
        raise GitFail("rev-parse gave no top level and common dir")
    top, common = os.path.realpath(out[0]), os.path.realpath(out[1])
    path = config_path(common)
    try:
        config = read_small(path) if path else None
    except OSError as e:
        raise Unsure(f"the lanes config can't be read ({e})") from None
    if not config or not PUSH_OK.search(config):
        return None
    if top == os.path.dirname(common):
        return Place("lead", top, common, config=config)
    # the lane whose folder holds top: top itself, or an ancestor when top is a checkout nested
    # in a lane (`lane next`'s <lane>/.lane-next/tree), which belongs to that lane
    d = top
    while True:
        lane_id = os.path.basename(d)
        recorded = registered(common, lane_id, d) if lane_id else None
        if recorded is not None:
            break
        if os.path.dirname(d) == d:
            return Place("other", top, common, config=config, shared=False)
        d = os.path.dirname(d)
    # a lane not on lane/<its id>, or a checkout nested in one, gets no standing OK; its
    # private-fix flag still asks
    if d != top or recorded != LANE_BRANCH + lane_id:
        return Place("lane", top, common, lane_id, None, config, shared=False)
    ref = git(top, "symbolic-ref", "-q", "HEAD", ok=(0, 1)).decode("utf-8", "replace").strip()
    branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else None
    return Place("lane", top, common, lane_id, branch, config)


def registered(common, lane_id, top):
    """The branch <common>/lanes/<id>/lane.json records for lane_id at top; None when there is no
    record, it names another lane or path, or no branch; Unsure when it can't be read."""
    try:
        text = read_small(os.path.join(common, "lanes", lane_id, "lane.json"))
        rec = json.loads(text) if text is not None else None
    except (OSError, ValueError) as e:
        raise Unsure(f"lane {lane_id}'s record can't be read ({type(e).__name__})") from None
    if rec is None:
        return None
    if not isinstance(rec, dict):
        raise Unsure(f"lane {lane_id}'s record isn't a JSON object")
    if rec.get("id") != lane_id:
        return None
    path, branch = rec.get("path"), rec.get("branch")
    if not (isinstance(path, str) and os.path.realpath(path) == top):
        return None
    return branch if isinstance(branch, str) else None


def flagged_lanes(common):
    """[(lane id, recorded branch or None, recorded path or None)] for each lane with a
    private-fix flag, listed from
    the flag dir itself, so a flag whose record is gone still counts. Unsure when the flags or
    a flagged lane's record can't be read."""
    path = private_fix_path(common, "x")
    if not path:
        raise Unsure("the lanes state dir is unknown, so private-fix flags can't be listed")
    try:
        names = sorted(os.listdir(os.path.dirname(path)))
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Unsure(f"the private-fix flags can't be listed ({type(e).__name__})") from None
    out = []
    for name in names:
        if not name.endswith(".json"):
            continue
        lane_id = name[:-len(".json")]
        try:
            text = read_small(os.path.join(common, "lanes", lane_id, "lane.json"))
            rec = json.loads(text) if text is not None else None
        except (OSError, ValueError) as e:
            raise Unsure(f"lane {lane_id}'s record can't be read ({type(e).__name__})") from None
        branch, path = (rec.get("branch"), rec.get("path")) if isinstance(rec, dict) \
            else (None, None)
        out.append((lane_id, branch if isinstance(branch, str) else None,
                    path if isinstance(path, str) else None))
    return out


def flagged_in_push(pl, branch):
    """(lane id, why) when the push may send a flagged lane's unpushed work, else None. The
    flag follows commits, not names: every commit the push's source can name where it runs
    (so HEAD, heads/<b>, a copy under another name, or a branch named like a pseudo-ref all
    count) is checked against the work of each flagged lane, its recorded branch and its own
    HEAD (a rename or a switch keeps the record's name), and the push asks when it would send a
    commit of that work origin lacks. A refused parse (branch None), a source git can't
    resolve, a flag whose record names no branch or folder, or an unreadable lane HEAD asks
    too. Known limits: a rebased or cherry-picked copy has new commit ids and passes, and so
    does work on a third branch the lane neither records nor has checked out. Only runs while
    a flag exists."""
    flagged = flagged_lanes(pl.common)
    if not flagged:
        return None
    first = flagged[0][0]
    if branch is None:
        return first, "this push's branch can't be read"
    # every commit the source can name: push matches a name against refs before rev-parse's
    # pseudo-refs (a branch ORIG_HEAD is pushed, not the ORIG_HEAD file), so take each reading
    names = [branch] if branch.startswith("refs/") else \
        [branch] + [f"refs/{p}{branch}" for p in ("", "heads/", "tags/", "remotes/")]
    srcs = {c for c in (commit_of(pl.top, n) for n in names) if c}
    if not srcs:
        return first, f"git can't say which commits {branch} names"
    not_public = ["--not", f"--remotes={REMOTE}", "--"]
    sent = set(git(pl.top, "rev-list", *sorted(srcs), *not_public).split())
    for lane_id, lane_branch, lane_path in flagged:
        if lane_branch is None or lane_path is None:
            return lane_id, "its lane record names no branch or folder to tell its commits by"
        # its recorded branch, and its own HEAD: a rename or a switch keeps the record's name
        tips = {commit_of(pl.top, f"refs/heads/{lane_branch}")}
        try:
            tips.add(commit_of(lane_path, "HEAD"))
        except GitFail as e:
            return lane_id, f"its folder's HEAD can't be read ({e})"
        tips.discard(None)
        if tips and sent & set(git(pl.top, "rev-list", *sorted(tips), *not_public).split()):
            return lane_id, f"{branch} sends commits of lane {lane_id}'s work that origin lacks"
    return None


def commit_of(cwd, name):
    """The commit name resolves to in cwd, or None when it names nothing (rev-parse --verify
    --quiet's exit 1, no output). GitFail on any other failure."""
    try:
        return git(cwd, "rev-parse", "--verify", "--quiet", "--end-of-options",
                   f"{name}^{{commit}}").decode().strip() or None
    except GitFail as e:
        if e.code == 1 and not e.stderr.strip():
            return None
        raise
    first = flagged[0][0]
    if branch is None:
        return first, "this push's branch can't be read"
    try:
        src = git(pl.top, "rev-parse", "--verify", "--quiet", "--end-of-options",
                  f"{branch}^{{commit}}").decode().strip()
    except GitFail:
        return first, f"git can't say which commits {branch} names"
    not_public = ["--not", f"--remotes={REMOTE}", "--"]
    sent = set(git(pl.top, "rev-list", src, *not_public).split())
    for lane_id, lane_branch in flagged:
        if lane_branch is None:
            return lane_id, "its lane record names no branch to tell its commits by"
        try:
            tip = git(pl.top, "rev-parse", "--verify", "--quiet", "--end-of-options",
                      f"refs/heads/{lane_branch}^{{commit}}").decode().strip()
        except GitFail:
            continue  # no such local branch: none of its unpushed work is here to send
        if sent & set(git(pl.top, "rev-list", tip, *not_public).split()):
            return lane_id, f"{branch} sends commits of {lane_branch} that origin lacks"
    return None


def private_flagged(common, lane_id):
    """Whether the lane carries a private-fix flag; True when that can't be told."""
    path = private_fix_path(common, lane_id)
    if not path:
        return True
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return True


# --- the command ------------------------------------------------------------------------------

def the_push(command):
    """The pushed branch name when command is one plain `git push origin <spec>`, with spec
    <b>, <b>:<b> or <b>:refs/heads/<b>. None when it holds no git push call; Ask otherwise."""
    eg = excluded_guard()
    try:
        pieces = list(eg.shell_pieces(command))
        pushes = [argv for argv, _ in eg.path_calls(command, {"git"})
                  if eg.push_args(argv) is not None]
    except Exception as e:  # noqa: BLE001 (a lexer refusal or a bug: either way, can't read it)
        raise Ask(f"the command can't be read ({type(e).__name__})") from None
    if not pushes:
        return None
    argv = pushes[0]
    if len(pushes) > 1 or len(pieces) != 1 or pieces[0][1] or pieces[0][0] != argv:
        raise Ask("it isn't one git push alone")
    if command.strip() != " ".join(argv) or not all(eg.PLAIN_WORD.fullmatch(w) for w in argv):
        raise Ask("its words aren't plain (a quote, an expansion or extra space)")
    if argv[:2] != ["git", "push"]:
        raise Ask("git runs with an option before `push` (such as -C or -c)")
    try:
        options, repos, refspecs = eg.git_argv("push", argv[2:])
    except eg.Refusal:
        raise Ask("its options can't be read") from None
    if options:
        raise Ask("it passes an option (" + ", ".join(
            ("--" if len(n) > 2 or not n.startswith("-") else "") + n for n, _ in options) + ")")
    if repos != [REMOTE]:
        raise Ask(f"it doesn't push to {REMOTE} alone")
    if len(refspecs) != 1:
        raise Ask("it doesn't name exactly one branch")
    src, colon, dst = refspecs[0].partition(":")
    if colon and dst not in (src, "refs/heads/" + src):
        raise Ask(f"{refspecs[0]!r} pushes to another name than its own")
    if src.startswith("refs/") or not eg.branch_name_ok(src):
        raise Ask(f"{refspecs[0]!r} isn't a plain branch name")
    return src


def check_branch(cwd, branch):
    """Ask when branch is main, master, HEAD, a protected-list name or the remote's default."""
    eg = excluded_guard()
    if branch in eg.PROTECTED_BRANCHES:
        raise Ask(f"{branch} is main, master or HEAD")
    try:
        listed = eg.listed_protected_branches()
    except ValueError as e:
        raise Ask(f"the protected-branches list can't be read ({e})") from None
    if branch in listed:
        raise Ask(f"{branch} is in the protected-branches list")
    default = eg.remote_default_branch(cwd, {}, REMOTE)
    if default is None:
        raise Ask(f"{REMOTE}'s default branch can't be read (refs/remotes/{REMOTE}/HEAD): ask "
                  f"Hayden to run `git remote set-head {REMOTE} <default branch>` once")
    if branch == default:
        raise Ask(f"{branch} is {REMOTE}'s default branch")


def check_lead(pl, branch, tip):
    try:
        status = git(pl.top, "cat-file", "blob", f"{tip}:STATUS.md", ok=(0, 128))
    except GitFail as e:
        raise Ask(f"its STATUS.md can't be read ({e})") from None
    m = LEAD_LINE.search(status.decode("utf-8", "replace"))
    if not m or m.group(1) != branch:
        raise Ask(f"{branch}'s STATUS.md doesn't name it on a `Lead branch:` line, so it isn't "
                  "the lead branch")
    base = BASE_LINE.search(pl.config)
    base = base.group(1) if base else "origin/main"
    base = base if base.startswith("refs/") else f"refs/remotes/{base}"
    try:
        names = git(pl.top, "diff", "--name-only", "-z", "--no-renames", "--no-ext-diff",
                    "--no-textconv", f"{base}...{tip}", "--")
        # each commit's own paths too: a file committed and then deleted in the range is still
        # published (a swept `commit -a`); --cc lists a merge's paths only where it differs
        # from every parent, so merging a fresh base adds nothing; commits already on origin
        # are public, and rechecking them would ask on every later push
        per_commit = git(pl.top, "log", "--format=%x01%H", "--name-only", "-z", "--no-renames",
                         "--cc", "--no-ext-diff", "--no-textconv", f"{base}..{tip}",
                         "--not", f"--remotes={REMOTE}", "--")
    except GitFail as e:
        raise Ask(f"its diff from {base} can't be read ({e})") from None
    paths = {n for n in names.decode("utf-8", "replace").split("\0") if n}
    paths |= commit_paths(per_commit)
    other = sorted(paths - set(LEAD_DOCS))
    if other:
        shown = ", ".join(other[:SHOWN]) + (f" and {len(other) - SHOWN} more"
                                            if len(other) > SHOWN else "")
        raise Ask(f"the lead branch changes more than {' and '.join(LEAD_DOCS)} since {base}: "
                  f"{shown} (a stale {base} looks like this too: fetch, then retry)")


# --- the push's own config -------------------------------------------------------------------

CONFIG_KEYS = re.compile(r"^(?:remote\.origin\.push|push\.(?:default|followtags|recursesubmodules)"
                         r"|submodule\.recurse|branch\..*\.merge)$", re.DOTALL)
TRUE = ("true", "yes", "on", "1", None)
FALSE = ("false", "no", "off", "0", "")


def as_bool(value):
    """git's reading of a boolean config value, or None when git would refuse it."""
    v = value.lower() if value is not None else None
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    return int(v) != 0 if re.fullmatch(r"-?[0-9]+", v) else None


def check_config(pl, branch):
    """Ask when config the real push reads (system, global and the repo's, measured on git
    2.43) sends a plain `git push origin <branch>` elsewhere or adds refs to it: a push refmap,
    push.default upstream with another upstream branch, followTags, submodule pushes, or a push
    URL that isn't the fetch URL (pushurl, pushInsteadOf)."""
    try:
        out = git(pl.top, "config", "-z", "--get-regexp",
                  r"^(remote\.origin\.push|push\..*|submodule\.recurse|branch\..*\.merge)$",
                  ok=(0, 1), real_config=True)
        urls = [git(pl.top, "remote", "get-url", "--all", *flag, REMOTE, real_config=True)
                .decode("utf-8", "replace").split("\n") for flag in ((), ("--push",))]
    except GitFail as e:
        raise Ask(f"the push's git config can't be read ({e})") from None
    last, submodules = {}, "no"
    for item in out.decode("utf-8", "surrogateescape").split("\0"):
        key, nl, value = item.partition("\n")
        value = value if nl else None
        if key and CONFIG_KEYS.fullmatch(key):
            last.setdefault(key, []).append(value)
        # whichever of the two comes last in config order wins (measured, git 2.43)
        if key == "push.recursesubmodules":
            submodules = (value or "").lower()
        elif key == "submodule.recurse":
            submodules = "no" if as_bool(value) is False else "on-demand"
    why = []
    if "remote.origin.push" in last:
        why.append("remote.origin.push maps pushed branches to other names")
    default = (last.get("push.default") or [""])[-1] or ""
    merge = (last.get(f"branch.{branch}.merge") or [None])[-1]
    if default.lower() in ("upstream", "tracking") and merge not in (None, f"refs/heads/{branch}"):
        why.append(f"push.default={default} with {branch}'s upstream {merge}")
    if "push.followtags" in last and as_bool(last["push.followtags"][-1]) is not False:
        why.append("push.followTags adds tags")
    if submodules not in ("no", "check", "false", "off", "0"):
        why.append("submodule pushes are on (push.recurseSubmodules, submodule.recurse)")
    fetch, push = ([u for u in us if u] for us in urls)
    if len(push) != 1:
        why.append(f"{REMOTE} has {len(push)} push URLs")
    elif fetch[:1] != push:
        why.append(f"{REMOTE}'s push URL isn't its fetch URL (pushurl, pushInsteadOf)")
    if why:
        raise Ask("git config changes what this push sends: " + "; ".join(why))
    return push[0]


def commit_paths(out):
    """The paths in `git log --format=%x01%H --name-only -z` output: each commit is \\x01, its
    name and NUL, then its paths NUL-separated, the first after one newline."""
    paths, after_header = set(), False
    for token in out.decode("utf-8", "replace").split("\0"):
        if token.startswith("\x01") and re.fullmatch(r"\x01[0-9a-f]{40,64}", token):
            after_header = True
            continue
        if after_header and token.startswith("\n"):
            token = token[1:]
        after_header = False
        if token:
            paths.add(token)
    return paths


# --- public or private ------------------------------------------------------------------------

GITHUB = (re.compile(r"https://(?:[^@/\s]+@)?github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?/?"),
          re.compile(r"ssh://(?:[^@/\s]+@)?github\.com(?::[0-9]+)?/([^/\s]+)/([^/\s]+?)(?:\.git)?/?"),
          re.compile(r"(?:[^@/\s:]+@)?github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?/?"))
OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")


def github_repo(url):
    """(owner, name) of a github.com remote URL, or None."""
    for form in GITHUB:
        m = form.fullmatch(url)
        if m and OWNER.fullmatch(m.group(1)) and NAME.fullmatch(m.group(2)) \
                and m.group(2) not in (".", ".."):
            return m.group(1), m.group(2)
    return None


def repo_private(url):
    """Whether GitHub says the repo at url is private; False on anything else."""
    repo = github_repo(url)
    gh = GH if GH is not None else next((g for g in SYSTEM_GHS if os.path.isfile(g)), None)
    if not repo or not gh:
        return False
    try:
        p = subprocess.run([gh, "api", f"repos/{repo[0]}/{repo[1]}", "--jq", ".private"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=GH_WAIT)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0 and p.stdout.strip() == b"true"


# --- the denylist scan ------------------------------------------------------------------------

def scan(pl, branch, tip):
    """Deny on a denylist hit in the pushed range; Ask when the range can't be read."""
    G = publish_check()
    try:
        index, entries = G.denylist()
    except G.Unusable as e:
        raise Deny(f"the private denylists can't be read, so nothing is pushed to a public "
                   f"repo: {e}") from None
    if not entries:
        return
    v = G.Verdict(entries, index)
    found = []

    def look(label, text):
        hit = G.first_hit(text, entries)
        if not hit and "\0" in text:  # UTF-16 under -a: ASCII letters with NULs between
            hit = G.first_hit(text.replace("\0", ""), entries)
        if hit:
            found.append(f"{label}, line {hit[0]}, matches the entry at {v.at(hit[1])}")

    look("the branch name", branch)
    rng = [tip, "--not", f"--remotes={REMOTE}"]
    try:
        messages = git(pl.top, "log", "--no-show-signature",
                       "--format=%x01%H%n%an <%ae>%n%cn <%ce>%n%B", *rng)
        patches = git(pl.top, "log", "-p", "-U0", "-a", "--no-ext-diff", "--no-textconv",
                      "--no-color", "--cc", "--no-show-signature", "--format=%x01%H", *rng)
    except GitFail as e:
        raise Ask(f"the pushed range can't be read for the denylist scan ({e})") from None
    if len(messages) + len(patches) > TEXT_MAX:
        raise Ask(f"the pushed range is over {TEXT_MAX >> 20} MiB, too big to scan")
    for sha, body in records(messages):
        look(f"commit {sha[:12]}'s message or identities" if sha else "the range's log", body)
    for sha, body in records(patches):
        kept = "\n".join(line if not line.startswith("-") else ""
                         for line in body.split("\n"))
        look(f"commit {sha[:12]}'s patch" if sha else "the range's log", kept)
    if found:
        more = len(found) - SHOWN
        raise Deny("the push would publish text a private denylist holds, to a repo that isn't "
                   "private:\n" + "\n".join(f"- {p}" for p in found[:SHOWN])
                   + (f"\n- and {more} more" if more > 0 else ""))


def records(out):
    """(sha, text) for each commit in git log output whose records start with \\x01 and the
    commit's hex name on its own line; every byte lands in some text (a lead with no sha
    first), so a \\x01 in a message or a file can only split a record, never hide text, and a
    label is always a validated hex name."""
    parts = SHA_START.split(out.decode("utf-8", "replace"))
    if parts[0]:
        yield None, parts[0]
    for i in range(1, len(parts), 2):
        yield parts[i], parts[i + 1]


# --- the verdict ------------------------------------------------------------------------------

def classify(event):
    """("none" | "pass" | "ask" | "deny", reason) for a hook event."""
    if event.get("tool_name") not in (None, "Bash"):
        return "none", ""
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    cwd = event.get("cwd")
    if not isinstance(command, str) or not push_words(command) \
            or not isinstance(cwd, str) or not os.path.isabs(cwd):
        return "none", ""
    try:
        if len(command) > CMD_MAX:
            raise Ask("the command is too long to read")
        branch, refusal = the_push(command), None
    except Ask as e:
        branch, refusal = None, e
    if branch is None and refusal is None:
        # push text the parser doesn't read as a git push (a one-liner, a pipe into a shell,
        # git-push): only the bare form runs outside the sandbox with the GitHub login, so such
        # a push can publish only from a sandbox-off call (Hayden's pick, 2026-12-05)
        if inp.get("dangerouslyDisableSandbox") is not True:
            return "none", ""
        refusal = Ask("the command holds push text and runs with the sandbox off, so a push "
                      "inside it would reach GitHub unchecked")
    try:
        pl = place(cwd)
    except GitFail as e:
        return "ask", f"{TAG} {STANDING} Why: git can't tell where this push runs ({e})."
    except Unsure as e:
        return "ask", f"{TAG} {STANDING} Why: {e}."
    if pl is None:
        return "none", ""
    try:  # branch is None only with a refusal: a push whose branch can't be read
        hit = flagged_in_push(pl, branch)
    except (Unsure, GitFail) as e:
        return "ask", f"{TAG} {STANDING} Why: {e}."
    if hit:
        return "ask", (f"{TAG} {STANDING} Why: lane {hit[0]} fixes a private finding (`lane new "
                       f"--private-fix`), and {hit[1]}, so this push asks.")
    if not pl.shared:
        if pl.kind != "lane" or not private_flagged(pl.common, pl.lane_id):
            return "none", ""
        return "ask", (f"{TAG} {STANDING} Why: lane {pl.lane_id} fixes a private finding "
                       "(`lane new --private-fix`), so each of its pushes asks.")
    try:
        if refusal:
            raise refusal
        check_branch(pl.top, branch)
        try:
            tip = git(pl.top, "rev-parse", "--verify", "--quiet", "--end-of-options",
                      f"refs/heads/{branch}^{{commit}}").decode().strip()
        except GitFail:
            raise Ask(f"there is no local branch {branch}") from None
        if pl.kind == "lane":
            own = LANE_BRANCH + pl.lane_id
            if branch != own:
                raise Ask(f"lane {pl.lane_id}'s own branch is {own}, not {branch}")
            if pl.branch != own:
                raise Ask(f"lane {pl.lane_id} has "
                          + (f"{pl.branch} checked out" if pl.branch else "no branch checked out")
                          + f", not {own}")
            if private_flagged(pl.common, pl.lane_id):
                raise Ask(f"lane {pl.lane_id} fixes a private finding (`lane new "
                          "--private-fix`), so each of its pushes asks")
        else:
            check_lead(pl, branch, tip)
        url = check_config(pl, branch)
        if not repo_private(url):
            scan(pl, branch, tip)
    except Ask as e:
        return "ask", f"{TAG} {STANDING} Why: {e}."
    except Deny as e:
        return "deny", f"{TAG} {e}"
    return "pass", ""


def judge(event):
    """("ask" | "deny", reason), or None for no output."""
    kind, reason = classify(event)
    return (kind, reason) if kind in ("ask", "deny") else None


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    verdict = judge(event) if isinstance(event, dict) else None
    if verdict:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": verdict[0],
                                                 "permissionDecisionReason": verdict[1]}}))


if __name__ == "__main__":
    main()
