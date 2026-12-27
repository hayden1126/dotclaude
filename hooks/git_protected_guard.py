"""PreToolUse(Bash) guard for sandboxed git that would rewrite read-only paths; hooks/git-protected-guard.sh runs it.

The sandbox keeps some paths read-only (`.claude`, `.mcp.json`, `.gitmodules`, `.vscode` and
the other names below, at the project root; every denyWrite path; every `Edit(...)` deny dir).
A sandboxed git command that moves HEAD or rewrites the tree over one of them half-applies: it
writes every other path, fails on those, and leaves the repo mid-operation. A sandboxed `git
rebase origin/main` wrote main's files over a lane's work and died with "could not detach
HEAD" (twice, each recovery took the user's OKs); a sandboxed switch "succeeds" but leaves the
protected files at their old blobs, so the next commit silently reverts them. So, for a Bash
call that runs sandboxed, each git call below is refused when a path it would write is
protected, naming the paths; the remedy is a rerun with the sandbox off after the user's OK
(or the user's own terminal, where settings keep the flag from taking effect).

Which paths each form writes, worked out ahead from git's objects (Repo):

  - switch/checkout <rev>, switch -c/-C, checkout -b/-B with a start point, switch --orphan,
    reset --hard/--merge/--keep [<rev>]: what differs between HEAD and the target. A new
    branch (switch -c/-C, checkout -b/-B/--orphan) with no start point writes nothing. A reset
    also writes back every path where the index differs from HEAD, and --hard every protected
    file the worktree changed; a switch or checkout with -f, --force or --discard-changes is a
    hard reset to its target and adds the same (a switch -c, -C or --detach with no start point
    stays on HEAD's commit and touches nothing; a forced switch --orphan empties the tree and
    adds them). A name that isn't a rev but one remote's branch of that name is the target
    (git's --guess), and for checkout every remote's branch of that name counts, since
    checkout.defaultRemote may pick one; for checkout, any other name is a pathspec restored from the index, which
    writes no protected path git didn't already have there.
  - merge <rev>...: what each rev changed since its merge base with HEAD (its whole tree when
    there is none); no rev is @{upstream}. With an autostash, also what a hard reset writes
    back, unless every rev is already merged: git stashes and resets the tree first. It
    autostashes on the last --autostash or --no-autostash of the current branch's
    branch.<name>.mergeOptions (which git reads ahead of the command line, split as git splits
    it; options it can't split count as one) and the command line, else the repo's
    merge.autoStash.
  - rebase [--onto X] [<upstream> [<branch>]], --root, --keep-base: HEAD to the new base, the
    branch's own tip, and every path a replayed commit (upstream..branch, merges dropped)
    touches. An up-to-date rebase (git's fast-forward check: plain options, upstream an
    ancestor of HEAD, onto that upstream) writes nothing more. Every rebase also counts what a
    hard reset writes back: an autostash stashes and resets the tree first, even before an
    up-to-date rebase, and without one git refuses a dirty tree before writing anything.
  - cherry-pick/revert <revs>: each commit's own paths against its mainline parent (-m, else
    the first), ranges walked as git walks them (rev-list --no-walk).
  - am <files>: the paths in each patch's `diff --git`, ---/+++, rename and copy lines (-p and
    --directory applied); a Maildir's files; a patch on stdin can't be read, so it refuses.
  - stash apply/pop/branch [<stash>]: the stash's worktree, index and untracked paths (branch
    also HEAD to the stash's base). stash, stash push [<pathspec>] and stash save: the paths
    where the index differs from HEAD and the protected files the worktree changed.
  - restore with --source (or -S -W, whose source is HEAD) and checkout <tree-ish> -- <paths>:
    the index paths matching the pathspecs that differ from the source.
  - --continue/--skip of rebase, am, cherry-pick and revert: what the remaining steps write
    (rebase-merge/git-rebase-todo, sequencer/todo, rebase-apply's patches); a --skip first
    drops the step it stopped on, so it adds every staged and unmerged path (and a rebase's,
    a hard reset, the protected files the worktree changed); --abort of those
    and of merge: HEAD to the head the operation started from (an am whose ORIG_HEAD won't
    resolve: to the empty tree, so every path in HEAD), and every path where the index differs
    from HEAD (an abort is a reset --merge, a rebase's a hard reset that adds the protected
    files the worktree changed; a --quit resets nothing). A rebase-merges todo (reset, merge)
    refuses. A rebase's --continue, --skip and --abort and a merge's --continue and --abort
    also apply the autostash the operation made (rebase-merge/autostash,
    rebase-apply/autostash, the pseudo-ref MERGE_AUTOSTASH), so its paths count as a stash
    apply's; one that won't resolve refuses, and a --quit saves it in the stash list.
  - bisect start <bad> <good>..., good, bad, new, old, skip, next and the custom terms: HEAD
    to any commit git could check out next, which isn't known before git computes it: HEAD to
    bad, HEAD to each merge base git tests first, and every path a commit in bad ^goods
    changes against any parent (the ends read from refs/bisect/ and BISECT_TERMS, the step's
    own revs applied). One end missing, or a --no-checkout bisect (BISECT_HEAD), writes
    nothing. A restart, and reset with no commit, go back to BISECT_START. run and replay
    check out commit after commit, so they refuse; log, visualize, view and terms pass.
  - pull: always refused while sandboxed; the remedy is a bare `git pull`, which
    excludedCommands runs outside. What it merges isn't known before its fetch.

A lone `-` names @{-1}, the branch checked out before, where git reads it so (switch,
checkout, merge, rebase, cherry-pick).

A target that won't resolve, a git error, a word holding an expansion ($X, $(...)), a cwd a cd
lost, or a command that won't parse while it names a guarded subcommand refuses (fail closed).
So does a file the guard reads itself (read_regular) that isn't a regular file: it is opened
without blocking and checked after the open, and a state file in the git dir, which a
sandboxed session can write, must also be no symlink and at most STATE_MAX bytes. The
pseudo-refs ORIG_HEAD (am --abort), BISECT_HEAD and MERGE_AUTOSTASH are refs, read through
git as git reads them, never as files: a reftable repo (git 2.45+) keeps them in its ref store.

Who runs sandboxed: everything but a call with `dangerouslyDisableSandbox: true` and a line
that is one plain call matching a sandbox.excludedCommands pattern whole (Claude Code 2.1.333
runs any other line sandboxed: an operator, a substitution, a redirect or a quote keeps it in;
probed in lanes guard-gaps and gh-asks). The flag counts only when no settings scope sets
sandbox.allowUnsandboxedCommands false (Claude Code then ignores it) and every settings file
reads; otherwise a flagged call is judged, and a refusal sends it to the user's terminal.
Settings are read with excluded_guard.load_settings, every scope: a project's denyWrite and
Edit deny rules bind its sandbox too.

Protected (Protected): a path whose real dir (a symlink at the leaf stays itself, since git
replaces the link) sits under a denyWrite entry with no glob character, an Edit deny dir, a
built-in name at the project dir (CLAUDE_PROJECT_DIR) or the event's cwd, or `.claude` at a
parent of the project dir. The built-in names are policy.toml's [protect] root_write_denied less
root_write_allowed (`.claude/worktrees`), read by this file's real path as gh_publish_check.py
reads it: one list with the subagent policy, which applies it to agents' Write and Edit, and
the drift test checks it against the sandbox's read-only mounts. A missing or unreadable
policy.toml, or a python without tomllib, refuses every guarded call. On macOS `.vscode` at any
depth counts too, as Claude Code's own text says. A probe on macOS 27.0 with Claude Code 2.1.339
(2026-12-07) found every other name on the list denied at the session's cwd. Two were writable:
`.git/info` (in the common git dir, where `hooks` and `config` were denied; this guard judges
only worktree paths, so git-dir names cost nothing) and a new file directly in `.claude`. A
`.vscode` or `.idea` below the root was writable too. So on that version the guard refuses some
calls that would work, for `.claude` and through the depth rule, and misses none the probe found
denied.

git runs hardened, since the repo's config may be one a sandboxed session wrote: a system git,
no GIT_* variable from the hook's env, no global or system config, no transport (GIT_ALLOW_PROTOCOL
none, no lazy fetch), --no-optional-locks, core.fsmonitor and core.untrackedCache off, and only
object, index and config reads (rev-parse, rev-list, merge-base, diff-tree, diff-index
--cached, ls-tree, ls-files -s -t, for-each-ref, config --get) with --no-ext-diff --no-textconv:
git never reads the worktree, so no filter, driver or hook runs. A worktree file under a
protected root (listed by literal pathspecs, so a large repo costs what its protected files
do) is hashed by this module (Repo.worktree_vs_index), compared as git compares it under the
repo's core.fileMode and core.symlinks (a sparse checkout's skip-worktree entry is unchanged).
The whole check has a BUDGET; running out refuses.

Accepted limits (accidents, not an adversary, are the target): a git command run through
xargs, eval, an alias, a function or a script file, or a `bash -c` script with an expansion,
isn't seen (bash_words.calls); one call's paths are worked out from the repo as it is before
the command, so an earlier call in the same line (`git fetch && git rebase`) isn't modeled;
rebase -i todo edits; a worktree change that isn't staged is seen only by what resets the
worktree (a stash push, a reset --hard, a forced switch or checkout, a rebase --skip or
--abort), so checkout <tree> -- <paths> and restore can rewrite one unseen; an untracked file
is never seen, so a stash -u or -a that deletes a protected one, or a checkout that writes over
one, isn't refused; a merge.autoStash or branch.<name>.mergeOptions set in global or system
config, by `git -c` or by a GIT_CONFIG_* variable isn't seen, since the guard's git reads the repo's config only (a rebase
doesn't depend on it: its dirty paths always count); other tree writers (apply, read-tree -u,
checkout-index) aren't judged.

Denies are logged to $XDG_STATE_HOME/dotclaude/git-protected-guard.log. judge(event) returns the
reason or None, for in-process callers. tests/setup/test_git_protected_guard.py holds the cases.
"""
import errno
import glob
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import time

try:
    import tomllib
except ImportError:  # python3 < 3.11: policy.toml can't be read, so a guarded call refuses
    tomllib = None

HERE = os.path.dirname(os.path.realpath(__file__))
# The repo's policy.toml, by this file's real path; tests patch it. $DELEGATION_POLICY is not
# honoured: a project's settings can set it for a hook, and it would drop the root list.
POLICY = os.path.join(os.path.dirname(HERE), "skills", "delegation", "policy.toml")
TAG = "[git-protected]"
BUDGET = 3.0  # seconds; the settings entry kills the shim at 4
CMD_MAX = 64 << 10  # practices_check.py's CMD_MAX
PATCH_MAX = 16 << 20  # one am patch file
STATE_MAX = 64 << 10  # one file of an operation's state in the git dir
SHOWN = 10  # protected paths named in one refusal
SYSTEM_GITS = ("/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git")
GUARDED = {"switch", "checkout", "reset", "merge", "rebase", "cherry-pick", "revert", "am",
           "stash", "restore", "pull", "bisect"}
# The text names git and a guarded subcommand: a command that won't parse is refused only then.
NAMES_GUARDED = re.compile(r"(?<![\w.-])git(?![\w-]).*?(?<![\w-])(" + "|".join(
    sorted(GUARDED, key=len, reverse=True)) + r")(?![\w-])", re.S)
HEX = re.compile(r"[0-9a-f]{7,64}")
TODO_WRITES = {"p", "pick", "r", "reword", "e", "edit", "s", "squash", "f", "fixup", "revert"}
BISECT_QUIET = {"log", "visualize", "view", "terms", "help"}
TODO_QUIET = {"d", "drop", "x", "exec", "b", "break", "l", "label", "u", "update-ref",
              "noop"}

# Each guarded subcommand's options, as `git <sub> -h` lists them (git 2.43): `-x,name` a short
# letter and its long name, `=` a value taken glued or as the next word, `=?` one taken only glued
# (`--track=direct`, `-S<key>`), a bare `-x=` a short-only option. git takes any unique prefix
# of a long name and `--no-<name>`. An option not listed reads as a flag.
OPTION_SPEC = {
    "switch": """-c,create= -C,force-create= -d,detach --guess --discard-changes -f,force
        -m,merge --conflict= --orphan= -t,track=? --ignore-other-worktrees -q,quiet --progress
        --recurse-submodules=?""",
    "checkout": """-b= -B= -l -d,detach -t,track=? --orphan= --guess --overlay -f,force
        -m,merge --conflict= -p,patch --ours --theirs --ignore-skip-worktree-bits
        --ignore-other-worktrees -q,quiet --progress --recurse-submodules=?
        --pathspec-from-file= --pathspec-file-nul""",
    "reset": """-q,quiet --soft --mixed --hard --merge --keep -N,intent-to-add -p,patch
        --refresh --recurse-submodules=? --pathspec-from-file= --pathspec-file-nul""",
    "merge": """-n --stat --summary --log=? --squash --commit -e,edit --cleanup= --ff --ff-only
        --rerere-autoupdate --verify-signatures -s,strategy= -X,strategy-option= -m,message=
        -F,file= --into-name= -v,verbose -q,quiet --abort --quit --continue
        --allow-unrelated-histories --progress -S,gpg-sign=? --autostash --overwrite-ignore
        --signoff --verify""",
    "rebase": """--onto= --keep-base --no-verify --verify -q,quiet -v,verbose --stat -n
        --signoff --committer-date-is-author-date --reset-author-date -C= --ignore-whitespace
        --whitespace= -f,force-rebase --ff --continue --skip --abort --quit --edit-todo
        --show-current-patch --apply -m,merge -i,interactive --rerere-autoupdate --empty=
        --autosquash --update-refs -S,gpg-sign=? --autostash -x,exec= -r,rebase-merges=?
        --fork-point -s,strategy= -X,strategy-option= --root --reschedule-failed-exec
        --reapply-cherry-picks""",
    "cherry-pick": """--quit --continue --abort --skip --cleanup= -n,no-commit -e,edit
        -s,signoff -m,mainline= --rerere-autoupdate --strategy= -X,strategy-option=
        -S,gpg-sign=? -x --ff --allow-empty --allow-empty-message --keep-redundant-commits""",
    "revert": """--quit --continue --abort --skip --cleanup= -n,no-commit -e,edit -s,signoff
        -m,mainline= --rerere-autoupdate --strategy= -X,strategy-option= -S,gpg-sign=?
        --reference""",
    "am": """-i,interactive --3way -q,quiet -s,signoff --utf8 -k,keep --keep-non-patch
        -m,message-id --keep-cr --scissors --quoted-cr= --empty= --whitespace=
        --ignore-space-change --ignore-whitespace --directory= --exclude= --include= -C= -p=
        --patch-format= --reject --resolvemsg= -r,resolved --continue --skip --abort --quit
        --show-current-patch=? --allow-empty --committer-date-is-author-date --ignore-date
        --rerere-autoupdate -S,gpg-sign=?""",
    "stash": """--index -q,quiet -p,patch -S,staged -k,keep-index -u,include-untracked -a,all
        -m,message= --pathspec-from-file= --pathspec-file-nul""",
    "restore": """-s,source= -S,staged -W,worktree --ignore-unmerged --overlay -q,quiet
        --recurse-submodules=? --progress -m,merge --conflict= --ours --theirs -p,patch
        -U,unified= --inter-hunk-context= --ignore-skip-worktree-bits --pathspec-from-file=
        --pathspec-file-nul""",
    "pull": "",
    "bisect": """--term-new= --term-bad= --term-old= --term-good= --no-checkout --first-parent""",
}


def option_table(spec):
    """({long name: "flag" | "value" | "glued"}, {short letter: long name or "-x"})."""
    long, short = {}, {}
    for token in spec.split():
        letter, name, value = re.fullmatch(r"(?:-(\w)(?:,|(?==|$)))?(?:--)?([a-z0-9-]*)(=\??)?",
                                           token).groups()
        kind = {"=": "value", "=?": "glued", None: "flag"}[value]
        name = name or f"-{letter}"
        long[name] = kind
        if letter:
            short[letter] = name
    return long, short


OPTIONS = {sub: option_table(spec) for sub, spec in OPTION_SPEC.items()}


class Refuse(Exception):
    """A guarded call the guard refuses; the message is the reason."""


class Budget(Exception):
    """The check ran out of time."""


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "git-protected-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


_LOADED = {}


def load(name):
    """hooks/<name>.py beside this file, loaded by its path and compiled from its source, as
    delete_guard.py loads bash_words: python3 -I keeps the hooks dir off sys.path, and no .pyc is
    read."""
    if name not in _LOADED:
        path = os.path.join(HERE, name + ".py")
        with open(path, encoding="utf-8") as f:
            source = f.read()
        mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, path))
        exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
        _LOADED[name] = mod
    return _LOADED[name]


# --- Reading git's arguments ------------------------------------------------------------------

def parse_args(sub, args):
    """(options as [(long name, value or None)], positionals, pathspecs after `--` or None) as
    git's parse-options reads them with OPTION_SPEC: short clusters (`-fq`, `-bnew`), a value
    glued or as the next word, `--name=v`, unique long prefixes and `--no-` forms. Raises
    Refuse on an option that takes a value with none left."""
    long, short = OPTIONS[sub]
    opts, pos, paths = [], [], None
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            paths = args[i:]
            break
        if a == "--end-of-options":
            pos += args[i:]
            break
        if a.startswith("--"):
            name, eq, value = a[2:].partition("=")
            full, negated = long_name(long, name)
            if full is None:
                opts.append((name, value if eq else None))
                continue
            kind = "flag" if negated else long[full]
            if kind == "value" and not eq:
                if i >= len(args):
                    raise Refuse(f"`--{name}` takes a value and has none")
                value, eq = args[i], "="
                i += 1
            opts.append(("no-" + full if negated else full, value if eq else None))
            continue
        if a.startswith("-") and len(a) > 1:
            k = 1
            while k < len(a):
                letter = a[k]
                name = short.get(letter, f"-{letter}")
                kind = long.get(name, "flag")
                k += 1
                if kind == "flag":
                    opts.append((name, None))
                    continue
                value = a[k:]
                if not value and kind == "value":
                    if i >= len(args):
                        raise Refuse(f"`-{letter}` takes a value and has none")
                    value = args[i]
                    i += 1
                opts.append((name, value or None))
                break
            continue
        pos.append(a)
    return opts, pos, paths


def long_name(long, name):
    """(the long option `--name` means, whether it is the `no-` form) as git reads it: exact,
    `no-<name>`, or a unique prefix. (None, False) for one not in the table."""
    if name in long:
        return name, False
    if name.startswith("no-") and name[3:] in long:
        return name[3:], True
    found = [n for n in long if not n.startswith("-") and n.startswith(name)]
    return (found[0], False) if len(found) == 1 else (None, False)


def has(opts, *names):
    return any(n in names for n, _ in opts)


def value(opts, *names):
    """The last value given for any of names, or None."""
    found = None
    for n, v in opts:
        if n in names:
            found = v
    return found


# --- Hardened git -----------------------------------------------------------------------------

def git_env():
    """No GIT_* variable from the hook's own env (a GIT_DIR there names another repo), no system
    or global config, no transport (a partial clone's lazy fetch would run one), no locks."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="none",
               GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0",
               GIT_ATTR_NOSYSTEM="1")
    return env


class Repo:
    """The repository one git call runs in, read through objects and the index only (and the
    protected worktree files, hashed here)."""

    def __init__(self, protected, deadline, cwd, git_dir=None, work_tree=None):
        self.git = next((g for g in SYSTEM_GITS if os.path.isfile(g)), None)
        if not self.git:
            raise Refuse("no system git to read the repository with")
        self.protected, self.deadline, self.cwd, self.env = protected, deadline, cwd, git_env()
        self.base = [self.git, "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false",
                     "-c", "core.untrackedCache=false"]
        if git_dir:
            self.base.append(f"--git-dir={git_dir}")
        if work_tree:
            self.base.append(f"--work-tree={work_tree}")
        out = self.run("rev-parse", "--absolute-git-dir", "--show-toplevel").split("\n")
        if len(out) < 2 or not out[1]:
            raise Refuse(f"{cwd} is not in a repository with a working tree")
        self.git_dir, self.top = out[0], out[1]

    def run(self, sub, *args, stdin=None, ok=(0,)):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Budget(f"git {sub}")
        try:
            p = subprocess.run([*self.base, sub, *args], cwd=self.cwd, env=self.env,
                               input=stdin, capture_output=True, timeout=left)
        except subprocess.TimeoutExpired as e:
            raise Budget(f"git {sub}") from e
        except OSError as e:
            raise Refuse(f"git {sub} couldn't run ({type(e).__name__})") from e
        if p.returncode not in ok:
            err = p.stderr.decode("utf-8", "replace").strip().splitlines()
            raise Refuse(f"git {sub} failed ({err[-1] if err else f'exit {p.returncode}'})")
        return p.stdout.decode("utf-8", "surrogateescape").rstrip("\n")

    def rev(self, name, peel="commit"):
        """The object name resolves to, peeled, or None."""
        if name.startswith("-"):
            return None
        return self.run("rev-parse", "--verify", "--quiet", "--end-of-options",
                        f"{name}^{{{peel}}}", ok=(0, 1)) or None

    def pseudo_ref(self, name):
        """Whether the pseudo-ref `name` (BISECT_HEAD) exists by that exact name, as git's own
        check reads it: through the ref store, not as a file in the git dir (a reftable repo,
        git 2.45+, has none), and not refs/<name> or another ref the name would expand to."""
        return self.run("rev-parse", "--verify", "--quiet", "--symbolic-full-name",
                        "--end-of-options", name, ok=(0, 1)) == name

    def need(self, name, peel="commit"):
        sha = self.rev(name, peel)
        if not sha:
            raise Refuse(f"`{name}` doesn't resolve to a {peel}, so what git would write can't "
                         "be told")
        return sha

    def guess(self, name):
        """The commit of the one remote branch named `name` (git's --guess), or None."""
        if not re.fullmatch(r"[A-Za-z0-9_./-]+", name):
            return None
        tips = self.run("for-each-ref", "--format=%(objectname)",
                        f"refs/remotes/*/{name}").split()
        return tips[0] if len(tips) == 1 else None

    def remote_tips(self, name):
        """The commits of every remote's branch named `name`, whatever characters it holds: with
        several, checkout.defaultRemote may pick one."""
        if re.search(r"[*?\[\\]", name):  # no ref name holds one, and the pattern would read it
            return []
        return self.run("for-each-ref", "--format=%(objectname)", f"refs/remotes/*/{name}").split()

    @staticmethod
    def names(out):
        return {p for p in out.split("\0") if p}

    def between(self, a, b):
        """Paths that differ between two commits."""
        if a == b:
            return set()
        return self.names(self.run("diff-tree", "-r", "-z", "--name-only", "--no-renames",
                                   "--no-ext-diff", "--no-textconv", a, b))

    def tree(self, rev):
        return self.names(self.run("ls-tree", "-r", "-z", "--name-only", "--full-tree", rev))

    def commit_paths(self, pairs):
        """Paths each (commit, parent or None) changes against that parent (a root commit: its
        whole tree)."""
        if not pairs:
            return set()
        lines = "".join(f"{c} {p}\n" if p else f"{c}\n" for c, p in pairs)
        return self.names(self.run("diff-tree", "--stdin", "-r", "-z", "--name-only",
                                   "--no-renames", "--no-ext-diff", "--no-textconv", "--root",
                                   "--no-commit-id", stdin=lines.encode()))

    def commits(self, revs, walk=True, merges=True, mainline=1):
        """(commit, mainline parent or None) for what rev-list lists for revs."""
        args = ["rev-list", "--parents"] + ([] if walk else ["--no-walk"]) \
            + ([] if merges else ["--no-merges"])
        out = []
        for line in self.run(*args, "--end-of-options", *revs).splitlines():
            ids = line.split()
            parents = ids[1:]
            out.append((ids[0], parents[mainline - 1] if len(parents) >= mainline else
                        (parents[0] if parents else None)))
        return out

    def merge_bases(self, a, b):
        return self.run("merge-base", "--all", a, b, ok=(0, 1)).split()

    def ancestor(self, a, b):
        """Whether commit a is an ancestor of b (or b itself)."""
        return self.merge_bases(a, b) == [a]

    def index_vs(self, tree, pathspecs):
        """Index paths matching pathspecs (all with none) that differ from tree."""
        return self.names(self.run("diff-index", "--cached", "-r", "-z", "--name-only",
                                   "--no-renames", "--no-ext-diff", "--no-textconv", tree, "--",
                                   *pathspecs))

    def covers(self, rel):
        """Whether the sandbox keeps the repo path `rel` read-only."""
        return self.protected.covers(os.path.join(self.top, rel), rel)

    def worktree_vs_index(self, pathspecs):
        """Protected index paths matching pathspecs (the whole tree with none) whose worktree
        file isn't the index's blob and mode. The file is hashed here, unfiltered, rather than
        by git, which would run the repo's clean filter: one a filter or eol conversion would
        normalise counts as changed. A submodule is its own repo, and a sparse checkout's
        skip-worktree entry is unchanged. Only the protected roots are listed, so a large repo
        costs what its protected files do."""
        roots = self.protected.pathspecs(self.top)
        if not roots:
            return set()
        algo = self.run("rev-parse", "--show-object-format")
        filemode, symlinks = self.config_bool("core.fileMode"), self.config_bool("core.symlinks")
        # git has no pathspec intersection: the caller's pathspecs are listed on their own.
        wanted = self.names(self.run("ls-files", "-z", "--full-name", "--", *pathspecs)) \
            if pathspecs else None
        out = set()
        # -t tags a skip-worktree entry (a sparse checkout's) S: it isn't in the worktree, and
        # git counts it unchanged.
        for entry in self.run("ls-files", "-s", "-t", "-z", "--full-name", "--",
                              *roots).split("\0"):
            if time.monotonic() > self.deadline:
                raise Budget("hashing the worktree")
            if not entry:
                continue
            meta, rel = entry.split("\t", 1)
            tag, mode, sha, stage = meta.split()
            if tag == "S" or mode == "160000" or (wanted is not None and rel not in wanted) or \
                    not self.covers(rel):
                continue
            if stage != "0" or self.blob(os.path.join(self.top, rel), algo, mode, filemode,
                                         symlinks) != (mode, sha):
                out.add(rel)
        return out

    def config_bool(self, key, default=True):
        """A boolean setting as the repo's config sets it, or default when unset (true, as git's
        core.fileMode and core.symlinks default)."""
        found = self.run("config", "--bool", "--get", key, ok=(0, 1))
        return found == "true" if found else default

    def blob(self, path, algo, index_mode, filemode, symlinks):
        """(git mode, blob id) of a worktree file as git compares it with an index entry of
        index_mode, or None for one git can't hold as a blob. With core.fileMode false the exec
        bit is ignored; with core.symlinks false a plain file stands for a symlink entry. The
        file is opened, never through a symlink and without blocking, then checked (fstat) to
        be a regular file, and hashed in chunks against the deadline."""
        h = hashlib.new(algo)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as e:
            if e.errno != errno.ELOOP:
                return None  # missing or unreadable: git would write it back
            try:  # a symlink: git holds its target
                target = os.fsencode(os.readlink(path))
            except OSError:
                return None
            h.update(b"blob %d\0" % len(target) + target)
            return "120000", h.hexdigest()
        with open(fd, "rb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):  # a FIFO or device: git can't hold it either
                return None
            if index_mode == "120000" and not symlinks:
                mode = index_mode
            elif not filemode and index_mode in ("100644", "100755"):
                mode = index_mode
            else:
                mode = "100755" if st.st_mode & 0o100 else "100644"
            h.update(b"blob %d\0" % st.st_size)
            seen = 0
            while chunk := f.read(1 << 20):
                if time.monotonic() > self.deadline:
                    raise Budget("hashing the worktree")
                seen += len(chunk)
                h.update(chunk)
        if seen != st.st_size:
            return None  # it changed while read: count it as changed
        return mode, h.hexdigest()

    def state(self, *parts):
        """A file of the repo's operation state (rebase-merge/orig-head), or None. A sandboxed
        session can write the git dir, so it must be a regular file (not a symlink) of at most
        STATE_MAX bytes."""
        return read_regular(os.path.join(self.git_dir, *parts), STATE_MAX, "/".join(parts))


def read_regular(path, cap, what, follow=False):
    """The text of the regular file at path, of at most cap bytes, or None when it is missing.
    It is opened without blocking (a FIFO would block) and, unless follow, never through a
    symlink at the leaf; anything else refuses."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | (0 if follow else os.O_NOFOLLOW))
    except FileNotFoundError:
        return None
    except OSError as e:
        if e.errno == errno.ELOOP and not follow:
            raise Refuse(f"{what} is a symlink") from e
        raise Refuse(f"can't read {what} ({type(e).__name__})") from e
    with open(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refuse(f"{what} isn't a regular file")
        data = f.read(cap + 1)
    if len(data) > cap:
        raise Refuse(f"{what} is over {cap >> 10} KiB, too big to read in time")
    return data.decode("utf-8", "surrogateescape")


# --- What each form writes --------------------------------------------------------------------

def head(repo):
    return repo.need("HEAD")


def previous(name):
    """A lone `-` as switch, checkout, merge, rebase and cherry-pick read it: the branch
    checked out before."""
    return "@{-1}" if name == "-" else name


def staged(repo):
    """Paths where the index differs from HEAD, unmerged ones included: a reset --hard, --merge
    or --keep (and so every --abort and --skip) writes them back to its target whatever that
    is."""
    return repo.index_vs(head(repo), [])


def dirty(repo):
    """What a hard reset writes back whatever its target: the staged paths and the protected
    files the worktree changed."""
    return staged(repo) | repo.worktree_vs_index([])


def forced(repo, opts, out, *names):
    """out, plus what a hard reset writes back when one of names (-f and the like) is given: a
    forced switch or checkout throws away local changes."""
    return out | dirty(repo) if has(opts, *names) else out


def switch_paths(repo, opts, pos, paths):
    if paths is not None:
        pos = pos + paths  # switch takes no pathspec: `--` only ends the options
    force = ("force", "discard-changes")
    new = value(opts, "create", "force-create")
    orphan = value(opts, "orphan")
    if orphan is not None:
        return forced(repo, opts, repo.tree(head(repo)), *force)  # --orphan empties the tree
    start = pos[0] if pos else None
    if new is not None or has(opts, "detach"):
        # -c, -C or --detach with no start point stays on HEAD's commit and git never touches
        # the tree, forced or not (measured with git 2.43).
        return forced(repo, opts, repo.between(head(repo), repo.need(start)), *force) if start \
            else set()
    if not start:
        raise Refuse("no branch named")
    target = repo.rev(previous(start)) or repo.guess(start)
    if not target:
        repo.need(previous(start))
    return forced(repo, opts, repo.between(head(repo), target), *force)


def checkout_paths(repo, opts, pos, paths):
    new = value(opts, "-b", "-B", "orphan")
    if new is not None:
        start = pos[0] if pos else None
        return forced(repo, opts, repo.between(head(repo), repo.need(start)) if start else set(),
                      "force")
    if paths is not None and not paths:
        paths = None  # `git checkout main --`: a branch
    if paths is not None:
        if not pos:
            return set()  # from the index
        return tree_paths(repo, opts, pos[0], paths)
    if not pos:
        return forced(repo, opts, set(), "force")  # `git checkout`, `--detach`: HEAD
    first = previous(pos[0])
    target = repo.rev(first)
    if target and len(pos) > 1:
        return tree_paths(repo, opts, pos[0], pos[1:])
    if target is None and len(pos) == 1:
        tips = repo.remote_tips(first)
        if tips:
            h = head(repo)
            return forced(repo, opts, set().union(*(repo.between(h, t) for t in tips)), "force")
    if target is None:
        if len(pos) > 1 and repo.rev(first, "tree"):
            return tree_paths(repo, opts, pos[0], pos[1:])
        return set()  # pathspecs restored from the index
    return forced(repo, opts, repo.between(head(repo), target), "force")


def tree_paths(repo, opts, source, pathspecs):
    if has(opts, "pathspec-from-file"):
        raise Refuse("--pathspec-from-file hides which paths it writes")
    return repo.index_vs(repo.need(source, "tree"), pathspecs)


def restore_paths(repo, opts, pos, paths):
    staged, worktree = has(opts, "staged"), has(opts, "worktree")
    if staged and not worktree:
        return set()  # the index only
    source = value(opts, "source") or ("HEAD" if staged else None)
    if source is None:
        return set()  # from the index
    return tree_paths(repo, opts, source, pos + (paths or []))


def reset_paths(repo, opts, pos, paths):
    if not has(opts, "hard", "merge", "keep"):
        return set()  # the index only
    target = pos[0] if pos else "HEAD"
    out = repo.between(head(repo), repo.need(target))
    return out | (dirty(repo) if has(opts, "hard") else staged(repo))


def merge_paths(repo, opts, pos, paths):
    # --abort (a reset --merge) and --continue apply the merge's autostash; --quit saves it.
    if has(opts, "abort"):
        return staged(repo) | merge_autostash_paths(repo)
    if has(opts, "continue"):
        return merge_autostash_paths(repo)
    if has(opts, "quit"):
        return set()
    h = head(repo)
    out, up_to_date = set(), True
    for name in pos or ["@{upstream}"]:
        theirs = repo.need(previous(name))
        bases = repo.merge_bases(h, theirs)
        up_to_date = up_to_date and bases == [theirs]
        out |= set().union(*(repo.between(b, theirs) for b in bases)) if bases else \
            repo.tree(theirs)
    # An autostash stashes the dirty tree and hard-resets it, unless git finds the merge up to
    # date first.
    if not up_to_date and merge_autostash(repo, opts):
        out |= dirty(repo)
    return out


def merge_autostash(repo, opts):
    """Whether a merge autostashes: the last --autostash or --no-autostash of the current
    branch's branch.<name>.mergeOptions (options git reads ahead of the command line's) and the
    command line, else merge.autoStash. Options git can't read (it then refuses the merge)
    count as an autostash."""
    branch = repo.run("rev-parse", "--symbolic-full-name", "HEAD").removeprefix("refs/heads/")
    text = repo.run("config", "--get", f"branch.{branch}.mergeOptions", ok=(0, 1))
    words = split_cmdline(text) if text else []
    if words is None:
        return True
    try:
        early = parse_args("merge", words)[0]
    except Refuse:
        return True
    stash = [n for n, _ in early + opts if n in ("autostash", "no-autostash")]
    return stash[-1] == "autostash" if stash else repo.config_bool("merge.autoStash", False)


def split_cmdline(text):
    """The words of an option string as git's split_cmdline reads it: split at spaces, tabs and
    newlines outside quotes, quotes removed, a backslash outside single quotes taking the next
    character as it is. None where git refuses it (an open quote, a trailing backslash)."""
    words, word, quoted, i = [], [], None, 0
    while i < len(text):
        c = text[i]
        i += 1
        if not quoted and c in " \t\n\r":
            words.append("".join(word))
            word = []
            while i < len(text) and text[i] in " \t\n\r":
                i += 1
        elif not quoted and c in "'\"":
            quoted = c
        elif c == quoted:
            quoted = None
        else:
            if c == "\\" and quoted != "'":
                if i == len(text):
                    return None
                c = text[i]
                i += 1
            word.append(c)
    return None if quoted else words + ["".join(word)]


def todo_paths(repo, text, where):
    """Paths the commits a todo list still holds change."""
    shas = []
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith("#") or words[0] in TODO_QUIET:
            continue
        if words[0] not in TODO_WRITES:
            raise Refuse(f"{where} holds `{words[0]}` steps, whose writes can't be told ahead")
        word = next((w for w in words[1:] if not w.startswith("-")), "")
        if not HEX.fullmatch(word):
            raise Refuse(f"{where} has a step this guard can't read: `{line.strip()}`")
        shas.append(word)
    return repo.commit_paths(repo.commits(shas, walk=False)) if shas else set()


def abort_paths(repo, *where):
    """HEAD to the head an operation started from, read from its state file."""
    for parts in where:
        text = repo.state(*parts)
        if text is not None:
            return repo.between(head(repo), repo.need(text.strip()))
    return set()


def merge_autostash_paths(repo):
    """What applying a stopped merge's autostash (the pseudo-ref MERGE_AUTOSTASH) writes."""
    if repo.pseudo_ref("MERGE_AUTOSTASH"):
        return stash_commit_paths(repo, repo.need("MERGE_AUTOSTASH"))
    if repo.state("MERGE_AUTOSTASH") is not None:
        raise Refuse("MERGE_AUTOSTASH doesn't resolve, so what applying it writes can't be told")
    return set()


def rebase_autostash_paths(repo):
    """What applying a stopped rebase's autostash (rebase-merge/autostash or
    rebase-apply/autostash, which name its stash commit) writes."""
    for parts in (("rebase-merge", "autostash"), ("rebase-apply", "autostash")):
        text = repo.state(*parts)
        if text is not None:
            # git hands this text to `git stash apply`, which reads all digits as stash@{N}.
            name = text.strip()
            if name.isdigit():
                name = f"stash@{{{name}}}"
            return stash_commit_paths(repo, repo.need(name))
    return set()


def rebase_paths(repo, opts, pos, paths):
    if has(opts, "quit", "edit-todo", "show-current-patch"):
        return set()
    # --abort, --continue and --skip apply the rebase's autostash when it ends; --quit saves it
    # in the stash list.
    if has(opts, "abort"):  # a hard reset to where it started; --quit resets nothing
        return abort_paths(repo, ("rebase-merge", "orig-head"), ("rebase-apply", "orig-head")) \
            | dirty(repo) | rebase_autostash_paths(repo)
    if has(opts, "continue", "skip"):
        # A skip first drops the step it stopped on with a hard reset.
        out = rebase_autostash_paths(repo) | (dirty(repo) if has(opts, "skip") else set())
        todo = repo.state("rebase-merge", "git-rebase-todo")
        if todo is not None:
            return out | todo_paths(repo, todo, "the rebase's todo list")
        return out | am_rest_paths(repo, opts)
    h = head(repo)
    # Without an autostash git refuses a dirty tree before it writes; with one (an option, or a
    # rebase.autoStash this guard's git may not see) it stashes and hard-resets the tree first,
    # even for a rebase it then finds up to date. So the dirty tree always counts.
    stash = dirty(repo)
    root = has(opts, "root")
    rest = pos if root else pos[1:]  # --root takes no upstream: its one positional is the branch
    branch = rest[0] if rest else None
    tip = repo.need(branch) if branch else h
    out = repo.between(h, tip)
    onto_name = value(opts, "onto")
    if root:
        onto = repo.need(onto_name) if onto_name else None
        out |= repo.tree(h) if onto is None else repo.between(h, onto)
        return stash | out | repo.commit_paths(repo.commits([tip], merges=False))
    upstream = repo.need(previous(pos[0]) if pos else "@{upstream}")
    onto = repo.need(onto_name) if onto_name else upstream
    if has(opts, "keep-base"):
        bases = repo.merge_bases(upstream, tip)
        if not bases:
            raise Refuse("--keep-base with no merge base")
        onto = bases[0]
    plain = not has(opts, "interactive", "force-rebase", "no-ff", "root", "exec",
                    "rebase-merges", "keep-base") and branch is None
    replayed = repo.commits([tip, f"^{upstream}"], merges=False)
    if plain and onto == upstream and repo.ancestor(upstream, h) and \
            len(replayed) == len(repo.commits([tip, f"^{upstream}"])):
        return stash  # up to date (linear on its upstream): git rewrites nothing else
    return stash | out | repo.between(h, onto) | repo.commit_paths(replayed)


def pick_paths(repo, opts, pos, paths):
    if has(opts, "quit"):
        return set()
    if has(opts, "abort"):
        return abort_paths(repo, ("sequencer", "head")) | staged(repo)
    if has(opts, "continue", "skip"):
        # A skip first drops the step it stopped on with a reset --merge.
        out = staged(repo) if has(opts, "skip") else set()
        todo = repo.state("sequencer", "todo")
        return out | (todo_paths(repo, todo, "the sequencer's todo list") if todo else set())
    if not pos:
        raise Refuse("no commit named")
    mainline = value(opts, "mainline")
    if mainline is not None and not mainline.isdigit():
        raise Refuse(f"-m {mainline} isn't a parent number")
    revs = [previous(rev) for rev in pos]
    for rev in revs:
        if rev.startswith("-"):
            raise Refuse(f"`{rev}` reads as an option")
    return repo.commit_paths(repo.commits(revs, walk=False, mainline=int(mainline or 1)))


def strip(path, n):
    parts = path.split("/")
    return "/".join(parts[n:]) if len(parts) > n else None


def unquote(word):
    """A path git wrote C-quoted ("a/x\\ty") as its bytes, decoded as git's paths are."""
    if not (len(word) >= 2 and word[0] == word[-1] == '"'):
        return word
    try:
        raw = word[1:-1].encode("latin-1").decode("unicode_escape")
        return raw.encode("latin-1").decode("utf-8", "surrogateescape")
    except (UnicodeError, ValueError):
        return word[1:-1]


def patch_paths(text, strip_n, directory):
    """The paths a patch writes: from `diff --git`, ---/+++, rename and copy lines."""
    out = set()
    for line in text.splitlines():
        raw = []
        if line.startswith("diff --git "):
            rest = line[len("diff --git "):]
            if rest.startswith('"'):
                m = re.match(r'("(?:[^"\\]|\\.)*")\s+(.*)$', rest)
                raw = [unquote(m.group(1)), unquote(m.group(2))] if m else []
            else:
                n = len(rest)
                a, b = rest[:(n - 1) // 2], rest[(n + 1) // 2:]
                if n % 2 and rest[(n - 1) // 2] == " " and a[2:] == b[2:]:
                    raw = [a, b]  # one path under its two prefixes, spaces and all
                elif " b/" in rest:
                    a, _, b = rest.partition(" b/")
                    raw = [a, "b/" + b]
            raw = [strip(p, strip_n) for p in raw]
        elif line.startswith(("--- ", "+++ ")):
            p = unquote(line[4:].split("\t")[0].rstrip())
            raw = [] if p == "/dev/null" else [strip(p, strip_n)]
        elif m := re.match(r"(?:rename|copy) (?:from|to) (.+)$", line):
            raw = [unquote(m.group(1))]
        for p in raw:
            if p:
                out.add(os.path.normpath(os.path.join(directory, p)) if directory else p)
    return out


def read_patch(path):
    text = read_regular(path, PATCH_MAX, f"the patch {path}", follow=True)
    if text is None:
        raise Refuse(f"can't read the patch {path} (FileNotFoundError)")
    return text


def am_options(opts):
    p = value(opts, "-p")
    if p is not None and not p.isdigit():
        raise Refuse(f"-p{p} isn't a number")
    return int(p or 1), value(opts, "directory")


def am_rest_paths(repo, opts):
    """What the rest of an am (or am-backed rebase) writes: rebase-apply's patches after the
    current one."""
    nxt, last = repo.state("rebase-apply", "next"), repo.state("rebase-apply", "last")
    if nxt is None or last is None:
        return set()
    n, d = am_options(opts)
    out = set()
    for k in range(int(nxt) + 1, int(last) + 1):
        out |= patch_paths(read_patch(os.path.join(repo.git_dir, "rebase-apply", f"{k:04d}")),
                           n, d)
    return out


def am_paths(repo, opts, pos, paths, cwd):
    if has(opts, "quit", "show-current-patch"):
        return set()
    if has(opts, "abort"):
        if not os.path.isdir(os.path.join(repo.git_dir, "rebase-apply")):
            return set()  # no am in progress: git refuses and writes nothing
        # HEAD back to ORIG_HEAD, resolved as git resolves it: a ref, which a reftable repo
        # keeps in its ref store rather than a file, and peeled to a tree as git peels it. One
        # that won't resolve (an am begun on an unborn branch has none) resets to the empty
        # tree: every path in HEAD's.
        h, orig = head(repo), repo.rev("ORIG_HEAD", "tree")
        return (repo.between(h, orig) if orig else repo.tree(h)) | staged(repo)
    if has(opts, "continue", "skip", "resolved"):
        # A skip first drops the patch it stopped on, resetting the index to HEAD.
        return am_rest_paths(repo, opts) | (staged(repo) if has(opts, "skip") else set())
    files = pos + (paths or [])
    if not files or "-" in files:
        raise Refuse("am reads its patches from stdin, which this guard can't see; pass the "
                     "patch files by path")
    n, d = am_options(opts)
    out = set()
    for f in files:
        f = os.path.join(cwd, os.path.expanduser(f))
        if os.path.isdir(f):  # a Maildir
            found = [os.path.join(f, s, e) for s in ("cur", "new")
                     if os.path.isdir(os.path.join(f, s)) for e in sorted(os.listdir(
                         os.path.join(f, s)))]
        else:
            found = [f]
        for path in found:
            out |= patch_paths(read_patch(path), n, d)
    return out


def stash_paths(repo, opts, pos, paths):
    if not pos or pos[0] in ("push", "save"):
        # A push saves the changes, then resets them: the index's and the worktree's.
        if has(opts, "pathspec-from-file"):
            raise Refuse("--pathspec-from-file hides which paths it writes")
        pathspecs = [] if pos and pos[0] == "save" else pos[1:] + (paths or [])
        return repo.index_vs(head(repo), pathspecs) | repo.worktree_vs_index(pathspecs)
    if pos[0] not in ("apply", "pop", "branch"):
        return set()
    action, rest = pos[0], pos[1:]
    if action == "branch":
        if not rest:
            raise Refuse("stash branch names no branch")
        rest = rest[1:]
    name = rest[0] if rest else "stash@{0}"
    if name.isdigit():
        name = f"stash@{{{name}}}"
    s = repo.need(name)
    out = stash_commit_paths(repo, s)
    if action == "branch":
        out |= repo.between(head(repo), repo.need(f"{s}^1"))
    return out


def stash_commit_paths(repo, s):
    """What applying the stash commit s writes: its worktree, index and untracked paths."""
    base = repo.need(f"{s}^1")
    out = repo.between(base, s)
    for k in (2, 3):
        extra = repo.rev(f"{s}^{k}")
        if extra:
            out |= repo.between(base, extra) if k == 2 else repo.tree(extra)
    return out


def bisect_paths(repo, opts, pos, paths):
    """The commit a bisect step checks out; where git picks it (the next midpoint), every commit
    it could pick (bisect_range)."""
    if not pos or pos[0] in BISECT_QUIET:
        return set()
    action, rest = pos[0], pos[1:]
    if action in ("run", "replay"):
        raise Refuse(f"bisect {action} checks out commit after commit, which can't be told ahead")
    started = repo.state("BISECT_START")
    no_checkout = repo.pseudo_ref("BISECT_HEAD")
    h = head(repo)
    if action == "reset":
        if started is None or no_checkout:
            return set()  # not bisecting, or nothing was checked out
        return repo.between(h, repo.need(rest[0] if rest else started.strip()))
    if action == "start":
        if has(opts, "no-checkout"):
            return set()
        revs = []
        for word in rest:
            sha = repo.rev(word)
            if sha is None:
                if paths is not None:
                    repo.need(word)
                break  # with no `--`, the first word that isn't a rev starts the pathspecs
            revs.append(sha)
        out, base = set(), h
        if started is not None and not no_checkout:  # a restart goes back to where it began
            base = repo.need(started.strip())
            out = repo.between(h, base)
        return out | (bisect_range(repo, base, revs[0], revs[1:]) if len(revs) > 1 else set())
    terms = (repo.state("BISECT_TERMS") or "bad\ngood\n").split()
    if len(terms) != 2:
        raise Refuse("BISECT_TERMS can't be read")
    new, old = terms
    if action not in (new, old, "bad", "good", "new", "old", "skip", "next"):
        raise Refuse(f"`bisect {action}` isn't a bisect step this guard knows")
    if no_checkout:
        return set()
    tips = dict(line.rsplit(" ", 1) for line in repo.run(
        "for-each-ref", "--format=%(refname) %(objectname)", "refs/bisect/").splitlines())
    bad = tips.get(f"refs/bisect/{new}")
    goods = [sha for name, sha in tips.items() if name.startswith(f"refs/bisect/{old}-")]
    if action in (new, "bad", "new"):
        bad = repo.need(rest[0] if rest else "HEAD")
    elif action in (old, "good", "old"):
        goods += [repo.need(r) for r in rest or ["HEAD"]]
    if bad is None or not goods:
        return set()  # git checks nothing out until it has both ends
    return bisect_range(repo, h, bad, goods)


def bisect_range(repo, h, bad, goods):
    """Paths from HEAD to any commit a bisect of bad down to goods could check out: HEAD to bad,
    HEAD to each merge base git tests first (of a good that isn't bad's ancestor), and each
    commit's changes against each of its parents in bad ^goods, since a midpoint differs from
    bad only by changes made on some chain of those."""
    out = repo.between(h, bad)
    for g in goods:
        for b in repo.merge_bases(bad, g):
            if b != g:
                out |= repo.between(h, b)
    pairs = []
    for line in repo.run("rev-list", "--parents", "--end-of-options", bad,
                         *(f"^{g}" for g in goods)).splitlines():
        c, *parents = line.split()
        pairs += [(c, p) for p in parents] or [(c, None)]
    return out | repo.commit_paths(pairs)


FORMS = {"switch": switch_paths, "checkout": checkout_paths, "reset": reset_paths,
         "merge": merge_paths, "rebase": rebase_paths, "cherry-pick": pick_paths,
         "revert": pick_paths, "stash": stash_paths, "restore": restore_paths,
         "bisect": bisect_paths}


def written(repo, sub, args, cwd):
    """The repo-relative paths the call would write."""
    opts, pos, paths = parse_args(sub, args)
    if sub == "am":
        return am_paths(repo, opts, pos, paths, cwd)
    return FORMS[sub](repo, opts, pos, paths)


# --- What is protected ------------------------------------------------------------------------

def resolved(p):
    """Realpath, but a symlink at the leaf stays itself: git replaces the link."""
    if os.path.islink(p):
        return os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
    return os.path.realpath(p)


def policy_names():
    """(root_write_denied, root_write_allowed) from policy.toml's [protect]. Raises Refuse when
    the file is missing or unreadable, or python has no tomllib."""
    if tomllib is None:
        raise Refuse(f"policy file {POLICY} needs python3 3.11+ (tomllib) to read")
    try:
        with open(POLICY, "rb") as f:
            protect = tomllib.loads(f.read().decode("utf-8")).get("protect") or {}
        denied, allowed = protect["root_write_denied"], protect.get("root_write_allowed") or []
        if not isinstance(denied, list) or not isinstance(allowed, list) or not all(
                isinstance(x, str) for x in denied + allowed):
            raise ValueError("root_write_denied and root_write_allowed must be lists of names")
    except (OSError, ValueError, KeyError, AttributeError) as e:
        raise Refuse(f"policy file {POLICY} can't be read ({type(e).__name__}), so the "
                     "sandbox's read-only names are unknown") from None
    return denied, allowed


class Protected:
    """Which paths the sandbox keeps read-only, for one session."""

    def __init__(self, env, cwd, settings, eg):
        denied, allowed = policy_names()
        self.under = eg.under
        home = env.get("HOME") or os.path.expanduser("~")
        project = env.get("CLAUDE_PROJECT_DIR") or ""
        bases = [b for b in dict.fromkeys([project, cwd or ""]) if b.startswith("/")]
        # (protected root, the allowed roots inside it), both as resolved() and as realpath.
        self.builtin = []
        for base in bases:
            for name in denied:
                self.add(base, name, [a for a in allowed if eg.under(a, name)])
        if project.startswith("/"):
            d = os.path.dirname(os.path.normpath(project))
            while True:
                self.add(d, ".claude", [a for a in allowed if eg.under(a, ".claude")])
                if d == "/":
                    break
                d = os.path.dirname(d)
        self.roots = set()
        for p in settings["denyWrite"] + settings["editDeny"]:
            p = eg.expand(p, home)
            if p.startswith("/") and not re.search(r"[*?\[]", p):
                self.roots |= {os.path.normpath(p), os.path.realpath(p)}
        self.darwin = sys.platform == "darwin"

    def add(self, base, name, allowed):
        full = os.path.join(base, name)
        keep = [os.path.join(base, a) for a in allowed]
        for f in (resolved, os.path.realpath):
            self.builtin.append((f(full), [f(k) for k in keep]))

    def pathspecs(self, top):
        """ls-files pathspecs that hold every protected path of the repo at top (and maybe some
        a root's allowed dirs keep open, which covers() drops): [":/"] when a root holds the
        whole repo, [] when none reaches into it."""
        under, out = self.under, set()
        for root, keep in [(r, []) for r in self.roots] + self.builtin:
            for t in {top, os.path.realpath(top)}:
                if under(t, root) and not any(under(t, k) for k in keep):
                    return [":/"]
                if under(root, t) and root != t:
                    out.add(":(top,literal)" + os.path.relpath(root, t))
        if self.darwin:
            out |= {":(top,glob)**/.vscode", ":(top,glob)**/.vscode/**"}
        return sorted(out)

    def covers(self, path, rel):
        """Whether the sandbox keeps `path` (`rel` from its repo top) read-only."""
        if self.darwin and ".vscode" in rel.split("/"):
            return True
        under = self.under
        for p in {resolved(path), os.path.normpath(path)}:
            if any(under(p, r) for r in self.roots):
                return True
            if any(under(p, r) and not any(under(p, k) for k in keep)
                   for r, keep in self.builtin):
                return True
        return False


# --- Judging ----------------------------------------------------------------------------------

# A word the shell expands (bash_words leaves $X as written and puts a placeholder for $(...),
# backticks, $'...' and $((...))).
EXPANSION = re.compile(r"[$`]|%(?:SUBST|ANSI|ARITH)%")


def runs_outside(command, patterns, eg):
    """Whether Claude Code runs this line outside the sandbox: one plain call (no operator,
    redirect, substitution, quote or escape) that an excludedCommands pattern matches whole."""
    line = command.strip()
    if not line or re.search(r"""['"\\$`]""", line):
        return False
    if not any(eg.pattern_re(p).fullmatch(line) for p in patterns):
        return False
    try:
        pieces = [p for p in eg.shell_pieces(line) if p[0] or p[1]]
    except ValueError:
        return False
    return len(pieces) == 1 and not pieces[0][1] and not any("…" in w for w in pieces[0][0])


def unsandboxed_allowed(env, eg):
    """Whether Claude Code honours dangerouslyDisableSandbox: no settings scope sets
    sandbox.allowUnsandboxedCommands false. A file that exists but won't read may, so it counts
    as false. The files are the ones excluded_guard.load_settings reads."""
    home = env.get("HOME") or os.path.expanduser("~")
    managed = env.get(eg.MANAGED_ENV) or eg.MANAGED_DIR
    files = [os.path.join(home, ".claude", "settings.json"),
             os.path.join(managed, "managed-settings.json"),
             *sorted(glob.glob(os.path.join(managed, "managed-settings.d", "*.json")))]
    project = env.get("CLAUDE_PROJECT_DIR")
    if project:
        files += [os.path.join(project, ".claude", name)
                  for name in ("settings.json", "settings.local.json")]
    for path in files:
        try:
            with open(path) as f:
                text = f.read()
            data = json.loads(text) if text.strip() else {}
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError):
            return False
        sandbox = data.get("sandbox") if isinstance(data, dict) else None
        if isinstance(sandbox, dict) and sandbox.get("allowUnsandboxedCommands") is False:
            return False
    return True


def label(sub, args):
    text = " ".join(["git", sub, *args])
    return text if len(text) <= 80 else text[:77] + "..."


def judge(event, env=None):
    """The deny reason for a Bash event, or None to let it run."""
    env = os.environ if env is None else env
    if event.get("tool_name") not in (None, "Bash"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(command, str) or not NAMES_GUARDED.search(command):
        return None
    eg = load("excluded_guard")
    settings, errors = eg.load_settings(env, every_scope=True)
    # With allowUnsandboxedCommands false the flag is ignored and the call runs sandboxed.
    off_works = not errors and unsandboxed_allowed(env, eg)
    if inp.get("dangerouslyDisableSandbox") is True and off_works:
        return None
    remedy = ("Ask the user, then rerun it with the sandbox off (dangerouslyDisableSandbox: "
              "true)." if off_works else "The sandbox can't be turned off for one call here "
              "(a settings file sets sandbox.allowUnsandboxedCommands to false, or can't be "
              "read), so ask the user to run it in their own terminal.")
    if len(command) > CMD_MAX:
        return (f"{TAG} This command names a git subcommand that rewrites the tree and is over "
                f"{CMD_MAX} characters, too long to check in time; split it up.")
    if runs_outside(command, settings["excludedCommands"], eg):
        return None
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    bw = load("bash_words")
    try:
        calls = bw.calls(command, {"git"}, cwd)
    except (ValueError, RecursionError) as e:
        return (f"{TAG} This command names a git subcommand that rewrites the tree but can't be "
                f"parsed ({type(e).__name__}), so what it writes can't be checked. Run the git "
                "call on a line of its own.")
    deadline = time.monotonic() + BUDGET
    found, protected = [], None
    try:
        for _, args, prefix, here in calls:
            try:
                g = bw.git_call(args, prefix, here)
            except bw.Unreadable as e:
                if NAMES_GUARDED.search(" ".join(["git", *args])):
                    raise Refuse(f"the git call can't be read ({e}: an expansion in its "
                                 "location, or an option git doesn't take before its "
                                 "subcommand)") from None
                continue
            if g is None or g[0] not in GUARDED:
                continue
            sub, sargs, where = g
            if sub == "pull":
                return (f"{TAG} A sandboxed `git pull` is refused: what it merges isn't known "
                        "before its fetch, and over a path the sandbox keeps read-only it would "
                        "half-apply. Run it as a bare `git pull` (one plain call alone on the "
                        "line, no cd, &&, pipe or quotes), which runs outside the sandbox.")
            what = label(sub, sargs)
            if any(EXPANSION.search(a) for a in sargs):
                raise Refuse(f"`{what}` holds an expansion, so what it writes can't be told")
            if where["cwd"] is None:
                raise Refuse(f"`{what}` runs where a cd lost track of the directory")
            if errors:
                raise Refuse(f"settings files can't be read ({'; '.join(errors)}), so the "
                             "sandbox's read-only paths are unknown")
            if protected is None:
                protected = Protected(env, cwd, settings, eg)
            repo = Repo(protected, deadline, where["cwd"], where["git_dir"], where["work_tree"])
            hits = sorted(p for p in written(repo, sub, sargs, where["cwd"]) if repo.covers(p))
            if hits:
                found.append((what, repo.top, hits))
    except Refuse as e:
        return (f"{TAG} {e}. Sandboxed, a git command that can't be checked might half-apply "
                f"over read-only paths, so it is refused. {remedy}")
    except Budget as e:
        return (f"{TAG} The check ran out of time ({BUDGET}s, in {e}), so the git command is "
                f"refused. {remedy}")
    if not found:
        return None
    parts = []
    for what, top, hits in found:
        shown = ", ".join(hits[:SHOWN]) + (f" (+{len(hits) - SHOWN} more)" if len(hits) > SHOWN
                                           else "")
        parts.append(f"`{what}` would rewrite {len(hits)} path{'s' if len(hits) > 1 else ''} "
                     f"in {top} that the sandbox keeps read-only: {shown}")
    return (f"{TAG} " + "; ".join(parts) + ". Sandboxed, git would write the other paths, fail "
            f"on these and stop half-applied (a later commit can then silently revert them). "
            f"{remedy}")


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    reason = judge(event) if isinstance(event, dict) else None
    if reason:
        log(f"deny session={str(event.get('session_id'))[:8]} {reason[:300]}")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
