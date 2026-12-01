"""The test harness's own macOS branches, run on any OS by flipping _fixture.DARWIN (and, where
a branch reads processes, giving lanelib a fake procmac): make_socket's bound socket,
environ_ready's read through lanelib, test_cli's Fakes wiring procmac into its fakes, its FAKE
writing a ctime procStart, and kill_ours without pidfds. What procmac itself reads on a Mac is
proved only by a run there."""
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import _fixture
import lanelib  # on sys.path through _fixture
import test_cli  # by module: a class imported by name would have its tests collected here too

START = 42  # the fake procmac's start for the FAKE's own pid
CTIME = "Mon Nov 30 19:02:03 2026"
FAKE_PROCMAC = f"""
import os
def bsdinfo(pid):
    return ("Python", "S", 1, {START}) if pid == os.getpid() else None
def ctime_start(start_us):
    return {CTIME!r} if start_us == {START} else "another start"
"""


class Stub:
    """What Fakes.fake and kill_ours read of a test."""
    env = {"PATH": "/bin"}
    log = "signals.log"

    def __init__(self, starts=None):
        self.starts = starts or {}

    def skipTest(self, why):
        raise unittest.SkipTest(why)


class Harness(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_make_socket_binds_short_and_renames_the_socket_into_place(self):
        path = os.path.join(self.tmp, "d" * 120, "x.sock")  # past the 104 bytes bind takes
        os.makedirs(os.path.dirname(path))
        made, real = [], tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            made.append(real(*args, **kwargs))
            return made[-1]
        with mock.patch.object(_fixture, "DARWIN", True), \
                mock.patch.object(_fixture.tempfile, "mkdtemp", mkdtemp):
            try:
                _fixture.make_socket(path)
            except PermissionError:
                self.skipTest("socket() is refused here (the Bash sandbox)")
        st = os.lstat(path)
        self.assertTrue(stat.S_ISSOCK(st.st_mode))
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o600)
        self.assertEqual(len(made), 1)
        self.assertLessEqual(len(os.fsencode(os.path.join(made[0], "s"))), 103)
        self.assertFalse(os.path.exists(made[0]))

    def test_environ_ready_reads_through_lanelib_until_the_environment_is_set(self):
        class Procmac:
            Unavailable = OSError
            reads = [None, (["sleep"], {}), (["sleep"], {"HOME": "/h"})]

            def procargs(self, pid):
                return self.reads.pop(0)
        with mock.patch.object(_fixture, "DARWIN", True), \
                mock.patch.object(lanelib, "_PROCMAC", Procmac()):
            self.assertEqual([_fixture.environ_ready(os.getpid()) for _ in range(3)],
                             [False, False, True])

    def test_fakes_name_procmac_on_macos_and_skip_a_comm(self):
        with mock.patch.object(_fixture, "DARWIN", False):
            cfg = test_cli.Fakes.fake(Stub(), self.tmp, session={"file": "f", "sid": "s"})
        self.assertNotIn("procmac", cfg)
        with mock.patch.object(_fixture, "DARWIN", True):
            cfg = test_cli.Fakes.fake(Stub(), self.tmp, session={"file": "f", "sid": "s"})
            self.assertEqual(cfg["procmac"], _fixture.PROCMAC)
            with self.assertRaisesRegex(unittest.SkipTest, "can't rename its comm"):
                test_cli.Fakes.fake(Stub(), self.tmp, comm="tmux: server")

    def test_the_fake_writes_a_ctime_procstart_from_procmac(self):
        fake_py, procmac = os.path.join(self.tmp, "fake.py"), os.path.join(self.tmp, "pm.py")
        with open(fake_py, "w") as f:
            f.write(test_cli.FAKE)
        with open(procmac, "w") as f:
            f.write(FAKE_PROCMAC)
        sfile = os.path.join(self.tmp, "session.json")
        cfg = {"log": os.path.join(self.tmp, "log"), "procmac": procmac,
               "session": {"file": sfile, "sid": "sess-1"}}
        p = subprocess.Popen([sys.executable, fake_py, json.dumps(cfg)], cwd=self.tmp,
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.wait, 10)
        self.addCleanup(p.kill)
        self.addCleanup(p.stdout.close)
        self.assertEqual(p.stdout.readline().split(), ["ready", str(p.pid)])
        with open(sfile) as f:
            rec = json.load(f)
        self.assertEqual((rec["pid"], rec["procStart"], rec["sessionId"]),
                         (p.pid, CTIME, "sess-1"))

    def test_stand_ins_are_sleep_on_linux_and_python_on_macos(self):
        tag = os.path.join(self.tmp, "t")
        with mock.patch.object(_fixture, "DARWIN", False):
            self.assertEqual(_fixture.sleeper(60), ["sleep", "60"])
            self.assertEqual(_fixture.tagged_sleep(600, tag), f"sleep 600; : {tag}")
        with mock.patch.object(_fixture, "DARWIN", True):
            argv = _fixture.sleeper(1)
            self.assertEqual(argv[0], _fixture.stand_in_python())
            self.assertEqual(subprocess.run(argv, timeout=30).returncode, 0)  # it runs, and ends
            text = _fixture.tagged_sleep(600, tag)
        # Run as tests run it, inside a shell's own quoting: the shell execs the stand-in, whose
        # argv carries the words a test finds it by, and whose environment reads.
        p = subprocess.Popen(["sh", "-c", f'env X=1 sh -c "{text}"'], env={"PATH": "/bin:/usr/bin"})
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))
        self.addCleanup(_fixture.end_started, tag)
        deadline = time.monotonic() + 10
        # By its last word, not argv[0]: macOS's framework python re-execs as Python.app's.
        while not (found := [q for q in lanelib.scan().values()
                             if q.argv[-1:] == (f"sleep 600; : {tag}",)]):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        (q,) = found
        self.assertEqual(q.argv[-1], f"sleep 600; : {tag}")
        self.assertEqual(lanelib.proc_env(q.pid, "X"), "1")

    def test_end_started_kills_by_tag_and_session_and_nothing_else(self):
        tag = self.tmp
        tagged = subprocess.Popen(["sh", "-c", _fixture.tagged_sleep(60, tag)])
        leader = subprocess.Popen(["sh", "-c", "sleep 60 & exec sleep 60"], start_new_session=True)
        other = subprocess.Popen(["sleep", "60"])  # neither, in this test's own session
        for p in (tagged, leader, other):
            self.addCleanup(lambda p=p: p.poll() is None and (p.kill(), p.wait()))
        deadline = time.monotonic() + 10
        def sid(pid):  # None for one that ended since the scan
            try:
                return os.getsid(pid)
            except OSError:
                return None
        while len(members := [pid for pid in lanelib.scan(full=False)
                              if pid != leader.pid and sid(pid) == leader.pid]) < 1 \
                or not lanelib.proc_cmdline(tagged.pid):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        start = lanelib.proc_start(leader.pid)
        # The runner's own session never matches, even named as a serve's.
        _fixture.end_started(tag, {(leader.pid, start), (os.getsid(0), 0)})
        self.assertEqual(tagged.wait(10), -signal.SIGKILL)
        self.assertEqual(leader.wait(10), -signal.SIGKILL)
        deadline = time.monotonic() + 10
        while any(lanelib.proc_alive(q) for q in lanelib.scan(full=False).values()
                  if q.pid in members):
            self.assertLess(time.monotonic(), deadline, "the session's member survived")
            time.sleep(0.01)
        self.assertIsNone(other.poll())

    def test_kill_ours_without_pidfds_kills_only_the_start_it_recorded(self):
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))
        start = lanelib.proc_start(p.pid)
        with mock.patch.dict(os.__dict__):
            os.__dict__.pop("pidfd_open", None)
            test_cli.Fakes.kill_ours(Stub({p.pid: start + 1}), [p.pid])  # a reused pid
            self.assertIsNone(p.poll())
            test_cli.Fakes.kill_ours(Stub({p.pid: start}), [p.pid])
        self.assertEqual(p.wait(10), -signal.SIGKILL)


if __name__ == "__main__":
    unittest.main()
