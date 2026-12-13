"""`lane lock`'s queue and shared mode: runs go in arrival order, `--shared` holders of a lock
in `shared-locks` run together up to its cap, and an exclusive waiter keeps later shared ones
out. A killed, timed-out or stopped waiter never wedges the queue. Each run is a real `lane
lock` process; the commands log their start and end to one file, which gives the order."""
import contextlib
import fcntl
import glob
import os
import signal
import subprocess
import sys
import time

from _fixture import LanesRepo, LANE

# A locked command: logs "<tag> start", waits for each file named after it (a release file the
# test touches, or another run's start in the log), then logs "<tag> end".
RUN = """import os, sys, time
log, tag, *waits = sys.argv[1:]
def put(line):
    with open(log, "a") as f:
        f.write(line + "\\n")
put(tag + " start")
deadline = time.monotonic() + 60
for w in waits:
    kind, _, what = w.partition(":")
    while not (os.path.exists(what) if kind == "file" else
               os.path.exists(log) and what + " start" in open(log).read()):
        if time.monotonic() > deadline:
            put(tag + " timeout")
            sys.exit(3)
        time.sleep(0.02)
put(tag + " end")
"""


class LockQueue(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("init", "--locks", "gate,quiet,suite", "--shared-locks", "gate,quiet=2")
        self.log = os.path.join(self.tmp, "order.log")
        self.script = os.path.join(self.tmp, "run.py")
        self.write(self.script, RUN)
        self.procs = []
        self.addCleanup(self.reap)

    def reap(self):
        for p in self.procs:
            if p.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    p.kill()
            p.wait(10)

    def test_a_fifo_at_the_lock_or_its_mutex_is_refused(self):
        # LR8: a fifo at either name is refused.
        mutex = os.path.join(self.common, "lanes", "_locks", ".queue", "gate", ".mutex")
        for path in (self.lock_file(), mutex):
            with self.subTest(path=path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(path)
                os.mkfifo(path)
                try:
                    p = self.run_lane("lock", "gate", "--wait", "0", "--", "true")
                finally:
                    os.unlink(path)
                self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn("not a regular file", p.stderr)

    def lock_file(self, name="gate"):
        return os.path.join(self.common, "lanes", "_locks", name)

    def queued(self, name="gate"):
        return sorted(glob.glob(os.path.join(self.common, "lanes", "_locks", ".queue", name,
                                             "t-*")))

    def release(self, tag):
        self.write(os.path.join(self.tmp, f"rel-{tag}"), "")

    def start(self, tag, *opts, name="gate", until=(), after=(), cwd=None, env=None,
              group=False):
        """`lane lock <name> <opts> -- <RUN tag>` in the background. until: tags whose release
        file it waits for; after: tags whose start it waits to see in the log."""
        waits = [f"file:{os.path.join(self.tmp, 'rel-' + t)}" for t in until] + \
                [f"log:{t}" for t in after]
        # The tag leads the command, since a holder line keeps only its first 120 chars.
        p = subprocess.Popen([sys.executable, LANE, "lock", name, *opts, "--", "env",
                              f"LQ_TAG={tag}", sys.executable, "-I", self.script, self.log, tag,
                              *waits],
                             cwd=cwd or self.main, env=dict(self.env, **(env or {})),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=group)
        self.procs.append(p)
        return p

    def lines(self):
        return self.read(self.log).splitlines() if os.path.exists(self.log) else []

    def wait_for(self, cond, what, timeout=20):
        deadline = time.monotonic() + timeout
        while not cond():
            if time.monotonic() > deadline:
                self.fail(f"timed out waiting for {what}; log: {self.lines()}")
            time.sleep(0.02)

    def started(self, tag):
        self.wait_for(lambda: f"{tag} start" in self.lines(), f"{tag} to start")

    def queue_len(self, n, name="gate"):
        self.wait_for(lambda: len(self.queued(name)) == n, f"{n} queued on {name}")

    def finish(self, *procs):
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, out + err)

    def test_waiters_run_in_arrival_order(self):
        h = self.start("H", until=["H"])
        self.started("H")
        runs = []
        for i, tag in enumerate("ABC", 1):
            runs.append(self.start(tag))
            self.queue_len(i)
        self.release("H")
        runs.append(self.start("D"))  # arrives as H lets go: still behind A, B and C
        self.finish(h, *runs)
        self.assertEqual(self.lines(), ["H start", "H end", "A start", "A end", "B start",
                                        "B end", "C start", "C end", "D start", "D end"])
        self.assertEqual(self.queued(), [])

    def test_shared_holders_run_together(self):
        # Each waits for the other's start: run one at a time, the first would time out.
        a = self.start("A", "--shared", after=["B"])
        b = self.start("B", "--shared", after=["A"])
        self.finish(a, b)
        self.assertNotIn("A timeout", self.lines())

    def test_an_exclusive_waiter_keeps_later_shared_takers_out(self):
        s1 = self.start("S1", "--shared", until=["S1"])
        self.started("S1")
        x = self.start("X")
        self.queue_len(1)
        s2 = self.start("S2", "--shared")
        self.queue_len(2)
        time.sleep(0.5)
        self.assertNotIn("S2 start", self.lines())  # a plain shared flock would have let it in
        self.release("S1")
        self.finish(s1, x, s2)
        self.assertEqual(self.lines(), ["S1 start", "S1 end", "X start", "X end", "S2 start",
                                        "S2 end"])

    def test_the_cap_holds_shared_runs_to_its_count(self):
        s1 = self.start("S1", "--shared", name="quiet", until=["S1"])
        s2 = self.start("S2", "--shared", name="quiet", until=["S2"])
        self.started("S1")
        self.started("S2")
        s3 = self.start("S3", "--shared", name="quiet")
        self.queue_len(1, "quiet")
        time.sleep(0.5)
        self.assertNotIn("S3 start", self.lines())
        self.release("S1")
        self.wait_for(lambda: "S3 end" in self.lines(), "S3 to run beside S2")
        self.assertNotIn("S2 end", self.lines())
        self.release("S2")
        self.finish(s1, s2, s3)

    def test_under_a_cap_shared_waiters_take_freed_slots_in_arrival_order(self):
        sa = self.start("Sa", "--shared", name="quiet", until=["Sa"])
        sb = self.start("Sb", "--shared", name="quiet", until=["Sb"])
        self.started("Sa")
        self.started("Sb")
        s1 = self.start("S1", "--shared", name="quiet", until=["S1"])
        self.queue_len(1, "quiet")
        s2 = self.start("S2", "--shared", name="quiet")
        self.queue_len(2, "quiet")
        self.release("Sa")  # one slot frees: S1's, though S2 may poll first
        self.started("S1")
        time.sleep(0.5)
        self.assertNotIn("S2 start", self.lines())
        self.release("Sb")
        self.release("S1")
        self.finish(sa, sb, s1, s2)

    def test_a_killed_waiter_or_holder_never_wedges_the_queue(self):
        h = self.start("H", until=["H"], group=True)
        self.started("H")
        a = self.start("A")
        self.queue_len(1)
        b = self.start("B", until=["B"], group=True)
        self.queue_len(2)
        a.kill()
        a.wait(10)
        self.release("H")
        self.started("B")
        self.assertNotIn("A start", self.lines())
        c = self.start("C")
        self.queue_len(1)
        os.killpg(b.pid, signal.SIGKILL)  # the holder and its command, as a tree kill does
        b.wait(10)
        self.finish(h, c)
        self.assertIn("C end", self.lines())
        self.assertEqual(self.queued(), [])
        # The dead run's files are gone: only the queue's mutex is left.
        self.assertEqual(os.listdir(os.path.join(self.common, "lanes", "_locks", ".queue",
                                                 "gate")), [".mutex"])

    def test_a_wait_that_runs_out_leaves_the_queue(self):
        h = self.start("H", until=["H"])
        self.started("H")
        p = self.run_lane("lock", "gate", "--wait", "1", "--", "true")
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertIn("gave up on lock gate after 1s: held by main", p.stderr)
        self.assertEqual(self.queued(), [])
        self.release("H")
        self.finish(h)
        t0 = time.monotonic()
        self.assertEqual(self.run_lane("lock", "gate", "--wait", "0", "--", "true").returncode, 0)
        self.assertLess(time.monotonic() - t0, 10)

    def test_a_stopped_waiter_is_passed_over_and_keeps_its_place(self):
        env = {"_LANE_TEST_QUEUE_IDLE": "1"}
        h = self.start("H", until=["H"], env=env)
        self.started("H")
        a = self.start("A", env=env)
        self.queue_len(1)
        self.stop(a.pid)
        b = self.start("B", until=["B"], env=env)
        self.queue_len(2)
        c = self.start("C", env=env)
        self.queue_len(3)
        self.release("H")
        self.started("B")  # A, stopped at the head, is passed over
        self.cont(a.pid)
        self.release("B")
        self.finish(h, a, b, c)
        self.assertEqual(self.lines(), ["H start", "H end", "B start", "B end", "A start",
                                        "A end", "C start", "C end"])

    def test_a_raw_flock_still_excludes(self):
        # A `lane` from before the queue (or anything holding the file's flock) still holds.
        os.makedirs(os.path.dirname(self.lock_file()), exist_ok=True)
        fd = os.open(self.lock_file(), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        for opts in ([], ["--shared"]):
            with self.subTest(opts=opts):
                p = self.run_lane("lock", "gate", *opts, "--wait", "0.5", "--", "true")
                self.assertEqual(p.returncode, 75, p.stderr)
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(self.run_lane("lock", "gate", "--wait", "0", "--", "true").returncode, 0)

    def test_nesting(self):
        lane = [sys.executable, LANE, "lock"]
        p = self.run_lane("lock", "gate", "--shared", "--", *lane, "gate", "--", "echo", "IN")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("IN", p.stdout)
        self.assertIn("lock gate is held shared by a command this one runs under", p.stderr)
        for inner in (["gate", "--shared"], ["quiet"]):
            with self.subTest(inner=inner):
                p = self.run_lane("lock", "gate", "--shared", "--", *lane, *inner, "--", "sh",
                                  "-c", "echo IN $LANE_LOCKS_HELD")
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertRegex(p.stdout, r"IN .*/gate@\d+:\d+")  # the heavy guard's hold
        # An exclusive outer hold lets a shared inner take run under it.
        p = self.run_lane("lock", "gate", "--", *lane, "gate", "--shared", "--", "echo", "IN")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("IN", p.stdout)

    def test_ls_names_shared_holders_and_the_queue(self):
        s1 = self.start("S1", "--shared", until=["S1"])
        s2 = self.start("S2", "--shared", until=["S2"])
        self.started("S1")
        self.started("S2")
        x = self.start("X")
        self.queue_len(1)
        s3 = self.start("S3", "--shared")
        self.queue_len(2)
        board = self.lane("ls")
        shared = [ln for ln in board.splitlines() if ln.startswith("locks: gate shared by main")]
        self.assertEqual(len(shared), 2, board)
        self.assertNotIn("locks: gate held by", board)
        self.assertRegex(board, r"locks: gate queue: 1\. exclusive main since \S+: env "
                                r"LQ_TAG=X .*; 2\. shared main since \S+: env LQ_TAG=S3 ")
        self.release("S1")
        self.release("S2")
        self.finish(s1, s2, x, s3)
        self.assertNotIn("locks:", self.lane("ls"))

    def test_a_planted_link_never_reaches_the_board(self):
        away = os.path.join(self.tmp, "away")
        files = [os.path.join(away, "gate", f) for f in ("h-x", "t-000000000001-ex-x")]
        for f in files:
            self.write(f, "000000000000\nSECRET\n")
        hold = []  # live owners, so a scan that followed the link would list them
        for f in files:
            hold.append(os.open(f, os.O_RDONLY))
            self.addCleanup(os.close, hold[-1])
            fcntl.flock(hold[-1], fcntl.LOCK_EX)
        queue = os.path.join(self.common, "lanes", "_locks", ".queue")
        os.makedirs(os.path.dirname(queue), exist_ok=True)
        for link, target in ((queue, away), (os.path.join(queue, "gate"),
                                              os.path.join(away, "gate"))):
            with self.subTest(link=link):
                os.makedirs(os.path.dirname(link), exist_ok=True)
                os.symlink(target, link)
                try:
                    board = self.lane("ls")
                    self.assertNotIn("SECRET", board)
                    self.assertNotIn("locks:", board)
                    p = self.run_lane("lock", "gate", "--wait", "0", "--", "true")
                    self.assertEqual(p.returncode, 1, p.stderr)  # it refuses, naming the dir
                    self.assertIn("is no plain directory", p.stderr)
                finally:
                    os.unlink(link)

    def test_a_dead_holder_s_line_never_names_the_blocker(self):
        os.makedirs(os.path.dirname(self.lock_file()), exist_ok=True)
        self.write(self.lock_file(), "ghost since 2026-11-30T00:00:00+00:00: killed run\n")
        s1 = self.start("S1", "--shared", until=["S1"])
        self.started("S1")
        p = self.run_lane("lock", "gate", "--wait", "0.5", "--", "true")
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertNotIn("ghost", p.stderr)
        self.assertIn("held shared by main since", p.stderr)
        self.assertNotIn("ghost", self.lane("ls"))
        self.release("S1")
        self.finish(s1)

    def test_a_bad_shared_locks_entry_keeps_the_board_s_lock_lines(self):
        (cfg,) = self.config_files()
        text = self.read(cfg)
        self.write(cfg, text.replace('"gate,quiet=2"', '"gate,quiet=0"'))
        self.assertIn("quiet=0", self.read(cfg))
        os.makedirs(os.path.dirname(self.lock_file()), exist_ok=True)
        fd = os.open(self.lock_file(), os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.pwrite(fd, b"main since 2026-11-30T00:00:00+00:00: held\n", 0)
        p = self.run_lane("ls")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("locks: gate held by main", p.stdout)
        self.assertIn("quiet=0", p.stderr)

    def test_shared_takes_only_a_listed_lock(self):
        p = self.run_lane("lock", "suite", "--shared", "--", "true")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("lock suite can't be taken --shared", p.stderr)
        self.assertIn("lane init --shared-locks", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.common, "lanes", "_locks", ".queue",
                                                     "suite")))

    def test_init_checks_the_shared_locks(self):
        for args in (["--shared-locks", "nolock"], ["--shared-locks", "gate=0"],
                     ["--shared-locks", "gate=x"], ["--shared-locks", "gate=2,gate"],
                     ["--locks", "quiet,suite"]):
            with self.subTest(args=args):
                p = self.run_lane("init", *args)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        out = self.lane("init", "--shared-locks", "")
        self.assertNotIn("shared-locks", out)


class TicketedShared(LanesRepo):
    def test_a_shared_take_of_a_ticketed_lock_needs_and_spends_a_ticket(self):
        self.lane("init", "--locks", "quiet", "--shared-locks", "quiet",
                  "--lock-tickets", "quiet")
        self.lane("new", "chart-fix")
        chart = self.lane_path("chart-fix")
        p = self.run_lane("lock", "quiet", "--shared", "--", "echo", "RAN", cwd=chart)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn("`lane go chart-fix quiet`", p.stderr)
        self.lane("go", "chart-fix", "quiet")
        p = self.run_lane("lock", "quiet", "--shared", "--", "echo", "RAN", cwd=chart)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("RAN", p.stdout)
        p = self.run_lane("lock", "quiet", "--shared", "--", "echo", "RAN", cwd=chart)
        self.assertEqual(p.returncode, 1, p.stderr)
