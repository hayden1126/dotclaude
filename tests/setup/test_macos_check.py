"""hooks/macos-check.sh: on macOS, the .vscode install line at every session start, plus a
warning when the session's PATH lacks Homebrew's python3, bash or timeout. Silent elsewhere.

Fakes first on PATH: uname answers the test's OS, and python3 reports the test's version. The
bash branch can't be faked (the check reads the running bash's BASH_VERSINFO, and these tests
run bash 5), so only the python3 and timeout branches run here."""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "macos-check.sh")
VSCODE = "denies writes to any .vscode directory"
WARN = "lacks Homebrew's tools"


class MacosCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)

    def fake(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def run_hook(self, os_name="Darwin", py=None, timeout="timeout"):
        self.fake("uname", f"echo {os_name}")
        if py:
            real = shutil.which("python3")
            self.fake("python3", f'exec {real} -I -c "import sys; sys.version_info = {py}\n$3"')
        else:
            os.symlink(shutil.which("python3"), os.path.join(self.bin, "python3"))
        if timeout:
            os.symlink(shutil.which("timeout"), os.path.join(self.bin, timeout))
        p = subprocess.run([shutil.which("bash"), HOOK], input="{}", capture_output=True,
                           text=True, timeout=10, env={"PATH": self.bin, "HOME": self.tmp})
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def test_silent_off_macos(self):
        self.assertEqual(self.run_hook("Linux", py=(3, 9, 6, "final", 0), timeout=None), "")

    def test_a_ready_mac_gets_the_vscode_line_only(self):
        for timeout in ("timeout", "gtimeout"):
            with self.subTest(timeout=timeout):
                self.setUp()
                out = self.run_hook(timeout=timeout)
                self.assertEqual(len(out.splitlines()), 1, out)
                self.assertIn(VSCODE, out)
                self.assertIn("never retry it outside the sandbox", out)

    def test_apple_s_python_is_named(self):
        out = self.run_hook(py=(3, 9, 6, "final", 0))
        self.assertIn(VSCODE, out)
        self.assertIn(WARN + " (python3 3.9.6 (needs 3.12 or newer))", out)
        self.assertIn("brew install bash python coreutils", out)

    def test_no_timeout_is_named(self):
        out = self.run_hook(timeout=None)
        self.assertIn(WARN + " (no timeout or gtimeout)", out)

    def test_both_missing_are_listed_together(self):
        out = self.run_hook(py=(3, 11, 2, "final", 0), timeout=None)
        self.assertIn("(python3 3.11.2 (needs 3.12 or newer), no timeout or gtimeout)", out)

    def test_settings_start_it_on_every_session_start_failing_open(self):
        import json
        with open(os.path.join(REPO, "settings.json")) as f:
            entries = json.load(f)["hooks"]["SessionStart"]
        (entry,) = [e for e in entries if any("macos-check" in h["command"] for h in e["hooks"])]
        self.assertNotIn("matcher", entry)  # compact too: the line must outlive a summary
        (h,) = entry["hooks"]
        self.assertEqual(h["command"], 'bash "$HOME/.claude/hooks/macos-check.sh"')
        self.assertLessEqual(h["timeout"], 5)
        self.assertTrue(os.access(HOOK, os.X_OK))


if __name__ == "__main__":
    unittest.main()
