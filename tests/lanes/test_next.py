"""skills/lanes/scripts/lane next: the second checkout a lane builds its next item in while its
queued PR waits for the merge (start, check, adopt, drop), the install-release wait its self-pass
runs on, and the gates that keep that checkout's work from being lost (`lane done`,
handoff-check)."""
import os
import subprocess
import sys
import time

import test_cli  # by module: a class imported by name would have its tests collected here too
from _fixture import HANDOFF_CHECK, LANE, LanesRepo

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

    def merge_queued(self):
        """The queued PR merges: origin's main takes chart-fix, as `gh pr merge --merge` would."""
        self.git("fetch", "-q", "origin")
        self.git("merge", "-q", "--no-ff", "-m", "Merge chart-fix", "origin/chart-fix")
        self.git("push", "-q", "origin", "main")

    def branch_of(self, cwd):
        return self.git("symbolic-ref", "--short", "HEAD", cwd=cwd).strip()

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

    def test_start_from_the_main_checkout_refuses(self):
        self.assertRefused(self.next("start", NEXT, cwd=self.main), "not a lane")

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

    def test_no_checkout_refuses(self):
        self.merge_queued()
        self.assertRefused(self.next("adopt"), "no second checkout")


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

    def test_it_gives_up_at_the_timeout(self):
        self.hold()
        p = self.next("wait-release", "--every", "0.1", "--timeout", "0.5")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("still holds the install", p.stderr)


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

    def test_handoff_check_wants_the_branch_named_and_the_checkout_clean(self):
        self.hand_off()
        out = self.check()
        self.assertIn(f"the record doesn't name branch {NEXT}", out)
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "## Next\n", f"## Next\n- Adopt {NEXT} from .lane-next after the merge.\n"))
        self.assertNotIn(f"the record doesn't name branch {NEXT}", self.check())
        self.write(os.path.join(self.tree, "draft.txt"), "x\n")
        self.assertIn("uncommitted in .lane-next/tree: draft.txt", self.check())
