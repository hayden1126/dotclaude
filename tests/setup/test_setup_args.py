"""setup.sh's arguments: it takes none but -h and --help, and anything else stops it before it
changes a thing (stdlib only).

The real script runs here, so each run has a throwaway HOME and a PATH of fakes on which a script
that reads no arguments stops by itself: uname says Darwin and python3 fails, so its macOS check
refuses. A broken argument check then fails these tests and still installs nothing."""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUP = os.path.join(REPO, "setup.sh")


class SetupArguments(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home, self.bin = (os.path.join(self.tmp, d) for d in ("home", "bin"))
        os.makedirs(self.home)
        os.makedirs(self.bin)
        for tool in ("dirname", "date", "sed"):
            os.symlink(shutil.which(tool), os.path.join(self.bin, tool))
        for name, body in (("uname", "echo Darwin"), ("python3", "exit 1"), ("bash", "exit 1")):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(f"#!/bin/sh\n{body}\n")
            os.chmod(path, 0o755)

    def run_setup(self, *args):
        p = subprocess.run([shutil.which("bash"), SETUP, *args], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=20,
                           env={"PATH": self.bin, "HOME": self.home})
        self.assertEqual(os.listdir(self.home), [])
        return p

    def test_help_prints_the_header_and_installs_nothing(self):
        for arg in ("--help", "-h"):
            with self.subTest(arg=arg):
                p = self.run_setup(arg)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
                self.assertTrue(p.stdout.startswith("# setup.sh"), p.stdout)
                self.assertIn("./setup.sh --help", p.stdout)
                self.assertTrue(all(line.startswith("#") for line in p.stdout.splitlines()), p.stdout)

    def test_an_unknown_argument_stops_it(self):
        for args in (("--dry-run",), ("--halp",), ("",), ("install",), ("-n", "--help")):
            with self.subTest(args=args):
                p = self.run_setup(*args)
                self.assertEqual((p.returncode, p.stdout), (1, ""))
                self.assertIn(f"unknown argument: {args[0]} (try --help)", p.stderr)
                self.assertIn("before changing anything", p.stderr)

    def test_no_argument_goes_on_to_the_checks(self):
        p = self.run_setup()
        self.assertEqual(p.returncode, 1)
        self.assertIn("macOS: setup needs Homebrew's tools", p.stderr)


if __name__ == "__main__":
    unittest.main()
