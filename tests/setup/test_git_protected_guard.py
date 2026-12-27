"""hooks/git-protected-guard.sh: a sandboxed git command that would rewrite a read-only path is
refused before it starts.

Each test builds a scratch repo whose `main` changes `.claude/skills/x`, `.claude/settings.json`,
`.claude/hooks/y` and a plain file over the checked-out `lane`, a `plain` branch that changes only
a plain file, and a fake HOME and managed dir for the settings. The guard only reads the repo,
so the commands under test never run.
"""
import ast
import concurrent.futures
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "git-protected-guard.sh")
MODULE = os.path.join(REPO, "hooks", "git_protected_guard.py")
TAG = "[git-protected]"


def load_guard():
    spec = importlib.util.spec_from_file_location("git_protected_guard", MODULE)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    return guard


G = load_guard()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gpg-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.managed = os.path.join(self.tmp, "managed")
        self.proj = os.path.join(self.tmp, "proj")
        for d in (self.home, self.managed, os.path.join(self.tmp, "xdg")):
            os.makedirs(d)
        # No global config or ignore file: ~/.config/git/ignore hides .claude/settings.json.
        self.genv = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x",
                         GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x",
                         GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                         XDG_CONFIG_HOME=os.path.join(self.tmp, "xdg"))
        self.settings({})
        self.build()

    # --- fixtures ---

    def git(self, *args, cwd=None, check=True):
        p = subprocess.run(["git", *args], cwd=cwd or self.proj, env=self.genv,
                           capture_output=True, text=True, timeout=30)
        if check and p.returncode:
            raise AssertionError(f"git {' '.join(args)}: {p.stderr}")
        return p.stdout.strip()

    def write(self, rel, text):
        path = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def commit(self, msg, **files):
        for rel, text in files.items():
            self.write(rel.replace("__", "/"), text)
        self.git("add", "-A", "-f")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def build(self):
        os.makedirs(self.proj)
        self.git("init", "-q", "-b", "main")
        self.commit("root", f="1\n", p="1\n", **{".claude__skills__x": "1\n",
                                                  ".claude__hooks__y": "1\n"})
        self.git("branch", "lane")
        self.git("branch", "plain")
        self.git("branch", "docs")
        self.commit("main2", f="2\n", **{".claude__skills__x": "2\n", ".claude__hooks__y": "2\n",
                                         ".claude__settings.json": "{}\n"})
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("switch", "-q", "plain")
        self.commit("plain2", p="2\n")
        self.git("switch", "-q", "docs")
        self.commit("docs2", **{"docs__a": "1\n"})
        self.git("switch", "-q", "lane")
        self.commit("lane1", l="1\n")
        self.mbox("main", "main.mbox")
        self.mbox("plain", "plain.mbox")

    def mbox(self, rev, name):
        with open(os.path.join(self.tmp, name), "w") as f:
            f.write(self.git("format-patch", "-1", "--stdout", rev) + "\n")

    def settings(self, data, raw=None):
        os.makedirs(os.path.join(self.home, ".claude"), exist_ok=True)
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            f.write(raw if raw is not None else json.dumps(data))

    def env(self, **extra):
        return {"HOME": self.home, "PATH": os.environ.get("PATH", ""),
                "CLAUDE_PROJECT_DIR": self.proj, "EXCLUDED_GUARD_MANAGED_DIR": self.managed,
                **extra}

    def judge(self, command, cwd=None, off=False, env=None):
        tool_input = {"command": command}
        if off:
            tool_input["dangerouslyDisableSandbox"] = True
        return G.judge({"tool_name": "Bash", "tool_input": tool_input,
                        "cwd": cwd or self.proj}, env or self.env())

    def refused(self, command, *names, **kw):
        reason = self.judge(command, **kw)
        self.assertIsNotNone(reason, command)
        self.assertTrue(reason.startswith(TAG), reason)
        for name in names:
            self.assertIn(name, reason, command)
        return reason

    def allowed(self, command, **kw):
        self.assertIsNone(self.judge(command, **kw), command)


PROTECTED_FORMS = (
    "git rebase origin/main", "git switch -c n origin/main", "git checkout main",
    "git merge main", "git reset --hard main", "git cherry-pick main", "git revert main",
    "git reset --merge main", "git reset --keep main", "git restore --source main .",
    "git restore -s main -SW .claude", "git checkout main -- .claude", "git checkout main .claude",
    "git switch --detach main", "git checkout -b n main", "git rebase --onto main lane~1",
    "git switch main", "git checkout -", "git merge --squash main",
)
PLAIN_FORMS = tuple(c.replace("origin/main", "plain").replace(" main", " plain")
                    for c in PROTECTED_FORMS if c not in ("git checkout -",))


class Forms(Base):
    def test_each_form_over_a_protected_change_is_refused_and_names_the_paths(self):
        self.git("switch", "-q", "main")
        self.git("switch", "-q", "lane")  # so `checkout -` names main
        for command in PROTECTED_FORMS:
            with self.subTest(command=command):
                reason = self.refused(command, ".claude/skills/x")
                self.assertIn(f"`{command}`", reason)
                self.assertIn("sandbox off", reason)
                self.assertNotIn(" f,", reason + ",")  # the plain file isn't named

    def test_the_reported_rebase_names_every_protected_path(self):
        reason = self.refused("git rebase origin/main", ".claude/skills/x",
                              ".claude/settings.json", ".claude/hooks/y")
        self.assertIn("3 paths", reason)
        self.assertIn(self.proj, reason)

    def test_the_same_forms_over_plain_changes_are_allowed(self):
        for command in PLAIN_FORMS:
            with self.subTest(command=command):
                self.allowed(command)

    def test_am_reads_the_patch_files(self):
        self.refused(f"git am {self.tmp}/main.mbox", ".claude/skills/x")
        self.refused(f"git am -3 --directory=.claude {self.tmp}/plain.mbox", ".claude/p")
        self.allowed(f"git am --directory sub {self.tmp}/main.mbox")  # sub/.claude is plain
        self.allowed(f"git am {self.tmp}/plain.mbox")
        self.allowed(f"cd {self.tmp} && git -C proj am ../plain.mbox")  # from git's own cwd
        self.refused(f"cd {self.tmp}/proj/.claude && git am ../../main.mbox", ".claude/skills/x")
        # -p2 drops one more leading dir: .claude/skills/x lands at skills/x, which is plain.
        self.allowed(f"git am -p2 {self.tmp}/main.mbox")

    def test_stash_apply_pop_and_branch_read_the_stash(self):
        self.write(".claude/skills/x", "stashed\n")
        self.git("stash", "-q")
        for command in ("git stash apply", "git stash pop", "git stash pop --index stash@{0}",
                        "git stash apply 0", "git stash branch b"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        self.git("stash", "drop", "-q")
        self.write("p", "stashed\n")
        self.git("stash", "-q")
        self.allowed("git stash pop")
        self.allowed("git stash list")

    def test_a_new_branch_with_no_start_point_writes_nothing(self):
        for command in ("git switch -c n", "git checkout -b n", "git checkout --orphan n",
                        "git reset --hard", "git reset main", "git restore .claude",
                        "git checkout -- .claude", "git restore --staged --source main .claude",
                        "git checkout nosuchpath", "git stash", "git merge --abort"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_switch_orphan_empties_the_tree(self):
        self.refused("git switch --orphan n", ".claude/hooks/y")

    def test_switch_guesses_one_remote_branch(self):
        self.git("update-ref", "refs/remotes/origin/feat", "main")
        self.refused("git switch feat", ".claude/skills/x")
        self.refused("git checkout feat", ".claude/skills/x")

    def test_checkout_judges_every_remote_branch_of_the_name(self):
        for ref in ("origin/feat+x", "origin/both", "fork/both", "origin/fix#1", "origin/a@b"):
            self.git("update-ref", f"refs/remotes/{ref}", "main")
        for name in ("feat+x", "both", "'fix#1'", "a@b"):
            with self.subTest(name=name):
                self.refused(f"git checkout {name}", ".claude/skills/x")
                self.refused(f"git checkout -f {name}", ".claude/skills/x")
        # One of two moves a protected path: which one git takes is up to its config.
        for plain, moves in (("origin", "fork"), ("fork", "origin")):
            self.git("update-ref", f"refs/remotes/{plain}/both", "plain")
            self.git("update-ref", f"refs/remotes/{moves}/both", "main")
            self.refused("git checkout both", ".claude/skills/x")
        self.git("update-ref", "refs/remotes/origin/both", "plain")
        self.git("update-ref", "refs/remotes/fork/both", "plain")
        self.git("update-ref", "refs/remotes/origin/feat+y", "plain")
        for command in ("git checkout both", "git checkout feat+y", "git checkout 'feat*'",
                        "git checkout nosuch+x", "git checkout -- feat+x"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_an_up_to_date_rebase_writes_nothing(self):
        # lane is main's descendant here, and its own commit touches a protected path: git
        # reports the branch up to date and rewrites nothing.
        self.git("switch", "-q", "-c", "ahead", "main")
        self.commit("ahead1", **{".claude__skills__x": "3\n"})
        self.allowed("git rebase main")
        self.refused("git rebase -f main", ".claude/skills/x")
        self.refused("git rebase -i main", ".claude/skills/x")

    def test_a_lone_dash_is_the_branch_checked_out_before(self):
        self.git("switch", "-q", "main")
        self.git("switch", "-q", "lane")
        for command in ("git merge -", "git rebase -", "git cherry-pick -", "git switch -",
                        "git checkout -"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        self.git("switch", "-q", "plain")
        self.git("switch", "-q", "lane")
        self.allowed("git merge -")

    def test_a_dash_with_no_branch_before_refuses(self):
        wt = os.path.join(self.tmp, "wt")
        self.git("worktree", "add", "-q", "-b", "w", wt, "lane")
        self.assertIn("doesn't resolve", self.refused("git merge -", cwd=wt))

    def test_rebase_root_reads_its_one_positional_as_the_branch(self):
        # `git rebase --root [--onto X] [<branch>]`: from an orphan, rebasing main's whole
        # history (its root adds .claude) switches to main first.
        self.git("switch", "-q", "--orphan", "o")
        self.commit("o1", a="1\n")
        self.refused("git rebase --root --onto o main", ".claude/skills/x")
        self.allowed("git rebase --root --onto o")

    def test_a_cd_and_a_git_C_are_followed(self):
        self.refused("cd .claude && git -C .. rebase main", ".claude/skills/x")
        self.refused("cd .claude; git rebase main", ".claude/skills/x")
        self.refused("git -C proj rebase main", cwd=self.tmp)
        self.refused(f"(cd {self.proj} && git checkout main)", cwd=self.tmp)
        self.refused("echo $(git rebase main)", ".claude/skills/x")

    def test_other_git_and_other_commands_pass(self):
        for command in ("git status", "git log --merges", "git commit -m 'merge it'",
                        "git push origin lane", "echo git rebase main", "ls", "git branch -d x",
                        "grep -n 'git rebase' notes"):
            with self.subTest(command=command):
                self.allowed(command)


class Continuations(Base):
    def stop_rebase(self):
        """A rebase of `w` onto `u` stopped on its first commit (a conflict on f), with a
        protected change still to come."""
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("switch", "-q", "-c", "w", "main~1")
        self.commit("w1", f="w\n")
        self.commit("w2", **{".claude__skills__x": "w\n"})

    def test_rebase_continue_skip_and_abort_read_the_state(self):
        self.stop_rebase()
        self.git("rebase", "u", check=False)
        for command in ("git rebase --continue", "git rebase --skip", "git rebase --abort"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        self.allowed("git rebase --quit")
        self.allowed("git rebase --edit-todo")

    def test_a_rebase_abort_is_a_hard_reset_and_quit_resets_nothing(self):
        # Stopped on a conflict in f only; a protected file then changed in the worktree alone.
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("switch", "-q", "-c", "w", "main~1")
        self.commit("w1", f="w\n")
        x = os.path.join(self.proj, ".claude", "skills", "x")
        for backend in ("--merge", "--apply"):
            with self.subTest(backend=backend):
                self.git("rebase", backend, "u", check=False)
                self.write(".claude/skills/x", "edited\n")
                self.refused("git rebase --abort", ".claude/skills/x")
                self.git("rebase", "--abort")  # git's own: the change is gone
                with open(x) as f:
                    self.assertEqual(f.read(), "1\n")
                self.git("rebase", backend, "u", check=False)
                self.write(".claude/skills/x", "edited\n")
                self.allowed("git rebase --quit")
                self.git("rebase", "--quit")  # git's own: the change stays
                with open(x) as f:
                    self.assertEqual(f.read(), "edited\n")
                self.git("checkout", "-qf", "w")

    def test_am_continue_reads_the_patches_left(self):
        self.stop_rebase()
        with open(os.path.join(self.tmp, "w.mbox"), "w") as f:
            f.write(self.git("format-patch", "-2", "--stdout", "w"))
        self.git("switch", "-q", "u")
        self.git("am", os.path.join(self.tmp, "w.mbox"), check=False)
        self.refused("git am --continue", ".claude/skills/x")
        self.refused("git am --skip", ".claude/skills/x")

    def pack_pseudo_ref(self, name):
        """Moves the pseudo-ref `name` from its file in the git dir to packed-refs. A reftable
        repo (git 2.45+) keeps ORIG_HEAD and BISECT_HEAD in its ref store with no file; git 2.43
        has no reftable, so this stands in: git still resolves the ref, and no file holds it."""
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        sha = self.git("rev-parse", "--verify", name)
        os.remove(os.path.join(gitdir, name))
        with open(os.path.join(gitdir, "packed-refs"), "a") as f:
            f.write(f"{sha} {name}\n")
        self.assertFalse(os.path.exists(os.path.join(gitdir, name)))
        self.assertEqual(self.git("rev-parse", "--verify", name), sha)

    def test_am_abort_resolves_orig_head_as_a_ref(self):
        # An am applied a protected change, then stopped on a conflict over f; its abort resets
        # HEAD to ORIG_HEAD.
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("switch", "-q", "-c", "w", "main~1")
        self.commit("w1", **{".claude__skills__x": "w\n"})
        self.commit("w2", f="w\n")
        with open(os.path.join(self.tmp, "w.mbox"), "w") as f:
            f.write(self.git("format-patch", "-2", "--stdout", "w"))
        self.git("switch", "-q", "u")
        self.git("am", os.path.join(self.tmp, "w.mbox"), check=False)
        self.refused("git am --abort", ".claude/skills/x")
        self.pack_pseudo_ref("ORIG_HEAD")
        self.refused("git am --abort", ".claude/skills/x")

    def test_am_abort_with_no_orig_head_resets_to_the_empty_tree(self):
        # An am stopped on its first patch (a conflict over f), so HEAD is still ORIG_HEAD.
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("am", os.path.join(self.tmp, "main.mbox"), check=False)
        self.allowed("git am --abort")
        # An ORIG_HEAD that won't resolve: git resets to the empty tree, deleting every path.
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        with open(os.path.join(gitdir, "ORIG_HEAD"), "w") as f:
            f.write("garbage\n")
        self.refused("git am --abort", ".claude/skills/x", ".claude/hooks/y")
        self.git("am", "--abort")  # git's own: the tree is gone
        self.assertEqual(self.git("ls-files"), "")

    def test_am_abort_with_no_am_in_progress_is_allowed(self):
        # With no rebase-apply dir git refuses ("Resolve operation not in progress") and writes
        # nothing, even where no ORIG_HEAD exists yet (a fresh worktree).
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        orig = os.path.join(gitdir, "ORIG_HEAD")
        if os.path.exists(orig):
            os.remove(orig)
        self.allowed("git am --abort")
        self.assertNotEqual(subprocess.run(["git", "am", "--abort"], cwd=self.proj, env=self.genv,
                                           capture_output=True).returncode, 0)

    def test_a_no_checkout_bisect_is_read_from_the_bisect_head_ref(self):
        self.git("bisect", "start", "--no-checkout")
        self.git("bisect", "bad", "main")
        self.pack_pseudo_ref("BISECT_HEAD")
        self.allowed("git bisect good main~1")
        # git checks for BISECT_HEAD by that exact name: refs/BISECT_HEAD doesn't count, and
        # git checks the next commit out.
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        with open(os.path.join(gitdir, "packed-refs"), "w") as f:
            f.write("")
        self.git("update-ref", "refs/BISECT_HEAD", "main")
        self.refused("git bisect good main~1", ".claude/skills/x")

    def test_cherry_pick_continue_reads_the_sequencer(self):
        self.stop_rebase()
        self.git("switch", "-q", "u")
        self.git("cherry-pick", "w~1", "w", check=False)
        self.refused("git cherry-pick --continue", ".claude/skills/x")
        self.allowed("git cherry-pick --quit")

    def test_a_rebase_merges_todo_refuses(self):
        self.stop_rebase()
        self.git("rebase", "u", check=False)
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        with open(os.path.join(gitdir, "rebase-merge", "git-rebase-todo"), "a") as f:
            f.write("reset onto\n")
        self.refused("git rebase --continue", "`reset`")


class DirtyIndex(Base):
    """An abort, a reset and a stash rewrite every path where the index (and for --hard and a
    stash, the worktree) differs from HEAD, whatever the target."""

    def conflict(self, *op):
        """`op` (merge or cherry-pick of main) on lane stopped on a conflict over f, with main's
        protected changes staged."""
        self.commit("lane2", f="lane\n")
        self.git(*op, "main", check=False)

    def test_a_stopped_merge_s_staged_paths_refuse_its_abort_a_reset_and_a_stash(self):
        self.conflict("merge")
        for command in ("git merge --abort", "git reset --hard", "git reset --merge",
                        "git reset --keep", "git stash", "git stash push", "git stash save x",
                        "git stash -u", "git stash push -m x -- .claude"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x", ".claude/settings.json")
        self.allowed("git stash push -- p")
        self.allowed("git merge --quit")

    def test_a_stopped_single_cherry_pick_s_abort_reads_the_index(self):
        self.conflict("cherry-pick")
        self.refused("git cherry-pick --abort", ".claude/skills/x")

    def test_a_plain_staged_change_passes(self):
        self.write("p", "staged\n")
        self.git("add", "p")
        for command in ("git merge --abort", "git reset --hard", "git stash"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_a_worktree_change_refuses_a_stash_and_a_hard_reset_only(self):
        self.write(".claude/skills/x", "edited\n")
        for command in ("git stash", "git stash push .claude", "git reset --hard"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        for command in ("git stash push p", "git reset --merge", "git merge --abort"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_a_forced_switch_or_checkout_resets_the_index_and_worktree(self):
        # -f, --force and --discard-changes throw away local changes, as a reset --hard does,
        # except a switch that stays on HEAD's commit by creating a branch or detaching with no
        # start point: that one never touches the tree (measured with git 2.43).
        forced = ("git checkout -f", "git switch -f lane", "git checkout --force lane",
                  "git switch --discard-changes lane", "git checkout -f -b n",
                  "git switch --force -c n lane", "git checkout -f --detach",
                  "git switch -f --detach lane")
        self.conflict("merge")
        for command in forced:
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x", ".claude/settings.json")
        self.git("merge", "--abort")
        self.write(".claude/skills/x", "edited\n")
        for command in forced:
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        for command in ("git checkout lane", "git checkout -f -- p", "git switch -c n",
                        "git switch -f -c n", "git switch -f --detach"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_a_file_rewritten_with_its_own_content_is_unchanged(self):
        # Hashed, not compared by stat: a new mtime alone doesn't count.
        self.write(".claude/skills/x", "1\n")
        self.allowed("git stash")
        os.chmod(os.path.join(self.proj, ".claude", "skills", "x"), 0o755)
        self.refused("git stash", ".claude/skills/x")

    def test_a_sparse_checkout_s_absent_entries_are_unchanged(self):
        # Skip-worktree entries are in the index but not the worktree; git treats them as
        # unchanged, and a stash or hard reset leaves them out.
        self.git("sparse-checkout", "set", "--no-cone", "/f")
        self.assertFalse(os.path.exists(os.path.join(self.proj, ".claude")))
        self.write("f", "3\n")
        self.allowed("git stash")
        self.allowed("git reset --hard")

    def test_files_compare_as_git_does_with_filemode_and_symlinks_off(self):
        # core.fileMode false: git ignores the exec bit. core.symlinks false: a symlink entry is
        # checked out as a plain file holding the target, and compared by that content.
        os.symlink("target", os.path.join(self.proj, ".claude", "link"))
        self.commit("link")
        os.chmod(os.path.join(self.proj, ".claude", "skills", "x"), 0o755)
        self.git("config", "core.fileMode", "false")
        os.remove(os.path.join(self.proj, ".claude", "link"))
        self.write(".claude/link", "target")
        self.git("config", "core.symlinks", "false")
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.allowed("git stash")
        self.write(".claude/link", "elsewhere")
        self.refused("git stash", ".claude/link")
        self.git("config", "core.symlinks", "true")  # the plain file is a type change now
        self.write(".claude/link", "target")
        self.refused("git stash", ".claude/link")
        self.git("config", "core.fileMode", "true")
        self.refused("git stash", ".claude/skills/x")


class Autostash(Base):
    """An autostash stashes the dirty tree, then hard-resets it, before a rebase or merge writes
    anything; a protected file changed in the worktree then stops it half-applied."""

    def setUp(self):
        super().setUp()
        self.write(".claude/skills/x", "edited\n")

    def test_a_rebase_counts_the_dirty_tree_with_or_without_autostash(self):
        # Without autostash git refuses a dirty tree before writing anything ("cannot rebase:
        # You have unstaged changes"), so counting it always refuses nothing that would apply.
        # An up-to-date rebase stashes too: git creates the autostash before that check.
        for command in ("git rebase --autostash plain", "git rebase plain",
                        "git rebase --autostash main~1",
                        "git -c rebase.autoStash=true rebase plain"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        self.git("config", "rebase.autoStash", "true")
        self.refused("git rebase plain", ".claude/skills/x")

    def test_a_merge_counts_the_dirty_tree_only_with_autostash(self):
        self.allowed("git merge plain")
        self.refused("git merge --autostash plain", ".claude/skills/x")
        self.allowed("git merge --autostash --no-autostash plain")
        self.git("config", "merge.autoStash", "true")
        self.refused("git merge plain", ".claude/skills/x")
        self.allowed("git merge --no-autostash plain")
        # Already up to date: git returns before it stashes (measured with git 2.43).
        self.allowed("git merge main~1")

    def stashes(self, *args):
        """Whether a real git merge says it made an autostash; the merge is then undone."""
        lane = self.git("rev-parse", "HEAD")
        p = subprocess.run(["git", "merge", *args], cwd=self.proj, env=self.genv,
                           capture_output=True, text=True, timeout=30)
        self.git("reset", "-q", "--hard", lane)
        self.write(".claude/skills/x", "edited\n")
        return "Created autostash" in p.stdout + p.stderr

    def test_a_merge_reads_the_branch_s_merge_options_before_its_own(self):
        # git reads branch.<current>.mergeOptions as options ahead of the command line's, and
        # over merge.autoStash.
        self.git("config", "branch.lane.mergeOptions", "--autostash")
        self.refused("git merge plain", ".claude/skills/x")
        self.assertTrue(self.stashes("plain"))
        self.allowed("git merge --no-autostash plain")
        self.assertFalse(self.stashes("--no-autostash", "plain"))
        self.git("config", "merge.autoStash", "true")
        self.git("config", "branch.lane.mergeOptions", "-q --no-autostash")
        self.allowed("git merge plain")
        self.assertFalse(self.stashes("plain"))
        self.git("config", "--unset", "merge.autoStash")
        # Split as git splits it: quotes, and a backslash outside single quotes.
        for options in ('--log "--auto"stash', "-q\t--autos\\tash"):
            with self.subTest(options=options):
                self.git("config", "branch.lane.mergeOptions", options)
                self.refused("git merge plain", ".claude/skills/x")
                self.assertTrue(self.stashes("plain"))
        # One git can't split (it then refuses the merge) counts as an autostash.
        self.git("config", "branch.lane.mergeOptions", "'--no-autostash")
        self.refused("git merge plain", ".claude/skills/x")
        # Another branch's options don't apply.
        self.git("config", "branch.lane.mergeOptions", "-q")
        self.git("config", "branch.plain.mergeOptions", "--autostash")
        self.allowed("git merge plain")
        self.assertFalse(self.stashes("plain"))

    def conflicting(self):
        """Branches u and w off main~1 that conflict on f alone; w is checked out with the
        protected change in its worktree."""
        self.git("checkout", "-q", "--", ".claude/skills/x")
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("switch", "-q", "-c", "w", "main~1")
        w = self.commit("w1", f="w\n")
        self.write(".claude/skills/x", "edited\n")
        return w

    def x(self):
        with open(os.path.join(self.proj, ".claude", "skills", "x")) as f:
            return f.read()

    def test_an_autostash_a_stopped_rebase_holds_counts_when_it_ends(self):
        # The autostash took the protected change out of the worktree; --continue, --skip and
        # --abort apply it back, --quit saves it in the stash list (measured with git 2.43).
        w = self.conflicting()
        for backend in ("--merge", "--apply"):
            with self.subTest(backend=backend):
                self.git("rebase", backend, "--autostash", "u", check=False)
                self.assertEqual(self.x(), "1\n")
                self.write("f", "r\n")
                self.git("add", "f")
                for command in ("git rebase --continue", "git rebase --skip",
                                "git rebase --abort"):
                    self.refused(command, ".claude/skills/x")
                self.git("-c", "core.editor=true", "rebase", "--continue")  # git's own
                self.assertEqual(self.x(), "edited\n")
                self.git("reset", "-q", "--hard", w)
                self.write(".claude/skills/x", "edited\n")
                self.git("rebase", backend, "--autostash", "u", check=False)
                self.allowed("git rebase --quit")
                self.git("rebase", "--quit")  # git's own: the stash list keeps it
                self.assertEqual(self.x(), "1\n")
                self.git("reset", "-q", "--hard", w)
                self.git("stash", "pop")

    def test_a_merge_s_autostash_counts_when_it_ends(self):
        self.conflicting()
        self.git("merge", "--autostash", "u", check=False)
        self.assertEqual(self.x(), "1\n")
        self.write("f", "r\n")
        self.git("add", "f")
        self.refused("git merge --continue", ".claude/skills/x")
        self.refused("git merge --abort", ".claude/skills/x")
        self.allowed("git merge --quit")
        self.git("-c", "core.editor=true", "merge", "--continue")  # git's own
        self.assertEqual(self.x(), "edited\n")

    def test_a_digit_rebase_autostash_names_a_stash_entry(self):
        # git hands the autostash file's text to `git stash apply`, which reads all digits as
        # stash@{N}, not as a branch of that name.
        self.conflicting()
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        self.git("rebase", "--autostash", "u", check=False)
        path = os.path.join(gitdir, "rebase-merge", "autostash")
        with open(path) as f:
            oid = f.read().strip()
        self.git("stash", "store", "-m", "autostash", oid)
        self.git("branch", "0", "HEAD")
        with open(path, "w") as f:
            f.write("0\n")
        self.refused("git rebase --continue", ".claude/skills/x")

    def test_an_autostash_that_won_t_resolve_refuses(self):
        self.conflicting()
        gitdir = self.git("rev-parse", "--absolute-git-dir")
        self.git("merge", "--autostash", "u", check=False)
        with open(os.path.join(gitdir, "MERGE_AUTOSTASH"), "w") as f:
            f.write("garbage\n")
        self.refused("git merge --continue", "MERGE_AUTOSTASH")
        self.git("merge", "--abort")
        self.git("rebase", "--autostash", "u", check=False)
        with open(os.path.join(gitdir, "rebase-merge", "autostash"), "w") as f:
            f.write("garbage\n")
        self.refused("git rebase --continue", "garbage")


class Skip(Base):
    """A --skip first discards the step it stopped on (rebase with a hard reset, the others with
    a reset --merge), so every staged and unmerged path counts, not just the steps left."""

    def both_add_y(self):
        """main and lane each add .claude/y with their own content: replaying lane's commit over
        main stops with `AA .claude/y`, the last step, so no step is left."""
        self.git("switch", "-q", "main")
        self.commit("main-y", **{".claude__y": "main\n"})
        self.git("switch", "-q", "lane")
        self.commit("lane-y", **{".claude__y": "lane\n"})

    def test_a_rebase_skip_over_a_conflicted_protected_path_refuses(self):
        self.both_add_y()
        self.git("rebase", "main", check=False)
        self.assertIn("AA .claude/y", self.git("status", "--porcelain"))
        self.refused("git rebase --skip", ".claude/y")

    def test_a_cherry_pick_skip_over_a_conflicted_protected_path_refuses(self):
        self.both_add_y()
        self.git("cherry-pick", "main", check=False)
        self.refused("git cherry-pick --skip", ".claude/y")

    def test_a_revert_skip_over_a_conflicted_protected_path_refuses(self):
        self.both_add_y()
        added = self.git("rev-parse", "HEAD")
        self.commit("lane-y2", **{".claude__y": "lane2\n"})
        self.git("revert", added, check=False)
        self.refused("git revert --skip", ".claude/y")

    def test_an_am_skip_over_a_conflicted_protected_path_refuses(self):
        self.both_add_y()
        self.mbox("main", "y.mbox")
        self.git("am", "-3", os.path.join(self.tmp, "y.mbox"), check=False)
        self.refused("git am --skip", ".claude/y")

    def test_a_rebase_skip_resets_protected_worktree_changes(self):
        # A rebase --skip is a hard reset: a protected file changed only in the worktree goes
        # back too. The other skips keep worktree-only changes, as a reset --merge does.
        self.git("switch", "-q", "-c", "u", "main~1")
        self.commit("u1", f="u\n")
        self.git("switch", "-q", "-c", "w", "main~1")
        self.commit("w1", f="w\n")
        self.git("rebase", "u", check=False)
        self.write(".claude/skills/x", "edited\n")
        self.refused("git rebase --skip", ".claude/skills/x")


class LargeRepo(Base):
    """Hashing the worktree examines the protected files only, not every tracked one."""

    def test_a_stash_examines_only_the_protected_files(self):
        for k in range(3000):
            self.write(f"bulk/{k // 100}/{k}", f"{k}\n")
        self.commit("bulk")
        self.write(".claude/skills/x", "edited\n")
        self.write("bulk/0/0", "edited\n")
        examined = []
        covers = G.Protected.covers

        def counting(protected, path, rel):
            examined.append(rel)
            return covers(protected, path, rel)

        with mock.patch.object(G.Protected, "covers", counting):
            self.refused("git stash", ".claude/skills/x")
            self.refused("git stash push -- .claude/skills", ".claude/skills/x")
            self.allowed("git stash push -- bulk")
            self.refused("cd .claude && git stash push skills", ".claude/skills/x")
        self.assertFalse([p for p in examined if p.startswith("bulk/")])

    def test_on_macos_a_vscode_dir_at_any_depth_is_listed(self):
        self.commit("vs", **{"sub__.vscode__x": "1\n"})
        self.write("sub/.vscode/x", "edited\n")
        with mock.patch.object(G.sys, "platform", "linux"):
            self.allowed("git stash")
        with mock.patch.object(G.sys, "platform", "darwin"):
            self.refused("git stash", "sub/.vscode/x")

    def test_a_protected_root_above_the_repo_covers_all_of_it(self):
        self.settings({"sandbox": {"filesystem": {"denyWrite": [self.tmp]}}})
        self.write("p", "edited\n")
        self.refused("git stash", "p")


class Bisect(Base):
    """A bisect step checks out a commit; where git picks it, any commit in the range counts."""

    def test_a_start_with_both_ends_checks_out_the_range(self):
        self.refused("git bisect start main main~1", ".claude/skills/x")
        self.refused("git bisect start --term-new fixed --term-old=broke main main~1 -- f",
                     ".claude/skills/x")
        self.allowed("git bisect start plain main~1")
        for command in ("git bisect start main", "git bisect start",
                        "git bisect start --no-checkout main main~1", "git bisect start main f"):
            with self.subTest(command=command):
                self.allowed(command)

    def test_a_step_reads_the_range_from_the_bisect_refs(self):
        self.allowed("git bisect good")  # not bisecting: no bad end yet
        self.git("bisect", "start")
        self.git("bisect", "bad", "main")
        self.allowed("git bisect skip")  # one end only: nothing checked out
        for command in ("git bisect good main~1", "git bisect old main~1",
                        "git bisect good plain"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")
        self.git("bisect", "good", "plain", check=False)
        for command in ("git bisect skip", "git bisect bad main", "git bisect next"):
            with self.subTest(command=command):
                self.refused(command, ".claude/skills/x")

    def test_custom_terms_are_read(self):
        self.git("bisect", "start", "--term-new", "fixed", "--term-old", "broke")
        self.git("bisect", "fixed", "main")
        self.refused("git bisect broke main~1", ".claude/skills/x")

    def test_reset_goes_back_to_where_it_began(self):
        self.allowed("git bisect reset")  # not bisecting
        self.git("bisect", "start")
        self.allowed("git bisect reset")
        self.refused("git bisect reset main", ".claude/skills/x")
        self.git("bisect", "reset")
        self.git("switch", "-q", "main")
        self.git("bisect", "start")
        self.git("switch", "-q", "--detach", "lane")  # as a step would have
        self.refused("git bisect reset", ".claude/skills/x")
        self.refused("git bisect start", ".claude/skills/x")  # a restart goes back too

    def test_a_no_checkout_bisect_writes_nothing(self):
        self.git("bisect", "start", "--no-checkout")
        self.git("bisect", "bad", "main")
        self.allowed("git bisect good main~1")
        self.allowed("git bisect reset main")

    def test_run_and_unknown_steps_refuse_and_reading_ones_pass(self):
        self.assertIn("bisect run", self.refused("git bisect run make"))
        self.assertIn("bisect frob", self.refused("git bisect frob"))
        for command in ("git bisect log", "git bisect visualize", "git bisect view",
                        "git bisect terms", "git bisect"):
            with self.subTest(command=command):
                self.allowed(command)


class WhoRunsSandboxed(Base):
    def test_every_form_with_the_sandbox_off_is_allowed(self):
        for command in PROTECTED_FORMS + ("git pull", "git rebase $X"):
            with self.subTest(command=command):
                self.allowed(command, off=True)

    def test_the_sandbox_off_flag_counts_only_where_no_scope_disables_it(self):
        # sandbox.allowUnsandboxedCommands false, in any scope Claude Code reads, makes it
        # ignore the flag and run the call sandboxed, so the guard judges it.
        project = os.path.join(self.proj, ".claude")
        scopes = {"user": os.path.join(self.home, ".claude", "settings.json"),
                  "managed": os.path.join(self.managed, "managed-settings.json"),
                  "managed.d": os.path.join(self.managed, "managed-settings.d", "a.json"),
                  "project": os.path.join(project, "settings.json"),
                  "local": os.path.join(project, "settings.local.json")}
        for scope, path in scopes.items():
            with self.subTest(scope=scope):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as f:
                    json.dump({"sandbox": {"allowUnsandboxedCommands": False}}, f)
                for off in (True, False):
                    reason = self.refused("git rebase origin/main", ".claude/skills/x", off=off)
                    self.assertIn("own terminal", reason)
                    self.assertNotIn("dangerouslyDisableSandbox: true", reason)
                self.assertIn("own terminal", self.refused("git rebase $X", off=True))
                self.allowed("git status", off=True)
                os.remove(path)
        self.settings({"sandbox": {"allowUnsandboxedCommands": True}})
        self.allowed("git rebase origin/main", off=True)

    def test_an_unreadable_settings_file_judges_a_flagged_call(self):
        self.settings({}, raw="{")
        reason = self.refused("git checkout plain", off=True)
        self.assertIn("settings files can't be read", reason)
        self.assertIn("own terminal", reason)

    def test_a_bare_excluded_pull_is_allowed_and_any_other_pull_refused(self):
        self.settings({"sandbox": {"excludedCommands": ["git pull", "git pull *"]}})
        for command in ("git pull", "  git pull  ", "git pull origin main", "git pull --rebase"):
            with self.subTest(command=command):
                self.allowed(command)
        for command in ("cd x && git pull", "git pull | cat", "git pull 'origin'",
                        "git pull $(echo origin)", "git pull > log", "git fetch; git pull"):
            with self.subTest(command=command):
                self.assertIn("bare `git pull`", self.refused(command))

    def test_with_no_exclusion_a_pull_is_refused(self):
        self.assertIn("bare `git pull`", self.refused("git pull"))

    def test_an_excluded_pattern_covers_a_guarded_command_only_whole(self):
        self.settings({"sandbox": {"excludedCommands": ["git rebase *"]}})
        self.allowed("git rebase main")
        self.refused("git rebase main && git log", ".claude/skills/x")


class Protection(Base):
    def test_a_deny_write_entry_and_an_edit_deny_rule_protect(self):
        self.allowed("git checkout docs")
        docs = os.path.join(self.proj, "docs")
        self.settings({"sandbox": {"filesystem": {"denyWrite": [docs]}}})
        self.refused("git checkout docs", "docs/a")
        self.settings({"permissions": {"deny": [f"Edit(/{docs}/**)"]}})
        self.refused("git checkout docs", "docs/a")
        # A glob protects nothing, as the sandbox reads it.
        self.settings({"sandbox": {"filesystem": {"denyWrite": [self.proj + "/do*"]}}})
        self.allowed("git checkout docs")

    def test_a_project_s_own_deny_write_counts(self):
        os.makedirs(os.path.join(self.proj, ".claude"), exist_ok=True)
        with open(os.path.join(self.proj, ".claude", "settings.local.json"), "w") as f:
            json.dump({"sandbox": {"filesystem": {"denyWrite": ["./docs", self.proj + "/docs"]}}},
                      f)
        self.refused("git checkout docs", "docs/a")

    def test_symlinks_resolve_both_ways(self):
        link = os.path.join(self.tmp, "link")
        os.symlink(self.proj, link)
        # A denyWrite path spelled through a link protects the real dir.
        self.settings({"sandbox": {"filesystem": {"denyWrite": [link + "/docs"]}}})
        self.refused("git checkout docs", "docs/a")
        # A project dir reached through a link: its .claude is the real one.
        self.settings({})
        self.refused("git rebase main", ".claude/skills/x", cwd=link,
                     env=self.env(CLAUDE_PROJECT_DIR=link))

    def test_the_event_cwd_s_root_names_count_and_worktrees_stay_open(self):
        # A writer's worktree under the project's .claude/worktrees: its own .claude is
        # read-only, the rest of it is not.
        wt = os.path.join(self.proj, ".claude", "worktrees", "agent-1")
        self.git("worktree", "add", "-q", "-b", "agent", wt, "lane")
        self.git("update-ref", "refs/heads/plainwt", "plain")
        self.allowed("git checkout plainwt", cwd=wt)
        self.refused("git checkout main", ".claude/skills/x", cwd=wt)

    def test_a_parent_s_dot_claude_counts(self):
        nested = os.path.join(self.proj, "nested")
        os.makedirs(nested)
        self.refused("git rebase main", ".claude/skills/x", cwd=nested,
                     env=self.env(CLAUDE_PROJECT_DIR=nested))

    def test_root_names_from_the_policy_file(self):
        self.git("switch", "-q", "-c", "vs", "lane")
        self.commit("vs1", **{".vscode__tasks.json": "{}\n", ".gitmodules": "", "sub__.idea__x": ""})
        self.git("switch", "-q", "lane")
        reason = self.refused("git checkout vs", ".vscode/tasks.json", ".gitmodules")
        if sys.platform != "darwin":
            self.assertNotIn("sub/.idea/x", reason)

    def test_a_missing_or_broken_policy_file_refuses(self):
        broken = os.path.join(self.tmp, "broken.toml")
        with open(broken, "w") as f:
            f.write("[protect\n")
        empty = os.path.join(self.tmp, "empty.toml")
        with open(empty, "w") as f:
            f.write("[protect]\nroot_write_denied = '.claude'\n")
        for path in (os.path.join(self.tmp, "missing.toml"), broken, empty):
            with self.subTest(path=path), mock.patch.object(G, "POLICY", path):
                self.assertIn("policy file", self.refused("git checkout plain"))
                self.allowed("git status")
        with mock.patch.object(G, "tomllib", None):
            self.assertIn("tomllib", self.refused("git checkout plain"))

    def test_unreadable_settings_refuse(self):
        self.settings({}, raw="{")
        self.assertIn("settings files can't be read", self.refused("git checkout plain"))


class FailClosed(Base):
    def test_what_can_t_be_resolved_or_read_refuses(self):
        cases = {"git rebase nosuch": "`nosuch` doesn't resolve",
                 "git switch nosuch": "`nosuch` doesn't resolve",
                 "git merge": "`@{upstream}` doesn't resolve",
                 "git rebase $X": "expansion", "git rebase $(git merge-base a b)": "expansion",
                 "git -C $D rebase main": "expansion", "D=x; git -C \"$D\" checkout main":
                 "expansion", f"git am < {self.tmp}/main.mbox": "stdin", "git am": "stdin",
                 f"cat {self.tmp}/main.mbox | git am": "stdin", "git am -": "stdin",
                 "git am missing.mbox": "can't read the patch",
                 "git rebase 'unclosed": "can't be parsed",
                 "cd $X && git rebase main": "cd lost track",
                 "git rebase --onto": "takes a value"}
        for command, why in cases.items():
            with self.subTest(command=command):
                self.assertIn(why, self.refused(command))

    def test_a_git_error_refuses(self):
        self.refused("git rebase main", "not a git repository", cwd=self.tmp,
                     env=self.env(CLAUDE_PROJECT_DIR=self.tmp))

    def judge_in_child(self, command):
        """The module's output for command, run as the shim runs it, in a child killed after
        20 s: a read that blocks fails the case rather than hanging the suite."""
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                            "cwd": self.proj, "session_id": "s1"})
        p = subprocess.run([sys.executable, "-I", MODULE], input=event, capture_output=True,
                           text=True, timeout=20,
                           env=dict(self.env(), XDG_STATE_HOME=os.path.join(self.tmp, "state")))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_a_state_file_that_isn_t_a_small_regular_file_refuses(self):
        start = os.path.join(self.git("rev-parse", "--absolute-git-dir"), "BISECT_START")
        os.mkfifo(start)
        self.assertIn("BISECT_START", self.judge_in_child("git bisect reset"))
        os.remove(start)
        os.symlink(os.path.join(self.tmp, "main.mbox"), start)
        self.assertIn("BISECT_START", self.refused("git bisect reset"))
        os.remove(start)
        with open(start, "w") as f:
            f.write("lane\n" + "x" * (64 << 10))
        self.assertIn("BISECT_START", self.refused("git bisect reset"))

    def test_a_patch_that_isn_t_a_regular_file_refuses(self):
        fifo = os.path.join(self.tmp, "fifo.mbox")
        os.mkfifo(fifo)
        self.assertIn("fifo.mbox", self.judge_in_child(f"git am {fifo}"))

    def test_a_protected_fifo_in_the_worktree_counts_as_changed(self):
        x = os.path.join(self.proj, ".claude", "skills", "x")
        os.remove(x)
        os.mkfifo(x)
        self.assertIn(".claude/skills/x", self.judge_in_child("git stash"))

    def test_a_spent_budget_refuses(self):
        with mock.patch.object(G, "BUDGET", 0):
            self.assertIn("ran out of time", self.refused("git checkout plain"))


class Shim(Base):
    def run_hook(self, hook, command, env=None, off=False):
        tool_input = {"command": command, **({"dangerouslyDisableSandbox": True} if off else {})}
        payload = json.dumps({"tool_name": "Bash", "tool_input": tool_input,
                              "cwd": self.proj, "session_id": "s1"})
        env = env or dict(self.env(), XDG_STATE_HOME=os.path.join(self.tmp, "state"))
        return subprocess.run(["bash", hook], input=payload, capture_output=True, text=True,
                              env=env, timeout=30)

    def test_the_shim_denies_by_json_and_logs(self):
        p = self.run_hook(HOOK, "git rebase origin/main")
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(".claude/skills/x", out["permissionDecisionReason"])
        with open(os.path.join(self.tmp, "state", "dotclaude", "git-protected-guard.log")) as f:
            self.assertIn("session=s1", f.read())
        p = self.run_hook(HOOK, "git checkout plain")
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_without_its_module_the_shim_denies_guarded_commands_only(self):
        lone = os.path.join(self.tmp, "lone")
        os.makedirs(lone)
        shutil.copy(HOOK, lone)
        hook = os.path.join(lone, os.path.basename(HOOK))
        for command, denied in (("git rebase main", True), ("cd x && git -C y switch z", True),
                                ("git bisect run x", True), ("git status", False), ("ls", False),
                                ("gitk", False)):
            with self.subTest(command=command):
                p = self.run_hook(hook, command)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(bool(p.stdout), denied, p.stdout)
                if denied:
                    self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]
                                     ["permissionDecision"], "deny")

    def test_without_its_module_the_shim_points_a_flagged_call_to_a_terminal(self):
        # The flag already failed to keep the call out of the sandbox (it reached the shim),
        # so the refusal can't say to set it.
        lone = os.path.join(self.tmp, "lone")
        os.makedirs(lone)
        shutil.copy(HOOK, lone)
        hook = os.path.join(lone, os.path.basename(HOOK))
        for off, want in ((True, "own terminal"), (False, "sandbox off")):
            with self.subTest(off=off):
                p = self.run_hook(hook, "git rebase main", off=off)
                self.assertIn(want, json.loads(p.stdout)["hookSpecificOutput"]
                              ["permissionDecisionReason"])

    def test_the_shim_reads_a_large_event_from_a_socket_in_one_go(self):
        # Claude Code may hand a hook its stdin as a socket, where `$(</dev/stdin)` reads nothing.
        # A byte-at-a-time read of 8 MB there takes about 6 s, past the timeout.
        event = json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": "git checkout plain"},
                            "cwd": self.proj, "session_id": "s1", "pad": "x" * (8 << 20)})
        a, b = socket.socketpair()

        def send():
            a.sendall(event.encode())
            a.shutdown(socket.SHUT_WR)

        # The pool closes last: closing b first ends a send the hook stopped reading.
        with concurrent.futures.ThreadPoolExecutor(1) as pool, a, b:
            pool.submit(send)
            p = subprocess.run(["bash", HOOK], stdin=b, capture_output=True, text=True,
                               env=dict(self.env(), XDG_STATE_HOME=os.path.join(self.tmp, "state")),
                               timeout=4)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_the_shim_reads_a_large_event_from_a_pipe_in_one_go(self):
        # A byte-at-a-time read takes about 1 s per MB on a pipe; 8 MB would pass the timeout.
        payload = json.dumps({"tool_name": "Bash", "session_id": "s1", "cwd": self.proj,
                              "tool_input": {"command": "git checkout plain"},
                              "pad": "x" * (8 << 20)})
        p = subprocess.run(["bash", HOOK], input=payload, capture_output=True, text=True,
                           env=dict(self.env(), XDG_STATE_HOME=os.path.join(self.tmp, "state")),
                           timeout=4)
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_an_empty_event_is_refused(self):
        p = subprocess.run(["bash", HOOK], input="  \n", capture_output=True, text=True,
                           timeout=30)
        self.assertIn('"deny"', p.stdout)


class GitOptions(Base):
    def test_the_hooks_main_level_git_options_equal_the_subagent_policy_s(self):
        # One list in hooks/bash_words.py serves git_call and the excluded guard; the subagent
        # policy keeps its own, read here from its source so the two can't drift apart.
        with open(os.path.join(REPO, "skills", "delegation", "scripts", "subagent-policy")) as f:
            tree = ast.parse(f.read())
        found = {t.id: ast.literal_eval(node.value) for node in ast.walk(tree)
                 if isinstance(node, ast.Assign) for t in node.targets
                 if isinstance(t, ast.Name) and t.id in ("GIT_GLOBAL_VALUE", "GIT_GLOBAL_FLAG")}
        bw = G.load("bash_words")
        self.assertEqual(found, {"GIT_GLOBAL_VALUE": bw.GIT_GLOBAL_VALUE,
                                 "GIT_GLOBAL_FLAG": bw.GIT_GLOBAL_FLAG})

    def test_git_call_reads_each_value_option_and_refuses_an_unknown_one(self):
        bw = G.load("bash_words")
        for args in (["--attr-source", "HEAD", "rebase", "main"],
                     ["--shallow-file", "s", "--no-pager", "rebase", "main"],
                     ["--attr-source=HEAD", "-c", "a=b", "rebase", "main"]):
            with self.subTest(args=args):
                self.assertEqual(bw.git_call(args, [], "/w")[:2], ("rebase", ["main"]))
        with self.assertRaises(bw.Unreadable):
            bw.git_call(["--bogus", "HEAD", "rebase"], [], "/w")

    def test_a_guarded_call_after_any_main_level_option_is_judged(self):
        self.refused("git --attr-source HEAD rebase main", ".claude/skills/x")
        self.refused("git --shallow-file x checkout main", ".claude/skills/x")
        self.assertIn("can't be read", self.refused("git --bogus HEAD rebase main"))


def mountinfo_ro_mounts():
    """Read-only mount points from /proc/self/mountinfo (octal escapes decoded)."""
    out = []
    with open("/proc/self/mountinfo") as f:
        for line in f:
            fields = line.split()
            point = fields[4].encode().decode("unicode_escape").encode("latin-1").decode()
            if fields[5].split(",")[0] == "ro":
                out.append(point)
    return out


class Drift(unittest.TestCase):
    def test_every_read_only_mount_at_the_project_root_is_in_the_policy_list(self):
        # The sandbox mounts its built-in read-only names over the project root (and over a
        # writer's worktree root). policy.toml's root_write_denied must hold each, or a sandboxed
        # git would half-apply over one the guard doesn't know. Runs only inside a Linux
        # sandbox; on macOS the Mac session probes the list by hand.
        if sys.platform != "linux":
            self.skipTest("mountinfo is Linux-only")
        denied, _ = G.policy_names()
        roots = {os.path.realpath(r) for r in (os.environ.get("CLAUDE_PROJECT_DIR"), REPO,
                                               os.getcwd()) if r}
        ro = [p for p in mountinfo_ro_mounts() if any(p.startswith(r + "/") for r in roots)]
        if not ro:
            self.skipTest("not inside a sandbox: no read-only mount at the project root")
        # A settings denyWrite or Edit deny entry mounts read-only too, and the guard reads
        # those from settings, not from the name list: a lane whose install is live (or the
        # main checkout) has its hooks/, tests/ and setup.sh there.
        eg = G.load("excluded_guard")
        settings, _ = eg.load_settings(os.environ, every_scope=True)
        by_settings = G.Protected(os.environ, os.getcwd(), settings, eg).roots
        judged = 0
        for point in ro:
            root = next(r for r in roots if point.startswith(r + "/"))
            rel = os.path.relpath(point, root)
            if rel.startswith(".claude/worktrees/"):
                continue  # a writer's worktree: its own root, judged through REPO or the cwd
            if any(eg.under(point, r) for r in by_settings):
                continue
            judged += 1
            with self.subTest(mount=rel):
                self.assertTrue(rel.split("/")[0] == ".git" or any(
                    rel == n or rel.startswith(n + "/") for n in denied), rel)
        if not judged:  # a settings entry covers the whole root: nothing left to compare
            self.skipTest("every read-only mount at the project root is a settings entry")


if __name__ == "__main__":
    unittest.main()
