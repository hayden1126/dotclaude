"""hooks/disk-free.sh: a SessionStart hook that tells the person, in a systemMessage, when C: has
less free space than the warning line ($XDG_CONFIG_HOME/dotclaude/disk-free-min-gb, default
50 GB). Each test runs the hook with bash on a JSON payload, the way Claude Code does, with a
fake `df` first on PATH. WSL only: the hook stays silent where /mnt/c doesn't exist."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "disk-free.sh")
GIB = 1 << 30


def thermal_log():
    loader = importlib.machinery.SourceFileLoader("thermal_log_parity",
                                                  os.path.join(REPO, "bin", "thermal-log"))
    spec = importlib.util.spec_from_loader("thermal_log_parity", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@unittest.skipUnless(os.path.isdir("/mnt/c"), "WSL only: no /mnt/c")
class DiskFree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        for d in ("home", "config", "bin"):
            os.mkdir(os.path.join(self.tmp, d))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        self.env.update(HOME=os.path.join(self.tmp, "home"),
                        XDG_CONFIG_HOME=os.path.join(self.tmp, "config"),
                        PATH=os.path.join(self.tmp, "bin") + ":/usr/bin:/bin")
        self.args = os.path.join(self.tmp, "df-args")

    def fake_df(self, body):
        path = os.path.join(self.tmp, "bin", "df")
        with open(path, "w") as f:
            f.write(f'#!/bin/bash\nprintf "%s\\n" "$@" > {self.args!r}\n{body}\n')
        os.chmod(path, 0o755)

    def avail(self, n):
        self.fake_df(f"echo '    Avail'; echo ' {n}'")

    def set_min(self, text):
        os.makedirs(os.path.join(self.tmp, "config", "dotclaude"), exist_ok=True)
        with open(os.path.join(self.tmp, "config", "dotclaude", "disk-free-min-gb"), "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())

    def run_hook(self):
        start = time.monotonic()
        p = subprocess.run(["bash", HOOK], input=json.dumps({"source": "startup"}), env=self.env,
                           capture_output=True, text=True, timeout=10)
        return p, time.monotonic() - start

    def message(self):
        p, _ = self.run_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["systemMessage"] if p.stdout.strip() else None

    def test_under_the_line(self):
        self.avail(40 * GIB + GIB // 2)
        self.assertEqual(self.message(),
                         "C: has 40 GB free, under the 50 GB warning line: free space before "
                         "Docker or WSL fills it (docs/thermal-log.md, Disk)")
        with open(self.args) as f:
            self.assertEqual(f.read().split(), ["-B1", "--output=avail", "/mnt/c"])

    def test_over_the_line_silent(self):
        self.avail(50 * GIB)
        self.assertIsNone(self.message())

    def test_line_from_the_file(self):
        self.avail(79 * GIB)
        self.set_min("100\n")
        self.assertIn("C: has 79 GB free, under the 100 GB warning line", self.message())

    def test_first_line_ends_trimmed_like_thermal_log(self):
        self.avail(45 * GIB)
        for text, line in ((" 100 \n", 100), ("100\nabc", 100), ("1 00", 50), ("\n100", 50)):
            self.set_min(text)
            self.assertIn(f"under the {line} GB", self.message(), text)

    def test_the_same_line_as_thermal_log(self):
        # The toast and this line warn at one line: both read the file by one rule.
        tl = thermal_log()
        tl.DISK_MIN_FILE = os.path.join(self.tmp, "config", "dotclaude", "disk-free-min-gb")
        self.avail(0)  # under any line, so the message always names the line
        for raw in (b"70\r\n", b" \t70 \r\n", b"70\r\r\n", b"\r70\n", b"70\n# \xc3\xa9",
                    b"70\nabc", b"1 00", b"\n100", b"0070", b"7" * 7, b"\xd9\xa7\xd9\xa0",
                    b" " * 70 + b"70", b"70" + b" " * 70, b"7\x000\n", b"\x00" * 64 + b"70", b""):
            self.set_min(raw)
            want = tl.disk_min_gb()
            self.assertIn(f"under the {want} GB warning line", self.message(), raw)

    def test_bad_line_falls_back_to_50(self):
        self.avail(45 * GIB)
        for bad in ("abc", "0", "-3", "1.5", "9999999", "", "$(touch x)"):
            self.set_min(bad)
            self.assertIn("under the 50 GB warning line", self.message(), bad)

    def test_df_failing_or_odd_is_silent(self):
        for body in ("exit 1", "echo Avail", "echo Avail; echo lots", "echo Avail; echo -5",
                     "echo Avail; echo 99999999999999999999999"):
            self.fake_df(body)
            self.assertIsNone(self.message(), body)

    def test_a_fifo_line_file_is_skipped(self):
        self.avail(45 * GIB)
        os.makedirs(os.path.join(self.tmp, "config", "dotclaude"))
        os.mkfifo(os.path.join(self.tmp, "config", "dotclaude", "disk-free-min-gb"))
        self.assertIn("under the 50 GB warning line", self.message())

    def test_a_hung_df_is_cut_short(self):
        self.fake_df("exec sleep 20")
        p, took = self.run_hook()
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertLess(took, 5)


class Wiring(unittest.TestCase):
    def test_settings_runs_it_at_session_start(self):
        with open(os.path.join(REPO, "settings.json")) as f:
            s = json.load(f)
        cmd = 'bash "$HOME/.claude/hooks/disk-free.sh"'
        (entry,) = [e for e in s["hooks"]["SessionStart"]
                    if any(h["command"] == cmd for h in e["hooks"])]
        self.assertEqual(entry["matcher"], "startup|resume|fork")  # once per session
        (h,) = entry["hooks"]
        self.assertLessEqual(h["timeout"], 5)  # the first reply waits for SessionStart hooks
        self.assertTrue(os.access(HOOK, os.X_OK))


if __name__ == "__main__":
    unittest.main()
