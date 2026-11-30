"""delegation_common's process readers on macOS, driven on any OS: DARWIN flipped on and a
fake procmac (bsdinfo from a table, the real ctime_start and procstart_matches), so each reader's macOS branch runs
here. Also: Linux reads /proc as before and never loads procmac, and the real loader finds
skills/lanes/scripts/procmac.py."""
import calendar
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from _paths import REPO, load_script

dc = load_script("delegation_common.py")
procmac = load_script("procmac.py", os.path.join(REPO, "skills", "lanes", "scripts"))

# 2026-11-03 19:02:03.456789 UTC, a Tuesday: a one-digit day, for the procStart padding
START = calendar.timegm((2026, 11, 3, 19, 2, 3)) * 1_000_000 + 456_789
LIVE, GONE, UNREAD, ZOMBIE, PARENT, GRANDPARENT = 4242, 4243, 4244, 4245, 4000, 3000


class FakeProcmac(types.SimpleNamespace):
    """procmac's contract: bsdinfo gives (comm, state, ppid, start_us), None for a gone or
    another user's pid, and raises Unavailable (an OSError) when it can't tell."""

    Unavailable = procmac.Unavailable
    ctime_start = staticmethod(procmac.ctime_start)
    procstart_matches = staticmethod(procmac.procstart_matches)

    def __init__(self, table, unread=()):
        super().__init__(table=table, unread=set(unread), asked=[])

    def bsdinfo(self, pid):
        self.asked.append(pid)
        if pid in self.unread:
            raise procmac.Unavailable(5, "proc_pidinfo: Input/output error")
        return self.table.get(pid)


def table():
    return {LIVE: ("sleep", "S", PARENT, START),
            ZOMBIE: ("sleep", "Z", PARENT, START + 1),
            PARENT: ("2.1.332", "R", GRANDPARENT, START - 5_000_000),  # Claude's comm on macOS
            GRANDPARENT: ("zsh", "S", 1, START - 9_000_000)}


class DarwinCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeProcmac(table(), unread=[UNREAD])
        for patch in (mock.patch.object(dc, "DARWIN", True),
                      mock.patch.object(dc, "_procmac", return_value=self.fake)):
            patch.start()
            self.addCleanup(patch.stop)


class Readers(DarwinCase):
    def test_a_live_pid_reads_from_bsdinfo(self):
        self.assertEqual(dc.proc_ppid(LIVE), PARENT)
        self.assertEqual(dc.proc_start(LIVE), START)
        self.assertEqual(dc.proc_comm(LIVE), "sleep")
        self.assertTrue(dc.pid_alive(LIVE))
        self.assertIsNone(dc.unwatchable(LIVE))
        self.assertIn(LIVE, self.fake.asked)

    def test_a_gone_pid_reads_none_and_isnt_running(self):
        self.assertIsNone(dc.proc_ppid(GONE))
        self.assertIsNone(dc.proc_start(GONE))
        self.assertIsNone(dc.proc_comm(GONE))
        self.assertFalse(dc.pid_alive(GONE))
        self.assertFalse(dc.pid_alive(GONE, START))
        self.assertEqual(dc.unwatchable(GONE), "isn't running here")

    def test_an_unavailable_pid_is_unknown_never_gone(self):
        self.assertTrue(dc.pid_alive(UNREAD))
        # with a start, identity can't be checked: not alive, so cancel won't signal it
        self.assertFalse(dc.pid_alive(UNREAD, START))
        self.assertIsNone(dc.proc_ppid(UNREAD))
        self.assertIsNone(dc.proc_start(UNREAD))
        self.assertIsNone(dc.proc_comm(UNREAD))
        self.assertEqual(dc.unwatchable(UNREAD),
                         "can't be read here (macOS's process library didn't answer)")

    def test_a_zombie_is_gone_and_unwatchable(self):
        self.assertFalse(dc.pid_alive(ZOMBIE))
        self.assertFalse(dc.pid_alive(ZOMBIE, START + 1))
        self.assertEqual(dc.unwatchable(ZOMBIE), "isn't running here")

    def test_pid_1_is_refused_as_init(self):
        # launchd is root's, so libproc reads it as None on a real Mac (measured 2026-11-30):
        # the reason must still name init, not "isn't running here"
        self.assertNotIn(1, self.fake.table)
        self.assertEqual(dc.unwatchable(1), "is the init process")
        self.fake.table[1] = ("launchd", "S", 0, START - 99_000_000)
        self.assertEqual(dc.unwatchable(1), "is the init process")

    def test_no_pid_never_reaches_libproc(self):
        for pid in (None, "x", 0, -1, dc.MAX_PID + 1, 2 ** 40):
            with self.subTest(pid=pid):
                self.assertFalse(dc.pid_alive(pid))
                self.assertIsNone(dc.proc_start(pid))
                self.assertEqual(dc.unwatchable(pid), "isn't running here")
        self.assertEqual(self.fake.asked, [])

    def test_a_digit_string_pid_reads_like_an_int(self):
        self.assertTrue(dc.pid_alive(str(LIVE), START))

    def test_ancestors_walk_parents_and_stop_at_an_unreadable_one(self):
        with mock.patch.object(dc.os, "getpid", return_value=LIVE):
            self.assertEqual(dc.ancestors(), [LIVE, PARENT, GRANDPARENT])
            self.fake.unread.add(PARENT)  # its parent can't be told, so the walk ends at it
            self.assertEqual(dc.ancestors(), [LIVE, PARENT])


class Starts(DarwinCase):
    def test_an_int_start_matches_as_recorded(self):
        self.assertTrue(dc.pid_alive(LIVE, START))
        self.assertTrue(dc.pid_alive(LIVE, str(START)))  # read back from JSON as a string
        self.assertFalse(dc.pid_alive(LIVE, START + 1))
        self.assertFalse(dc.pid_alive(LIVE, str(START + 1)))

    def test_a_ctime_procstart_matches_with_either_day_padding(self):
        self.assertEqual(procmac.ctime_start(START), "Tue Nov  3 19:02:03 2026")
        for stored in ("Tue Nov  3 19:02:03 2026", "Tue Nov 03 19:02:03 2026",
                       " Tue  Nov 3 19:02:03 2026 "):
            with self.subTest(stored=stored):
                self.assertTrue(dc.start_matches(stored, START))
                self.assertTrue(dc.pid_alive(LIVE, stored))

    def test_a_ctime_procstart_one_second_off_or_local_time_doesnt_match(self):
        for stored in ("Tue Nov  3 19:02:04 2026", "Tue Nov  3 14:02:03 2026",
                       "Tue Nov 13 19:02:03 2026", "Tue Nov  3 19:02:03 2025", "junk", ""):
            with self.subTest(stored=stored):
                self.assertFalse(dc.start_matches(stored, START))
                self.assertFalse(dc.pid_alive(LIVE, stored))

    def test_a_ctime_procstart_never_matches_an_unknown_start(self):
        self.assertFalse(dc.start_matches("Tue Nov  3 19:02:03 2026", None))

    def test_claude_ancestor_matches_a_macos_session_files_procstart(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        sessions = os.path.join(tmp.name, ".claude", "sessions")
        os.makedirs(sessions)
        env = mock.patch.dict(os.environ, {"HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        parent_start = START - 5_000_000

        def write(proc_start):
            with open(os.path.join(sessions, f"{PARENT}.json"), "w") as f:
                json.dump({"pid": PARENT, "procStart": proc_start, "sessionId": "s1"}, f)

        write("Tue Nov 03 19:01:58 2026")
        self.assertEqual(dc.claude_ancestor([LIVE, PARENT, GRANDPARENT]),
                         (PARENT, parent_start, "s1"))
        write("Tue Nov  3 19:01:59 2026")  # another process that had the pid before
        self.assertIsNone(dc.claude_ancestor([LIVE, PARENT, GRANDPARENT]))


class Linux(unittest.TestCase):
    """With DARWIN off, procmac is never loaded and /proc answers as before."""

    def setUp(self):
        loader = mock.patch.object(dc, "_procmac", side_effect=AssertionError("procmac loaded"))
        loader.start()
        self.addCleanup(loader.stop)
        flag = mock.patch.object(dc, "DARWIN", False)
        flag.start()
        self.addCleanup(flag.stop)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "needs /proc")
    def test_proc_answers_without_procmac(self):
        me = os.getpid()
        with open(f"/proc/{me}/stat") as f:
            start = int(f.read().rsplit(") ", 1)[1].split()[19])
        self.assertEqual(dc.proc_start(me), start)
        self.assertEqual(dc.proc_ppid(me), os.getppid())
        self.assertTrue(dc.pid_alive(me, start))
        self.assertTrue(dc.pid_alive(me, str(start)))
        self.assertFalse(dc.pid_alive(me, start + 1))
        self.assertEqual(dc.ancestors()[:2], [me, os.getppid()])

    def test_a_ctime_string_compares_as_a_plain_string(self):
        self.assertFalse(dc.start_matches("Tue Nov  3 19:02:03 2026", START))
        self.assertTrue(dc.start_matches("123", 123))
        self.assertTrue(dc.start_matches(None, None))


class Loader(unittest.TestCase):
    def test_the_real_loader_imports_lanes_procmac(self):
        saved_path, saved_mod = list(sys.path), sys.modules.get("procmac")
        sys.modules.pop("procmac", None)

        def restore():
            sys.path[:] = saved_path
            sys.modules.pop("procmac", None)
            if saved_mod is not None:
                sys.modules["procmac"] = saved_mod
        self.addCleanup(restore)
        with mock.patch.object(dc, "_PROCMAC", None):
            pm = dc._procmac()
            self.assertIs(dc._procmac(), pm)
        self.assertEqual(os.path.realpath(pm.__file__),
                         os.path.realpath(os.path.join(REPO, "skills", "lanes", "scripts",
                                                       "procmac.py")))
        self.assertTrue(issubclass(pm.Unavailable, OSError))


if __name__ == "__main__":
    unittest.main()
