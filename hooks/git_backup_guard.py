"""PreToolUse(Bash) guard for git commands that lose local work; hooks/git-backup-guard.sh runs it.

A prompt is a weak guard for routine cleanup (Hayden accepts nearly every one), and local work can
be made recoverable instead. So a command that would drop a commit or a file's content held nowhere
else is refused, and the refusal names the command that backs it up under refs/backup/. Nothing is
asked, and nothing is lost. What can't be told asks. docs/delegation.md, "Guard by effect", has the
rule this is one part of.

Refs. `branch -D`, `branch -d --force`, `branch -f`, `-M` or `-C` over an existing branch, `switch
-C` and `checkout -B` over one, `tag -d` and `-f`, `stash drop` and `clear`, `update-ref -d`: each
commit a dropped or moved ref named must still be reachable from another ref (a branch, a tag, a
remote-tracking branch, a backup) or from where the ref moves to. Every ref the whole line drops is
taken away first, so two branches deleted together don't vouch for each other, and a stash entry
vouches for nothing. A backup over BACKUP_DAYS old may go: its date is in its name. Remote-tracking
refs are the remote's copy, so deleting one passes.

Files. `checkout [<tree>] [--] <paths>`, `restore` when it writes the worktree, `switch` and
`checkout` with -f or --discard-changes: each tracked file it would write must hold content that is
in the index (when the command leaves the index alone), in HEAD, in the tree it restores from, or
at that path in a backup. A form that writes the index counts the staged content the same way. A
deleted file loses nothing. An untracked file the tree would overwrite asks, since the backup
command (`git stash create`) doesn't cover it; so do a conflicted file a forced switch would drop
and one git converts on the way in (a filter, line endings), whose content can't be compared. A
file is read only when its size or mtime isn't the index's, or when its mtime is no older than the
index (git's own racy case), so a big repo costs a few stats. git never reads the worktree here,
so no filter, driver or hook runs (git_protected_guard.Repo has how).

`worktree remove --force`: a dirty tree or an untracked file asks, and a detached HEAD's own
commits are treated as a dropped ref's.

Left alone: `branch -d`, `stash pop`, a plain switch and `restore --staged`, where git itself
refuses to lose work or keeps it; `checkout --ours` and `--theirs` on a conflicted path. A repo
whose working tree is under temp skips the file check, and a worktree under temp or in
.claude/worktrees/ may be force-removed (CLAUDE.md: those are deleted freely). The ref check has no
such skip, since a temp worktree shares its repo's refs. A subagent's call is skipped: the
delegation policy refuses these forms there already.

Accepted limits (accidents, not an adversary, are the target): any session can write a backup ref,
so this stops a slip, not a hostile session; a command in a script file, an alias, xargs, eval or a
`bash -c` with an expansion isn't seen; the repo is read as it is before the line runs, so a backup
or a commit made earlier on the same line doesn't count; `git checkout "$x"` with nothing else is
taken for a switch; a remote-tracking ref may name a branch the remote has since deleted; a mode
change alone isn't content; `update-ref <ref> <new>`, filter-branch, rebase and reset aren't judged
here (settings.json denies `reset --hard` and `clean -f`); ignored files are never seen.

judge(event) returns (decision, reason) or None. Denies and asks are logged to
$XDG_STATE_HOME/dotclaude/git-backup-guard.log. tests/setup/test_git_backup_guard.py holds the
cases.
"""
import importlib.util
import json
import os
import re
import shlex
import stat
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
TAG = "[git-backup]"
BUDGET = 3.0  # seconds; the settings entry kills the shim at 4
BACKUPS = "refs/backup/"
BACKUP_DAYS = 30
BACKUPS_READ = 50  # the newest backups whose trees are searched for a file's content
SHOWN = 6
VERBS = {"branch", "tag", "stash", "update-ref", "checkout", "switch", "restore", "worktree"}
NAMES = re.compile(r"(?<![\w.-])git(?![\w-]).*?(?<![\w-])(" + "|".join(sorted(VERBS))
                   + r")(?![\w-])", re.S)
AGENT_TREES = ".claude/worktrees/"
# As git_protected_guard.OPTION_SPEC, for the subcommands it doesn't list (`git <sub> -h`, 2.43).
OPTION_SPEC = {
    "branch": """-v,verbose -q,quiet -t,track=? -u,set-upstream-to= --unset-upstream --color=?
        -r,remotes --contains= --no-contains= --abbrev=? -a,all -d,delete -D -m,move -M
        --omit-empty -c,copy -C -l,list --show-current --create-reflog --edit-description -f,force
        --merged= --no-merged= --column=? --sort= --points-at= -i,ignore-case
        --recurse-submodules --format=""",
    "tag": """-l,list -n=? -d,delete -v,verify -a,annotate -m,message= -F,file= -e,edit -s,sign
        --cleanup= -u,local-user= -f,force --create-reflog --column=? --contains= --no-contains=
        --merged= --no-merged= --omit-empty --sort= --points-at= --format= --color=?
        -i,ignore-case""",
    "update-ref": "-m= -d --no-deref --deref -z --stdin --create-reflog",
    "worktree": "-f,force",
}


def _load(name):
    """hooks/<name>.py beside this file, compiled from its source: python3 -I keeps the hooks dir
    off sys.path, and no .pyc is read."""
    path = os.path.join(HERE, name + ".py")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    mod = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, path))
    exec(compile(source, path, "exec"), mod.__dict__)  # noqa: S102 (our own module)
    return mod


G = _load("git_protected_guard")
G.OPTIONS.update({sub: G.option_table(spec) for sub, spec in OPTION_SPEC.items()})
Refuse = G.Refuse  # raised where the guard can't tell: here, it asks


def temp_roots():
    """The dirs whose contents are throwaway."""
    roots = ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders"]
    own = os.environ.get("TMPDIR")
    return roots + ([os.path.realpath(own)] if own and own.startswith("/") else [])


def under(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def in_temp(path):
    return any(under(path, r) for r in temp_roots())


# --- what one call does -------------------------------------------------------------------------

class Drop:
    """A ref a call deletes or moves: `ref` (a full name, or None for a stash entry or a detached
    HEAD), the commit it held, the commit it moves to or None, and the name to back it up under."""

    def __init__(self, ref, sha, to, name):
        self.ref, self.sha, self.to, self.name = ref, sha, to, name


def drops(repo, sub, opts, pos):
    """The refs the call deletes or moves, those that exist."""
    has, value = G.has, G.value
    if sub == "branch":
        if has(opts, "remotes", "list", "show-current", "edit-description"):
            return []
        if has(opts, "-D") or has(opts, "delete") and has(opts, "force"):
            return refs(repo, "refs/heads/", pos)
        if has(opts, "delete"):
            return []  # git refuses an unmerged one
        if has(opts, "-M", "-C") or has(opts, "move", "copy") and has(opts, "force"):
            start = pos[0] if len(pos) > 1 else "HEAD"
            return refs(repo, "refs/heads/", pos[-1:], start)
        if has(opts, "force"):
            return refs(repo, "refs/heads/", pos[:1], pos[1] if len(pos) > 1 else "HEAD")
        return []
    if sub == "tag":
        if has(opts, "delete"):
            return refs(repo, "refs/tags/", pos)
        if has(opts, "force") and not has(opts, "list"):
            return refs(repo, "refs/tags/", pos[:1], pos[1] if len(pos) > 1 else "HEAD")
        return []
    if sub in ("switch", "checkout"):
        new = value(opts, "force-create", "-B")
        return refs(repo, "refs/heads/", [new], pos[0] if pos else "HEAD") if new else []
    if sub == "update-ref":
        if has(opts, "stdin"):
            raise Refuse("`git update-ref --stdin` hides which refs it writes")
        if not has(opts, "-d") or not pos or pos[0].startswith("refs/remotes/"):
            return []
        return refs(repo, "", pos[:1])
    if sub == "stash" and pos[:1] == ["clear"]:
        if not repo.rev("refs/stash"):
            return []
        shas = repo.run("rev-list", "--walk-reflogs", "refs/stash", "--").split()
        return [Drop(None, s, None, f"stash-{i}") for i, s in enumerate(shas)]
    if sub == "stash" and pos[:1] == ["drop"]:
        name = pos[1] if len(pos) > 1 else "stash@{0}"
        name = f"stash@{{{name}}}" if name.isdigit() else name
        sha = repo.rev(name)
        return [Drop(None, sha, None, "stash")] if sha else []
    return []


def refs(repo, space, names, start=None):
    """A Drop for each of names (under space) that exists, moving to start's commit if given."""
    out = []
    for name in names:
        ref = space + G.previous(name)
        if ref.startswith(BACKUPS) and old_backup(ref):
            continue
        sha = repo.rev(ref)
        if sha:
            out.append(Drop(ref, sha, repo.need(G.previous(start)) if start else None, name))
        elif repo.run("rev-parse", "--verify", "--quiet", "--end-of-options", ref, ok=(0, 1)):
            raise Refuse(f"`{name}` doesn't name a commit")
    return out


def old_backup(ref):
    """Whether a backup's own date is over BACKUP_DAYS past."""
    m = re.match(re.escape(BACKUPS) + r"(\d{4}-\d\d-\d\d)-", ref)
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - BACKUP_DAYS * 86400))
    return bool(m) and m.group(1) < cutoff


def lost_refs(repo, dropped):
    """Those of dropped whose commit no ref would hold afterwards."""
    gone = {d.ref for d in dropped}
    moved = [d.to for d in dropped if d.to]
    out = {}
    for d in dropped:
        if d.sha in out or any(repo.ancestor(d.sha, to) for to in moved):
            continue
        holders = set(repo.run("for-each-ref", "--format=%(refname)", f"--contains={d.sha}")
                      .split("\n")) - gone - {"", "refs/stash"}
        if not holders:
            out[d.sha] = d
    return list(out.values())


# --- files ---------------------------------------------------------------------------------------

class Write:
    """Tracked files a call writes: those matching pathspecs, from tree (None: the index), and the
    index too when index is set. sides: conflicted paths are picked by --ours or --theirs."""

    def __init__(self, pathspecs, tree=None, index=False, sides=False):
        self.pathspecs, self.tree, self.index, self.sides = pathspecs, tree, index, sides


def writes(repo, sub, opts, pos, paths):
    """The Write a call makes over local changes, or None."""
    has, value = G.has, G.value
    if sub not in ("checkout", "switch", "restore"):
        return None
    if has(opts, "pathspec-from-file"):
        raise Refuse("--pathspec-from-file hides which files it writes")
    if sub == "restore":
        staged = has(opts, "staged")
        if staged and not has(opts, "worktree"):
            return None
        source = value(opts, "source") or ("HEAD" if staged else None)
        return Write(pos + (paths or []), source and repo.need(source, "tree"), staged,
                     has(opts, "ours", "theirs", "merge"))
    force = has(opts, "force", "discard-changes")
    whole = [":/"]
    if sub == "switch" or has(opts, "-b", "-B", "orphan", "detach"):
        if not force:
            return None
        if sub == "switch" and not pos and not has(opts, "orphan"):
            return None  # -c, -C or --detach with no start point never touches the tree
        return Write(whole, target(repo, pos[0]) if pos else G.head(repo), True)
    if paths:
        return Write(paths, repo.need(pos[0], "tree") if pos else None, bool(pos),
                     has(opts, "ours", "theirs", "merge"))
    if not pos:
        return Write(whole, G.head(repo), True) if force else None
    if repo.rev(G.previous(pos[0]), "tree"):
        if len(pos) > 1:
            return Write(pos[1:], repo.need(pos[0], "tree"), True)
        return Write(whole, target(repo, pos[0]), True) if force else None
    if len(pos) == 1 and repo.guess(pos[0]):
        return Write(whole, target(repo, pos[0]), True) if force else None
    return Write(pos, sides=has(opts, "ours", "theirs", "merge"))


def target(repo, name):
    """The commit a switch to name checks out."""
    return repo.rev(G.previous(name)) or repo.guess(name) or repo.need(name)


# One `ls-files -s -z --debug` entry: the NUL ends the name, and the stat lines follow it.
ENTRY = re.compile(r"(\d{6}) ([0-9a-f]+) (\d)\t([^\0]+)\0  ctime: \d+:\d+\n  mtime: (\d+):(\d+)\n"
                   r"  dev: \d+\tino: \d+\n  uid: \d+\tgid: \d+\n  size: (\d+)\tflags: [0-9a-f]+\n?")


def entries(repo, pathspecs):
    """(mode, blob, stage, path, mtime in ns, size) for each index entry pathspecs match."""
    try:
        out = repo.run("ls-files", "-s", "-z", "--debug", "--full-name", "--", *pathspecs)
    except Refuse:
        return []  # a pathspec outside the repo: git fails itself
    found, end = [], 0
    while end < len(out):
        m = ENTRY.match(out, end)
        if not m:
            raise Refuse("git's index listing has a form this guard can't read")
        mode, sha, stage, path, sec, nsec, size = m.groups()
        found.append((mode, sha, stage, path, int(sec) * 10**9 + int(nsec), int(size)))
        end = m.end()
    return found


def unsaved(repo, w):
    """The paths whose content the write would lose; Refuse on one a backup can't cover."""
    try:
        index_time = os.stat(os.path.join(repo.git_dir, "index")).st_mtime_ns
    except FileNotFoundError:
        return []
    algo = None
    content, listed = {}, set()  # path: the blobs it would lose, before what holds them is known
    for mode, sha, stage, path, mtime, size in entries(repo, w.pathspecs):
        if time.monotonic() > repo.deadline:
            raise G.Budget("reading the index")
        listed.add(path)
        if mode == "160000":
            continue  # a submodule is its own repo
        if stage != "0":
            if w.sides:
                continue
            raise Refuse(f"{path} is in conflict, and a backup can't hold a half-merged file")
        blobs = {sha} if w.index else set()
        full = os.path.join(repo.top, path)
        try:
            st = os.lstat(full)
        except (FileNotFoundError, NotADirectoryError):
            st = None
        if st and (st.st_size != size or st.st_mtime_ns != mtime or mtime >= index_time):
            algo = algo or repo.run("rev-parse", "--show-object-format")
            got = repo.blob(full, algo, mode, False, True)
            if got is None and not stat.S_ISDIR(st.st_mode):
                raise Refuse(f"{path} can't be read")
            if got and got[1] != sha:
                blobs.add(got[1])
        if blobs:
            content[path] = blobs
    if w.tree:
        for path in sorted(repo.index_vs(w.tree, w.pathspecs) - listed):
            if os.path.lexists(os.path.join(repo.top, path)):
                raise Refuse(f"{path} is an untracked file it would overwrite, and the backup "
                             "command doesn't cover one")
    if not content:
        return []
    held = holding(repo, sorted(content), w.tree)
    lost = [p for p in sorted(content) if content[p] - held[p]]
    for path in lost:
        if converted(repo, path):
            raise Refuse(f"git converts {path} on the way in (a filter or line endings), so its "
                         "content can't be compared")
    return lost


def holding(repo, paths, tree):
    """{path: the blobs HEAD, tree and the newest backups hold there}."""
    if any("\n" in p for p in paths):
        raise Refuse("a file name holds a newline")
    revs = [r for r in (repo.rev("HEAD"), tree) if r]
    for sha in repo.run("for-each-ref", "--sort=-creatordate", f"--count={BACKUPS_READ}",
                        "--format=%(objectname)", BACKUPS).split():
        revs += [sha, f"{sha}^2"]  # a stash commit's second parent holds the index
    asked = [(p, f"{r}:{p}") for r in revs for p in paths]
    out = repo.run("cat-file", "--batch-check=%(objectname)",
                   stdin="".join(q + "\n" for _, q in asked).encode("utf-8", "surrogateescape"))
    held = {p: set() for p in paths}
    # A name git can't resolve prints `<name> missing`, one line as well.
    for (path, _), line in zip(asked, out.split("\n"), strict=True):
        if re.fullmatch(r"[0-9a-f]{40,64}", line):
            held[path].add(line)
    return held


def converted(repo, path):
    """Whether git changes the file's bytes when it stores them."""
    out = repo.run("check-attr", "-z", "filter", "ident", "working-tree-encoding", "--",
                   os.path.join(repo.top, path)).split("\0")
    if any(v not in ("unspecified", "unset") for v in out[2::3]):
        return True
    try:
        with open(os.path.join(repo.top, path), "rb") as f:
            return b"\r\n" in f.read(16 << 20)
    except OSError:
        return False


# --- worktree remove -----------------------------------------------------------------------------

def throwaway(word):
    """Whether a worktree named by word, as typed, is under temp or in .claude/worktrees/."""
    if ".." in word.split("/"):
        return False
    return bool(re.match(r"\$(TMPDIR|\{TMPDIR\})/", word)) or in_temp(word) \
        or word.startswith(AGENT_TREES) or "/" + AGENT_TREES in word


def removed_tree(repo, word, cwd):
    """The path of the worktree `git worktree remove <word>` removes, or None for none."""
    path = os.path.realpath(os.path.join(cwd, os.path.expanduser(word)))
    listed = [line[len("worktree "):] for line in
              repo.run("worktree", "list", "--porcelain", "-z").split("\0")
              if line.startswith("worktree ")]
    if path in map(os.path.realpath, listed):
        return path
    ends = [p for p in listed if p.endswith("/" + word.strip("/"))]
    return ends[0] if len(ends) == 1 else None


# --- judging -------------------------------------------------------------------------------------

def lossy(sub, args):
    """Whether args, which hold a word the shell expands, make a form this guard judges."""
    opts, pos, paths = G.parse_args(sub, args)
    has = G.has
    if sub == "branch":
        return not has(opts, "list", "remotes") and (
            has(opts, "-D", "-M", "-C", "force"))
    if sub == "tag":
        return has(opts, "delete", "force") and not has(opts, "list")
    if sub == "stash":
        return pos[:1] in (["drop"], ["clear"])
    if sub == "update-ref":
        return has(opts, "-d", "stdin")
    if sub == "worktree":
        return pos[:1] == ["remove"] and has(opts, "force") and \
            not all(throwaway(p) for p in pos[1:])
    if sub == "restore":
        return not has(opts, "staged") or has(opts, "worktree")
    if sub == "switch":
        return has(opts, "force", "discard-changes", "force-create")
    return bool(paths) or len(pos) > 1 and not has(opts, "-b", "orphan") or \
        has(opts, "force", "-B", "pathspec-from-file")


def ask(why):
    return "ask", (f"{TAG} {why}, so what this git command would lose can't be told, and it "
                   "needs Hayden's ok.")


def judge(event):
    """("deny" | "ask", reason) for a Bash event, or None to let it run."""
    if event.get("tool_name") not in (None, "Bash") or event.get("agent_id"):
        return None
    inp = event.get("tool_input")
    command = inp.get("command") if isinstance(inp, dict) else None
    if not isinstance(command, str) or not NAMES.search(command):
        return None
    if len(command) > G.CMD_MAX:
        return ask("The command is too long to read")
    bw = G.load("bash_words")
    cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else None
    try:
        calls = bw.calls(command, {"git"}, cwd)
    except (ValueError, RecursionError) as e:
        return ask(f"The command can't be parsed ({type(e).__name__})")
    deadline = time.monotonic() + BUDGET
    repos, dropped, files = {}, {}, []
    try:
        for _, args, prefix, here in calls:
            try:
                g = bw.git_call(args, prefix, here)
            except bw.Unreadable as e:
                if NAMES.search(" ".join(["git", *args])) and any(
                        v in args and lossy(v, args[args.index(v) + 1:]) for v in VERBS):
                    raise Refuse(f"The git call's place can't be read ({e})") from None
                continue
            if g is None or g[0] not in VERBS:
                continue
            sub, sargs, where = g
            what = G.label(sub, sargs)
            if not lossy(sub, sargs) and not (sub == "checkout" and sargs):
                continue
            if any(G.EXPANSION.search(a) for a in sargs):
                if lossy(sub, sargs):
                    raise Refuse(f"`{what}` holds a word the shell expands")
                continue
            if where["cwd"] is None:
                if lossy(sub, sargs):
                    raise Refuse(f"`{what}` runs where a cd lost track of the directory")
                continue
            opts, pos, paths = G.parse_args(sub, sargs)
            repo = G.Repo(None, deadline, where["cwd"], where["git_dir"], where["work_tree"])
            common = os.path.realpath(repo.run("rev-parse", "--path-format=absolute",
                                               "--git-common-dir"))
            repos.setdefault(common, repo)
            mine = dropped.setdefault(common, [])
            if sub == "worktree":
                for word in pos[1:]:
                    path = removed_tree(repo, word, where["cwd"])
                    if path is None or throwaway(path):
                        continue
                    mine += forced_removal(G.Repo(None, deadline, path), what)
                continue
            mine += drops(repo, sub, opts, pos)
            w = None if in_temp(os.path.realpath(repo.top)) else \
                writes(repo, sub, opts, pos, paths)
            lost = unsaved(repo, w) if w else []
            if lost:
                files.append((what, repo, lost))
        gone = [(repos[c], lost_refs(repos[c], d)) for c, d in dropped.items() if d]
    except Refuse as e:
        return ask(str(e).rstrip("."))
    except G.Budget as e:
        return ask(f"The check ran out of time ({e})")
    return refusal([(r, d) for r, d in gone if d], files)


def forced_removal(tree, what):
    """The detached HEAD a forced removal of the worktree drops, as a list; Refuse when files
    would go with it."""
    lost = unsaved(tree, Write([":/"], None, True))
    lost += tree.run("ls-files", "-o", "-z", "--exclude-standard").split("\0")
    lost = [p for p in lost if p]
    if lost:
        raise Refuse(f"`{what}` would delete files saved nowhere else ({shown(lost)})")
    detached = tree.run("rev-parse", "--symbolic-full-name", "HEAD") == "HEAD"
    return [Drop(None, G.head(tree), None, os.path.basename(tree.top))] if detached else []


def shown(names):
    more = len(names) - SHOWN
    return ", ".join(names[:SHOWN]) + (f" and {more} more" if more > 0 else "")


def refusal(gone, files):
    if not gone and not files:
        return None
    day = time.strftime("%Y-%m-%d", time.gmtime())
    lines, saves = [], []
    for repo, lost in gone:
        lines.append(f"{len(lost)} commit{'s' if len(lost) > 1 else ''} no other branch, tag or "
                     f"backup holds ({shown([d.name for d in lost])})")
        for d in lost:
            name = re.sub(r"[^A-Za-z0-9_-]+", "-", d.name).strip("-") or "ref"
            saves.append(git_in(repo) + f" update-ref {BACKUPS}{day}-{name}-{d.sha[:12]} {d.sha}")
    for what, repo, lost in files:
        lines.append(f"unsaved content in {shown(lost)} (`{what}`)")
        git = git_in(repo)
        saves.append(f'{git} update-ref {BACKUPS}{day}-files-{time.time_ns() // 10**6} '
                     f'"$({git} stash create)"')
    return "deny", (f"{TAG} This would lose " + "; and ".join(lines) + ". Back it up first, in a "
                    "Bash call of its own, then send the command again:\n    "
                    + " && ".join(dict.fromkeys(saves)) + "\nNo need to ask Hayden. If the work "
                    "matters beyond that, commit it instead.")


def git_in(repo):
    return "git -C " + shlex.quote(repo.top)


def log(line):
    try:
        d = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                         "dotclaude")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "git-backup-guard.log"), "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def main():
    event = json.load(sys.stdin)  # unreadable: raise, and the shim's fallback decides
    verdict = judge(event) if isinstance(event, dict) else None
    if verdict:
        kind, reason = verdict
        log(f"{kind} session={str(event.get('session_id'))[:8]} {' '.join(reason.split())[:300]}")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": kind,
                                                 "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    main()
