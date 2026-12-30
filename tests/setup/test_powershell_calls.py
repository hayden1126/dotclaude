"""Every PowerShell this repo starts, or tells you to start, runs with -NoProfile, so nobody's
profile script runs with it (stdlib only; nothing is started).

A call is a PowerShell name whose next word is an option, in a shell line, an argv list or a doc.
-NoProfile must be the first one: PowerShell reads what follows -File or -Command as that script's.
The names and the variables that hold its path are in NAME; a caller with a new variable adds it."""
import os
import re
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NAME = r"(?:\b(?:powershell|pwsh)(?:\.exe)?(?:\(\))?|\$\{?PS\}?|\$POWERSHELL|\[ps(?=,))"
# Between the name and its first option: quotes, commas, a line's end with its continuation, and
# the scheduled task's own -Argument, whose string holds PowerShell's options.
GAP = r"[\"']?(?:[\s,\"'`\\]|-Argument\b)+"
CALL = re.compile(NAME + GAP + r"(-[A-Za-z]\w*)", re.I)


def first_options(text):
    """(line number, first option) of each PowerShell call in text."""
    return [(text.count("\n", 0, m.start()) + 1, m[1]) for m in CALL.finditer(text)]


def tracked():
    out = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True)
    return [p for p in out.stdout.decode().split("\0") if p]


class PowerShellCalls(unittest.TestCase):
    def test_every_call_skips_the_profile(self):
        found, bad = set(), []
        for path in tracked():
            full = os.path.join(REPO, path)
            if path == os.path.relpath(os.path.abspath(__file__), REPO) or not os.path.isfile(full):
                continue
            with open(full, encoding="utf-8", errors="replace") as f:
                for line, option in first_options(f.read()):
                    found.add(path)
                    if option.lower() != "-noprofile":
                        bad.append(f"{path}:{line} starts with {option}")
        self.assertEqual(bad, [], "put -NoProfile first")
        # The scan sees each way the repo spells one.
        for path in ("hooks/notify.sh", "hooks/session-pane.sh", "skills/pass/scripts/pass-respawn",
                     "bin/chrome-bg", "bin/chrome-time", "bin/thermal-log", "tmux/paste-inbox",
                     "setup-thermal-log.sh", "thermal-log-win/install.ps1", "laptop/remote-paste.ahk",
                     "laptop/install-remote-paste.ps1", "chrome-debug.ps1", "README.md"):
            self.assertIn(path, found)

    def test_the_scan_catches_a_call_without_it(self):
        for text in ('( powershell.exe -c "x" & )', "powershell -ExecutionPolicy Bypass -File a.ps1",
                     'powershell.exe \\\n  -File "$p"', '[powershell, "-File", path]',
                     '[powershell(), "-Command", x]', '"$PS" -Command x', '[ps, "-Command", x]',
                     "-Execute $PowerShell `\n  -Argument \"-File x\"", "pwsh -c x",
                     "powershell -File a.ps1 -NoProfile"):
            with self.subTest(text=text):
                self.assertEqual([o.lower() != "-noprofile" for _, o in first_options(text)], [True])
        for text in ("Bash(powershell.exe *)", "powershell.exe is missing", "powershell exit 1"):
            with self.subTest(text=text):
                self.assertEqual(first_options(text), [])


if __name__ == "__main__":
    unittest.main()
