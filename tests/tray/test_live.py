"""The live cases (live.py) under unittest: real Claude Code sessions with scripted replies, so no
usage. tmux and Claude Code can't run in the Bash sandbox, so there, and without either program,
this skips and says so: a green `tests/tray` run from the sandbox has not run them."""
import shutil
import unittest
from concurrent.futures import ThreadPoolExecutor

import live
from rig import lanelib, no_real_state


class Live(unittest.TestCase):
    def test_every_case(self):
        if not lanelib.pids_visible():
            self.skipTest("needs the Bash sandbox off: python3 tests/tray/live.py")
        for program in ("tmux", "claude"):
            if shutil.which(program) is None:
                self.skipTest(f"{program} is not installed")
        with no_real_state(), ThreadPoolExecutor(live.JOBS) as pool:
            for checks in pool.map(live.run, live.CASES):
                for what, ok, why in checks:
                    with self.subTest(what):
                        self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()
