"""skills/lanes/scripts/lane handover: the lead hands a pushed, handed-off lane to another device
or person. park's gates run first, then the lane's sessions end, its record is archived as
handed-over and its worktree removed; the branch is kept for the receiver's `lane new <id>
--reuse-branch` (tests/lanes/test_coord.py covers the ledger and the receiver)."""
import datetime
import glob
import json
import os
import shlex
import shutil
from unittest import mock

import test_cli  # by module: a class imported by name would have its tests collected here too
import test_park
from test_park import said, turn

import lanelib  # on sys.path through _fixture, which test_cli imports


class HandoverBase(test_park.ParkBase):
    def archived(self, lane_id="chart-fix"):
        """The archived lane.json of lane_id's close, or None."""
        found = glob.glob(os.path.join(self.common, "lanes", "_closed", f"{lane_id}-*",
                                       "lane.json"))
        return json.loads(self.read(found[0])) if found else None

    def assertUntouched(self, p, *pids):
        """A refusal before any signal (assertRefusedUntouched), and the lane still open."""
        self.assertRefusedUntouched(p, *pids)
        self.assertIsNone(self.archived())
        self.assertEqual(self.lane_json("chart-fix")["state"], "active")


class Handover(HandoverBase):
    def test_it_ends_the_session_archives_the_record_and_keeps_the_branch(self):
        self.ready()
        self.flag()  # a parked lane hands over too, and its flag goes
        (claude,) = self.claude()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        out = self.lane("handover", "chart-fix")
        self.assertIn(f"ended {claude} {self.comms[claude]} (lane session {self.SID})", out)
        self.assertEqual(self.signals(), [(claude, "SIGTERM")])
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(self.git("rev-parse", "chart-fix").strip(), head)
        rec = self.archived()
        self.assertEqual((rec["id"], rec["state"], rec["outcome"]),
                         ("chart-fix", "handed-over", "handover"))
        self.assertIsNotNone(rec["closed"])
        today = datetime.date.today().isoformat()
        self.assertTrue(glob.glob(os.path.join(self.common, "lanes", "_closed",
                                               f"chart-fix-{today}", ".lane", "STATUS.md")))
        self.assertFalse(os.path.exists(os.path.join(self.common, "lanes", "chart-fix")))
        self.assertEqual(glob.glob(self.flag_glob()), [])
        self.assertEqual(glob.glob(self.proof()), [])
        self.assertIn("lane chart-fix handed over; archived to", out)
        self.assertIn("branch chart-fix kept", out)
        # Not opted in: the branch is the id, so the receiver names it.
        # No ledger lists lanes in a repo not opted in, so the receiver has nothing to sync.
        self.assertIn("On the receiving device: `lane new chart-fix --branch chart-fix "
                      "--reuse-branch`", out)
        self.assertNotIn("lane sync", out)
        self.assertEqual(json.loads(self.lane("ls", "--json")), [])

    def test_the_receiver_s_lane_starts_on_origins_branch_in_a_repo_not_opted_in(self):
        # Not opted in, `new` asks origin for the branch only with --reuse-branch, and then
        # starts there, as in an opted-in repo (test_coord.HandoverMoves).
        self.ready()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        base = self.git("rev-parse", "origin/main").strip()
        self.assertNotEqual(head, base)
        out = self.lane("handover", "chart-fix")
        self.assertTrue(out.rstrip().endswith("`lane new chart-fix --branch chart-fix "
                                              "--reuse-branch` in its main checkout"), out)
        # The receiver is another device: no local branch of that name (one would make `worktree
        # add -b` refuse, as it always has).
        self.git("branch", "-D", "chart-fix")
        out = self.lane("new", "chart-fix", "--branch", "chart-fix", "--reuse-branch")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.path).strip(), head)
        self.assertIn(f"from origin/chart-fix ({head[:12]})", out)
        self.assertNotIn("git merge", out)
        rec = self.lane_json("chart-fix")
        self.assertEqual((rec["base_sha"], rec.get("reused")), (base, True))

    def test_a_lane_with_nothing_running_hands_over(self):
        self.ready()
        self.lane("handover", "chart-fix")
        self.assertEqual(self.archived()["state"], "handed-over")
        self.assertFalse(os.path.exists(self.path))

    def test_a_rerun_finishes_a_close_that_failed_after_the_removal(self):
        # close_record's step (c) refused after remove_worktree: its message says to rerun
        # `lane handover`, which then finishes the close from the record, the worktree gone.
        self.ready()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        lane_mod = test_cli.load_lane_script()
        real, calls = lane_mod.reread, []

        def reread(*a, **k):
            calls.append(1)
            if len(calls) == 2:  # (c)'s, after the worktree's removal
                raise lane_mod.LaneError("lane chart-fix's record moved")
            return real(*a, **k)

        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "reread", reread):
                with self.assertRaisesRegex(lane_mod.LaneError, "record moved"):
                    lane_mod.cmd_handover(mock.Mock(id="chart-fix"))
        finally:
            os.chdir(cwd)
        self.assertFalse(os.path.exists(self.path))
        self.assertIsNone(self.archived())
        out = self.lane("handover", "chart-fix")
        self.assertIn("lane chart-fix handed over; archived to", out)
        self.assertIn("branch chart-fix kept", out)
        self.assertEqual(self.archived()["state"], "handed-over")
        self.assertEqual(self.git("rev-parse", "chart-fix").strip(), head)
        self.assertFalse(os.path.exists(os.path.join(self.common, "lanes", "chart-fix")))

    def test_a_rerun_after_a_switch_names_the_branch_the_work_is_on(self):
        # Review round 2: the lane switched to feat and pushed it, so run 1 judges feat; once
        # the worktree is gone, lane_head falls back to lane.json's chart-fix. The rerun must
        # still judge and name feat, which run 1 recorded before the removal.
        self.git("switch", "-q", "-c", "feat", cwd=self.path)
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "feat", cwd=self.path)
        self.hand_off()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        lane_mod = test_cli.load_lane_script()
        real, calls = lane_mod.reread, []

        def reread(*a, **k):
            calls.append(1)
            if len(calls) == 2:  # (c)'s, after the worktree's removal
                raise lane_mod.LaneError("lane chart-fix's record moved")
            return real(*a, **k)

        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "reread", reread):
                with self.assertRaisesRegex(lane_mod.LaneError, "record moved"):
                    lane_mod.cmd_handover(mock.Mock(id="chart-fix"))
        finally:
            os.chdir(cwd)
        self.assertFalse(os.path.exists(self.path))
        out = self.lane("handover", "chart-fix")
        self.assertIn("branch feat kept", out)
        self.assertIn("--branch feat --reuse-branch", out)
        self.assertEqual(self.archived()["state"], "handed-over")
        self.assertEqual(self.git("rev-parse", "feat").strip(), head)

    def test_a_close_refused_before_the_removal_leaves_no_judged_branch(self):
        # Review round 3: a close refused in step (b), the worktree kept, must not leave the
        # judged branch behind. The lane later moves back to chart-fix and loses its worktree
        # by hand: the handover then names chart-fix, not the feat it left.
        self.git("switch", "-q", "-c", "feat", cwd=self.path)
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "feat", cwd=self.path)
        self.hand_off()
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "install_hold",
                                      side_effect=lane_mod.LaneError("an install holds it")):
                with self.assertRaisesRegex(lane_mod.LaneError, "an install holds it"):
                    lane_mod.cmd_handover(mock.Mock(id="chart-fix"))
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isdir(self.path))
        self.assertNotIn("handoverBranch", self.lane_json("chart-fix"))
        self.git("switch", "-q", "chart-fix", cwd=self.path)
        self.commit("axis.txt", "ticks\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.git("worktree", "remove", "--force", self.path)
        out = self.lane("handover", "chart-fix")
        self.assertIn("branch chart-fix kept", out)
        self.assertEqual(self.git("rev-parse", "chart-fix").strip(), head)

    def test_a_removal_refused_before_deleting_leaves_no_judged_branch(self):
        # Review round 4: remove_worktree can refuse with the tree still at its path (a second
        # admin dir, a parent it can't walk). The judged branch, written just before it, must
        # go again, or a later loss of the worktree would name a branch the lane may leave.
        self.git("switch", "-q", "-c", "feat", cwd=self.path)
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "feat", cwd=self.path)
        self.hand_off()
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "remove_worktree",
                                      side_effect=lane_mod.LaneError("two admin dirs")):
                with self.assertRaisesRegex(lane_mod.LaneError, "two admin dirs"):
                    lane_mod.cmd_handover(mock.Mock(id="chart-fix"))
        finally:
            os.chdir(cwd)
        self.assertTrue(os.path.isdir(self.path))
        self.assertNotIn("handoverBranch", self.lane_json("chart-fix"))

    def test_a_stale_lane_with_its_branch_pushed_hands_over(self):
        self.ready()
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.git("worktree", "remove", "--force", self.path)
        out = self.lane("handover", "chart-fix")
        self.assertIn("branch chart-fix kept", out)
        self.assertEqual(self.archived()["state"], "handed-over")
        self.assertEqual(self.git("rev-parse", "chart-fix").strip(), head)

    def test_a_locked_registration_names_handover(self):
        # Lead L1: remove_worktree's refusals named `done` when handover called it. The tree is
        # gone (a drive not mounted), so removable's own lock check never runs: git refuses a
        # locked worktree there too, and so does the removal.
        self.ready()
        self.git("worktree", "lock", self.path)
        shutil.rmtree(self.path)
        p = self.run_lane("handover", "chart-fix")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("worktree is locked, so `handover` won't remove it", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertNotIn("done", p.stderr)
        self.assertIsNone(self.archived())

    def test_cmd_handover_releases_the_finishing_lock(self):
        self.ready()
        lane_mod = test_cli.load_lane_script()
        with mock.patch.object(lane_mod, "hand_over", side_effect=lane_mod.LaneError("x")):
            lane_mod.DONE_HELD.append(os.open(os.devnull, os.O_RDONLY))
            with self.assertRaises(lane_mod.LaneError):
                lane_mod.cmd_handover(None)
        self.assertEqual(lane_mod.DONE_HELD, [])


class HandoverLeads(HandoverBase, test_cli.LeadChain):
    """handover is a lead act (LEAD_ACTS), as done and park are: lead_only, so only the lead runs
    it, and one that succeeds records its session as the lead (test_cli.LeadAct)."""

    def test_a_handover_takes_the_lead(self):
        self.ready()
        _, res = self.act(["handover", "nope"])
        self.assertEqual(res["rc"], 1)
        self.assertIsNone(self.lead())  # a refused one never takes it
        pid, res = self.act(["handover", "chart-fix"], sid="sess-main-0002")
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid, "sess-main-0002")
        self.assertEqual(self.archived()["state"], "handed-over")


class HandoverRefusals(HandoverBase):
    """Each refusal comes before any signal: nothing is signalled, archived or removed."""

    def test_unpushed(self):
        self.ready(push=False)
        (claude,) = self.claude()
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("is not on origin/chart-fix", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_head_in_the_base_but_not_on_origins_branch(self):
        # park's pushed_check passes a HEAD the base holds; the receiver's lane starts on
        # origin/<branch>, so handover needs HEAD on that branch itself.
        self.ready(push=False)
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)
        (claude,) = self.claude()
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("is not on origin/chart-fix, where the receiver's lane starts", p.stderr)
        self.assertIn("`git push origin chart-fix`", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_dirty(self):
        self.ready()
        (claude,) = self.claude()
        self.write(os.path.join(self.path, "notes.txt"), "draft\n")
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("uncommitted or untracked files (notes.txt), which the handover would "
                      "remove with the worktree", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_busy(self):
        self.ready()
        (claude,) = self.start(self.fake(self.path))
        self.session_file(claude, status="busy")
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("is busy (mid-turn), and handing over would cut its turn off", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_a_session_that_goes_busy_during_the_gates(self):
        # mid_turn: the status read again with the survey, after the slow gates.
        self.ready()
        lane_mod = test_cli.load_lane_script()
        (claude,) = self.claude()
        with mock.patch.object(lane_mod, "HANDOFF_CHECK", self.flips_to(claude, "busy")):
            cwd = os.getcwd()
            os.chdir(self.main)
            try:
                with mock.patch.dict(os.environ, self.env, clear=True):
                    with self.assertRaisesRegex(lane_mod.LaneError, "is busy"):
                        lane_mod.cmd_handover(mock.Mock(id="chart-fix"))
            finally:
                os.chdir(cwd)
        self.assertTrue(self.alive(claude))
        self.assertEqual(self.signals(), [])
        self.assertIsNone(self.archived())
        self.assertTrue(os.path.isdir(self.path))

    def flips_to(self, pid, status):
        return test_park.Round1.flips_to(self, pid, status)

    def test_a_lock_held_by_the_lane(self):
        self.ready()
        (claude,) = self.claude()
        test_park.ParkRefusals.hold(self, "suite")
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("holds the suite lock", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_run_from_a_lane(self):
        self.ready()
        (claude,) = self.claude()
        p = self.run_lane("handover", "chart-fix", cwd=self.path)
        self.assertIn("only the lead (the main checkout) hands lanes over", p.stderr)
        self.assertUntouched(p, claude)

    def test_a_failing_handoff_check(self):
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        (claude,) = self.claude()
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("handoff is incomplete", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_a_next_checkout(self):
        # removable's check, before any signal: the remove would take .lane-next with it.
        self.ready()
        (claude,) = self.claude()
        self.write(os.path.join(self.path, ".lane-next", "tree", "work.txt"), "x")
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("which `handover` would delete with the worktree", p.stderr)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_a_stale_lane_with_its_branch_unpushed(self):
        # A worktree gone hands over as `done` closes it, but its branch must be on origin.
        self.ready(push=False)
        self.git("worktree", "remove", "--force", self.path)
        p = self.run_lane("handover", "chart-fix")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("is not on origin/chart-fix", p.stderr)
        self.assertIsNone(self.archived())
        self.assertEqual(self.lane_json("chart-fix")["state"], "active")

    def test_a_non_dir_at_the_path(self):
        self.ready()
        self.git("worktree", "remove", "--force", self.path)
        self.write(self.path, "x\n")
        p = self.run_lane("handover", "chart-fix")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("is no directory", p.stderr)
        self.assertIsNone(self.archived())


class HandoverLaunch(HandoverBase):
    """launch_gate in handover: a session that came after the record and took input besides its
    launch prompt may hold work the record lacks, and handover ends it and removes its tree."""

    def test_a_session_with_only_its_launch_prompt_hands_over(self):
        self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)),
                        said("Plan: merge main."))
        self.lane("handover", "chart-fix")
        self.assertEqual(self.archived()["state"], "handed-over")

    def test_a_session_hayden_spoke_to_refuses_naming_the_handover_rerun(self):
        claude = self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)),
                                 turn("drop the second chart too"))
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("session sess-after-pass began at", p.stderr)
        self.assertIn("took 2 inputs since: it may hold work the record lacks", p.stderr)
        self.assertIn("then rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)

    def test_an_input_during_the_gates_refuses(self):
        # gh answers after the first look at the sessions; the second look, after the survey,
        # catches an input that arrived meanwhile.
        claude = self.after_pass(turn(lanelib.resume_text(".lane/STATUS.md", True, False)))
        log = os.path.join(self.home, ".claude", "projects", "-proj-lanes-chart-fix",
                           "sess-after-pass.jsonl")
        wrap = os.path.join(self.tmp, "gh-wrap")
        os.makedirs(wrap)
        with open(os.path.join(wrap, "gh"), "w") as f:
            f.write("#!/bin/sh\n"
                    f"printf '%s\\n' {shlex.quote(json.dumps(turn('one more thing', at=60)))} >> "
                    f"{shlex.quote(log)}\n"
                    f'exec "{self.fake_bin}/gh" "$@"\n')
        os.chmod(os.path.join(wrap, "gh"), 0o755)
        self.env["PATH"] = wrap + os.pathsep + self.env["PATH"]
        p = self.run_lane("handover", "chart-fix")
        self.assertIn("took 2 inputs since", p.stderr)
        self.assertIn("then rerun `lane handover chart-fix`", p.stderr)
        self.assertUntouched(p, claude)
