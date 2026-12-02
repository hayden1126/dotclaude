"""delegation-ledger wait: the watch file, each condition and exit code, resume, drop, pruning,
and the watches block in `watch` and `open`."""
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from _paths import REPO, SCRIPTS, load_script

LEDGER = os.path.join(SCRIPTS, "delegation-ledger")
dc = load_script("delegation_common.py")

DEAD = 2 ** 22 + 12345  # beyond pid_max on this box, so never alive
POLL = "0.05"
USAGE, ASIDE, ERROR, AT_MAX = 64, 3, 70, 75
REARM = ("still running: re-arm with delegation-ledger wait --resume {} (run_in_background, "
         "timeout 7200000)\n")
SANDBOXED = "run delegation-ledger wait as a bare command (the sandbox hides other processes)\n"
LAUNCH = re.compile(r"delegation-ledger: watch (w-\S+)\. If this command is stopped, re-arm with "
                    r"delegation-ledger wait --resume \1 \(run_in_background, timeout 7200000\)\n")


def unlaunched(out):
    """The waiter's output without its launch line, which the launch tests check."""
    return LAUNCH.sub("", out, count=1)
# A stand-in for codex-delegate beside a copy of the ledger: `finalize` appends its argv (one
# line per run), takes STUB_SLEEP seconds, and, like the real one, appends the run's stop row
# with its exit code, then exits with that code.
FINALIZE_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$STUB_ARGV"
[ -n "$STUB_PIDFILE" ] && echo $$ > "$STUB_PIDFILE"
[ -n "$STUB_SLEEP" ] && sleep "$STUB_SLEEP"
if [ -n "$STUB_RELEASE" ]; then
  while [ ! -e "$STUB_RELEASE" ]; do sleep 0.02; done
fi
echo "stub finalized $2"
if [ -z "$STUB_NO_ROW" ]; then
  printf '{"runner": "codex", "id": "%s", "run_id": "%s", "event": "stop", "exit": %s}\\n' \\
    "$2" "$2" "${STUB_EXIT:-0}" >> "$XDG_STATE_HOME/dotclaude/delegations.jsonl"
fi
exit "${STUB_EXIT:-0}"
"""


class WaitEnv(unittest.TestCase):
    """A temp HOME and state dir with a live session s1 (this process's pid), as test_ledger's
    LiveSession sets them up, plus helpers to start a job, run the waiter and read watches."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state")
        # This test process stands in for the Claude process: it is every waiter's parent, so
        # CLAUDE_PID names an ancestor, and with no sessions file named by its pid the walk
        # finds nothing, so CLAUDE_CODE_SESSION_ID is the session. (The lead's inherited
        # CLAUDE_PID is invisible inside the sandbox, which would make every wait refuse.)
        self.env = dict(os.environ, HOME=self.tmp.name, XDG_STATE_HOME=self.state,
                        CLAUDE_CODE_SESSION_ID="s1", CLAUDE_PID=str(os.getpid()))
        self.env.pop("SANDBOX_RUNTIME", None)  # set inside the sandbox; the Sandbox test sets it
        self.env.pop("DELEGATION_LEDGER", None)
        self.env.pop("CLAUDE_CONFIG_DIR", None)  # the sessions dir lives in the fake home
        sessions = os.path.join(self.tmp.name, ".claude", "sessions")
        os.makedirs(sessions)
        with open(os.path.join(sessions, "1.json"), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": "s1"}, f)
        self.watches = os.path.join(self.state, "dotclaude", "watches")
        self.script = LEDGER

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def job(self):
        """A real child process standing in for the long job; cleanup kills and reaps it."""
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p

    def end(self, job):
        job.kill()
        job.wait()  # reaped, so its /proc entry is gone

    def argv(self, *argv, poll=True):
        return ["python3", self.script, "wait", *argv] + (["--poll", POLL] if poll else [])

    def start(self, *argv, **env):
        p = subprocess.Popen(self.argv(*argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, env=dict(self.env, **env))
        self.addCleanup(self.reap, p)
        return p

    def reap(self, p):
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdout.close()
        p.stderr.close()

    def run_(self, *argv, poll=True, **env):
        p = subprocess.run(self.argv(*argv, poll=poll), capture_output=True, text=True,
                           env=dict(self.env, **env), timeout=30)
        p.stdout = unlaunched(p.stdout)
        return p

    def cli(self, *argv):
        p = subprocess.run(["python3", self.script, *argv], capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def finish(self, p, code):
        out, err = p.communicate(timeout=30)
        self.assertEqual(p.returncode, code, (out, err))
        return unlaunched(out), err

    def all_watches(self):
        out = []
        for path in sorted(glob.glob(os.path.join(self.watches, "*.json"))):
            with open(path) as f:
                out.append(json.load(f))
        return out

    def only(self):
        ws = self.all_watches()
        self.assertEqual(len(ws), 1, ws)
        return ws[0]

    def until(self, pred, timeout=10):
        """Poll until pred() is truthy and return it; fail at the timeout."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                got = pred()
            except (OSError, ValueError, IndexError):
                got = None
            if got:
                return got
            time.sleep(0.02)
        self.fail("condition never held")

    def waiting(self, p):
        """The watch once p is its waiter, failing at once if p has exited."""
        def mine():
            if p.poll() is not None:
                self.fail(f"the waiter exited {p.returncode}: {p.communicate()}")
            return [w for w in self.all_watches() if w["waiter_pid"] == p.pid]
        return self.until(mine)[0]

    def suspend(self, p):
        """SIGSTOP a waiter, as a suspended VM would, until its heartbeat reads as stale."""
        p.send_signal(signal.SIGSTOP)
        self.addCleanup(lambda: p.poll() is None and p.send_signal(signal.SIGCONT))
        self.until(lambda: not dc.waiter_alive(
            [w for w in self.all_watches() if w["waiter_pid"] == p.pid][0]), timeout=10)

    def update(self, wid, **fields):
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state}):
            return dc.update_watch(wid, lambda w: w.update(fields))

    def lapsed(self, job):
        """An open watch on a live job whose waiter stopped at --max."""
        p = self.run_("--pid", str(job.pid), "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        return self.only()["id"]


class Conditions(WaitEnv):
    def test_pid_records_the_watch_waits_and_exits_0(self):
        job = self.job()
        p = self.start("--pid", str(job.pid), "--desc", "the long build")
        w = self.waiting(p)
        self.assertEqual(set(w), {"id", "session_id", "description", "condition", "created",
                                  "waiter_pid", "waiter_start", "waiter_heartbeat", "poll_s",
                                  "state", "blocked_at", "claude_pid", "claude_start"})
        self.assertEqual((w["claude_pid"], w["claude_start"]),
                         (os.getpid(), dc.proc_start(os.getpid())))
        self.assertRegex(w["id"], r"^w-\d{8}T\d{6}-[0-9a-f]{6}$")
        self.assertEqual((w["session_id"], w["description"], w["state"], w["blocked_at"]),
                         ("s1", "the long build", "open", None))
        self.assertEqual(w["condition"], {"pids": [{"pid": job.pid, "comm": "sleep",
                                                    "start": dc.proc_start(job.pid)}]})
        self.assertEqual((w["waiter_start"], w["poll_s"]), (dc.proc_start(p.pid), 0.05))
        dc.parse_iso(w["created"])
        dc.parse_iso(w["waiter_heartbeat"])
        self.end(job)
        out, _ = self.finish(p, 0)
        self.assertEqual(out, f"watch {w['id']} done: pid {job.pid} (sleep) exits\n")
        w = self.only()
        self.assertEqual(w["state"], "done")
        dc.parse_iso(w["ended"])

    def test_several_pids_wait_for_all_of_them(self):
        a, b = self.job(), self.job()
        p = self.start("--pid", str(a.pid), "--pid", str(b.pid))
        self.waiting(p)
        self.end(a)
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        self.end(b)
        out, _ = self.finish(p, 0)
        self.assertIn(f"pids {a.pid} (sleep), {b.pid} (sleep) exit", out)

    def test_a_zombie_job_counts_as_exited(self):
        job = self.job()
        p = self.start("--pid", str(job.pid))
        self.waiting(p)
        job.kill()  # not reaped: its /proc entry stays, in state Z
        self.finish(p, 0)

    def test_file_is_done_when_it_exists(self):
        target = self.path("out.json")
        p = self.start("--file", target)
        self.assertEqual(self.waiting(p)["condition"], {"file": target})
        open(target, "w").close()
        self.finish(p, 0)
        self.assertEqual(self.only()["state"], "done")

    def test_a_met_condition_exits_at_once(self):
        target = self.path("out.json")
        open(target, "w").close()
        p = self.run_("--file", target, "--max", "1")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.only()["state"], "done")

    def test_log_done_line(self):
        log = self.path("job.log")
        open(log, "w").close()
        p = self.start("--log", log, "--done", r"^BUILD OK$", "--fail", "Traceback")
        w = self.waiting(p)
        self.assertEqual(w["condition"], {"log": log, "done": r"^BUILD OK$",
                                          "fail": "Traceback"})
        with open(log, "a") as f:
            f.write("compiling\nBUILD OK, says the banner\n")
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        with open(log, "a") as f:
            f.write("BUILD OK\n")
        self.finish(p, 0)

    def test_a_last_line_without_a_newline_matches_once_the_log_settles(self):
        log = self.path("job.log")
        p = self.start("--log", log, "--done", "DONE")  # no log yet: still waiting
        self.waiting(p)
        with open(log, "w") as f:
            f.write("step 1\nDONE")
        self.finish(p, 0)

    def test_a_partial_line_is_matched_only_once_the_job_is_gone(self):
        job = self.job()
        log = self.path("job.log")
        with open(log, "w") as f:
            f.write("FAIL")  # the start of "FAILSAFE engaged", still being written
        p = self.start("--pid", str(job.pid), "--log", log, "--done", "^OK$", "--fail",
                       "^FAIL$")
        self.waiting(p)
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        with open(log, "a") as f:
            f.write("SAFE engaged\nOK")
        self.end(job)
        self.finish(p, 0)

    def test_log_fail_line_exits_1(self):
        log = self.path("job.log")
        p = self.start("--log", log, "--done", "DONE", "--fail", "Traceback")
        w = self.waiting(p)
        with open(log, "w") as f:
            f.write("Traceback (most recent call last):\n")
        out, _ = self.finish(p, 1)
        self.assertEqual(out, f"watch {w['id']} failed: {log} has a line matching /Traceback/\n")
        self.assertEqual(self.only()["state"], "failed")

    def test_a_truncated_log_is_read_again_from_the_start(self):
        log = self.path("job.log")
        with open(log, "w") as f:
            f.write("a long first run of the job\n" * 20)
        p = self.start("--log", log, "--done", "DONE")
        self.waiting(p)
        time.sleep(0.2)  # the waiter has read past the old content
        with open(log, "w") as f:
            f.write("DONE\n")
        self.finish(p, 0)

    def test_a_stale_log_exits_2(self):
        log = self.path("job.log")
        open(log, "w").close()
        p = self.run_("--log", log, "--done", "DONE", "--stale", "0.005", "--max", "1")
        self.assertEqual(p.returncode, 2, p.stderr)
        w = self.only()
        self.assertEqual(p.stdout, f"watch {w['id']} stale: {log} unchanged for 0.005 min\n")
        self.assertEqual(w["state"], "stale")

    def test_the_job_ending_without_its_file_fails(self):
        job = self.job()
        p = self.start("--pid", str(job.pid), "--file", self.path("never"))
        w = self.waiting(p)
        self.end(job)
        out, _ = self.finish(p, 1)
        self.assertEqual(out, f"watch {w['id']} failed: pid {job.pid} (sleep) exited, but \""
                              f"{self.path('never')} exists\" is unmet\n")

    def test_a_pid_not_running_at_the_start_is_refused(self):
        p = self.run_("--pid", str(DEAD))
        self.assertEqual((p.returncode, p.stdout), (USAGE, ""))
        self.assertEqual(p.stderr, f"wait: pid {DEAD} isn't running here; a pid echoed from a "
                                   "sandboxed command comes from another PID namespace\n")
        self.assertFalse(os.path.exists(self.state))

    def test_pid_1_is_refused(self):
        p = self.run_("--pid", "1")
        self.assertEqual((p.returncode, p.stderr),
                         (USAGE, "wait: pid 1 is the init process; a pid echoed from a sandboxed "
                                 "command comes from another PID namespace\n"))
        self.assertFalse(os.path.exists(self.state))


class Unwatchable(unittest.TestCase):
    """dc.unwatchable: a sandboxed command's pids start at 1, so one echoed from it can name,
    out here, a process that never ends."""

    def setUp(self):
        self.child = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (self.child.kill(), self.child.wait()))
        # Popen can return once exec has replaced the child's memory but before the kernel
        # renames it, so its name can still read "python3" for a moment.
        end = time.monotonic() + 2
        while dc.proc_comm(self.child.pid) != "sleep" and time.monotonic() < end:
            time.sleep(0.01)

    def test_a_child_of_this_process_is_watchable_and_named(self):
        self.assertIsNone(dc.unwatchable(self.child.pid))
        self.assertEqual(dc.proc_comm(self.child.pid), "sleep")

    def test_a_gone_pid_pid_1_a_kernel_thread_and_another_users_pid_are_refused(self):
        self.assertEqual(dc.unwatchable(DEAD), "isn't running here")
        self.assertEqual(dc.unwatchable(1), "is the init process")
        with self.subTest("a kernel thread and another user's pid"):
            if dc.DARWIN:
                self.skipTest("Linux's /proc reads: macOS user pids hold no kernel threads, and "
                              "libproc reads another user's pid as gone")
            kthread = ["S"] + ["0"] * 5 + [str(dc.PF_KTHREAD)] + ["0"] * 13
            with mock.patch.object(dc, "_stat_fields", return_value=kthread):
                self.assertEqual(dc.unwatchable(self.child.pid), "is a kernel thread")
            with mock.patch.object(dc.os, "getuid", return_value=os.getuid() + 1):
                self.assertEqual(dc.unwatchable(self.child.pid), "belongs to another user")


class ScanLog(unittest.TestCase):
    """scan_log: a partial last line counts as finished only once the log has been quiet for a
    poll (its mtime), or its pids are gone; a replaced file is read from its start."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "job.log")
        with open(self.log, "w") as f:
            f.write("seen\nOK")
        self.now = time.time()  # wall clock

    def age(self, s, path=None):
        os.utime(path or self.log, (self.now - s, self.now - s))

    def scan(self, cur, **kw):
        return dc.scan_log(self.log, "^OK$", None, cur, quiet_s=15, now=self.now, **kw)

    def test_a_partial_line_matches_once_quiet_for_a_poll_or_its_pids_are_gone(self):
        self.age(1)  # just written: it may still be being written
        cur = dc.log_cursor()
        for _ in range(2):  # a size that held between scans isn't quiet: output can buffer
            self.assertIsNone(self.scan(cur))
        self.age(15)
        self.assertEqual(self.scan(cur), "done")
        cur = dc.log_cursor()
        for _ in range(2):  # the pids still run: a partial line may not be finished
            self.assertIsNone(self.scan(cur, pids_gone=False))
        self.assertEqual(self.scan(cur, pids_gone=True), "done")
        with open(self.log, "a") as f:
            f.write("AY")
        self.age(60)
        self.assertIsNone(self.scan(dc.log_cursor()))  # the finished line is OKAY

    def test_a_log_replaced_by_another_file_is_read_from_its_start(self):
        with open(self.log, "w") as f:
            f.write("old run\n")
        cur = dc.log_cursor()
        self.assertIsNone(self.scan(cur))
        new = os.path.join(self.tmp.name, "new.log")
        with open(new, "w") as f:
            f.write("OK\nand the new run goes on past the old offset\n")
        os.replace(new, self.log)  # `> log` from a new process, or a rotation
        self.assertEqual(self.scan(cur), "done")
        link = os.path.join(self.tmp.name, "current.log")
        os.symlink(self.log, link)
        cur = dc.log_cursor()
        self.assertEqual(dc.scan_log(link, "^OK$", None, cur), "done")
        other = os.path.join(self.tmp.name, "other.log")
        with open(other, "w") as f:
            f.write("a longer first line, then the done line\nOK\n")
        os.remove(link)
        os.symlink(other, link)  # re-pointed
        cur["done"] = False
        self.assertEqual(dc.scan_log(link, "^OK$", None, cur), "done")

    def test_a_log_is_read_in_chunks_with_a_beat_between_and_a_line_across_two_matches(self):
        with open(self.log, "w") as f:
            f.write("x" * 30 + "\nBUILD OK\n" + "y" * 30 + "\n")
        beats = []
        with mock.patch.object(dc, "SCAN_CHUNK", 16):  # "BUILD OK" straddles a boundary
            cur = dc.log_cursor()
            self.assertEqual(dc.scan_log(self.log, "^BUILD OK$", None, cur,
                                         between=lambda: beats.append(1)), "done")
        self.assertEqual(len(beats), 5)  # one after each of the 5 chunks
        self.assertEqual(cur["offset"], os.path.getsize(self.log))

    def test_a_rotation_after_the_done_line_keeps_it_seen(self):
        # Seen while the pid ran; renamed away, a new log started; the pid then exits.
        with open(self.log, "w") as f:
            f.write("OK\n")
        cur = dc.log_cursor()
        self.assertEqual(self.scan(cur, pids_gone=False), "done")
        os.rename(self.log, self.log + ".1")
        with open(self.log, "w") as f:
            f.write("new run\n")
        self.assertEqual(self.scan(cur, pids_gone=True), "done")

    def test_a_rotation_to_a_shorter_file_keeps_the_done_line_seen(self):
        # The inode is checked before the size: a new file shorter than the old offset is
        # another file, not the old one rewritten. The same file rewritten shorter forgets.
        with open(self.log, "w") as f:
            f.write("x" * 99 + "\nOK\n")
        cur = dc.log_cursor()
        self.assertEqual(self.scan(cur, pids_gone=False), "done")
        new = os.path.join(self.tmp.name, "new.log")
        with open(new, "w") as f:
            f.write("x\n")
        os.replace(new, self.log)
        self.assertEqual(self.scan(cur, pids_gone=True), "done")
        self.assertEqual(cur["offset"], 2)
        with open(self.log, "w") as f:  # truncated in place: the same inode
            f.write("x" * 99 + "\nOK\n")
        cur = dc.log_cursor()
        self.assertEqual(self.scan(cur), "done")
        with open(self.log, "w") as f:
            f.write("x\n")
        self.assertIsNone(self.scan(cur))
        self.assertEqual(cur["offset"], 2)

    def test_a_run_with_no_newline_past_max_line_is_matched_then_dropped(self):
        # A progress bar's carriage returns: 3 MB with no newline isn't held, or copied, whole.
        size = 3 * 1024 * 1024
        with open(self.log, "w") as f:
            f.write("OK" + "\r" * (size - 2))
        cur = dc.log_cursor()
        self.assertEqual(dc.scan_log(self.log, "OK", None, cur, settle=False), "done")
        self.assertEqual((cur["offset"], cur["partial"]), (size, ""))
        with open(self.log, "a") as f:
            f.write("still going")
        self.assertEqual(dc.scan_log(self.log, "OK", None, cur, settle=False), "done")
        self.assertEqual((cur["offset"], cur["partial"]), (size, "still going"))
        with mock.patch.object(dc, "SCAN_CHUNK", 64 * 1024):  # each chunk adds to the run
            cur = dc.log_cursor()
            self.assertIsNone(dc.scan_log(self.log, "^never", None, cur, settle=False))
        self.assertLessEqual(len(cur["partial"]), dc.MAX_LINE)
        self.assertGreater(cur["offset"], size - dc.MAX_LINE)
        self.assertEqual(cur["offset"] + len(cur["partial"]), size + len("still going"))

    def test_a_run_cut_at_max_line_splits_at_carriage_returns_as_a_line_does(self):
        # A progress bar redrawn past 1 MB, its last redraw OK, then the newline flushed.
        run = "building 50%\r" * (dc.MAX_LINE // 12) + "\rOK"
        with open(self.log, "w") as f:
            f.write(run)
        cur = dc.log_cursor()
        self.assertEqual(self.scan(cur, settle=False), "done")  # matched at the cut
        with open(self.log, "a") as f:
            f.write("\n")
        self.assertEqual(self.scan(cur, settle=False), "done")
        self.assertEqual(cur["offset"], len(run) + 1)

    def test_a_settled_last_line_splits_at_carriage_returns_as_a_line_does(self):
        with open(self.log, "w") as f:
            f.write("seen\nbuilding 50%\rOK")
        self.age(60)
        self.assertEqual(self.scan(dc.log_cursor()), "done")

    def test_a_log_gone_after_its_done_line_keeps_it_seen(self):
        # Deleted at the job's exit: the done line seen while it ran still counts, so the
        # verdict is done, not "the pid exited, but the done line is unmet".
        job = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (job.kill(), job.wait()))
        w = {"condition": {"pids": [{"pid": job.pid, "start": dc.proc_start(job.pid),
                                     "comm": "sleep"}], "log": self.log, "done": "^OK$"},
             "poll_s": 15}
        with open(self.log, "w") as f:
            f.write("OK\n")
        cur = dc.log_cursor()
        self.assertIsNone(dc.watch_verdict(w, cur)[0])  # the pid still runs
        os.remove(self.log)
        job.kill()
        job.wait()
        self.assertEqual(dc.watch_verdict(w, cur)[0], "done")
        self.assertIsNone(self.scan(dc.log_cursor()))  # a fresh cursor has seen nothing
        failed = dict(dc.log_cursor(), failed=True)
        self.assertEqual(self.scan(failed), "failed")

    def test_a_log_gone_with_its_pids_settles_the_last_line_it_held(self):
        # The job writes its last line with no newline, deletes its log and exits: that line
        # counts, as it would have once the log was quiet.
        for text, verdict in (("OK", "done"), ("FAILED", "failed")):
            with self.subTest(text=text):
                job = subprocess.Popen(["sleep", "60"])
                self.addCleanup(lambda job=job: (job.kill(), job.wait()))
                w = {"condition": {"pids": [{"pid": job.pid, "start": dc.proc_start(job.pid),
                                             "comm": "sleep"}],
                                   "log": self.log, "done": "^OK$", "fail": "^FAILED$"},
                     "poll_s": 15}
                with open(self.log, "w") as f:
                    f.write(text)
                cur = dc.log_cursor()
                self.assertIsNone(dc.watch_verdict(w, cur)[0])  # the pid runs: not settled
                self.assertEqual(cur["partial"], text)
                os.remove(self.log)
                job.kill()
                job.wait()
                self.assertEqual(dc.watch_verdict(w, cur)[0], verdict)

    def test_each_pattern_is_compiled_once_a_scan(self):
        with open(self.log, "w") as f:
            f.write("line\n" * 500)
        with mock.patch.object(dc.re, "compile", wraps=dc.re.compile) as compiled:
            dc.scan_log(self.log, "^OK$", "^ERROR", dc.log_cursor())
        self.assertEqual(compiled.call_count, 2)

    def test_an_old_unterminated_done_line_is_done_not_stale(self):
        self.age(7200)
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now - 7200))
        w = {"condition": {"log": self.log, "done": "^OK$", "stale_min": 1}, "created": old,
             "poll_s": 15}
        self.assertEqual(dc.watch_verdict(w, now=self.now)[0], "done")


class Detached(WaitEnv):
    """`wait --resume <id> --detached <session> [--claude <pid>:<procStart>]`: the waiter
    watch-guard starts when it acknowledges a lapse (spawn_waiter). Its own output goes to
    /dev/null, so it logs a refusal."""

    def acked(self, **fields):
        """An acknowledged lapse in session s1, its waiter dead."""
        self.update("w-1", **dict({
            "id": "w-1", "session_id": "s1", "state": "acknowledged", "description": "the build",
            "condition": {"file": self.path("never")}, "created": dc.now_iso(),
            "waiter_pid": DEAD, "waiter_start": None, "waiter_heartbeat": dc.now_iso(),
            "poll_s": 15, "blocked_at": dc.now_iso()}, **fields))

    def detached(self, *extra):
        me = f"{os.getpid()}:{dc.proc_start(os.getpid())}"
        return self.run_("--resume", "w-1", "--detached", "s1", "--claude", me, *extra)

    def err_log(self):
        try:
            with open(os.path.join(self.state, "dotclaude", "delegation-ledger.err")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def test_it_takes_the_lapse_as_the_guards_and_records_its_end_unreported(self):
        self.acked()
        open(self.path("never"), "w").close()
        p = self.detached()
        self.assertEqual(p.returncode, 0, p.stderr)
        w = self.only()
        self.assertEqual((w["state"], w["reported"], w["waiter_detached"], w["session_id"],
                          w["claude_pid"], w["end_why"]),
                         ("done", False, True, "s1", os.getpid(), f"{self.path('never')} exists"))
        self.assertTrue(dc.ended_unheard(w))  # for the guard, or the nudge, to say

    def test_it_refuses_a_watch_that_isnt_an_acknowledged_lapse_left_to_it(self):
        live = {"waiter_pid": os.getpid(), "waiter_start": dc.proc_start(os.getpid())}
        for fields in ({"state": "open"}, {"session_id": "s2"}, live):
            with self.subTest(fields=fields):
                self.acked(**fields)
                p = self.detached()
                self.assertEqual(p.returncode, USAGE, p.stderr)
                self.assertIn("no longer an acknowledged lapse", self.err_log())
                self.assertNotIn("waiter_detached", self.only())

    def test_it_refuses_a_claude_process_that_isnt_running_or_a_bad_session(self):
        self.acked()
        p = self.run_("--resume", "w-1", "--detached", "s1", "--claude", f"{DEAD}:1")
        self.assertEqual(p.returncode, USAGE)
        p = self.run_("--resume", "w-1", "--detached", "s1; rm -rf x")
        self.assertEqual(p.returncode, USAGE)
        self.assertIn(f"--claude '{DEAD}:1' names no running Claude Code process",
                      self.err_log())
        self.assertIn("is not a session id", self.err_log())
        self.assertEqual(self.only()["waiter_pid"], DEAD)

    def test_an_error_is_recorded_in_the_watch_for_the_guard_to_say(self):
        # A codex run gone from the ledger: nothing can be decided, and nobody reads its output.
        self.acked(condition={"codex": "r-gone"})
        p = self.detached()
        self.assertEqual(p.returncode, ERROR, p.stderr)
        w = self.only()
        self.assertTrue(w.get("waiter_detached") and w.get("detached_at"))
        self.assertIn("r-gone", w["end_error"])

    def test_a_failure_reopens_a_watch_a_guard_blocked_since_the_last_beat(self):
        # The guard saw a stale heartbeat and blocked on the lapse; the waiter then fails. Its
        # error must come as a first block, so the failure reopens the watch.
        self.acked()
        me = (os.getpid(), dc.proc_start(os.getpid()))
        waiter = dc.Waiter("w-1", 15, (me, "s1"), detached=True)
        with mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.state}):
            waiter.take(None)
            self.update("w-1", state="acknowledged", blocked_at=dc.now_iso(), blocked_stop="ab")
            waiter.fail("OSError: boom")
        w = self.only()
        self.assertEqual((w["state"], w["blocked_at"], w["end_error"]),
                         ("open", None, "OSError: boom"))
        self.assertNotIn("blocked_stop", w)

    def test_a_take_clears_an_earlier_detached_waiters_error(self):
        self.acked(waiter_detached=True, end_error="boom", detached_at=dc.now_iso())
        p = self.run_("--resume", "w-1", "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertFalse({"end_error", "waiter_detached", "detached_at"} & set(self.only()))

    def test_a_resume_takes_over_a_live_detached_waiter(self):
        # The lead re-arming wants the end itself, so the guard's waiter isn't a refusal.
        self.acked(waiter_pid=os.getpid(), waiter_start=dc.proc_start(os.getpid()),
                   waiter_detached=True, state="open")
        p = self.run_("--resume", "w-1", "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertNotIn("waiter_detached", self.only())


class Exits(WaitEnv):
    def test_max_prints_only_the_rearm_line_and_leaves_the_watch_open(self):
        job = self.job()
        p = self.run_("--pid", str(job.pid), "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        w = self.only()
        self.assertEqual((p.stdout, p.stderr), (REARM.format(w["id"]), ""))
        self.assertEqual(w["state"], "open")
        self.assertNotIn("ended", w)

    def test_the_heartbeat_moves_on_every_poll(self):
        p = self.start("--pid", str(self.job().pid))
        first = self.waiting(p)["waiter_heartbeat"]
        self.until(lambda: self.all_watches()[0]["waiter_heartbeat"] > first, timeout=5)

    def test_resume_moves_the_watch_to_the_resuming_session(self):
        # A watch a crashed session left must be guarded in the session that re-arms it.
        job = self.job()
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_CODE_SESSION_ID="s-old")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertEqual(self.only()["session_id"], "s-old")
        p = self.run_("--resume", self.only()["id"], "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertEqual(self.only()["session_id"], "s1")

    def test_resume_takes_over_and_clears_blocked_at(self):
        job = self.job()
        wid = self.lapsed(job)
        before = self.update(wid, blocked_at=dc.now_iso(), blocked_stop="0123456789abcdef",
                             blocked_size=10)
        p = self.start("--resume", wid)
        w = self.waiting(p)
        self.assertEqual((w["state"], w["blocked_at"]), ("open", None))
        self.assertFalse({"blocked_stop", "blocked_size"} & set(w))
        self.assertEqual(w["waiter_start"], dc.proc_start(p.pid))
        for k in ("id", "session_id", "description", "condition", "created"):
            self.assertEqual(w[k], before[k], k)
        self.end(job)
        self.finish(p, 0)
        self.assertEqual(self.only()["state"], "done")

    def test_resume_at_max_again_prints_the_same_rearm_line(self):
        job = self.job()
        wid = self.lapsed(job)
        p = self.run_("--resume", wid, "--max", "0.002")
        self.assertEqual((p.returncode, p.stdout), (AT_MAX, REARM.format(wid)))

    def test_resume_reopens_an_acknowledged_watch(self):
        job = self.job()
        wid = self.lapsed(job)
        self.update(wid, state="acknowledged", blocked_at=dc.now_iso())
        p = self.start("--resume", wid)
        self.assertEqual(self.waiting(p)["state"], "open")

    def test_resume_refuses_an_ended_watch(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target).returncode, 0)
        wid = self.only()["id"]
        p = self.run_("--resume", wid)
        self.assertEqual((p.returncode, p.stderr),
                         (USAGE, f"wait: watch {wid} is done; start a new wait\n"))

    def test_a_live_waiter_reopens_a_lapse_it_outlived(self):
        # The guard may call a waiter lapsed while its heartbeat is late (a suspended VM). A
        # waiter that polls again is live, so the lapse is over.
        p = self.start("--pid", str(self.job().pid))
        wid = self.waiting(p)["id"]
        self.update(wid, state="acknowledged", blocked_at=dc.now_iso(),
                    blocked_stop="0123456789abcdef", blocked_size=10)
        self.until(lambda: [(w["state"], w["blocked_at"], w.get("blocked_stop"),
                             w.get("blocked_size")) for w in self.all_watches()]
                   == [("open", None, None, None)])

    def test_resume_is_refused_while_the_waiter_is_alive(self):
        first = self.start("--pid", str(self.job().pid))
        wid = self.waiting(first)["id"]
        p = self.run_("--resume", wid)
        self.assertEqual((p.returncode, p.stderr),
                         (USAGE, f"wait: watch {wid} already has a live waiter (pid "
                                 f"{first.pid}); it will notify its session\n"))
        self.assertIsNone(first.poll())

    def test_resume_takes_a_live_waiter_over_once_its_session_is_gone(self):
        # A bare waiter can outlive a SIGKILLed Claude Code; its exit would reach nobody. With
        # no Claude process recorded (a watch from before claude_pid), the session decides.
        first = self.start("--pid", str(self.job().pid), CLAUDE_CODE_SESSION_ID="s-dead")
        wid = self.waiting(first)["id"]
        self.update(wid, claude_pid=None, claude_start=None)
        p = self.start("--resume", wid)
        self.assertEqual(self.waiting(p)["session_id"], "s1")
        out, _ = self.finish(first, 3)
        self.assertIn(f"watch {wid} was taken over by pid {p.pid}", out)

    def test_resume_takes_a_live_waiter_over_once_its_claude_process_ended(self):
        # A crash, then claude --continue: the session id runs on, but the waiter's exit goes
        # to the Claude process that ended.
        first = self.start("--pid", str(self.job().pid))
        wid = self.waiting(first)["id"]
        self.update(wid, claude_pid=DEAD, claude_start=None)
        p = self.start("--resume", wid)
        w = self.waiting(p)
        self.assertEqual(w["claude_pid"], os.getpid())  # the resuming waiter's process
        out, _ = self.finish(first, 3)
        self.assertIn(f"watch {wid} was taken over by pid {p.pid}", out)

    def test_resume_takes_over_an_unknown_sessions_waiter_once_its_process_ended(self):
        # The process decides, even with no session: its exit reaches nobody now.
        first = self.start("--pid", str(self.job().pid), CLAUDE_CODE_SESSION_ID="")
        wid = self.waiting(first)["id"]
        self.update(wid, claude_pid=DEAD, claude_start=None)
        p = self.start("--resume", wid)
        self.assertEqual(self.waiting(p)["session_id"], "s1")  # the resuming caller's
        out, _ = self.finish(first, 3)
        self.assertIn(f"watch {wid} was taken over by pid {p.pid}", out)

    def test_a_resume_clears_the_guards_block_record_and_its_end_block(self):
        # take() goes through dc.unblock, so a later lapse or codex end blocks again.
        wid = self.lapsed(self.job())
        self.update(wid, state="acknowledged", blocked_at=dc.now_iso(), blocked_stop="0123",
                    blocked_size=1, end_blocked_at=dc.now_iso())
        self.assertEqual(self.run_("--resume", wid, "--max", "0.002").returncode, AT_MAX)
        w = self.only()
        self.assertEqual((w["state"], w["blocked_at"]), ("open", None))
        for key in ("blocked_stop", "blocked_size", "end_blocked_at"):
            self.assertNotIn(key, w)

    def test_resume_takes_over_a_waiter_the_guard_marked_unheard(self):
        first = self.start("--pid", str(self.job().pid))
        wid = self.waiting(first)["id"]
        self.update(wid, waiter_unheard=True)
        p = self.start("--resume", wid)
        self.assertNotIn("waiter_unheard", self.waiting(p))
        self.finish(first, 3)

    def test_an_end_its_claude_process_hears_is_recorded_reported(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target, CLAUDE_PID=str(os.getpid())).returncode, 0)
        self.assertIs(self.only()["reported"], True)

    def test_an_end_outside_claude_code_isnt_recorded_reported(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target, CLAUDE_PID="").returncode, 0)
        self.assertIs(self.only()["reported"], False)
        self.assertNotIn("claude_pid", self.only())

    def test_a_watch_records_its_claude_process(self):
        # So that process's guard adopts it after a /clear, under a new session id.
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target, CLAUDE_PID=str(os.getpid())).returncode, 0)
        w = self.only()
        self.assertEqual((w["claude_pid"], w["claude_start"]),
                         (os.getpid(), dc.proc_start(os.getpid())))

    def test_a_waiter_prints_its_launch_line_first(self):
        target = self.path("out")
        open(target, "w").close()
        p = subprocess.run(self.argv("--file", target), capture_output=True, text=True,
                           env=self.env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        first = p.stdout.splitlines(keepends=True)[0]
        self.assertEqual(LAUNCH.fullmatch(first).group(1), self.only()["id"])

    def test_a_rerun_of_the_same_wait_takes_its_watch_over(self):
        # After a kill at the time limit, a lead may rerun the command instead of --resume.
        job = self.job()
        wid = self.lapsed(job)
        p = self.run_("--pid", str(job.pid), "--max", "0.002")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertEqual(p.stdout, f"watch {wid} already waits on this; taking it over\n"
                                   + REARM.format(wid))
        self.assertEqual(self.only()["id"], wid)

    def test_a_refused_rerun_doesnt_say_it_took_the_watch_over(self):
        job = self.job()
        first = self.start("--pid", str(job.pid))
        wid = self.waiting(first)["id"]
        p = self.run_("--pid", str(job.pid))
        self.assertEqual((p.returncode, p.stdout, p.stderr),
                         (USAGE, "", f"wait: watch {wid} already has a live waiter (pid "
                                     f"{first.pid}); it will notify its session\n"))

    def lapsed_before_clear(self, job):
        """A lapsed watch this Claude process (the test) left in session s-before."""
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_CODE_SESSION_ID="s-before",
                      CLAUDE_PID=str(os.getpid()))
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        return self.only()["id"]

    def test_a_rerun_after_clear_takes_its_processs_watch_over(self):
        # Before the guard's first stop in the new session has adopted it.
        job = self.job()
        wid = self.lapsed_before_clear(job)
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_PID=str(os.getpid()))
        self.assertEqual((p.returncode, p.stdout),
                         (AT_MAX, f"watch {wid} already waits on this; taking it over\n"
                                  + REARM.format(wid)))
        self.assertEqual((self.only()["id"], self.only()["session_id"]), (wid, "s1"))

    def test_a_rerun_doesnt_take_a_live_sessions_watch_whatever_the_pids_say(self):
        job = self.job()
        self.lapsed_before_clear(job)
        with open(os.path.join(self.tmp.name, ".claude", "sessions", "2.json"), "w") as f:
            json.dump({"pid": os.getpid(), "sessionId": "s-before"}, f)
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_PID=str(os.getpid()))
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertEqual(sorted(w["session_id"] for w in self.all_watches()), ["s-before", "s1"])

    def test_another_condition_or_session_gets_its_own_watch(self):
        job = self.job()
        self.lapsed(job)
        self.assertEqual(self.run_("--pid", str(job.pid), "--max", "0.002",
                                   CLAUDE_CODE_SESSION_ID="s2").returncode, AT_MAX)
        self.assertEqual(self.run_("--pid", str(job.pid), "--file", self.path("x"), "--max",
                                   "0.002").returncode, AT_MAX)
        self.assertEqual(len(self.all_watches()), 3)

    def test_resume_with_no_session_keeps_the_watchs_session(self):
        wid = self.lapsed(self.job())
        p = self.run_("--resume", wid, "--max", "0.002", CLAUDE_CODE_SESSION_ID="")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertEqual(self.only()["session_id"], "s1")

    def test_a_wait_with_no_session_says_the_guard_wont_see_it(self):
        target = self.path("out")
        open(target, "w").close()
        p = self.run_("--file", target, CLAUDE_CODE_SESSION_ID="", CLAUDE_PID="")
        self.assertEqual((p.returncode, p.stderr),
                         (0, "no Claude Code session: the watch guard won't see this watch\n"))
        self.assertEqual(self.only()["session_id"], "unknown")
        self.assertNotIn("claude_pid", self.only())

    def test_a_process_with_no_session_says_nothing(self):
        # Its guard adopts the watch by the process: "unknown" is never live (left_by_clear).
        target = self.path("out")
        open(target, "w").close()
        p = self.run_("--file", target, CLAUDE_CODE_SESSION_ID="")
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual((self.only()["session_id"], self.only()["claude_pid"]),
                         ("unknown", os.getpid()))

    def test_a_rerun_with_no_session_finds_its_watch_by_the_process(self):
        job = self.job()
        first = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_CODE_SESSION_ID="")
        self.assertEqual(first.returncode, AT_MAX, first.stderr)
        wid = self.only()["id"]
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_CODE_SESSION_ID="")
        self.assertEqual((p.returncode, p.stdout),
                         (AT_MAX, f"watch {wid} already waits on this; taking it over\n"
                                  + REARM.format(wid)))
        self.assertEqual(self.only()["id"], wid)

    def test_an_unknown_session_alone_doesnt_match_another_callers_watch(self):
        # A watch made outside Claude Code is "unknown" too, but it isn't this process's.
        job = self.job()
        outside = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_PID="",
                            CLAUDE_CODE_SESSION_ID="")
        self.assertEqual(outside.returncode, AT_MAX, outside.stderr)
        first = self.only()["id"]
        p = self.run_("--pid", str(job.pid), "--max", "0.002", CLAUDE_CODE_SESSION_ID="")
        self.assertEqual(p.returncode, AT_MAX, p.stderr)
        self.assertNotIn("taking it over", p.stdout)
        watches = {w["id"]: w for w in self.all_watches()}
        self.assertEqual(len(watches), 2)
        self.assertNotIn("claude_pid", watches[first])

    def test_a_rerun_with_neither_session_nor_process_makes_its_own_watch(self):
        job = self.job()
        none = {"CLAUDE_CODE_SESSION_ID": "", "CLAUDE_PID": ""}
        for _ in range(2):
            self.assertEqual(self.run_("--pid", str(job.pid), "--max", "0.002",
                                       **none).returncode, AT_MAX)
        self.assertEqual(len(self.all_watches()), 2)

    def test_a_stale_waiter_is_taken_over_and_then_steps_aside(self):
        job = self.job()
        first = self.start("--pid", str(job.pid))
        wid = self.waiting(first)["id"]
        self.suspend(first)
        second = self.start("--resume", wid)
        self.waiting(second)
        first.send_signal(signal.SIGCONT)
        out, _ = self.finish(first, ASIDE)
        self.assertEqual(out, f"watch {wid} was taken over by pid {second.pid} (a --resume); "
                              "this waiter stepped aside, and the watch goes on\n")
        self.end(job)
        self.finish(second, 0)

    def test_drop_marks_a_lapsed_watch_dropped(self):
        wid = self.lapsed(self.job())
        p = self.run_("--drop", wid)
        self.assertEqual((p.returncode, p.stdout), (0, f"dropped watch {wid}\n"))
        w = self.only()
        self.assertEqual(w["state"], "dropped")
        dc.parse_iso(w["ended"])
        p = self.run_("--drop", wid)
        self.assertEqual((p.returncode, p.stdout), (0, f"watch {wid} is already dropped\n"))

    def test_drop_leaves_an_ended_watch_as_it_ended(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target).returncode, 0)
        wid = self.only()["id"]
        path = os.path.join(self.watches, f"{wid}.json")
        os.utime(path, (time.time() - 3 * 86400,) * 2)  # wall clock
        before = os.stat(path).st_mtime
        p = self.run_("--drop", wid)
        self.assertEqual((p.returncode, p.stdout), (0, f"watch {wid} is already done\n"))
        self.assertEqual(self.only()["state"], "done")
        self.assertEqual(os.stat(path).st_mtime, before)  # not rewritten: its prune clock holds

    def test_drop_makes_a_running_waiter_step_aside(self):
        p = self.start("--pid", str(self.job().pid))
        wid = self.waiting(p)["id"]
        self.assertEqual(self.run_("--drop", wid).returncode, 0)
        out, _ = self.finish(p, ASIDE)
        self.assertEqual(out, f"watch {wid} was dropped; this waiter stepped aside\n")
        self.assertEqual(self.only()["state"], "dropped")

    def test_a_deleted_watch_file_makes_its_waiter_step_aside(self):
        p = self.start("--pid", str(self.job().pid))
        wid = self.waiting(p)["id"]
        os.remove(os.path.join(self.watches, f"{wid}.json"))
        out, _ = self.finish(p, ASIDE)
        self.assertEqual(out, f"watch {wid}'s file is gone, so there is nothing left to wait "
                              "on; this waiter stepped aside\n")
        self.assertEqual(self.all_watches(), [])

    def test_a_killed_waiter_leaves_the_watch_open_with_no_live_waiter(self):
        p = self.start("--pid", str(self.job().pid))
        self.waiting(p)
        p.send_signal(signal.SIGKILL)
        p.wait()
        w = self.only()
        self.assertEqual((w["state"], w["waiter_pid"]), ("open", p.pid))
        self.assertFalse(dc.waiter_alive(w))

    def test_an_internal_error_exits_70_and_logs_the_traceback(self):
        p = self.start("--pid", str(self.job().pid))
        self.waiting(p)
        os.chmod(self.watches, 0o500)  # the next heartbeat can't write its temp file
        self.addCleanup(os.chmod, self.watches, 0o700)
        _, err = self.finish(p, ERROR)
        self.assertTrue(err.startswith("wait: PermissionError: "), err)
        with open(os.path.join(self.state, "dotclaude", "delegation-ledger.err")) as f:
            self.assertIn("PermissionError", f.read())

    def test_unknown_and_malformed_ids_exit_64(self):
        os.makedirs(self.watches)
        with open(os.path.join(self.watches, "w-torn.json"), "w") as f:
            f.write("{")
        with open(os.path.join(self.watches, "w-list.json"), "w") as f:
            f.write("[]")
        for wid in ("w-nope", "../x", ".lock", "a/b", "", "w-torn", "w-list"):
            for opt in ("--resume", "--drop"):
                p = self.run_(opt, wid)
                self.assertEqual(p.returncode, USAGE, (opt, wid, p.stderr))
                self.assertTrue(p.stderr.startswith("wait: "), p.stderr)
        self.assertEqual(sorted(os.listdir(self.watches)), [".lock", "w-list.json",
                                                            "w-torn.json"])

    def test_the_help_lists_the_exit_codes(self):
        out = self.cli("wait", "--help")
        for line in ("0 done", "1 the job failed", "2 the log went stale",
                     "3 this waiter stepped aside", "64 bad usage", "70 internal error",
                     "75 still running at --max"):
            self.assertIn(line, " ".join(out.split()))


class Usage(WaitEnv):
    def test_bad_usage_exits_64_and_records_nothing(self):
        log = self.path("job.log")
        cases = [
            [], ["--done", "x"], ["--fail", "x", "--pid", "1"], ["--stale", "1", "--pid", "1"],
            ["--log", log], ["--log", log, "--fail", "x"], ["--log", log, "--stale", "1"],
            ["--log", log, "--done", "("], ["--log", log, "--done", "x", "--stale", "0"],
            ["--log", log, "--done", ""], ["--pid", "0"], ["--pid", "x"],
            ["--pid", "1", "--max", "0"], ["--pid", "1", "--max", "nan"],
            ["--pid", "1", "--poll", "0"], ["--codex", "r1", "--pid", "1"],
            ["--codex", "r-unknown"], ["--resume", "w-x", "--pid", "1"],
            ["--drop", "w-x", "--desc", "y"], ["--resume", "w-x", "--drop", "w-x"],
            ["--bogus"], ["--pid", "1", "stray"],
        ]
        for argv in cases:
            p = self.run_(*argv, poll=False)
            self.assertEqual(p.returncode, USAGE, (argv, p.stderr))
            self.assertTrue(p.stderr, argv)
        self.assertFalse(os.path.exists(self.state))

    def test_a_read_protected_log_or_file_is_refused(self):
        # The waiter runs outside the sandbox, so its exit would say whether a file the sandbox
        # hides matches a pattern, or exists. ~/.ssh is in policy.toml's read_denied (HOME is
        # the temp dir); a link to it from a readable place counts too.
        secret = self.path(".ssh/id")
        os.makedirs(os.path.dirname(secret))
        with open(secret, "w") as f:
            f.write("k\n")
        os.symlink(secret, self.path("link.log"))
        for argv in (["--log", secret, "--done", "k"], ["--file", secret],
                     ["--log", self.path("link.log"), "--done", "k"]):
            p = self.run_(*argv, poll=False)
            self.assertEqual(p.returncode, USAGE, (argv, p.stderr))
            self.assertIn("which the sandbox keeps unreadable", p.stderr)
        self.assertFalse(os.path.exists(self.watches))

    def test_a_log_swapped_for_a_protected_link_reads_as_missing(self):
        # Checked when the watch is made, and again on each open: a log in a writable place
        # that becomes a link to a protected file is never read, so --done can't match it.
        secret = self.path(".ssh/id")
        os.makedirs(os.path.dirname(secret))
        with open(secret, "w") as f:
            f.write("DONE\n")
        log = self.path("job.log")
        open(log, "w").close()
        with mock.patch.dict(os.environ, {"HOME": self.tmp.name}):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)  # the settings live in the fake home
            cursor = dc.log_cursor()
            self.assertIsNone(dc.scan_log(log, re.compile("DONE"), None, cursor))
            os.remove(log)
            os.symlink(secret, log)
            with self.assertRaises(PermissionError):
                dc.open_unprotected(log)
            self.assertIsNone(dc.scan_log(log, re.compile("DONE"), None, dc.log_cursor()))
            self.assertFalse(dc.unprotected_exists(log))
            open(self.path("other"), "w").close()
            self.assertTrue(dc.unprotected_exists(self.path("other")))

    def test_a_malformed_settings_or_policy_file_refuses_instead_of_dropping_its_lists(self):
        # A skipped file would drop its denyRead entries, and the waiter reads outside the
        # sandbox. Missing and empty (the sandbox's mount stub) stay no settings.
        settings = self.path(".claude/settings.json")
        os.makedirs(os.path.dirname(settings), exist_ok=True)
        target = self.path("out")
        open(target, "w").close()
        with mock.patch.dict(os.environ, {"HOME": self.tmp.name}):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)  # the settings live in the fake home
            dc.sandbox_paths()
            for text in ("", "\n"):
                with open(settings, "w") as f:
                    f.write(text)
                self.assertTrue(dc.sandbox_paths()[0])
            for text in ("{", "[" * 100000, "[]"):  # RecursionError in json; not an object
                with open(settings, "w") as f:
                    f.write(text)
                with self.assertRaises(ValueError):
                    dc.sandbox_paths()
                with self.assertRaises(PermissionError):
                    dc.open_unprotected(target)
                self.assertFalse(dc.unprotected_exists(target))
                p = self.run_("--file", target, poll=False)
                self.assertEqual(p.returncode, USAGE, p.stderr)
                self.assertIn("settings.json", p.stderr)
            os.remove(settings)
            bad = self.path("bad.toml")
            with open(bad, "w") as f:
                f.write("[protect\n")
            with mock.patch.dict(os.environ, {"DELEGATION_POLICY": bad}):
                with self.assertRaises(ValueError):
                    dc.sandbox_paths()
            p = self.run_("--file", target, poll=False, DELEGATION_POLICY=bad)
            self.assertEqual(p.returncode, USAGE, p.stderr)
            self.assertIn("bad.toml", p.stderr)
        self.assertFalse(os.path.exists(self.watches))

    def test_max_stays_under_the_bash_cap(self):
        target = self.path("out")
        open(target, "w").close()
        p = self.run_("--file", target, "--max", "110.5")
        self.assertEqual((p.returncode, p.stderr),
                         (USAGE, "wait: --max must be at most 110, under the Bash tool's "
                                 "120-minute cap with room for a finalize\n"))
        self.assertEqual(self.run_("--file", target, "--max", "110").returncode, 0)

    def test_other_subcommands_keep_exit_2_for_bad_usage(self):
        p = subprocess.run(["python3", LEDGER, "tail", "--bogus"], capture_output=True,
                           text=True, env=self.env)
        self.assertEqual(p.returncode, 2, p.stderr)

    def test_a_sandboxed_run_is_refused_before_anything_is_written(self):
        target = self.path("out")
        open(target, "w").close()
        for argv in (["--file", target], ["--resume", "w-x"], ["--drop", "w-x"]):
            p = self.run_(*argv, CLAUDE_PID=str(DEAD))
            self.assertEqual((p.returncode, p.stdout, p.stderr), (USAGE, "", SANDBOXED), argv)
        self.assertFalse(os.path.exists(self.state))

    def test_a_visible_claude_pid_runs(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target, CLAUDE_PID=str(os.getpid())).returncode, 0)


class Session(WaitEnv):
    def watch_of(self, **env):
        """The watch a wait run with env records, removed again after."""
        target = self.path("out")
        open(target, "w").close()
        p = subprocess.run(self.argv("--file", target), capture_output=True, text=True,
                           env=env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        w = self.all_watches()[-1]
        for path in glob.glob(os.path.join(self.watches, "*.json")):
            os.remove(path)
        return w

    def session_of(self, **env):
        return self.watch_of(**env)["session_id"]

    def claude_ancestor(self, sid=None):
        """Make this test process, every waiter's parent, a Claude process the walk finds: a
        sessions file named by its pid, as Claude Code writes one (with no sessionId when sid
        is None)."""
        path = os.path.join(self.tmp.name, ".claude", "sessions", f"{os.getpid()}.json")
        with open(path, "w") as f:
            json.dump(dict({"pid": os.getpid(), "procStart": dc.proc_start(os.getpid())},
                           **({"sessionId": sid} if sid else {})), f)

    def mine(self):
        return os.getpid(), dc.proc_start(os.getpid())

    def test_with_no_claude_ancestor_the_env_counts_only_through_claude_pid(self):
        self.assertEqual(self.session_of(**self.env), "s1")  # CLAUDE_PID names the parent
        self.assertEqual(self.session_of(**dict(self.env, CLAUDE_CODE_SESSION_ID="")), "unknown")

    def test_an_inherited_session_id_with_no_claude_ancestor_is_unknown(self):
        # A tmux server started from a Claude Bash call: its panes carry that session's
        # CLAUDE_CODE_SESSION_ID and a CLAUDE_PID that isn't their ancestor.
        lead = self.job()
        env = dict(self.env, CLAUDE_CODE_SESSION_ID="s-lead", CLAUDE_PID=str(lead.pid))
        target = self.path("out")
        open(target, "w").close()
        p = subprocess.run(self.argv("--file", target), capture_output=True, text=True,
                           env=env, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("no Claude Code session: the watch guard won't see this watch", p.stderr)
        self.assertEqual(self.only()["session_id"], "unknown")
        self.assertNotIn("claude_pid", self.only())

    def test_the_walked_process_own_env_wins_over_its_file(self):
        # CLAUDE_PID is the process the walk found, so it set the env for this call: right
        # after /clear the env has the new id while the sessions file may still lag.
        self.claude_ancestor("s-file")
        w = self.watch_of(**dict(self.env, CLAUDE_CODE_SESSION_ID="s-env",
                                 CLAUDE_PID=str(os.getpid())))
        self.assertEqual((w["session_id"], (w["claude_pid"], w["claude_start"])),
                         ("s-env", self.mine()))

    def test_the_walked_process_with_no_env_session_takes_its_file(self):
        self.claude_ancestor("s-file")
        w = self.watch_of(**dict(self.env, CLAUDE_CODE_SESSION_ID="",
                                 CLAUDE_PID=str(os.getpid())))
        self.assertEqual((w["session_id"], w["claude_pid"]), ("s-file", os.getpid()))

    def test_a_nested_claude_takes_its_own_file_not_the_inherited_env(self):
        # A nested claude -p (this test) inherited the lead's env: CLAUDE_PID names a farther
        # ancestor (this test's parent stands in for the lead), and the session id is the lead's.
        self.claude_ancestor("s-file")
        w = self.watch_of(**dict(self.env, CLAUDE_CODE_SESSION_ID="s-lead",
                                 CLAUDE_PID=str(os.getppid())))
        self.assertEqual((w["session_id"], (w["claude_pid"], w["claude_start"])),
                         ("s-file", self.mine()))

    def test_a_sessions_file_with_no_session_id(self):
        self.claude_ancestor()
        w = self.watch_of(**dict(self.env, CLAUDE_PID=str(os.getppid())))
        self.assertEqual((w["session_id"], (w["claude_pid"], w["claude_start"])),
                         ("unknown", self.mine()))
        self.assertEqual(self.session_of(**self.env), "s1")  # CLAUDE_PID is the walked process


class Codex(WaitEnv):
    """--codex runs `codex-delegate finalize` from beside the ledger, so these tests run a copy
    of the scripts with a stub codex-delegate next to it."""

    def setUp(self):
        super().setUp()
        # The copy sits at skills/delegation/scripts in the temp dir, as in the repo:
        # delegation_common finds procmac (macOS's process reader) at ../../lanes/scripts from
        # its own real path, so the tree carries a link to the real lanes scripts there.
        self.bin_dir = bin_dir = self.path(os.path.join("skills", "delegation", "scripts"))
        os.makedirs(bin_dir)
        for name in ("delegation-ledger", "delegation_common.py", "delegation_checks.py"):
            shutil.copy2(os.path.join(SCRIPTS, name), bin_dir)
        os.makedirs(self.path(os.path.join("skills", "lanes")))
        os.symlink(os.path.join(REPO, "skills", "lanes", "scripts"),
                   self.path(os.path.join("skills", "lanes", "scripts")))
        stub = os.path.join(bin_dir, "codex-delegate")
        with open(stub, "w") as f:
            f.write(FINALIZE_STUB)
        os.chmod(stub, 0o755)
        self.script = os.path.join(bin_dir, "delegation-ledger")
        self.argv_file = self.path("argv")
        self.env["STUB_ARGV"] = self.argv_file

    def codex_row(self, rid, pid, **kw):
        path = os.path.join(self.state, "dotclaude", "delegations.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(dict({"runner": "codex", "id": rid, "run_id": rid,
                                     "thread_id": f"t-{rid}", "event": "start",
                                     "ts": dc.now_iso(), "out": self.path(rid), "pid": pid,
                                     "wrapper_pid": pid}, **kw)) + "\n")

    def finalized(self):
        with open(self.argv_file) as f:
            return f.read()

    def test_codex_finalizes_when_its_pid_is_gone(self):
        codex = self.job()
        self.codex_row("r1", codex.pid)
        p = self.start("--codex", "t-r1")  # a thread id finds its run too
        w = self.waiting(p)
        self.assertEqual((w["condition"], w["description"]),
                         ({"codex": "r1"}, "codex run r1 ends"))
        self.end(codex)
        out, _ = self.finish(p, 0)
        self.assertEqual(out, f"stub finalized r1\nwatch {w['id']} done: codex run r1 ends\n")
        self.assertEqual(self.finalized(), "finalize r1\n")
        self.assertEqual(self.only()["state"], "done")

    def test_a_finalized_run_that_failed_exits_1(self):
        self.codex_row("r1", DEAD)
        p = self.run_("--codex", "r1", STUB_EXIT="4")
        self.assertEqual(p.returncode, 1, p.stderr)
        w = self.only()
        self.assertEqual(p.stdout, f"stub finalized r1\nwatch {w['id']} failed: codex run r1 "
                                   "stopped with exit 4\n")
        self.assertEqual(w["state"], "failed")

    def err_log(self):
        with open(os.path.join(self.state, "dotclaude", "delegation-ledger.err")) as f:
            return f.read()

    def stops(self):
        with open(os.path.join(self.state, "dotclaude", "delegations.jsonl")) as f:
            return [r for r in map(json.loads, f) if r.get("event") == "stop"]

    def test_a_finalize_that_records_no_stop_row_leaves_the_watch_open(self):
        self.codex_row("r1", DEAD)
        p = self.run_("--codex", "r1", STUB_EXIT="2", STUB_NO_ROW="1")
        self.assertEqual(p.returncode, ERROR, p.stderr)
        w = self.only()
        self.assertEqual(p.stderr, f"wait: codex-delegate finalize r1 exited 2; watch {w['id']} "
                                   f"stays open, so `delegation-ledger wait --resume {w['id']}` "
                                   "tries again\n")
        self.assertEqual(w["state"], "open")
        self.assertIn("codex-delegate finalize r1 exited 2", self.err_log())
        p = self.run_("--resume", w["id"])  # this time finalize records its stop row
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.only()["state"], "done")

    def test_a_missing_codex_delegate_leaves_the_watch_open(self):
        os.remove(os.path.join(self.bin_dir, "codex-delegate"))
        self.codex_row("r1", DEAD)
        p = self.run_("--codex", "r1")
        self.assertEqual(p.returncode, ERROR, p.stderr)
        self.assertIn("codex-delegate finalize r1 didn't run", p.stderr)
        self.assertEqual(self.only()["state"], "open")

    def test_a_run_that_leaves_the_ledger_mid_wait_leaves_the_watch_open(self):
        codex = self.job()
        self.codex_row("r1", codex.pid)
        p = self.start("--codex", "r1")
        self.waiting(p)
        os.remove(os.path.join(self.state, "dotclaude", "delegations.jsonl"))
        _, err = self.finish(p, ERROR)
        self.assertTrue(err.startswith("wait: codex run r1 is no longer in the ledger"), err)
        self.assertEqual(self.only()["state"], "open")

    def test_a_slow_finalize_keeps_the_heartbeat_fresh(self):
        self.codex_row("r1", DEAD)
        p = self.start("--codex", "r1", STUB_SLEEP="2")
        self.until(lambda: os.path.exists(self.argv_file))  # finalize has begun
        time.sleep(1.5)  # past two polls and a second, when a silent waiter reads as dead
        w = self.only()
        self.assertEqual(w["finalizing"], {"pid": p.pid, "start": dc.proc_start(p.pid)})
        self.assertTrue(dc.waiter_alive(w))
        self.finish(p, 0)

    def test_a_second_watch_on_a_run_is_refused_in_any_session(self):
        codex = self.job()
        self.codex_row("r1", codex.pid)
        p = self.start("--codex", "r1")
        wid = self.waiting(p)["id"]
        live = (USAGE, f"wait: watch {wid} already has a live waiter (pid {p.pid}); it will "
                       "notify its session\n")
        for env in ({}, {"CLAUDE_CODE_SESSION_ID": "s9"}):
            again = self.run_("--codex", "r1", **env)
            self.assertEqual((again.returncode, again.stderr), live, env)
        p.kill()  # with its waiter gone, the refusal points at a resume
        p.wait()
        again = self.run_("--codex", "r1")
        self.assertEqual((again.returncode, again.stderr),
                         (USAGE, f"wait: watch {wid} already waits on r1: delegation-ledger "
                                 f"wait --resume {wid}\n"))

    def test_a_watch_file_that_does_not_read_refuses_a_codex_watch(self):
        # It may be an unresolved watch on the same run, so a second waiter is refused.
        self.codex_row("r1", self.job().pid)
        os.makedirs(self.watches, exist_ok=True)
        bad = os.path.join(self.watches, "w-bad.json")
        for junk in ("{", "[" * 100000):  # RecursionError in json, not ValueError
            with open(bad, "w") as f:
                f.write(junk)
            again = self.run_("--codex", "r1")
            self.assertEqual(again.returncode, USAGE)
            self.assertIn(f"watch file {bad} can't be read", again.stderr)
            self.assertNotIn("Traceback", again.stderr)

    def test_a_beat_that_fails_mid_finalize_still_waits_for_it(self):
        # The stub finalize holds until the test releases it, which it does only once the
        # failed heartbeat is in the error log, so the order doesn't depend on timing.
        self.codex_row("r1", DEAD)
        pidfile, release = self.path("stub.pid"), self.path("release")
        p = self.start("--codex", "r1", STUB_PIDFILE=pidfile, STUB_RELEASE=release)
        self.until(lambda: os.path.exists(pidfile) and os.path.getsize(pidfile))
        os.chmod(self.watches, 0o500)  # the next heartbeat can't write: an OSError
        self.addCleanup(os.chmod, self.watches, 0o700)
        self.until(lambda: "PermissionError" in self.err_log(), timeout=10)
        os.chmod(self.watches, 0o700)  # so the end can be recorded
        open(release, "w").close()
        out, _ = self.finish(p, 0)
        self.assertTrue(out.endswith("done: codex run r1 ends\n"), out)
        with open(pidfile) as f:
            self.assertFalse(dc.pid_alive(int(f.read())))  # waited on, not left running
        self.assertEqual((self.finalized(), len(self.stops())), ("finalize r1\n", 1))

    def test_a_resume_during_a_finalize_doesnt_finalize_again(self):
        # Only a stale waiter can be taken over. Its finalize still runs to the end, and the
        # new waiter, seeing a live finalizer, reads that stop row instead of writing another.
        self.codex_row("r1", DEAD)
        release = self.path("release")
        first = self.start("--codex", "r1", STUB_RELEASE=release)
        self.until(lambda: os.path.exists(self.argv_file))  # finalize has begun
        wid = self.only()["id"]
        self.suspend(first)
        second = self.start("--resume", wid)
        self.waiting(second)
        time.sleep(0.3)  # it polls past the finalizer marker without finalizing
        open(release, "w").close()
        out, _ = self.finish(second, 0)
        self.assertEqual(out, f"watch {wid} done: codex run r1 ends\n")
        first.send_signal(signal.SIGCONT)
        out, _ = self.finish(first, ASIDE)
        self.assertTrue(out.endswith(f"watch {wid} was taken over by pid {second.pid} (a "
                                     "--resume); this waiter stepped aside, and the watch goes "
                                     "on\n"), out)
        self.assertEqual(self.finalized(), "finalize r1\n")
        self.assertEqual(len(self.stops()), 1)

    def test_a_stop_row_s_exit_decides_without_a_finalize(self):
        self.codex_row("r1", DEAD, event="stop", exit=4)
        p = self.run_("--codex", "r1")
        self.assertEqual(p.returncode, 1, p.stderr)
        w = self.only()
        self.assertEqual(p.stdout, f"watch {w['id']} failed: codex run r1 stopped with exit 4\n")
        self.codex_row("r2", DEAD, event="stop", exit=0)
        p = self.run_("--codex", "r2")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(os.path.exists(self.argv_file))  # neither run was finalized again

    def test_a_live_wrapper_records_the_stop_before_any_finalize(self):
        # Codex has ended but its wrapper is still writing the stop row; finalizing then would
        # record a second one, so the waiter waits for the wrapper too.
        wrapper = self.job()
        self.codex_row("r1", DEAD, wrapper_pid=wrapper.pid)
        p = self.start("--codex", "r1")
        self.waiting(p)
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        self.codex_row("r1", DEAD, wrapper_pid=wrapper.pid, event="stop", exit=0)
        self.finish(p, 0)
        self.assertFalse(os.path.exists(self.argv_file))

    def test_a_pending_run_whose_wrapper_died_waits_on_its_codex_pid_file(self):
        # A wrapper SIGKILLed after its Popen, before thread.started, wrote no row with the
        # pid; its codex.pid shows Codex runs, so the waiter waits, then finalizes.
        wrapper, codex = self.job(), self.job()
        os.makedirs(self.path("r1"))
        dc.write_json(os.path.join(self.path("r1"), "codex.pid"),
                      {"pid": codex.pid, "start": dc.proc_start(codex.pid),
                       "wrapper_pid": wrapper.pid})
        self.codex_row("r1", None, event="pending", wrapper_pid=wrapper.pid)
        p = self.start("--codex", "r1")
        self.waiting(p)
        self.end(wrapper)
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        self.end(codex)
        out, _ = self.finish(p, 0)
        self.assertIn("stub finalized r1", out)

    def test_a_pending_run_waits_for_its_wrapper(self):
        # A wrapper that dies while its row is still pending, with no codex.pid, never started
        # Codex: nothing will finish, so the watch fails (exit 1) and nothing is finalized.
        wrapper = self.job()
        self.codex_row("r1", None, event="pending", wrapper_pid=wrapper.pid)
        p = self.start("--codex", "r1")
        self.waiting(p)
        time.sleep(0.3)
        self.assertIsNone(p.poll())
        self.end(wrapper)
        out, _ = self.finish(p, 1)
        self.assertIn("codex run r1 never started: run codex-delegate resume r1 again", out)
        self.assertEqual(self.only()["state"], "failed")
        self.assertFalse(os.path.exists(self.argv_file))  # no finalize ran


class Prune(WaitEnv):
    def test_a_wait_prunes_old_temp_files_and_long_ended_watches(self):
        os.makedirs(self.watches)
        now = time.time()  # wall clock

        def put(name, age_days, state=None):
            path = os.path.join(self.watches, name)
            with open(path, "w") as f:
                f.write("{" if state is None else json.dumps({"id": name[:-5], "state": state}))
            os.utime(path, (now - age_days * 86400,) * 2)
        put(".w-a.json.x1.tmp", 2)
        put(".w-b.json.x2.tmp", 0.5)
        for state in ("done", "failed", "stale", "dropped"):
            put(f"w-{state}.json", 8, state)
        put("w-recent.json", 6, "done")
        put("w-open.json", 30, "open")
        put("w-ack.json", 30, "acknowledged")
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target).returncode, 0)
        new = [w["id"] for w in self.all_watches() if "created" in w]  # this wait's own watch
        self.assertEqual(len(new), 1)
        left = set(os.listdir(self.watches)) - {f"{new[0]}.json"}
        self.assertEqual(left, {".lock", ".w-b.json.x2.tmp", "w-recent.json", "w-open.json",
                                "w-ack.json"})


class PidAlive(unittest.TestCase):
    def test_a_zombie_is_gone(self):
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(p.wait)
        p.kill()  # not reaped, so it stays a zombie until the cleanup's wait

        def state():
            if dc.DARWIN:  # no /proc: procmac's bsdinfo state, as dc reads it
                return dc._procmac().bsdinfo(p.pid)[1]
            with open(f"/proc/{p.pid}/stat") as f:
                return f.read().rsplit(") ", 1)[1].split()[0]
        end = time.monotonic() + 5
        while state() != "Z":
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        start = dc.proc_start(p.pid)
        self.assertIsNotNone(start)
        self.assertFalse(dc.pid_alive(p.pid))
        self.assertFalse(dc.pid_alive(p.pid, start))

    def test_an_unreadable_stat_with_a_proc_entry_is_alive(self):
        with mock.patch.object(dc, "_stat_fields", return_value=None):
            self.assertTrue(dc.pid_alive(os.getpid()))


class ClaudeProcess(unittest.TestCase):
    """dc.claude_process and dc.pids_visible, in process, under a temp HOME whose sessions files
    the tests write."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sessions = os.path.join(tmp.name, ".claude", "sessions")
        os.makedirs(self.sessions)
        env = mock.patch.dict(os.environ, {"HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_PID", None)
        os.environ.pop("SANDBOX_RUNTIME", None)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)  # the sessions dir lives in the fake home

    def session_file(self, pid, start=None):
        with open(os.path.join(self.sessions, f"{pid}.json"), "w") as f:
            json.dump({"pid": pid, "procStart": start or dc.proc_start(pid), "sessionId": "s"}, f)

    def other(self):
        """A live process that isn't an ancestor of this one."""
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p.pid

    def env(self, **kw):
        return mock.patch.dict(os.environ, {k: str(v) for k, v in kw.items()})

    def test_the_nearest_ancestor_with_a_sessions_file_wins_over_claude_pid(self):
        ppid = os.getppid()
        self.session_file(ppid)
        other = self.other()
        self.session_file(other)
        with self.env(CLAUDE_PID=other):
            self.assertEqual(dc.claude_process(), (ppid, dc.proc_start(ppid)))

    def test_a_sessions_file_whose_procstart_differs_doesnt_count(self):
        # A pid the kernel reused: the file was another process's.
        self.session_file(os.getppid(), start=1)
        self.assertIsNone(dc.claude_process())

    def test_claude_pid_counts_only_when_it_names_an_ancestor(self):
        with self.env(CLAUDE_PID=os.getppid()):
            self.assertEqual(dc.claude_process(), (os.getppid(), dc.proc_start(os.getppid())))
        with self.env(CLAUDE_PID=self.other()):  # a tmux server's, inherited
            self.assertIsNone(dc.claude_process())

    def test_pids_visible(self):
        self.assertTrue(dc.pids_visible())
        with self.env(SANDBOX_RUNTIME=1):
            self.assertFalse(dc.pids_visible())
        with self.env(CLAUDE_PID=DEAD):
            self.assertFalse(dc.pids_visible())  # the sandbox: nothing outside it shows
            self.session_file(os.getppid())
            self.assertTrue(dc.pids_visible())  # only stale: a live Claude process is above

    def junk(self, name, text):
        with open(os.path.join(self.sessions, name), "w") as f:
            f.write(text)

    def test_an_unreadable_ancestor_file_stops_the_walk(self):
        # A farther claude would pin this command on its parent's session.
        self.session_file(os.getppid())
        for text in ("{", "[" * 100000):  # RecursionError in json
            self.junk(f"{os.getpid()}.json", text)
            self.assertIsNone(dc.claude_ancestor())
        os.remove(os.path.join(self.sessions, f"{os.getpid()}.json"))
        self.junk(f"{DEAD}.json", "{")  # not an ancestor's: never read
        self.assertEqual(dc.claude_ancestor()[0], os.getppid())

    def test_an_unreadable_file_that_may_be_live_makes_liveness_unknown(self):
        self.session_file(os.getppid())
        self.junk(f"{DEAD}.json", "{")  # a pid that isn't running: ruled out
        self.assertEqual(dc.live_sessions(), {"s": os.getppid()})
        w = {"id": "w-1", "state": "open", "session_id": "s-gone"}
        self.assertTrue(dc.watch_orphaned(w))
        me = (os.getpid(), dc.proc_start(os.getpid()))
        left = dict(w, claude_pid=me[0], claude_start=me[1])
        self.assertTrue(dc.left_by_clear(left, me, dc.live_sessions()))
        for name in (f"{os.getpid()}.json", "odd.json"):  # a running pid, or no pid at all
            for text in ("{", "[" * 100000):  # RecursionError in json
                self.junk(name, text)
                self.assertIsNone(dc.live_sessions(), name)
                self.assertFalse(dc.watch_orphaned(w), name)  # so a live waiter is held
                self.assertFalse(dc.left_by_clear(left, me, dc.live_sessions()), name)
            os.remove(os.path.join(self.sessions, name))

    def test_session_toplevel_refuses_an_unreadable_file_it_cant_rule_out(self):
        repo = os.path.join(os.path.dirname(self.sessions), "repo")
        subprocess.run(["git", "init", "-q", repo], check=True)
        with open(os.path.join(self.sessions, "4242.json"), "w") as f:
            json.dump({"pid": 4242, "sessionId": "s1", "cwd": repo}, f)
        self.junk(f"{DEAD}.json", "{")  # not an ancestor's: ruled out
        self.assertEqual(dc.session_toplevel("s1"), os.path.realpath(repo))
        for name in (f"{os.getpid()}.json", "odd.json"):  # an ancestor's, or no pid at all
            for text in ("{", "[" * 100000):  # RecursionError in json
                self.junk(name, text)
                with self.assertRaises(ValueError, msg=name):
                    dc.session_toplevel("s1")
            os.remove(os.path.join(self.sessions, name))

    def test_a_dead_pids_unread_file_is_ruled_out_without_a_reread(self):
        # Every caller rules it out, so the scan doesn't wait to read it again. Where pids can't
        # be seen every pid reads as dead, so there it is read again.
        dead, mine = (os.path.join(self.sessions, f"{p}.json") for p in (DEAD, os.getpid()))
        self.junk(f"{DEAD}.json", "{")
        with mock.patch.object(dc.time, "sleep") as sleep:
            self.assertEqual(dc.session_scan([dead]), ([], []))
        self.assertNotIn(mock.call(dc.REREAD_WAIT), sleep.mock_calls)
        with self.env(SANDBOX_RUNTIME=1), mock.patch.object(dc.time, "sleep") as sleep:
            self.assertEqual(dc.session_scan([dead]), ([], [dead]))
        sleep.assert_any_call(dc.REREAD_WAIT)
        self.junk(f"{os.getpid()}.json", "{")  # a running pid's
        with mock.patch.object(dc.time, "sleep") as sleep:
            self.assertEqual(dc.session_scan([mine]), ([], [mine]))
        sleep.assert_any_call(dc.REREAD_WAIT)

    def test_claude_pid_counts_past_an_unread_ancestor_file_only_for_that_ancestor(self):
        # The walk stopped at this process's file; a farther CLAUDE_PID (the parent) would pin
        # this command on another claude's session.
        self.junk(f"{os.getpid()}.json", "{")
        with self.env(CLAUDE_PID=os.getppid(), CLAUDE_CODE_SESSION_ID="s-parent"):
            self.assertEqual(dc.claude_identity(), (None, "unknown"))
        with self.env(CLAUDE_PID=os.getpid(), CLAUDE_CODE_SESSION_ID="s-me"):
            self.assertEqual(dc.claude_identity(),
                             ((os.getpid(), dc.proc_start(os.getpid())), "s-me"))

    def test_liveness_passed_as_unknown_isnt_read_again(self):
        w = {"id": "w-1", "state": "open", "session_id": "s-gone"}
        with mock.patch.object(dc, "live_sessions", side_effect=AssertionError("read")):
            self.assertFalse(dc.watch_orphaned(w, live=None))
            self.assertTrue(dc.watch_orphaned(w, live={}))


class ReadObject(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "settings.json")

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text)

    def test_a_torn_write_fixed_by_the_second_read_is_accepted(self):
        # Claude Code rewrites settings.json in place (a /model save): a read mid-write sees part.
        self.write('{"model": ')
        with mock.patch.object(dc.time, "sleep",
                               side_effect=lambda s: s and self.write('{"model": "opus"}')):
            self.assertEqual(dc.read_settings(self.path), {"model": "opus"})

    def test_junk_on_both_reads_raises_after_one_wait(self):
        for text in ("{", "[" * 100000):  # RecursionError in json
            self.write(text)
            with mock.patch.object(dc.time, "sleep") as sleep, self.assertRaises(ValueError):
                dc.read_settings(self.path)
            sleep.assert_called_once_with(dc.REREAD_WAIT)

    def test_junk_then_an_empty_read_raises(self):
        # A mount stub is never anything but empty: content on the first read and none on the
        # second is a rewrite still under way, so {} would drop that tier's denyRead.
        for junk in ("{", "[" * 100000):  # RecursionError in json
            self.write(junk)
            with mock.patch.object(dc.time, "sleep", side_effect=lambda s: s and self.write("")), \
                    self.assertRaises(ValueError):
                dc.read_settings(self.path)

    def test_content_then_no_file_raises(self):
        # Gone on the second read after content on the first: still mid-rewrite, not "no file".
        self.write("{")
        with mock.patch.object(dc.time, "sleep", side_effect=lambda s: s and os.remove(self.path)), \
                self.assertRaises(ValueError):
            dc.read_settings(self.path)

    def test_a_file_that_isnt_utf8_raises(self):
        for second in (b"\xff", b""):  # not UTF-8 on both reads, or emptied after it
            with open(self.path, "wb") as f:
                f.write(b"\xff")
            with mock.patch.object(dc.time, "sleep",
                                   side_effect=lambda s, b=second: s and open(self.path, "wb").write(b)), \
                    self.assertRaises(ValueError):
                dc.read_settings(self.path)

    def test_a_missing_file_is_no_settings_with_no_wait(self):
        with mock.patch.object(dc.time, "sleep") as sleep:
            self.assertEqual(dc.read_settings(self.path), {})
        sleep.assert_not_called()

    def test_an_empty_first_read_takes_the_second(self):
        # A truncate-then-write leaves an empty file as its likeliest torn state: taken as {}
        # at once, it would drop that tier's denyRead.
        full = {"sandbox": {"filesystem": {"denyRead": ["/secret"]}}}
        self.write("")
        with mock.patch.object(dc.time, "sleep",
                               side_effect=lambda s: s and self.write(json.dumps(full))):
            self.assertEqual(dc.read_settings(self.path), full)

    def test_an_empty_file_is_no_settings_after_one_wait(self):
        # A sandbox mount stub (/dev/null) stays empty.
        for text in ("", "\n", "  \t\n"):
            self.write(text)
            with mock.patch.object(dc.time, "sleep") as sleep:
                self.assertEqual(dc.read_settings(self.path), {})
            sleep.assert_called_once_with(dc.REREAD_WAIT)


class WaiterIdentity(unittest.TestCase):
    def test_a_waiter_records_the_identity_it_was_given_without_walking_again(self):
        # The command walks once (claude_identity), so the process and session come from the
        # same walk; take() mustn't walk a second time.
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"XDG_STATE_HOME": d}), \
                mock.patch.object(dc, "claude_identity", side_effect=AssertionError("walked")):
            waiter = dc.Waiter("w-1", 15, ((4321, 99), "s9"))
            waiter.take({"id": "w-1", "session_id": "s9", "condition": {"file": "/x"},
                         "created": dc.now_iso(), "description": "x"})
            w = dc.read_watch("w-1")
        self.assertEqual((w["session_id"], w["claude_pid"], w["claude_start"]), ("s9", 4321, 99))


class Views(WaitEnv):
    def test_open_watches_print_in_their_own_block(self):
        wid = self.lapsed(self.job())
        lines = self.cli("watch").splitlines()
        self.assertEqual(lines[0], "no live delegations")
        self.assertEqual(lines[1:], [
            "watches:",
            f"  {wid}  'pid {self.only()['condition']['pids'][0]['pid']} (sleep) exits'  no live "
            f"waiter ⚠ re-arm: delegation-ledger wait --resume {wid}"])
        self.assertEqual(self.cli("watch", "--summary"), "\n")
        out = self.cli("open").splitlines()
        self.assertEqual(out[0], "no unfinished delegations in the last 48h")
        self.assertEqual(out[1], "watches:")
        self.assertTrue(out[2].startswith(f"  {wid}  open  'pid "), out)
        self.assertIn("session s1 alive, waiter pid", out[3])
        self.assertIn(f"re-arm: delegation-ledger wait --resume {wid}", out[3])

    def test_a_live_waiter_shows_as_waiting(self):
        job = self.job()
        p = self.start("--pid", str(job.pid), "--desc", "the build")
        wid = self.waiting(p)["id"]
        self.assertIn(f"  {wid}  'the build'  pid {job.pid} (sleep) exits  waiter alive",
                      self.cli("watch").splitlines())

    def test_the_guards_detached_waiter_shows_as_its_with_the_re_arm_line(self):
        job = self.job()
        p = self.start("--pid", str(job.pid), "--desc", "the build")
        wid = self.waiting(p)["id"]
        self.update(wid, waiter_detached=True)
        rearm = f"re-arm: delegation-ledger wait --resume {wid}"
        self.assertIn(f"  {wid}  'the build'  pid {job.pid} (sleep) exits  the guard's detached "
                      f"waiter alive; a later stop says its end, or {rearm} to be woken",
                      self.cli("watch").splitlines())
        self.assertIn("the guard's detached waiter pid", self.cli("open").splitlines()[3])

    def test_an_unresolved_watch_shows_however_old_it_is(self):
        wid = self.lapsed(self.job())
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ",
                            time.gmtime(time.time() - 72 * 3600))  # wall clock
        self.update(wid, created=old, waiter_heartbeat=old)
        self.assertIn(f"no live waiter ⚠ re-arm: delegation-ledger wait --resume {wid}",
                      self.cli("watch").splitlines()[2])
        out = self.cli("open", "--hours", "1").splitlines()
        self.assertEqual(out[1], "watches:")
        self.assertIn(f"re-arm: delegation-ledger wait --resume {wid}", out[3])

    def test_a_live_waiter_nobody_hears_gets_the_re_arm_line(self):
        job = self.job()
        p = self.start("--pid", str(job.pid), "--desc", "the build")
        wid = self.waiting(p)["id"]
        rearm = f"re-arm: delegation-ledger wait --resume {wid}"
        # A crash, then a plain `claude`: its Claude process ended, the waiter runs on.
        self.update(wid, claude_pid=DEAD, claude_start=None)
        self.assertIn(f"  {wid}  'the build'  pid {job.pid} (sleep) exits  waiter alive, but its "
                      f"exit reaches nobody ⚠ {rearm}", self.cli("watch").splitlines())
        line = self.cli("open").splitlines()[3]
        self.assertIn("session s1 alive, waiter pid", line)
        self.assertTrue(line.endswith(f"; its exit reaches nobody; {rearm}"), line)
        # A crash, then claude --continue: adopted by a live process, but marked unheard.
        self.update(wid, claude_pid=os.getpid(), claude_start=dc.proc_start(os.getpid()),
                    waiter_unheard=True)
        self.assertTrue(self.cli("open").splitlines()[3].endswith(
            f"; its exit reaches nobody; {rearm}"))
        self.update(wid, waiter_unheard=False)
        self.assertIn(f"  {wid}  'the build'  pid {job.pid} (sleep) exits  waiter alive",
                      self.cli("watch").splitlines())

    def test_an_end_nobody_heard_shows_until_it_is_reported(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target).returncode, 0)
        wid = self.only()["id"]
        # Its Claude process ended before the waiter did, so the end went unheard.
        self.update(wid, claude_pid=DEAD, claude_start=None, reported=False)
        # Both views cut the description at 40 characters, which a long temp dir (a Mac's
        # /var/folders/...) reaches; the condition after "waited until" is shown whole.
        desc = repr(f"{target} exists"[:40])
        self.assertEqual(self.cli("watch").splitlines()[1:], [
            "watches:", f"  {wid}  {desc}  ended done while no Claude Code process "
                        "was listening ⚠ check the result"])
        out = self.cli("open").splitlines()
        self.assertEqual(out[1:3], ["watches:", f"  {wid}  done  {desc}  waited until "
                                                f"{target} exists"])
        self.assertTrue(out[3].startswith("         ended done while no Claude Code process was "
                                          "listening ⚠ check the result (ended "), out)
        self.update(wid, reported=True)
        self.assertEqual(self.cli("watch"), "no live delegations\n")

    def test_finished_watches_leave_the_output_unchanged(self):
        target = self.path("out")
        open(target, "w").close()
        self.assertEqual(self.run_("--file", target).returncode, 0)
        self.assertEqual(self.cli("watch"), "no live delegations\n")
        self.assertEqual(self.cli("open"), "no unfinished delegations in the last 48h\n")


class WriteJson(unittest.TestCase):
    def test_it_replaces_the_file_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "w.json")
            dc.write_json(path, {"b": 1, "a": [2]})
            dc.write_json(path, {"a": 3})
            with open(path) as f:
                self.assertEqual(json.load(f), {"a": 3})
            self.assertEqual(os.listdir(os.path.dirname(path)), ["w.json"])


if __name__ == "__main__":
    unittest.main()
