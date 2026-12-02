"""lanelib's process layer on macOS, driven on any OS: DARWIN flipped on and a fake procmac (a
table of processes; the real Unavailable, ctime_start and procstart_matches), so each macOS
branch runs here. Covered: every dispatched primitive, CantTell (never an OSError, never "gone")
wherever procmac raises Unavailable, pids_visible on self_check, the procStart helper for a
ctime string and an int, the int starts lanelib records, a fake /proc tree keeping the Linux
reader with DARWIN on, Linux never loading procmac, the real loader, and heavyguard's macOS
reads and gtimeout."""
import calendar
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

import _fixture  # noqa: F401  (puts lanelib on sys.path)
import lanelib
import procmac  # beside lanelib, on sys.path from _fixture
import heavyguard

# 2026-11-03 19:02:03.456789 UTC, a Tuesday: a one-digit day, for the procStart padding
START = calendar.timegm((2026, 11, 3, 19, 2, 3)) * 1_000_000 + 456_789
CTIME = "Tue Nov  3 19:02:03 2026"  # what a macOS session file writes for START
SEC = 1_000_000
ZSH, CLAUDE, SHELL, ME, SERVER, HOLDER, TMUXD, ZOMBIE, BROKEN = 24, 30, 40, 50, 60, 61, 77, 36, 39
SOCK = 0xABCDEF  # a listening socket's id (soi_so), held by SERVER and HOLDER
ROOT = "/Users/u/lanes/api"
TMUX = "/private/tmp/tmux-501/default"


class FakeProcmac(types.SimpleNamespace):
    """procmac's contract from a table: None for a gone or another user's pid, Unavailable (an
    OSError) for each pid in `unread`, and for "pids", "boot" or "fds" there."""

    Unavailable = procmac.Unavailable
    ctime_start = staticmethod(procmac.ctime_start)
    procstart_matches = staticmethod(procmac.procstart_matches)

    def __init__(self):
        super().__init__(
            # pid: (comm, state, ppid, start, cwd, argv, env, {socket id: port}, open paths)
            procs={
                ZSH: ("zsh", "S", 1, START - 9 * SEC, "/Users/u", ["-zsh"], {}, {}, []),
                CLAUDE: ("2.1.332", "R", ZSH, START, "/Users/u/repo",
                         ["/Users/u/.local/bin/claude", "--model", "opus"],
                         {"CLAUDE_CODE_SESSION_ID": "sid-1", "TMUX": f"{TMUX},{TMUXD},0",
                          "TMUX_PANE": "%3"}, {}, []),
                SHELL: ("zsh", "S", CLAUDE, START + 2 * SEC, "/Users/u/repo", ["zsh"],
                        {"CLAUDE_CODE_SESSION_ID": "sid-1"}, {}, []),
                ME: ("python3", "S", SHELL, START + 3 * SEC, "/Users/u/repo",
                     ["gtimeout", "20", "npm", "test"], {}, {}, []),
                SERVER: ("node", "S", SHELL, START + 4 * SEC, ROOT + "/web",
                         ["node", "server.js"], {"LANE_SERVE": "tok"}, {SOCK: 5191, 7: 9229},
                         ["/dev/null", ROOT + "/.git/index.lock"]),
                HOLDER: ("node", "S", SERVER, START + 5 * SEC, "/elsewhere", ["node"], {},
                         {SOCK: 5191}, []),
                TMUXD: ("tmux", "S", 1, START - 50 * SEC, "/", ["tmux"], {}, {}, []),
                ZOMBIE: ("sleep", "Z", ZSH, START - 1 * SEC, None, None, None, {}, None),
            },
            unread=set(), check=True)

    def _row(self, pid):
        if pid in self.unread:
            raise procmac.Unavailable(5, f"proc_pidinfo({pid}): Input/output error")
        return self.procs.get(pid)

    def pids(self):
        if "pids" in self.unread:
            raise procmac.Unavailable(5, "proc_listallpids: Input/output error")
        return sorted(self.procs) + sorted(p for p in self.unread if isinstance(p, int))

    def bsdinfo(self, pid):
        row = self._row(pid)
        return row[:4] if row else None

    def cwd(self, pid):
        row = self._row(pid)
        return row[4] if row else None

    def procargs(self, pid):
        row = self._row(pid)
        return (list(row[5]), dict(row[6])) if row and row[5] is not None else None

    def tcp_listen_ports(self, pid):
        if "fds" in self.unread:
            raise procmac.Unavailable(5, "PROC_PIDLISTFDS: Input/output error")
        row = self._row(pid)
        return dict(row[7]) if row else {}

    def open_paths(self, pid):
        if "fds" in self.unread:
            raise procmac.Unavailable(5, "PROC_PIDLISTFDS: Input/output error")
        row = self._row(pid)
        return list(row[8]) if row and row[8] is not None else None

    def boot_id(self):
        if "boot" in self.unread:
            raise procmac.Unavailable(5, "sysctl kern.bootsessionuuid: Input/output error")
        return "BOOT-UUID"

    def boot_time(self):
        if "boot" in self.unread:
            raise procmac.Unavailable("libSystem won't load")
        return START // SEC - 3600

    def self_check(self):
        return self.check


class Darwin(unittest.TestCase):
    """DARWIN on, the fake procmac loaded, the sandbox markers off, a temp config dir."""

    def setUp(self):
        self.pm = FakeProcmac()
        for p in (mock.patch.object(lanelib, "DARWIN", True),
                  mock.patch.object(lanelib, "_PROCMAC", self.pm)):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.cfg)
        os.makedirs(os.path.join(self.cfg, "sessions"))
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.cfg})
        env.start()
        self.addCleanup(env.stop)
        for key in ("_LANE_TEST_SANDBOXED", "SANDBOX_RUNTIME"):
            os.environ.pop(key, None)

    def session(self, pid, start=CTIME, sid="sid-1", **more):
        s = {"pid": pid, "procStart": start, "sessionId": sid, "cwd": "/Users/u/repo",
             "kind": "interactive", **more}
        with open(os.path.join(self.cfg, "sessions", f"{pid}.json"), "w") as f:
            json.dump(s, f)
        return s

    def cant_tell(self, fn, *args, **kwargs):
        """fn raises CantTell, which no `except OSError` catches."""
        with self.assertRaises(lanelib.CantTell):
            try:
                fn(*args, **kwargs)
            except OSError:  # a caller reading OSError as "gone" must never get here
                self.fail(f"{fn.__name__} let an OSError out")


class Dispatch(Darwin):
    """Each primitive answers from procmac on macOS."""

    def test_proc_stat_and_start(self):
        self.assertEqual(lanelib.proc_stat(CLAUDE), ("2.1.332", "R", ZSH, START))
        self.assertEqual(lanelib.proc_start(CLAUDE), START)
        self.assertIsNone(lanelib.proc_stat(999))
        for bad in (0, -1, 2 ** 31, "x", None):
            self.assertIsNone(lanelib.proc_stat(bad))

    def test_proc_alive_and_pid_present(self):
        p = lanelib.Proc(CLAUDE, ZSH, START, "R", "2.1.332", None, ())
        self.assertTrue(lanelib.proc_alive(p))
        self.assertFalse(lanelib.proc_alive(p._replace(start=START + 1)))  # a reused pid
        self.assertTrue(lanelib.pid_present(CLAUDE))
        self.assertFalse(lanelib.pid_present(ZOMBIE))
        self.assertFalse(lanelib.pid_present(999))

    def test_cwd(self):
        self.assertEqual(lanelib.proc_cwd(SERVER), ROOT + "/web")
        self.assertTrue(lanelib.proc_cwd_inside(SERVER, ROOT, resolved=True))
        self.assertFalse(lanelib.proc_cwd_inside(HOLDER, ROOT, resolved=True))
        self.assertFalse(lanelib.proc_cwd_inside(ZOMBIE, ROOT, resolved=True))

    def test_environment_and_argv(self):
        self.assertEqual(lanelib.proc_env_sid(CLAUDE), "sid-1")
        self.assertIsNone(lanelib.proc_env_sid(ZSH))
        with self.assertRaises(ProcessLookupError):  # unreadable, as Linux raises an OSError
            lanelib.proc_env_sid(999)
        self.assertEqual(lanelib.proc_env(SERVER, "LANE_SERVE"), "tok")
        self.assertIsNone(lanelib.proc_env(SERVER, "NOPE"))
        self.assertIsNone(lanelib.proc_env(ZOMBIE, "LANE_SERVE"))
        self.assertEqual(lanelib.proc_cmdline(CLAUDE),
                         ["/Users/u/.local/bin/claude", "--model", "opus"])
        self.assertIsNone(lanelib.proc_cmdline(ZOMBIE))

    def test_a_hidden_environment_is_told_from_a_gone_pid(self):
        # macOS withholds the environment (and so procargs) of Apple's own binaries.
        self.pm.procs[ZOMBIE] = ("sleep", "S") + self.pm.procs[ZOMBIE][2:]  # runs, unreadable
        self.assertIsNone(lanelib.proc_env(ZOMBIE, "LANE_SERVE"))  # as for a gone pid
        self.assertTrue(lanelib.env_hidden(ZOMBIE))
        self.assertFalse(lanelib.env_hidden(SERVER))  # its environment reads
        self.assertFalse(lanelib.env_hidden(ZSH))  # an empty one reads too
        self.assertFalse(lanelib.env_hidden(999))  # gone
        self.pm.procs[ZOMBIE] = ("sleep", "Z") + self.pm.procs[ZOMBIE][2:]
        self.assertFalse(lanelib.env_hidden(ZOMBIE))  # exited
        # One that exits, or whose pid is reused, during the procargs read is no hidden one.
        row = ("sleep", "S") + self.pm.procs[ZOMBIE][2:]
        for after in (None, row[:3] + (START + 1,) + row[4:], ("sleep", "Z") + row[2:]):
            with self.subTest(after=after and after[1:4]):
                self.pm.procs[ZOMBIE] = row
                real = self.pm.procargs

                def procargs(pid, after=after):
                    got = real(pid)
                    if after is None:
                        del self.pm.procs[ZOMBIE]
                    else:
                        self.pm.procs[ZOMBIE] = after
                    return got
                with mock.patch.object(self.pm, "procargs", procargs, create=True):
                    self.assertFalse(lanelib.env_hidden(ZOMBIE))
        with mock.patch.object(lanelib, "DARWIN", False):  # Linux reads every one
            self.assertFalse(lanelib.env_hidden(os.getpid()))

    def test_scan(self):
        procs = lanelib.scan()
        self.assertEqual(set(procs), set(self.pm.procs))
        self.assertEqual(procs[SERVER], lanelib.Proc(SERVER, SHELL, START + 4 * SEC, "S", "node",
                                                     ROOT + "/web", ("node", "server.js")))
        self.assertEqual(procs[ZOMBIE].argv, ())
        tree = lanelib.scan(full=False)
        self.assertEqual(tree[SERVER], procs[SERVER]._replace(cwd=None, argv=()))
        self.assertNotIn(ZOMBIE, lanelib.children(tree).get(ZSH, []))

    def test_listeners_and_socket_pids(self):
        self.assertEqual(lanelib.listeners(5191), {SOCK})
        self.assertEqual(lanelib.listeners(9229), {7})
        self.assertEqual(lanelib.listeners(1), set())
        self.assertEqual(lanelib.socket_pids({SOCK, 12345}), {SOCK: {SERVER, HOLDER}, 12345: set()})
        self.assertEqual(lanelib.socket_pids(set()), {})

    def test_ancestry(self):
        self.assertEqual(lanelib.ancestry(ME), [(SHELL, START + 2 * SEC), (CLAUDE, START),
                                                (ZSH, START - 9 * SEC)])  # pid 1: root's, None

    def test_boot_and_epoch(self):
        self.assertEqual(lanelib.boot_id(), "BOOT-UUID")
        self.assertEqual(lanelib.boot_time(), START // SEC - 3600)
        self.assertEqual(lanelib.proc_epoch(START), START / SEC)

    def test_open_under(self):
        self.assertEqual(lanelib.open_under(SERVER, ROOT), ROOT + "/.git/index.lock")
        self.assertIsNone(lanelib.open_under(CLAUDE, ROOT))
        self.assertIsNone(lanelib.open_under(999, ROOT))  # gone
        self.pm.procs[ZOMBIE] = ("sleep", "S") + self.pm.procs[ZOMBIE][2:]  # runs, unreadable
        self.assertEqual(lanelib.open_under(ZOMBIE, ROOT), lanelib.CANT_READ_FILES)

    def test_session_state_and_sessions_above(self):
        claude = self.session(CLAUDE)
        self.session(SHELL, start="Tue Nov  3 19:02:05 2026", sid="sid-x")  # a nested claude
        self.assertEqual(lanelib.session_state(claude), "R")
        self.assertTrue(lanelib.session_running(claude))
        self.assertIsNone(lanelib.session_state(dict(claude, procStart="Tue Nov  3 19:02:04 2026")))
        above = lanelib.sessions_above(ME)
        self.assertEqual([(s["pid"], p.pid, p.start, p.cwd) for s, p in above],
                         [(SHELL, SHELL, START + 2 * SEC, "/Users/u/repo"),  # nearest first
                          (CLAUDE, CLAUDE, START, "/Users/u/repo")])
        self.pm.procs[SHELL] = self.pm.procs[SHELL][:3] + (START + 5 * SEC,) + \
            self.pm.procs[SHELL][4:]
        self.assertEqual([s["pid"] for s, _ in lanelib.sessions_above(ME)], [CLAUDE])

    def test_proc_tmux(self):
        self.assertEqual(lanelib.proc_tmux(CLAUDE), (TMUX, TMUXD, START - 50 * SEC, "%3"))
        self.assertIsNone(lanelib.proc_tmux(SHELL))  # no TMUX
        self.pm.procs[CLAUDE][6]["TMUX_PANE"] = "%3\udcff"  # not UTF-8 in the kernel's bytes
        self.assertIsNone(lanelib.proc_tmux(CLAUDE))

    def test_serve_state(self):
        rec = {"boot": "BOOT-UUID", "token": "tok", "port": 5191}
        self.assertEqual(lanelib.serve_state(rec, ROOT, float("inf")), "listening")
        self.assertEqual(lanelib.serve_state(dict(rec, port=5000), ROOT, float("inf")), "running")
        self.assertIsNone(lanelib.serve_state(dict(rec, token="other"), ROOT, float("inf")))
        self.assertIsNone(lanelib.serve_state(dict(rec, boot="OLD"), ROOT, float("inf")))
        with self.assertRaises(TimeoutError):
            lanelib.serve_state(rec, ROOT, 0)


class StartOf(Darwin):
    """proc_start_of keeps a ctime procStart; start_matches is the one compare; what lanelib
    records is an int."""

    def test_proc_start_of_widens_on_darwin_only(self):
        self.assertEqual(lanelib.proc_start_of({"procStart": CTIME}), CTIME)
        self.assertEqual(lanelib.proc_start_of({"procStart": "123"}), 123)
        self.assertEqual(lanelib.proc_start_of({"procStart": 123}), 123)
        for junk in ("", "  ", "a\nb", "x" * (lanelib.CTIME_MAX + 1), 1.5, True, None, [1]):
            self.assertIsNone(lanelib.proc_start_of({"procStart": junk}), junk)
        with mock.patch.object(lanelib, "DARWIN", False):
            self.assertIsNone(lanelib.proc_start_of({"procStart": CTIME}))

    def test_start_matches(self):
        self.assertTrue(lanelib.start_matches(CTIME, START))
        self.assertTrue(lanelib.start_matches("Tue Nov 03 19:02:03 2026", START))
        self.assertFalse(lanelib.start_matches(CTIME, START + SEC))
        self.assertFalse(lanelib.start_matches(CTIME, None))
        self.assertFalse(lanelib.start_matches(CTIME, str(START)))
        self.assertTrue(lanelib.start_matches(START, START))  # an int compares as it always has
        self.assertFalse(lanelib.start_matches(START, START + 1))
        self.assertFalse(lanelib.start_matches(None, None))
        with mock.patch.object(lanelib, "DARWIN", False):
            self.assertFalse(lanelib.start_matches(CTIME, START))
            self.assertTrue(lanelib.start_matches(5, 5))

    def test_lead_record_stores_live_microseconds(self):
        s = self.session(CLAUDE)
        rec = lanelib.lead_record(s, lanelib.proc_tmux(CLAUDE))
        self.assertEqual((rec["pid"], rec["procStart"]), (CLAUDE, START))
        self.assertEqual(rec["tmux"], [TMUX, TMUXD, START - 50 * SEC, "%3"])
        self.assertTrue(lanelib.start_matches(lanelib.proc_start_of(s), rec["procStart"]))
        self.assertEqual(lanelib.session_state(rec), "R")  # a record's int start, then
        self.assertEqual(lanelib.session_start(s), START)
        with self.assertRaises(lanelib.CantTell):  # its process is no longer the one named
            lanelib.lead_record(dict(s, procStart="Tue Nov  3 19:02:09 2026"), None)

    def test_lead_record_is_read_back(self):
        repo = types.SimpleNamespace(lead_path=os.path.join(self.cfg, "lead.json"))
        lanelib.write_lead(repo, lanelib.lead_record(self.session(CLAUDE), None))
        self.assertEqual(lanelib.read_lead(repo)["procStart"], START)


class Unavailable(Darwin):
    """procmac's Unavailable is never "gone", "no process" or "no sessions"."""

    def test_canttell_is_no_oserror(self):
        self.assertFalse(issubclass(lanelib.CantTell, OSError))

    def test_each_read_of_an_unreadable_pid(self):
        self.pm.unread.add(SERVER)
        p = lanelib.Proc(SERVER, SHELL, START + 4 * SEC, "S", "node", None, ())
        for fn, args in ((lanelib.proc_stat, (SERVER,)), (lanelib.proc_start, (SERVER,)),
                         (lanelib.proc_alive, (p,)), (lanelib.pid_present, (SERVER,)),
                         (lanelib.proc_cwd, (SERVER,)), (lanelib.proc_cwd_inside, (SERVER, ROOT)),
                         (lanelib.proc_env_sid, (SERVER,)), (lanelib.proc_env, (SERVER, "X")),
                         (lanelib.proc_cmdline, (SERVER,)), (lanelib.proc_tmux, (SERVER,)),
                         (lanelib.env_hidden, (SERVER,)), (lanelib.ancestry, (HOLDER,)), (lanelib.scan, ()),
                         (lanelib.listeners, (5191,)), (lanelib.socket_pids, ({SOCK},)),
                         (lanelib.session_state, ({"pid": SERVER, "procStart": CTIME},))):
            with self.subTest(fn=fn.__name__):
                self.cant_tell(fn, *args)
        self.cant_tell(lanelib.scan, full=False)

    def test_pid_list(self):
        self.pm.unread.add("pids")
        for fn, args in ((lanelib.scan, ()), (lanelib.listeners, (5191,)),
                         (lanelib.socket_pids, ({SOCK},)), (lanelib.sessions_above, (ME,))):
            with self.subTest(fn=fn.__name__):
                self.cant_tell(fn, *args)

    def test_sockets(self):
        self.pm.unread.add("fds")
        self.cant_tell(lanelib.listeners, 5191)
        rec = {"boot": "BOOT-UUID", "token": "tok", "port": 5191}
        self.cant_tell(lanelib.serve_state, rec, ROOT, float("inf"))

    def test_boot(self):
        self.pm.unread.add("boot")
        self.cant_tell(lanelib.boot_id)
        self.cant_tell(lanelib.boot_time)
        self.cant_tell(lanelib.this_boot, {"boot": "BOOT-UUID"})  # never "an earlier boot"
        self.cant_tell(lanelib.serve_state, {"boot": "BOOT-UUID", "token": "tok", "port": 1},
                       ROOT, float("inf"))

    def test_open_under_names_the_process(self):
        self.pm.unread.add(SERVER)
        self.assertEqual(lanelib.open_under(SERVER, ROOT), lanelib.CANT_READ_FILES)
        self.pm.unread.discard(SERVER)
        self.pm.unread.add("fds")
        self.assertEqual(lanelib.open_under(SERVER, ROOT), lanelib.CANT_READ_FILES)

    def test_live_sessions_and_session_scan(self):
        self.session(CLAUDE)
        with open(os.path.join(self.cfg, "sessions", f"{SERVER}.json"), "w") as f:
            f.write("{")  # won't read, named for a pid procmac can't tell about
        self.pm.unread.add(SERVER)
        with mock.patch.object(lanelib, "REREAD_WAIT", 0):
            self.cant_tell(lanelib.session_scan)
            self.cant_tell(lanelib.live_sessions)

    def test_lead_unknown_names_the_file(self):
        repo = types.SimpleNamespace(lead_path=os.path.join(self.cfg, "lead.json"),
                                     main="/Users/u/repo")
        path = os.path.join(self.cfg, "sessions", f"{HOLDER}.json")
        with open(path, "w") as f:
            f.write("{")
        with mock.patch.object(lanelib, "REREAD_WAIT", 0), \
                mock.patch.object(lanelib, "session_scan",
                                  return_value=lanelib.Sessions([], [path])):
            self.assertIsNone(lanelib.lead_unknown(repo))  # its cwd is outside main
            self.pm.unread.add(HOLDER)
            self.assertEqual(lanelib.lead_unknown(repo), path)

    def test_lead_record(self):
        s = self.session(CLAUDE)
        self.pm.unread.add(CLAUDE)
        self.cant_tell(lanelib.lead_record, s, None)


class PidsVisible(Darwin):

    def test_true_only_on_a_passing_self_check(self):
        self.assertTrue(lanelib.pids_visible())
        self.pm.check = False
        self.assertFalse(lanelib.pids_visible())

    def test_self_check_that_raises(self):
        self.pm.self_check = mock.Mock(side_effect=procmac.Unavailable("no lib"))
        self.assertFalse(lanelib.pids_visible())

    def test_procmac_that_wont_load(self):
        with mock.patch.object(lanelib, "_procmac", side_effect=lanelib.CantTell("too old")):
            self.assertFalse(lanelib.pids_visible())

    def test_sandbox_marker_and_test_override(self):
        with mock.patch.dict(os.environ, {"SANDBOX_RUNTIME": "1"}):
            self.assertFalse(lanelib.pids_visible())
        self.pm.check = False
        with mock.patch.dict(os.environ, {"_LANE_TEST_SANDBOXED": "0"}):
            self.assertTrue(lanelib.pids_visible())

    def test_a_fake_tree_keeps_the_linux_check(self):
        self.pm.check = False
        tree = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tree)
        self.assertTrue(lanelib.pids_visible(tree))  # no pid 1 there: not the sandbox


class FakeTree(Darwin):
    """A /proc tree a test passes keeps the Linux reader, DARWIN on or not."""

    def test_proc_stat_reads_the_tree(self):
        tree = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tree)
        os.makedirs(os.path.join(tree, "123"))
        fields = ["S", "1"] + ["0"] * 17 + ["4242"] + ["0"] * 5
        with open(os.path.join(tree, "123", "stat"), "w") as f:
            f.write(f"123 (a b) {' '.join(fields)}\n")
        self.pm.unread.add("pids")
        self.assertEqual(lanelib.proc_stat(123, tree), ("a b", "S", 1, 4242))
        self.assertEqual(set(lanelib.scan(tree, full=False)), {123})


class LinuxNeverLoadsProcmac(unittest.TestCase):

    def test_linux_reads_proc(self):
        with mock.patch.object(lanelib, "DARWIN", False), \
                mock.patch.object(lanelib, "_procmac", side_effect=AssertionError("loaded")):
            lanelib.proc_stat(os.getpid())
            lanelib.ancestry(os.getpid())
            lanelib.proc_cmdline(os.getpid())
            lanelib.start_matches(CTIME, START)
            lanelib.proc_start_of({"procStart": CTIME})
            if sys.platform == "linux":
                self.assertEqual(lanelib.proc_start(os.getpid()),
                                 lanelib.proc_stat(os.getpid())[3])
                lanelib.scan(full=False)
                lanelib.pids_visible()


class Loader(unittest.TestCase):

    def test_loads_procmac_beside_lanelib_by_path(self):
        saved = sys.modules.pop("procmac")
        self.addCleanup(sys.modules.__setitem__, "procmac", saved)
        with mock.patch.object(lanelib, "_PROCMAC", None), \
                mock.patch.object(sys, "path", ["/nonexistent"]):
            mod = lanelib._procmac()
        self.assertEqual(os.path.realpath(mod.__file__),
                         os.path.join(lanelib.HERE, "procmac.py"))
        self.assertTrue(hasattr(mod, "procstart_matches"))

    def test_an_imported_procmac_is_reused(self):
        fake = types.SimpleNamespace(name="already")
        with mock.patch.dict(sys.modules, {"procmac": fake}), \
                mock.patch.object(lanelib, "_PROCMAC", None):
            self.assertIs(lanelib._procmac(), fake)

    def test_a_procmac_that_wont_load_cant_tell(self):
        saved = sys.modules.pop("procmac")
        self.addCleanup(sys.modules.__setitem__, "procmac", saved)
        with mock.patch.object(lanelib, "_PROCMAC", None), \
                mock.patch.object(lanelib, "HERE", "/nonexistent"), \
                self.assertRaises(lanelib.CantTell):
            lanelib._procmac()


class HeavyGuard(Darwin):

    def test_gtimeout_reads_as_timeout(self):
        for name in ("timeout", "gtimeout", "/opt/homebrew/bin/gtimeout"):
            with self.subTest(name=name):
                self.assertEqual(heavyguard.parse_timeout([name, "-k", "5", "20s", "npm", "t"]),
                                 (20.0, ["npm", "t"]))
                self.assertEqual(heavyguard.unwrap([name, "30", "npm", "test"]),
                                 (["npm", "test"], [30.0]))
        self.assertIsNone(heavyguard.parse_timeout(["xtimeout", "20", "npm"]))

    def test_cmdline_and_ancestors_go_through_lanelib(self):
        self.assertEqual(heavyguard.cmdline(ME), ["gtimeout", "20", "npm", "test"])
        self.assertEqual(heavyguard.cmdline(999), [])
        with mock.patch.object(os, "getpid", return_value=ME):
            lineage = heavyguard.ancestors()
            self.assertEqual(lineage[:2], [(SHELL, START + 2 * SEC), (CLAUDE, START)])
            self.assertTrue(heavyguard.short_run(30, ["npm", __file__], [], [(ME, 0)]))
            self.assertFalse(heavyguard.short_run(10, ["npm", __file__], [], [(ME, 0)]))

    def test_cant_tell_proves_nothing(self):
        self.pm.unread.update({ME, SHELL})
        self.assertEqual(heavyguard.cmdline(ME), [])
        with mock.patch.object(os, "getpid", return_value=ME):
            self.assertEqual(heavyguard.ancestors(), [])


if __name__ == "__main__":
    unittest.main()
