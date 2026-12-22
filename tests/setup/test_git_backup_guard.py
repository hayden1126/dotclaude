"""hooks/git-backup-guard.sh: a git command that would lose work held nowhere else is refused with
the command that backs it up, and passes once the backup exists; what can't be told asks.

Each test builds scratch repos under a temp dir. The guard skips file checks for a repo under temp,
so the tests patch its temp roots away, except where that skip is the point. The guard only reads,
so a command under test runs only where a test says so.
"""
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "git-backup-guard.sh")
MODULE = os.path.join(REPO, "hooks", "git_backup_guard.py")
TAG = "[git-backup]"

spec = importlib.util.spec_from_file_location("git_backup_guard", MODULE)
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gbg-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proj = os.path.join(self.tmp, "proj")
        self.genv = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.genv.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x", GIT_COMMITTER_NAME="t",
                         GIT_COMMITTER_EMAIL="t@x", GIT_CONFIG_GLOBAL=os.devnull,
                         GIT_CONFIG_NOSYSTEM="1", XDG_CONFIG_HOME=os.path.join(self.tmp, "xdg"))
        patch = mock.patch.object(B, "temp_roots", lambda: [])
        patch.start()
        self.addCleanup(patch.stop)
        self.gitconfig = os.path.join(self.tmp, "gitconfig")  # the user's own, for the guard
        env = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": self.gitconfig,
                                           "GIT_CONFIG_NOSYSTEM": "1",
                                           "XDG_CONFIG_HOME": self.genv["XDG_CONFIG_HOME"]})
        env.start()
        self.addCleanup(env.stop)
        os.makedirs(self.proj)
        self.git("init", "-q", "-b", "main")
        self.commit("root", f="1\n", g="1\n", d__h="1\n")
        self.git("branch", "merged")
        self.git("switch", "-q", "-c", "feat")
        self.commit("feat1", f="2\n")
        self.git("switch", "-q", "main")

    def git(self, *args, cwd=None):
        p = subprocess.run(["git", *args], cwd=cwd or self.proj, env=self.genv,
                           capture_output=True, text=True, timeout=30)
        if p.returncode:
            raise AssertionError(f"git {' '.join(args)}: {p.stderr}")
        return p.stdout.strip()

    def sh(self, command, cwd=None):
        p = subprocess.run(["bash", "-c", command], cwd=cwd or self.proj, env=self.genv,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, f"{command}: {p.stderr}")

    def write(self, rel, text, cwd=None):
        path = os.path.join(cwd or self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", newline="") as f:
            f.write(text)

    def commit(self, msg, **files):
        for rel, text in files.items():
            self.write(rel.replace("__", "/"), text)
        self.git("add", "-A")
        self.git("commit", "-qm", msg)
        return self.git("rev-parse", "HEAD")

    def judge(self, command, cwd=None, **event):
        return B.judge({"tool_name": "Bash", "tool_input": {"command": command},
                        "cwd": cwd or self.proj, **event})

    def passes(self, command, **kw):
        self.assertIsNone(self.judge(command, **kw), command)

    def asks(self, command, *words, **kw):
        out = self.judge(command, **kw)
        self.assertIsNotNone(out, command)
        self.assertEqual(out[0], "ask", out[1])
        self.assertTrue(out[1].startswith(TAG), out[1])
        for w in words:
            self.assertIn(w, out[1])

    def refused(self, command, **kw):
        """The backup command the refusal names."""
        out = self.judge(command, **kw)
        self.assertIsNotNone(out, command)
        self.assertEqual(out[0], "deny", out[1])
        self.assertTrue(out[1].startswith(TAG), out[1])
        return re.search(r"^    (.+)$", out[1], re.M).group(1)

    def apart(self, command, **kw):
        out = self.judge(command, **kw)
        self.assertIsNotNone(out, command)
        self.assertEqual(out[0], "deny", out[1])
        self.assertIn("call of its own", out[1])

    def refused_until_backed_up(self, command, cwd=None):
        self.sh(self.refused(command, cwd=cwd), cwd=cwd)
        self.passes(command, cwd=cwd)


    def submodule(self):
        lib = os.path.join(self.tmp, "lib")
        self.git("clone", "-q", self.proj, lib)
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add", lib, "sub")
        self.git("commit", "-qm", "sub")


class Refs(Base):
    def test_every_form_that_drops_an_unmerged_commit_is_refused_until_backed_up(self):
        self.git("tag", "t1", "feat")
        self.git("tag", "-am", "note", "t2", "feat")
        for keep, command in (
                ("feat", "git branch -D feat"), ("feat", "git branch -d --force feat"),
                ("feat", "git branch --delete -f feat"), ("feat", "git branch -df feat"),
                ("feat", "git --no-pager branch -D feat"), ("feat", "git branch -f feat main"),
                ("feat", "git branch -M merged feat"), ("feat", "git branch -C merged feat"),
                ("feat", "git switch -C feat"), ("feat", "git switch -C feat main"),
                ("feat", "git checkout -B feat"), ("feat", "git update-ref -d refs/heads/feat"),
                ("t1", "git tag -d t1"), ("t1", "git tag --delete t1"),
                ("t2", "git tag -d t2"), ("t1", "git tag -f t1 main"), ("t1", "git tag -f t1")):
            with self.subTest(command=command):
                # only `keep` holds the commit
                saved = {r: self.git("rev-parse", r) for r in ("feat", "t1", "t2")}
                for r in saved:
                    if r != keep:
                        ns = "heads" if r == "feat" else "tags"
                        self.git("update-ref", "-d", f"refs/{ns}/{r}")
                self.refused_until_backed_up(command)
                for ref in self.git("for-each-ref", "--format=%(refname)",
                                    "refs/backup").split():
                    self.git("update-ref", "-d", ref)
                self.git("update-ref", "refs/heads/feat", saved["feat"])
                self.git("update-ref", "refs/tags/t1", saved["t1"])
                self.git("update-ref", "refs/tags/t2", saved["t2"])

    def test_nothing_lost_passes(self):
        self.git("update-ref", "refs/remotes/origin/feat", "feat")
        for command in ("git branch -D feat", "git branch -D merged", "git branch -f merged feat",
                        "git switch -C merged feat", "git switch -C new", "git checkout -B new",
                        "git branch -D nosuch", "git tag -d nosuch", "git stash drop",
                        "git stash clear"):
            with self.subTest(command=command):
                self.passes(command)

    def test_a_branch_moved_forward_loses_nothing(self):
        self.git("branch", "next", "feat")
        self.git("switch", "-q", "next")
        self.commit("next1", f="3\n")
        self.git("switch", "-q", "main")
        self.git("update-ref", "-d", "refs/heads/feat")
        self.git("branch", "feat", "next~1")
        self.passes("git branch -f feat next")
        ahead = self.git("rev-parse", "next")
        self.git("update-ref", "-d", "refs/heads/next")
        self.passes(f"git branch -f feat {ahead}")  # only the move itself keeps the commit
        self.refused("git branch -f feat main")

    def test_branches_deleted_together_don_t_vouch_for_each_other(self):
        self.git("branch", "twin", "feat")
        self.passes("git branch -D twin")
        self.refused_until_backed_up("git branch -D twin feat")
        self.git("update-ref", "-d", self.git("for-each-ref", "--format=%(refname)",
                                              "refs/backup"))
        self.refused("git branch -D twin && git branch -D feat")

    def test_a_stash_entry_doesn_t_hold_a_branch(self):
        self.git("switch", "-q", "feat")
        self.write("f", "x\n")
        self.git("stash", "-q")
        self.git("switch", "-q", "main")
        self.refused("git branch -D feat")

    def test_stashes(self):
        for text in ("a\n", "b\n"):
            self.write("f", text)
            self.git("stash", "-q")
        for command in ("git stash drop", "git stash drop -q stash@{1}", "git stash drop 1"):
            with self.subTest(command=command):
                self.refused(command)
        self.refused_until_backed_up("git stash clear")  # both entries, in one command
        self.passes("git stash drop stash@{1}")
        self.passes("git stash pop")

    def test_an_old_backup_may_go_and_a_new_one_may_not(self):
        old = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 31 * 86400))  # wall clock
        self.git("update-ref", f"refs/backup/{old}-x", "feat")
        self.git("update-ref", "-d", "refs/heads/feat")
        self.passes(f"git update-ref -d refs/backup/{old}-x")
        new = time.strftime("%Y-%m-%d", time.gmtime())
        self.git("update-ref", f"refs/backup/{new}-x", f"refs/backup/{old}-x")
        self.git("update-ref", "-d", f"refs/backup/{old}-x")
        self.refused(f"git update-ref -d refs/backup/{new}-x")


    def test_words_after_a_double_dash_count(self):
        self.git("tag", "t9", "feat")
        for command in ("git branch -D -- feat", "git branch -f -- feat main"):
            self.git("update-ref", "-d", "refs/tags/t9")
            self.refused(command)
        self.git("tag", "t9", "feat")
        self.git("update-ref", "-d", "refs/heads/feat")
        self.refused("git tag -d -- t9")

    def test_head_and_the_branch_before_are_followed(self):
        self.git("switch", "-q", "feat")
        self.refused("git update-ref -d HEAD")
        self.git("switch", "-q", "main")
        self.refused("git branch -D @{-1}")
        self.refused("git branch -D -")
        self.asks("git branch -D @{-9}")

    def test_a_worktree_added_over_a_branch_counts(self):
        self.refused_until_backed_up("git worktree add -B feat ../x main")
        self.passes("git worktree add -B new ../x main")
        self.passes("git worktree add -b new ../x")

    def test_several_stash_changes_on_one_line_are_sent_apart(self):
        for command in ("git stash && git stash drop", "git stash -u; git stash clear",
                        "git stash drop && git stash drop",
                        "git stash push -m x && git update-ref -d refs/stash",
                        "for i in 1 2; do git stash drop; done"):
            with self.subTest(command=command):
                self.apart(command)
        self.passes("git stash && git stash pop")
        self.passes("git stash list && git stash drop")  # no entry to drop

    def test_deleting_the_stash_ref_drops_every_entry(self):
        for text in ("a\n", "b\n"):
            self.write("f", text)
            self.git("stash", "-q")
        self.assertEqual(self.refused("git update-ref -d refs/stash").count("update-ref"), 2)

    def test_an_old_backup_dropped_on_the_line_vouches_for_nothing(self):
        old = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 31 * 86400))  # wall clock
        self.git("update-ref", f"refs/backup/{old}-x", "feat")
        self.passes("git branch -D feat")
        self.refused(f"git branch -D feat && git update-ref -d refs/backup/{old}-x")

    def test_the_backup_reaches_a_repo_named_by_git_dir(self):
        away = os.path.join(self.tmp, "away")
        os.makedirs(away)
        self.refused_until_backed_up(f"git --git-dir={self.proj}/.git branch -D feat", cwd=away)

    def test_a_head_the_line_moves_first_vouches_for_nothing(self):
        self.git("switch", "-q", "feat")
        for command in ("git switch main && git checkout -B feat",
                        "git switch main; git switch -C feat",
                        "git checkout main && git branch -f feat",
                        "git switch - && git branch -f feat HEAD"):
            with self.subTest(command=command):
                self.refused(command)
        self.asks("git switch merged && git branch -D -", "moves HEAD")
        self.asks("git switch merged && git branch -D @{-1}", "moves HEAD")
        self.refused_until_backed_up("git switch main && git checkout -B feat")
        self.passes("git checkout -- f && git checkout -B feat")
        self.git("switch", "-q", "main")

    def test_a_call_that_may_drop_a_ref_goes_apart_from_a_lossy_one(self):
        self.git("branch", "old", "feat")
        for first in ("git reset --soft main && git commit -qm squash", "git rebase main",
                      "git commit --amend --no-edit", "git pull", "git fetch --prune",
                      "git push origin --delete old", "git remote prune origin",
                      "git branch -m feat new", "git branch -M feat new",
                      "git update-ref refs/heads/feat main", "git merge --abort",
                      "git reflog expire --all", "git gc", "git filter-branch x",
                      "git stash pop", "git nosuchcommand"):
            with self.subTest(first=first):
                self.apart(f"{first} && git branch -D old")
        self.apart("git fetch; git switch -C merged")
        self.apart("git reset main && git branch -f feat @")
        self.apart("git -C d reset --soft main; git tag -f x; git branch -D old")

    def test_a_call_that_keeps_every_ref_may_come_first(self):
        self.git("branch", "old", "feat")
        for first in ("git status", "git log --oneline", "git add -A && git commit -qm x",
                      "git merge feat", "git cherry-pick feat", "git switch feat",
                      "git checkout feat", "git worktree remove ../wt", "git worktree prune",
                      "git worktree list", "git stash", "git stash list", "git stash apply",
                      "git branch", "git branch new", "git branch -d merged", "git tag v1",
                      "git branch -D merged", "git remote -v", "git config user.name",
                      "git reflog", "git -C ../elsewhere reset --hard"):
            with self.subTest(first=first):
                self.passes(f"{first}; git branch -D old")
        other = os.path.join(self.tmp, "other")
        self.git("clone", "-q", self.proj, other)
        self.passes(f"git -C {other} fetch --prune && git branch -D old")
        self.passes("git fetch --prune && git branch -D nosuch")  # nothing to lose
        self.passes("git branch -D old && git fetch --prune")

    def test_a_popped_stash_goes_apart_from_a_discard(self):
        self.apart("git stash pop && git checkout -- f")
        self.apart("git reset feat && git restore f")
        for first in ("git fetch", "git stash apply", "git apply x.patch", "git push"):
            self.passes(f"{first} && git checkout -- f")

    def test_a_ref_the_line_moves_and_then_drops_vouches_for_nothing(self):
        self.refused("git branch -f merged feat && git branch -D merged feat")
        self.refused("git branch -f merged feat && git branch -f merged main && git branch -D feat")
        self.passes("git branch -f merged feat && git branch -D feat")

    def test_an_annotated_tag_s_own_message_is_kept(self):
        self.git("tag", "-am", "release notes", "v1", "main")
        obj = self.git("rev-parse", "v1")
        for command in ("git tag -d v1", "git tag -f v1", "git update-ref -d refs/tags/v1"):
            self.refused(command)
        self.git("tag", "twin", "v1")
        self.passes("git tag -d v1")
        self.refused("git tag -d v1 twin")
        self.git("tag", "-d", "twin")
        self.refused_until_backed_up("git tag -d v1")
        self.git("tag", "-d", "v1")
        self.assertIn(obj, self.git("for-each-ref", "--format=%(objectname)", "refs/backup"))
        self.git("tag", "light", "main")
        self.passes("git tag -d light")

    def test_two_annotated_tags_on_one_commit_need_one_backup_round(self):
        self.git("tag", "-am", "a", "v1", "feat")
        self.git("tag", "-am", "b", "v2", "feat")
        self.assertEqual(self.refused("git tag -d v1 v2").count("update-ref"), 2)
        self.refused_until_backed_up("git tag -d v1 v2")

    def test_refs_are_checked_in_a_bare_repo(self):
        self.commit("config", config="x\n")  # a name the bare repo's own folder holds
        bare = os.path.join(self.tmp, "b.git")
        self.git("clone", "-q", "--bare", self.proj, bare)
        self.passes("git branch -D merged", cwd=bare)
        self.refused_until_backed_up("git branch -D feat", cwd=bare)
        for command in ("git checkout -f", "git checkout merged -- f", "git checkout main -- config"):
            self.passes(command, cwd=bare)  # git fails itself

    def test_an_unmerged_annotated_tag_and_its_branch_go_together_after_one_backup(self):
        self.git("tag", "-am", "note", "v2", "feat")
        saves = self.refused("git tag -d v2 && git branch -D feat")
        self.assertEqual(saves.count("update-ref"), 1)
        self.sh(saves)
        self.passes("git tag -d v2 && git branch -D feat")

    def test_an_odd_name_is_quoted(self):
        self.git("branch", "a;b'c", "feat")
        self.git("update-ref", "-d", "refs/heads/feat")
        self.refused_until_backed_up("git branch -D \"a;b'c\"")


class Files(Base):
    FROM_INDEX = ("git checkout -- f", "git checkout f", "git checkout .", "git restore f",
                  "git restore .", "git restore --worktree -- f", "git -C d checkout -- ../f",
                  "cd d && git restore ../f")
    FROM_TREE = ("git checkout HEAD -- f", "git checkout main f", "git restore -SW f",
                 "git restore --source=HEAD --staged --worktree -- f", "git checkout -f",
                 "git checkout -f merged", "git switch -f merged", "git checkout -f feat",
                 "git switch --discard-changes feat", "git switch --discard feat")

    def test_unsaved_edits_are_refused_until_backed_up(self):
        for command in self.FROM_INDEX + self.FROM_TREE:
            with self.subTest(command=command):
                self.write("f", f"edit for {command}\n")
                self.refused_until_backed_up(command)

    def test_a_clean_tree_and_other_paths_pass(self):
        for command in self.FROM_INDEX + self.FROM_TREE:
            with self.subTest(command=command):
                self.passes(command)
        self.write("g", "edited\n")
        self.passes("git checkout -- f")
        self.passes("git restore d")

    def test_a_touched_file_with_the_same_content_passes(self):
        self.write("f", "1\n")
        os.utime(os.path.join(self.proj, "f"), (1, 1))
        self.passes("git checkout -- f")

    def test_a_same_size_edit_right_after_the_index_is_seen(self):
        # git's racy case: the edit keeps the size and lands in the index's own timestamp tick
        path = os.path.join(self.proj, "f")
        self.write("f", "7\n")
        self.git("add", "f")
        tick = os.stat(path).st_mtime_ns
        self.write("f", "9\n")
        os.utime(path, ns=(tick, tick))
        os.utime(os.path.join(self.proj, ".git", "index"), ns=(tick, tick))
        self.refused("git checkout -- f")

    def test_a_deleted_file_put_back_loses_nothing(self):
        os.unlink(os.path.join(self.proj, "f"))
        self.passes("git checkout -- f")
        self.passes("git checkout -f")

    def test_staged_content_counts_only_when_the_index_is_written(self):
        self.write("f", "staged\n")
        self.git("add", "f")
        self.passes("git checkout -- f")  # the worktree file is the index's
        self.refused_until_backed_up("git checkout HEAD -- f")
        self.write("f", "staged again\n")
        self.git("add", "f")
        self.write("f", "1\n")  # HEAD's content over a staged edit
        self.refused_until_backed_up("git restore -SW f")

    def test_many_edits_and_many_backups_are_checked_in_few_lookups(self):
        for i in range(40):
            self.write(f"m/{i}", "1\n")
        self.commit("many")
        for n in range(20):
            self.write("m/0", f"backup {n}\n")
            self.git("update-ref", f"refs/backup/2999-01-01-{n}", self.git("stash", "create"))
        for i in range(40):
            self.write(f"m/{i}", f"edit {i}\n")
        asked, run = [], B.G.Repo.run

        def count(repo, sub, *args, stdin=None, **kw):
            asked.append(len((stdin or b"").splitlines()))
            return run(repo, sub, *args, stdin=stdin, **kw)
        with mock.patch.object(B.G.Repo, "run", count):
            self.refused("git checkout -f")
        self.assertLess(sum(asked), 1000)  # every path in every backup would be over 1,600
        self.assertLess(len(asked), 25)
        self.refused_until_backed_up("git checkout -f")

    def test_content_split_over_head_and_a_backup_passes(self):
        self.write("f", "worktree\n")
        self.refused_until_backed_up("git checkout -f")
        self.write("f", "1\n")
        self.git("add", "f")
        self.write("f", "worktree\n")  # the index holds HEAD's, the file a backup's
        self.passes("git checkout -f")

    def test_a_later_edit_needs_a_new_backup(self):
        self.write("f", "one\n")
        self.refused_until_backed_up("git checkout -- f")
        self.write("f", "two\n")
        self.refused_until_backed_up("git checkout -- f")

    def test_an_untracked_file_a_tree_would_overwrite_asks(self):
        self.git("switch", "-q", "feat")
        self.commit("feat2", new="tracked\n")
        self.git("switch", "-q", "main")
        self.write("new", "mine\n")
        self.asks("git checkout feat -- new", "new")
        self.asks("git switch -f feat", "new")

    def test_an_untracked_file_where_a_tree_needs_a_folder_asks(self):
        self.git("switch", "-q", "feat")
        self.commit("feat2", new__deep__x="tracked\n")
        self.git("switch", "-q", "main")
        self.passes("git checkout -f feat")
        self.write("new", "mine\n")
        self.asks("git checkout -f feat", "new")
        self.asks("git checkout feat -- new/deep/x", "new")
        os.unlink(os.path.join(self.proj, "new"))
        self.write("new/other", "mine\n")
        self.passes("git checkout -f feat")
        os.symlink("../d", os.path.join(self.proj, "new", "deep"))  # to a folder that exists
        self.asks("git checkout -f feat", "new/deep")

    def test_a_repo_with_no_index_yet_still_guards_untracked_files(self):
        repo = os.path.join(self.tmp, "adopted")
        os.makedirs(repo)
        self.git("init", "-q", cwd=repo)
        self.git("fetch", "-q", self.proj, "feat:refs/remotes/origin/feat", cwd=repo)
        self.passes("git checkout -f -b feat origin/feat", cwd=repo)
        self.write("f", "mine\n", cwd=repo)
        self.asks("git checkout -f -b feat origin/feat", "f", cwd=repo)
        self.asks("git checkout origin/feat -- .", "f", cwd=repo)

    def test_a_file_the_tree_lacks_counts_too(self):
        # git leaves it alone unless the tree has a folder there; which one isn't predicted
        self.write("new", "x\n")
        self.git("add", "new")
        self.refused("git checkout HEAD -- .")
        self.refused("git checkout -f")
        self.refused("git restore --source=HEAD -SW .")
        self.refused_until_backed_up("git checkout --no-overlay HEAD -- .")
        self.passes("git checkout HEAD -- .")

    def test_an_edited_file_the_tree_holds_as_a_folder_is_kept(self):
        self.git("switch", "-q", "-c", "fold")
        self.git("rm", "-q", "g")
        self.commit("fold", g__h="x\n")
        self.git("switch", "-q", "main")
        self.write("g", "mine\n")
        blob = self.git("hash-object", "g")
        self.refused_until_backed_up("git checkout fold -- g")
        self.sh("git checkout fold -- g")
        self.assertTrue(os.path.isdir(os.path.join(self.proj, "g")))
        backup = self.git("for-each-ref", "--format=%(refname)", "refs/backup")
        self.assertEqual(self.git("rev-parse", f"{backup}:g"), blob)

    def test_an_edited_file_in_a_folder_the_tree_holds_as_a_file_is_kept(self):
        self.git("switch", "-q", "-c", "flat")
        self.git("rm", "-q", "d/h")
        self.commit("flat", d="x\n")
        self.git("switch", "-q", "main")
        self.write("d/h", "mine\n")
        self.assertIsNotNone(self.judge("git checkout flat -- d"))

    def test_a_forced_checkout_into_submodules_asks(self):
        self.submodule()
        self.passes("git checkout -f")
        self.asks("git checkout -f --recurse-submodules", "submodule")
        self.git("config", "submodule.recurse", "true")
        self.asks("git checkout -f", "submodule")
        self.passes("git checkout -f --no-recurse-submodules")
        self.git("config", "--unset", "submodule.recurse")
        self.git("config", "--file", self.gitconfig, "submodule.recurse", "true")
        self.asks("git checkout -f", "submodule")

    def test_recreating_a_conflict_over_a_resolution_is_refused_until_backed_up(self):
        self.commit("main2", f="3\n")
        subprocess.run(["git", "merge", "feat"], cwd=self.proj, env=self.genv,
                       capture_output=True)
        self.asks("git checkout -m -- f", "conflict")
        self.write("f", "resolved by hand\n")
        self.git("add", "f")
        self.passes("git checkout -- f")
        for command in ("git checkout -m -- f", "git checkout --conflict=diff3 f",
                        "git restore --merge f"):
            self.refused(command)
        self.refused_until_backed_up("git checkout -m -- f")

    def test_safe_forms_pass_over_a_dirty_tree(self):
        self.write("f", "edited\n")
        for command in ("git switch main", "git switch merged", "git checkout merged",
                        "git switch -c n", "git checkout -b n", "git restore --staged f",
                        "git restore -S .", "git branch -d merged", "git stash", "git stash pop",
                        "git stash push -m x", "git branch", "git tag -l", "git tag v1",
                        "git branch --merged", "git branch -r --no-merged", "git tag --contains",
                        "git branch --merged main", "git branch --points-at",
                        "git branch --show-current", "git status", "echo git branch -D feat",
                        "git commit -m 'git branch -D feat'", "git worktree list", "git checkout"):
            with self.subTest(command=command):
                self.passes(command)

    def test_conflict_sides_are_picked_freely(self):
        self.commit("main2", f="3\n")
        subprocess.run(["git", "merge", "feat"], cwd=self.proj, env=self.genv,
                       capture_output=True)
        self.passes("git checkout --ours f")
        self.passes("git checkout --theirs -- f")
        self.asks("git checkout -f", "conflict")

    def test_where_the_backup_command_would_fail_it_asks(self):
        self.write("g", "edited\n")
        self.git("update-index", "--assume-unchanged", "g")
        self.asks("git checkout -f", "assume-unchanged")
        self.git("update-index", "--no-assume-unchanged", "g")
        self.git("update-index", "--skip-worktree", "g")
        self.asks("git checkout -f", "skip-worktree")
        self.git("update-index", "--no-skip-worktree", "g")
        self.write("n", "new\n")
        self.git("add", "-N", "n")
        self.asks("git checkout -- n", "intent-to-add")
        self.git("rm", "-q", "--cached", "n")
        self.write("g", "1\n")
        self.commit("main2", f="3\n")
        subprocess.run(["git", "merge", "feat"], cwd=self.proj, env=self.genv,
                       capture_output=True)
        self.write("g", "edited\n")
        self.asks("git restore g", "conflict")

    def test_a_repo_with_no_commit_asks_over_an_edit(self):
        repo = os.path.join(self.tmp, "fresh")
        os.makedirs(repo)
        self.git("init", "-q", cwd=repo)
        self.write("f", "1\n", cwd=repo)
        self.git("add", "f", cwd=repo)
        self.passes("git checkout f", cwd=repo)
        self.write("f", "22\n", cwd=repo)
        self.asks("git checkout f", "no commit", cwd=repo)
        self.asks("git checkout .", "no commit", cwd=repo)

    def test_a_file_and_a_folder_that_changed_places_ask(self):
        os.unlink(os.path.join(self.proj, "f"))
        self.write("f/mine", "x\n")
        self.asks("git checkout -- f", "changed places")
        shutil.rmtree(os.path.join(self.proj, "d"))
        self.write("d", "mine\n")
        self.asks("git checkout -- d/h", "changed places")

    def test_a_home_path_is_expanded(self):
        self.write("f", "edited\n")
        with mock.patch.dict(os.environ, {"HOME": self.tmp}):
            self.refused("git restore ~/proj/f")

    def test_a_symlink_to_a_fifo_never_blocks(self):
        os.symlink("nowhere", os.path.join(self.proj, "l"))
        self.git("add", "l")
        self.git("commit", "-qm", "link")
        os.mkfifo(os.path.join(self.tmp, "fifo"))
        os.unlink(os.path.join(self.proj, "l"))
        os.symlink(os.path.join(self.tmp, "fifo"), os.path.join(self.proj, "l"))
        self.refused_until_backed_up("git checkout -- l")

    def test_no_filter_runs_and_a_filtered_file_asks(self):
        ran = os.path.join(self.tmp, "ran")
        self.git("config", "filter.x.clean", f"touch {ran}; cat")
        self.git("config", "core.fsmonitor", f"touch {ran}")
        self.write(".gitattributes", "f filter=x\n")
        self.write("f", "edited\n")
        self.asks("git checkout -- f", "f")
        self.assertFalse(os.path.exists(ran))

    def test_line_endings_ask_only_where_git_converts_them(self):
        png = "\x7fPNG\r\n\x1a\n\0"
        self.commit("png", p=png + "a", t="1\r\n")
        self.write("p", png + "b")
        self.write("t", "2\r\n")
        self.refused("git checkout -- p")
        self.refused("git checkout -- t")
        for text in ("* text=auto\n", "* text\n", "* eol=lf\n", "* crlf\n", "p -text\n"):
            self.write(".gitattributes", text)
            with self.subTest(attributes=text):
                converts = text != "p -text\n"
                (self.asks if converts else self.refused)("git checkout -- t")
                sure = text in ("* text=auto\n", "p -text\n")  # a NUL makes it binary to auto
                (self.refused if sure else self.asks)("git checkout -- p")
        os.unlink(os.path.join(self.proj, ".gitattributes"))
        self.git("config", "--file", self.gitconfig, "core.autocrlf", "input")
        self.asks("git checkout -- t")
        self.refused_until_backed_up("git checkout -- p")

    def test_a_repo_under_temp_skips_file_checks_but_not_refs(self):
        self.write("f", "edited\n")
        with mock.patch.object(B, "temp_roots", lambda: [self.tmp]):
            self.passes("git checkout -- f")
            self.refused("git branch -D feat")


class Worktrees(Base):
    def add(self, rel, *args):
        path = os.path.join(self.tmp, rel)
        self.git("worktree", "add", "-q", *args, path)
        return path

    def test_a_clean_one_passes_and_a_dirty_one_asks(self):
        wt = self.add("wt", "-b", "w")
        self.passes(f"git worktree remove --force {wt}")
        self.passes("git worktree remove -f ../wt")
        self.write("new", "x\n", cwd=wt)
        self.asks(f"git worktree remove --force {wt}", "new")
        self.asks("git worktree remove --force -- ../wt", "new")
        self.asks("git worktree remove -f wt", "new")  # git takes a unique last component
        os.unlink(os.path.join(wt, "new"))
        self.write("f", "x\n", cwd=wt)
        self.asks(f"git worktree remove {wt} --force", "f")
        self.passes(f"git worktree remove {wt}")  # git refuses a dirty one itself

    def test_a_detached_one_with_its_own_commit_is_refused_until_backed_up(self):
        wt = self.add("wt", "--detach")
        self.write("f", "x\n", cwd=wt)
        self.git("commit", "-qam", "loose", cwd=wt)
        self.refused_until_backed_up(f"git worktree remove --force {wt}")

    def test_a_detached_commit_s_branch_rewritten_first_goes_apart(self):
        wt = self.add("wt", "--detach")
        self.git("switch", "-q", "--detach", "feat", cwd=wt)
        self.passes(f"git worktree remove --force {wt}")
        self.apart(f"git branch -m feat x; git worktree remove --force {wt}")

    def test_one_with_an_open_submodule_asks(self):
        self.submodule()
        wt = self.add("wt", "-b", "w")
        self.passes(f"git worktree remove --force {wt}")
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "update", "--init",
                 cwd=wt)
        self.asks(f"git worktree remove --force {wt}", "sub", "submodule")

    def test_one_whose_folder_is_gone_loses_no_files(self):
        wt = self.add("wt", "-b", "w")
        shutil.rmtree(wt)
        self.passes("git worktree remove --force ../wt")
        loose = self.add("loose", "--detach")
        self.write("f", "x\n", cwd=loose)
        self.git("commit", "-qam", "loose", cwd=loose)
        shutil.rmtree(loose)
        self.refused_until_backed_up("git worktree remove --force ../loose")

    def test_throwaway_ones_pass(self):
        agent = self.add("proj/.claude/worktrees/agent-1", "-b", "a1")
        self.write("new", "x\n", cwd=agent)
        self.passes("git worktree remove --force .claude/worktrees/agent-1")
        self.passes('git worktree remove --force "$TMPDIR/x"')
        self.passes('git worktree remove --force ".claude/worktrees/agent-$n"')
        self.asks("git worktree remove --force .claude/worktrees/../../../wt/$n")


class CantTell(Base):
    def test_an_unreadable_name_or_place_asks(self):
        for command in ('git branch -D "$b"', "git branch -D $(git branch --list 'x*')",
                        'git checkout -- "$f"', "git stash drop $n", 'cd "$d" && git restore .',
                        'git worktree remove --force "$w"', "git update-ref --stdin",
                        "git checkout --pathspec-from-file=l", "git branch -D feat{,2}",
                        "git branch -D fea*", "git checkout -- {f,g}", "git restore d/**/h",
                        "git worktree remove --force ../lane-*", "git restore ~other/f",
                        'cd "$d" && git checkout .', 'git -C "$d" checkout ./f'):
            with self.subTest(command=command):
                self.asks(command)

    def test_a_plain_switch_to_a_variable_passes(self):
        self.passes('git switch "$b"')
        self.passes('git checkout "$b"')

    def test_a_repo_the_line_makes_holds_nothing_from_before(self):
        self.passes("git branch -D x", cwd=self.tmp)
        self.passes("git init -q && git add . && git branch -M main", cwd=self.tmp)
        self.passes("git clone u d9 && cd d9 && git checkout v1.2", cwd=self.tmp)

    def test_a_spent_budget_asks(self):
        with mock.patch.object(B, "BUDGET", 0):
            self.asks("git branch -D feat")

    def test_a_subagent_s_call_is_left_to_the_delegation_policy(self):
        self.passes("git branch -D feat", agent_id="a1")

    def test_the_sandbox_flag_changes_nothing(self):
        out = B.judge({"tool_name": "Bash", "cwd": self.proj, "tool_input": {
            "command": "git branch -D feat", "dangerouslyDisableSandbox": True}})
        self.assertEqual(out[0], "deny")


class Shim(Base):
    def run_hook(self, hook, command, raw=None):
        payload = raw if raw is not None else json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": self.proj,
             "session_id": "s1"})
        p = subprocess.run(["bash", hook], input=payload, capture_output=True, text=True,
                           env=dict(self.genv, XDG_STATE_HOME=os.path.join(self.tmp, "state")),
                           timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"] if p.stdout \
            else None

    def test_it_answers_by_json_and_logs(self):
        self.assertEqual(self.run_hook(HOOK, "git branch -D feat"), "deny")
        self.assertIsNone(self.run_hook(HOOK, "git switch main"))
        with open(os.path.join(self.tmp, "state", "dotclaude", "git-backup-guard.log")) as f:
            self.assertIn("deny session=s1", f.read())

    def test_without_its_module_it_asks_for_the_lossy_forms_only(self):
        lone = os.path.join(self.tmp, "lone")
        os.makedirs(lone)
        shutil.copy(HOOK, lone)
        hook = os.path.join(lone, os.path.basename(HOOK))
        for command in ("git branch -D x", "git branch -d --force x", "git tag -d x",
                        "git stash drop", "git stash clear", "git update-ref -d refs/heads/x",
                        "git worktree remove --force x", "git checkout -- f", "git checkout -f",
                        "git switch -C x", "git restore f", "git checkout .",
                        "git checkout HEAD f", "git worktree add -B x ../y", "cd x && git branch -D y"):
            with self.subTest(command=command):
                self.assertEqual(self.run_hook(hook, command), "ask")
        for command in ("git switch main", "git branch", "git tag -l", "git stash pop", "ls",
                        "git worktree list", "git checkout main"):
            with self.subTest(command=command):
                self.assertIsNone(self.run_hook(hook, command))

    def test_a_crash_asks(self):
        with mock.patch.object(B, "judge", side_effect=KeyError("x")), \
                mock.patch("sys.stdin", io.StringIO("{}")), \
                mock.patch("sys.stdout", io.StringIO()) as out, \
                mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp}):
            B.main()
        self.assertIn('"ask"', out.getvalue())

    def test_an_empty_event_is_refused(self):
        self.assertEqual(self.run_hook(HOOK, "", raw=" \n"), "deny")


if __name__ == "__main__":
    unittest.main()
