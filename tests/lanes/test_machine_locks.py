"""Machine locks: the locks every repo's lanes on one machine share. Two fixture repos under one
HOME and state dir map their own locks onto them (`lane init --machine-map`), and their runs
queue against each other in arrival order, share up to the machine's cap, and never wedge.
Each run is a real `lane lock` process logging its start and end to one file, as in
test_lock_queue."""
import contextlib
import glob
import os
import signal
import subprocess
import sys
import time

from _fixture import LanesRepo, LANE
from test_cli import load_lane_script
from test_lock_queue import RUN

import lanelib


class MachineLocks(LanesRepo):
    def setUp(self):
        super().setUp()
        self.other = self.make_repo("other")
        self.lane("init", "--machine-locks", "quiet,suite", "--machine-shared-locks", "quiet=2")
        # Repo a (the fixture's, `proj`): its trial-style `suite` holds machine quiet shared and
        # machine suite; its `quiet` and `gate` take machine quiet in the run's mode.
        self.lane("init", "--locks", "gate,quiet,suite", "--shared-locks", "quiet",
                  "--machine-map", "suite=quiet:shared+suite,quiet=quiet,gate=quiet")
        # Repo b (`other`): `gate` is an untimed load, always shared on machine quiet.
        self.lane("init", "--locks", "gate,quiet,suite", "--shared-locks", "quiet=2",
                  "--machine-map", "quiet=quiet,suite=suite,gate=quiet:shared",
                  cwd=self.other)
        self.log = os.path.join(self.tmp, "order.log")
        self.script = os.path.join(self.tmp, "run.py")
        self.write(self.script, RUN)
        self.procs = []
        self.addCleanup(self.reap)

    def make_repo(self, name):
        origin = os.path.join(self.tmp, f"{name}.git")
        main = os.path.join(self.tmp, name)
        self.git("init", "-q", "--bare", "-b", "main", origin, cwd=self.tmp)
        self.git("clone", "-q", origin, main, cwd=self.tmp)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", cwd=main)
        self.commit("README.md", "hello\n", cwd=main)
        self.git("push", "-q", "origin", "main", cwd=main)
        self.lane("init", "--root", os.path.join(self.tmp, f"{name}-lanes"), cwd=main)
        return main

    def config_of(self, main):
        return lanelib.Repo(main, os.path.join(main, ".git")).config_path

    def reap(self):
        for p in self.procs:
            if p.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    p.kill()
            p.wait(10)

    @property
    def machine_dir(self):
        return os.path.join(self.home, ".cache", "claude-sandbox", "lane-locks")

    @property
    def machine_config(self):
        return os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lanes-machine.toml")

    def queued(self, name):
        return sorted(glob.glob(os.path.join(self.machine_dir, ".queue", name, "t-*")))

    def queue_len(self, n, name):
        self.wait_for(lambda: len(self.queued(name)) == n, f"{n} queued on machine {name}")

    def release(self, tag):
        self.write(os.path.join(self.tmp, f"rel-{tag}"), "")

    def start(self, tag, name, *opts, repo=None, until=(), after=(), group=False):
        """`lane lock <name> <opts> -- <RUN tag>` in the background, from repo (default a)."""
        waits = [f"file:{os.path.join(self.tmp, 'rel-' + t)}" for t in until] + \
                [f"log:{t}" for t in after]
        p = subprocess.Popen([sys.executable, LANE, "lock", name, *opts, "--", "env",
                              f"LQ_TAG={tag}", sys.executable, "-I", self.script, self.log, tag,
                              *waits],
                             cwd=repo or self.main, env=self.env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=group)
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

    def finish(self, *procs):
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, out + err)

    def before(self, first, then):
        lines = self.lines()
        self.assertLess(lines.index(first), lines.index(then), lines)

    # ---- config --------------------------------------------------------------------------

    def test_init_writes_the_machine_config_and_a_normal_map(self):
        text = self.read(self.machine_config)
        self.assertIn('locks = "quiet,suite"', text)
        self.assertIn('shared-locks = "quiet=2"', text)
        # Targets sort into the machine's nesting order, spaces dropped.
        self.lane("init", "--machine-map", " suite = suite + quiet:shared ")
        cfg = self.read(self.config_of(self.main))
        self.assertIn('machine-map = "suite=quiet:shared+suite"', cfg)

    def test_init_refuses_a_map_the_machine_config_doesn_t_back(self):
        before = (self.read(self.machine_config), sorted(map(self.read, self.config_files())))
        for args, why in [
            (["--machine-map", "suite=nope"], "machine lock config doesn't list"),
            (["--machine-map", "nolock=quiet"], "its locks don't"),
            (["--machine-map", "suite=suite:shared"], "shared-locks doesn't name"),
            (["--machine-map", "suite"], "wants LOCK=MACHINE"),
            (["--machine-map", "suite=quiet:excl"], "wants `:shared`"),
            (["--machine-map", "suite=quiet+quiet"], "names machine lock quiet twice"),
            (["--machine-shared-locks", "nope"], "machine lock config's shared-locks names nope"),
            (["--machine-locks", "suite"], "names quiet, which its locks don't"),  # drops quiet
        ]:
            with self.subTest(args=args):
                p = self.run_lane("init", *args)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn(why, p.stderr)
        self.assertEqual(before, (self.read(self.machine_config),
                                  sorted(map(self.read, self.config_files()))))

    def test_init_from_one_repo_warns_of_maps_it_breaks_in_another(self):
        # b drops its forced-shared target and the machine's shared quiet: a's `quiet:shared`
        # loses its backing (a warning naming a's config), and b's own shared quiet lock now
        # maps to an unshared machine lock (a warning too).
        p = self.run_lane("init", "--machine-map", "quiet=quiet,suite=suite",
                          "--machine-shared-locks", "", cwd=self.other)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(f"{self.config_of(self.main)}: the lanes config's machine-map takes "
                      "machine lock quiet shared", p.stderr)
        self.assertIn("lock quiet is in shared-locks, but its --shared runs refuse", p.stderr)
        p = self.run_lane("lock", "suite", "--", "echo", "RAN")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("RAN", p.stdout)

    def test_a_broken_machine_config_fails_closed_only_where_mapped(self):
        self.lane("init", "--machine-map", "")
        self.write(self.machine_config, "locks = [broken\n")
        self.lane("init", "--cap", "6")  # an unmapped repo's init never reads it
        self.lane("lock", "gate", "--", "true")  # nor its locks
        self.assertFalse(os.path.exists(self.machine_dir))
        p = self.run_lane("lock", "suite", "--", "echo", "RAN", cwd=self.other)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("RAN", p.stdout)
        self.assertIn("won't parse", p.stderr)
        self.assertIn("machine: config refused", self.run_lane("ls", cwd=self.other).stdout)
        p = self.run_lane("init", "--machine-locks", "quiet,suite", "--machine-shared-locks",
                          "quiet=2", cwd=self.other)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("starting it afresh", p.stderr)
        self.lane("lock", "suite", "--", "true", cwd=self.other)

    # ---- queueing across repos -----------------------------------------------------------

    def test_runs_from_two_repos_queue_in_arrival_order(self):
        h = self.start("H", "suite", until=["H"])
        self.started("H")
        b = self.start("B", "suite", repo=self.other)
        self.queue_len(1, "suite")
        a2 = self.start("A2", "suite")  # queues on repo a's own suite first, behind H
        time.sleep(0.3)
        self.release("H")
        self.finish(h, b, a2)
        self.assertEqual(self.lines(), ["H start", "H end", "B start", "B end", "A2 start",
                                        "A2 end"])
        self.assertEqual(self.queued("suite"), [])

    def test_a_trial_style_hold_shares_quiet_with_untimed_runs_and_keeps_timed_ones_out(self):
        # a's suite holds machine quiet shared: b's gate (quiet, always shared) runs beside it,
        # each waiting for the other's start; b's timed quiet run (exclusive) waits for both.
        a = self.start("A", "suite", until=["A"], after=["G"])
        g = self.start("G", "gate", repo=self.other, after=["A"])
        self.started("A")
        self.started("G")
        t = self.start("T", "quiet", repo=self.other)
        self.queue_len(1, "quiet")
        self.release("A")
        self.finish(a, g, t)
        self.assertNotIn("A timeout", self.lines())
        self.before("A end", "T start")
        self.before("G end", "T start")

    def test_the_machine_cap_and_an_exclusive_waiter_hold_across_repos(self):
        s1 = self.start("S1", "quiet", "--shared", until=["S1"], after=["S2"])
        s2 = self.start("S2", "quiet", "--shared", repo=self.other, until=["S2"], after=["S1"])
        self.started("S1")
        self.started("S2")
        x = self.start("X", "gate")  # a's gate: machine quiet, exclusive
        self.queue_len(1, "quiet")
        late = self.start("L", "gate", repo=self.other)  # b's gate: machine quiet, shared
        self.queue_len(2, "quiet")
        self.release("S1")
        self.release("S2")
        self.finish(s1, s2, x, late)
        self.before("S1 end", "X start")
        self.before("S2 end", "X start")
        self.before("X end", "L start")  # the later shared taker never jumped the exclusive one

    def test_a_killed_waiter_or_holder_never_wedges_the_machine_queue(self):
        h = self.start("H", "suite", until=["H"], group=True)
        self.started("H")
        w = self.start("W", "suite", repo=self.other)
        self.queue_len(1, "suite")
        w.kill()
        w.wait(10)
        b = self.start("B", "suite", repo=self.other, until=["B"], group=True)
        self.queue_len(1, "suite")
        self.release("H")
        self.started("B")
        self.assertNotIn("W start", self.lines())
        c = self.start("C", "suite")
        self.queue_len(1, "suite")
        os.killpg(b.pid, signal.SIGKILL)  # the holder and its command, as a tree kill does
        b.wait(10)
        self.finish(h, c)
        self.assertIn("C end", self.lines())
        self.assertEqual(sorted(os.listdir(os.path.join(self.machine_dir, ".queue", "suite"))),
                         [".mutex"])

    def test_a_wait_covers_both_locks_and_leaves_both_queues(self):
        h = self.start("H", "suite", until=["H"])
        self.started("H")
        p = self.run_lane("lock", "suite", "--wait", "1", "--", "echo", "RAN", cwd=self.other)
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertNotIn("RAN", p.stdout)
        self.assertIn("gave up on machine lock suite", p.stderr)
        self.assertIn("held by proj main since", p.stderr)
        self.assertEqual(self.queued("suite"), [])
        repo_queue = os.path.join(self.other, ".git", "lanes", "_locks", ".queue", "suite")
        self.assertEqual(glob.glob(os.path.join(repo_queue, "t-*")), [])
        self.assertNotIn("locks: suite held", self.run_lane("ls", cwd=self.other).stdout)
        self.release("H")
        self.finish(h)
        self.lane("lock", "suite", "--wait", "0", "--", "true", cwd=self.other)

    # ---- nesting -------------------------------------------------------------------------

    def test_nesting(self):
        lane = [sys.executable, LANE, "lock"]
        p = self.run_lane("lock", "suite", "--", *lane, "suite", "--", "sh", "-c",
                          "echo IN $LANE_LOCKS_HELD")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"IN .*machine-[0-9a-f]{12}/quiet@\d+:\d+.*machine-[0-9a-f]{12}/suite@\d+:\d+")
        # a's gate takes machine quiet exclusively, under a's suite's shared hold of it.
        p = self.run_lane("lock", "suite", "--", *lane, "gate", "--", "echo", "IN")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("IN", p.stdout)
        self.assertIn("takes machine lock quiet exclusively, and a command this one runs under "
                      "holds it shared", p.stderr)
        # b's quiet under b's suite: machine quiet comes before suite in the nesting order.
        p = self.run_lane("lock", "suite", "--", *lane, "quiet", "--", "echo", "IN",
                          cwd=self.other)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("IN", p.stdout)
        self.assertIn("comes after it in the machine's nesting order", p.stderr)
        # The right order runs: b's gate (quiet, shared) then, inside it, b's suite.
        p = self.run_lane("lock", "gate", "--", *lane, "suite", "--", "echo", "IN",
                          cwd=self.other)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("IN", p.stdout)

    def test_a_trial_s_locks_are_checked_together_before_any_wait(self):
        lane = load_lane_script()
        repo = lanelib.Repo(self.other, os.path.join(self.other, ".git"))
        planned = {}
        self.assertEqual(lane.machine_takes(repo, "suite", False, planned),
                         [lane.MachineTake("suite", False, 0)])
        with self.assertRaisesRegex(lane.LaneError, "nesting order"):
            lane.machine_takes(repo, "quiet", False, planned)

    # ---- the board -----------------------------------------------------------------------

    def test_ls_names_holders_from_every_repo(self):
        h = self.start("H", "suite", until=["H"])
        self.started("H")
        w = self.start("W", "quiet", repo=self.other)
        self.queue_len(1, "quiet")
        board = self.lane("ls", cwd=self.other)
        self.assertRegex(board, r"machine: quiet shared by proj main since \S+: .*LQ_TAG=H.* "
                                r"\(cap 2\)")
        self.assertRegex(board, r"machine: suite held by proj main since \S+: .*LQ_TAG=H")
        self.assertRegex(board, r"machine: quiet queue: 1\. exclusive other main since")
        self.release("H")
        self.finish(h, w)
        self.assertNotIn("machine:", self.lane("ls"))

    def test_a_repo_with_no_map_never_touches_the_machine_dir(self):
        third = self.make_repo("third")
        self.lane("init", "--locks", "suite", cwd=third)
        self.lane("lock", "suite", "--", "true", cwd=third)
        self.assertFalse(os.path.exists(self.machine_dir))
