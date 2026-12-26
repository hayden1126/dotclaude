"""Which lanes the lead's Tray says have stopped on a dialog (skills/tray/scripts/traydialogs.py). live.py
opens the three kinds in real sessions."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/tray/scripts"))
import traydialogs  # noqa: E402
import traystore  # noqa: E402
from trayview import Dialog  # noqa: E402

lanelib = traystore.lanelib()


class Dialogs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.folders = {name: str(self.root / name) for name in ("shop", "docs")}
        for path in (*self.folders.values(), self.root / "sessions"):
            os.makedirs(path)
        config = mock.patch.object(lanelib, "config_dir", lambda: str(self.root))
        config.start()
        self.addCleanup(config.stop)
        self.asked, self.plans = 0, set()

    def session(self, sid, lane="shop", ago=60.0, **fields):
        """A session file of a process that runs: this one's, unless a pid is given."""
        pid = fields.pop("pid", os.getpid())
        stat = lanelib.proc_stat(pid)
        self.number = getattr(self, "number", 0) + 1
        said = {"pid": pid, "procStart": str(stat[3]) if stat else "1", "sessionId": sid,
                "cwd": self.folders.get(lane, lane), "kind": "interactive", "status": "waiting",
                "waitingFor": "input needed", "statusUpdatedAt": (time.time() - ago) * 1000,  # wall clock
                "tmux": "view-1:@16.%20", **fields}
        path = self.root / f"sessions/{self.number}.json"
        path.write_text(json.dumps(said))
        return path

    def tabs(self):
        self.asked += 1
        return {"@16": 9, "@17": 4}

    def found(self):
        return traydialogs.dialogs(self.folders, self.tabs, lambda: self.plans)

    def test_a_question(self):
        self.session("a")
        self.assertEqual(self.found(), {"shop": Dialog("question", 9)})

    def test_a_plan_is_a_permission_that_the_lanes_own_session_calls_a_plan(self):
        self.plans = {"shop"}
        path = self.session("a", waitingFor="permission prompt")
        self.session("b", "docs", waitingFor="permission prompt")
        self.assertEqual(self.found(), {"shop": Dialog("plan", 9), "docs": Dialog("permission", 9)})
        path.unlink()
        self.session("a")  # one that was killed in a plan still says so
        self.assertEqual(self.found()["shop"], Dialog("question", 9))

    def test_what_is_no_dialog_of_a_lane(self):
        gone = subprocess.Popen(["true"])
        gone.wait()
        for fields in ({"status": "busy"}, {"status": "idle"}, {"waitingFor": "dialog open"}, {"kind": "bg"}, {"ago": 2.0},
                       {"statusUpdatedAt": None}, {"lane": str(self.root)}, {"pid": gone.pid},
                       {"cwd": None}, {"cwd": self.folders["shop"] + "-2"}):
            with self.subTest(fields=fields):
                path = self.session("a", **fields)
                self.assertEqual(self.found(), {})
                path.unlink()
        self.assertEqual(self.asked, 0)  # tmux isn't asked for nothing

    def test_a_clock_that_was_set_back_hides_none(self):
        self.session("a", ago=-3600)
        self.assertEqual(self.found(), {"shop": Dialog("question", 9)})

    def test_the_one_that_waits_longest_and_a_tab_that_is_not_known(self):
        self.session("a", ago=10, tmux="view-1:@17.%3")
        self.session("b", ago=90)
        self.session("c", "docs", tmux="view-9:@99.%1")
        self.assertEqual(self.found(), {"shop": Dialog("question", 9), "docs": Dialog("question", None)})
        self.session("d", ago=95, tmux=None)
        self.assertEqual(self.found()["shop"], Dialog("question", None))


if __name__ == "__main__":
    unittest.main()
