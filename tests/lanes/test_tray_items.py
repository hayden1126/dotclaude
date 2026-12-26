"""What `lane done` and `lane handover` do with a lane's Tray items (skills/tray): they go to the
lead just before the worktree is removed. With no store both print and leave behind what they did before
the Tray existed."""
import contextlib
import json
import os
import re
import sys
import unittest
from unittest import mock

import _fixture
import test_cli  # by module: a class imported by name would have its tests collected here too
import test_handover

import lanelib  # on sys.path through _fixture

sys.path.insert(0, os.path.join(os.path.dirname(_fixture.LANE), "..", "..", "tray", "scripts"))
import traystore  # noqa: E402


class TrayItems(test_handover.HandoverBase):
    """Fakes' lane chart-fix, merged or handed off, with items in the store under the temp HOME."""

    def setUp(self):
        super().setUp()
        self.key = lanelib.Repo(self.main, self.common).key
        self.path_of_store = traystore.store_path()

    def switch_on(self):
        self.lane("init", "--tray")

    def file(self, *titles, lane="chart-fix"):
        """File an open item per title for lane, as its session would; their ids."""
        config = os.path.join(self.tmp, "on.toml")
        self.write(config, "tray = true\n")
        at = traystore.At(f"{self.key}/{lane}", config, self.common)
        with contextlib.closing(traystore.connect(self.path_of_store)) as d:
            return [traystore.op(d, at, f"s-{lane}", {"action": "add", "kind": "step",
                                                      "title": title})["id"] for title in titles]

    def owners(self):
        with contextlib.closing(traystore.connect(self.path_of_store)) as d:
            return dict(d.execute("select title, scope from item").fetchall())

    def break_store(self):
        """A store a newer dotclaude wrote, which this one must not touch."""
        with contextlib.closing(traystore.connect(self.path_of_store)) as d:
            d.execute("PRAGMA user_version=99")

    def mend_store(self):
        real = traystore.SCHEMA
        with mock.patch.object(traystore, "SCHEMA", 99), \
                contextlib.closing(traystore.connect(self.path_of_store)) as d:
            d.execute(f"PRAGMA user_version={real}")

    def merged(self):
        """The lane as `lane done` closes it: its commit is in origin/main."""
        self.ready()
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)

    # ---- the switch off, and no store ----------------------------------------------------------

    def test_done_without_a_store_prints_and_leaves_what_it_always_did(self):
        self.merged()
        p = self.run_lane("done", "chart-fix")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertRegex(p.stdout, re.compile(
            r"\Alane chart-fix closed \([^\n]+\); archived to [^\n]+/_closed/chart-fix-[^\n]+\n\Z"))
        self.assertFalse(os.path.exists(os.path.dirname(self.path_of_store)))

    def test_handover_without_a_store_prints_and_leaves_what_it_always_did(self):
        self.ready()
        p = self.run_lane("handover", "chart-fix")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertRegex(p.stdout, re.compile(
            r"\Alane chart-fix handed over; archived to [^\n]+; branch chart-fix kept\n"
            r"On the receiving device: `lane new chart-fix [^\n]+` in its main checkout\n\Z"))
        self.assertFalse(os.path.exists(os.path.dirname(self.path_of_store)))

    def test_a_store_that_fails_only_warns_with_the_tray_off(self):
        self.merged()
        self.file("Run it")
        self.break_store()
        p = self.run_lane("done", "chart-fix")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("lane: lane chart-fix's Tray items could not go to the lead (RuntimeError: ",
                      p.stderr)
        self.assertIn("lane chart-fix closed", p.stdout)

    def test_items_filed_before_the_switch_went_off_still_move(self):
        self.merged()
        self.file("Run it")
        self.assertIn("1 open Tray item of lane chart-fix went to the lead\n",
                      self.lane("done", "chart-fix"))
        self.assertEqual(self.owners(), {"Run it": f"{self.key}/main"})

    # ---- the switch on -------------------------------------------------------------------------

    def test_done_gives_this_lanes_items_and_no_others_to_the_lead(self):
        self.switch_on()
        self.merged()
        self.file("One", "Two")
        self.file("Other", lane="docs")
        out = self.lane("done", "chart-fix")
        self.assertIn("2 open Tray items of lane chart-fix went to the lead\n", out)
        lead = f"{self.key}/main"
        self.assertEqual(self.owners(), {"One": lead, "Two": lead, "Other": f"{self.key}/docs"})

    def test_handover_gives_them_to_the_lead_too(self):
        self.switch_on()
        self.ready()
        self.file("One")
        self.assertIn("1 open Tray item of lane chart-fix went to the lead\n",
                      self.lane("handover", "chart-fix"))
        self.assertEqual(self.owners(), {"One": f"{self.key}/main"})

    def test_a_lane_with_no_items_says_nothing_of_the_tray(self):
        self.switch_on()
        self.merged()
        self.file("Other", lane="docs")
        self.assertNotIn("Tray", self.lane("done", "chart-fix"))

    def test_done_refuses_while_the_store_fails_and_a_rerun_finishes(self):
        self.switch_on()
        self.merged()
        self.file("One")
        self.break_store()
        p = self.run_lane("done", "chart-fix")
        self.assertEqual(p.returncode, 1)
        self.assertIn("so nothing was archived or removed: rerun `lane done chart-fix` "
                      "(--abandon closes it anyway)", p.stderr)
        self.assertTrue(os.path.isdir(self.path))
        self.assertIsNone(self.archived())
        self.mend_store()
        self.lane("done", "chart-fix")
        self.assertEqual(self.owners(), {"One": f"{self.key}/main"})
        self.assertIsNotNone(self.archived())

    def test_abandon_closes_past_a_store_that_fails(self):
        self.switch_on()
        self.file("One")
        self.break_store()
        p = self.run_lane("done", "chart-fix", "--abandon")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("they stay in the store, and go to the lead when", p.stderr)
        self.assertFalse(os.path.exists(self.path))

    def test_handover_refuses_while_the_store_fails(self):
        self.switch_on()
        self.ready()
        self.file("One")
        self.break_store()
        p = self.run_lane("handover", "chart-fix")
        self.assertEqual(p.returncode, 1)
        self.assertIn("rerun `lane handover chart-fix`", p.stderr)
        self.assertNotIn("--abandon", p.stderr)
        self.assertTrue(os.path.isdir(self.path))
        self.assertNotIn("handoverBranch", self.lane_json("chart-fix"))  # the lane may leave it
        self.mend_store()
        self.lane("handover", "chart-fix")
        self.assertEqual(self.owners(), {"One": f"{self.key}/main"})

    def in_process(self, command, **patches):
        """cmd_done or cmd_handover from the main checkout, with parts of the script replaced."""
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    contextlib.ExitStack() as stack:
                for name, stand_in in patches.items():
                    stack.enter_context(mock.patch.object(lane_mod, name, stand_in))
                getattr(lane_mod, command)(mock.Mock(id="chart-fix", abandon=False))
        except lane_mod.LaneError as e:
            return str(e)
        finally:
            os.chdir(cwd)

    def test_a_lane_whose_close_is_refused_late_keeps_its_items(self):
        # close_record's own checks come after the sessions ended: a lane that stays open must
        # still hear about its items.
        self.switch_on()
        self.merged()
        self.file("One")
        real = test_cli.load_lane_script().removable
        for command in ("cmd_done", "cmd_handover"):
            calls = []

            def removable(*a):
                calls.append(a)
                if len(calls) == 2:  # close_record's look, the last before the removal
                    raise test_cli.lanelib.CantTell("somebody wrote a file")
                return real(*a)
            with self.subTest(command), self.assertRaises(lanelib.CantTell):
                self.in_process(command, removable=removable)
            self.assertEqual(self.owners(), {"One": f"{self.key}/chart-fix"})
            self.assertTrue(os.path.isdir(self.path))
        self.lane("done", "chart-fix")
        self.assertEqual(self.owners(), {"One": f"{self.key}/main"})

    def test_what_a_failed_store_left_behind_never_shows_in_a_new_lane_of_that_id(self):
        self.switch_on()
        for make in (("new", "chart-fix", "--branch", "again"), None):
            self.file("One")
            self.break_store()
            self.run_lane("done", "chart-fix", "--abandon")
            self.mend_store()
            self.assertEqual(self.owners()["One"], f"{self.key}/chart-fix")
            if make is None:
                self.git("worktree", "add", "-q", "-b", "third", self.path, "main")
                make = ("adopt", self.path)
            self.assertIn("1 open Tray item an earlier lane chart-fix left behind went to the "
                          "lead\n", self.lane(*make))
            self.assertEqual(self.owners(), {"One": f"{self.key}/main"})

    def test_a_lane_whose_setup_failed_gives_up_old_items_at_once_and_keeps_its_own(self):
        self.switch_on()
        self.lane("init", "--setup", "test -f ready.flag")
        self.file("Old", lane="docs")
        p = self.run_lane("new", "docs")
        self.assertEqual(p.returncode, 1)
        self.assertIn("1 open Tray item an earlier lane docs left behind went to the lead\n", p.stdout)
        self.file("Own", lane="docs")  # by a session started there by hand
        self.write(os.path.join(self.lane_path("docs"), "ready.flag"), "")
        self.assertNotIn("Tray", self.lane("adopt", self.lane_path("docs")))
        self.assertEqual(self.owners(), {"Old": f"{self.key}/main", "Own": f"{self.key}/docs"})

    @unittest.skipIf(os.geteuid() == 0, "root reads a chmod 0 file")
    def test_a_lane_whose_copy_failed_gives_up_old_items_at_once(self):
        self.switch_on()
        self.write(os.path.join(self.main, ".worktreeinclude"), "a.cfg\n")
        self.write(os.path.join(self.main, "a.cfg"), "local\n")
        self.write(os.path.join(self.main, ".git", "info", "exclude"), "/a.cfg\n/.lane/\n")
        self.file("Old", lane="docs")
        unreadable = os.path.join(self.main, "a.cfg")
        os.chmod(unreadable, 0)
        self.addCleanup(os.chmod, unreadable, 0o644)
        self.assertEqual(self.run_lane("new", "docs").returncode, 1)
        self.assertEqual(self.lane_json("docs")["setup_failed"], "copy")
        self.assertEqual(self.owners(), {"Old": f"{self.key}/main"})

    def test_the_items_move_only_once_the_lanes_session_has_ended(self):
        # A live session could file one more after the move, and it would stay behind.
        self.switch_on()
        self.merged()
        (claude,) = self.claude()
        calls = []

        def hand_over(key, lane_id):
            calls.append((lane_id, self.popen[claude].poll() is not None))  # ended, and reaped
            return 0

        with mock.patch.object(traystore, "hand_over", hand_over):
            self.assertIsNone(self.in_process("cmd_done"))
        self.assertEqual(calls, [("chart-fix", True)])
        self.assertEqual(json.loads(self.lane("ls", "--json")), [])
