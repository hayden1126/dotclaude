"""skills/lanes/scripts/lane's cross-device coordination (PR 3a): each device publishes its lanes
to its own branch, device/<name>, of a private coordination repo; `lane sync` fetches every
device's branch into a local copy no lane can write (verified/coord.git) and pushes only its own,
never forced; `lane ls` shows the other devices' lanes offline, `lane new` defaults to lane/<id>
in a repo opted in with --push-ok and refuses an id another device holds or a lane/<id> origin
already has; `lane trial --remote <id>` merges another device's lane/<id> as last fetched.

Two devices are two home dirs (each with its own state dir and stores) and two clones of one
origin; the coordination repo is a local bare repo."""
import json
import os
import shutil
import subprocess
import sys

from unittest import mock

import test_cross_lane  # by module: a class imported by name would have its tests collected here
import test_park
from _fixture import LANE, STORE_RULES
from test_cli import load_lane_script


class Device:
    """A second machine: its own home (settings rules, state dir, stores) and clone."""

    def __init__(self, test, name, person):
        self.name = name
        home = os.path.join(test.tmp, f"home-{name}")
        os.makedirs(os.path.join(home, ".claude", "sessions"))
        with open(os.path.join(home, ".claude", "settings.json"), "w") as f:
            json.dump(STORE_RULES, f)
        self.env = dict(test.env, HOME=home, XDG_STATE_HOME=os.path.join(home, ".local", "state"))
        self.main = os.path.join(test.tmp, f"proj-{name}")
        self.root = os.path.join(test.tmp, f"proj-{name}-lanes")
        test.git("clone", "-q", test.origin, self.main, cwd=test.tmp)
        self.test = test
        self.lane("init", "--root", self.root, "--push-ok", "--device", name, "--person", person,
                  "--coord-repo", test.coord_url)

    def run_lane(self, *args, cwd=None):
        return subprocess.run([sys.executable, LANE, *args], cwd=cwd or self.main, env=self.env,
                              capture_output=True, text=True, timeout=60)

    def lane(self, *args, cwd=None):
        p = self.run_lane(*args, cwd=cwd)
        self.test.assertEqual(p.returncode, 0, f"{self.name}: lane {' '.join(args)}: "
                                                f"{p.stdout}{p.stderr}")
        return p.stdout + p.stderr


class CoordBase(test_cross_lane.LaneWork):
    """This checkout is device pc; coord.git, a local bare repo, is the coordination repo."""

    def setUp(self):
        super().setUp()
        self.coord = os.path.join(self.tmp, "coord.git")
        self.git("init", "-q", "--bare", "-b", "main", self.coord, cwd=self.tmp)
        self.coord_url = "file://" + self.coord

    def join(self, device="pc", person="Hayden"):
        self.lane("init", "--push-ok", "--device", device, "--person", person,
                  "--coord-repo", self.coord_url)

    def ledger(self, device):
        """The one project file on device/<device> in the coordination repo, parsed."""
        names = self.git("--git-dir", self.coord, "ls-tree", "-r", "--name-only",
                         f"refs/heads/device/{device}").split()
        self.assertEqual(len(names), 1, names)
        self.assertTrue(names[0].startswith("projects/") and names[0].endswith(".json"), names)
        return json.loads(self.git("--git-dir", self.coord, "show",
                                   f"refs/heads/device/{device}:{names[0]}"))

    def ids(self, device):
        return [x["id"] for x in self.ledger(device)["lanes"]]

    def store(self):
        return os.path.join(self.home, ".local", "state", "dotclaude", "verified", "coord.git")


class NoCoordRepo(CoordBase):
    def test_without_a_coord_repo_nothing_changes(self):
        self.lane("init", "--push-ok")
        out = self.lane("new", "alpha")
        self.assertNotIn("coord", out)
        self.assertEqual(self.lane_json("alpha")["branch"], "lane/alpha")
        self.assertFalse(os.path.exists(self.store()))
        self.assertNotIn("coord:", self.lane("ls"))
        p = self.run_lane("sync")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("lane init --coord-repo", p.stderr)

    def test_the_branch_stays_the_id_without_push_ok(self):
        self.lane("init", "--device", "pc", "--coord-repo", self.coord_url)
        self.lane("new", "alpha")
        self.assertEqual(self.lane_json("alpha")["branch"], "alpha")

    def test_init_refuses_a_bad_device_name_or_url(self):
        for args in (["--device", "PC 1"], ["--device=-x"], ["--coord-repo=-uhttp://x"],
                     ["--coord-repo", "ext::sh -c x"], ["--person", "a\nb"]):
            p = self.run_lane("init", *args)
            self.assertEqual(p.returncode, 1, f"{args}: {p.stdout}{p.stderr}")


class Sync(CoordBase):
    def test_new_and_done_publish_this_devices_lanes(self):
        self.join()
        out = self.lane("new", "alpha")
        self.assertIn("coord: published", out)
        rec = self.ledger("pc")
        self.assertEqual((rec["device"], rec["person"]), ("pc", "Hayden"))
        self.assertEqual([(x["id"], x["branch"]) for x in rec["lanes"]], [("alpha", "lane/alpha")])
        self.lane("new", "beta")
        self.assertEqual(self.ids("pc"), ["alpha", "beta"])
        self.lane("done", "beta", "--abandon")
        self.assertEqual(self.ids("pc"), ["alpha"])
        # Each publish is a fast-forward of the last: a straight line of commits.
        log = self.git("--git-dir", self.coord, "rev-list", "--parents", "refs/heads/device/pc")
        self.assertEqual([len(line.split()) for line in log.splitlines()], [2, 2, 1])

    def test_an_unchanged_ledger_pushes_nothing(self):
        self.join()
        self.lane("new", "alpha")
        tip = self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/pc")
        self.assertIn("already lists", self.lane("sync"))
        self.assertEqual(self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/pc"),
                         tip)

    def test_a_planted_store_config_is_never_used(self):
        # A config written while the store rules were off (fsmonitor, sshCommand, a credential
        # helper) would run on every sandbox-off sync: each sync starts from a fresh store.
        self.join()
        self.lane("sync")
        marker = os.path.join(self.tmp, "ran")
        with open(os.path.join(self.store(), "config"), "a") as f:
            f.write(f"[core]\n\tfsmonitor = touch {marker}\n")
        self.lane("sync")
        self.lane("new", "alpha")
        self.assertFalse(os.path.exists(marker))
        self.assertNotIn("fsmonitor", self.read(os.path.join(self.store(), "config")))

    def test_leaving_push_ok_empties_the_ledger_at_the_next_sync(self):
        self.join()
        self.lane("new", "alpha")
        self.lane("init", "--no-push-ok")
        self.lane("sync")
        self.assertEqual(self.ids("pc"), [])

    def test_the_salt_is_made_once_and_kept(self):
        self.join()
        self.lane("new", "alpha")
        salt = os.path.join(os.path.dirname(self.store()), "coord.salt")
        first = self.read(salt)
        self.assertRegex(first, r"^[0-9a-f]{32}$")
        self.assertEqual(os.stat(salt).st_mode & 0o777, 0o600)
        checkout = self.ledger("pc")["checkout"]
        self.lane("sync")
        self.assertEqual((self.read(salt), self.ledger("pc")["checkout"]), (first, checkout))

    def test_a_repo_never_opted_in_publishes_nothing(self):
        self.lane("init", "--device", "pc", "--coord-repo", self.coord_url)
        self.lane("new", "alpha")
        self.lane("sync")
        self.assertEqual(self.git("--git-dir", self.coord, "for-each-ref", "refs/heads/device/"),
                         "")

    def test_another_clone_never_empties_this_ones_ledger(self):
        # Two clones of one origin on one device: each its own lanes registry, one project key.
        self.join()
        self.lane("new", "alpha")
        other = os.path.join(self.tmp, "proj-b")
        self.git("clone", "-q", self.origin, other, cwd=self.tmp)
        self.lane("init", "--root", os.path.join(self.tmp, "proj-b-lanes"), cwd=other)
        self.lane("sync", cwd=other)
        self.assertEqual(self.ids("pc"), ["alpha"])

    def test_two_devices_never_collide_and_each_board_shows_the_other(self):
        self.join()
        mac = Device(self, "mac", "Hayden")
        self.lane("new", "alpha")
        mac.lane("new", "beta")
        self.assertEqual(self.ids("pc"), ["alpha"])
        self.assertEqual(self.ids("mac"), ["beta"])
        self.lane("sync")
        mac.lane("sync")
        pc_board, mac_board = self.lane("ls"), mac.lane("ls")
        self.assertIn("remote: lane beta (lane/beta) on mac", pc_board)
        self.assertNotIn("remote: lane alpha", pc_board)  # its own lanes are local rows
        self.assertIn("remote: lane alpha (lane/alpha) on pc", mac_board)
        self.assertIn("coord: synced", pc_board)

    def test_the_board_reads_the_copy_offline(self):
        self.join()
        mac = Device(self, "mac", "Hayden")
        mac.lane("new", "beta")
        self.lane("sync")
        shutil.rmtree(self.coord)  # the coordination repo is unreachable now
        board = self.lane("ls")
        self.assertIn("remote: lane beta (lane/beta) on mac", board)
        self.assertIn("coord: synced", board)

    def test_never_synced_says_so(self):
        self.join()
        self.assertIn("coord: never synced", self.lane("ls"))

    def test_a_refused_push_fails_the_sync_and_moves_nothing(self):
        self.join()
        self.lane("new", "alpha")
        before = self.git("--git-dir", self.store(), "rev-parse", "refs/coord/device/pc")
        hook = os.path.join(self.coord, "hooks", "pre-receive")
        self.write(hook, "#!/bin/sh\necho 'someone else pushed' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        self.lane("new", "beta", "--claim", "7")
        # `new` itself warned and kept the lane (next test); sync names the refusal.
        p = self.run_lane("sync")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("device/pc", p.stderr)
        self.assertEqual(self.git("--git-dir", self.store(), "rev-parse", "refs/coord/device/pc"),
                         before)
        self.assertEqual(self.ids("pc"), ["alpha"])

    def test_a_failed_publish_warns_and_keeps_the_lane(self):
        self.join()
        shutil.rmtree(self.coord)
        p = self.run_lane("new", "alpha")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("coord: not published", p.stderr)
        self.assertTrue(os.path.isdir(self.lane_path("alpha")))

    def test_a_push_never_rewrites_another_devices_branch(self):
        self.join()
        mac = Device(self, "mac", "Hayden")
        mac.lane("new", "beta")
        mac_tip = self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/mac")
        self.lane("new", "alpha")
        self.lane("sync")
        self.assertEqual(self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/mac"),
                         mac_tip)


class NewRefusals(CoordBase):
    def test_new_refuses_an_id_another_device_holds(self):
        self.join()
        mac = Device(self, "mac", "Hayden")
        mac.lane("new", "beta")
        self.lane("sync")
        p = self.run_lane("new", "beta")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("mac", p.stderr)
        self.assertFalse(os.path.exists(self.lane_path("beta")))

    def test_new_refuses_a_lane_branch_origin_has_unless_reused(self):
        self.join()
        # Another device's work: a commit past main on origin's lane/gamma.
        self.git("switch", "-q", "-c", "giver")
        self.commit("given.txt", "work\n")
        self.git("push", "-q", "origin", "giver:refs/heads/lane/gamma")
        given = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", "main")
        self.commit("later.txt", "main moved on\n")  # so the base is no ancestor of the giver's
        self.git("push", "-q", "origin", "main")
        p = self.run_lane("new", "gamma")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("lane/gamma", p.stderr)
        self.assertIn("--reuse-branch", p.stderr)
        out = self.lane("new", "gamma", "--reuse-branch")
        self.assertEqual(self.lane_json("gamma")["branch"], "lane/gamma")
        # `new` checks out the base (its verification, LR7) and says how to take origin's
        # commits; that merge, run in the lane, brings the giver's work.
        merge = "git merge origin/lane/gamma"
        self.assertIn(f"`{merge}`", out)
        self.git(*merge.split()[1:], "-q", "-m", "take over", cwd=self.lane_path("gamma"))
        self.git("merge-base", "--is-ancestor", given, "HEAD", cwd=self.lane_path("gamma"))

    def test_a_broken_snapshot_warns_and_new_goes_on(self):
        self.join()
        self.lane("sync")
        snap = os.path.join(os.path.dirname(self.store()), "coord.json")
        self.write(snap, "{not json")
        p = self.run_lane("new", "alpha")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("coord.json", p.stderr)


class TrialRemote(CoordBase):
    """`lane trial --remote <id>` from lane alpha merges origin's lane/<id> as last fetched."""

    def setUp(self):
        super().setUp()
        self.lane("init", "--locks", "suite")
        self.join()
        self.alpha = self.new("alpha")
        self.commit_files(self.alpha, ["a.txt"])
        self.scratch = os.path.join(self.tmp, "scratch")
        os.makedirs(self.scratch)
        self.env["TMPDIR"] = self.scratch
        mac = Device(self, "mac", "Hayden")
        mac.lane("new", "beta")
        beta = os.path.join(mac.root, "beta")
        self.commit_files(beta, ["b.txt"])
        self.git("push", "-q", "origin", "lane/beta", cwd=beta)

    def trial(self, *args):
        self.env["_LANE_TEST_SANDBOXED"] = "1"  # a trial refuses to run outside the sandbox
        try:
            return self.run_lane("trial", *args, cwd=self.alpha)
        finally:
            self.env["_LANE_TEST_SANDBOXED"] = "0"

    def test_it_refuses_a_branch_not_fetched(self):
        p = self.trial("--remote", "beta", "--run", "true")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("origin/lane/beta", p.stderr)
        self.assertIn("git fetch", p.stderr)

    def test_remote_alone_merges_no_local_lane_and_its_hint_says_so(self):
        gamma = self.new("gamma")
        self.write(os.path.join(gamma, "b.txt"), "gamma's\n")  # beta's b.txt differs
        self.git("add", "b.txt", cwd=gamma)
        self.git("commit", "-q", "-m", "gamma", cwd=gamma)
        self.git("fetch", "-q", "origin")
        p = self.trial("gamma", "--remote", "beta", "--run", "true")
        self.assertIn("remote beta conflicts with lane gamma", p.stdout)
        self.assertIn("lane trial --remote beta --run true", p.stdout)
        # The hint's command merges beta alone: gamma isn't in it.
        p = self.trial("--remote", "beta", "--run", "test -f b.txt && ! grep -q gamma b.txt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        (merged,) = [x for x in p.stdout.splitlines() if x.startswith("lane trial: merged ")]
        self.assertRegex(merged, r"^lane trial: merged remote beta \([0-9a-f]{12}\) onto ")

    def test_it_merges_the_fetched_branch(self):
        self.git("fetch", "-q", "origin")
        p = self.trial("--remote", "beta", "--run", "test -f a.txt && test -f b.txt")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("remote beta", p.stdout)


class OpenPublishes(CoordBase):
    def test_open_publishes_only_an_unpark(self):
        self.join()
        self.lane("new", "alpha")
        tip = self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/pc")
        mod = load_lane_script()
        called = []
        with mock.patch.object(mod, "publish_ledger", lambda: called.append(1)), \
                mock.patch.object(mod, "cmd_open", lambda args: None), \
                mock.patch.dict(os.environ, self.env), mock.patch("os.getcwd", lambda: self.main):
            mod.main(["open", "alpha"])
            self.assertEqual(called, [])
            with mock.patch.object(mod, "parked_stamp", lambda repo, lane: "2026-12-08"):
                mod.main(["open", "alpha"])
            self.assertEqual(called, [1])
        self.assertEqual(self.git("--git-dir", self.coord, "rev-parse", "refs/heads/device/pc"),
                         tip)


class ParkPublishes(test_park.ParkBase):
    def test_park_publishes_the_lane_as_parked(self):
        coord = os.path.join(self.tmp, "coord.git")
        self.git("init", "-q", "--bare", "-b", "main", coord, cwd=self.tmp)
        self.lane("init", "--device", "pc", "--coord-repo", "file://" + coord, "--push-ok")
        self.ready()
        self.lane("park", "chart-fix")
        names = self.git("--git-dir", coord, "ls-tree", "-r", "--name-only",
                         "refs/heads/device/pc").split()
        rec = json.loads(self.git("--git-dir", coord, "show", f"refs/heads/device/pc:{names[0]}"))
        self.assertEqual([(x["id"], x["parked"]) for x in rec["lanes"]], [("chart-fix", True)])


class SelfParkPublishes(test_park.ParkBase):
    def test_self_park_publishes_before_its_own_session_ends(self):
        # main()'s publish never runs once the calling session ends: park --self publishes
        # first, so the ledger says parked by the time the session gets its SIGTERM.
        coord = os.path.join(self.tmp, "coord.git")
        self.git("init", "-q", "--bare", "-b", "main", coord, cwd=self.tmp)
        self.lane("init", "--device", "pc", "--coord-repo", "file://" + coord, "--push-ok")
        self.ready()
        seen = os.path.join(self.tmp, "seen.json")
        ref = "refs/heads/device/pc"
        dump = (f"f=$(git --git-dir {coord} ls-tree -r --name-only {ref}) && "
                f"git --git-dir {coord} show {ref}:$f > {seen}")
        cfg = self.fake(self.path, on_term=[["sh", "-c", dump], ""])
        cfg["then"], go = test_park.SelfPark.then(self)
        pid, *_ = self.start(cfg)
        self.session_file(pid, status="busy")
        rc, out, err = test_park.SelfPark.go(self, go)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("coord: published", out)
        self.assertLess(out.index("coord: published"), out.index("ending this session"))
        rec = json.loads(self.read(seen))
        self.assertEqual([(x["id"], x["parked"]) for x in rec["lanes"]], [("chart-fix", True)])
        self.assertEqual(self.signals(), [(pid, "SIGTERM")])


class HandoverMoves(CoordBase):
    """A lane handed over from device mac to this one (pc): the receiver's `new
    --reuse-branch` is refused while mac's ledger lists the lane, and taken once mac's handover
    published it gone."""

    def test_the_receiver_takes_the_lane_once_the_giver_published(self):
        self.env["FAKE_GH_OUT"] = "[]"  # gh answers for the handover's gates: no PR
        self.join()
        mac = Device(self, "mac", "Hayden")
        mac.lane("new", "beta")
        beta = os.path.join(mac.root, "beta")
        self.commit_files(beta, ["b.txt"])
        self.git("push", "-q", "origin", "lane/beta", cwd=beta)
        given = self.git("rev-parse", "HEAD", cwd=beta).strip()
        record = os.path.join(beta, ".lane", "STATUS.md")
        self.write(record, self.read(record).replace(
            "## Next\n", "## Next\n- Nothing left here: it moves to pc.\n"))
        self.lane("sync")
        p = self.run_lane("new", "beta", "--reuse-branch")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("device mac lists lane beta", p.stderr)
        self.assertFalse(os.path.exists(self.lane_path("beta")))
        out = mac.lane("handover", "beta")
        self.assertIn("then `lane new beta --reuse-branch`", out)
        self.assertIn("coord: published", out)
        self.assertEqual(self.ids("mac"), [])  # the ledger drops it: its worktree is gone
        self.assertFalse(os.path.exists(beta))
        self.assertEqual(self.git("rev-parse", "lane/beta", cwd=mac.main).strip(), given)
        # Still refused here until this device syncs: the snapshot is offline.
        p = self.run_lane("new", "beta", "--reuse-branch")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.lane("sync")
        out = self.lane("new", "beta", "--reuse-branch")
        self.assertEqual(self.lane_json("beta")["branch"], "lane/beta")
        self.assertIn("`git merge origin/lane/beta`", out)
        self.git("merge", "-q", "-m", "take over", "origin/lane/beta", cwd=self.lane_path("beta"))
        self.git("merge-base", "--is-ancestor", given, "HEAD", cwd=self.lane_path("beta"))


class Units(CoordBase):
    """In-process checks of what the CLI publishes and how it pushes."""

    def setUp(self):
        super().setUp()
        self.mod = load_lane_script()

    def test_a_url_publishes_without_its_userinfo(self):
        strip = self.mod.public_url
        self.assertEqual(strip("https://x-access-token:ghp_secret@github.com/o/r.git"),
                         "https://github.com/o/r.git")
        self.assertEqual(strip("ssh://git:pw@host.example/o/r"), "ssh://host.example/o/r")
        self.assertEqual(strip("git@github.com:o/r.git"), "git@github.com:o/r.git")
        self.assertEqual(self.mod.project_key(strip("https://tok@github.com/O/R.git")), "o__r")
        # Every spelling of one GitHub repo is one project, whatever each device cloned with.
        for url in ("ssh://git@github.com/o/r.git", "git@github.com:o/r.git",
                    "https://github.com/o/r", "ssh://github.com/o/r"):
            self.assertEqual(self.mod.project_key(strip(url)), "o__r", url)

    def test_the_ledger_checks_each_lane_field(self):
        coord = self.mod.Coord("file:///x", "pc", "Hayden")
        lanes = [{"id": "ok", "branch": "lane/ok", "created": "2026-12-08T00:00:00+00:00",
                  "path": self.tmp},
                 {"id": "big", "branch": "lane/big", "created": "x" * 70000, "path": self.tmp},
                 {"id": "bad", "branch": "a..b", "created": None, "path": self.tmp}]
        repo = mock.Mock(lanes=lambda: lanes, common_dir=self.tmp)
        with mock.patch.object(self.mod, "parked_stamp", lambda r, x: None):
            got = self.mod.coord_ledger(repo, coord, "https://github.com/o/r", "salt")["lanes"]
        self.assertEqual(got, [{"id": "big", "branch": "lane/big", "since": None,
                                "parked": False},
                               {"id": "ok", "branch": "lane/ok",
                                "since": "2026-12-08T00:00:00+00:00", "parked": False}])

    def test_the_push_is_never_forced(self):
        self.join()
        self.lane("new", "alpha")
        calls = []
        real = self.mod.sgit

        def spy(args, *a, **k):
            calls.append(args)
            return real(args, *a, **k)
        store = os.path.join(self.tmp, "unit.git")
        subprocess.run(["git", "init", "-q", "--bare", store], check=True, env=self.env)
        coord = self.mod.Coord(self.coord_url, "unit", "")
        ledger = {"device": "unit", "person": "", "project": "x", "lanes": []}
        with mock.patch.object(self.mod, "sgit", spy), \
                mock.patch.object(self.mod, "credential_config", lambda: []):
            self.assertTrue(self.mod.coord_push(store, coord, "k", ledger))
        (push,) = [c for c in calls if c[0] == "push"]
        self.assertFalse([w for w in push if w.startswith("+") or w in ("-f", "--force")
                          or w.startswith("--force")], push)

    def test_a_ledger_never_passes_what_other_devices_read(self):
        coord = self.mod.Coord("file:///x", "pc", "Hayden")
        lanes = [{"id": f"lane-{i:03d}", "branch": f"lane/lane-{i:03d}-{'x' * 150}",
                  "created": "2026-12-08T00:00:00+00:00", "path": self.tmp} for i in range(400)]
        repo = mock.Mock(lanes=lambda: lanes, common_dir=self.tmp)
        with mock.patch.object(self.mod, "parked_stamp", lambda r, x: None):
            ledger = self.mod.coord_ledger(repo, coord, "https://github.com/o/r", "salt")
        text = json.dumps({**ledger, "updated": "2026-12-08T00:00:00+00:00"}, indent=2) + "\n"
        self.assertLessEqual(len(text.encode()), self.mod.COORD_READ)
        self.assertGreater(ledger["left_out"], 0)
        self.assertEqual(len(ledger["lanes"]) + ledger["left_out"], 400)

    def test_the_snapshot_drops_the_biggest_device_first(self):
        big = {f"p{i}": {"lanes": ["x" * 1000]} for i in range(40)}
        snap = {"url": "u", "fetched": "t",
                "devices": {"aaa": big, "mac": {"p": {"lanes": []}}, "pc": {"p": {"lanes": []}}}}
        lines = []
        with mock.patch.object(self.mod, "SNAPSHOT_MAX", 20000):
            text = self.mod.fit_snapshot(snap, lines)
        self.assertLessEqual(len(text.encode()), 20000)
        self.assertEqual(sorted(json.loads(text)["devices"]), ["mac", "pc"])
        self.assertEqual(len(lines), 1)
        self.assertIn("aaa", lines[0])

    def test_a_snapshot_past_the_cap_refuses_to_read(self):
        verified = os.path.join(self.home, ".local", "state", "dotclaude", "verified")
        os.makedirs(verified, exist_ok=True)
        coord = self.mod.Coord("u", "pc", "")
        with open(os.path.join(verified, "coord.json"), "w") as f:
            json.dump({"url": "u", "fetched": "t", "devices": {}}, f)
        with mock.patch.dict(os.environ, HOME=self.home):
            self.assertIsNotNone(self.mod.coord_snapshot(coord))
            with mock.patch.object(self.mod, "SNAPSHOT_MAX", 10), \
                    self.assertRaisesRegex(self.mod.LaneError, "coord.json"):
                self.mod.coord_snapshot(coord)

    def test_a_long_repo_name_keys_within_what_readers_take(self):
        key = self.mod.project_key("https://github.com/" + "a" * 39 + "/" + "b" * 100)
        self.assertTrue(self.mod.PROJECT_RE.fullmatch(key), key)
        self.assertEqual(key, self.mod.project_key("git@github.com:" + "A" * 39 + "/"
                                                   + "b" * 100 + ".git"))

    def test_the_ledger_cap_encodes_a_handful_of_times(self):
        coord = self.mod.Coord("file:///x", "pc", "Hayden")
        lanes = [{"id": f"l{i:05d}", "branch": f"lane/l{i:05d}", "created": None,
                  "path": self.tmp} for i in range(5000)]
        repo = mock.Mock(lanes=lambda: lanes, common_dir=self.tmp)
        real, calls = self.mod.ledger_text, []

        def counted(ledger):
            calls.append(1)
            return real(ledger)
        with mock.patch.object(self.mod, "parked_stamp", lambda r, x: None), \
                mock.patch.object(self.mod, "ledger_text", counted):
            ledger = self.mod.coord_ledger(repo, coord, "u", "salt")
        self.assertLessEqual(len(calls), 20)
        self.assertLessEqual(len(real(ledger).encode()), self.mod.COORD_READ)
        # As many lanes as fit: one more would pass the cap.
        more = dict(ledger, lanes=lanes and ledger["lanes"] + [ledger["lanes"][-1]])
        self.assertGreater(len(real(more).encode()), self.mod.COORD_READ)

    def test_a_ledger_exactly_at_the_cap_keeps_every_lane(self):
        coord = self.mod.Coord("file:///x", "pc", "H")
        lanes = [{"id": f"l{i:03d}", "branch": f"lane/l{i:03d}", "created": None,
                  "path": self.tmp} for i in range(3)]
        repo = mock.Mock(lanes=lambda: lanes, common_dir=self.tmp)
        with mock.patch.object(self.mod, "parked_stamp", lambda r, x: None):
            full = self.mod.coord_ledger(repo, coord, "u", "salt")
            with mock.patch.object(self.mod, "COORD_READ",
                                   len(self.mod.ledger_text(full).encode())):
                got = self.mod.coord_ledger(repo, coord, "u", "salt")
        self.assertEqual(len(got["lanes"]), 3)
        self.assertNotIn("left_out", got)

    def test_the_checkout_id_is_salted(self):
        repo = mock.Mock(common_dir=self.tmp)
        a, b = self.mod.checkout_id(repo, "one"), self.mod.checkout_id(repo, "two")
        self.assertNotEqual(a, b)
        bare = self.mod.hashlib.sha256(os.path.realpath(self.tmp).encode()).hexdigest()[:16]
        self.assertNotIn(bare, (a, b))
