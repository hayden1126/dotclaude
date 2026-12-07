"""setup.sh's macOS PATH block: on Darwin it makes ~/.local/bin and keeps a marked block at the end
of ~/.zprofile that puts the dir first on PATH, ahead of Homebrew's bin, without stacking copies;
it moves the dir to the front of its own run's PATH too. Off Darwin it does nothing.

Each test cuts the block out of setup.sh and runs it in bash with a fake uname and a temp HOME;
marked-block.py runs for real. The zsh tests source the written ~/.zprofile in a login zsh and
skip where no zsh is installed."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUP = os.path.join(REPO, "setup.sh")
START = "# >>> dotclaude PATH (setup.sh) >>>"


def block():
    """The say and warn helpers, then setup.sh's macOS ~/.local/bin block, then a line printing
    the run's PATH."""
    with open(SETUP) as f:
        text = f.read()
    helpers = text[text.index("say()"):text.index("# ----", text.index("say()"))]
    start = text.index("# macOS has no ~/.local/bin")
    end = text.index("\nfi\n", start) + 4
    return helpers + text[start:end] + 'echo "PATH=$PATH"\n'


class MacPath(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.bin = os.path.join(self.home, "fakebin")
        os.makedirs(self.bin)
        self.local = os.path.join(self.home, ".local", "bin")
        self.zprofile = os.path.join(self.home, ".zprofile")

    def run_block(self, os_name="Darwin", path=None, shell="/bin/zsh"):
        with open(os.path.join(self.bin, "uname"), "w") as f:
            f.write(f"#!/bin/sh\necho {os_name}\n")
        os.chmod(os.path.join(self.bin, "uname"), 0o755)
        path = path if path is not None else f"/opt/homebrew/bin:{self.local}:/usr/bin:/bin"
        p = subprocess.run(["bash", "-euo", "pipefail", "-c", block()], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=30,
                           env={"PATH": f"{self.bin}:{path}", "HOME": self.home, "SHELL": shell,
                                "REPO_DIR": REPO, "TS": "1"})
        self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def run_path(self, p):
        return p.stdout.rsplit("PATH=", 1)[1].strip().split(":")

    def read(self):
        with open(self.zprofile) as f:
            return f.read()

    def test_darwin_writes_the_block_and_makes_the_dir(self):
        with open(self.zprofile, "w") as f:
            f.write('eval "$(/opt/homebrew/bin/brew shellenv)"\n')
        p = self.run_block()
        self.assertTrue(os.path.isdir(self.local))
        text = self.read()
        self.assertTrue(text.startswith('eval "$(/opt/homebrew/bin/brew shellenv)"\n\n' + START))
        self.assertTrue(text.endswith("# <<< dotclaude PATH <<<\n"))
        self.assertTrue(os.path.exists(self.zprofile + ".pre-dotclaude-1"))
        self.assertNotIn("reads no ~/.zprofile", p.stderr)

    def test_the_run_puts_the_dir_first_once(self):
        # /bin last: a Mac keeps mkdir there, where Linux has it in /usr/bin too.
        p = self.run_block(path=f"/opt/homebrew/bin:{self.local}:/usr/bin:{self.local}:/bin")
        got = self.run_path(p)
        self.assertEqual(got[:2], [self.local, self.bin])  # then the fake uname's dir
        self.assertEqual(got.count(self.local), 1)
        self.assertEqual(got[2:], ["/opt/homebrew/bin", "/usr/bin", "/bin"])

    def test_a_rerun_changes_nothing(self):
        self.run_block()
        first = self.read()
        p = self.run_block()
        self.assertIn("already up to date", p.stdout)
        self.assertEqual(self.read(), first)

    def test_linux_writes_nothing(self):
        p = self.run_block(os_name="Linux")
        self.assertFalse(os.path.exists(self.zprofile))
        self.assertFalse(os.path.exists(self.local))
        self.assertEqual(self.run_path(p)[0], self.bin)

    def test_another_login_shell_is_told(self):
        p = self.run_block(shell="/opt/homebrew/bin/fish")
        self.assertIn("reads no ~/.zprofile", p.stderr)

    @unittest.skipUnless(shutil.which("zsh"), "no zsh")
    def test_a_login_zsh_puts_the_dir_ahead_of_homebrew_without_copies(self):
        with open(self.zprofile, "w") as f:
            f.write('export PATH="/opt/homebrew/bin:$PATH"\n')  # what brew shellenv does
        self.run_block()
        nested = 'zsh -lc "print -r -- \\$PATH"'  # a login shell inside one: tmux's panes
        p = subprocess.run(["zsh", "-lc", nested], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
                           env={"HOME": self.home, "PATH": "/usr/bin:/bin"})
        self.assertEqual(p.returncode, 0, p.stderr)
        got = p.stdout.strip().split(":")
        self.assertEqual(got[0], self.local)
        self.assertEqual(got.count(self.local), 1)
        self.assertLess(got.index(self.local), got.index("/opt/homebrew/bin"))

    @unittest.skipUnless(shutil.which("zsh"), "no zsh")
    def test_a_home_with_spaces_and_glob_characters_is_matched_literally(self):
        self.home = os.path.join(self.home, "a b*[x]")
        os.makedirs(self.home)
        self.local = os.path.join(self.home, ".local", "bin")
        self.zprofile = os.path.join(self.home, ".zprofile")
        self.run_block()
        p = subprocess.run(["zsh", "-lc", "print -r -- $PATH"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=30, env={"HOME": self.home,
                                            "PATH": f"/usr/bin:{self.local}:/bin"})
        got = p.stdout.strip().split(":")
        if sys.platform == "darwin":  # /etc/zprofile's path_helper adds /etc/paths' entries
            got = [d for d in got if d in (self.local, "/usr/bin", "/bin")]
        self.assertEqual(got, [self.local, "/usr/bin", "/bin"])


if __name__ == "__main__":
    unittest.main()
