"""pass-respawn's process readers, toast and managed settings on macOS, driven on any OS: DARWIN
flipped on and a fake procmac (pids, bsdinfo, terminal and procargs from a table; the real
ctime_start and procstart_matches), so each macOS branch runs here. Also: a fake /proc tree a
test passes keeps the Linux reader with DARWIN on, Linux never loads procmac, and the real
loader finds skills/lanes/scripts/procmac.py."""
import calendar
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import test_pass_respawn as t

REPO = t.REPO
LANES_SCRIPTS = os.path.join(REPO, "skills", "lanes", "scripts")
sys.path.insert(0, LANES_SCRIPTS)
import procmac  # noqa: E402  (on sys.path from the line above)

# 2026-11-03 19:02:03.456789 UTC, a Tuesday: a one-digit day, for the procStart padding
START = calendar.timegm((2026, 11, 3, 19, 2, 3)) * 1_000_000 + 456_789
TTY = "/dev/null"  # a real device standing in for the pane's tty: its st_rdev is a tdev
OTHER_TTY = "/dev/zero"
TDEV = os.stat(TTY).st_rdev
OTHER_TDEV = os.stat(OTHER_TTY).st_rdev
# A zsh tab (24) running claude (30), with jobs on its terminal and elsewhere.
ME, SHELL, CLAUDE, ZSH, LAUNCHD = 50, 40, 30, 24, 1
VIM, OLDCLAUDE, NPM, SLEEP, ELSEWHERE, ZOMBIE, UNREAD = 31, 37, 33, 34, 32, 36, 39


class FakeProcmac(types.SimpleNamespace):
    """procmac's contract: bsdinfo (comm, state, ppid, start_us), terminal (tdev, pgid, tpgid),
    procargs (argv, env); None for a gone or another user's pid; Unavailable (an OSError) when
    it can't tell. unread names the pids (or "pids") that raise it."""

    Unavailable = procmac.Unavailable
    ctime_start = staticmethod(procmac.ctime_start)
    procstart_matches = staticmethod(procmac.procstart_matches)

    def __init__(self):
        super().__init__(
            procs={ME: ("python3", "S", SHELL, START + 3, (TDEV, ME, CLAUDE)),
                   SHELL: ("zsh", "S", CLAUDE, START + 2, (TDEV, SHELL, CLAUDE)),
                   CLAUDE: ("2.1.332", "R", ZSH, START, (TDEV, CLAUDE, CLAUDE)),
                   ZSH: ("zsh", "S", LAUNCHD, START - 9, (TDEV, ZSH, CLAUDE)),
                   VIM: ("vim", "T", ZSH, START - 5, (TDEV, VIM, CLAUDE)),
                   OLDCLAUDE: ("2.1.302", "T", ZSH, START - 4, (TDEV, OLDCLAUDE, CLAUDE)),
                   NPM: ("npm", "T", CLAUDE, START + 1, (TDEV, CLAUDE, CLAUDE)),  # its group
                   SLEEP: ("sleep", "S", ZSH, START - 3, (TDEV, SLEEP, CLAUDE)),  # running
                   ELSEWHERE: ("vim", "T", 8, START - 2, (OTHER_TDEV, ELSEWHERE, 9)),
                   ZOMBIE: ("sleep", "Z", ZSH, START - 1, (TDEV, ZOMBIE, CLAUDE))},
            argv={CLAUDE: ["/Users/u/.local/bin/claude", "--add-dir", "/x"],
                  ME: ["/usr/bin/python3", "-I", "/Users/u/dotclaude/skills/pass/scripts/"
                       "pass-respawn", "-C", "/r"]},
            unread=set(), asked=[])

    def _row(self, pid):
        self.asked.append(pid)
        if pid in self.unread:
            raise procmac.Unavailable(5, "proc_pidinfo: Input/output error")
        return self.procs.get(pid)

    def pids(self):
        if "pids" in self.unread:
            raise procmac.Unavailable(5, "proc_listallpids: Input/output error")
        return sorted(self.procs) + sorted(p for p in self.unread if isinstance(p, int))

    def bsdinfo(self, pid):
        row = self._row(pid)
        return row[:4] if row else None

    def terminal(self, pid):
        row = self._row(pid)
        return row[4] if row else None

    def procargs(self, pid):
        self._row(pid)
        return (self.argv[pid], {}) if pid in self.argv else None


class DarwinCase(unittest.TestCase):
    def setUp(self):
        self.mod = t.load()
        self.fake = FakeProcmac()
        for patch in (mock.patch.object(self.mod, "DARWIN", True),
                      mock.patch.object(self.mod, "_procmac", return_value=self.fake)):
            patch.start()
            self.addCleanup(patch.stop)


class Table(DarwinCase):
    def test_every_readable_pid_with_its_comm_and_ppid(self):
        got = self.mod.proc_table()
        self.assertEqual(got[CLAUDE], ("2.1.332", ZSH))
        self.assertEqual(got[ME], ("python3", SHELL))
        self.assertEqual(self.mod.ancestry(got, ME), [ME, SHELL, CLAUDE, ZSH])

    def test_a_pid_it_cant_read_is_left_out_and_ends_the_walk(self):
        self.fake.unread.add(SHELL)
        got = self.mod.proc_table()
        self.assertNotIn(SHELL, got)
        self.assertEqual(self.mod.ancestry(got, ME), [ME])

    def test_a_list_it_cant_read_is_empty(self):
        self.fake.unread.add("pids")
        self.assertEqual(self.mod.proc_table(), {})


class Start(DarwinCase):
    def test_microseconds_from_bsdinfo(self):
        self.assertEqual(self.mod.proc_start(CLAUDE), START)

    def test_gone_zombie_unread_or_not_a_pid_is_none(self):
        self.fake.unread.add(UNREAD)
        for pid in (99, ZOMBIE, UNREAD, 0, -1, 2 ** 31, "x", None):
            with self.subTest(pid=pid):
                self.assertIsNone(self.mod.proc_start(pid))


class SameWaiter(DarwinCase):
    """cancel signals only the waiter its lock names: a start read now that equals the one
    written. A waiter that couldn't read its own start wrote "None"; that must never match."""

    def test_the_written_start_matches(self):
        self.assertTrue(self.mod.same_waiter(ME, str(START + 3)))

    def test_none_beside_none_never_matches(self):
        self.fake.unread.add(ME)
        with mock.patch.object(self.mod, "is_pass_respawn", return_value=True):
            self.assertFalse(self.mod.same_waiter(ME, "None"))
            self.assertFalse(self.mod.same_waiter(None, "None"))


class SameWaiter(DarwinCase):
    """cancel signals only the waiter its lock names: a start read now that equals the one
    written. A waiter that couldn't read its own start wrote "None"; that must never match."""

    def test_the_written_start_matches(self):
        with mock.patch.object(self.mod, "is_pass_respawn", return_value=True):
            self.assertTrue(self.mod.same_waiter(ME, str(START + 3)))

    def test_none_beside_none_never_matches(self):
        self.fake.unread.add(ME)
        with mock.patch.object(self.mod, "is_pass_respawn", return_value=True):
            self.assertFalse(self.mod.same_waiter(ME, "None"))
            self.assertFalse(self.mod.same_waiter(None, "None"))


class Foreground(DarwinCase):
    def test_in_front_on_the_panes_terminal(self):
        self.assertTrue(self.mod.foreground(CLAUDE, TTY))

    def test_behind_a_stopped_job_or_another_group(self):
        # Ctrl+Z'd: the shell took the terminal back, so claude's group isn't its foreground.
        self.fake.procs[CLAUDE] = ("2.1.332", "T", ZSH, START, (TDEV, CLAUDE, ZSH))
        self.assertFalse(self.mod.foreground(CLAUDE, TTY))
        self.assertFalse(self.mod.foreground(SHELL, TTY))

    def test_no_terminal(self):
        for term in ((None, CLAUDE, 0), (None, CLAUDE, CLAUDE), (TDEV, CLAUDE, 0)):
            with self.subTest(term=term):
                self.fake.procs[CLAUDE] = ("2.1.332", "R", ZSH, START, term)
                self.assertFalse(self.mod.foreground(CLAUDE, TTY))

    def test_another_terminal_or_an_unknown_tty(self):
        for tty in (OTHER_TTY, "", "/nonexistent/tty"):
            with self.subTest(tty=tty):
                self.assertFalse(self.mod.foreground(CLAUDE, tty))

    def test_unavailable_or_gone_is_not_in_front(self):
        self.fake.unread.add(CLAUDE)
        self.assertFalse(self.mod.foreground(CLAUDE, TTY))
        self.assertFalse(self.mod.foreground(99, TTY))


class StoppedJobs(DarwinCase):
    def test_a_stopped_job_on_the_same_tty_outside_its_group(self):
        self.fake.procs[95] = ("gdb\x1b[2J", "T", ZSH, START, (TDEV, 95, CLAUDE))
        self.assertEqual(self.mod.stopped_jobs(CLAUDE),
                         [(VIM, "vim"), (OLDCLAUDE, "2.1.302"), (95, "gdb?[2J")])

    def test_none_without_a_terminal_or_for_a_gone_pid(self):
        self.fake.procs[CLAUDE] = ("2.1.332", "R", ZSH, START, (None, CLAUDE, 0))
        self.assertEqual(self.mod.stopped_jobs(CLAUDE), [])
        self.assertEqual(self.mod.stopped_jobs(99), [])

    def test_another_users_stopped_job_is_unseen(self):
        # libproc reads it as gone (None): the known limit darwin_stopped_jobs names.
        self.fake.procs.pop(VIM)
        self.assertEqual(self.mod.stopped_jobs(CLAUDE), [(OLDCLAUDE, "2.1.302")])

    def test_unavailable_refuses_never_none(self):
        for unread in (CLAUDE, "pids", UNREAD):
            with self.subTest(unread=unread):
                self.fake.unread = {unread}
                with self.assertRaises(self.mod.Refuse) as cm:
                    self.mod.stopped_jobs(CLAUDE)
                self.assertEqual(cm.exception.reason, "processes unreadable")

    def test_a_fake_tree_keeps_the_proc_reader(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        tail = " ".join(str(n) for n in range(9, 22))
        for pid, state, pgrp in ((30, "S", 30), (31, "T", 31)):
            os.makedirs(os.path.join(d, str(pid)))
            with open(os.path.join(d, str(pid), "stat"), "w") as f:
                f.write(f"{pid} (x) {state} 24 {pgrp} 24 34823 30 {tail} 5 0 0")
        self.fake.asked.clear()
        self.assertEqual(self.mod.stopped_jobs(30, d), [(31, "x")])
        self.assertEqual(self.mod.proc_table(d), {30: ("x", 24), 31: ("x", 24)})
        self.assertEqual(self.fake.asked, [])


class DroppedOnUnread(t.Base):
    """The waiter's caller: a stopped-jobs read that can't tell drops a plain pass, loud."""

    def setUp(self):
        super().setUp()
        self.commit("STATUS.md", t.GOOD, msg="Handoff")

    def test_an_unreadable_tab_drops_a_plain_pass(self):
        def unread(pid):
            raise self.mod.Refuse(1, "unread", "processes unreadable")
        self.mod.stopped_jobs = unread
        code, out = self.run_pass("--foreground")
        self.assertEqual(code, 1, out)
        self.assertDropped("busy", "pass dropped in tab 3: the tab's stopped jobs can't be read")
        self.assertIn("busy: the tab's stopped jobs can't be read (processes unreadable)",
                      self.log())

    def test_a_compact_pass_never_reads_them(self):
        def unread(pid):
            raise AssertionError("read for a compact pass")
        self.mod.stopped_jobs = unread
        code, out = self.run_pass("--compact", "--foreground")
        self.assertEqual(code, 0, out)


class ProcStart(DarwinCase):
    def setUp(self):
        super().setUp()
        self.files = {}
        self.mod.load_session = self.files.get

    def test_a_ctime_procstart_finds_the_session_with_either_padding(self):
        for stored in ("Tue Nov  3 19:02:03 2026", "Tue Nov 03 19:02:03 2026"):
            with self.subTest(stored=stored):
                self.files[CLAUDE] = {"pid": CLAUDE, "procStart": stored}
                self.assertEqual(self.mod.session_claude(self.mod.proc_table(), ME),
                                 (CLAUDE, self.files[CLAUDE]))

    def test_a_reused_pids_file_or_an_unreadable_start_finds_none(self):
        self.files[CLAUDE] = {"pid": CLAUDE, "procStart": "Tue Nov  3 19:02:02 2026"}
        self.assertEqual(self.mod.session_claude(self.mod.proc_table(), ME), (None, None))
        self.files[CLAUDE] = {"pid": CLAUDE, "procStart": "Tue Nov  3 19:02:03 2026"}
        table = self.mod.proc_table()
        self.fake.unread.add(CLAUDE)
        self.assertEqual(self.mod.session_claude(table, ME), (None, None))

    def test_a_digit_procstart_compares_as_on_linux(self):
        self.files[CLAUDE] = {"pid": CLAUDE, "procStart": str(START)}
        self.assertEqual(self.mod.session_claude(self.mod.proc_table(), ME)[0], CLAUDE)
        self.files[CLAUDE] = {"pid": CLAUDE, "procStart": START + 1}
        self.assertEqual(self.mod.session_claude(self.mod.proc_table(), ME), (None, None))

    def test_session_problem_matches_the_ctime_procstart(self):
        session = {"sessionId": "s1", "pid": CLAUDE, "procStart": "Tue Nov 03 19:02:03 2026",
                   "tmux": "main:@3.%4"}
        self.assertIsNone(self.mod.session_problem(session, "s1", CLAUDE, None, "%4"))
        self.assertIsNone(self.mod.session_problem(session, "s1", CLAUDE, START, "%4"))
        self.assertIn("procStart", self.mod.session_problem(session, "s1", CLAUDE, START + 1,
                                                             "%4"))
        session["procStart"] = "Tue Nov  3 19:02:04 2026"
        self.assertIn("procStart", self.mod.session_problem(session, "s1", CLAUDE, None, "%4"))


class Argv(DarwinCase):
    def test_is_pass_respawn_reads_procargs(self):
        self.assertTrue(self.mod.is_pass_respawn(ME))
        self.assertFalse(self.mod.is_pass_respawn(CLAUDE))
        self.assertFalse(self.mod.is_pass_respawn(99))  # gone: no argv
        self.fake.unread.add(ME)
        self.assertFalse(self.mod.is_pass_respawn(ME))  # can't tell: not signalled

    def test_the_session_claudes_launch_flags_come_from_procargs(self):
        self.assertEqual(self.mod.session_cmdline(CLAUDE),
                         ["/Users/u/.local/bin/claude", "--add-dir", "/x"])
        self.assertIsNone(self.mod.session_cmdline(99))

    def test_launch_flags_it_cant_read_refuse(self):
        self.fake.unread.add(CLAUDE)
        with self.assertRaises(self.mod.Refuse) as cm:
            self.mod.session_cmdline(CLAUDE)
        self.assertEqual(cm.exception.reason, "argv unreadable")


class Toast(DarwinCase):
    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.log = os.path.join(self.dir, "osascript.log")
        self.osascript = os.path.join(self.dir, "osascript")
        with open(self.osascript, "w") as f:
            f.write("#!/bin/sh\n{ printf osascript; for a in \"$@\"; do printf '\\037%s' "
                    f"\"$a\"; done; printf '\\n'; }} >> {self.log}\n")
        os.chmod(self.osascript, 0o755)

    def test_the_message_is_an_argument_never_the_script(self):
        message = 'pass dropped" & (do shell script "touch /tmp/x") & "'
        argv = self.mod.osascript_argv("/usr/bin/osascript", message, chime=True)
        self.assertEqual(argv, ["/usr/bin/osascript", "-e", "on run argv", "-e",
                                'display notification (item 1 of argv) with title "Claude Code"'
                                ' sound name "Glass"', "-e", "end run", message])

    def test_a_leading_dash_gets_a_space_and_a_sound_mute_drops_the_chime(self):
        argv = self.mod.osascript_argv("/usr/bin/osascript", "-e quit", chime=False)
        self.assertEqual(argv[4], 'display notification (item 1 of argv) with title '
                                  '"Claude Code"')
        self.assertEqual(argv[-1], " -e quit")

    def test_toast_command_is_osascript_when_it_is_safe(self):
        with mock.patch.object(self.mod, "OSASCRIPT", self.osascript):
            self.assertEqual(self.mod.toast_command([], ""), [self.osascript])
            self.assertIsNone(self.mod.toast_command([self.dir], ""))  # sandbox-writable
        with mock.patch.object(self.mod, "OSASCRIPT", os.path.join(self.dir, "none")):
            self.assertIsNone(self.mod.toast_command([], ""))

    def sent(self, muted, want):
        plan = types.SimpleNamespace(toast=[self.osascript], mute=None, path="/usr/bin:/bin")
        with mock.patch.object(self.mod, "muted_now", return_value=set(muted)):
            self.mod.toast(plan, "-pass dropped in tab 3")
        for _ in range(60):  # the toast is detached: wait up to 3 s
            if os.path.exists(self.log):
                with open(self.log) as f:
                    lines = f.read().rpartition("\n")[0].splitlines()
                if len(lines) >= want:
                    return [line.split("\x1f") for line in lines]
            time.sleep(0.05)
        return []

    def test_toast_runs_osascript_detached_under_the_mute(self):
        (argv,) = self.sent((), 1)
        self.assertEqual(argv, ["osascript", "-e", "on run argv", "-e",
                                'display notification (item 1 of argv) with title "Claude Code"'
                                ' sound name "Glass"', "-e", "end run", " -pass dropped in tab 3"])
        os.remove(self.log)
        (argv,) = self.sent(("sound",), 1)
        self.assertNotIn("sound name", argv[4])
        os.remove(self.log)
        self.assertEqual(self.sent(("toast",), 1), [])


class ManagedAndPin(unittest.TestCase):
    def test_the_managed_settings_follow_the_platform(self):
        with mock.patch.object(sys, "platform", "darwin"):
            mac = t.load()
        root = "/Library/Application Support/ClaudeCode"
        self.assertTrue(mac.DARWIN)
        self.assertEqual(mac.MANAGED_SETTINGS, os.path.join(root, "managed-settings.json"))
        self.assertEqual(mac.MANAGED_DIR, os.path.join(root, "managed-settings.d"))
        with mock.patch.object(sys, "platform", "linux"):
            linux = t.load()
        self.assertFalse(linux.DARWIN)
        self.assertEqual(linux.MANAGED_SETTINGS, "/etc/claude-code/managed-settings.json")
        self.assertEqual(linux.MANAGED_DIR, "/etc/claude-code/managed-settings.d")

    def test_pin_checks_procmac_on_macos_only(self):
        mod = t.load()
        for darwin, want in ((True, ["pass-respawn", "handoff-check", "lanelib", "procmac"]),
                             (False, ["pass-respawn", "handoff-check", "lanelib"])):
            with self.subTest(darwin=darwin):
                checked = []
                with mock.patch.object(mod, "DARWIN", darwin), \
                        mock.patch.object(mod, "refuse_writable",
                                          lambda name, path, roots, denies:
                                          checked.append((name, path))), \
                        mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
                    mod.pin([])
                self.assertEqual([name for name, _ in checked], want)
                if darwin:
                    self.assertEqual(os.path.realpath(checked[-1][1]),
                                     os.path.realpath(os.path.join(LANES_SCRIPTS, "procmac.py")))

    def test_a_writable_procmac_refuses(self):
        mod = t.load()
        lanes = os.path.realpath(LANES_SCRIPTS)
        with mock.patch.object(mod, "DARWIN", True), \
                mock.patch.object(mod, "INVOKED", "/usr/bin/true"), \
                mock.patch.object(mod, "HANDOFF_CHECK", "/usr/bin/true"), \
                mock.patch.object(mod.lanelib, "__file__", "/usr/bin/true"), \
                mock.patch.object(mod, "deny_roots", return_value=[]), \
                mock.patch.dict(os.environ, {"PATH": "/usr/bin"}):
            with self.assertRaises(mod.Refuse) as cm:
                mod.pin([lanes])
        self.assertIn("procmac", cm.exception.message)


class Linux(unittest.TestCase):
    """With DARWIN off, procmac is never loaded and /proc answers as before."""

    def setUp(self):
        self.mod = t.load()
        for patch in (mock.patch.object(self.mod, "DARWIN", False),
                      mock.patch.object(self.mod, "_procmac",
                                        side_effect=AssertionError("procmac loaded"))):
            patch.start()
            self.addCleanup(patch.stop)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "needs /proc")
    def test_proc_answers_without_procmac(self):
        me = os.getpid()
        self.assertEqual(self.mod.proc_table()[me][1], os.getppid())
        self.assertIsNotNone(self.mod.proc_start(me))
        self.assertIsInstance(self.mod.stopped_jobs(me), list)
        self.assertFalse(self.mod.foreground(me, "/nonexistent/tty"))
        self.assertEqual(self.mod.session_cmdline(me), self.mod.lanelib.proc_cmdline(me))

    def test_a_ctime_procstart_compares_as_a_plain_string(self):
        self.assertFalse(self.mod.ctime_stamp("Tue Nov  3 19:02:03 2026"))
        session = {"sessionId": "s1", "pid": 7, "procStart": "Tue Nov  3 19:02:03 2026",
                   "tmux": "main:@3.%4"}
        with mock.patch.object(self.mod, "proc_start", return_value=START):
            self.assertIn("procStart", self.mod.session_problem(session, "s1", 7, None, "%4"))


class Loader(unittest.TestCase):
    def test_the_real_loader_imports_lanes_procmac(self):
        mod = t.load()
        saved = sys.modules.pop("procmac", None)

        def restore():
            sys.modules.pop("procmac", None)
            if saved is not None:
                sys.modules["procmac"] = saved
        self.addCleanup(restore)
        pm = mod._procmac()
        self.assertIs(mod._procmac(), pm)
        self.assertEqual(os.path.realpath(pm.__file__), os.path.realpath(mod.PROCMAC))
        self.assertTrue(issubclass(pm.Unavailable, OSError))


if __name__ == "__main__":
    unittest.main()
