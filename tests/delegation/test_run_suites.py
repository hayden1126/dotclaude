"""tests/run_suites.py on small made-up suites: its verdict, counts and failing ids have to be the
ones plain `unittest discover` gives, but where it is stricter (a process that dies early), counts
finer (each test of a class skipped in its setup) or says it can't see (a failure one file causes
in another, without --plain)."""
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from _paths import REPO, load_script

LANE = load_script("lane", os.path.join(REPO, "skills", "lanes", "scripts"))
RUNNER = os.path.join(REPO, "tests", "run_suites.py")
HEAD = "import os, signal, sys, time, unittest\nclass T(unittest.TestCase):\n"
PASSING = "    def test_a(self): pass\n"
CLASS_SKIP = ("    @classmethod\n    def setUpClass(cls): raise unittest.SkipTest('no chrome')\n"
              + PASSING)
OTHER_FILE = ("import unittest\nclass O(unittest.TestCase):\n    def test_a(self): pass\n"
              "    def test_b(self): pass\n")
ROW = re.compile(r"^(\w+): exit (\d+), ran (\d+) of (\d+), (\d+) failed, (\d+) errors, "
                 r"(\d+) skipped, (\d+) not run", re.M)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def suite(self, name="s", **files):
        """tests/<name> holding each file's source, beside one that passes 2 tests."""
        folder = self.root / "tests" / name
        folder.mkdir(parents=True, exist_ok=True)
        for file, source in {"test_other": OTHER_FILE, **files}.items():
            (folder / f"{file}.py").write_text(source)
        return folder

    def argv(self, *args):
        logs = tempfile.mkdtemp(dir=self.root)
        return [sys.executable, RUNNER, "--root", str(self.root), "--logs", logs, *args]

    def run_suites(self, *args):
        done = subprocess.run(self.argv(*(args or ("s",))), capture_output=True, text=True,
                              timeout=60)
        self.assertNotIn("Traceback", done.stderr)
        return done

    def row(self, out, name="s"):
        """(exit, ran, found, failed, errors, skipped, not run) of a suite's line."""
        rows = {m[1]: tuple(int(x) for x in m.groups()[1:]) for m in ROW.finditer(out)}
        self.assertIn(name, rows, out)
        return rows[name]

    def ids(self, out):
        return sorted(line for line in out.splitlines() if re.match(r"(?:FAIL|ERROR): \S", line))

    def plain(self):
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests/s", "-t",
                               "tests/s"], cwd=self.root, capture_output=True, text=True, timeout=60)
        return done.returncode, self.ids(done.stderr)

    def check(self, code, row, *args):
        """Run, and hold the exit, the last line and the suite's row to what's expected."""
        done = self.run_suites(*args)
        self.assertEqual(done.returncode, code, done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], f"SUITES exit {code}")
        self.assertEqual(self.row(done.stdout), row, done.stdout)
        return done.stdout


class LikePlain(Base):
    """Same verdict and same failing ids as plain discovery, in both modes."""

    def both(self, code, row, **files):
        self.suite(**files)
        plain_code, plain_ids = self.plain()
        self.assertEqual(plain_code, code)
        for mode in ((), ("--plain",)):
            with self.subTest(mode=mode):
                out = self.check(code, row, *mode, "s")
                self.assertEqual(self.ids(out), plain_ids)
                self.assertNotIn("INCOMPLETE", out)

    def test_green(self):
        self.both(0, (0, 3, 3, 0, 0, 0, 0), test_g=HEAD + PASSING)

    def test_failures_and_subtests(self):
        self.both(1, (1, 4, 4, 3, 0, 0, 0), test_g=HEAD +
                  "    def test_a(self): self.fail()\n    def test_s(self):\n"
                  "        for i in (1, 2):\n            with self.subTest(i=i): self.fail()\n")

    def test_an_error_in_a_documented_test(self):
        self.both(1, (1, 3, 3, 0, 1, 0, 0), test_g=HEAD +
                  "    def test_a(self):\n        'What it checks.'\n        raise OSError\n")

    def test_class_teardown_error(self):
        self.both(1, (1, 3, 3, 0, 1, 0, 0), test_g=HEAD +
                  "    @classmethod\n    def tearDownClass(cls): raise OSError\n" + PASSING)

    def test_a_whole_class_skipped(self):
        self.both(0, (0, 2, 3, 0, 0, 1, 0), test_g=HEAD + CLASS_SKIP)

    def test_one_of_two_classes_skipped(self):
        self.both(0, (0, 3, 4, 0, 0, 1, 0), test_g=HEAD + CLASS_SKIP +
                  "class U(unittest.TestCase):\n" + PASSING)

    def test_a_module_skipped_in_its_setup(self):
        self.both(0, (0, 2, 4, 0, 0, 2, 0), test_g=HEAD + PASSING + "    def test_b(self): pass\n"
                  "def setUpModule(): raise unittest.SkipTest('no')\n")

    def test_skipped_and_expected_failures(self):
        self.both(0, (0, 4, 4, 0, 0, 1, 0), test_g=HEAD +
                  "    @unittest.skip('no')\n    def test_a(self): pass\n"
                  "    @unittest.expectedFailure\n    def test_b(self): self.fail()\n")


class PrintedText(Base):
    def test_a_passing_test_may_print_what_a_failure_looks_like(self):
        self.suite(test_g=HEAD + "    def test_a(self): print('ERROR: x\\nFAILED (failures=3)\\n"
                                 "Ran 9 tests in 1s\\nskipped=4')\n")
        self.assertEqual(self.ids(self.check(0, (0, 3, 3, 0, 0, 0, 0))), [])


class Stricter(Base):
    """Red where plain discovery is green, or where the counts alone would mislead."""

    def incomplete(self, row, *args):
        """A run that didn't finish: red, with no id `lane trial` could match on its baseline."""
        out = self.check(1, row, *args)
        self.assertEqual(LANE.failing_ids(out.splitlines()), [])
        self.assertIn("INCOMPLETE", out)
        return out

    def test_an_incomplete_run_hides_its_other_failures_ids_from_lane_trial(self):
        self.suite("s", test_g=HEAD + "    def test_a(self): os._exit(1)\n")
        self.suite("t", test_g=HEAD + "    def test_a(self): self.fail()\n")
        self.assertIn("  FAIL: test_a (test_g.T.test_a)",
                      self.incomplete((1, 3, 3, 0, 1, 0, 0), "s", "t"))

    def test_an_incomplete_run_prints_one_line_of_a_failure_named_over_several(self):
        self.suite(test_g=HEAD + "    def test_a(self):\n"
                                 "        for end in ('\\n', '\\r', '\\r\\n'):\n"
                                 "            with self.subTest('x' + end + 'ERROR: y'): self.fail()\n"
                                 "    def test_b(self): os._exit(1)\n")
        self.assertIn("  FAIL: test_a (test_g.T.test_a) [x\n",
                      self.incomplete((1, 4, 4, 3, 1, 0, 0)))

    def test_a_file_that_fails_to_import(self):
        self.suite(test_g="import nope_missing\n")
        self.assertIn("  ERROR: test_g (unittest.loader._FailedTest.test_g)",
                      self.incomplete((1, 3, 3, 0, 1, 0, 0)))

    def test_a_class_whose_setup_fails(self):
        self.suite(test_g=HEAD + "    @classmethod\n    def setUpClass(cls): raise OSError\n"
                          + PASSING)
        self.assertIn("  ERROR: setUpClass (test_g.T)", self.incomplete((1, 2, 3, 0, 1, 0, 1)))

    def test_a_failure_stdout_cannot_encode(self):
        self.suite(test_g=HEAD + "    def test_a(self):\n"
                                 "        with self.subTest('\\udcff'): self.fail()\n"
                                 "    def test_b(self): self.fail()\n")
        self.assertIn("FAIL: test_b", self.check(1, (1, 4, 4, 2, 0, 0, 0)))

    def test_a_record_cut_short(self):
        logs = tempfile.mkdtemp(dir=self.root)
        self.suite(test_g=("import glob\n" + HEAD + "    def test_a(self):\n"
                   "        with open(glob.glob('LOGS/*test_g.py.jsonl')[0], 'a') as f:\n"
                   "            f.write('[\"sta')\n"
                   "        os._exit(1)\n").replace("LOGS", logs))
        self.assertIn("tests/s/test_g.py ended with exit 1",
                      self.incomplete((1, 3, 3, 0, 1, 0, 0), "--logs", logs, "s"))

    def test_a_process_that_exits_0_early(self):
        self.suite(test_g=HEAD + "    def test_a(self): os._exit(0)\n"
                                 "    def test_b(self): self.fail()\n")
        self.assertEqual(self.plain()[0], 0)
        out = self.incomplete((1, 3, 4, 0, 1, 0, 1))
        self.assertIn("ERROR: tests/s/test_g.py ended with exit 0 during test_a (test_g.T.test_a)",
                      out)

    def test_a_process_killed_by_a_signal(self):
        self.suite(test_g=HEAD + "    def test_a(self): os.kill(os.getpid(), signal.SIGKILL)\n")
        out = self.incomplete((1, 3, 3, 0, 1, 0, 0))
        self.assertIn("ERROR: tests/s/test_g.py ended with exit -9 during test_a", out)

    def test_a_process_that_fails_after_its_tests_passed(self):
        self.suite(test_g="import atexit, os\n" + HEAD +
                          "    def test_a(self): atexit.register(os._exit, 3)\n")
        self.assertIn("ERROR: tests/s/test_g.py ended with exit 3 after its tests",
                      self.incomplete((1, 3, 3, 0, 1, 0, 0)))

    def test_an_unexpected_success(self):
        self.suite(test_g=HEAD + "    @unittest.expectedFailure\n" + PASSING)
        self.assertEqual(self.plain()[0], 1)
        self.assertEqual(self.ids(self.check(1, (1, 3, 3, 1, 0, 0, 0))),
                         ["FAIL: test_a (test_g.T.test_a) (unexpected success)"])

    def test_a_test_no_file_run_reaches_is_named(self):
        folder = self.suite(test_g=HEAD + PASSING)
        (folder / "sub").mkdir()
        (folder / "sub" / "__init__.py").touch()
        (folder / "sub" / "test_deep.py").write_text(HEAD + PASSING)
        out = self.incomplete((1, 3, 4, 0, 1, 0, 1))
        self.assertIn("ERROR: sub.test_deep.T.test_a did not run", out)
        self.check(0, (0, 4, 4, 0, 0, 0, 0), "--plain", "s")

    def test_a_suite_with_no_tests(self):
        folder = self.root / "tests" / "s"
        folder.mkdir(parents=True)
        (folder / "test_g.py").write_text("")
        self.assertIn("ERROR: tests/s holds no tests", self.incomplete((1, 0, 0, 0, 1, 0, 0)))


    def test_a_discovery_that_dies(self):
        self.suite(test_g="import os, sys\nif 'list' in sys.argv: os._exit(0)\n" + HEAD + PASSING)
        self.assertIn("ERROR: tests/s: finding all its tests died",
                      self.incomplete((1, 3, 3, 0, 1, 0, 0)))


class AcrossFiles(Base):
    def test_a_leak_between_files_shows_only_in_plain_mode(self):
        self.suite(test_a="import sys, unittest\nclass L(unittest.TestCase):\n"
                          "    def test_l(self): sys.leak = 1\n",
                   test_z=HEAD + "    def test_a(self): self.assertFalse(hasattr(sys, 'leak'))\n")
        self.assertIn("one process per file", self.check(0, (0, 4, 4, 0, 0, 0, 0)))
        self.check(1, (1, 4, 4, 1, 0, 0, 0), "--plain", "s")


class Several(Base):
    def test_one_red_suite_reddens_the_run_and_only_its_own_row(self):
        self.suite("s", test_g=HEAD + PASSING)
        self.suite("t", test_g=HEAD + "    def test_a(self): self.fail()\n")
        out = self.check(1, (0, 3, 3, 0, 0, 0, 0), "s", "t")
        self.assertEqual(self.row(out, "t"), (1, 3, 3, 1, 0, 0, 0))
        log = re.search(r"log: (\S+)", out)[1]
        self.assertIn("AssertionError", Path(log).read_text())

    def test_all_takes_every_dir_with_tests(self):
        self.suite("s")
        self.suite("t")
        (self.root / "tests" / "data").mkdir()
        out = self.check(0, (0, 2, 2, 0, 0, 0, 0), "all")
        self.assertEqual({m[1] for m in ROW.finditer(out)}, {"s", "t"})

    def test_an_unknown_suite_is_refused_before_any_run(self):
        self.suite()
        for name in ("nope", "../s", "tests/s"):
            done = self.run_suites("s", name)
            self.assertEqual((done.returncode, done.stdout), (2, ""), name)
            self.assertIn("no suite", done.stderr)

    def test_a_shortened_option_is_refused(self):  # the long-runs check reads the whole names
        self.suite()
        done = self.run_suites("--log", str(self.root / "new"), "s")
        self.assertEqual((done.returncode, done.stdout), (2, ""))

    def test_a_reused_log_dir_is_refused(self):
        self.suite()
        done = self.run_suites("--logs", str(self.root), "s")
        self.assertEqual(done.returncode, 2)
        self.assertIn("isn't empty", done.stderr)


class Stopped(Base):
    def test_a_signal_ends_the_children_and_is_the_exit(self):
        pid = self.root / "pid"
        self.suite(test_g=HEAD + "    def test_a(self):\n"
                                 f"        open({str(pid)!r}, 'w').write(str(os.getpid()))\n"
                                 "        try: time.sleep(50)\n"
                                 "        except KeyboardInterrupt: time.sleep(50)\n")
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                pid.unlink(missing_ok=True)
                run = subprocess.Popen(self.argv("s"), stdout=subprocess.DEVNULL)
                self.addCleanup(run.kill)
                deadline = time.monotonic() + 30
                while not (pid.exists() and pid.read_text()):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
                run.send_signal(sig)
                self.assertEqual(run.wait(30), -sig)
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pid.read_text()), 0)


if __name__ == "__main__":
    unittest.main()
