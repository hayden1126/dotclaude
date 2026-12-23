"""`lane ls` in dotclaude names the setup improver's stale collector and its unread moments
(hooks/improver_collect.py, board_line). tests/setup/test_improver.py holds the line's cases."""
import contextlib
import io
import json
import os
import time
import unittest
from unittest import mock

import test_cli
from _fixture import LanesRepo

DAY = 86400


class ImproverBoard(LanesRepo):
    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "improver")
        self.dotclaude()

    def dotclaude(self):
        for f in ("install-state.py", "setup.sh"):  # untracked at the root
            self.write(os.path.join(self.main, f), "#\n")

    def save(self, moments=0, **state):
        now = time.time()  # wall clock: lane reads the real one
        fine = {"started": now - DAY, "finished": now - DAY + 60, "passed": now - DAY,
                "first_seen": now - 90 * DAY, "read": now - 3 * DAY}
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, "state.json"), "w") as f:
            json.dump({**fine, **state}, f)
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 2 * DAY))
        with open(os.path.join(self.state, "reading.jsonl"), "w") as f:
            f.writelines(json.dumps({"at": at, "text": "private words"}) + "\n"
                         for _ in range(moments))

    def lines(self, **kw):
        return [x for x in self.lane("ls", **kw).splitlines() if x.startswith("improver: ")]

    def test_stale_failed_and_fresh(self):
        self.assertEqual(self.lines(), [])  # it never ran here
        self.save()
        self.assertEqual(self.lines(), [])
        self.save(passed=time.time() - 15 * DAY)
        self.assertEqual(self.lines(), ["improver: no run has passed for 14 days"])
        self.save(moments=2, error="boom\x1b[31m")
        (line,) = self.lines()
        self.assertIn("the last run failed: boom", line)
        self.assertIn("2 moments unread since ", line)
        self.assertNotIn("\x1b", line)
        self.assertNotIn("private words", line)
        self.assertNotIn("improver", self.lane("ls", "--json"))

    def test_another_repo_says_nothing(self):
        for f in ("install-state.py", "setup.sh"):
            os.remove(os.path.join(self.main, f))
        self.save(error="boom")
        self.assertEqual(self.lines(), [])

    def board(self, module=None):
        """The board run in process: (its text, its warnings)."""
        lane_mod = test_cli.load_lane_script()
        cwd, out = os.getcwd(), io.StringIO()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "hook_module", module or lane_mod.hook_module), \
                    mock.patch.object(lane_mod, "warn") as warned, \
                    contextlib.redirect_stdout(out):
                lane_mod.cmd_ls(lane_mod.parser().parse_args(["ls"]))
        finally:
            os.chdir(cwd)
        return out.getvalue(), " ".join(c.args[0] for c in warned.call_args_list)

    def test_a_failure_warns_and_the_board_still_shows(self):
        self.save()
        with open(os.path.join(self.state, "state.json"), "w") as f:
            f.write("{")
        out, warned = self.board()
        self.assertIn("no lanes", out)
        self.assertIn("improver line unknown (Failure: ", warned)
        out, warned = self.board(lambda name: None)
        self.assertIn("no lanes", out)
        self.assertIn("improver line unknown (ImportError: ", warned)


if __name__ == "__main__":
    unittest.main()
