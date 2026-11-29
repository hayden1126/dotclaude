"""setup.sh's macOS prerequisite check: on Darwin it stops before changing anything unless the
PATH holds python3 >= 3.12, bash >= 5 and timeout or gtimeout (Apple ships python 3.9, bash 3.2
and no timeout). Off Darwin it does nothing.

Each test cuts the block out of setup.sh and runs it in bash with fakes first on PATH: uname,
python3 and bash answer what the test sets; timeout and gtimeout exist only when a test adds
them. The block must run under Apple's bash 3.2 too, since setup.sh starts with whatever bash
is on PATH; the tests can't run 3.2, so the block keeps to 3.2 syntax by review."""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUP = os.path.join(REPO, "setup.sh")


def block():
    """The say and warn helpers, then setup.sh's `# macOS prerequisites` block up to the next
    rule, then a line that proves the run went on."""
    with open(SETUP) as f:
        text = f.read()
    helpers = text[text.index("say()"):text.index("# ----", text.index("say()"))]
    start = text.index("# macOS prerequisites")
    end = text.index("\n# ----", text.index("\n# ----", start) + 1)
    return helpers + text[start:end] + "\necho went-on\n"


class Prereqs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        # Only the tools the block needs besides the fakes: no timeout unless a test adds one.
        for tool in ("cat", "printf", "sh", "env"):
            if shutil.which(tool):
                os.symlink(shutil.which(tool), os.path.join(self.bin, tool))
        self.real_bash = shutil.which("bash")

    def fake(self, name, body, shell="/bin/sh"):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f:
            f.write(f"#!{shell}\n" + body + "\n")
        os.chmod(path, 0o755)

    def machine(self, os_name="Darwin", py=(3, 13), bash=5, timeout=None):
        self.fake("uname", f"echo {os_name}")
        # python3 -I -c CODE: run CODE under the real python with sys.version_info faked.
        real_py = shutil.which("python3")
        self.fake("python3", f'''
code=$3
exec {real_py} -I -c "import sys; sys.version_info = {tuple(py) + (0,)}
$code"''')
        # bash -c CODE: the real bash with BASH_VERSINFO's major shadowed by a plain variable.
        self.fake("bash", f'''
if [ "$1" = --version ]; then echo "GNU bash, version {bash}.0.0"; exit 0; fi
code=$2
exec {self.real_bash} -c "major={bash}; ${{code//BASH_VERSINFO\\[0\\]/major}}"''', self.real_bash)
        if timeout:
            os.symlink(shutil.which("timeout"), os.path.join(self.bin, timeout))

    def run_block(self):
        env = {"PATH": self.bin, "HOME": self.tmp}
        return subprocess.run([self.real_bash, "-euo", "pipefail", "-c", block()],
                              capture_output=True, text=True, timeout=10, env=env)

    def test_a_ready_mac_goes_on(self):
        for timeout in ("timeout", "gtimeout"):
            with self.subTest(timeout=timeout):
                self.setUp()
                self.machine(timeout=timeout)
                p = self.run_block()
                self.assertEqual((p.returncode, p.stdout), (0, "went-on\n"), p.stderr)

    def test_linux_is_never_checked(self):
        self.machine(os_name="Linux", py=(3, 9), bash=3, timeout=None)
        p = self.run_block()
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "went-on\n", ""))

    def test_each_missing_piece_stops_the_run_and_names_the_fix(self):
        cases = ({"py": (3, 9)}, {"py": (3, 11)}, {"bash": 3}, {"bash": 4}, {"timeout": None})
        for case in cases:
            with self.subTest(**{k: str(v) for k, v in case.items()}):
                self.setUp()
                self.machine(**{"timeout": "gtimeout", **case})
                p = self.run_block()
                self.assertEqual((p.returncode, p.stdout), (1, ""), p.stderr)
                self.assertIn("brew install bash python coreutils", p.stderr)
                self.assertIn("before changing anything", p.stderr)

    def test_the_stop_names_only_what_is_missing(self):
        self.machine(py=(3, 9), bash=5, timeout="gtimeout")
        p = self.run_block()
        self.assertIn("python3 3.12 or newer", p.stderr)
        self.assertIn("3.9.0", p.stderr)
        self.assertNotIn("bash 5 or newer", p.stderr)
        self.assertNotIn("gtimeout", p.stderr.replace("timeout or gtimeout", ""))

    def test_no_python3_at_all_stops_the_run(self):
        self.machine(timeout="gtimeout")
        os.remove(os.path.join(self.bin, "python3"))
        p = self.run_block()
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("python3 3.12 or newer", p.stderr)

    def test_a_mac_without_local_bin_on_path_is_told_how(self):
        with open(SETUP) as f:
            text = f.read()
        start = text.index("# macOS has no ~/.local/bin")
        check = text[start:text.index("\nfi\n", start) + 4]
        helpers = text[text.index("say()"):text.index("# ----", text.index("say()"))]
        home = self.tmp
        for os_name, path, warned in (("Darwin", self.bin, True),
                                      ("Darwin", f"{home}/.local/bin:{self.bin}", False),
                                      ("Linux", self.bin, False)):
            with self.subTest(os_name=os_name, path=path):
                self.fake("uname", f"echo {os_name}")
                p = subprocess.run([self.real_bash, "-euo", "pipefail", "-c", helpers + check],
                                   capture_output=True, text=True, timeout=10,
                                   env={"PATH": path, "HOME": home})
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual("mkdir -p ~/.local/bin" in p.stderr, warned, p.stderr)

    def test_the_block_comes_before_the_first_change(self):
        # Before section 0, whose lock file is the run's first write, and before setup.sh's
        # first python3 call, the lanes tamper check that 3.9 fails with a misleading message.
        with open(SETUP) as f:
            text = f.read()
        at = text.index("# macOS prerequisites")
        self.assertLess(at, text.index("# 0. One run at a time"))
        self.assertLess(at, text.index("python3 -I"))
        self.assertLess(at, text.index("mkdir"))


if __name__ == "__main__":
    unittest.main()
