"""One-use lock tickets: `lane init --lock-tickets`, `lane go` from the main checkout, and the
ticket gate in `lane lock` (held_locks) from a lane or a writer's worktree."""
import glob
import json
import os
import shutil
import signal
import subprocess
import sys
import time

from _fixture import LanesRepo, LANE, lanelib


class Tickets(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("init", "--locks", "quiet,gate", "--lock-tickets", "quiet")
        self.lane("new", "chart-fix")
        self.lane("new", "api-docs")
        self.chart = self.lane_path("chart-fix")
        self.repo = lanelib.resolve(self.main)

    def lock(self, cwd, *cmd, lock="quiet", env=None):
        return subprocess.run([sys.executable, LANE, "lock", lock, "--", *(cmd or ("echo", "RAN"))],
                              cwd=cwd, env=dict(self.env, **(env or {})),
                              capture_output=True, text=True, timeout=60)

    def tickets(self):
        out = []
        for p in glob.glob(os.path.join(self.repo.tickets_dir, "*.json")):
            with open(p) as f:
                out.append(json.load(f))
        return out

    def spent(self, lane_id="chart-fix"):
        return os.listdir(os.path.join(self.common, "lanes", lane_id, "spent")) \
            if os.path.isdir(os.path.join(self.common, "lanes", lane_id, "spent")) else []

    def test_init_checks_the_ticketed_locks(self):
        for args in (["--lock-tickets", "nolock"], ["--locks", "gate"]):
            with self.subTest(args=args):
                p = self.run_lane("init", *args)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.lane("init", "--lock-tickets", "")
        self.assertNotIn("lock-tickets", self.repo.config())

    def test_a_lane_without_a_ticket_is_refused_before_any_wait(self):
        p = self.lock(self.chart)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("RAN", p.stdout)
        self.assertIn("`lane go chart-fix quiet`", p.stderr)
        # An unticketed lock, and the main checkout, take none.
        self.assertIn("RAN", self.lock(self.chart, lock="gate").stdout)
        self.assertIn("RAN", self.lock(self.main).stdout)

    def test_the_first_acquire_spends_the_ticket(self):
        out = self.lane("go", "chart-fix", "quiet")
        self.assertRegex(out, r"lane chart-fix may take lock quiet once, until \d\d:\d\d\n")
        self.assertRegex(self.lane("ls"),
                         r"tickets: lock quiet for lane chart-fix, unspent, until \d\d:\d\d\n")
        p = self.lock(self.chart)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("RAN", p.stdout)
        (t,) = self.tickets()
        self.assertEqual(self.spent(), [t["id"]])
        self.assertNotIn("tickets:", self.lane("ls"))
        again = self.lock(self.chart)
        self.assertEqual(again.returncode, 1, again.stderr)
        self.assertNotIn("RAN", again.stdout)

    def test_another_lane_s_ticket_is_no_ticket(self):
        self.lane("go", "api-docs", "quiet")
        p = self.lock(self.chart)
        self.assertEqual(p.returncode, 1, p.stderr)

    def test_a_re_entrant_inner_hold_spends_nothing_more(self):
        self.lane("go", "chart-fix", "quiet")
        p = self.lock(self.chart, sys.executable, LANE, "lock", "quiet", "--", "echo", "INNER")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("INNER", p.stdout)
        self.assertIn("running under its hold", p.stderr)
        self.assertEqual(len(self.spent()), 1)

    def test_a_run_out_ticket_is_refused(self):
        self.lane("go", "chart-fix", "quiet", "--ttl", "1s")
        time.sleep(1.2)
        p = self.lock(self.chart)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertNotIn("tickets:", self.lane("ls"))

    def test_a_ticket_of_an_earlier_lane_of_the_same_id_is_refused(self):
        self.lane("go", "chart-fix", "quiet")
        (t,) = self.tickets()
        t["created"] = "2000-01-01T00:00:00+00:00"
        with open(os.path.join(self.repo.tickets_dir, t["id"] + ".json"), "w") as f:
            json.dump(t, f)
        self.assertEqual(self.lock(self.chart).returncode, 1)

    def test_go_refuses_a_second_unspent_ticket_for_the_lock(self):
        self.lane("go", "chart-fix", "quiet")
        p = self.run_lane("go", "api-docs", "quiet")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("already has an unspent ticket, for lane chart-fix", p.stderr)
        self.lock(self.chart)  # spends it
        self.lane("go", "api-docs", "quiet")
        (t,) = self.tickets()  # the spent one was pruned
        self.assertEqual(t["lane"], "api-docs")

    def test_go_refusals(self):
        for args, cwd, want in ((["chart-fix", "gate"], None, "takes no tickets"),
                                (["nosuch", "quiet"], None, "no lane nosuch"),
                                (["chart-fix", "quiet", "--ttl", "soon"], None, "--ttl"),
                                (["chart-fix", "quiet", "--ttl", "25h"], None, "up to 24h"),
                                (["chart-fix", "quiet", "--ttl", "1h", "--revoke"], None,
                                 "takes no --ttl"),
                                (["chart-fix", "quiet"], self.chart, "only the lead")):
            with self.subTest(args=args):
                p = self.run_lane("go", *args, cwd=cwd)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn(want, p.stderr)
        self.assertEqual(self.tickets(), [])

    def test_a_writer_worktree_spends_its_session_s_lane_ticket(self):
        wt = os.path.join(self.tmp, "writer-wt")
        self.git("worktree", "add", "-q", "--detach", wt)
        self.hook("lane-identity.sh", {"session_id": "sess-writer", "cwd": self.chart,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.lane("go", "chart-fix", "quiet")
        refused = self.lock(wt)  # no session id: no lane to spend for
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("is no lane", refused.stderr)
        other = self.lock(wt, env={"CLAUDE_CODE_SESSION_ID": "sess-unknown"})
        self.assertEqual(other.returncode, 1, other.stderr)
        p = self.lock(wt, env={"CLAUDE_CODE_SESSION_ID": "sess-writer"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("RAN", p.stdout)
        self.assertEqual(len(self.spent()), 1)

    def test_a_main_checkout_session_s_writer_takes_no_ticket(self):
        # The lead's writer works in a worktree under the main checkout, which is no lane; its
        # session's file says the session runs in the main checkout.
        wt = os.path.join(self.main, ".claude", "worktrees", "agent-x")
        self.git("worktree", "add", "-q", "--detach", wt)
        with open(os.path.join(self.home, ".claude", "sessions", "999999.json"), "w") as f:
            json.dump({"pid": 999999, "sessionId": "sess-lead", "cwd": self.main}, f)
        p = self.lock(wt, env={"CLAUDE_CODE_SESSION_ID": "sess-lead"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("RAN", p.stdout)
        self.assertEqual(self.tickets(), [])

    def hold_from_main(self, secs):
        """A run of lock quiet from the main checkout (no ticket) that holds it secs seconds."""
        holder = subprocess.Popen([sys.executable, LANE, "lock", "quiet", "--", "sleep", str(secs)],
                                  cwd=self.main, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(holder.wait)
        deadline = time.monotonic() + 10
        while "quiet held by" not in self.lane("ls"):
            self.assertLess(time.monotonic(), deadline, "the holder never took the lock")
            time.sleep(0.1)
        return holder

    def waiter(self):
        return subprocess.Popen([sys.executable, LANE, "lock", "quiet", "--", "echo", "RAN"],
                                cwd=self.chart, env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def test_two_runs_that_waited_on_one_ticket_spend_it_once(self):
        self.lane("go", "chart-fix", "quiet")
        holder = self.hold_from_main(3)
        runs = [self.waiter(), self.waiter()]  # both pass the check, then wait
        outs = [r.communicate(timeout=60) for r in runs]
        holder.wait(timeout=30)
        codes = sorted(r.returncode for r in runs)
        self.assertEqual(codes, [0, 1], outs)
        self.assertTrue(any("was spent by another run" in err for _, err in outs), outs)
        self.assertEqual(sum("RAN" in out for out, _ in outs), 1)

    def test_a_ticket_that_runs_out_during_the_wait_is_refused_at_the_acquire(self):
        holder = self.hold_from_main(10)
        # Issued with the lock already held, so the TTL only has to cover the waiter's start.
        self.lane("go", "chart-fix", "quiet", "--ttl", "4s")
        run = self.waiter()
        out, err = run.communicate(timeout=60)
        holder.wait(timeout=30)
        self.assertEqual(run.returncode, 1, err)
        self.assertIn("ran out while this run waited", err)
        self.assertNotIn("RAN", out)
        self.assertEqual(self.spent(), [])

    def test_revoke_withdraws_an_unspent_ticket(self):
        self.lane("go", "chart-fix", "quiet")
        p = self.run_lane("go", "api-docs", "quiet")
        self.assertIn("`lane go chart-fix quiet --revoke`", p.stderr)
        self.assertIn("revoked 1", self.lane("go", "chart-fix", "quiet", "--revoke"))
        self.assertEqual(self.lock(self.chart).returncode, 1)
        self.lane("go", "api-docs", "quiet")

    def test_a_stale_lane_s_ticket_no_longer_holds_the_lock(self):
        self.lane("go", "chart-fix", "quiet")
        shutil.move(self.chart, self.chart + ".moved")
        self.addCleanup(shutil.move, self.chart + ".moved", self.chart)
        self.lane("go", "api-docs", "quiet")

    def test_a_trial_checks_every_ticket_before_it_waits_on_any_lock(self):
        self.lane("init", "--trial-locks", "gate,quiet")
        holder = subprocess.Popen([sys.executable, LANE, "lock", "gate", "--", "sleep", "20"],
                                  cwd=self.main, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.terminate)
        deadline = time.monotonic() + 10
        while "gate held by" not in self.lane("ls"):
            self.assertLess(time.monotonic(), deadline, "the holder never took the lock")
            time.sleep(0.1)
        t0 = time.monotonic()
        # a trial refuses to run outside the sandbox
        p = subprocess.run([sys.executable, LANE, "trial", "--run", "true"], cwd=self.chart,
                           env=dict(self.env, _LANE_TEST_SANDBOXED="1"), capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("lock quiet takes a ticket", p.stderr)
        self.assertNotIn("waiting for lock gate", p.stderr)
        self.assertLess(time.monotonic() - t0, 10)

    def test_a_lane_session_in_the_main_checkout_still_takes_its_lane_s_ticket(self):
        self.hook("lane-identity.sh", {"session_id": "sess-lane", "cwd": self.chart,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        env = {"CLAUDE_CODE_SESSION_ID": "sess-lane"}
        p = self.lock(self.main, env=env)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("lane chart-fix holds no unspent one", p.stderr)
        self.lane("go", "chart-fix", "quiet")
        self.assertIn("RAN", self.lock(self.main, env=env).stdout)
        self.assertEqual(len(self.spent()), 1)

    def test_a_trial_that_gives_up_on_suite_keeps_its_ticket(self):
        self.lane("init", "--locks", "quiet,gate,suite", "--trial-locks", "quiet")
        self.lane("go", "chart-fix", "quiet")
        holder = subprocess.Popen([sys.executable, LANE, "lock", "suite", "--", "sleep", "20"],
                                  cwd=self.main, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.terminate)
        deadline = time.monotonic() + 10
        while "suite held by" not in self.lane("ls"):
            self.assertLess(time.monotonic(), deadline, "the holder never took the lock")
            time.sleep(0.1)
        p = subprocess.run([sys.executable, LANE, "trial", "--wait", "2", "--run", "true"],
                           cwd=self.chart, env=dict(self.env, _LANE_TEST_SANDBOXED="1"),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 75, p.stdout + p.stderr)
        self.assertEqual(self.spent(), [])
        self.assertIn("tickets: lock quiet for lane chart-fix, unspent", self.lane("ls"))

    def test_a_trial_spends_none_of_its_tickets_when_one_ran_out(self):
        self.lane("init", "--locks", "quiet,gate,suite", "--trial-locks", "quiet",
                  "--lock-tickets", "quiet,suite")
        self.lane("go", "chart-fix", "quiet")
        holder = subprocess.Popen([sys.executable, LANE, "lock", "suite", "--", "sleep", "8"],
                                  cwd=self.main, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(holder.wait)
        deadline = time.monotonic() + 10
        while "suite held by" not in self.lane("ls"):
            self.assertLess(time.monotonic(), deadline, "the holder never took the lock")
            time.sleep(0.1)
        self.lane("go", "chart-fix", "suite", "--ttl", "4s")
        p = subprocess.run([sys.executable, LANE, "trial", "--run", "true"], cwd=self.chart,
                           env=dict(self.env, _LANE_TEST_SANDBOXED="1"), capture_output=True,
                           text=True, timeout=60)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("ticket for lock suite ran out while this run waited", p.stderr)
        self.assertEqual(self.spent(), [])

    def test_a_ticket_revoked_during_the_wait_says_so(self):
        # Its own holder, in a session of its own, so the whole group can be ended at once: a
        # signal to `lane lock` alone leaves it holding while its command runs.
        holder = subprocess.Popen([sys.executable, LANE, "lock", "quiet", "--", "sleep", "60"],
                                  cwd=self.main, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(holder.wait)
        self.addCleanup(lambda: holder.poll() is None and os.killpg(holder.pid, signal.SIGTERM))
        deadline = time.monotonic() + 10
        while "quiet held by" not in self.lane("ls"):
            self.assertLess(time.monotonic(), deadline, "the holder never took the lock")
            time.sleep(0.1)
        self.lane("go", "chart-fix", "quiet")
        log = os.path.join(self.tmp, "waiter.err")
        with open(log, "w") as err_f:
            run = subprocess.Popen([sys.executable, LANE, "lock", "quiet", "--", "echo", "RAN"],
                                   cwd=self.chart, env=self.env, stdout=subprocess.PIPE,
                                   stderr=err_f, text=True)
        deadline = time.monotonic() + 20
        while "waiting for lock quiet" not in self.read(log):  # past its check, in the wait
            self.assertLess(time.monotonic(), deadline, self.read(log))
            time.sleep(0.1)
        self.lane("go", "chart-fix", "quiet", "--revoke")
        os.killpg(holder.pid, signal.SIGTERM)  # the sleep and its `lane lock`: the lock goes
        out, _ = run.communicate(timeout=60)
        err = self.read(log)
        self.assertEqual(run.returncode, 1, err)
        self.assertIn("was revoked, or ran out and was cleared", err)
        self.assertNotIn("RAN", out)

    def test_the_spend_waits_for_the_lanes_lock(self):
        # Check and mark run under the lanes lock `lane go` takes, so a revoke or a second
        # spend can't land between them: while the test holds that lock, a run whose named lock
        # is free waits before it spends.
        self.lane("go", "chart-fix", "quiet")
        with lanelib.lock(self.repo):
            run = self.waiter()
            time.sleep(2)
            self.assertIsNone(run.poll(), "the run went on without the lanes lock")
            self.assertEqual(self.spent(), [])
        out, err = run.communicate(timeout=60)
        self.assertEqual(run.returncode, 0, err)
        self.assertIn("RAN", out)
        self.assertEqual(len(self.spent()), 1)
