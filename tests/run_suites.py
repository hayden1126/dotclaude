#!/usr/bin/env python3
"""Run dotclaude's test suites, one process per test file, and report exact counts.

  python3 tests/run_suites.py setup lanes          # tests/setup and tests/lanes
  python3 tests/run_suites.py --plain all          # every suite, one process each

Per suite it prints a row of counts, then a `FAIL: <test>` or `ERROR: <test>` line for each
failure (unittest's own wording, which `lane trial` compares) and that file's log. The last line is
`SUITES exit N`: 0 only when every test discovery finds has run or was skipped, and none failed.

Counts and names come from unittest's result object, never from printed text. Each child appends
to a record file as it goes, so one that dies names the test it died in.

limit: a failure that one test file causes in another can't show when files run apart. --plain
runs each suite in one process, as `python3 -m unittest discover` does, and shows it.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
JOBS = 6
PATTERN = "test*.py"


# ---- the child: one unittest run, recorded ---------------------------------------------------
def tests_in(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from tests_in(test)
        else:
            yield test


def recording_runner(record):
    """A TextTestRunner class whose results also go to record, one JSON list a line."""
    def note(*event):
        record.write(json.dumps(event) + "\n")
        record.flush()

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            note("start", test.id(), str(test))
            super().startTest(test)

        def stopTest(self, test):
            note("stop", test.id())
            super().stopTest(test)

        def addSkip(self, test, reason):
            # a class or module skipped in its setup comes as one stand-in, not test by test
            note("skip", test.id())
            super().addSkip(test, reason)

        def addFailure(self, test, err):
            note("fail", str(test))
            super().addFailure(test, err)

        def addError(self, test, err):
            note("error", str(test), test.id())
            super().addError(test, err)

        def addSubTest(self, test, subtest, err):
            if err is not None:
                failed = issubclass(err[0], test.failureException)
                note("fail" if failed else "error", str(subtest), "")
            super().addSubTest(test, subtest, err)

        def addUnexpectedSuccess(self, test):
            note("fail", f"{test} (unexpected success)")
            super().addUnexpectedSuccess(test)

    class Runner(unittest.TextTestRunner):
        resultclass = Result

        def run(self, suite):
            # before the run: a suite drops each test once it has run
            note("found", [[t.id(), type(t).__module__, type(t).__qualname__]
                           for t in tests_in(suite)])
            result = super().run(suite)
            note("done")
            return result

    return Runner


def child(mode, record, folder, pattern):
    """Run (or, in mode `list`, only find) the folder's tests that match the pattern."""
    with open(record, "a", encoding="utf-8") as out:
        if mode == "list":
            found = unittest.TestLoader().discover(folder, pattern, folder)
            out.write(json.dumps(["found", [t.id() for t in tests_in(found)]]) + "\n")
            return 0
        argv = ["python3 -m unittest", "discover", "-s", folder, "-t", folder, "-p", pattern]
        sys.argv = argv
        program = unittest.main(module=None, argv=argv, testRunner=recording_runner(out), exit=False)
        return 0 if program.result.wasSuccessful() else 1


# ---- the parent ------------------------------------------------------------------------------
class Children:
    """The running children, so a signal can end them before it ends this process."""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = set()
        self.stopping = False

    def run(self, argv, **kw):
        """The child's exit code; None when a signal is already ending the run."""
        with self.lock:
            if self.stopping:
                return None
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, **kw)
            self.running.add(proc)
        code = proc.wait()
        with self.lock:
            self.running.discard(proc)
        return code

    def stop(self, sig, _frame):
        with self.lock:
            self.stopping = True
            running = list(self.running)
        for proc in running:
            proc.terminate()
        for proc in running:
            proc.wait()
        signal.signal(sig, signal.SIG_DFL)
        os.kill(os.getpid(), sig)


class Run:
    """What one child did, read from its record."""

    def __init__(self, folder, pattern, code, log, record):
        self.folder, self.pattern, self.log = folder, pattern, log
        self.found, self.ran, self.skipped = [], [], Counter()
        self.failures, self.errors = [], []
        self.unreached = set()  # tests a class's or module's failed setup kept from running
        during, done = None, False
        for line in record.read_text(encoding="utf-8").splitlines():
            kind, *rest = json.loads(line)
            if kind == "found":
                self.found = rest[0]
            elif kind == "start":
                self.ran.append(rest[0])
                during = rest[1]
            elif kind == "stop":
                during = None
            elif kind == "skip":
                self.skipped.update(self.behind(rest[0]) or [rest[0]])
            elif kind == "fail":
                self.failures.append(f"FAIL: {rest[0]}")
            elif kind == "error":
                self.errors.append(f"ERROR: {rest[0]}")
                self.unreached.update(self.behind(rest[1]))
            elif kind == "done":
                done = True
        self.died = not done
        if not done or code != bool(self.failures or self.errors):
            where = f"during {during}" if during else "after its tests" if done else "outside a test"
            self.errors.append(f"ERROR: {folder}/{pattern} ended with exit {code} {where}")

    def behind(self, stand_in):
        """The tests a `setUpClass (module.Class)` or `setUpModule (module)` stand-in is for."""
        kind, _, name = stand_in.partition(" (")
        name = name.removesuffix(")")
        if kind == "setUpClass":
            return [t for t, module, cls in self.found if f"{module}.{cls}" == name]
        if kind == "setUpModule":
            return [t for t, module, _ in self.found if module == name]
        return []


def report(name, found, runs, took):
    """Print a suite's row and its failures; whether it passed."""
    lost = found is None
    if lost:
        found = [t[0] for r in runs for t in r.found]
    ran = Counter(t for r in runs for t in r.ran)
    skipped = sum((r.skipped for r in runs), Counter())
    # a test skipped by its own decorator starts first, so it is in both
    left = Counter(found) - ran - (skipped - ran)
    explained = {t for r in runs for t in r.unreached}
    explained |= {t[0] for r in runs if r.died for t in r.found}
    missing = [t for t in left if t not in explained]
    failures = [x for r in runs for x in r.failures]
    errors = [x for r in runs for x in r.errors] + [f"ERROR: {t} did not run" for t in missing]
    if lost:
        errors.append(f"ERROR: tests/{name}: finding all its tests died, so some may be missing")
    elif not found:
        errors.append(f"ERROR: tests/{name} holds no tests")
    bad = bool(failures or errors)
    print(f"{name}: exit {int(bad)}, ran {ran.total()} of {len(found)}, {len(failures)} failed, "
          f"{len(errors)} errors, {skipped.total()} skipped, {left.total()} not run ({took:.0f} s)")
    for line in failures + errors:
        print(line)
    for r in runs:
        if r.failures or r.errors:
            print(f"  log: {r.log}")
    return not bad


def suites_of(root, names, refuse):
    """The suite names to run: `all` is every dir of tests/ holding a test file."""
    known = sorted({p.parent.name for p in (root / "tests").glob(f"*/{PATTERN}")})
    wanted = known if names == ["all"] else list(dict.fromkeys(names))
    if unknown := [n for n in wanted if n not in known]:
        refuse(f"no suite {', '.join(unknown)} in {root / 'tests'}; there is: {', '.join(known)}")
    return wanted


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("suites", nargs="+", help="dirs of tests/, or all")
    parser.add_argument("--plain", action="store_true", help="one process per suite")
    parser.add_argument("--jobs", type=int, default=JOBS, help=f"processes at once ({JOBS})")
    parser.add_argument("--logs", type=Path, help="an empty or new dir for the logs")
    parser.add_argument("--root", type=Path, default=REPO, help="the checkout to test")
    args = parser.parse_args()
    root = args.root.resolve()
    names = suites_of(root, args.suites, parser.error)
    logs = (args.logs or Path(tempfile.mkdtemp(prefix="run-suites-"))).resolve()
    logs.mkdir(parents=True, exist_ok=True)
    if any(logs.iterdir()):
        parser.error(f"{logs} isn't empty")

    children = Children()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, children.stop)

    def start(mode, name, pattern):
        """(the child's Run, its seconds); for mode `list`, the ids it found, None if it died."""
        folder, stem = f"tests/{name}", logs / f"{name}.{mode}.{pattern.replace('*', '_')}"
        log, record, begun = Path(f"{stem}.log"), Path(f"{stem}.jsonl"), time.monotonic()
        record.touch()
        with open(log, "wb") as out:
            code = children.run([sys.executable, "-I", __file__, "--child", mode, record, folder,
                                 pattern], cwd=root, stdout=out, stderr=subprocess.STDOUT)
        if mode == "run":
            return Run(folder, pattern, code, log, record), time.monotonic() - begun
        lines = record.read_text(encoding="utf-8").splitlines()
        return json.loads(lines[0])[1] if code == 0 and lines else None

    print(f"{'one process per suite' if args.plain else 'one process per file'}, "
          f"{args.jobs} at once; logs in {logs}", flush=True)
    sizes = {(n, PATTERN if args.plain else p.name): p.stat().st_size
             for n in names for p in (root / "tests" / n).glob(PATTERN)}
    with ThreadPoolExecutor(args.jobs) as pool:
        found = {n: pool.submit(start, "list", n, PATTERN) for n in names}
        runs = {job: pool.submit(start, "run", *job) for job in sorted(sizes, key=sizes.get,
                                                                      reverse=True)}
        passed = True
        for name in names:
            mine = [f.result() for (n, _), f in runs.items() if n == name]
            passed &= report(name, found[name].result(), [r for r, _ in mine],
                             max(took for _, took in mine))
    slowest = sorted(((f.result()[1], job) for job, f in runs.items()), reverse=True)[:5]
    print("slowest:", ", ".join(f"{n}/{p} {took:.0f} s" for took, (n, p) in slowest))
    print(f"SUITES exit {int(not passed)}")
    return int(not passed)


if __name__ == "__main__":
    sys.exit(child(*sys.argv[2:]) if sys.argv[1:2] == ["--child"] else main())
