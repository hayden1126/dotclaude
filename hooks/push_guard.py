"""PreToolUse(Bash) guard for the standing push OKs; hooks/push-guard.sh runs it.

In a repo opted in with `lane init --push-ok` (the `push-ok = true` line of its lanes config, in
the state dir no sandboxed command can write), CLAUDE.md lets two pushes run without Hayden's
ok in chat, and this guard checks each:

1. The lead branch, from the main checkout: `git push origin <b>` where <b>'s own STATUS.md has
   the line "Lead branch: `<b>`" and `git diff --name-only <base>...<b>` (the lanes config's
   base, origin/main by default) lists only STATUS.md and PLAN.md, the lead's docs (lane's
   SYNC_CARRY). A stale base can only add paths, so it errs toward the ask.
2. A lane's own branch, from a lane whose id starts `mac-` or `pc-`: `git push origin <b>`
   where <b> is the branch the lane has checked out, and the lane carries no private-fix flag
   (`lane new --private-fix`, in the state dir beside the config; `lane done` clears it).

Both take only `<b>`, `<b>:<b>` or `<b>:refs/heads/<b>` as the one refspec, to `origin` named
once, with no option, as the whole command in plain words (the one form that runs outside the
sandbox), and never main, master, HEAD, a name in the protected-branches list, or the remote's
default branch (excluded_guard's F4 sources, unreadable ones included).

When the push's own remote isn't private on GitHub (asked of `gh api repos/<o>/<n>` at each
push; a non-GitHub URL, any error or a timeout counts as public), the pushed range (`<b> --not
--remotes`) is scanned with gh_publish_check's private denylists: every commit message, every
added line of each commit's patch (file names included; a merge shows its resolution only,
`--remerge-diff`), and the branch name. A hit is refused ("deny"), naming the commit, the
field, its line and the entry's place, never the word; a list that can't be read is refused
too. Removed lines are skipped: they were added in the range (scanned there) or are already
published.

From the main checkout or such a lane, every other `git push` (another branch, a flag, a
second command, a `cd`, `git -C`), and any check that fails or can't run, gets "ask": the
standing OK becomes a permission prompt, never a silent run. A passing push gets no output, so
settings' `Bash(git push origin *)` allow runs it and its asks (`*main*`, `*HEAD*`, `*+*`, a
leading flag) still win. A repo not opted in, a lane without the machine prefix, or a cwd
outside a repo gets no output: CLAUDE.md's prose rule stands there.

Reuse by path, never by sys.path: excluded_guard's zsh lexer, git option table and branch
checks, and gh_publish_check's denylist reader and matcher. Every git call runs a system git
with no GIT_* variable from the hook's env, no system or global config, no transport, no
external diff, textconv, signature check or fsmonitor, and a timeout.

The shim FAILS CLOSED: if this module exits non-zero or prints something that isn't JSON, any
command whose text has the word git followed later by the word push asks.

Accepted limits (accidents, not an adversary, are the target): the range's lower bound is every
remote-tracking ref, which sandboxed git can write, so a planted refs/remotes/x could hide
commits from the scan; the state dir is <passwd home>/.local/state/dotclaude, so a lane CLI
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
SYSTEM_GITS = ("/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git")
SYSTEM_GHS = ("/usr/bin/gh", "/usr/local/bin/gh", "/opt/homebrew/bin/gh")
REMOTE = "origin"
LEAD_DOCS = ("STATUS.md", "PLAN.md")  # lane's SYNC_CARRY
LEAD_LINE = re.compile(r"^Lead branch: `([^`\n]+)`", re.MULTILINE)  # lane's LEAD_LINE_RE
MACHINE_LANE = re.compile(r"(?:mac|pc)-[A-Za-z0-9._-]+")
PUSH_OK = re.compile(r"^push-ok[ \t]*=[ \t]*true[ \t]*$", re.MULTILINE)
BASE_LINE = re.compile(r'^base[ \t]*=[ \t]*"([^"\\\n]+)"[ \t]*$', re.MULTILINE)
PUSH_WORDS = re.compile(r"(?<![\w.-])git(?![\w-]).*(?<![\w-])push(?![\w-])", re.DOTALL)
GIT_WAIT = 5
GH_WAIT = 6
CMD_MAX = 64 << 10
FILE_MAX = 64 << 10
TEXT_MAX = 16 << 20
SHOWN = 6
STANDING = ("The standing push OK covers only a lone `git push origin <branch>` of the lead "
            "branch from the main checkout, or of a mac-/pc- lane's own branch from that lane "
            "(CLAUDE.md, push rule); this push needs Hayden's ok.")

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


class Ask(Exception):
    """The push gets a permission prompt; the message says why."""


class Deny(Exception):
    """The push is refused; the message says why."""


class GitFail(Exception):
    pass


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


def git_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="none",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0",
               GIT_TERMINAL_PROMPT="0", GIT_ATTR_NOSYSTEM="1", LC_ALL="C")
    return env


def git(cwd, *args, ok=(0,)):
    """git's stdout as bytes; GitFail on a failure, a timeout or no system git."""
    exe = next((g for g in SYSTEM_GITS if os.path.isfile(g)), None)
    if not exe:
        raise GitFail("no system git")
    cmd = [exe, "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
           "-c", "log.showSignature=false", "-c", "core.quotePath=false", *args]
    try:
        p = subprocess.run(cmd, cwd=cwd, env=git_env(), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=GIT_WAIT)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitFail(f"git {args[0]}: {type(e).__name__}") from None
    if p.returncode not in ok:
        err = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise GitFail(f"git {args[0]} exited {p.returncode}" + (f": {err[-1]}" if err else ""))
    return p.stdout


class Place:
    """Where a push runs from, when the standing OK can apply there: the main checkout of an
    opted-in repo ("lead"), or a registered mac-/pc- lane of one ("lane")."""

    def __init__(self, kind, top, common, lane_id=None, branch=None, config=""):
        self.kind, self.top, self.common = kind, top, common
        self.lane_id, self.branch, self.config = lane_id, branch, config


def place(cwd):
    """The Place for cwd, or None (not a repo, not opted in, or neither the main checkout nor a
    registered mac-/pc- lane). GitFail when git can't say."""
    out = git(cwd, "rev-parse", "--path-format=absolute", "--show-toplevel",
              "--git-common-dir", ok=(0, 128)).decode("utf-8", "surrogateescape").splitlines()
    if len(out) != 2:
        return None  # not a repo, or a bare one
    top, common = os.path.realpath(out[0]), os.path.realpath(out[1])
    path = config_path(common)
    try:
        config = read_small(path) if path else None
    except OSError:
        return None
    if not config or not PUSH_OK.search(config):
        return None
    if top == os.path.dirname(common):
        return Place("lead", top, common, config=config)
    lane_id = os.path.basename(top)
    if not MACHINE_LANE.fullmatch(lane_id) or not registered(common, lane_id, top):
        return None
    ref = git(top, "symbolic-ref", "-q", "HEAD", ok=(0, 1)).decode("utf-8", "replace").strip()
    branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else None
    return Place("lane", top, common, lane_id, branch, config)


def registered(common, lane_id, top):
    """Whether <common>/lanes/<id>/lane.json registers lane_id at top."""
    try:
        text = read_small(os.path.join(common, "lanes", lane_id, "lane.json"))
        rec = json.loads(text) if text else None
    except (OSError, ValueError):
        return False
    if not isinstance(rec, dict) or rec.get("id") != lane_id:
        return False
    path = rec.get("path")
    return isinstance(path, str) and os.path.realpath(path) == top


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
    except GitFail as e:
        raise Ask(f"its diff from {base} can't be read ({e})") from None
    other = sorted({n for n in names.decode("utf-8", "replace").split("\0") if n}
                   - set(LEAD_DOCS))
    if other:
        shown = ", ".join(other[:SHOWN]) + (f" and {len(other) - SHOWN} more"
                                            if len(other) > SHOWN else "")
        raise Ask(f"the lead branch changes more than {' and '.join(LEAD_DOCS)} since {base}: "
                  f"{shown} (a stale {base} looks like this too: fetch, then retry)")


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
        if hit:
            found.append(f"{label}, line {hit[0]}, matches the entry at {v.at(hit[1])}")

    look("the branch name", branch)
    rng = [tip, "--not", "--remotes"]
    try:
        messages = git(pl.top, "log", "--no-show-signature", "--format=%H%x00%B%x01", *rng)
        patches = git(pl.top, "log", "-p", "-U0", "-a", "--no-ext-diff", "--no-textconv",
                      "--no-color", "--remerge-diff", "--no-show-signature",
                      "--format=%x01%H", *rng)
    except GitFail as e:
        raise Ask(f"the pushed range can't be read for the denylist scan ({e})") from None
    if len(messages) + len(patches) > TEXT_MAX:
        raise Ask(f"the pushed range is over {TEXT_MAX >> 20} MiB, too big to scan")
    for chunk in messages.decode("utf-8", "replace").split("\x01"):
        sha, _, body = chunk.strip("\n").partition("\0")
        if sha:
            look(f"commit {sha[:12]}'s message", body)
    for chunk in patches.decode("utf-8", "replace").split("\x01"):
        sha, _, body = chunk.partition("\n")
        if sha:
            kept = "\n".join(line if not line.startswith("-") else ""
                             for line in body.split("\n"))
            look(f"commit {sha[:12]}'s patch", kept)
    if found:
        more = len(found) - SHOWN
        raise Deny("the push would publish text a private denylist holds, to a repo that isn't "
                   "private:\n" + "\n".join(f"- {p}" for p in found[:SHOWN])
                   + (f"\n- and {more} more" if more > 0 else ""))


# --- the verdict ------------------------------------------------------------------------------

def classify(event):
    """("none" | "pass" | "ask" | "deny", reason) for a hook event."""
    if event.get("tool_name") not in (None, "Bash"):
        return "none", ""
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    cwd = event.get("cwd")
    if not isinstance(command, str) or not PUSH_WORDS.search(command) \
            or not isinstance(cwd, str) or not os.path.isabs(cwd):
        return "none", ""
    try:
        pl = place(cwd)
    except GitFail:
        return "none", ""
    if pl is None:
        return "none", ""
    try:
        if len(command) > CMD_MAX:
            raise Ask("the command is too long to read")
        branch = the_push(command)
        if branch is None:
            return "none", ""
        check_branch(pl.top, branch)
        try:
            tip = git(pl.top, "rev-parse", "--verify", "--quiet", "--end-of-options",
                      f"refs/heads/{branch}^{{commit}}").decode().strip()
        except GitFail:
            raise Ask(f"there is no local branch {branch}") from None
        if pl.kind == "lane":
            if branch != pl.branch:
                raise Ask(f"lane {pl.lane_id} has "
                          + (f"{pl.branch} checked out" if pl.branch else "no branch checked out")
                          + f", not {branch}")
            if private_flagged(pl.common, pl.lane_id):
                raise Ask(f"lane {pl.lane_id} fixes a private finding (`lane new "
                          "--private-fix`), so each of its pushes asks")
        else:
            check_lead(pl, branch, tip)
        try:
            url = git(pl.top, "remote", "get-url", "--push", REMOTE).decode(
                "utf-8", "replace").strip()
        except GitFail as e:
            raise Ask(f"{REMOTE}'s URL can't be read ({e})") from None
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
