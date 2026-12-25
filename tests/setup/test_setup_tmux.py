"""setup-tmux.sh: links the status, restore, saved-chats, pass-last, paste-inbox, tab-bar and
mute scripts, upserts one marked source-file block into ~/.tmux.conf, keeps the user's own lines,
and is idempotent (stdlib only)."""
import glob
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WSL = "6.6.87.2-microsoft-standard-WSL2"  # a WSL2 kernel's `uname -r`
SCRIPT = os.path.join(REPO, "setup-tmux.sh")


class SetupTmux(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        stubs = os.path.join(self.home, "stubs")
        os.mkdir(stubs)
        with open(os.path.join(stubs, "tmux"), "w") as f:
            f.write("#!/usr/bin/env bash\nexit 1\n")  # `tmux info` fails: no server running
        os.chmod(os.path.join(stubs, "tmux"), 0o755)
        self.env = {**os.environ, "HOME": self.home,
                    "PATH": stubs + os.pathsep + os.environ["PATH"]}
        self.conf = os.path.join(self.home, ".tmux.conf")

    def kernel(self, system, release):
        """A uname in the stubs dir answering -s with system and -r with release."""
        path = os.path.join(self.home, "stubs", "uname")
        with open(path, "w") as f:
            f.write(f'#!/bin/sh\ncase "$1" in -r) echo "{release}" ;; *) echo "{system}" ;; esac\n')
        os.chmod(path, 0o755)

    def run_setup(self, *args):
        p = subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True,
                           timeout=30, env=self.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def darwin_stubs(self, *tools):
        """A PATH of only the tmux stub, a uname saying Darwin and links to `tools`."""
        d = os.path.join(self.home, "mac")
        os.mkdir(d)
        with open(os.path.join(d, "uname"), "w") as f:
            f.write("#!/bin/sh\necho Darwin\n")
        os.chmod(os.path.join(d, "uname"), 0o755)
        os.symlink(os.path.join(self.home, "stubs", "tmux"), os.path.join(d, "tmux"))
        for t in tools:
            os.symlink(shutil.which(t), os.path.join(d, t))
        return d

    def test_macos_without_flock_stops_before_changing_anything(self):
        d = self.darwin_stubs("bash", "dirname", "readlink", "date", "python3")
        p = subprocess.run(["bash", SCRIPT], capture_output=True, text=True, timeout=30,
                           env={**self.env, "PATH": d})
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("claude-restore needs flock. Run: brew install flock", p.stderr)
        self.assertFalse(os.path.exists(self.conf))

    def test_macos_with_homebrew_s_tools_installs(self):
        d = self.darwin_stubs()
        self.env["PATH"] = d + os.pathsep + self.env["PATH"]  # flock and bash 5 from the host
        self.run_setup()
        self.assertIn("tmux/claude.conf", self.read())

    def read(self):
        with open(self.conf) as f:
            return f.read()

    def test_the_installers_are_executable(self):
        # README says ./setup-tmux.sh; the other tests call it through bash, which hides a mode bug.
        for path in (SCRIPT, os.path.join(REPO, "tmux", "tmux-claude-status"),
                     os.path.join(REPO, "tmux", "claude-restore"),
                     os.path.join(REPO, "tmux", "claude-saved"),
                     os.path.join(REPO, "tmux", "pass-last"),
                     os.path.join(REPO, "tmux", "paste-inbox"),
                     os.path.join(REPO, "tmux", "tmux-tab-bar"),
                     os.path.join(REPO, "tmux", "claude-mute")):
            with self.subTest(path=path):
                self.assertTrue(os.access(path, os.X_OK))

    def test_a_fresh_home_gets_the_link_and_the_claude_block(self):
        self.kernel("Linux", WSL)
        self.run_setup()
        for name in ("tmux-claude-status", "claude-restore", "claude-saved", "pass-last",
                     "paste-inbox", "tmux-tab-bar", "claude-mute"):
            link = os.path.join(self.home, ".local", "bin", name)
            self.assertEqual(os.readlink(link), os.path.join(REPO, "tmux", name))
        conf = self.read()
        self.assertIn(f'source-file "{REPO}/tmux/claude.conf"', conf)
        self.assertNotIn("base.conf", conf)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".tmux-cheatsheet.txt")))

    def test_paste_inbox_is_linked_on_wsl_only(self):
        # Alt+V's inbox fills only through wsl.exe from the laptop, and the script's shebang is
        # /usr/bin/python3, which is 3.9 on a Mac.
        inbox = os.path.join(self.home, ".local", "bin", "paste-inbox")
        for system, release in (("Linux", "6.8.0-45-generic"), ("Darwin", "25.0.0")):
            with self.subTest(system=system):
                self.kernel(system, release)
                if system == "Darwin":  # the macOS check wants bash 5 and flock: the host's
                    if not shutil.which("flock"):
                        self.skipTest("needs flock on PATH")
                self.run_setup()
                self.assertFalse(os.path.lexists(inbox))
                self.assertTrue(os.path.islink(os.path.join(self.home, ".local", "bin",
                                                            "claude-restore")))

    def test_a_link_a_wsl_install_left_goes_elsewhere(self):
        inbox = os.path.join(self.home, ".local", "bin", "paste-inbox")
        self.kernel("Linux", WSL)
        self.run_setup()
        self.assertTrue(os.path.islink(inbox))
        self.kernel("Linux", "6.8.0-45-generic")
        p = self.run_setup()
        self.assertFalse(os.path.lexists(inbox))
        self.assertIn(f"removed {inbox}", p.stdout + p.stderr)
        with open(inbox, "w") as f:  # a file of the user's own stays
            f.write("mine\n")
        self.run_setup()
        with open(inbox) as f:
            self.assertEqual(f.read(), "mine\n")

    def test_own_lines_are_kept_and_the_block_goes_last(self):
        with open(self.conf, "w") as f:
            f.write("set -g mouse off\n# mine\n")
        self.run_setup()
        conf = self.read()
        self.assertTrue(conf.startswith("set -g mouse off\n# mine\n"))
        self.assertTrue(conf.rstrip().endswith("# <<< dotclaude tmux <<<"))
        self.assertEqual(len(glob.glob(self.conf + ".pre-dotclaude-*")), 1)

    def test_a_rerun_changes_nothing(self):
        self.run_setup("--base")
        first = self.read()
        p = self.run_setup("--base")
        self.assertEqual(self.read(), first)
        self.assertIn("already up to date", p.stdout)
        self.assertEqual(first.count("dotclaude tmux (setup-tmux.sh)"), 1)

    def test_base_adds_and_a_plain_run_keeps_base_conf(self):
        # A plain re-run (say, to link a new script) once dropped base.conf, and the next tmux
        # server came up with no mouse or menus.
        self.run_setup("--base")
        conf = self.read()
        self.assertLess(conf.index("base.conf"), conf.index("claude.conf"))
        cheat = os.path.join(self.home, ".tmux-cheatsheet.txt")
        self.assertEqual(os.readlink(cheat), os.path.join(REPO, "tmux", "cheatsheet.txt"))
        p = self.run_setup()
        self.assertEqual(self.read(), conf)
        self.assertIn("already up to date", p.stdout)
        self.assertEqual(os.readlink(cheat), os.path.join(REPO, "tmux", "cheatsheet.txt"))

    def test_no_base_removes_base_conf_and_the_cheatsheet_link(self):
        self.run_setup("--base")
        self.run_setup("--no-base")
        conf = self.read()
        self.assertNotIn("base.conf", conf)
        self.assertIn("claude.conf", conf)
        self.assertFalse(os.path.lexists(os.path.join(self.home, ".tmux-cheatsheet.txt")))

    def test_base_and_no_base_together_are_rejected(self):
        p = subprocess.run(["bash", SCRIPT, "--base", "--no-base"], capture_output=True,
                           text=True, timeout=30, env=self.env)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(self.conf))

    def test_help_prints_the_whole_header(self):
        p = self.run_setup("--help")
        self.assertTrue(p.stdout.startswith("# setup-tmux.sh: "))
        self.assertIn("--no-base drop base.conf", p.stdout)
        self.assertIn("tmux-tab-bar and claude-mute into\n#", p.stdout)
        self.assertTrue(p.stdout.rstrip().endswith("(7, 6 off WSL; +1 with --base)."))

    def test_a_real_file_in_the_way_is_backed_up(self):
        bin_dir = os.path.join(self.home, ".local", "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "tmux-claude-status"), "w") as f:
            f.write("old\n")
        self.run_setup()
        self.assertTrue(os.path.islink(os.path.join(bin_dir, "tmux-claude-status")))
        self.assertEqual(len(glob.glob(os.path.join(bin_dir, "tmux-claude-status.pre-dotclaude-*"))), 1)

    def test_the_confs_parse_in_real_tmux(self):
        tmux = shutil.which("tmux", path=os.environ["PATH"])
        if not tmux:
            self.skipTest("tmux not installed")
        sock = os.path.join(self.home, "sock")
        for name in ("claude.conf", "base.conf"):
            with self.subTest(conf=name):
                p = subprocess.run([tmux, "-S", sock, "-f", "/dev/null", "new-session", "-d", ";",
                                    "source-file", os.path.join(REPO, "tmux", name)],
                                   capture_output=True, text=True, timeout=10)
                subprocess.run([tmux, "-S", sock, "kill-server"], capture_output=True)
                if "Operation not permitted" in p.stderr:
                    self.skipTest("the Bash sandbox blocks tmux's socket; run outside it")
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_reload_adds_no_terminal_features_in_real_tmux(self):
        tmux = shutil.which("tmux", path=os.environ["PATH"])
        if not tmux:
            self.skipTest("tmux not installed")
        server = [tmux, "-S", os.path.join(self.home, "sock"), "-f", "/dev/null"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("TMUX")}
        env["HOME"] = self.home

        def run(*args):
            return subprocess.run(server + list(args), capture_output=True, text=True, env=env,
                                  timeout=10)

        start = run("new-session", "-d", "sleep 60")
        if "Operation not permitted" in start.stderr:
            self.skipTest("the Bash sandbox blocks tmux's socket; run outside it")
        self.assertEqual(start.returncode, 0, start.stderr)
        self.addCleanup(run, "kill-server")
        loads = []
        for _ in range(2):
            p = run("source-file", os.path.join(REPO, "tmux", "claude.conf"))
            self.assertEqual(p.returncode, 0, p.stderr)
            loads.append(run("show-options", "-s", "terminal-features").stdout.splitlines())
        self.assertEqual(loads[1], loads[0])
        # Each value is <terminal>:<feature>[:<feature>...], after its index.
        features = [f for line in loads[0] for f in line.split(" ", 1)[1].split(":")[1:]]
        for feature in ("progressbar", "hyperlinks", "RGB"):
            self.assertEqual(features.count(feature), 1, loads[0])


if __name__ == "__main__":
    unittest.main()
