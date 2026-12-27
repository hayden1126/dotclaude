"""skills/lanes/scripts/lane next: the second checkout a lane builds its next item in while its
queued PR waits for the merge (start, check, adopt, drop), the install-release wait its self-pass
runs on, and the gates that keep that checkout's work from being lost (`lane done`,
handoff-check)."""
import argparse
import contextlib
import errno
import fcntl
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import test_cli  # by module: a class imported by name would have its tests collected here too
from _fixture import DARWIN, HANDOFF_CHECK, LANE, LanesRepo

import lanelib  # on sys.path through _fixture

NEXT = "next-item"


class NextBase(LanesRepo):
    """Lane chart-fix with one commit, chart.txt, pushed: its queued PR."""

    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix")
        self.path = self.lane_path("chart-fix")
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.tree = os.path.join(self.path, ".lane-next", "tree")

    def next(self, *args, cwd=None):
        return self.run_lane("next", *args, cwd=cwd or self.path)

    def started(self, branch=NEXT):
        p = self.next("start", branch)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p

    def merge_queued(self, squash=False):
        """The queued PR merges: origin's main takes chart-fix, as `gh pr merge --merge` would
        (or `--squash`: one new commit, the lane's HEAD in no ancestry of main)."""
        self.git("fetch", "-q", "origin")
        if squash:
            self.git("merge", "-q", "--squash", "origin/chart-fix")
            self.git("commit", "-q", "-m", "chart-fix (#1)")
        else:
            self.git("merge", "-q", "--no-ff", "-m", "Merge chart-fix", "origin/chart-fix")
        self.git("push", "-q", "origin", "main")

    def branch_of(self, cwd):
        return self.git("symbolic-ref", "--short", "HEAD", cwd=cwd).strip()

    def in_process(self, ns: argparse.Namespace, fail_on: str):
        """cmd_next run in this process, its removal failing at the delete of fail_on (a name
        in .lane-next): a removal cut short for real. Returns (rc, say's lines, warn's lines)."""
        lane_mod = test_cli.load_lane_script()
        real = lane_mod.rmtree_writable

        def failing(path):
            if os.path.basename(path) == fail_on:
                raise PermissionError(13, "Permission denied", path)
            return real(path)
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "rmtree_writable", side_effect=failing), \
                    mock.patch.object(lane_mod, "say") as said, \
                    mock.patch.object(lane_mod, "warn") as warned:
                rc = lane_mod.cmd_next(ns)
        finally:
            os.chdir(cwd)
        return (rc, [c.args[0] for c in said.call_args_list],
                [c.args[0] for c in warned.call_args_list])

    def assertRefused(self, p, words):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn(words, p.stderr)


class Start(NextBase):
    def test_start_checks_out_a_new_branch_from_the_base(self):
        p = self.started()
        self.assertIn(f"branch {NEXT}", p.stdout)
        self.assertIn(self.tree, p.stdout)
        self.assertEqual(self.branch_of(self.tree), NEXT)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.tree),
                         self.git("rev-parse", "origin/main"))
        self.assertFalse(os.path.exists(os.path.join(self.tree, "chart.txt")))
        # No registered worktree (the sandbox mounts <common>/worktrees read-only), and nothing
        # in the lane's own status: the lane folder stays on the queued PR.
        self.assertNotIn(".lane-next", self.git("worktree", "list"))
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertEqual(self.branch_of(self.path), "chart-fix")

    def test_a_commit_there_lands_on_the_shared_branch(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.assertEqual(self.git("rev-parse", NEXT), self.git("rev-parse", "HEAD", cwd=self.tree))
        self.assertIn("next.txt", self.git("show", "--name-only", "--format=", NEXT))

    def test_start_copies_the_lanes_worktreeinclude_files(self):
        self.write(os.path.join(self.path, ".env"), "lane-local\n")
        self.write(os.path.join(self.path, ".worktreeinclude"), ".env\n")
        with open(os.path.join(self.common, "info", "exclude"), "a") as f:
            f.write(".env\n.worktreeinclude\n")
        self.started()
        self.assertEqual(self.read(os.path.join(self.tree, ".env")), "lane-local\n")
        # Nothing archives a .lane/ there, unless the lane holds the same file.
        note = os.path.join(".lane", "artifacts", "n.md")
        self.write(os.path.join(self.tree, note), "x")
        p = self.next("drop")
        self.assertRefused(p, "it holds " + note)
        self.assertIn("move it to .lane/artifacts/", p.stderr)  # its place in the lane is taken
        self.write(os.path.join(self.path, note), "x")
        # The copy is the lane's still, so only an edit to it stops a removal.
        self.write(os.path.join(self.tree, ".env"), "edited there\n")
        self.assertRefused(self.next("drop"), ".env (hidden by")
        self.write(os.path.join(self.tree, ".env"), "lane-local\n")
        self.lane("next", "drop", cwd=self.path)

    def test_start_from_the_main_checkout_refuses(self):
        self.assertRefused(self.next("start", NEXT, cwd=self.main), "not a lane")

    def test_a_verb_run_in_the_tree_names_the_lane_folder(self):
        # A session that `cd`s into the tree (Bash's cd moves its cwd) and runs `lane next
        # check` there is told where to run it, not only that the tree is no lane.
        self.started()
        p = self.next("check", cwd=self.tree)
        self.assertRefused(p, f"run `lane` from the lane's folder, {self.path}")
        self.assertIn("chart-fix's .lane-next/tree", p.stderr)

    def test_the_tree_refusal_masks_a_planted_path(self):
        # Sandboxed Bash can write lane.json: a path through a symlink whose name holds an
        # escape sequence still resolves to the lane, and reaches the message masked.
        self.started()
        link = os.path.join(self.tmp, "l\x1b[2J")
        os.symlink(self.path, link)
        record = os.path.join(self.common, "lanes", "chart-fix", "lane.json")
        with open(record) as f:
            data = json.load(f)
        data["path"] = link
        with open(record, "w") as f:
            json.dump(data, f)
        p = self.next("check", cwd=self.tree)
        self.assertRefused(p, "run `lane` from the lane's folder")
        self.assertNotIn("\x1b", p.stderr)

    def test_an_unpushed_head_refuses(self):
        self.commit("more.txt", "x\n", cwd=self.path)
        p = self.next("start", NEXT)
        self.assertRefused(p, "isn't pushed")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_detached_head_refuses(self):
        self.git("checkout", "-q", "--detach", cwd=self.path)
        self.assertRefused(self.next("start", NEXT), "detached")

    def test_a_used_or_bad_name_refuses(self):
        self.git("branch", "old-work")
        self.git("push", "-q", "origin", "main:refs/heads/remote-only")  # origin/remote-only
        for name, words in (("chart-fix", "already a branch"), ("old-work", "already a branch"),
                            ("remote-only", "already a branch"), ("a..b", "bad branch name")):
            with self.subTest(name=name):
                self.assertRefused(self.next("start", name), words)
        self.assertRefused(self.next("start", "--", "-x"), "bad branch name")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_second_start_refuses_while_one_stands(self):
        self.started()
        p = self.next("start", "other-item")
        self.assertRefused(p, f"already has a second checkout (branch {NEXT})")
        self.assertEqual(self.branch_of(self.tree), NEXT)

    def test_a_failed_checkout_leaves_nothing(self):
        # refs/heads/foo blocks refs/heads/foo/bar: git's `checkout -b` fails past the name checks
        self.git("branch", "foo")
        p = self.next("start", "foo/bar")
        self.assertRefused(p, "git checkout failed")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertEqual(self.git("branch", "--list", "foo/bar"), "")

    def test_a_symlinked_next_dir_refuses(self):
        os.symlink(self.tmp, os.path.join(self.path, ".lane-next"))
        self.assertRefused(self.next("start", NEXT), "symlink")


class Check(NextBase):
    def test_disjoint_files_pass(self):
        self.started()
        self.write(os.path.join(self.tree, "next.txt"), "new\n")
        p = self.next("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("no overlap", p.stdout)

    def test_a_file_of_the_queued_pr_overlaps_committed_or_not(self):
        self.started()
        self.write(os.path.join(self.tree, "chart.txt"), "other axis\n")
        p = self.next("check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("chart.txt", p.stdout)
        self.assertIn("stop building until the queued PR merges", p.stdout)
        self.git("add", "chart.txt", cwd=self.tree)
        self.git("commit", "-q", "-m", "wip", cwd=self.tree)
        p = self.next("check")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("chart.txt", p.stdout)

    def test_a_merged_queued_pr_overlaps_nothing(self):
        self.started()
        self.write(os.path.join(self.tree, "chart.txt"), "other axis\n")
        self.merge_queued()
        p = self.next("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("merged", p.stdout)

    def test_a_squash_merged_queued_pr_overlaps_nothing(self):
        self.started()
        self.write(os.path.join(self.tree, "chart.txt"), "other axis\n")
        self.merge_queued(squash=True)
        p = self.next("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("merged", p.stdout)

    def test_no_checkout_refuses(self):
        self.assertRefused(self.next("check"), "no second checkout")


class Adopt(NextBase):
    def built(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)

    def test_before_the_merge_refuses_and_changes_nothing(self):
        self.built()
        p = self.next("adopt")
        self.assertRefused(p, "doesn't hold lane chart-fix's HEAD")
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertTrue(os.path.isdir(self.tree))

    def test_adopt_switches_merges_the_base_and_removes_the_checkout(self):
        self.built()
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.branch_of(self.path), NEXT)
        for name in ("chart.txt", "next.txt"):
            self.assertTrue(os.path.exists(os.path.join(self.path, name)), name)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertIn(f"on branch {NEXT}", p.stdout)

    def test_a_removal_cut_short_says_so_and_drop_finishes_it(self):
        self.built()
        self.merge_queued()
        rc, said, warned = self.in_process(argparse.Namespace(verb="adopt", merged=False),
                                           fail_on="tree")
        self.assertIsNone(rc)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertTrue(any("stopped partway" in w and "`lane next drop` finishes" in w
                            for w in warned), warned)
        self.assertIn(".lane-next's removal cut short", said[-1])
        self.assertNotIn(".lane-next removed", said[-1])
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_squash_or_rebase_merge_counts_as_merged(self):
        self.built()
        self.merge_queued(squash=True)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.branch_of(self.path), NEXT)
        for name in ("chart.txt", "next.txt"):
            self.assertTrue(os.path.exists(os.path.join(self.path, name)), name)

    def test_merged_skips_the_check_a_changed_squash_merge_fails(self):
        # Squashed, then main changed chart.txt's line: merging the lane's HEAD into main would
        # conflict, so the content check can't see the merge.
        self.built()
        self.merge_queued(squash=True)
        self.commit("chart.txt", "axis v2\n")
        self.git("push", "-q", "origin", "main")
        self.assertRefused(self.next("adopt"), "rerun with --merged")
        p = self.next("adopt", "--merged")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "chart.txt")), "axis v2\n")

    def test_a_dirty_checkout_refuses(self):
        self.built()
        self.merge_queued()
        self.write(os.path.join(self.tree, "draft.txt"), "x\n")
        p = self.next("adopt")
        self.assertRefused(p, "draft.txt")
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_dirty_lane_refuses(self):
        self.built()
        self.merge_queued()
        self.write(os.path.join(self.path, "notes.txt"), "x\n")
        p = self.next("adopt")
        self.assertRefused(p, "notes.txt")
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_conflict_with_the_base_is_left_to_resolve(self):
        self.started()
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("README.md", "main's words\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()
        p = self.next("adopt")
        self.assertRefused(p, "conflict")
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertIn("README.md", self.git("diff", "--name-only", "--diff-filter=U",
                                            cwd=self.path))

    def patched(self, ns, **patches):
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), contextlib.ExitStack() as st:
                for name, value in patches.items():
                    st.enter_context(mock.patch.object(lane_mod, name, value(lane_mod)))
                return lane_mod.cmd_next(ns)
        finally:
            os.chdir(cwd)

    def test_a_fetch_during_adopt_changes_neither_parent_nor_tree(self):
        # The base is read once: a sibling's fetch mid-adopt can't make the merge commit claim a
        # base commit whose changes its tree lacks.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        before = self.git("rev-parse", "origin/main", cwd=self.path).strip()

        def late(lane_mod):
            real = lane_mod.unwritable

            def f(top, paths):
                if not os.path.exists(os.path.join(self.main, "late.txt")):
                    self.commit("late.txt", "late\n")
                    self.git("push", "-q", "origin", "main")
                    self.git("fetch", "-q", "origin", cwd=self.path)
                return real(top, paths)
            return f
        self.patched(argparse.Namespace(verb="adopt", merged=False), unwritable=late)
        self.assertEqual(self.git("rev-parse", "HEAD^2", cwd=self.path).strip(), before)
        self.assertFalse(os.path.exists(os.path.join(self.path, "late.txt")))

    def test_a_failed_symbolic_ref_puts_everything_back(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        tip = self.git("rev-parse", NEXT, cwd=self.tree)
        self.merge_queued()
        head = self.git("rev-parse", "HEAD", cwd=self.path)

        def failing(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["symbolic-ref"] and "-m" in args:
                    raise lane_mod.LaneError("git symbolic-ref failed: boom")
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(Exception) as refused:
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=failing)
        self.assertIn("boom", str(refused.exception))
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path), head)
        self.assertEqual(self.git("rev-parse", NEXT, cwd=self.tree), tip)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_failed_symbolic_ref_names_the_undo_for_what_is_left(self):
        # The undo put the branch back, but a file stayed unlike HEAD: the message names the
        # commands for Hayden's terminal, not just "rerun".
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def failing(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["symbolic-ref"] and "-m" in args:
                    raise lane_mod.LaneError("git symbolic-ref failed: boom")
                return real(repo, args, cwd, ok)
            return g

        def left(lane_mod):
            real = lane_mod.move_back
            return lambda repo, added: (real(repo, added), (["chart.txt"], ["next.txt"]))[1]
        with self.assertRaises(Exception) as refused:
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=failing,
                         move_back=left)
        msg = str(refused.exception)
        self.assertIn("don't commit it", msg)
        self.assertIn("restore --no-recurse-submodules --source=HEAD --staged --worktree -- "
                      "':(literal)chart.txt'`", msg)
        self.assertIn("clean -f -- ':(literal)next.txt'`", msg)

    def test_merge_ff_false_makes_a_merge_commit(self):
        self.git("config", "merge.ff", "false")
        self.started()
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD^2", cwd=self.path),
                         self.git("rev-parse", "origin/main", cwd=self.path))
        self.assertEqual(self.git("rev-parse", "ORIG_HEAD", cwd=self.path),
                         self.git("rev-parse", "HEAD^1", cwd=self.path))

    def test_merge_ff_spelled_no_makes_a_merge_commit(self):
        for value in ("no", "off", "0", "False"):
            with self.subTest(value=value):
                self.git("config", "merge.ff", value)
                plan = self.plan_of_a_fast_forward()
                self.assertTrue(plan.merged, value)

    def test_merge_ff_ignores_what_git_cant_read(self):
        # git merge skips a value it can't parse, so the last one it can read wins.
        self.git("config", "--add", "merge.ff", "false")
        self.git("config", "--add", "merge.ff", "maybe")
        self.assertTrue(self.plan_of_a_fast_forward().merged)
        self.git("config", "--unset-all", "merge.ff")
        with open(os.path.join(self.common, "config"), "a") as f:
            f.write("[merge]\n\tff\n")  # no value: git reads it as true
        self.assertFalse(self.plan_of_a_fast_forward().merged)

    def test_merge_ff_reads_numbers_as_git_does(self):
        for value in ("010", "1k", "0x10"):
            with self.subTest(value=value):
                self.git("config", "--unset-all", "merge.ff") if value != "010" else None
                self.git("config", "--add", "merge.ff", "false")
                self.git("config", "--add", "merge.ff", value)  # true, after the false
                self.assertFalse(self.plan_of_a_fast_forward().merged, value)

    def test_merge_ff_reads_spaces_and_bounds_as_git_does(self):
        self.git("config", "merge.ff", "false")
        self.git("config", "--add", "merge.ff", "3g")  # past an int: git skips it
        self.assertTrue(self.plan_of_a_fast_forward().merged)
        self.git("config", "--add", "merge.ff", " 1")  # strtoimax skips the space: true
        self.assertFalse(self.plan_of_a_fast_forward().merged)

    def test_merge_ff_negative_bound_is_gits(self):
        self.git("config", "merge.ff", "false")
        self.git("config", "--add", "merge.ff", "-2147483648")  # git skips it
        self.assertTrue(self.plan_of_a_fast_forward().merged)

    def test_merge_ff_only_with_spaces_is_not_only(self):
        self.git("config", "merge.ff", " only")  # git compares "only" exactly, so ignores it
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def plan_of_a_fast_forward(self):
        if not os.path.isdir(self.tree):
            self.started()
            self.merge_queued()
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True):
                repo = lane_mod.lanes_repo()
                sha = lane_mod.rev(repo, "refs/remotes/origin/main")
                return lane_mod.adopt_plan(repo, NEXT, sha, False, lane_mod.merge_ff(repo))
        finally:
            os.chdir(cwd)

    def test_a_failed_orig_head_write_still_finishes(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def failing(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["update-ref"] and "ORIG_HEAD" in args:
                    return subprocess.CompletedProcess(args, 128, "", "fatal: ORIG_HEAD.lock")
                return real(repo, args, cwd, ok)
            return g
        self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=failing)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_rerun_finishes_an_adopt_cut_short_after_the_move(self):
        # Killed between symbolic-ref and the removal: <b> moved, .lane-next's index holds the
        # old tip. A rerun removes it instead of saying to commit the merge's reverse.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def killed(lane_mod):
            def k(repo):
                raise KeyboardInterrupt
            return k
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False),
                         remove_next_reported=killed)
        self.assertTrue(os.path.isdir(self.tree))
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("finished", p.stdout)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")

    def test_a_rerun_finishes_a_cut_short_move_after_main_moved(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def killed(lane_mod):
            def k(repo):
                raise KeyboardInterrupt
            return k
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False),
                         remove_next_reported=killed)
        self.commit("late.txt", "late\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def kill_at(self, git_verb):
        def killed(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == [git_verb] and "lane next adopt" in args:
                    raise KeyboardInterrupt
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=killed)

    def test_a_rerun_after_a_kill_before_symbolic_ref_finishes(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("symbolic-ref")
        p = self.next("drop")
        self.assertRefused(p, "rerun `lane next adopt`, which finishes or undoes it")
        self.assertNotIn("commit or clear", p.stderr)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_rerun_after_a_kill_before_update_ref_undoes_then_adopts(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        tip = self.git("rev-parse", NEXT, cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        self.assertEqual(self.git("rev-parse", NEXT, cwd=self.path), tip)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertEqual(self.git("rev-parse", "HEAD^1", cwd=self.path), tip)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")

    def test_check_and_drop_refuse_under_a_mark(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        for verb in ("check", "drop"):
            with self.subTest(verb):
                p = self.next(verb)
                self.assertRefused(p, "rerun `lane next adopt`")
                self.assertNotIn("Commit the work", p.stdout + p.stderr)

    def test_work_committed_after_a_cut_short_move_still_finishes(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def killed(lane_mod):
            def k(repo):
                raise KeyboardInterrupt
            return k
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False),
                         remove_next_reported=killed)
        self.commit("x.txt", "x\n", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def kill_before_removal(self):
        def killed(lane_mod):
            def k(repo):
                raise KeyboardInterrupt
            return k
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False),
                         remove_next_reported=killed)

    def test_work_in_the_tree_after_a_cut_short_move_is_never_removed(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_before_removal()
        self.write(os.path.join(self.tree, "wip.txt"), "w\n")
        p = self.next("adopt")
        self.assertRefused(p, "wip.txt")
        self.assertTrue(os.path.exists(os.path.join(self.tree, "wip.txt")))

    def test_hidden_work_in_the_tree_after_a_cut_short_move_is_never_removed(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_before_removal()
        with open(os.path.join(self.common, "info", "exclude"), "a") as f:
            f.write("wip.txt\n")
        self.write(os.path.join(self.tree, "wip.txt"), "w\n")
        p = self.next("adopt")
        self.assertRefused(p, "wip.txt (hidden by")
        self.assertIn("to lane chart-fix's .lane/artifacts/", p.stderr)
        self.assertIn("Never commit there", p.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tree, "wip.txt")))
        os.unlink(os.path.join(self.tree, "wip.txt"))
        self.git("update-index", "--skip-worktree", "next.txt", cwd=self.tree)
        self.write(os.path.join(self.tree, "next.txt"), "an unseen edit\n")
        self.assertRefused(self.next("adopt"), "--no-skip-worktree")
        os.unlink(os.path.join(self.tree, "next.txt"))  # as the refusal says: copied, deleted
        self.lane("next", "adopt", cwd=self.path)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_an_edit_in_the_tree_after_a_cut_short_move_is_redone_not_copied(self):
        # The tree's file is the old tip's, so a copy would drop what the merge brought to it.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_before_removal()
        self.write(os.path.join(self.tree, "next.txt"), "edited late\n")
        p = self.next("adopt")
        self.assertRefused(p, "redo each edit to a tracked file (next.txt) by hand")
        self.assertNotIn("copy each", p.stderr)
        self.git("restore", "next.txt", cwd=self.tree)
        self.lane("next", "adopt", cwd=self.path)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_the_lanes_own_edit_is_never_called_an_old_file(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_before_removal()
        self.commit("x.txt", "x\n", cwd=self.path)
        self.write(os.path.join(self.path, "x.txt"), "mine\n")
        p = self.next("adopt")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("restore --no-recurse-submodules --source=HEAD", p.stderr)
        self.assertIn("x.txt", p.stderr)

    def test_a_commit_made_in_the_tree_after_a_cut_short_move_is_not_finished(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_before_removal()
        self.commit("y.txt", "y\n", cwd=self.tree)  # the merge's reverse rides along
        p = self.next("adopt")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("restore --no-recurse-submodules --source=HEAD", p.stderr)
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_branch_lock_left_by_a_kill_is_named(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        lock = os.path.join(self.common, "refs", "heads", NEXT + ".lock")
        self.write(lock, "")
        self.addCleanup(lambda: os.path.exists(lock) and os.remove(lock))
        p = self.next("adopt")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("moved since adopt read it", p.stderr)
        self.assertIn(".lock", p.stderr)
        self.assertEqual(self.branch_of(self.path), "chart-fix")

    def test_a_kill_mid_switch_is_undone_then_adopted(self):
        # A conflicted merge switches first: a kill after git wrote <b>'s index but before HEAD
        # moved leaves <b>'s files staged on the queued branch, never to be committed there.
        self.started()
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("README.md", "main's words\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()

        def killed(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["switch"]:
                    real(repo, ["read-tree", "-m", "-u", "HEAD", f"refs/heads/{NEXT}"], cwd)
                    raise KeyboardInterrupt
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=killed)
        for verb in ("check", "drop"):
            self.assertNotIn("commit or clear", self.next(verb).stderr)
        p = self.next("adopt")
        self.assertRefused(p, "conflict")  # undone, then adopted as before: the merge conflicts
        self.assertEqual(self.branch_of(self.path), NEXT)

    def test_a_restart_keeps_the_lanes_own_edit_made_after_a_kill(self):
        self.started()
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("README.md", "main's words\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()

        def killed(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["switch"]:
                    raise KeyboardInterrupt
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=killed)
        # chart.txt is a path the switch writes: the edit can't be told from git's, so the undo
        # copies it aside and names it; it is never lost.
        self.write(os.path.join(self.path, "chart.txt"), "my edit\n")
        p = self.next("adopt")
        self.assertIn("kept in", p.stderr)
        kept = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(self.path, ".lane"))
                for f in fs if f == "chart.txt"]
        self.assertEqual([self.read(k) for k in kept], ["my edit\n"])

    def test_a_commit_after_a_cut_short_switch_still_merges(self):
        self.started()
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("other.txt", "o\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()

        def killed(lane_mod):
            def k(*a):
                raise KeyboardInterrupt
            return k
        lane_mod = test_cli.load_lane_script()
        with self.assertRaises(KeyboardInterrupt):  # a switch: force the plan's switch path
            self.patched(argparse.Namespace(verb="adopt", merged=False), adopt_merge=killed,
                         adopt_plan=lambda m: (lambda *a: m.AdoptPlan(
                             False, f"refs/heads/{NEXT}", False, set(), set())))
        self.commit("x.txt", "x\n", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("merged in", p.stdout)
        self.assertTrue(os.path.exists(os.path.join(self.path, "x.txt")))

    def test_a_file_the_target_makes_a_dir_is_the_targets_on_restart(self):
        self.commit("docs.txt", "d\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "origin/main", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.git("rm", "-q", "docs.txt", cwd=self.tree)
        self.commit("docs.txt/a.txt", "a\n", cwd=self.tree) if os.makedirs(
            os.path.join(self.tree, "docs.txt")) is None else None
        self.merge_queued()
        self.kill_at("update-ref")
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_the_lanes_edit_outside_the_move_gets_a_stash_of_its_paths(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        self.write(os.path.join(self.path, "notes.md"), "mine\n")
        p = self.next("adopt")
        self.assertRefused(p, "-- ':(literal)notes.md'")
        self.assertEqual(self.read(os.path.join(self.path, "notes.md")), "mine\n")

    def test_the_printed_stash_takes_only_the_lanes_own_paths(self):
        # n[e]xt.txt is a glob matching next.txt, a path the cut-short move wrote (here cut
        # mid-write): the printed stash reads its paths literally, so it takes the lane's file
        # alone and leaves next.txt for the undo to judge.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        self.write(os.path.join(self.path, "next.txt"), "mo")
        self.write(os.path.join(self.path, "n[e]xt.txt"), "mine\n")
        p = self.next("adopt")
        cmd = next(c for c in p.stderr.split("`") if "stash push" in c)
        self.git(*shlex.split(cmd)[1:], cwd=self.path)
        self.assertEqual(self.read(os.path.join(self.path, "next.txt")), "mo")
        self.assertFalse(os.path.lexists(os.path.join(self.path, "n[e]xt.txt")))

    def in_lane(self, fn):
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True):
                return fn(lane_mod, lane_mod.lanes_repo())
        finally:
            os.chdir(cwd)

    def test_content_is_reads_a_tree_as_a_dir_and_a_gitlink_without_its_object(self):
        self.started()
        os.makedirs(os.path.join(self.path, "d"))
        self.commit("d/a.txt", "a\n", cwd=self.path)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},sub", cwd=self.path)
        self.git("commit", "-qm", "gitlink", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()

        def check(m, repo):
            self.assertTrue(m.content_is(repo, "d", head))
            self.assertFalse(m.content_is(repo, "sub", head))  # no checkout there: not its sha
        self.in_lane(check)

    def test_a_submodule_checkout_the_switch_leaves_is_no_failed_write(self):
        # adopt's switch and read-tree never move a submodule's checkout (it passes
        # --no-recurse-submodules; submodule update does), so a gitlink unlike its checkout is
        # no write git couldn't make.
        self.started()
        sub = os.path.join(self.path, "sub")
        os.makedirs(sub)
        self.git("init", "-q", cwd=sub)
        self.commit("s.txt", "s\n", cwd=sub)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},sub", cwd=self.path)
        self.git("commit", "-qm", "gitlink", cwd=self.path)
        self.assertIn("sub", self.git("status", "--porcelain", cwd=self.path))
        self.assertEqual(self.in_lane(lambda m, repo: m.switch_leftovers(repo, set())), ([], []))

    def test_a_file_left_where_the_index_has_a_submodule_is_stale(self):
        # The status that skips submodules hides a file git couldn't delete at a gitlink path.
        self.started()
        self.commit("sub", "a file\n", cwd=self.path)
        self.git("rm", "-q", "--cached", "sub", cwd=self.path)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},sub", cwd=self.path)
        self.git("commit", "-qm", "gitlink", cwd=self.path)
        self.assertEqual(self.in_lane(lambda m, repo: m.switch_leftovers(repo, set())),
                         (["sub"], []))

    def test_a_submodule_left_where_the_branch_has_a_file_is_moved_first(self):
        # git restore deletes the dir there, the submodule's own .git included (measured).
        self.started()
        sub = os.path.join(self.path, "sub")
        os.makedirs(sub)
        self.git("init", "-q", cwd=sub)

        def heal(m, repo):
            return " then ".join(m.adopt_heal(repo, NEXT, ["chart.txt", "sub"], [], merge=False))
        cmds = self.in_lane(heal)
        self.assertTrue(cmds.startswith("move sub out of the lane"), cmds)
        self.assertIn("restore --no-recurse-submodules --source=HEAD --worktree -- "
                      "':(literal)chart.txt' ':(literal)sub'`", cmds)

    def test_a_repo_nested_in_a_stale_dir_is_moved_first(self):
        # The branch makes lib a file; lib/sub holds a repository the restore would delete.
        self.started()
        os.makedirs(os.path.join(self.path, "lib", "sub"))
        self.git("init", "-q", cwd=os.path.join(self.path, "lib", "sub"))

        def heal(m, repo):
            return " then ".join(m.adopt_heal(repo, NEXT, ["lib"], [], merge=False))
        self.assertTrue(self.in_lane(heal).startswith("move lib out of the lane"))

    def test_a_submodule_at_another_commit_is_not_moved(self):
        # HEAD has a submodule there: the restore leaves its checkout alone.
        self.started()
        sub = os.path.join(self.path, "sub")
        os.makedirs(sub)
        self.git("init", "-q", cwd=sub)
        self.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},sub", cwd=self.path)
        self.git("commit", "-qm", "gitlink", cwd=self.path)

        def heal(m, repo):
            return " then ".join(m.adopt_heal(repo, NEXT, ["sub"], [], merge=False))
        self.assertNotIn("move sub", self.in_lane(heal))

    def test_hand_restore_moves_out_a_dir_the_restore_would_delete(self):
        # Where the source has a file, the restore deletes a dir with all it holds: the lane's
        # own untracked files (which status doesn't even list) or a repository. Where it has a
        # dir or a submodule, nothing is deleted. submodule.recurse would force-move a
        # submodule's checkout: every restore says --no-recurse-submodules.
        self.started()
        for d in ("lib", "tools"):
            os.makedirs(os.path.join(self.path, d))
        self.commit("lib/a.txt", "a\n", cwd=self.path)
        self.commit("tools/t.sh", "t\n", cwd=self.path)  # the branch lacks tools/
        self.write(os.path.join(self.path, "lib", "new.py"), "mine\n")
        self.write(os.path.join(self.path, "tools", "mine.sh"), "mine\n")
        self.write(os.path.join(self.tree, "lib"), "a file now\n")
        self.git("add", "lib", cwd=self.tree)
        self.git("commit", "-qm", "lib is a file", cwd=self.tree)

        def steps(m, repo):
            return m.hand_restore(repo, f"refs/heads/{NEXT}", ["lib", "tools", "chart.txt"],
                                  staged=True)
        got = self.in_lane(steps)
        self.assertEqual(len(got), 2, got)
        self.assertTrue(got[0].startswith("move lib tools out of the lane"), got)
        self.assertIn(f"restore --no-recurse-submodules --source=refs/heads/{NEXT} --staged "
                      "--worktree -- ':(literal)chart.txt' ':(literal)lib' "
                      "':(literal)tools'`", got[1])

    def test_the_undo_steps_run_as_printed(self):
        # A tracked file unlike HEAD and an untracked one the move added: restore refuses a path
        # in neither HEAD nor the index, so the added file gets clean, and the printed commands
        # run (as Hayden would) leave the lane clean.
        # ':odd' is pathspec magic unless the printed git reads paths literally.
        self.started()
        self.write(os.path.join(self.path, ":odd"), "odd\n")
        self.git("--literal-pathspecs", "add", ":odd", cwd=self.path)
        self.git("commit", "-qm", "odd name", cwd=self.path)
        self.write(os.path.join(self.path, "chart.txt"), "stale\n")
        self.write(os.path.join(self.path, ":odd"), "stale\n")
        self.write(os.path.join(self.path, "added.txt"), "from the move\n")
        steps = self.in_lane(lambda m, repo: m.undo_steps(repo, ["chart.txt", ":odd"],
                                                          ["added.txt"]))
        for step in steps:
            cmd = step.split("`")[1]
            p = subprocess.run(shlex.split(cmd), env=self.env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, cmd + "\n" + p.stderr)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertEqual(self.read(os.path.join(self.path, "chart.txt")), "axis\n")
        self.assertEqual(self.read(os.path.join(self.path, ":odd")), "odd\n")

    def test_content_is_reads_the_commits_own_attributes(self):
        self.started()
        self.write(os.path.join(self.path, "w.sh"), "a\r\n")
        self.git("add", "w.sh", cwd=self.path)
        self.git("commit", "-q", "-m", "crlf", cwd=self.path)
        before = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.commit(".gitattributes", "*.sh text\n", cwd=self.path)
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True):
                repo = lane_mod.lanes_repo()
                self.assertTrue(lane_mod.content_is(repo, "w.sh", before))
        finally:
            os.chdir(cwd)

    def test_a_lock_named_on_a_rerun_includes_the_branchs(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        lock = os.path.join(self.common, "refs", "heads", NEXT + ".lock")
        self.write(lock, "")
        self.addCleanup(lambda: os.path.exists(lock) and os.remove(lock))
        p = self.next("adopt")
        self.assertRefused(p, NEXT + ".lock")

    def test_a_rerun_after_the_switch_but_before_the_merge_names_the_merge(self):
        self.started()
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("README.md", "main's words\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()

        def killed(lane_mod):
            def k(repo):
                lane_mod.remove_next(repo)
                raise KeyboardInterrupt
            return k
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False),
                         remove_next_reported=killed)
        p = self.next("adopt")
        self.assertRefused(p, "merge --no-edit refs/remotes/origin/main")

    def test_a_kill_mid_read_tree_is_undone_then_adopted(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()

        def killed(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["read-tree"] and "-m" in args:
                    self.write(os.path.join(self.path, "next.txt"), "mo")  # cut mid-write
                    raise KeyboardInterrupt
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(KeyboardInterrupt):
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=killed)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "next.txt")), "more\n")
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        # What it couldn't tell from the lane's own is kept, never lost.
        kept = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(self.path, ".lane"))
                for f in fs if f == "next.txt"]
        self.assertEqual([self.read(k) for k in kept], ["mo"], p.stdout)

    def test_a_lock_left_by_a_kill_is_named(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.kill_at("update-ref")
        gitdir = self.git("rev-parse", "--absolute-git-dir", cwd=self.path).strip()
        self.write(os.path.join(gitdir, "index.lock"), "")
        self.addCleanup(lambda: os.path.exists(os.path.join(gitdir, "index.lock"))
                        and os.remove(os.path.join(gitdir, "index.lock")))
        p = self.next("adopt")
        self.assertRefused(p, "index.lock")
        self.assertNotIn("commit or clear", p.stderr)

    def test_an_unreadable_mark_names_a_way_out(self):
        self.started()
        self.write(os.path.join(self.path, ".lane-next", "adopting"), "")
        p = self.next("adopt")
        self.assertRefused(p, "rm ")
        self.assertIn("adopting", p.stderr)

    def test_a_detached_lane_refuses_before_writing(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.git("checkout", "-q", "--detach", cwd=self.path)
        p = self.next("adopt")
        self.assertRefused(p, "detached")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next", "adopting")))

    def test_a_failed_put_back_of_the_branch_says_so(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        tip = self.git("rev-parse", NEXT, cwd=self.tree).strip()
        self.merge_queued()

        def failing(lane_mod):
            real = lane_mod.next_git

            def g(repo, args, cwd=None, ok=(0,)):
                if args[:1] == ["symbolic-ref"] and "-m" in args:
                    raise lane_mod.LaneError("git symbolic-ref failed: boom")
                if args[:1] == ["update-ref"] and "lane next adopt: undone" in args:
                    return subprocess.CompletedProcess(args, 1, "", "error: cannot lock ref")
                return real(repo, args, cwd, ok)
            return g
        with self.assertRaises(Exception) as refused:
            self.patched(argparse.Namespace(verb="adopt", merged=False), next_git=failing)
        self.assertNotIn("it was undone", str(refused.exception))
        self.assertIn(f"update-ref refs/heads/{NEXT} {tip}", str(refused.exception))
        # The marker stays: a rerun puts the branch back and adopts.
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD^1", cwd=self.path).strip(), tip)

    def test_an_ignored_file_where_the_result_adds_one_is_overwritten_as_merge_does(self):
        self.commit(".gitignore", "late.txt\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("late.txt", "tracked\n", cwd=self.tree)
        self.merge_queued()
        self.write(os.path.join(self.path, "late.txt"), "mine\n")
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "late.txt")), "tracked\n")

    def test_merge_ff_only_refuses_a_merge_commit(self):
        self.git("config", "merge.ff", "only")
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        p = self.next("adopt")
        self.assertRefused(p, "merge.ff")
        self.assertEqual(self.branch_of(self.path), "chart-fix")

    def test_commit_gpgsign_signs_the_merge(self):
        # commit-tree ignores commit.gpgSign: adopt passes -S, so a failing gpg refuses.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.git("config", "commit.gpgSign", "true")
        self.git("config", "gpg.program", "false")
        head = self.git("rev-parse", "HEAD", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path), head)
        self.assertEqual(self.branch_of(self.path), "chart-fix")

    def test_an_ignored_file_where_the_result_adds_one_survives_a_refused_move(self):
        # read-tree refuses before writing (index.lock held): the undo deletes nothing it
        # didn't write.
        self.commit(".gitignore", "late.txt\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("late.txt", "tracked\n", cwd=self.tree)  # -f not needed: tree lacks the rule
        self.merge_queued()
        self.write(os.path.join(self.path, "late.txt"), "mine\n")
        gitdir = self.git("rev-parse", "--git-dir", cwd=self.path).strip()
        lock = os.path.join(self.path, gitdir, "index.lock")
        self.write(lock, "")
        self.addCleanup(lambda: os.path.exists(lock) and os.remove(lock))
        p = self.next("adopt")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "late.txt")), "mine\n")

    def test_a_branch_with_nothing_of_its_own_fast_forwards(self):
        self.started()
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("fast-forwarded to origin/main", p.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path),
                         self.git("rev-parse", "origin/main", cwd=self.path))
        self.assertEqual(self.branch_of(self.path), NEXT)

    def test_an_ignore_rule_the_queued_pr_adds_lets_adopt_through(self):
        # <b> branched before the rule merged: its switch shows out/ untracked until the merge.
        self.commit(".gitignore", "out/\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.write(os.path.join(self.path, "out", "build.log"), "x")
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "out", "build.log")), "x")

    def test_no_checkout_refuses(self):
        self.merge_queued()
        self.assertRefused(self.next("adopt"), "no second checkout")


class AdoptRefs(NextBase):
    """Refs are sandbox-writable: a tag named like the branch must not change what adopt reads,
    and the commands it prints for Hayden's unsandboxed terminal name full refs."""

    def test_a_tag_named_like_the_branch_reads_as_nothing(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.commit("later.txt", "main moved\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.git("tag", NEXT, "refs/remotes/origin/main", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(subprocess.run(["git", "merge-base", "--is-ancestor",
                                         "refs/remotes/origin/main", "HEAD"],
                                        cwd=self.path).returncode, 0)
        self.assertTrue(os.path.exists(os.path.join(self.path, "next.txt")))


@unittest.skipIf(os.geteuid() == 0, "root writes in a 0555 dir anyway")
class AdoptReadOnly(NextBase):
    """A tracked file in guard/, a dir the lane can't write (the test's 0555 stands in for the
    sandbox's read-only mounts): an adopt whose switch or base merge rewrites it refuses before
    touching anything, so the lane is never left on the new branch with stale files."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.main, "guard"))
        self.commit("guard/check.sh", "v1\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "origin/main", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.guard = os.path.join(self.path, "guard")

    def lock(self):
        os.chmod(self.guard, 0o555)
        self.addCleanup(lambda: os.path.isdir(self.guard) and os.chmod(self.guard, 0o755))

    def assertUntouched(self, head):
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path), head)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertTrue(os.path.isdir(self.tree))
        self.assertEqual(self.read(os.path.join(self.guard, "check.sh")), "v1\n")

    def test_a_switch_that_rewrites_a_read_only_path_refuses_first(self):
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        head = self.git("rev-parse", "HEAD", cwd=self.path)
        self.lock()
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh")
        self.assertIn(f"switch {NEXT}", p.stderr)  # the command to run by hand
        # Full refs: a short name also reads a tag any lane's sandbox can make.
        self.assertIn(f"diff HEAD refs/heads/{NEXT} --", p.stderr)
        self.assertIn("merge --no-edit refs/remotes/origin/main", p.stderr)
        self.assertUntouched(head)

    def test_a_base_merge_that_rewrites_a_read_only_path_refuses_first(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.commit("guard/check.sh", "v2\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path)
        self.lock()
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh")
        self.assertIn("merge --no-edit refs/remotes/origin/main", p.stderr)
        self.assertUntouched(head)

    def test_a_rebase_onto_a_base_that_rewrites_a_read_only_path_refuses_first(self):
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.commit("guard/check.sh", "v2\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path)
        self.lock()
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh")
        self.assertIn("rebase refs/remotes/origin/main", p.stderr)
        self.assertUntouched(head)

    def test_a_switch_git_leaves_stale_refuses_before_the_rebase(self):
        # The check above missed it (patched out here, as macOS's sandbox may): git's switch
        # exits 0 with guard/check.sh at the old blob, and adopt stops there with .lane-next kept.
        # A rebase repo switches first (a clean merge moves directly).
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        msg = self.in_process_adopt()
        self.assertIn("guard/check.sh", msg)
        self.assertIn("restore --no-recurse-submodules --source=HEAD --worktree", msg)
        self.assertIn("then rerun `lane next adopt`", msg)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertTrue(os.path.isdir(self.tree))
        self.assertEqual(self.read(os.path.join(self.guard, "check.sh")), "v1\n")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path),
                         self.git("rev-parse", NEXT, cwd=self.tree))  # nothing rebased
        # A rerun (agents retry) repeats the way out, never "commit" the stale file.
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh is still the old file")
        self.assertIn("restore --no-recurse-submodules --source=HEAD --worktree -- "
                      "':(literal)guard/check.sh'", p.stderr)
        self.assertIn("Don't commit", p.stderr)
        self.assertNotIn("commit or clear", p.stderr)
        # The way out it names: the hand restore heals the file, then a rerun rebases.
        os.chmod(self.guard, 0o755)
        self.git("restore", "--source=HEAD", "--worktree", "--", "guard/check.sh", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("rebased onto", p.stdout)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_file_the_switch_couldnt_create_is_old_not_the_lanes(self):
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("guard/new.sh", "new\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        p = self.next("adopt")
        self.assertNotIn("commit or stash", p.stderr)
        self.assertIn("restore --no-recurse-submodules --source=HEAD --worktree -- "
                      "':(literal)guard/new.sh'", p.stderr)

    def test_a_commit_of_the_stale_file_after_a_switch_refuses(self):
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        self.git("commit", "-qam", "stale", cwd=self.path)  # what the refusal forbids
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh")
        self.assertIn("old", p.stderr)

    def test_a_base_merge_by_hand_after_a_switch_finishes(self):
        # The base brings the queued PR's chart.txt back into the lane, as the old commit had
        # it: that is the merge's result, not a revert of the branch's change.
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        os.chmod(self.guard, 0o755)
        self.git("restore", "--source=HEAD", "--worktree", "--", "guard/check.sh", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "refs/remotes/origin/main", cwd=self.path)
        merged = self.git("rev-parse", "HEAD", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # The base is in already: a rebase now would flatten his merge, so none runs.
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path), merged)
        self.assertEqual(self.read(os.path.join(self.path, "chart.txt")), "axis\n")
        self.assertEqual(self.read(os.path.join(self.guard, "check.sh")), "v2\n")
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_stale_commit_on_a_path_both_change_refuses_before_the_merge(self):
        # The queued PR and the branch both change guard/check.sh, so merging the base into
        # the branch conflicts there. Before any hand merge, a commit of the stale file must
        # still refuse: the base merge would otherwise keep it cleanly, losing the branch's v2.
        self.commit("guard/check.sh", "v1b\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        self.git("commit", "-qam", "stale", cwd=self.path)
        p = self.next("adopt")
        self.assertRefused(p, "guard/check.sh")
        self.assertEqual(self.read(os.path.join(self.guard, "check.sh")), "v1b\n")

    def test_a_hand_merge_resolved_to_the_old_file_refuses(self):
        # Both change guard/check.sh; Hayden heals the switch, merges the base and resolves the
        # conflict to the queued PR's side, exactly the old file: refused, never restored from
        # the merge's tree, which holds the conflict markers there.
        self.commit("guard/check.sh", "v1b\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        os.chmod(self.guard, 0o755)
        self.git("restore", "--source=HEAD", "--worktree", "--", "guard/check.sh", cwd=self.path)
        m = subprocess.run(["git", "merge", "-q", "--no-edit", "refs/remotes/origin/main"],
                           cwd=self.path, env=self.env, capture_output=True, text=True)
        self.assertEqual(m.returncode, 1, m.stdout + m.stderr)  # the conflict
        self.git("checkout", "--theirs", "--", "guard/check.sh", cwd=self.path)
        self.git("commit", "-qam", "resolved", cwd=self.path)
        p = self.next("adopt")
        self.assertRefused(p, "resolve the base merge's conflict in guard/check.sh again")
        self.assertNotIn("restore --no-recurse-submodules --source=", p.stderr)

    def test_a_hand_merge_of_a_newer_base_is_judged_against_it(self):
        # main changes z.txt (z0 to z1) before the branch starts, and reverts that after the
        # adopt read the base. Hayden's hand merge of the newer base brings z0 back, as the old
        # commit had it: the result of that merge, not a revert of the branch's change.
        self.lane("init", "--next-rebase")
        self.commit("z.txt", "z0\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "origin/main", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.commit("z.txt", "z1\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        self.commit("z.txt", "z0\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        os.chmod(self.guard, 0o755)
        self.git("restore", "--source=HEAD", "--worktree", "--", "guard/check.sh", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "refs/remotes/origin/main", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(os.path.join(self.path, "z.txt")), "z0\n")

    def test_a_mode_only_revert_since_the_switch_refuses(self):
        # The branch makes tool.sh executable; a commit since puts the old mode back.
        self.lane("init", "--next-rebase")
        self.commit("tool.sh", "run\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        self.git("merge", "-q", "--no-edit", "origin/main", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        os.chmod(os.path.join(self.tree, "tool.sh"), 0o755)
        self.git("add", "tool.sh", cwd=self.tree)
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        os.chmod(self.guard, 0o755)
        self.git("restore", "--source=HEAD", "--worktree", "--", "guard/check.sh", cwd=self.path)
        os.chmod(os.path.join(self.path, "tool.sh"), 0o644)
        self.git("commit", "-qam", "mode back", cwd=self.path)
        p = self.next("adopt")
        self.assertRefused(p, "tool.sh")
        self.assertIn("restore --no-recurse-submodules --source=", p.stderr)

    def in_process_adopt(self):
        """adopt run in this process with its up-front check patched out (as macOS's sandbox
        may miss a path): returns the LaneError it raised."""
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "unwritable", return_value=[]), \
                    self.assertRaises(lane_mod.LaneError) as refused:
                lane_mod.cmd_next(argparse.Namespace(verb="adopt", merged=False))
        finally:
            os.chdir(cwd)
        return str(refused.exception)

    def test_a_file_the_switch_couldnt_delete_refuses_before_the_rebase(self):
        # git only warns when it can't unlink a file the branch deletes: the index drops it and
        # the file stays, untracked.
        self.lane("init", "--next-rebase")
        self.started()
        self.git("rm", "-q", "guard/check.sh", cwd=self.tree)
        self.git("commit", "-q", "-m", "drop the guard", cwd=self.tree)
        self.merge_queued()
        self.lock()
        msg = self.in_process_adopt()
        self.assertIn("clean -f -- ':(literal)guard/check.sh'", msg)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertTrue(os.path.isdir(self.tree))
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path),
                         self.git("rev-parse", NEXT, cwd=self.tree))  # nothing rebased

    def test_a_read_only_file_the_queued_pr_changed_moves_directly(self):
        # A switch would put guard/check.sh back to the base's old copy and the merge bring the
        # new one again; the direct move writes neither, since HEAD and the result agree on it.
        self.commit("guard/check.sh", "v2\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("merged in origin/main", p.stdout)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertEqual(self.read(os.path.join(self.guard, "check.sh")), "v2\n")
        self.assertEqual(self.read(os.path.join(self.path, "next.txt")), "more\n")
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=self.path).strip(),
                         f"Merge remote-tracking branch 'origin/main' into {NEXT}")
        self.assertEqual(self.git("rev-parse", "HEAD^2", cwd=self.path),
                         self.git("rev-parse", "origin/main", cwd=self.path))
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_direct_move_cut_short_is_undone(self):
        # The check missed guard/check.sh (patched out, as macOS's sandbox may): read-tree stops
        # with some files written, and adopt puts the lane back as it was.
        self.started()
        self.commit("guard/check.sh", "v2\n", cwd=self.tree)
        self.commit("next-a.txt", "a\n", cwd=self.tree)
        tip = self.git("rev-parse", NEXT, cwd=self.tree)
        self.merge_queued()
        head = self.git("rev-parse", "HEAD", cwd=self.path)
        self.lock()
        msg = self.in_process_adopt()
        self.assertIn("it was undone", msg)
        self.assertIn(f"switch {NEXT}", msg)
        self.assertUntouched(head)
        self.assertFalse(os.path.exists(os.path.join(self.path, "next-a.txt")))
        self.assertEqual(self.git("rev-parse", NEXT, cwd=self.tree), tip)

    def test_a_file_the_direct_move_couldnt_delete_leaves_a_way_out(self):
        # read-tree only warns on a delete it can't make; by then <b> has moved. .lane-next and
        # its mark stay until the files match, so the rerun after the hand fix finishes it.
        self.started()
        self.git("rm", "-q", "guard/check.sh", cwd=self.tree)
        self.git("commit", "-q", "-m", "drop the guard", cwd=self.tree)
        tip = self.git("rev-parse", NEXT, cwd=self.tree)
        self.merge_queued()
        self.lock()
        msg = self.in_process_adopt()
        self.assertIn("the move to", msg)
        self.assertIn("clean -f -- ':(literal)guard/check.sh'", msg)
        self.assertIn("Don't commit", msg)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertTrue(os.path.lexists(os.path.join(self.path, ".lane-next", "adopting")))
        os.chmod(self.guard, 0o755)
        self.git("--literal-pathspecs", "clean", "-f", "--", "guard/check.sh", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertEqual(self.git("rev-parse", "ORIG_HEAD", cwd=self.path), tip)

    def test_a_rerun_keeps_an_orig_head_set_since_the_move(self):
        # The lane merged or pulled between the stopped move and the rerun: its ORIG_HEAD, past
        # the move, is what `git reset --hard ORIG_HEAD` should undo to, not <b>'s old tip.
        self.started()
        self.git("rm", "-q", "guard/check.sh", cwd=self.tree)
        self.git("commit", "-q", "-m", "drop the guard", cwd=self.tree)
        self.merge_queued()
        self.lock()
        self.in_process_adopt()
        moved = self.git("rev-parse", "HEAD", cwd=self.path)
        self.git("update-ref", "ORIG_HEAD", "HEAD", cwd=self.path)
        os.chmod(self.guard, 0o755)
        self.git("clean", "-f", "--", "guard/check.sh", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "ORIG_HEAD", cwd=self.path), moved)

    def test_a_rebase_repo_fast_forwards_a_pushed_branch_the_base_holds(self):
        # No commits of its own: the rebase is a fast-forward, which needs no force push.
        self.lane("init", "--next-rebase")
        self.started()
        self.git("push", "-q", "origin", NEXT, cwd=self.tree)
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path),
                         self.git("rev-parse", "refs/remotes/origin/main", cwd=self.path))

    def test_a_read_only_dir_nothing_rewrites_lets_adopt_through(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        self.merge_queued()
        self.lock()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")


class AdoptRebase(NextBase):
    """`lane init --next-rebase`: adopt rebases the next branch onto the base, so the lane's
    history stays linear."""

    def setUp(self):
        super().setUp()
        self.lane("init", "--next-rebase")
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)

    def test_adopt_rebases_onto_the_base(self):
        self.merge_queued()
        self.commit("later.txt", "main moved\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=self.path)
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("rebased onto origin/main", p.stdout)
        self.assertEqual(self.branch_of(self.path), NEXT)
        self.assertEqual(self.git("rev-parse", "HEAD~1", cwd=self.path),
                         self.git("rev-parse", "origin/main", cwd=self.path))
        self.assertEqual(self.git("rev-list", "--merges", "origin/main..HEAD", cwd=self.path), "")
        for name in ("chart.txt", "next.txt", "later.txt"):
            self.assertTrue(os.path.exists(os.path.join(self.path, name)), name)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_branch_on_the_remote_refuses(self):
        self.merge_queued()
        self.git("push", "-q", "origin", NEXT)
        self.git("fetch", "-q", "origin", cwd=self.path)
        p = self.next("adopt")
        self.assertRefused(p, "force push")
        self.assertEqual(self.branch_of(self.path), "chart-fix")
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_conflict_is_left_to_resolve_and_continue(self):
        self.commit("README.md", "next's words\n", cwd=self.tree)
        self.commit("README.md", "main's words\n")
        self.git("push", "-q", "origin", "main")
        self.merge_queued()
        p = self.next("adopt")
        self.assertRefused(p, "git rebase --continue")
        self.assertIn("README.md", p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_off_again_merges(self):
        self.lane("init", "--no-next-rebase")
        self.merge_queued()
        p = self.next("adopt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("merged in", p.stdout)


class Unwritable(unittest.TestCase):
    """The check adopt runs before it touches the lane, on paths read in place."""

    def setUp(self):
        self.lane_mod = test_cli.load_lane_script()
        self.top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.top, True)

    def stuck(self, top, *paths):
        return self.lane_mod.unwritable(top, paths)

    def test_a_device_or_mount_point_is_stuck(self):
        # The sandbox's /dev/null mount over a protected path the repo lacks; a mount point.
        self.assertEqual(self.stuck("/dev", "null"), ["null"])
        self.assertEqual(self.stuck("/dev", "null/inside"), ["null/inside"])
        self.assertEqual(self.stuck("/", "proc"), ["proc"])

    def test_writable_paths_pass(self):
        os.makedirs(os.path.join(self.top, "a"))
        ro_file = os.path.join(self.top, "a", "f.txt")
        with open(ro_file, "w") as f:
            f.write("x")
        os.chmod(ro_file, 0o444)  # git unlinks it: the file's own mode doesn't matter
        self.assertEqual(self.stuck(self.top, "a/f.txt", "a/new.txt", "b/c/new.txt", "new"), [])

    @unittest.skipIf(os.geteuid() == 0, "root writes in a 0555 dir anyway")
    def test_a_link_on_the_way_is_deleted_not_followed(self):
        # HEAD tracks docs -> ro/; the branch makes docs a dir: git unlinks the link and
        # creates docs/ beside it, never writing in ro/.
        ro = os.path.join(self.top, "ro")
        os.makedirs(ro)
        with open(os.path.join(ro, "a.md"), "w") as f:
            f.write("x")
        os.chmod(ro, 0o555)
        self.addCleanup(os.chmod, ro, 0o755)
        os.symlink("ro", os.path.join(self.top, "docs"))
        self.assertEqual(self.stuck(self.top, "docs", "docs/a.md"), [])

    def test_a_file_on_a_read_only_mount_is_stuck(self):
        # The sandbox's read-only bind over a protected file the repo has: statvfs's ST_RDONLY.
        path = os.path.join(self.top, "f.txt")
        with open(path, "w") as f:
            f.write("x")
        real = os.statvfs

        def ro(p):
            v = real(p)
            return mock.Mock(f_flag=v.f_flag | os.ST_RDONLY) if p == path else v
        with mock.patch.object(os, "statvfs", side_effect=ro):
            self.assertEqual(self.stuck(self.top, "f.txt", "other.txt"), ["f.txt"])

    @unittest.skipIf(os.geteuid() == 0, "root writes in a 0555 dir anyway")
    def test_a_read_only_dir_sticks_what_git_writes_in_it(self):
        ro = os.path.join(self.top, "ro")
        os.makedirs(os.path.join(ro, "sub"))
        with open(os.path.join(ro, "f.txt"), "w") as f:
            f.write("x")
        os.chmod(ro, 0o555)
        self.addCleanup(os.chmod, ro, 0o755)
        self.assertEqual(self.stuck(self.top, "ro/f.txt", "ro/new.txt", "ro/f.txt/under",
                                    "ro/deep/new.txt", "ro/sub/new.txt", "ok.txt"),
                         ["ro/deep/new.txt", "ro/f.txt", "ro/f.txt/under", "ro/new.txt"])


class Drop(NextBase):
    def test_drop_removes_a_clean_checkout_and_keeps_its_branch(self):
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
        self.assertIn(f"branch {NEXT} kept", p.stdout)
        self.assertTrue(self.git("rev-parse", "--verify", NEXT).strip())

    def test_a_dirty_checkout_refuses(self):
        self.started()
        self.write(os.path.join(self.tree, "draft.txt"), "x\n")
        self.assertRefused(self.next("drop"), "draft.txt")
        self.assertTrue(os.path.isdir(self.tree))

    def test_a_file_beside_the_tree_refuses(self):
        self.started()
        top = os.path.join(self.path, ".lane-next")
        for name in ("notes.txt", "drafts/a.txt"):
            with self.subTest(name=name):
                self.write(os.path.join(top, name), "x")
                self.assertRefused(self.next("drop"), f"{name} (beside the tree)")
                self.assertTrue(os.path.exists(os.path.join(top, name)))
                os.unlink(os.path.join(top, name))
        os.makedirs(os.path.join(top, ".claude"))  # the sandbox's: an empty dir, a stub
        self.write(os.path.join(top, ".mcp.json"), "")
        os.chmod(os.path.join(top, ".mcp.json"), 0o444)
        self.lane("next", "drop", cwd=self.path)
        self.assertFalse(os.path.lexists(top))

    def test_a_tree_whose_git_is_another_repositorys_refuses_until_it_is_put_back(self):
        # Without its .git, git finds the lane's, where .lane-next/.gitignore hides all of this.
        self.started()
        dotgit = os.path.join(self.tree, ".git")
        named = self.read(dotgit)
        self.write(os.path.join(self.tree, "wip.txt"), "w\n")
        os.unlink(dotgit)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.tree), "")
        for verb in ("drop", "adopt", "check"):
            self.assertRefused(self.next(verb), "another repository: write `gitdir: ")
        self.git("init", "-q", "-b", "main", cwd=self.tree)
        self.git("add", "-A", cwd=self.tree)
        self.git("commit", "-qm", "only here", cwd=self.tree)
        self.assertRefused(self.next("drop"), "move that dir to .lane/artifacts/, write `gitdir: ")
        os.renames(dotgit, os.path.join(self.path, ".lane", "artifacts", ".git"))
        self.write(dotgit, named)  # the line the refusal gives
        self.assertIn(named.strip(), f"gitdir: {os.path.join(self.path, '.lane-next', 'git')}")
        self.assertRefused(self.next("drop"), "wip.txt")
        os.unlink(os.path.join(self.tree, "wip.txt"))
        self.lane("next", "drop", cwd=self.path)

    def test_a_git_file_that_names_another_dir_is_written_over(self):
        # Moved into the lane's folder instead, it would replace the lane's own .git.
        self.started()
        dotgit = os.path.join(self.tree, ".git")
        self.write(dotgit, "gitdir: /nowhere\n")
        p = self.next("drop")
        self.assertRefused(p, "another repository: write `gitdir: ")
        self.write(dotgit, p.stderr.split("write `")[1].split("`")[0])
        self.lane("next", "drop", cwd=self.path)

    def test_a_detached_tree_is_told_to_go_back_to_its_branch(self):
        self.started()
        self.git("checkout", "-q", "--detach", cwd=self.tree)
        p = self.next("drop")
        self.assertRefused(p, "finish or abort the rebase or bisect")
        self.assertIn("`git branch <name>` what was committed there", p.stderr)
        self.git("switch", "-q", NEXT, cwd=self.tree)
        self.lane("next", "drop", cwd=self.path)

    def test_a_start_cut_short_before_its_branch_is_told_what_clears_it(self):
        lane_mod = test_cli.load_lane_script()
        real = lane_mod.next_git

        def killed(repo, args, *a, **kw):
            if args[:1] == ["read-tree"]:
                os._exit(9)  # as SIGKILL: no cleanup runs
            return real(repo, args, *a, **kw)
        if not (pid := os.fork()):
            try:
                os.chdir(self.path)
                os.environ.clear()
                os.environ.update(self.env)
                lane_mod.next_git = killed
                lane_mod.cmd_next(argparse.Namespace(verb="start", branch=NEXT))
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 9)
        self.assertRefused(self.next("start", NEXT), "was cut short: delete .lane-next")
        shutil.rmtree(os.path.join(self.path, ".lane-next"))
        self.started()

    def test_a_submodule_with_an_odd_name_and_its_own_git_dir_refuses(self):
        self.started()
        for name in ("m\u00f3dulo", 'ta\tb"q'):
            with self.subTest(name=name):
                sub = os.path.join(self.tree, name)
                self.git("init", "-q", "-b", "main", sub, cwd=self.tmp)
                self.commit("f.txt", "only here\n", cwd=sub)
                self.git("add", name, cwd=self.tree)
                self.git("commit", "-qm", "add it", cwd=self.tree)
                self.assertEqual(self.git("status", "--porcelain", cwd=self.tree), "")
                self.assertRefused(self.next("drop"), "(a submodule's")
                shutil.rmtree(sub)
                os.mkdir(sub)

    def test_a_checkout_whose_tree_is_gone_says_what_clears_it(self):
        self.started()
        shutil.rmtree(self.tree)
        self.assertRefused(self.next("drop"), "then delete that dir; branch")
        shutil.rmtree(os.path.join(self.path, ".lane-next"))
        self.started("other-next")
        self.assertTrue(self.git("rev-parse", "--verify", NEXT).strip())

    def test_a_tracked_name_that_is_not_utf8_stops_no_drop(self):
        with open(os.path.join(os.fsencode(self.path), b"caf\xe9.txt"), "w") as f:
            f.write("x")
        self.git("add", "-A", cwd=self.path)
        self.git("commit", "-qm", "odd name", cwd=self.path)
        self.git("push", "-q", "origin", "HEAD:main", "HEAD", cwd=self.path)
        self.git("fetch", "-q", "origin")
        self.started()
        self.assertTrue(os.path.exists(os.path.join(os.fsencode(self.tree), b"caf\xe9.txt")))
        self.lane("next", "drop", cwd=self.path)

    def test_a_git_dir_in_the_environment_never_answers_for_the_tree(self):
        self.started()
        with open(os.path.join(self.common, "info", "exclude"), "a") as f:
            f.write("wip.txt\n")
        self.write(os.path.join(self.tree, "wip.txt"), "w\n")
        self.env["GIT_DIR"] = self.git("rev-parse", "--absolute-git-dir", cwd=self.path).strip()
        self.env["GIT_WORK_TREE"] = self.path
        self.assertRefused(self.next("drop"), "wip.txt")

    def test_a_submodule_checked_out_in_the_tree_refuses_until_it_is_emptied(self):
        self.started()
        sub = os.path.join(self.tmp, "sub")
        self.git("init", "-q", "-b", "main", sub, cwd=self.tmp)
        self.commit("f.txt", "sub\n", cwd=sub)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "s",
                 cwd=self.tree)
        self.commit("f.txt", "only here\n", cwd=os.path.join(self.tree, "s"))
        self.git("add", "s", cwd=self.tree)
        self.git("commit", "-qm", "add s", cwd=self.tree)
        self.assertEqual(self.git("status", "--porcelain", cwd=self.tree), "")
        modules = os.path.join(self.path, ".lane-next", "git", "modules")
        self.assertRefused(self.next("drop"), ": s (a submodule's")
        self.assertTrue(os.path.isdir(modules), "its commits are in the dir that would go")
        shutil.rmtree(os.path.join(self.tree, "s"))
        os.mkdir(os.path.join(self.tree, "s"))
        self.assertRefused(self.next("drop"), "git/modules (a submodule's")
        shutil.rmtree(modules)
        self.lane("next", "drop", cwd=self.path)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    @unittest.skipIf(os.geteuid() == 0, "root deletes in a 0555 dir anyway")
    def test_a_read_only_dir_in_the_checkout_is_removed_too(self):
        # A Go module cache is 0555: a plain rmtree fails in it and stops the removal partway.
        self.started()
        os.makedirs(os.path.join(self.tree, "cache", "pkg"))
        self.commit("cache/pkg/mod.txt", "v1\n", cwd=self.tree)
        ro = os.path.join(self.tree, "cache", "pkg")
        os.chmod(ro, 0o555)
        self.addCleanup(lambda: os.path.isdir(ro) and os.chmod(ro, 0o755))
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))

    def test_a_cut_short_removal_refuses_the_rest_and_drop_finishes_it(self):
        # The mark goes in before the first delete: a removal killed after its git/ went leaves
        # a dir naming no branch, which only the mark tells apart from a hand-broken one.
        self.started()
        self.commit("next.txt", "more\n", cwd=self.tree)
        top = os.path.join(self.path, ".lane-next")
        self.write(os.path.join(top, "removing"), "")
        shutil.rmtree(os.path.join(top, "git"))
        for verb in (("check",), ("adopt",), ("start", "other-next")):
            self.assertRefused(self.next(*verb), "cut short: `lane next drop` finishes it")
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("cut-short removal of .lane-next finished", p.stdout)
        self.assertFalse(os.path.lexists(top))
        self.assertTrue(self.git("rev-parse", "--verify", NEXT).strip())

    def test_a_removal_that_fails_partway_leaves_the_mark_for_drop(self):
        self.started()
        top = os.path.join(self.path, ".lane-next")
        with self.assertRaises(PermissionError):  # drop lets it out: lane's main reports it
            self.in_process(argparse.Namespace(verb="drop"), fail_on="tree")
        self.assertTrue(os.path.isfile(os.path.join(top, "removing")))
        self.assertTrue(os.path.isfile(os.path.join(top, ".gitignore")))  # still hidden
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(os.path.lexists(top))

    def test_a_file_git_status_does_not_show_keeps_the_checkout(self):
        self.started()
        with open(os.path.join(self.common, "info", "exclude"), "a") as f:
            f.write("notes.txt\n")
        self.write(os.path.join(self.tree, "notes.txt"), "x")
        self.assertRefused(self.next("drop"), "notes.txt")
        self.merge_queued()
        self.assertRefused(self.next("adopt"), "notes.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "notes.txt")))
        os.unlink(os.path.join(self.tree, "notes.txt"))
        self.assertEqual(self.next("drop").returncode, 0)

    def test_a_dir_where_the_mark_or_gitignore_goes_is_removed_too(self):
        # A dir named `removing` takes no mark, and one named .gitignore would stay for good.
        for name in ("removing", ".gitignore"):
            with self.subTest(name):
                self.started()
                path = os.path.join(self.path, ".lane-next", name)
                if os.path.lexists(path):
                    os.remove(path)
                os.makedirs(os.path.join(path, "inner"))
                p = self.next("drop")
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertFalse(os.path.lexists(os.path.join(self.path, ".lane-next")))
                self.git("branch", "-q", "-D", NEXT)

    def test_an_empty_leftover_dir_is_no_checkout(self):
        # It holds no work, whoever left it: a kill at the last step, or the sandbox, which
        # makes it again on each command of a session it once protected the checkout for.
        top = os.path.join(self.path, ".lane-next")
        os.makedirs(top)
        self.assertRefused(self.next("check"), "has no second checkout")
        self.assertRefused(self.next("adopt"), "has no second checkout to adopt")
        p = self.next("drop")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("no second checkout here", p.stdout)
        self.assertFalse(os.path.lexists(top))
        os.makedirs(os.path.join(top, ".claude"), mode=0o700)
        self.write(os.path.join(top, ".mcp.json"), "")  # the stub as a mount leaves it
        os.chmod(os.path.join(top, ".mcp.json"), 0o444)
        self.started()  # and start builds over it
        self.assertTrue(os.path.isdir(self.tree))

    def test_any_file_of_ones_own_makes_it_a_checkout_again(self):
        top = os.path.join(self.path, ".lane-next")
        for rel, text in (("notes.txt", ""), ("tree/notes.txt", "x"), (".mcp.json", "{}")):
            with self.subTest(rel):
                self.write(os.path.join(top, rel), text)
                self.assertFalse(lanelib.next_gone(self.path))
                p = self.next("start", "other-next")
                self.assertRefused(p, f"holds .lane-next/{rel}: move")
                shutil.rmtree(top)
        os.makedirs(top)
        os.symlink(self.tmp, os.path.join(top, "tree"))
        self.assertFalse(lanelib.next_gone(self.path))

    def test_start_never_deletes_what_another_start_makes_meanwhile(self):
        top = os.path.join(self.path, ".lane-next")
        os.makedirs(top)
        lane_mod = test_cli.load_lane_script()
        real = lane_mod.clear_gone

        def after_the_other(repo):
            self.write(os.path.join(self.tree, "work.txt"), "the other start's\n")
            return real(repo)
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "clear_gone", after_the_other), \
                    self.assertRaisesRegex(lane_mod.LaneError, "was made just now"):
                lane_mod.cmd_next(argparse.Namespace(verb="start", branch=NEXT))
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isfile(os.path.join(self.tree, "work.txt")))

    @contextlib.contextmanager
    def sandbox(self, *mounts):
        """The Bash sandbox's mounts: no path ending in one of mounts can be deleted here."""
        def busy(real):
            def delete(path, *args, dir_fd=None, **kw):
                full = os.path.join(os.readlink(f"/proc/self/fd/{dir_fd}"), path) \
                    if dir_fd is not None else path
                if full.endswith(tuple("/.lane-next" + m for m in mounts)):
                    raise OSError(errno.EBUSY, "Device or resource busy", full)
                return real(path, *args, dir_fd=dir_fd, **kw)
            return delete
        with mock.patch.object(os, "unlink", busy(os.unlink)), \
                mock.patch.object(os, "rmdir", busy(os.rmdir)):
            yield

    @unittest.skipIf(DARWIN, "macOS's sandbox mounts nothing")
    def test_what_the_sandbox_holds_is_left_and_counts_as_gone(self):
        self.started()
        top = os.path.join(self.path, ".lane-next")
        os.makedirs(os.path.join(top, ".claude"), mode=0o700)
        self.write(os.path.join(self.tree, "big.txt"), "x")
        self.git("add", "big.txt", cwd=self.tree)
        self.git("commit", "-qm", "more", cwd=self.tree)
        with self.sandbox("/.claude", "/tree/.git"):  # a stub's dir, and a file it binds
            rc, said, warned = self.in_process(argparse.Namespace(verb="drop"), fail_on=None)
        self.assertEqual((rc, warned), (None, []))
        self.assertIn("sandbox holds", said[-1])
        left = sorted(os.path.relpath(os.path.join(r, n), top)
                      for r, _, names in os.walk(top) for n in names)
        self.assertEqual(left, [".gitignore", "removed", "tree/.git"])
        self.assertEqual(self.git("status", "--porcelain", cwd=self.path), "")
        self.assertTrue(lanelib.next_gone(self.path))
        self.assertFalse(lanelib.next_removing(self.path))
        self.write(os.path.join(self.tree, "late.txt"), "written there since\n")
        self.assertIn("holds .lane-next/tree/late.txt: move that one to .lane/artifacts/, or "
                      "delete it, and nothing else", lanelib.next_no_branch(self.path))
        os.unlink(os.path.join(self.tree, "late.txt"))  # and what is held counts as none again
        self.assertTrue(lanelib.next_gone(self.path))
        self.started("other-next")  # a new session's sandbox holds nothing: start clears it
        self.assertEqual(self.branch_of(self.tree), "other-next")

    @unittest.skipIf(DARWIN, "macOS's sandbox mounts nothing")
    def test_start_says_when_the_sandbox_holds_the_dir(self):
        os.makedirs(os.path.join(self.path, ".lane-next"))
        with self.sandbox(""), self.assertRaisesRegex(Exception, "until the session ends"):
            self.in_process(argparse.Namespace(verb="start", branch=NEXT), fail_on=None)
        self.assertEqual(self.git("branch", "--list", NEXT), "")

    def test_a_hand_broken_checkout_with_no_mark_still_refuses(self):
        self.started()
        shutil.rmtree(os.path.join(self.path, ".lane-next", "git"))
        p = self.next("drop")
        self.assertRefused(p, "names no branch, and holds .lane-next/tree/")
        self.assertIn("then delete .lane-next", p.stderr)
        self.assertTrue(os.path.isdir(self.tree))
        shutil.rmtree(os.path.join(self.path, ".lane-next"))
        self.started("other-next")


class WaitRelease(NextBase):
    def hold(self):
        """setup.sh's install from the lane: a link under ~/.claude into it."""
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks, exist_ok=True)
        self.link = os.path.join(hooks, "lane-identity.sh")
        os.symlink(os.path.join(self.path, "hooks", "lane-identity.sh"), self.link)

    def test_no_hold_exits_at_once(self):
        p = self.next("wait-release", "--every", "0.1", "--timeout", "5")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("holds no install", p.stdout)

    def test_it_waits_until_the_hold_goes(self):
        self.hold()
        p = subprocess.Popen([sys.executable, LANE, "next", "wait-release", "--every", "0.1",
                              "--timeout", "30"], cwd=self.path, env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(p.kill)
        time.sleep(1)
        self.assertIsNone(p.poll(), "it exited while the install was held")
        os.remove(self.link)
        out, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertIn("released", out)

    def test_another_lanes_hold_waits_too(self):
        # A fresh session would start on lane other's unmerged install; the lead's reinstall from
        # main releases every hold.
        self.lane("new", "other")
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks, exist_ok=True)
        link = os.path.join(hooks, "lane-identity.sh")
        os.symlink(os.path.join(self.lane_path("other"), "hooks", "lane-identity.sh"), link)
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("lane other holds the install", p.stderr)
        self.assertNotIn("holds the install (", p.stderr)  # a lane of this repo: no reason
        os.remove(link)
        p = self.next("wait-release", "--every", "0.1", "--timeout", "5")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def dotclaude_lane_holds(self):
        """A separate dotclaude clone's lane holds the install: a link under ~/.claude into a
        linked worktree whose root has install-state.py and setup.sh (install-state.py's
        holders() counts it for every repo, so setup.sh refuses a stray clone)."""
        repo, wt = os.path.join(self.tmp, "dotclaude2"), os.path.join(self.tmp, "dotclaude2-wt")
        self.git("init", "-q", "-b", "main", repo, cwd=self.tmp)
        for rel in ("install-state.py", "setup.sh", "hooks/a.sh"):
            self.write(os.path.join(repo, rel), "#\n")
        self.git("add", "-A", cwd=repo)
        self.git("commit", "-qm", "files", cwd=repo)
        self.git("worktree", "add", "-q", "-b", "wt", wt, cwd=repo)
        hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(hooks, exist_ok=True)
        os.symlink(os.path.join(wt, "hooks", "a.sh"), os.path.join(hooks, "a.sh"))
        return wt

    def test_a_repo_that_installs_nothing_ignores_a_dotclaude_lanes_hold(self):
        # A Sapphire lane's wait-release timed out on dotclaude lane two-machine's hold: nothing
        # installed points into this repo, so no install can hold its pass.
        self.dotclaude_lane_holds()
        wait = ("wait-release", "--every", "0.1", "--timeout", "0.5")
        p = self.next(*wait)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("holds no install", p.stdout)
        # Nor does a setup.sh run in dotclaude (its install.lock).
        state = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude")
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, "install.lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            p = self.next(*wait)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        # A link made by hand into this main makes it count as installing: the hold waits again,
        # and says why this repo counts, so it doesn't read as the old bug.
        tool = os.path.join(self.home, ".local", "bin", "tool")
        os.makedirs(os.path.dirname(tool), exist_ok=True)
        os.symlink(os.path.join(self.main, "tool"), tool)
        p = self.next(*wait)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("dotclaude2-wt holds the install (installed from: ~/.local/bin/tool",
                      p.stderr)
        # With the hold gone, the link reads the main checkout: the pass waits for the sync.
        os.remove(os.path.join(self.home, ".claude", "hooks", "a.sh"))
        p = self.next(*wait)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the main checkout doesn't hold lane chart-fix's merge yet", p.stderr)
        # No setup.sh installs this repo, so no reinstall can date the link: the sync is enough.
        self.merge_queued(squash=True)
        p = self.next(*wait)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_the_board_names_that_hold_only_where_the_repo_installs(self):
        # The same root cause on `lane ls`: Sapphire's board named dotclaude lane two-machine's
        # hold and "the lead's ./setup.sh in ~/dotclaude releases it".
        wt = self.dotclaude_lane_holds()

        def install_lines():
            return [x for x in self.lane("ls").splitlines() if x.startswith("install: ")]
        self.assertEqual(install_lines(), [])
        # A link made by hand into this main: it counts as installing, and the line says why.
        tool = os.path.join(self.home, ".local", "bin", "tool")
        os.makedirs(os.path.dirname(tool), exist_ok=True)
        os.symlink(os.path.join(self.main, "tool"), tool)
        (line,) = install_lines()
        self.assertIn(f"install: held by {wt} (branch wt, 1 link)", line)
        self.assertIn("; this repo counts as installing: installed from: ~/.local/bin/tool", line)
        # A dotclaude main: the hold shows, as before, with no reason.
        os.remove(tool)
        for f in ("install-state.py", "setup.sh"):  # untracked at the root
            self.write(os.path.join(self.main, f), "#\n")
        (line,) = install_lines()
        self.assertIn(f"install: held by {wt} (branch wt, 1 link)", line)
        self.assertNotIn("counts as installing", line)
        # A lane of this repo holding a repo other than dotclaude: no reason, as before.
        for f in ("install-state.py", "setup.sh"):
            os.remove(os.path.join(self.main, f))
        os.remove(os.path.join(self.home, ".claude", "hooks", "a.sh"))
        self.hold()
        (line,) = install_lines()
        self.assertIn("install: held by lane chart-fix (branch chart-fix, 1 link)", line)
        self.assertNotIn("counts as installing", line)
        # install-state.py failing to load: the board still shows, with a warning for the line.
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "install_state", side_effect=RuntimeError("boom")), \
                    mock.patch.object(lane_mod, "warn") as warned, \
                    contextlib.redirect_stdout(io.StringIO()):
                lane_mod.cmd_ls(lane_mod.parser().parse_args(["ls"]))
        finally:
            os.chdir(cwd)
        self.assertIn("install hold unknown (RuntimeError: boom)",
                      [c.args[0] for c in warned.call_args_list])

    def test_a_dotclaude_main_still_waits_on_that_hold(self):
        # setup.sh from this main refuses while the clone's lane holds, so the lead's reinstall
        # can't run: the pass waits.
        wt = self.dotclaude_lane_holds()
        for f in ("install-state.py", "setup.sh"):  # untracked at the root
            self.write(os.path.join(self.main, f), "#\n")
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"{wt} holds the install", p.stderr)
        self.assertNotIn("holds the install (", p.stderr)  # dotclaude: no reason to give

    def test_a_dotclaude_main_mid_checkout_still_waits_on_that_hold(self):
        # A sync-main's checkout unlinks setup.sh or install-state.py in main for a moment, and
        # nothing installed points into this repo: the lane's own tree still says dotclaude.
        wt = self.dotclaude_lane_holds()
        for f in ("install-state.py", "setup.sh"):  # untracked in the lane only
            self.write(os.path.join(self.path, f), "#\n")
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"{wt} holds the install", p.stderr)
        self.assertNotIn("holds the install (", p.stderr)  # dotclaude: no reason to give
        # The lane's board shows the hold too, with no reason.
        (line,) = [x for x in self.lane("ls", cwd=self.path).splitlines()
                   if x.startswith("install: ")]
        self.assertIn(f"install: held by {wt} (branch wt, 1 link)", line)
        self.assertNotIn("counts as installing", line)

    def test_it_gives_up_at_the_timeout(self):
        self.hold()
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("still holds the install", p.stderr)

    def test_an_install_from_the_main_checkout_waits_for_the_sync_and_the_reinstall(self):
        # The installed links read the main checkout: a pass before the lead's sync-main moves it
        # to the merge, or before the reinstall after it (new links, settings), would start on
        # old files. setup.sh makes every link anew, so a link's own mtime dates the install.
        for f in ("install-state.py", "setup.sh"):  # a dotclaude main: setup.sh reinstalls it
            self.write(os.path.join(self.main, f), "#\n")
        link = os.path.join(self.home, ".claude", "CLAUDE.md")
        os.symlink(os.path.join(self.main, "CLAUDE.md"), link)
        old = time.time() - 3600  # wall clock
        os.utime(link, (old, old), follow_symlinks=False)
        wait = ("wait-release", "--every", "0.1", "--timeout", "0.5")
        p = self.next(*wait)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the main checkout doesn't hold lane chart-fix's merge yet", p.stderr)
        self.merge_queued(squash=True)
        p = self.next(*wait)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the lead's reinstall from main hasn't run since lane chart-fix's merge",
                      p.stderr)
        # A leftover managed link setup.sh no longer makes keeps its old mtime: no bar.
        leftover = os.path.join(self.home, ".claude", "skills", "dropped")
        os.makedirs(os.path.dirname(leftover), exist_ok=True)
        os.symlink(os.path.join(self.main, "skills", "dropped"), leftover)
        os.utime(leftover, (old, old), follow_symlinks=False)
        os.remove(link)  # the reinstall: the link made anew
        os.symlink(os.path.join(self.main, "CLAUDE.md"), link)
        # The lead's backlog line, after it and dated well past the link: only the first commit
        # holding the merge (the sync) dates it, never HEAD's.
        self.env["GIT_COMMITTER_DATE"] = f"@{int(time.time()) + 60} +0000"  # wall clock
        self.commit("STATUS.md", "backlog\n")
        del self.env["GIT_COMMITTER_DATE"]
        # Mid-run: setup.sh holds install.lock while it remakes the links one by one.
        state = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude")
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, "install.lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            p = self.next(*wait)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("install.lock is held: a setup.sh run is installing", p.stderr)
        p = self.next(*wait)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_main_mid_checkout_still_waits_for_the_reinstall(self):
        # A sync-main's checkout unlinks setup.sh or install-state.py before it writes the new
        # one: the main checkout reads as no dotclaude checkout for that moment. The lane's own
        # tree isn't rewritten while it waits, so it says the repo is dotclaude.
        for f in ("install-state.py", "setup.sh"):  # untracked in the lane only
            self.write(os.path.join(self.path, f), "#\n")
        link = os.path.join(self.home, ".claude", "CLAUDE.md")
        os.symlink(os.path.join(self.main, "CLAUDE.md"), link)
        old = time.time() - 3600  # wall clock
        os.utime(link, (old, old), follow_symlinks=False)
        self.merge_queued(squash=True)
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("the lead's reinstall from main hasn't run since lane chart-fix's merge",
                      p.stderr)

    def test_a_run_that_starts_during_the_reads_holds_the_pass(self):
        # The lock's first look comes before the link reads: a reinstall that takes it right
        # after and remakes one link by the time installed_at reads makes the newest mtime new
        # on a half install. The look after the reads catches it.
        for f in ("install-state.py", "setup.sh"):  # a dotclaude main: installed_at is read
            self.write(os.path.join(self.main, f), "#\n")
        link = os.path.join(self.home, ".claude", "CLAUDE.md")
        os.symlink(os.path.join(self.main, "CLAUDE.md"), link)
        old = time.time() - 3600  # wall clock
        os.utime(link, (old, old), follow_symlinks=False)
        self.merge_queued(squash=True)
        state = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude")
        os.makedirs(state, exist_ok=True)
        lane_mod = test_cli.load_lane_script()
        real = lane_mod.synced_at
        held = []

        def run_starts(repo, head):  # between the first look and installed_at's read
            if not held:
                lock = open(os.path.join(state, "install.lock"), "a")
                fcntl.flock(lock, fcntl.LOCK_EX)
                held.append(lock)
                os.remove(link)
                os.symlink(os.path.join(self.main, "CLAUDE.md"), link)
            return real(repo, head)
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "synced_at", side_effect=run_starts), \
                    mock.patch.object(lane_mod, "warn") as warned:
                rc = lane_mod.cmd_next(argparse.Namespace(verb="wait-release", every=0.05,
                                                          timeout=0.2))
        finally:
            os.chdir(cwd)
            for lock in held:
                lock.close()
        self.assertEqual(rc, 1)
        self.assertIn("install.lock is held", warned.call_args.args[0])

    def test_a_failed_look_counts_as_held(self):
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.path)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "install_state", side_effect=RuntimeError("boom")), \
                    mock.patch.object(lane_mod, "warn") as warned:
                rc = lane_mod.cmd_next(argparse.Namespace(verb="wait-release", every=0.05,
                                                          timeout=0.2))
        finally:
            os.chdir(cwd)
        self.assertEqual(rc, 1)
        self.assertIn("can't tell whether lane chart-fix still holds the install (RuntimeError: "
                      "boom)", warned.call_args.args[0])


class Gates(test_cli.Fakes):
    """`lane done` and handoff-check over a lane with a second checkout."""

    def setUp(self):
        super().setUp()
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        p = self.run_lane("next", "start", NEXT, cwd=self.path)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.tree = os.path.join(self.path, ".lane-next", "tree")

    def check(self):
        p = subprocess.run([sys.executable, HANDOFF_CHECK], cwd=self.path, env=self.env,
                           capture_output=True, text=True, timeout=60)
        return p.stdout

    def test_done_refuses_while_a_second_checkout_stands_abandon_too(self):
        self.hand_off()
        p = self.run_lane("done", "chart-fix", "--abandon")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"second checkout at .lane-next (branch {NEXT})", p.stderr)
        self.assertIn("lane next adopt", p.stderr)
        self.assertTrue(os.path.isdir(self.tree))
        self.assertEqual(self.lane_json("chart-fix")["state"], "active")

    def test_a_cut_short_removal_sends_done_and_handoff_check_to_drop(self):
        self.hand_off()
        self.write(os.path.join(self.path, ".lane-next", "removing"), "")
        p = self.run_lane("done", "chart-fix", "--abandon")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("removal of .lane-next cut short", p.stderr)
        self.assertIn("`lane next drop`", p.stderr)
        self.assertIn("a removal of .lane-next was cut short: `lane next drop` finishes it",
                      self.check())

    def test_a_checkout_that_is_gone_stops_neither_handoff_check_nor_done(self):
        # An empty dir, or what a finished removal had to leave; one more file stops both.
        self.lane("next", "drop", cwd=self.path)
        top = os.path.join(self.path, ".lane-next")
        self.hand_off()
        os.makedirs(os.path.join(self.tree, ".claude"))
        self.assertNotIn(".lane-next", self.check())
        stub = os.path.join(top, ".mcp.json")  # with no .gitignore, git status shows it
        self.write(stub, "")
        os.chmod(stub, 0o444)
        self.assertIn("?? .lane-next/", self.git("status", "--porcelain", cwd=self.path))
        self.assertNotIn(".lane-next", self.check())
        self.write(os.path.join(top, ".gitignore"), "*\n")
        self.write(os.path.join(self.tree, ".git"), "gitdir: /nowhere\n")
        self.write(os.path.join(top, "removed"), "tree/.git\0")
        self.assertNotIn(".lane-next", self.check())
        exclude = os.path.join(self.common, "info", "exclude")
        lines = self.read(exclude)
        self.write(exclude, lines + ".lane*\n")  # a line that covers it changes nothing
        self.assertNotIn(".lane-next", self.check())
        self.write(exclude, lines)
        with open(os.path.join(os.fsencode(top), b"caf\xe9.txt"), "w") as f:
            f.write("x")
        self.assertIn("holds .lane-next/caf\ufffd.txt: move", self.check())
        os.unlink(os.path.join(os.fsencode(top), b"caf\xe9.txt"))
        self.write(os.path.join(self.tree, "late.txt"), "x")
        says = ".lane-next names no branch, and holds .lane-next/tree/late.txt: move"
        self.assertIn(says, self.check())
        p = self.run_lane("done", "chart-fix", "--abandon")
        self.assertIn(says, p.stderr)
        self.assertIn("all from the lane's own session", p.stderr)
        p = self.run_lane("next", "drop", cwd=self.path)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn(says, p.stderr)
        os.unlink(os.path.join(self.tree, "late.txt"))
        for name in (".gitignore", "removed", "tree/.git"):  # the stub alone, as git shows it
            os.unlink(os.path.join(top, name))
        self.assertIn("closed", self.lane("done", "chart-fix", "--abandon"))
        self.assertFalse(os.path.lexists(self.path))

    def test_handoff_check_wants_the_checkout_and_its_branch_named(self):
        self.hand_off()
        out = self.check()
        self.assertIn(f"the record doesn't name branch {NEXT}", out)
        # A branch name the record holds by chance isn't naming the checkout: .lane-next too.
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "## Next\n", f"## Next\n- Look at {NEXT} later.\n"))
        self.assertIn(f"the record doesn't name branch {NEXT}", self.check())
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "## Next\n", f"## Next\n- Adopt {NEXT} from .lane-next after the merge.\n"))
        self.assertNotIn(f"the record doesn't name branch {NEXT}", self.check())

    def test_handoff_check_outside_the_sandbox_takes_no_config_from_a_repointed_commondir(self):
        # pass-respawn runs handoff-check sandbox-off with no GIT_COMMON_DIR. The lane can write
        # .lane-next/git/commondir: repointed at a dir of its own, the status in the tree would
        # read that dir's config, whose clean filter runs a command (repo_filter checks only the
        # lane's own chain).
        top = os.path.join(self.path, ".lane-next")
        planted = os.path.join(top, "c")
        self.git("init", "-q", "--bare", planted, cwd=self.tmp)
        marker = os.path.join(self.tmp, "filter-ran")
        with open(os.path.join(planted, "config"), "a") as f:
            f.write(f'[filter "x"]\n\tclean = touch {marker}; cat\n')
        self.write(os.path.join(top, "git", "commondir"), planted + "\n")
        self.write(os.path.join(self.tree, ".gitattributes"), "* filter=x\n")
        # Same size as "hello\n": git must hash the file (its clean filter) to tell it changed.
        self.write(os.path.join(self.tree, "README.md"), "HELLO\n")
        env = {k: v for k, v in self.env.items() if not k.startswith("GIT_COMMON")}
        p = subprocess.run([sys.executable, "-I", HANDOFF_CHECK, "-C", self.path], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(os.path.exists(marker), p.stdout + p.stderr)

    def test_a_worktree_config_the_lane_writes_never_hides_the_extension(self):
        # With extensions.worktreeConfig on in the shared config, git reads
        # .lane-next/git/config.worktree, which the lane writes: a `worktreeConfig = false`
        # there must not pass the gate, nor its clean filter run.
        self.git("config", "extensions.worktreeConfig", "true")
        marker = os.path.join(self.tmp, "filter-ran")
        self.write(os.path.join(self.path, ".lane-next", "git", "config.worktree"),
                   f'[extensions]\n\tworktreeConfig = false\n[filter "x"]\n\tclean = touch '
                   f'{marker}; cat\n')
        self.write(os.path.join(self.tree, ".gitattributes"), "* filter=x\n")
        self.write(os.path.join(self.tree, "README.md"), "HELLO\n")
        env = {k: v for k, v in self.env.items() if not k.startswith("GIT_COMMON")}
        p = subprocess.run([sys.executable, "-I", HANDOFF_CHECK, "-C", self.path], env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", p.stderr)
        self.assertFalse(os.path.exists(marker), p.stdout + p.stderr)
