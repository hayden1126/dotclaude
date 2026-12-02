"""The lane CLI on macOS, driven on any OS: lanelib.DARWIN flipped on and test_lanelib_darwin's
fake procmac installed, so lane's own macOS paths run here. Covered: lanelib.CantTell reaching
lane's top level as a refusal (an exit code and one line, never a traceback or an answer), the
session-file start compares (survey, mid_turn) with a ctime procStart, holder_text's cwd,
remove_worktree through lanelib.O_WALK, signal_proc with no os.pidfd_open, serve refusing with no
os.waitid, and take_lead's one-line warning."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import signal
import subprocess
import unittest
from unittest import mock

import _fixture
import lanelib
from test_lanelib_darwin import CTIME, FakeProcmac, ROOT, SEC, SERVER, START, ZSH

OTHER = 90  # a process in ROOT with no session id in its environment
LATER = "Tue Nov  3 19:02:04 2026"  # a second after CTIME: names another process


def load_lane():
    """The lane CLI as a module of its own (it has no .py suffix)."""
    loader = importlib.machinery.SourceFileLoader("lane_darwin", _fixture.LANE)
    spec = importlib.util.spec_from_loader("lane_darwin", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


LANE = load_lane()


@contextlib.contextmanager
def without(mod, name):
    """mod with no attribute name, as macOS's os has no O_PATH, pidfd_open or (before 3.13)
    waitid. On macOS itself the attribute is already missing, and stays so."""
    if not hasattr(mod, name):
        yield
        return
    saved = getattr(mod, name)
    delattr(mod, name)
    try:
        yield
    finally:
        setattr(mod, name, saved)


def on_mac(test, pm):
    """DARWIN on and pm as procmac for the rest of test; returns the captured stderr."""
    err = io.StringIO()
    for p in (mock.patch.object(lanelib, "DARWIN", True),
              mock.patch.object(lanelib, "_PROCMAC", pm),
              mock.patch("sys.stderr", err)):
        p.start()
        test.addCleanup(p.stop)
    return err


class Mac(unittest.TestCase):
    def setUp(self):
        self.pm = FakeProcmac()
        self.pm.procs[OTHER] = ("node", "S", ZSH, START, ROOT, ["node"], {}, {}, [])
        self.err = on_mac(self, self.pm)


class StartCompares(Mac):
    """A session file's ctime procStart against the live microseconds: start_matches."""

    def proc(self, pid=OTHER):
        return lanelib.Proc(pid, ZSH, START, "S", "node", ROOT, ("node",))

    def file(self, start=CTIME, **more):
        return {"pid": OTHER, "procStart": start, "sessionId": "sid-9", "cwd": ROOT,
                "kind": "interactive", **more}

    def test_survey_takes_the_session_whose_ctime_matches(self):
        hits, refused = LANE.survey("api", ROOT, {OTHER: self.proc()}, files=[self.file()])
        self.assertEqual(hits[OTHER].kind, LANE.SESSION)
        self.assertEqual(hits[OTHER].sid, "sid-9")
        self.assertEqual(refused, {})

    def test_survey_refuses_a_session_file_a_second_off(self):
        hits, refused = LANE.survey("api", ROOT, {OTHER: self.proc()},
                                    files=[self.file(LATER)])
        self.assertEqual(hits, {})
        self.assertIn("a stale session file names its pid", refused[OTHER])

    def test_mid_turn_reads_the_matching_file_s_status(self):
        hit = LANE.Hit(self.proc(), LANE.SESSION, "lane session sid-9", "sid-9")
        with self.assertRaisesRegex(LANE.LaneError, "is busy"):
            LANE.mid_turn("api", {OTHER: hit}, [self.file(status="busy")], "done")
        # A file a second off is another process's: its status says nothing of this one.
        LANE.mid_turn("api", {OTHER: hit}, [self.file(LATER, status="busy")], "done")

    def test_linux_compares_the_digit_procstart_as_before(self):
        with mock.patch.object(lanelib, "DARWIN", False):
            p = lanelib.Proc(OTHER, ZSH, 4242, "S", "node", ROOT, ("node",))
            hits, _ = LANE.survey("api", ROOT, {OTHER: p}, files=[self.file("4242")])
            self.assertEqual(hits[OTHER].kind, LANE.SESSION)
            hits, _ = LANE.survey("api", ROOT, {OTHER: p}, files=[self.file("4243")])
            self.assertEqual(hits, {})


class HolderText(Mac):
    def test_the_cwd_comes_from_procmac(self):
        lanes = [{"id": "api", "path": ROOT}, {"id": "web", "path": "/Users/u/lanes/web"}]
        self.assertEqual(LANE.holder_text({SERVER}, lanes), f"pid {SERVER} (node, lane api)")
        self.assertEqual(LANE.holder_text({999}, lanes), "pid 999 (?)")  # gone: no lane

    def test_an_unreadable_holder_refuses(self):
        # Its name reads, its cwd doesn't: the cwd read is what refuses.
        unread = self.pm.Unavailable(5, f"proc_pidinfo({SERVER}): Input/output error")
        with mock.patch.object(self.pm, "cwd", side_effect=unread), \
                self.assertRaises(lanelib.CantTell):
            LANE.holder_text({SERVER}, [{"id": "api", "path": ROOT}])


class SignalProc(Mac):
    """No pidfd_open: the start is checked through procmac, then a plain kill."""

    def child(self, start=START + 7 * SEC):
        p = subprocess.Popen(["sleep", "30"])
        self.addCleanup(p.wait, 10)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.pm.procs[p.pid] = ("sleep", "S", os.getpid(), start, "/", ["sleep", "30"], {}, {},
                                [])
        return p, lanelib.Proc(p.pid, os.getpid(), START + 7 * SEC, "S", "sleep", "/",
                               ("sleep", "30"))

    def send(self, proc):
        with without(os, "pidfd_open"), mock.patch.object(os, "kill", wraps=os.kill) as kill:
            return LANE.signal_proc(proc, signal.SIGTERM), kill

    def test_a_matching_start_is_killed(self):
        p, proc = self.child()
        sent, kill = self.send(proc)
        self.assertTrue(sent)
        kill.assert_called_once_with(p.pid, signal.SIGTERM)
        self.assertEqual(p.wait(10), -signal.SIGTERM)

    def test_another_start_is_never_killed(self):
        p, proc = self.child(start=START + 8 * SEC)  # the pid reused since the scan
        sent, kill = self.send(proc)
        self.assertFalse(sent)
        kill.assert_not_called()
        self.assertIsNone(p.poll())

    def test_a_start_procmac_can_t_read_is_never_killed(self):
        p, proc = self.child()
        self.pm.unread.add(p.pid)
        sent, kill = self.send(proc)
        self.assertFalse(sent)
        kill.assert_not_called()
        self.assertIsNone(p.poll())
        self.assertIn(f"didn't signal {p.pid} sleep: its start can't be read", self.err.getvalue())


class InRepo(_fixture.LanesRepo):
    """A lanes repo with lane api, then lane run in process with DARWIN on."""

    def setUp(self):
        super().setUp()
        self.lane("new", "api")
        self.path = os.path.realpath(self.lane_path("api"))
        self.pm = FakeProcmac()
        self.err = on_mac(self, self.pm)
        # pids_visible asks procmac.self_check, as on a Mac, not the test hook.
        self.env.pop("_LANE_TEST_SANDBOXED")

    @contextlib.contextmanager
    def at(self, cwd, **env):
        old = os.getcwd()
        os.chdir(cwd)
        try:
            with mock.patch.dict(os.environ, dict(self.env, **env), clear=True):
                yield
        finally:
            os.chdir(old)

    def test_cant_tell_refuses_done_with_nothing_changed(self):
        self.pm.unread.add("pids")
        with self.at(self.main):
            rc = LANE.main(["done", "api", "--abandon"])
        self.assertEqual(rc, 1)
        said = self.err.getvalue()
        self.assertRegex(said, r"^lane: can't read this Mac's processes \(.*Input/output error\)"
                               r", so lane stopped there")
        self.assertEqual(said.count("\n"), 1)
        self.assertNotIn("Traceback", said)
        self.assertTrue(os.path.isdir(self.path))
        self.assertEqual(self.lane_json("api")["state"], "active")

    def test_take_lead_warns_once_on_cant_tell(self):
        self.pm.unread.add("pids")
        had = os.path.exists(self.lead_path)
        with self.at(self.main):
            LANE.take_lead()
        self.assertRegex(self.err.getvalue(),
                         r"^lane: the lead stays where it was: this Mac's processes can't be "
                         r"read \(.*\)\n$")
        self.assertEqual(os.path.exists(self.lead_path), had)

    def test_take_lead_stays_silent_on_other_errors(self):
        with self.at(self.main), mock.patch.object(LANE, "lead_claim",
                                                   side_effect=RuntimeError("x")):
            LANE.take_lead()
        self.assertEqual(self.err.getvalue(), "")

    def test_serve_without_waitid_refuses_before_starting_anything(self):
        with self.at(self.path, _LANE_TEST_SANDBOXED="0"), without(os, "waitid"), \
                mock.patch.object(LANE, "serve_port", side_effect=AssertionError("got a port")):
            rc = LANE.main(["serve", "--", "sleep", "5"])
            self.assertEqual(rc, 1)
            said = self.err.getvalue()
            self.assertIn("lane serve needs os.waitid", said)
            self.assertIn("Homebrew's python 3.13 or newer", said)
            self.assertIn("Nothing was started", said)
            # --stop never waits on a leader, so it doesn't need waitid.
            self.err.truncate(0)
            self.err.seek(0)
            LANE.main(["serve", "--stop", "5191"])
            self.assertNotIn("waitid", self.err.getvalue())

    def serve_cut_off(self, known: bool):
        """Run `lane serve -- sleep 60` with procmac losing its pid list once the server starts.
        known: the fake procmac knows the server (its start reads, so serve's wait is what
        hits CantTell), else serve's record of it does. The leader's pid and exit code."""
        # The fake's own listeners would fill the lane's one port.
        self.pm.procs = {pid: row[:7] + ({},) + row[8:] for pid, row in self.pm.procs.items()}
        started = []
        real = subprocess.Popen

        def popen(argv, *args, **kwargs):
            child = real(argv, *args, **kwargs)
            if argv != ["sleep", "60"]:  # lane's own git calls
                return child
            started.append(child)
            if known:
                self.pm.procs[child.pid] = ("sleep", "S", os.getpid(), START + 9 * SEC,
                                            self.path, ["sleep", "60"], {}, {}, [])
            else:  # a sandbox's small pid space can hand it a pid the fake's table names
                self.pm.procs.pop(child.pid, None)
            self.pm.unread.add("pids")
            return child

        with self.at(self.path, _LANE_TEST_SANDBOXED="0"), \
                mock.patch.object(subprocess, "Popen", popen):
            rc = LANE.main(["serve", "--", "sleep", "60"])
        self.assertEqual(len(started), 1, self.err.getvalue())
        return started[0], rc

    def test_a_serve_whose_processes_can_t_be_read_kills_its_own_group(self):
        # Without the kill, end_serve's scan raises CantTell again and the server runs on,
        # unrecorded or unwaited. Its group is serve's own (the leader is unreaped).
        for known in (False, True):
            with self.subTest(known=known):
                self.pm.unread.discard("pids")
                self.err.truncate(0)
                self.err.seek(0)
                child, rc = self.serve_cut_off(known)
                self.assertEqual(rc, 1)
                said = self.err.getvalue()
                # Says what it killed, and, on the wait's path, why the serve failed.
                self.assertIn(f"the serve's process group {child.pid} was SIGKILLed whole; a "
                              "process that left that group may still run", said)
                self.assertIn("nothing was recorded" if not known else
                              "serve failed (CantTell: ", said)
                self.assertNotIn("Traceback", said)
                self.assertEqual(child.wait(timeout=5), -signal.SIGKILL)

    def real(self, row):
        """A real child (`sleep`, killed at cleanup) that the fake procmac shows as row (its
        pid, ppid and start filled in), and as gone once it has exited: (Popen, start)."""
        p = subprocess.Popen(["sleep", "30"])
        self.addCleanup(p.wait, 10)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        start = START + (20 + len(self.kids)) * SEC
        self.kids[p.pid] = p
        self.pm.procs[p.pid] = row[:2] + (1, start) + row[2:]
        return p, start

    def hidden_serve(self, member_cwd):
        """A serve record for the lane's port whose leader (a token carrier in the lane) and a
        member of its session with a hidden environment (/bin/sh on a Mac) both run. Each read
        of the session goes by the leader's pid. (port, leader, member)."""
        self.kids = {}
        row = self.pm._row
        self.pm._row = lambda pid: (None if pid in self.kids and self.kids[pid].poll() is not None
                                    else row(pid))
        port = self.lane_json("api")["port"]
        token = f"api:{port}:{'cd' * 16}"
        leader, start = self.real(("node", "S", self.path, ["node", "server.js"],
                                   {"LANE_SERVE": token}, {}, []))
        member, _ = self.real(("sh", "S", member_cwd, None, None, {}, []))
        sessions = {leader.pid: leader.pid, member.pid: leader.pid}
        patch = mock.patch.object(LANE, "session_of", lambda pid: sessions.get(pid))
        patch.start()
        self.addCleanup(patch.stop)
        repo = lanelib.Repo(self.main, self.common)
        os.makedirs(repo.served_dir("api"), exist_ok=True)
        with open(repo.served_path("api", port), "w") as f:
            json.dump({"lane": "api", "port": port, "pid": leader.pid, "start": start,
                       "boot": "BOOT-UUID", "token": token, "argv": ["npm", "run", "dev"],
                       "log": "x", "started": "2026-12-01T00:00:00+00:00"}, f)
        return port, leader, member

    def test_stop_names_a_session_member_whose_environment_is_hidden(self):
        # The token proves the leader, which is ended; the member's environment can't be read,
        # so nothing proves it the serve's once serve has returned: named, never signalled.
        port, leader, member = self.hidden_serve(self.path)
        out = io.StringIO()
        with self.at(self.path, _LANE_TEST_SANDBOXED="0", _LANE_TEST_GRACE="1"), \
                mock.patch.object(LANE, "signal_proc", wraps=LANE.signal_proc) as sent, \
                contextlib.redirect_stdout(out):
            rc = LANE.main(["serve", "--stop", str(port)])
        said = self.err.getvalue()
        self.assertEqual(rc, 0, said)
        self.assertIn(f"stopped port {port}", out.getvalue())
        self.assertEqual(leader.wait(10), -signal.SIGTERM)
        self.assertEqual({c.args[0].pid for c in sent.call_args_list}, {leader.pid})
        self.assertIsNone(member.poll())
        self.assertIn(f"port {port}: left running in the serve's session, never signalled, "
                      f"since macOS hides their environment and with it the serve's token: "
                      f"{member.pid} sh (cwd {self.path})", said)
        self.assertIn("End them yourself", said)
        self.assertIsNone(lanelib.load_served(lanelib.Repo(self.main, self.common), "api", port))

    def test_done_names_a_session_member_whose_environment_is_hidden(self):
        # Outside the lane's dir, so the close's own look never sees it: done closes the lane,
        # names the member and signals nothing (the leader in the lane is the SERVED one).
        port, leader, member = self.hidden_serve("/elsewhere")
        self.write(self.record("api"), self.read(self.record("api")).replace(
            "## Next\n", "## Next\n- Nothing left: the lane is done.\n"))
        out = io.StringIO()
        with self.at(self.main, _LANE_TEST_GRACE="1"), contextlib.redirect_stdout(out), \
                mock.patch.object(LANE, "signal_proc", wraps=LANE.signal_proc) as sent:
            rc = LANE.main(["done", "api", "--abandon"])
        said = self.err.getvalue()
        self.assertIn(rc, (0, None), said)
        self.assertIn("lane api closed", out.getvalue())
        self.assertEqual(leader.wait(10), -signal.SIGTERM)
        self.assertNotIn(member.pid, {c.args[0].pid for c in sent.call_args_list})
        self.assertIsNone(member.poll())
        self.assertIn(f"port {port}: left running in the serve's session, never signalled, "
                      f"since macOS hides their environment and with it the serve's token: "
                      f"{member.pid} sh (cwd /elsewhere)", said)

    def test_a_leader_pid_running_as_another_process_names_nothing(self):
        # The serve's session ended before its leader's pid was handed on, so a session of that
        # id now is another's (a new tab's shell, say): nothing in it is the serve's.
        port, leader, member = self.hidden_serve(self.path)
        rec = lanelib.load_served(lanelib.Repo(self.main, self.common), "api", port)
        self.assertEqual([p.pid for p in LANE.hidden_left(rec)], [member.pid])
        self.assertEqual(LANE.hidden_left(dict(rec, start=rec["start"] - SEC)), [])

    def test_stop_that_cant_end_its_serve_names_the_hidden_members_too(self):
        # A hidden shell looping its server starts a new one after each SIGKILL: the refusal
        # names it, as the one likely starting what still runs.
        port, leader, member = self.hidden_serve(self.path)
        with self.at(self.path, _LANE_TEST_SANDBOXED="0", _LANE_TEST_GRACE="1"), \
                mock.patch.object(LANE, "end_serve", return_value=(["999 node"], "")), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = LANE.main(["serve", "--stop", str(port)])
        said = self.err.getvalue()
        self.assertEqual(rc, 1, said)
        self.assertIn(f"port {port}: these still run after SIGKILL: 999 node. The record stays",
                      said)
        self.assertIn(f". Also port {port}: left running in the serve's session, never "
                      f"signalled", said)
        self.assertIn(f"{member.pid} sh (cwd {self.path})", said)
        self.assertIsNone(member.poll())
        self.assertIsNotNone(lanelib.load_served(lanelib.Repo(self.main, self.common), "api",
                                                 port))

    def test_done_that_cant_look_for_hidden_members_still_closes(self):
        # The lane is archived by the time done looks: a CantTell there is a note, not a stop.
        port, leader, member = self.hidden_serve("/elsewhere")
        self.write(self.record("api"), self.read(self.record("api")).replace(
            "## Next\n", "## Next\n- Nothing left: the lane is done.\n"))
        out = io.StringIO()
        with self.at(self.main, _LANE_TEST_GRACE="1"), contextlib.redirect_stdout(out), \
                mock.patch.object(LANE, "hidden_left", side_effect=lanelib.CantTell("pids")):
            rc = LANE.main(["done", "api", "--abandon"])
        said = self.err.getvalue()
        self.assertIn(rc, (0, None), said)
        self.assertIn("lane api closed", out.getvalue())
        self.assertIn(f"port {port}: couldn't look for what its serve left with a hidden "
                      "environment (pids)", said)

    def test_linux_names_nothing(self):
        port, leader, member = self.hidden_serve(self.path)
        rec = lanelib.load_served(lanelib.Repo(self.main, self.common), "api", port)
        self.assertEqual([p.pid for p in LANE.hidden_left(rec)], [member.pid])
        with mock.patch.object(lanelib, "DARWIN", False):
            self.assertEqual(LANE.hidden_left(rec), [])

    def test_remove_worktree_opens_the_admin_dir_with_o_walk(self):
        # macOS's O_WALK is O_SEARCH, which this OS may lack: O_RDONLY stands in for it.
        repo = lanelib.resolve(self.main)
        admin = os.listdir(os.path.join(self.common, "worktrees"))
        self.assertEqual(len(admin), 1)
        opened = []
        real_open = os.open

        def spy(path, flags, *args, **kwargs):
            opened.append((path, flags))
            return real_open(path, flags, *args, **kwargs)

        wt_fd = lanelib.common_fd(repo, "worktrees")
        try:
            with mock.patch.object(lanelib, "O_WALK", os.O_RDONLY), \
                    mock.patch.object(os, "open", spy):
                LANE.remove_worktree(repo, "api", self.path, wt_fd)
        finally:
            os.close(wt_fd)
        self.assertIn((admin[0], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW), opened)
        self.assertFalse(os.path.lexists(self.path))
        self.assertEqual(os.listdir(os.path.join(self.common, "worktrees")), [])


if __name__ == "__main__":
    unittest.main()
