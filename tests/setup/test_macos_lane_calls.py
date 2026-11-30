"""setup.sh's calls into the lane tool on a python without os.O_PATH (macOS has none): the
DA15/DA16 tamper check (lanelib.py git-tamper), and lane's open_window and demote_marks on the
stores' dir. Each runs in a child python with O_PATH deleted. The tamper check and the link
case walk lanelib.open_dir's O_RDONLY fallback; open_window and demote_marks don't reach it, so
their case only shows they run without the flag. On the Mac, the missing flag crashed the
check, and setup.sh read the crash as tampering and stopped."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LANELIB = os.path.join(REPO, "skills", "lanes", "scripts", "lanelib.py")
LANE = os.path.join(REPO, "skills", "lanes", "scripts", "lane")

NO_O_PATH = "import os\nif hasattr(os, 'O_PATH'):\n    del os.O_PATH\n"


def run(code, *args):
    return subprocess.run([sys.executable, "-I", "-c", NO_O_PATH + code, *args],
                          capture_output=True, text=True, timeout=60)


LOAD_LANE = """
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("lane_cli", sys.argv[1])
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("lane_cli", loader))
loader.exec_module(mod)
"""


class WithoutOPath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="macos-lane-calls-")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.tmp])

    def test_the_tamper_check_passes_a_clean_repo(self):
        repo = os.path.join(self.tmp, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        p = run("import runpy, sys\nsys.argv = sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n",
                LANELIB, "git-tamper", os.path.join(repo, ".git"))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_the_tamper_check_still_finds_a_finding(self):
        repo = os.path.join(self.tmp, "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        open(os.path.join(repo, ".git", "shallow"), "w").close()
        p = run("import runpy, sys\nsys.argv = sys.argv[1:]\n"
                "runpy.run_path(sys.argv[0], run_name='__main__')\n",
                LANELIB, "git-tamper", os.path.join(repo, ".git"))
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("shallow", p.stdout)

    def test_open_dir_still_refuses_a_link_on_the_way(self):
        os.makedirs(os.path.join(self.tmp, "real", "inner"))
        os.symlink(os.path.join(self.tmp, "real"), os.path.join(self.tmp, "link"))
        p = run("import importlib.util, sys\n"
                "spec = importlib.util.spec_from_file_location('lanelib', sys.argv[1])\n"
                "lib = importlib.util.module_from_spec(spec); spec.loader.exec_module(lib)\n"
                "os.close(lib.open_dir(sys.argv[2], 'real/inner'))\n"
                "try:\n    lib.open_dir(sys.argv[2], 'link/inner')\n"
                "except OSError as e:\n    print('refused', e.errno)\n",
                LANELIB, self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.startswith("refused "), p.stdout)

    def test_setup_s_window_and_demote_calls_run(self):
        home = os.path.join(self.tmp, "home")
        marks = os.path.join(home, ".local", "state", "dotclaude", "verified", "new-lanes")
        os.makedirs(marks, mode=0o700)
        os.chmod(os.path.dirname(marks), 0o700)
        with open(os.path.join(marks, "x.json"), "w") as f:
            json.dump({"verified": True, "lane": "x"}, f)
        p = run(LOAD_LANE + "mod.open_window(sys.argv[2])\nprint(mod.demote_marks(sys.argv[2]))\n",
                LANE, home)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("demoted", p.stdout)
        self.assertIn("x.json", p.stdout)
        with open(os.path.join(marks, "x.json")) as f:
            self.assertEqual(json.load(f), {"verified": False, "lane": "x"})


if __name__ == "__main__":
    unittest.main()
