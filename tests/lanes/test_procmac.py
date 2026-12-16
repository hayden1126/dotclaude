"""procmac: the macOS process reader lanes uses in place of /proc.

The pure parts (the KERN_PROCARGS2 parser, the procStart format, the state mapping, the struct
sizes, a lazy library) run everywhere. The reads themselves run only on Darwin, against a child
started with a known cwd, argv, env, listening port and open file: they are what proves the
struct layouts on a real kernel.
"""
import ctypes
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import errno
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(REPO, "skills", "lanes", "scripts")
sys.path.insert(0, SCRIPTS)
import procmac  # noqa: E402  (on sys.path from the line above)

DARWIN = sys.platform == "darwin"


def _binds_localhost():
    """Whether 127.0.0.1 binds here: Claude Code's macOS sandbox has local binding off, and
    DarwinReads' child serves on it (its listener is what socket_id reads)."""
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
    except OSError as e:  # EPERM only; any other error is the case's to fail on
        return e.errno != errno.EPERM
    return True


def _reads_boot_session():
    """False only on the sandbox's EPERM for the sysctl: any other error is procmac's own, so
    test_boot_and_self runs and fails on it."""
    try:
        procmac.boot_id()
    except OSError as e:
        return e.errno != errno.EPERM
    return True


def _runs_ps():
    """False only when the sandbox refuses executing ps (EPERM at exec). A ps that is missing
    or fails some other way leaves the case to run and fail on it."""
    try:
        subprocess.run(["ps", "-o", "pid=", "-p", str(os.getpid())], capture_output=True,
                       timeout=30)
    except OSError as e:  # EPERM only: EACCES (a non-executable ps on PATH) is no sandbox
        return e.errno != errno.EPERM
    except subprocess.TimeoutExpired:
        pass  # the case's own ps call times out and fails
    return True


def procargs2(argc, exe, argv, env, pad=3, apple=(b"executable_path=/bin/x", b"ptr_munge=")):
    """A KERN_PROCARGS2 buffer as the kernel lays it out."""
    out = struct.pack("=i", argc) + exe + b"\0" * (1 + pad)
    out += b"".join(a + b"\0" for a in argv)
    if env is None:
        return out  # the kernel withheld the environment: argv is the last thing sent
    out += b"".join(e + b"\0" for e in env) + b"\0"
    return out + b"".join(a + b"\0" for a in apple)


class ParseProcargs2(unittest.TestCase):

    def test_normal(self):
        buf = procargs2(3, b"/usr/bin/python3", [b"python3", b"-c", b"pass"],
                        [b"HOME=/Users/u", b"CLAUDE_CODE_SESSION_ID=abc", b"EMPTY="])
        self.assertEqual(procmac.parse_procargs2(buf), (
            ["python3", "-c", "pass"],
            {"HOME": "/Users/u", "CLAUDE_CODE_SESSION_ID": "abc", "EMPTY": ""}))

    def test_padding_of_any_length(self):
        for pad in (0, 1, 7):
            with self.subTest(pad=pad):
                buf = procargs2(1, b"/bin/sh", [b"sh"], [b"A=1"], pad=pad)
                self.assertEqual(procmac.parse_procargs2(buf), (["sh"], {"A": "1"}))

    def test_argc_zero(self):
        buf = procargs2(0, b"/bin/sh", [], [b"A=1", b"B=2"])
        self.assertEqual(procmac.parse_procargs2(buf), ([], {"A": "1", "B": "2"}))

    def test_no_env(self):
        buf = procargs2(2, b"/bin/sleep", [b"sleep", b"9"], [])
        self.assertEqual(procmac.parse_procargs2(buf), (["sleep", "9"], {}))

    def test_value_with_equals_and_repeated_name(self):
        buf = procargs2(1, b"/bin/sh", [b"sh"], [b"A=x=y", b"A=second", b"NOEQUALS"])
        self.assertEqual(procmac.parse_procargs2(buf), (["sh"], {"A": "x=y"}))

    def test_withheld_env_is_none_not_empty(self):
        buf = procargs2(2, b"/bin/sleep", [b"sleep", b"9"], None)
        self.assertIsNone(procmac.parse_procargs2(buf))

    def test_truncated(self):
        full = procargs2(2, b"/bin/sleep", [b"sleep", b"9"], [b"A=1"])
        cut_at = full.index(b"A=1") + 2  # mid env entry, before its NUL
        for n in (0, 3, 6, len(struct.pack("=i", 2)) + 4, full.index(b"sleep") + 3, cut_at):
            with self.subTest(n=n):
                self.assertIsNone(procmac.parse_procargs2(full[:n]))

    def test_argc_beyond_the_strings(self):
        buf = struct.pack("=i", 5) + b"/bin/sh\0\0sh\0"
        self.assertIsNone(procmac.parse_procargs2(buf))

    def test_garbage(self):
        for buf in (b"", b"\xff\xff\xff\xff", struct.pack("=i", -1) + b"x\0\0",
                    struct.pack("=i", 2**30) + b"/bin/sh\0\0sh\0\0", b"\x01\x00\x00\x00nonul",
                    os.urandom(3)):
            with self.subTest(buf=buf):
                self.assertIsNone(procmac.parse_procargs2(buf))

    def test_non_utf8_round_trips(self):
        buf = procargs2(2, b"/bin/x", [b"x", b"caf\xe9"], [b"K\xff=v\xfe"])
        argv, env = procmac.parse_procargs2(buf)
        self.assertEqual(argv, ["x", "caf\udce9"])
        self.assertEqual(env, {"K\udcff": "v\udcfe"})
        self.assertEqual(os.fsencode(argv[1]), b"caf\xe9")


class ProcargsEio(unittest.TestCase):
    """procargs on a sysctl that answers EIO: passing on a Mac (a pid starting or ending), so read
    again; after PROCARGS_TRIES, None for a pid gone or exiting, Unavailable for one that runs."""

    def run_with(self, errnos, info=("Python", "S", 1, 1)):
        answers = list(errnos)

        class Lib:
            def sysctl(self, *a):
                err = answers.pop(0)
                ctypes.set_errno(err)
                return -1 if err else 0
        with mock.patch.object(procmac, "_lib", Lib), \
                mock.patch.object(procmac, "_sysctl_int", lambda mib: 64), \
                mock.patch.object(procmac, "parse_procargs2", lambda b: (["read"], {})), \
                mock.patch.object(procmac, "bsdinfo", lambda pid: info), \
                mock.patch.object(procmac, "PROCARGS_WAIT", 0):
            try:
                return procmac.procargs(7)
            finally:
                self.assertEqual(answers, [])

    def test_an_eio_then_a_read_returns_the_read(self):
        self.assertEqual(self.run_with([errno.EIO, errno.EIO, 0]), (["read"], {}))

    def test_eio_each_time_from_a_pid_gone_or_exiting_is_none(self):
        self.assertIsNone(self.run_with([errno.EIO] * 3, info=None))
        self.assertIsNone(self.run_with([errno.EIO] * 3, info=("Python", "Z", 1, 1)))

    def test_eio_each_time_from_a_running_pid_raises(self):
        with self.assertRaisesRegex(procmac.Unavailable, "KERN_PROCARGS2 7"):
            self.run_with([errno.EIO] * 3)

    def test_another_error_raises_at_once_and_einval_reads_none(self):
        with self.assertRaises(procmac.Unavailable):
            self.run_with([errno.ENOMEM])
        self.assertIsNone(self.run_with([errno.EINVAL]))


class CtimeStart(unittest.TestCase):
    """procStart is UTC whatever the local zone, so these run under a zone far from it."""

    def setUp(self):
        self.tz = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Kolkata"
        time.tzset()

    def tearDown(self):
        if self.tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.tz
        time.tzset()

    def test_two_digit_day(self):
        # 2026-11-30 17:58:45 UTC, plus some microseconds that must not round up
        self.assertEqual(procmac.ctime_start(1_796_061_525_999_999), "Mon Nov 30 17:58:45 2026")

    def test_one_digit_day_pads_with_a_space(self):
        # 2026-11-03 09:05:07 UTC
        self.assertEqual(procmac.ctime_start(1_793_696_707_000_000), "Tue Nov  3 09:05:07 2026")


class ProcstartMatches(unittest.TestCase):
    """A session file's ctime procStart against bsdinfo's start: word by word, padding and
    leading zeros aside."""

    START = 1_793_696_707_456_789  # 2026-11-03 09:05:07.456789 UTC, a one-digit day

    def test_either_day_padding_and_extra_spaces_match(self):
        for stored in ("Tue Nov  3 09:05:07 2026", "Tue Nov 03 09:05:07 2026",
                       "  Tue Nov 3   09:05:07 2026 "):
            with self.subTest(stored=stored):
                self.assertTrue(procmac.procstart_matches(stored, self.START))

    def test_another_second_day_year_or_zone_doesnt_match(self):
        for stored in ("Tue Nov  3 09:05:08 2026", "Tue Nov 13 09:05:07 2026",
                       "Tue Nov  3 09:05:07 2025", "Tue Nov  3 14:35:07 2026", "junk", ""):
            with self.subTest(stored=stored):
                self.assertFalse(procmac.procstart_matches(stored, self.START))

    def test_wrong_types_or_an_out_of_range_start_dont_match(self):
        self.assertFalse(procmac.procstart_matches(None, self.START))
        self.assertFalse(procmac.procstart_matches(str(self.START), None))
        self.assertFalse(procmac.procstart_matches("Tue Nov  3 09:05:07 2026", 10 ** 30))


class TerminalFields(unittest.TestCase):

    def test_nodev_is_no_terminal(self):
        self.assertEqual(procmac.terminal_fields(0xFFFFFFFF, 812, 0), (None, 812, 0))

    def test_a_device_passes_as_given(self):
        self.assertEqual(procmac.terminal_fields(0x10000003, 812, 812), (0x10000003, 812, 812))
        self.assertEqual(procmac.terminal_fields(0, 1, 0), (0, 1, 0))

    def test_the_fields_read_are_in_the_struct(self):
        off = {"pbi_pgid": 100, "e_tdev": 108, "e_tpgid": 112}  # after pbi_nfiles at 96
        for field, want in off.items():
            with self.subTest(field=field):
                self.assertEqual(getattr(procmac.ProcBsdInfo, field).offset, want)


class StateOf(unittest.TestCase):

    def test_mapping(self):
        cases = [(procmac.SZOMB, 0, "Z"), (procmac.SSTOP, 0, "T"), (procmac.SRUN, 0, "R"),
                 (procmac.SSLEEP, 0, "S"), (procmac.SIDL, 0, "S"), (0, 0, "S"),
                 (procmac.SRUN, procmac.PROC_FLAG_INEXIT, "Z"),
                 (procmac.SSTOP, procmac.PROC_FLAG_INEXIT | 0x10, "Z"),
                 (procmac.SRUN, 0x10 | 0x40, "R")]
        for status, flags, want in cases:
            with self.subTest(status=status, flags=flags):
                self.assertEqual(procmac.state_of(status, flags), want)

    def test_exited_states_match_lanelib(self):
        import lanelib
        self.assertIn(procmac.state_of(procmac.SZOMB, 0), lanelib.EXITED)
        self.assertIn(procmac.state_of(procmac.SSTOP, 0), lanelib.STOPPED)


class Layouts(unittest.TestCase):

    def test_sizes_match_the_headers(self):
        documented = {"ProcBsdInfo": 136, "VinfoStat": 136, "VnodeInfo": 152,
                      "VnodeInfoPath": 1176, "ProcVnodePathInfo": 2352, "ProcFileInfo": 24,
                      "VnodeFdInfoWithPath": 1200, "ProcFdInfo": 8, "InSockInfo": 80,
                      "TcpSockInfo": 120, "UnSockInfo": 528, "SockbufInfo": 24,
                      "SocketInfo": 768, "SocketFdInfo": 792, "Timeval": 16}
        self.assertEqual({c.__name__ for c in procmac.SIZES}, set(documented))
        for name, size in documented.items():
            with self.subTest(struct=name):
                self.assertEqual(ctypes.sizeof(getattr(procmac, name)), size)
        procmac.check_sizes()

    def test_field_offsets_the_reads_use(self):
        off = {"pbi_comm": 48, "pbi_name": 64, "pbi_start_tvsec": 120}
        for field, want in off.items():
            self.assertEqual(getattr(procmac.ProcBsdInfo, field).offset, want)
        self.assertEqual(procmac.SocketInfo.soi_so.offset, 136)
        self.assertEqual(procmac.SocketInfo.soi_kind.offset, 232)
        self.assertEqual(procmac.SocketInfo.soi_proto.offset, 240)
        self.assertEqual(procmac.TcpSockInfo.tcpsi_state.offset, 80)
        self.assertEqual(procmac.InSockInfo.insi_lport.offset, 4)
        self.assertEqual(procmac.VnodeInfoPath.vip_path.offset, 152)

    def test_a_wrong_size_refuses(self):
        saved = dict(procmac.SIZES)
        procmac.SIZES[procmac.ProcFdInfo] = 9
        try:
            with self.assertRaises(procmac.Unavailable):
                procmac.check_sizes()
        finally:
            procmac.SIZES.clear()
            procmac.SIZES.update(saved)


class LazyLoad(unittest.TestCase):

    def test_import_loads_no_library(self):
        code = ("import ctypes, sys\n"
                "def refuse(*a, **k): raise AssertionError('CDLL at import')\n"
                "ctypes.CDLL = refuse\n"
                f"sys.path.insert(0, {SCRIPTS!r})\n"
                "import procmac\n"
                "assert procmac._LIB is None\n"
                "print('ok')\n")
        out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, "ok"), out.stderr)

    @unittest.skipIf(DARWIN, "libSystem loads on Darwin")
    def test_a_read_off_darwin_raises_unavailable(self):
        for read in (procmac.pids, lambda: procmac.bsdinfo(os.getpid()),
                     lambda: procmac.terminal(os.getpid()), procmac.boot_id):
            with self.subTest(read=read):
                with self.assertRaises(procmac.Unavailable):
                    read()
        self.assertIsNone(procmac._LIB)
        self.assertFalse(procmac.self_check())


CHILD = """
import socket, sys, time
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen()
f = open(sys.argv[2], "w")
print(s.getsockname()[1], flush=True)
time.sleep(600)
"""


@unittest.skipUnless(DARWIN, "libproc and sysctl exist only on Darwin")
@unittest.skipUnless(not DARWIN or _binds_localhost(), "this sandbox refuses binding 127.0.0.1 "
                     "(macOS), which the child serves on; runs outside it")
class DarwinReads(unittest.TestCase):
    """procmac against a real child. Each assertion is a struct layout or an errno path proved
    on the running kernel."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.file = os.path.join(self.dir, "held.txt")
        self.argv = [sys.executable, "-c", CHILD, "procmac-marker", self.file]
        env = dict(os.environ, PROCMAC_TEST_VAR="value-1")
        self.child = subprocess.Popen(self.argv, cwd=self.dir, env=env, stdout=subprocess.PIPE,
                                      text=True)
        self.addCleanup(self.reap)
        self.port = int(self.child.stdout.readline())

    def reap(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait()
        self.child.stdout.close()

    def wait_state(self, want):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            st = procmac.bsdinfo(self.child.pid)
            if st is not None and st[1] == want:
                return st
            time.sleep(0.05)
        self.fail(f"child never reached state {want}: {procmac.bsdinfo(self.child.pid)}")

    def test_reads(self):
        pid = self.child.pid
        self.assertIn(pid, procmac.pids())
        comm, state, ppid, start = procmac.bsdinfo(pid)
        self.assertTrue(comm)
        self.assertIn(state, ("R", "S"))
        self.assertEqual(ppid, os.getpid())
        self.assertGreater(start, 0)
        self.assertLessEqual(abs(start / 1e6 - time.time()), 60)  # wall clock
        self.assertEqual(procmac.cwd(pid), os.path.realpath(self.dir))
        argv, env = procmac.procargs(pid)
        self.assertEqual(argv[-4:], self.argv[-4:])
        self.assertEqual(env.get("PROCMAC_TEST_VAR"), "value-1")
        self.assertIn(self.port, procmac.tcp_listen_ports(pid).values())
        kinds = {kind for _, kind in procmac.fds(pid)}
        self.assertLessEqual({procmac.PROX_FDTYPE_VNODE, procmac.PROX_FDTYPE_SOCKET}, kinds)
        self.assertIn(os.path.realpath(self.file), procmac.open_paths(pid))

    def test_socket_id_is_shared_by_holders(self):
        # One listening socket held by this process and by a child it passed the fd to: both
        # pids must report the same nonzero id, as two holders share one /proc socket inode.
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen()
        self.addCleanup(s.close)
        port = s.getsockname()[1]
        holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                  pass_fds=(s.fileno(),))
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        mine = {v: k for k, v in procmac.tcp_listen_ports(os.getpid()).items()}
        theirs = {v: k for k, v in procmac.tcp_listen_ports(holder.pid).items()}
        self.assertIn(port, mine)
        self.assertNotEqual(mine[port], 0)
        self.assertEqual(theirs.get(port), mine[port])

    def test_stopped_then_zombie_then_gone(self):
        pid = self.child.pid
        os.kill(pid, signal.SIGSTOP)
        self.wait_state("T")
        os.kill(pid, signal.SIGCONT)
        os.kill(pid, signal.SIGKILL)
        self.wait_state("Z")  # killed, not yet reaped
        self.assertIsNone(procmac.cwd(pid))
        self.child.wait()
        self.assertIsNone(procmac.bsdinfo(pid))
        self.assertIsNone(procmac.terminal(pid))
        self.assertIsNone(procmac.cwd(pid))
        self.assertIsNone(procmac.procargs(pid))
        self.assertIsNone(procmac.fds(pid))
        self.assertIsNone(procmac.open_paths(pid))
        self.assertEqual(procmac.tcp_listen_ports(pid), {})

    @unittest.skipUnless(not DARWIN or _runs_ps(), "this sandbox refuses running ps (macOS); "
                         "runs outside it")
    def test_procstart_format_matches_ps(self):
        # The procStart check: Claude Code's macOS session files write ps's lstart form in UTC.
        start = procmac.bsdinfo(self.child.pid)[3]
        ps = subprocess.run(["ps", "-o", "lstart=", "-p", str(self.child.pid)],
                            capture_output=True, text=True, check=True, timeout=30,
                            env={**os.environ, "TZ": "UTC"}).stdout.strip()
        self.assertEqual(procmac.ctime_start(start), ps)

    def test_terminal(self):
        # The child shares this process's session and group, so its terminal reads the same.
        mine = procmac.terminal(os.getpid())
        self.assertIsNotNone(mine)
        self.assertEqual(procmac.terminal(self.child.pid), mine)
        self.assertEqual(mine[1], os.getpgrp())
        ttys = [fd for fd in (0, 1, 2) if os.isatty(fd)]
        if ttys:
            want = os.stat(os.ttyname(ttys[0])).st_rdev & 0xFFFFFFFF
            self.assertEqual(mine[0], want)
        # A new session has no controlling terminal: NODEV reads None.
        loner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                 start_new_session=True)
        self.addCleanup(loner.wait)
        self.addCleanup(loner.kill)
        tdev, pgid, _ = procmac.terminal(loner.pid)
        self.assertEqual((tdev, pgid), (None, loner.pid))

    @unittest.skipUnless(not DARWIN or _reads_boot_session(), "this sandbox refuses the sysctl "
                         "kern.bootsessionuuid (macOS); runs outside it")
    def test_boot_and_self(self):
        first = procmac.boot_id()
        self.assertTrue(first)
        self.assertEqual(procmac.boot_id(), first)
        boot = procmac.boot_time()
        self.assertIsNotNone(boot)
        self.assertLess(boot, procmac.bsdinfo(self.child.pid)[3] / 1e6)
        self.assertTrue(procmac.self_check())


if __name__ == "__main__":
    unittest.main()
