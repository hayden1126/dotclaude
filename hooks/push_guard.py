"""PreToolUse(Bash) guard for every git push: the standing push OKs, and what the pushed commits
would make public. hooks/push-guard.sh runs it.

In a repo opted in with `lane init --push-ok` (the `push-ok = true` line of its lanes config, in
the state dir no sandboxed command can write), CLAUDE.md lets two pushes run without Hayden's
ok in chat, and this guard checks each:

1. The lead branch, from the main checkout: `git push origin <b>` where <b>'s own STATUS.md has
   the line "Lead branch: `<b>`", in a repo GitHub calls private (Hayden's pick, 2026-12-23: its
   history stays unpushed elsewhere), and both `git diff --name-only <base>...<b>` (the lanes
   config's base, origin/main by default) and each commit in <base>..<b> (a merge by `--cc`)
   touch only STATUS.md and PLAN.md, the lead's docs (lane's SYNC_CARRY): a file committed and
   then deleted is still published. A stale base can only add paths, so it errs toward the ask.
2. A shared lane's own branch, from that lane: a shared lane is a registered lane whose record
   names the branch `lane/<its id>` (lane ids carry no machine name, so a lane keeps its branch
   when it moves between devices or people). `git push origin lane/<id>` passes while the lane
   has lane/<id> checked out; any other push from it asks.

Both take only `<b>`, `<b>:<b>` or `<b>:refs/heads/<b>` as the one refspec, to `origin` named
once, with no option, as the whole command in plain words (the one form that runs outside the
sandbox), and never main, master, HEAD, a name in the protected-branches list, or the remote's
default branch (excluded_guard's F4 sources, unreadable ones included).

While any lane of the repo carries a private-fix flag (`lane new --private-fix`, in the state
dir beside the config; `lane done` clears it), every push from the repo asks, from every
checkout, whatever it sends (Hayden's pick, 2026-12-05: following the lane's work by branch
name, then by commit, kept missing places it lives, four review rounds running), in a repo
not opted in too (2026-12-06: a flag only opted-in repos honoured was a silent no-op).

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
published. Your own address (git's user.email) is no hit as a commit's author or committer, where
every public commit of yours shows it, and is one anywhere else (Hayden's pick, 2026-12-15).

Every other push this guard can read, to a repo that isn't private, is checked too, opted in or
not, from any checkout. GitHub is asked whether the repo is private when there are denylists to
scan for, and with none only once an address is found:

- Refused: a commit whose author or committer address git made up from a hostname
  (device_address: a domain with no dot, one under DEVICE_DOMAINS, or one that starts with this
  device's name, unless it is the user.email you set), whatever the lists hold, on a standing
  push as well (HN1). The refusal names the commit and the field, never the address. A commit
  another remote holds already may be someone else's, so it asks instead. setup.sh's
  user.useConfigOnly stops git making one.
- Refused: a push that reaches commits of the lead branch the lanes config's base (origin/main by
  default) lacks (lead_found, Hayden's pick, 2026-12-23): a lane that merged the lead branch, where
  a carry copies STATUS.md in one commit. Commits are compared, not words, and what another branch
  on the remote holds excuses none. The lead branch is the one the main checkout's STATUS.md names;
  pushed itself, under its own name, it asks and shows the count. A STATUS.md, `Lead branch:` line,
  branch or base that can't be read or isn't here asks; with no such line at all, a lanes repo's
  push that asks anyway says the check didn't run, and one that passes still passes. A
  folder on this machine publishes nothing, so a push there passes.
- The same denylist scan, with the name of each branch and tag it pushes, as a warning: a push that asks anyway gets the hits in its prompt, and
  one with no other rule asks on a hit and gets no output without one (Hayden's pick,
  2026-12-15). A scan that can't run warns too, saying why.

The range is what the command sends (sent) less what its remote's tracking refs hold: everything,
for a remote never fetched, a URL, or a remote that pushes to another repo than the one it fetches
from, unless GitHub calls them all public (two spellings of one repo count as two outside GitHub).
The refs of a branch a GitHub repo has since deleted or rewritten stay here, so what only a branch
other than the main one leaves out is scanned as well, and on a hit GitHub is asked for those
branches and its main one (recheck, live_tips): the push asks unless GitHub has the commit on one
(Hayden's pick, 2026-12-15). Only one git push alone, with no quote, variable or pattern and at
most a `-C <dir>`, can be read for sure. For any other command that runs a git push as
excluded_guard's lexer reads it (holds_push), and any sandbox-off text naming one, the cwd's HEAD
is checked instead (check_guess): against each remote set here, and the one git picks by itself,
that GitHub doesn't call private, less what a remote GitHub calls public holds already. What that
finds shows in a prompt that says so (the lead branch's commits only where such a push can reach
GitHub: with the sandbox off, or one push alone). Text that only names a push (`git stash push`, a message, a
one-liner's quoted command) is left alone inside the sandbox: only the bare form runs outside it
with the GitHub login.

From the main checkout or such a lane, every other `git push` (another branch, a flag, a second
command, a `cd`, `git -C`), any call with the sandbox off whose text holds a push command (a push
in a one-liner, a pipe into a shell or git-push publishes only from such a call: inside the sandbox
it has no GitHub login, so it gets no output there; push text is the word git with the word push
anywhere after it, so prose naming both asks too, and a PR body goes by --body-file), and any check
that fails or can't run (git failing to say where the push runs, or a lanes config or lane record
that exists but can't be read, included), gets "ask": the standing OK becomes a permission prompt,
never a silent run. A passing push gets no output, so settings' `Bash(git push origin *)` allow
runs it and its asks (`*main*`, `*HEAD*`, `*+*`, a leading flag) still win. A repo not opted in, a
lane whose record names a branch other than lane/<its id>, or a cwd outside a repo has no standing
OK, and there a push asks when it goes to a repo GitHub doesn't call private (goes_public: the
prompt names the repo, the branches and the number of commits). One it can't read (a quote, a chain,
text a shell runs, a launcher, `git subtree push`) asks when the repository it names isn't private,
when that isn't read and any remote where it runs isn't, or when the shell expands its name: with
the sandbox off, or when it is one push alone, which runs outside the sandbox in any spelling. A
push to a private repo or to a folder on this machine gets no output, and CLAUDE.md's prose rule
stands there, except while a lane is flagged (above). A shared
lane that has switched off lane/<its id> asks. When the flags can't be listed (no passwd home, so
no state dir, or a flag dir that won't list), every push from every repo asks: the lane CLI finds
its state dir by $XDG_STATE_HOME or ~ and may have written a flag there.

Reuse by path, never by sys.path: excluded_guard's zsh lexer, push parser (git's option
table, which excluded_guard loads from bash_words.py) and branch checks, and
gh_publish_check's denylist reader and matcher. Every git call runs a system git
with no GIT_* variable from the hook's env, no system or global config, no transport, no
external diff, textconv, signature check or fsmonitor, and a timeout; one event's calls share
BUDGET seconds, so the guard answers before settings.json cuts its shim off.

The shim FAILS CLOSED: if this module exits non-zero or prints something that isn't JSON, any
command whose text has the word git followed later by the word push asks.

Accepted limits (accidents, not an adversary, are the target): the range's lower bound is origin's
remote-tracking refs, which sandboxed git can write, so a planted refs/remotes/origin/main could
hide commits from the scan, and a remote given a new URL, or a main branch rewritten, since the
last fetch is judged by what the old one held; outside GitHub, or behind an ssh alias for it, so is
every branch on record here, as is a default branch the remote dropped for one called neither main
nor master; config from the Bash command's own env (GIT_CONFIG_PARAMETERS, GIT_CONFIG_COUNT) never
reaches the hook; a sandbox-off call that runs a script file holding a push isn't seen, nor is a
push in a heredoc that ssh or docker hands on; a push in a chain, a pipe or a one-liner, or with another option before `push`, is never refused for a device's
address, and one that sends anything but its cwd's HEAD goes unchecked, a commit or a remote the
same command makes first included, as does a public URL where every remote set is private; `git
push origin :` is read as the branches origin's tracking refs name, so one the remote has and the
last fetch didn't bring isn't; an address made up on a network that named the device outside
DEVICE_DOMAINS, under another first label than its name now, passes; an annotated tag's own tagger
and message aren't read; a push that names no ref is read as HEAD, whatever push.default,
remote.<name>.push and remote.<name>.mirror say; a dry run is judged as the push it tries; the
sandbox-off rule assumes the sandbox is on (it is on both machines), since with it off every call holds the login; a UTF-16 file is matched for ASCII entries only; the
state dir is <passwd home>/.local/state/dotclaude, so a lane CLI run with $XDG_STATE_HOME set, or a
$HOME other than the passwd home, writes a config and flags this guard never reads: opt-in reads as
off and, worse, a private-fix flag is missed, in any repo;
only the lead branch STATUS.md names now is known, not one it named before, and its commits are
measured against origin/main even for a push to another remote;
gh's host and token come from the hook's environment. tests/setup/test_push_guard.py holds
the cases.
"""
import hashlib
import importlib.util
import json
import os
import re
import socket
import stat
import subprocess
import sys
import time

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
LEAD_START = re.compile(r"^Lead branch:", re.MULTILINE)  # a line LEAD_LINE may fail to read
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
# seconds for all of one event's git and gh calls together: settings.json cuts the shim off at 15,
# and a guard cut off says nothing of what it found
BUDGET = 12
CMD_MAX = 64 << 10
FILE_MAX = 64 << 10
STATUS_MAX = 1 << 20  # a STATUS.md can be longer than any config: lane's NOTES_MAX
TEXT_MAX = 16 << 20
LIVE_MAX = 100  # branches GitHub is asked about, the newest
SHOWN = 6
STANDING = ("The standing push OK covers only a lone `git push origin <branch>` of the lead "
            "branch of a private repo from the main checkout, or of a shared lane's own lane/<id> "
            "branch from that lane (CLAUDE.md, push rule); this push needs Hayden's ok.")

# an address under one of these is a machine's, not a person's: what git makes up from a hostname
# (`.(none)` where it finds no domain), mDNS and the private names of RFC 6762 (appendix G) and
# 8375, and Tailscale's
DEVICE_DOMAINS = (".(none)", ".local", ".localdomain", ".lan", ".home", ".home.arpa", ".internal",
                  ".intranet", ".private", ".corp", ".ts.net")

_MODS = {}
_SAID = {}  # the running event's answers from GitHub, by what was asked, cleared by classify
_READ = {}  # the running event's scans, by range_of, cleared by classify
_END = [None]  # the running event's deadline (time.monotonic), set by classify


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


class Unnamed(Exception):
    """A lanes repo names no lead branch, so its commits can't be looked for: a prompt says so."""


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


def read_small(path, size=FILE_MAX):
    """A regular file's text, at most size bytes; None when missing. OSError otherwise."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        data = os.read(fd, size + 1)
    finally:
        os.close(fd)
    if len(data) > size:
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
                           capture_output=True, timeout=left(GIT_WAIT))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitFail(f"git {args[0]}: {type(e).__name__}") from None
    if p.returncode not in ok:
        text = p.stderr.decode("utf-8", "replace")
        err = text.strip().splitlines()
        raise GitFail(f"git {args[0]} exited {p.returncode}" + (f": {err[-1]}" if err else ""),
                      p.returncode, text)
    return p.stdout


def left(wait):
    """wait, or the seconds the event's BUDGET has left when that is less; never below 0."""
    return wait if _END[0] is None else max(0.0, min(wait, _END[0] - time.monotonic()))


def no_repo(e):
    """Whether GitFail e is git's own words (LC_ALL=C) for a dir in no repo. Any other 128, such
    as a config git refuses to load, can't say where a push runs."""
    return e.code == 128 and bool(re.search(r"^fatal: not a git repository", e.stderr,
                                            re.MULTILINE))


class Place:
    """Where a push runs from: the main checkout of an opted-in repo ("lead"), a registered
    lane of one ("lane"; shared when its record names lane/<its id>, the only kind with a
    standing OK), or any other checkout ("other", never shared), where only a private-fix
    flag can make the push ask."""

    def __init__(self, kind, top, common, lane_id=None, branch=None, config="", shared=True):
        self.kind, self.top, self.common, self.shared = kind, top, common, shared
        self.lane_id, self.branch, self.config = lane_id, branch, config


def opted_in(common):
    """The repo's lanes config text when it opts in (push-ok = true), else None. Unsure when it
    can't be read."""
    path = config_path(common)
    try:
        config = read_small(path) if path else None
    except OSError as e:
        raise Unsure(f"the lanes config can't be read ({e})") from None
    return config if config and PUSH_OK.search(config) else None


def place(cwd):
    """The Place for cwd, or None (not a repo): "lead" for the main checkout of an opted-in
    repo, "lane" inside a registered lane's folder of one, "other" for any other checkout, and
    for every checkout of a repo not opted in, where no standing OK applies but a private-fix
    flag still asks (Hayden's pick, 2026-12-06). GitFail when git can't say."""
    try:
        out = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel",
                  "--git-common-dir").decode("utf-8", "surrogateescape").splitlines()
    except GitFail as e:
        if no_repo(e):
            return None
        if not (e.code == 128 and re.search(r"^fatal: this operation must be run in a work "
                                            r"tree", e.stderr, re.MULTILINE)):
            raise
        # a git dir or a bare repo: git pushes from there too, so the repo's flag must still
        # be seen; no standing OK comes from it
        common = os.path.realpath(git(cwd, "rev-parse", "--path-format=absolute",
                                      "--git-common-dir").decode("utf-8", "surrogateescape")
                                  .strip())
        return Place("other", os.path.realpath(cwd), common, config=None, shared=False)
    if len(out) != 2:
        raise GitFail("rev-parse gave no top level and common dir")
    top, common = os.path.realpath(out[0]), os.path.realpath(out[1])
    config = opted_in(common)
    if not config:  # no standing OK here, but a flag still asks (classify)
        return Place("other", top, common, config=None, shared=False)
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
    # a lane not on lane/<its id>, or a checkout nested in one, gets no standing OK
    if d != top or recorded != LANE_BRANCH + lane_id:
        return Place("lane", top, common, lane_id, None, config, shared=False)
    ref = git(top, "symbolic-ref", "-q", "HEAD", ok=(0, 1)).decode("utf-8", "replace").strip()
    branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else None
    return Place("lane", top, common, lane_id, branch, config)


def registered(common, lane_id, top):
    """The branch <common>/lanes/<id>/lane.json records for lane_id at top; None when there is no
    such folder, or the record names another lane or path, or no branch; Unsure when it can't be
    read, or the folder holds none: the lane lost it, and its own checks with it."""
    try:
        text = read_small(os.path.join(common, "lanes", lane_id, "lane.json"))
        rec = json.loads(text) if text is not None else None
    except (OSError, ValueError) as e:
        raise Unsure(f"lane {lane_id}'s record can't be read ({type(e).__name__})") from None
    if rec is None:
        folder = os.path.join(common, "lanes", lane_id)
        if text is None and lane_id[0] not in "._" and os.path.isdir(folder):
            raise Unsure(f"lane {lane_id}'s record is missing ({folder} has no lane.json)")
        return None
    if not isinstance(rec, dict):
        raise Unsure(f"lane {lane_id}'s record isn't a JSON object")
    if rec.get("id") != lane_id:
        return None
    path, branch = rec.get("path"), rec.get("branch")
    if not (isinstance(path, str) and os.path.realpath(path) == top):
        return None
    return branch if isinstance(branch, str) else None


def any_flag(common):
    """A lane id with a private-fix flag in this repo, or None. While one exists every push from
    the repo asks (Hayden's pick, 2026-12-05): following the lane's work by branch name, then
    by commit, kept missing places it lives (a rename, a switch, `lane next`'s own git folder),
    four review rounds running. Listed from the flag dir itself, so a flag whose lane record is
    gone still counts. Unsure when the flags can't be listed."""
    path = private_fix_path(common, "x")
    if not path:
        raise Unsure("the lanes state dir is unknown, so private-fix flags can't be listed")
    try:
        names = sorted(os.listdir(os.path.dirname(path)))
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Unsure(f"the private-fix flags can't be listed ({type(e).__name__})") from None
    # an entry named just ".json" still counts: its empty id would read as no flag
    return next((n[:-len(".json")] or n for n in names if n.endswith(".json")), None)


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


def base_ref(config):
    """The ref of the base a lanes config names (its text, or None): origin/main by default."""
    base = BASE_LINE.search(config or "")
    base = base.group(1) if base else "origin/main"
    return base if base.startswith("refs/") else f"refs/remotes/{base}"


def check_lead(pl, branch, tip):
    try:
        status = git(pl.top, "cat-file", "blob", f"{tip}:STATUS.md", ok=(0, 128))
    except GitFail as e:
        raise Ask(f"its STATUS.md can't be read ({e})") from None
    m = LEAD_LINE.search(status.decode("utf-8", "replace"))
    if not m or m.group(1) != branch:
        raise Ask(f"{branch}'s STATUS.md doesn't name it on a `Lead branch:` line, so it isn't "
                  "the lead branch")
    base = base_ref(pl.config)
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


def github_private(url):
    """What GitHub says of the repo at url: True private, False public, None when it doesn't say
    (another host, no gh, an error, a timeout, a repo this login can't see)."""
    repo = github_repo(url)
    out = repo and gh_api(f"repos/{repo[0]}/{repo[1]}", "--jq", ".private")
    return {b"true": True, b"false": False}.get(out.strip()) if out else None


def gh_api(*args):
    """What `gh api` prints for args; None with no gh, on an error and on a timeout."""
    gh = GH if GH is not None else next((g for g in SYSTEM_GHS if os.path.isfile(g)), None)
    try:
        p = subprocess.run([gh, "api", *args], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=left(GH_WAIT)) if gh else None
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p and p.returncode == 0 else None


def live_tips(url, names):
    """(main, tips): the name GitHub gives the main branch of the repo at url, or None, and the
    commits that it and the first LIVE_MAX of the branches names are at now; a branch it doesn't
    have, or an answer it doesn't give, adds none."""
    repo, key = github_repo(url), (place_of(url), *names[:LIVE_MAX])
    if not repo:
        return None, []
    if key in _SAID:
        return _SAID[key]
    _SAID[key] = None, []
    # owner, name and refs go in as JSON strings, which GraphQL reads alike
    refs = " ".join(f"r{i}:ref(qualifiedName:{json.dumps('refs/heads/' + n)}){{target{{oid}}}}"
                    for i, n in enumerate(names[:LIVE_MAX]))
    out = gh_api("graphql", "-f", f"query=query{{repository(owner:{json.dumps(repo[0])},"
                                  f"name:{json.dumps(repo[1])}){{main:defaultBranchRef"
                                  f"{{name target{{oid}}}} {refs}}}}}")
    try:
        got = json.loads(out)["data"]["repository"]
        tips = [r["target"]["oid"] for r in got.values() if r]
        main = got["main"]["name"] if got["main"] else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return _SAID[key]
    _SAID[key] = main, [o for o in tips if isinstance(o, str)
                        and re.fullmatch(r"[0-9a-f]{40,64}", o)]
    return _SAID[key]


def place_of(url):
    """What tells the repo at url from another: a GitHub one's owner and name, however the URL is
    spelled, else the URL itself."""
    return tuple(x.casefold() for x in github_repo(url) or ()) or url


def said(url):
    """github_private, asked once an event for each repo."""
    key = place_of(url)
    if key not in _SAID:
        _SAID[key] = github_private(url)
    return _SAID[key]


def repo_private(url):
    """Whether GitHub says the repo at url is private; False on anything else."""
    return said(url) is True


# --- the denylist scan ------------------------------------------------------------------------

def scan(pl, branch, tip):
    """A standing push's scan: Deny on a denylist hit in the pushed range; Ask when the range
    can't be read."""
    try:
        found = hits(pl.top, [tip], [f"--remotes={REMOTE}"], [branch])
    except publish_check().Unusable as e:
        raise Deny(f"the private denylists can't be read, so nothing is pushed to a public "
                   f"repo: {e}") from None
    except GitFail as e:
        raise Ask(f"the pushed range can't be read for the denylist scan ({e})") from None
    if found:
        raise Deny("the push would publish text a private denylist holds, to a repo that isn't "
                   "private:\n" + bullets(found))


def bullets(found):
    """found, one line each, cut at SHOWN."""
    return "\n".join(f"- {p}" for p in cut(found))


def cut(found):
    """found, or its first SHOWN and a line counting the rest."""
    more = len(found) - SHOWN
    return found[:SHOWN] + ([f"and {more} more"] if more > 0 else [])


def hits(top, revs, bound, names):
    """What the private denylists match in the commits revs reach and bound doesn't, run in top,
    and in names, the branches and tags pushed: one line each, naming the commit, the field and the entry's place,
    never the word. Your own address (git's user.email) is no hit as a commit's author or
    committer, where every commit of yours shows it; anywhere else it is. GitFail when the range
    can't be read or is over TEXT_MAX, the publish check's Unusable when a list can't."""
    G = publish_check()
    index, entries = G.denylist()
    if not entries:
        return []
    return once(("words", tuple(names), *range_of(top, revs, bound)),
                lambda: read_hits(top, revs, bound, names, G.Verdict(entries, index), entries))


def read_hits(top, revs, bound, names, v, entries):
    """hits' lines, v the publish check's Verdict on entries."""
    G = publish_check()
    found = []

    def look(label, text):
        hit = G.first_hit(text, entries)
        if not hit and "\0" in text:  # UTF-16 under -a: ASCII letters with NULs between
            hit = G.first_hit(text.replace("\0", ""), entries)
        if hit:
            found.append(f"{label}, line {hit[0]}, matches the entry at {v.at(hit[1])}")

    for name in names:
        look("the name of a branch or tag it pushes", name)
    rng = [*revs, "--not", *bound]
    own = config_value(top, "user.email")
    messages = git(top, "log", "--no-show-signature",
                   "--format=%x01%H%n%an <%ae>%n%cn <%ce>%n%B", *rng, "--")
    patches = git(top, "log", "-p", "-U0", "-a", "--no-ext-diff", "--no-textconv", "--no-color",
                  "--cc", "--no-show-signature", "--format=%x01%H", *rng, "--")
    if len(messages) + len(patches) > TEXT_MAX:
        raise GitFail(f"it is over {TEXT_MAX >> 20} MiB, too big to scan")
    for sha, body in records(messages):
        look(f"commit {sha[:12]}'s message or identities" if sha else "the range's log",
             without_own(body, own))
    for sha, body in records(patches):
        kept = "\n".join(line if not line.startswith("-") else ""
                         for line in body.split("\n"))
        look(f"commit {sha[:12]}'s patch" if sha else "the range's log", kept)
    return found


def once(key, read):
    """read()'s answer, kept for the event under key; its GitFail too: one more try might read what
    a cold disk failed, but a range that is too big or too slow would use up BUDGET."""
    if key not in _READ:
        try:
            _READ[key] = read()
        except GitFail as e:
            _READ[key] = e
    if isinstance(_READ[key], GitFail):
        raise _READ[key]
    return _READ[key]


def range_of(top, revs, bound):
    """What tells the commits revs reach in top and bound doesn't from another range: a scan of
    one can take seconds, and several remotes may come to the same."""
    return top, tuple(revs), frozenset(bound)


def without_own(body, own):
    """A messages record with the address own cut from its first two lines, the author and the
    committer."""
    if not own:
        return body
    lines = body.split("\n", 2)
    for i in range(min(2, len(lines))):
        lines[i] = re.sub(re.escape(f"<{own}>") + r"\Z", "", lines[i], flags=re.IGNORECASE)
    return "\n".join(lines)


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


# --- every push: device addresses, and the scan of one that isn't a standing push --------------

class Sent:
    """What a push sends: run in top, the commits revs reach (none for a delete) to remote (a
    name or a URL), under names, as the remote will have them. sure when that is all known; else
    it is a guess, which may warn but never refuses. refs: the rev-list option for what the
    remote's tracking refs hold, [] with none (never fetched, or a URL). A fetch and a push both
    write them, so bound, what the push needn't send, is refs only where the remote pushes to the
    repo it fetches from, or public_refs. What another remote holds never counts: it may be
    private."""

    def __init__(self, top, remote, revs, names, sure):
        self.top, self.remote, self.revs, self.names, self.sure = top, remote, revs, names, sure
        self.refs = refs_of(top, remote)
        self.bound = self.refs if self.refs and len(
            {place_of(u) for u in urls(top, remote)[:1] + urls(top, remote, "--push")}) == 1 else []


def config_value(top, key):
    """The value git reads for key in top, from every scope, or None."""
    return git(top, "config", "--includes", "--get", key, ok=(0, 1), real_config=True) \
        .decode("utf-8", "replace").strip() or None


def head_branch(top):
    """The branch top has checked out, or "" (a detached HEAD)."""
    return git(top, "symbolic-ref", "-q", "--short", "HEAD", ok=(0, 1)) \
        .decode("utf-8", "replace").strip()


def unnamed_remote(top):
    """The remote a push that names none goes to, by git's own order."""
    branch = head_branch(top)
    keys = ["remote.pushDefault"]
    if branch:
        keys = [f"branch.{branch}.pushRemote", *keys, f"branch.{branch}.remote"]
    return next(filter(None, (config_value(top, k) for k in keys)), REMOTE)


def one_push(command, cwd):
    """(dir, options, repositories, refspecs) when command is one git push alone, every word one
    the shell hands on as typed (excluded_guard's unplain_word: a refspec may use git's `~1` and
    `^`), with no option before `push` but one `-C <dir>`; else None."""
    eg = excluded_guard()
    try:
        pieces = list(eg.shell_pieces(command)) if len(command) <= CMD_MAX else []
    except Exception:  # noqa: BLE001 (a lexer refusal or a bug: either way, can't read it)
        return None
    if len(pieces) != 1 or pieces[0][1]:
        return None
    argv = pieces[0][0]
    if command.split() != argv:  # a quote or an escape
        return None
    if argv[:2] == ["git", "push"]:
        top, args = cwd, argv[2:]
    elif argv[:2] == ["git", "-C"] and argv[3:4] == ["push"] and eg.PLAIN_WORD.fullmatch(argv[2]):
        top, args = os.path.join(cwd, os.path.expanduser(argv[2])), argv[4:]
    else:
        return None
    try:
        if eg.unplain_word(["git", "push", *args]) is not None:
            return None
        return top, *eg.git_argv("push", args)
    except eg.Refusal:
        return None


def commit_at(top, name):
    """The commit name leads to in top, as [sha]; [] when there is none."""
    peel = "" if name.startswith(":/") else "^{commit}"  # after `:/`, it is text to look for
    out = git(top, "rev-parse", "--verify", "--quiet", "--end-of-options", name + peel, ok=(0, 1))
    return out.decode().split()


def holds_push(command):
    """Whether command runs a git push as excluded_guard's lexer reads it, or can't be read. Text
    that only names one (`git stash push`, a message, a heredoc) doesn't."""
    try:
        return len(command) > CMD_MAX or the_push(command) is not None
    except Ask:
        return True


def guesses(cwd):
    """A guessed Sent of cwd's HEAD to each remote set there, and to the one git picks by itself;
    [] before the first commit."""
    remotes = git(cwd, "remote").decode("utf-8", "replace").split()
    default = unnamed_remote(cwd)
    if default not in remotes and re.search(r"[:/]", default):  # a URL or a path
        remotes.append(default)
    head = commit_at(cwd, "HEAD")
    names = [b for b in [head_branch(cwd)] if b]
    return [Sent(cwd, r, head, names, False) for r in remotes] if head else []


def check_guess(cwd):
    """check_sent for a push that can't be read: warnings for cwd's HEAD, to each remote set there
    (and the one git picks by itself) that GitHub doesn't call private, less what the remote
    holds and what one GitHub calls public does. The command isn't searched for a remote's name:
    it may name one for another reason (`git fetch upstream && git push`), or hide it in a
    variable. GitHub is asked only once something is found."""
    sends = guesses(cwd)
    try:
        first = next(filter(None, (device_lines(s) + word_lines(s) for s in sends)), []) \
            or next(filter(None, (doubted(s)[0] for s in sends)), [])
    except GitFail as e:  # a whole history may take too long; less what is public, it may not
        first = [f"not scanned: the pushed commits can't be read ({e})"]
    if not first:
        return []
    targets = [s for s in sends if not private(s)]
    out = [option for s in sends if public_refs(s) for option in s.refs]
    found, late = [], False
    try:
        for s in targets:
            s.bound = list(dict.fromkeys(s.bound + out))
            found += recheck(s, device_lines(s) + word_lines(s))
    except GitFail as e:
        found, late = [*found, f"not scanned for every remote ({e})"], True
    if late or left(GIT_WAIT) <= 0:  # out of time: what was found before GitHub was asked stands
        found = first + found
    return list(dict.fromkeys(found))


def unpushed(s):
    """Whether s's remote lacks any commit it sends."""
    return bool(s.revs and git(s.top, "rev-list", "--max-count=1", *s.revs, "--not", *s.bound,
                               "--"))


def sent(top, options, repos, refspecs):
    """The Sent for what one_push read."""
    given = {n for n, _ in options}
    remote = repos[-1] if repos else unnamed_remote(top)  # git takes the positional, last here
    if "delete" in given:
        return Sent(top, remote, [], [], True)
    # What each flag sends: rev-list's option for its commits, and where its refs are. git's
    # mirror leaves out a ref right under refs/ (refs/stash).
    groups = []
    if "mirror" in given:
        groups.append(("--glob=refs/*/*", "refs/*/**"))
    if given & {"all", "branches"}:
        groups.append(("--branches", "refs/heads/"))
    if "tags" in given:
        groups.append(("--tags", "refs/tags/"))
    words = [w.removeprefix("+") for w in refspecs or ([] if groups else ["HEAD"])]
    # `^x` takes the ref x out of what a pattern sends, so with one the rest is a guess
    sure = not any(w.startswith("^") for w in words)
    if ":" in words:  # the branches both sides have
        there = set(refs_under(top, f"refs/remotes/{remote}/"))
        words += [f"refs/heads/{b}" for b in refs_under(top, "refs/heads/") if b in there]
        if not there:  # never fetched, or a URL: any of them
            groups.append(("--branches", "refs/heads/"))
            sure = False
    revs, names = [], []
    for word in words:
        # at the last colon, as git does: `:/fix:x` sends the newest commit whose message has "fix"
        src, colon, dst = word.rpartition(":")
        src, dst = (src, dst) if colon else (word, "")
        # `tag <name>` is refs/tags/<name>, and the bare name finds the tag first; `:x` deletes x
        if word == "tag" or not src or src.startswith("^"):
            continue
        if commit := commit_at(top, src):  # else git refuses the push itself
            revs += commit
            names.append(dst or (head_branch(top) if src in ("HEAD", "@") else src))
    if follows_tags(top, options):
        for reach in (["--merged", r] for r in revs) if not groups else ([],):
            names += refs_under(top, "refs/tags/", *reach, kind="tag")
    for option, refs in groups:
        revs.append(option)
        names += refs_under(top, refs)
    return Sent(top, remote, revs, [n for n in names if n], sure)


def refs_under(top, pattern, *args, kind=None):
    """The names for-each-ref lists for pattern, its fixed part cut off; of one object type when
    kind is given (tag: an annotated one)."""
    out = git(top, "for-each-ref", "--format=%(objecttype) %(refname)", *args, pattern) \
        .decode("utf-8", "replace")
    rows = (line.split(" ", 1) for line in filter(None, out.split("\n")))
    prefix = pattern if pattern.endswith("/") else ""
    return [name.removeprefix(prefix) for is_a, name in rows if kind in (None, is_a)]


def follows_tags(top, options):
    """Whether the push adds the annotated tags on what it sends: the last of --follow-tags and
    --no-follow-tags, else push.followTags. git leaves out those the remote has, which only the
    remote knows, so their names are scanned too."""
    last = [n for n, _ in options if n in ("follow-tags", "no-follow-tags")][-1:]
    if last:
        return last == ["follow-tags"]
    return git(top, "config", "--includes", "--type=bool", "--get", "push.followTags",
               ok=(0, 1), real_config=True).strip() == b"true"


def refs_of(top, remote):
    """The --remotes option for remote's tracking refs; [] when it has none."""
    if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", remote) and git(
            top, "for-each-ref", "--count=1", f"refs/remotes/{remote}/"):
        return [f"--remotes={remote}"]
    return []


def urls(top, remote, *flag):
    """The URLs git fetches from remote in top, or with --push, pushes to."""
    try:
        out = git(top, "remote", "get-url", *flag, "--all", "--end-of-options", remote,
                  real_config=True).decode("utf-8", "replace").split("\n")
    except GitFail as e:
        if e.code is None:  # out of time
            raise
        return [remote]  # no remote of that name: git reads it as the URL
    return [u for u in out if u]


def public_refs(s):
    """Whether all that s.refs holds is public: GitHub calls every repo that a fetch (from the
    first URL alone) or a push wrote it from that."""
    try:
        places = urls(s.top, s.remote)[:1] + urls(s.top, s.remote, "--push")
    except GitFail:
        return False
    return bool(s.refs and places) and all(said(u) is False for u in places)


def private(s):
    """Whether GitHub says every repo s pushes to is private."""
    try:
        return all(map(repo_private, urls(s.top, s.remote, "--push")))
    except GitFail:
        return False


def device_address(address, own=None):
    """Whether address looks like one git made up from a device's hostname: a domain with no
    dot, one under DEVICE_DOMAINS, or one whose first label is this device's own name, unless
    it is own, the address you set (a device may be named like your domain)."""
    _, at, domain = address.rpartition("@")
    domain = domain.strip().rstrip(".").casefold()
    if not at or not domain:
        return False
    host = socket.gethostname().partition(".")[0].casefold()
    return "." not in domain or domain.endswith(DEVICE_DOMAINS) \
        or (domain.partition(".")[0] == host and address.casefold() != (own or "").casefold())


def device_commits(s, bound):
    """[(commit, field)] for each author or committer address that is a device's, in the commits
    s.revs reach and bound doesn't."""
    return once(("devices", *range_of(s.top, s.revs, bound)), lambda: read_devices(s, bound))


def read_devices(s, bound):
    out = git(s.top, "log", "--no-show-signature", "--format=%H%x00%ae%x00%ce", *s.revs, "--not",
              *bound, "--").decode("utf-8", "replace")
    found, own = [], config_value(s.top, "user.email")
    for line in filter(None, out.split("\n")):  # splitlines() would also split inside an address
        sha, *addresses = line.split("\0")
        found += [(sha, field) for field, a in zip(("author", "committer"), addresses)
                  if device_address(a, own)]
    return found


def device_lines(s):
    """A warning line for each device address in the commits s sends. Deny when s was read for
    sure and a commit only this device holds carries one."""
    found = device_commits(s, s.bound)
    if not found:
        return []
    own = {sha for sha, _ in device_commits(s, ["--remotes"])}
    mine = [f"commit {sha[:12]}'s {field}" for sha, field in found if sha in own]
    if mine and s.sure:
        raise Deny("the push would publish a device's name, to a repo that isn't private: "
                   "git made these addresses up from a hostname.\n" + bullets(mine)
                   + "\nSet `git config --global user.email <address>`, then give the "
                   "commits that identity: `git commit --amend --reset-author --no-edit` "
                   "for the last one, or `git rebase --exec 'git commit --amend "
                   "--reset-author --no-edit' <the commit before the first>`. If they are "
                   "someone else's, hand the push to Hayden (a `!` line runs no hook).")
    theirs = [f"commit {sha[:12]}'s {field} (a remote has it, by the refs here)"
              for sha, field in found if sha not in own]
    return cut([f"a device's address: {w}" for w in mine + theirs])


def word_lines(s):
    """A warning line for each private denylist hit in what s sends, or for why it wasn't
    scanned."""
    G = publish_check()
    try:
        return cut(hits(s.top, s.revs, s.bound, s.names)) if G.denylist()[1] else []
    except G.Unusable as e:
        return [f"not scanned: the private denylists can't be read ({e})"]
    except GitFail as e:
        return [f"not scanned: the pushed range can't be read ({e})"]


def check_sent(s, scanned):
    """What to say of s's commits before they go to a repo that isn't private: warnings, or []
    when there is nothing. Deny as device_lines does. scanned: the standing push's scan read the
    range for the denylists already."""
    if not s.revs or not s.names and not unpushed(s):
        return []  # nothing to ask GitHub about

    def clean():
        return not device_commits(s, s.bound) and (scanned or not has_lists())

    def lines():
        return device_lines(s) + ([] if scanned else word_lines(s))

    def narrowed():
        """Whether s.bound now leaves out public commits it didn't before."""
        if s.bound == s.refs or not public_refs(s):
            return False
        s.bound = s.refs
        return True
    try:
        nothing = clean()
    except GitFail:  # a whole history may take too long; less what is public, it may not
        if private(s):
            return []
        if not narrowed():
            raise
        nothing = clean()
    if nothing:
        return recheck(s, [])
    if private(s):
        return []
    found = lines()  # a refusal comes here: no remote holds what it names, so refs can't matter
    return recheck(s, lines() if found and narrowed() else found)


def doubted(s):
    """(lines, sure, past): what the main branches of the remotes s.bound names hold (main_held),
    the commits s sends past that alone, and the lines for these; none where s.bound leaves out no
    more than sure does."""
    sure = [c for o in s.bound for c in main_held(s.top, o.removeprefix("--remotes="))]
    past = commits_past(s, sure) if s.bound else {}
    if not s.bound or len(past) == len(commits_past(s, s.bound)):
        return [], sure, past
    known, s.bound = s.bound, sure
    try:
        return device_lines(s) + word_lines(s), sure, past
    finally:
        s.bound = known


def recheck(s, found):
    """found, the lines for what s sends past s.bound, with those for what s.bound leaves out
    only by the record here of a branch its remote has since deleted or rewritten: a fetch leaves
    the one, and the other until the next. The main branch's record is trusted, the others' only
    once what they alone leave out has a line of its own; then GitHub is asked for those branches
    and for its main one, and no answer keeps the line."""
    seen = found
    try:
        lines, sure, past = doubted(s)
        if lines in ([], found) or private(s):
            return found
        seen = list(dict.fromkeys(found + lines))
        # a branch that reaches any of past reaches one of these, its first commits
        roots = [sha for sha, parents in past.items() if not past.keys() & set(parents)]
        s.bound = sure + [x for o in s.bound
                          for x in holds_now(s.top, o.removeprefix("--remotes="), roots)]
        lines = device_lines(s) + word_lines(s)
    except GitFail as e:
        return found if private(s) else [
            *seen, f"not scanned: what only a branch's record here says the remote holds ({e})"]
    if not lines or lines == found:
        return lines
    if any(line.startswith("not scanned") for line in lines):
        lines = list(dict.fromkeys(seen + lines))  # they may leave out what was found before
    return [*lines, "some of this is on a branch the remote had; GitHub doesn't confirm it still "
                    "does (a `git fetch` may settle it)"]


def commits_past(s, bound):
    """{commit: its parents} for what s sends that bound doesn't reach."""
    out = git(s.top, "rev-list", "--parents", *s.revs, "--not", *bound, "--").decode()
    return {sha: parents for sha, *parents in map(str.split, out.splitlines())}


def main_held(top, remote):
    """[the newest commit that every ref here for remote's main branch holds: its HEAD, main and
    master], or [] with none. A fetch leaves HEAD, and the branch it names, as they were when the
    remote changes its default, so one of them alone may be a branch it dropped."""
    prefix = f"refs/remotes/{remote}/"
    have = refs_under(top, prefix)
    refs = [prefix + b for b in ("HEAD", "main", "master") if b in have]
    return git(top, "merge-base", "--octopus", *refs, ok=(0, 1)).decode().split() if refs else []


def holds_now(top, remote, roots):
    """rev-list's arguments for what remote's main branch, and those its tracking refs say reach
    any of the commits roots, hold now, as GitHub has them, and for the record here of the branch
    it calls the main one; all of remote's refs for a remote elsewhere, which can't be asked."""
    places = {place_of(u): u for u in urls(top, remote)[:1] + urls(top, remote, "--push")}
    if not all(map(github_repo, places.values())):
        return [f"--remotes={remote}"]
    prefix = f"refs/remotes/{remote}/"
    names = refs_under(top, prefix, "--sort=-committerdate",
                       *(a for sha in roots for a in ("--contains", sha)))
    said_of = [live_tips(u, names) for u in places.values()]
    return [prefix + b for b in refs_under(top, prefix) if b == said_of[0][0]] \
        + [c for _, tips in said_of for oid in tips for c in commit_at(top, oid)]


def local_folder(url):
    """Whether a push URL is a folder on this machine, which publishes nothing."""
    return url.startswith(("/", "./", "../", "~", "file://")) or ":" not in url


class EveryHead(frozenset):
    """The heads for bash_words.calls: every command comes back with its name, and what is left to
    `rest` is only text a shell would run. The elements are the names a wrapper's option mustn't
    swallow."""

    def __contains__(self, name):
        return True


# Commands that run a command given in their words or their input, which bash_words doesn't open.
RUNS_TEXT = {"bash", "sh", "zsh", "xargs", "eval", "find", "parallel", "watch", "script"}
LAUNCHES = {"setsid", "flock"}  # they may take the command as one quoted word
# Commands beside bash_words.TEXT_COMMANDS that only read or print a `git push` among their words.
# Any other is taken to run it (`setsid git push`, `flock f git push`).
PRINTS = {"echo", "printf", "ag", "ugrep"}
# git subtree's options that take a value (git-subtree 2.43).
SUBTREE_VALUE = {"-P", "--prefix", "-m", "--message", "-b", "--branch", "--onto", "--annotate"}
EXPANDED = re.compile(r"[$`]|%(?:SUBST|ANSI|ARITH)%")
MOVES = re.compile(r"(?<![\w-])(cd|pushd|popd|GIT_DIR|GIT_WORK_TREE)(?![\w-])"
                   r"|\s(-C|--git-dir|--work-tree)")


def lone_push(command):
    """Whether command is one git push and nothing else, in any spelling (a quote, a comment, a
    redirection): an excluded entry matches it, so it runs outside the sandbox with the login."""
    try:
        pieces = [p for p in excluded_guard().shell_pieces(command) if p[0] or p[1]]
    except Exception:  # noqa: BLE001 (a lexer refusal: excluded_guard refuses it itself)
        return False
    return len(pieces) == 1 and holds_push(command)


def unread_pushes(command, cwd):
    """[(dir or None, words or None)] for each git push in a command one_push can't read, `git
    subtree push` and `git lfs push` included: where it runs, as far as its cds and -C can be
    followed, and the words after `push`, None when they aren't read. Text a shell runs counts where it sits, and nowhere
    known once it names another place; text that only names a push (a message, a script's own
    code) gives none."""
    bw = _load("bash_words")
    out, rest = [], []

    def text(words, here):
        if push_words(words):
            out.append((None if MOVES.search(words) else here, None))
    try:
        calls = bw.calls(command, EveryHead({"git"} | RUNS_TEXT), cwd, rest)
        fed = [h for n, a, _, h in calls if n in bw.SHELLS and bw.reads_stdin(a)]
        for name, args, prefix, here in calls:
            if name in RUNS_TEXT or fed and name in ("echo", "printf"):
                text(" ".join(args), here)
                continue
            if name == "ssh":  # it runs on another machine
                text(" ".join(args), None)
                continue
            if name != "git":
                at = next((i for i, a in enumerate(args) if os.path.basename(a) == "git"), None)
                if name in bw.TEXT_COMMANDS or name in PRINTS:
                    continue
                if at is None:
                    if name in LAUNCHES or any(os.path.basename(a) in bw.SHELLS for a in args):
                        text(" ".join(args), here)
                    continue
                args = args[at + 1:]
            try:
                call = bw.git_call(args, prefix, here)
            except bw.Unreadable:
                if "push" in args:
                    out.append((None, None))
                continue
            if call and call[0] == "submodule" and "foreach" in call[1]:
                text(" ".join(call[1]), None)  # it runs in each submodule's repo
                continue
            words = pushed_words(*call[:2]) if call else None
            if words is not None:
                where = call[2]
                top = where["cwd"] if where["git_dir"] is None else None
                out.append((top if top and os.path.isdir(top) else None, words))
        for words in rest:  # what a shell is fed, or a part that can't be parsed
            for here in fed or [cwd]:
                text(words, here)
    except (ValueError, RecursionError):
        out.append((None, None))
    return out


def pushed_words(sub, args):
    """The words a git call pushes by, or None when it isn't a push."""
    if sub == "push":
        return args
    if sub not in ("subtree", "lfs"):
        return None
    words = [a for i, a in enumerate(args)
             if not a.startswith("-") and (not i or args[i - 1] not in SUBTREE_VALUE)]
    return words[1:] if words[:1] == ["push"] else None


def places(top, words):
    """The remotes and URLs a push with these words may go to: the one they name, or git's own
    choice when they name none. Every remote when they aren't read."""
    try:
        if words is not None:
            return excluded_guard().git_argv("push", words)[1] or [unnamed_remote(top)]
        urls_named = []
    except excluded_guard().Refusal:
        urls_named = [w for w in words if re.search(r"://|^[^:/]+@[^:/]+:", w)]
    remotes = git(top, "remote").decode("utf-8", "replace").split()
    return list(dict.fromkeys([*remotes, unnamed_remote(top), *urls_named]))


def open_places(remote, push_urls):
    """(what to call it, what GitHub says) for each of remote's push_urls that is neither private
    on GitHub nor a folder here."""
    for url in push_urls:
        if not local_folder(url) and not repo_private(url):
            yield ("/".join(github_repo(url) or ()) or f"the remote {remote}",
                   "is public" if said(url) is False else "isn't known to be private")


def goes_public(read, command, cwd, off):
    """What a push with no standing OK would publish, for its prompt, or "" when every place it
    goes to is private on GitHub or a folder here (Hayden's pick, 2026-12-20: an approval in chat
    alone let these run). read is one_push's answer. With None the command can't be read, and
    only one with the sandbox off (off) or one push alone (lone_push) reaches GitHub: the
    repository each push in it names counts, or every remote set where it runs when its words
    aren't read, and a place that can't be followed or a repository the shell expands asks."""
    if read:
        s = sent(*read)
        gone = [w[1:] for w in read[3] if re.match(r":[^/]", w)] or \
            (read[3] if "delete" in {n for n, _ in read[1]} else [])
        if not s.revs and not gone:
            return ""  # a name git will refuse
        pushes = [(s.top, s.remote, s)]
    elif off or lone_push(command):
        pushes = []
        for top, words in unread_pushes(command, cwd):
            if top is None:
                return "the command can't be read, so where it pushes isn't known"
            try:
                found = places(top, words)
            except GitFail as e:
                if no_repo(e):
                    continue  # git fails itself
                raise
            if any(EXPANDED.search(r) for r in found):
                return "the shell expands the repository's name, so where it pushes isn't known"
            pushes += [(top, r, None) for r in found]
    else:
        return ""
    for top, remote, s in pushes:
        for place, state in open_places(remote, urls(top, remote, "--push")):
            if s is None:
                return f"the command can't be read, and {place} {state}"
            if not s.revs:
                return f"it deletes {', '.join(cut(gone))} from {place}, which {state}"
            try:
                n = int(git(s.top, "rev-list", "--count", *s.revs, "--not", *s.bound, "--"))
                count = f"{n} new commit{'' if n == 1 else 's'}"
            except GitFail:  # out of time: the prompt still says where it goes
                count = "commits not counted"
            names = ", ".join(cut(list(dict.fromkeys(s.names)))) or "what it names"
            return f"{names}, {count}, to {place}, which {state}"
    return ""


# --- the lead branch's own commits ------------------------------------------------------------

def lead_branch(top):
    """(name, tip, base) of the lead branch of the repo top is in: the branch the main checkout's
    STATUS.md names (its working tree, as `lane sync` reads it), its commit, and the ref whose
    commits are published already. None with no main checkout, and with no STATUS.md or `Lead
    branch:` line in a repo without lanes; Unnamed when a lanes repo has neither; Unsure when
    there is a line that can't be followed to a commit."""
    common = os.path.realpath(git(top, "rev-parse", "--path-format=absolute", "--git-common-dir")
                              .decode("utf-8", "surrogateescape").strip())
    if os.path.basename(common) != ".git":
        return None  # a bare repo, or a submodule
    try:
        status = read_small(os.path.join(os.path.dirname(common), "STATUS.md"), STATUS_MAX)
    except OSError as e:
        raise Unsure(f"the main checkout's STATUS.md can't be read ({e})") from None
    path = config_path(common)
    if not LEAD_START.search(status or ""):
        if path and os.path.lexists(path):
            missing = "is missing, so it " if status is None else ""
            raise Unnamed(f"the main checkout's STATUS.md {missing}names no lead branch")
        return None
    line = "the main checkout's STATUS.md has a `Lead branch:` line"
    m = LEAD_LINE.search(status)
    name = m and m.group(1)
    if not name or not excluded_guard().branch_name_ok(name):
        raise Unsure(f"{line} that names no branch in backquotes")
    try:
        tip = git(top, "rev-parse", "--verify", "--quiet", "--end-of-options",
                  f"refs/heads/{name}^{{commit}}", ok=(0, 1)).decode().strip()
    except GitFail as e:
        raise Unsure(f"the lead branch {name} can't be read ({e})") from None
    if not tip:
        raise Unsure(f"{line} naming {name}, and there is no such branch here")
    try:
        config = read_small(path) if path else None
    except OSError as e:
        raise Unsure(f"the lanes config can't be read ({e})") from None
    return name, tip, base_ref(config)


def lead_held(s, tip, base):
    """How many of the lead branch's commits past base s's push reaches. What another branch on
    the remote holds isn't left out: that is only on record here."""
    own, sends = (set(git(s.top, "rev-list", *revs, "--not", base, "--").split())
                  for revs in ([tip], s.revs))
    return len(own & sends)


def lead_found(sends):
    """What sends (Sents of one push, all with the same commits) would take of the lead branch's
    unpushed commits: (words, why it is refused or "", [(remote, its push URLs)]), or None. Why is
    None for a note: no lead branch is named, which makes no push ask but goes in its prompt. It
    asks GitHub nothing, so it runs before what may use up BUDGET waiting for it. Refused when the
    push was read for sure, unless it is the lead branch itself under its own name; one that can't
    be compared is a warning."""
    sends = [s for s in sends if s.revs]
    if not sends:
        return None
    s, refused = sends[0], ""
    try:
        lead = lead_branch(s.top)
        if lead is None:
            return None
        name, tip, base = lead
        n = lead_held(s, tip, base)
        if not n:
            return None
        base = base.removeprefix("refs/remotes/")
        what = f"{n} commit{'' if n == 1 else 's'} of the lead branch {name} that {base} " \
            "doesn't have"
        # one commit sent is one ref named; the names after it are the tags it takes along
        itself = s.revs == [tip] and s.names[:1] in ([name], [f"refs/heads/{name}"])
        if s.sure and not itself:
            refused = (
                "A lane copies the lead's STATUS.md in one commit and never merges the lead "
                f"branch. Rebuild the branch without them: start a new one from {base}, "
                "cherry-pick your own commits (`git rev-list --reverse --no-merges <branch> "
                f"--not {name} {base}` lists them), and carry STATUS.md in one commit (the lanes "
                "skill, Lifecycle step 6). `git diff <old head> <new head>` should then show "
                f"nothing but what {base} gained since your last merge of it and, if the lead has "
                f"moved on, {' and '.join(LEAD_DOCS)}.")
    except Unnamed as e:
        what, refused = f"not checked for the lead branch's unpushed commits: {e}", None
    except Unsure as e:
        what = f"not checked for the lead branch's unpushed commits: {e}"
    except GitFail as e:
        what = f"not checked for the lead branch's unpushed commits: git can't compare them ({e})"
    return what, refused, [(x.remote, urls(x.top, x.remote, "--push")) for x in sends]


def lead_lines(found):
    """lead_found's answer as a warning line, [] when the push goes only to private repos and
    folders here. Deny when it is refused."""
    if not found:
        return []
    what, refused, remotes = found
    where = next((p for r, us in remotes for p in open_places(r, us)), None)
    if where is None:
        return []
    if not refused:
        return [what]
    raise Deny(f"the push would send {what}. It goes to {where[0]}, which {where[1]}. {refused}")


def has_lists():
    """Whether there are private denylists to scan for, unreadable ones included."""
    try:
        return bool(publish_check().denylist()[1])
    except publish_check().Unusable:
        return True


# --- the verdict ------------------------------------------------------------------------------

def classify(event):
    """("none" | "pass" | "ask" | "deny", reason) for a hook event: rule's answer, and for any
    push it lets go on, what check_sent finds in its commits."""
    if event.get("tool_name") not in (None, "Bash"):
        return "none", ""
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    cwd = event.get("cwd")
    if not isinstance(command, str) or not push_words(command) \
            or not isinstance(cwd, str) or not os.path.isabs(cwd):
        return "none", ""
    _END[0] = time.monotonic() + BUDGET
    _SAID.clear()
    _READ.clear()
    off, read = inp.get("dangerouslyDisableSandbox") is True, one_push(command, cwd)
    s = lead = failed = None
    # a push that can't be read reaches GitHub only from outside the sandbox (goes_public)
    if os.path.isdir(read[0] if read else cwd) and (read or off or lone_push(command)):
        try:  # before rule, which may use up BUDGET waiting for GitHub
            s = sent(*read) if read else None
            lead = lead_found([s] if s else guesses(cwd))
        except GitFail as e:
            failed = e
    kind, reason = rule(inp, command, cwd)
    if kind == "deny":
        return kind, reason
    if read is None and kind == "none" and not off and not holds_push(command):
        return kind, reason
    if not os.path.isdir(read[0] if read else cwd):
        return kind, reason  # git fails itself
    try:
        if failed:
            raise failed
        warnings = check_sent(s, kind == "pass") if s else check_guess(cwd)
    except Deny as e:
        return "deny", f"{TAG} {e}"
    except GitFail as e:
        if no_repo(e) and read:
            return kind, reason  # git fails itself
        warnings = [] if no_repo(e) else [f"not scanned: the pushed commits can't be read ({e})"]
    try:
        lines = lead_lines(lead)
    except Deny as e:
        return "deny", f"{TAG} {e}"
    if kind == "none":  # after the scan, which needs the time more
        try:
            public = goes_public(read, command, cwd, off)
        except GitFail as e:
            public = f"where this push goes can't be read ({e})"
        if public:
            kind, reason = "ask", f"{TAG} A push can't be taken back once it is public: {public}."
    if lines and (lead[1] is not None or warnings or kind == "ask"):  # a note never asks alone
        warnings = lines + warnings
    if not warnings:
        return kind, reason
    note = "" if read else " (the command can't be read for sure, so this is HEAD's range here)"
    said = f"Warning, for a repo that isn't private{note}:\n" \
        + "\n".join(f"- {w}" for w in warnings)
    return "ask", f"{reason}\n{said}" if reason else f"{TAG} {said}"


def rule(inp, command, cwd):
    """classify's answer from the place, the flags and the standing OKs."""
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
    try:
        flagged = any_flag(pl.common)
    except Unsure as e:
        return "ask", f"{TAG} {STANDING} Why: {e}."
    if flagged:
        return "ask", (f"{TAG} {STANDING} Why: lane {flagged} fixes a private finding (`lane new "
                       "--private-fix`), so every push from this repo asks until `lane done` "
                       "clears its flag.")
    if not pl.shared:
        return "none", ""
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
        else:
            check_lead(pl, branch, tip)
        url = check_config(pl, branch)
        if not repo_private(url):
            scan(pl, branch, tip)
            if pl.kind == "lead":
                raise Ask("the lead branch's push runs with no ok only in a private repo, and "
                          "GitHub doesn't call this one private")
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
