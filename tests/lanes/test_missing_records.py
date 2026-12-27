"""A lane whose record is gone or can't be opened is left out aloud: every reader of the lane
records hears of it, and nothing the tools do themselves leaves such a folder behind."""
import os
import shutil
import unittest
from unittest import mock

import test_cli  # by module: a class imported by name would have its tests collected here too
from _fixture import LanesRepo

import lanelib  # on sys.path through _fixture


class MissingRecord(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix", "--claim", "42")
        self.path = self.lane_path("chart-fix")
        self.dir = os.path.join(self.common, "lanes", "chart-fix")
        self.rec = os.path.join(self.dir, "lane.json")
        self.repo = lanelib.resolve(self.main)

    def left_out(self):
        self.assertEqual(self.repo.lanes(), [])
        return self.repo.rejected

    def test_a_folder_with_no_record_is_left_out_aloud(self):
        os.unlink(self.rec)
        ((lane_id, why),) = self.left_out()
        self.assertEqual(lane_id, "chart-fix")
        self.assertIn("no lane.json", why)
        self.assertIn("lane adopt", why)  # the way out
        self.assertIn("left out lanes/chart-fix", self.run_lane("ls").stderr)
        for args in (("new", "other"), ("adopt", self.path, "--id", "twin")):
            with self.subTest(args=args):
                p = self.run_lane(*args)
                self.assertEqual(p.returncode, 1, p.stdout)
                self.assertIn("no lane.json", p.stderr)
        p = self.run_lane("whoami", cwd=self.path)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("chart-fix", p.stderr)

    def test_the_way_out_it_names_works(self):
        os.unlink(self.rec)
        shutil.move(self.dir, os.path.join(self.tmp, "aside"))
        self.lane("adopt", self.path)
        self.assertEqual([x["id"] for x in self.repo.lanes()], ["chart-fix"])
        self.assertEqual(self.repo.rejected, [])

    @unittest.skipIf(os.geteuid() == 0, "root reads any mode")
    def test_a_record_that_cant_be_opened_is_left_out_aloud(self):
        os.chmod(self.rec, 0)
        self.addCleanup(os.chmod, self.rec, 0o644)
        ((lane_id, why),) = self.left_out()
        self.assertEqual(lane_id, "chart-fix")
        self.assertIn("Permission denied", why)

    @unittest.skipIf(os.geteuid() == 0, "root reads any mode")
    def test_a_lanes_dir_that_cant_be_listed_is_left_out_aloud(self):
        lanes = os.path.join(self.common, "lanes")
        os.chmod(lanes, 0)
        self.addCleanup(os.chmod, lanes, 0o755)
        ((lane_id, why),) = self.left_out()
        self.assertEqual(lane_id, "*")
        self.assertIn("Permission denied", why)

    def test_no_lanes_dir_and_what_is_no_lanes_folder_leave_nothing_out(self):
        lanes = os.path.join(self.common, "lanes")
        self.write(os.path.join(lanes, "notes.txt"), "x")  # a file
        os.makedirs(os.path.join(lanes, "not a lane id"))  # a name no lane can have
        os.makedirs(os.path.join(lanes, "_aside", "x"))
        self.assertEqual([x["id"] for x in self.repo.lanes()], ["chart-fix"])
        self.assertEqual(self.repo.rejected, [])
        shutil.rmtree(lanes)
        self.assertEqual(self.repo.lanes(), [])
        self.assertEqual(self.repo.rejected, [])

    def test_a_new_lane_is_listed_with_its_record_or_not_at_all(self):
        lane = dict(self.lane_json("chart-fix"), id="other", path=os.path.join(self.root, "other"))
        real, seen = lanelib.write_at, []

        def write(*args):
            seen.append(([x["id"] for x in self.repo.lanes()], list(self.repo.rejected)))
            real(*args)
        with mock.patch.object(lanelib, "write_at", write):
            lanelib.write_lane_json(self.repo, "other", lane)
        self.assertEqual(seen, [(["chart-fix"], [])])
        self.assertEqual([x["id"] for x in self.repo.lanes()], ["chart-fix", "other"])

    def test_a_new_lane_whose_record_fails_to_write_leaves_no_folder(self):
        before = sorted(os.listdir(os.path.join(self.common, "lanes")))
        with mock.patch.object(lanelib, "write_at", side_effect=OSError(28, "No space left")), \
                self.assertRaises(OSError):
            lanelib.write_lane_json(self.repo, "other", dict(self.lane_json("chart-fix"), id="other"))
        self.assertEqual(sorted(os.listdir(os.path.join(self.common, "lanes"))), before)

    def test_a_folder_that_goes_meanwhile_is_a_closed_lane(self):
        os.unlink(self.rec)
        real = lanelib.read_record

        def closed(repo, lane_id):
            shutil.rmtree(self.dir)
            return real(repo, lane_id)
        with mock.patch.object(lanelib, "read_record", closed):
            self.assertEqual(self.repo.lanes(), [])
        self.assertEqual(self.repo.rejected, [])

    def test_asks_and_trial_say_a_lane_was_left_out(self):
        self.lane("new", "other")
        os.unlink(self.rec)
        self.assertIn("left out lanes/chart-fix", self.run_lane("asks").stderr)
        lane_mod = test_cli.load_lane_script()
        with mock.patch.object(lane_mod, "warn") as warned:
            lane_mod.trial_lanes(self.repo, {"id": "other"}, [], {})
        self.assertIn("left out lanes/chart-fix", warned.call_args.args[0])

    def test_done_never_shows_a_folder_without_its_record(self):
        # Listed at every step of the final delete, the closing lane is whole or gone.
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)
        lane_mod = test_cli.load_lane_script()
        real, seen = lane_mod.shutil.rmtree, []

        def watched(target, *args, **kw):
            if "chart-fix" in os.path.basename(str(target)) and kw.get("dir_fd") is not None:
                seen.append(os.path.lexists(self.dir))
            return real(target, *args, **kw)
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod.shutil, "rmtree", watched):
                lane_mod.cmd_done(test_cli.argparse.Namespace(id="chart-fix", abandon=False))
        finally:
            os.chdir(cwd)
        self.assertFalse(seen[-1], "the folder was deleted in place, file by file")
        self.assertEqual([n for n in os.listdir(os.path.join(self.common, "lanes"))
                          if "chart-fix" in n], [])

    def test_a_closed_lanes_ticket_makes_no_folder(self):
        lane_mod = test_cli.load_lane_script()
        ticket = {"lane": "gone", "id": "t1", "lock": "suite"}
        with self.assertRaisesRegex(lane_mod.LaneError, "gone"):
            lane_mod.mark_spent(self.repo, ticket, ["true"])
        self.assertFalse(os.path.lexists(os.path.join(self.common, "lanes", "gone")))


if __name__ == "__main__":
    unittest.main()
