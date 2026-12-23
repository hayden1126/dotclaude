"""The lead across devices (PR 3b part 1): lanelib.project_name names a repo by its base remote's
URL; an explicit `lane lead` writes a claim beside the lead record and publishes it in this
device's ledger (in a repo opted in with --push-ok or not); the board names a newer claim on
another device; and `lane addr` answers a lead or lane on another device with the key its
session's title starts with, never a uds: address."""
import contextlib
import datetime
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

import test_cli
from _fixture import LANE, NO_UNIX_BIND, UNIX_BIND, LanesRepo
from test_cli import load_lane_script
import test_coord  # by module: a class imported by name would have its tests collected here
import lanelib  # noqa: E402  (on sys.path once _fixture is imported)


class ProjectName(LanesRepo):
    def repo(self):
        return lanelib.Repo(self.main, self.common)

    def set_url(self, url, remote="origin"):
        self.git("config", "--file", os.path.join(self.common, "config"),
                 f"remote.{remote}.url", url)

    def test_the_base_remote_url_names_the_project(self):
        for url, want in (("https://github.com/o/dotclaude.git", "dotclaude"),
                          ("https://github.com/o/dotclaude", "dotclaude"),
                          ("https://github.com/o/dotclaude.git/", "dotclaude"),
                          ("ssh://git@github.com/o/my.proj.git", "my.proj"),
                          ("git@github.com:o/dotclaude.git", "dotclaude"),
                          ("git@host.example:dotclaude.git", "dotclaude"),
                          ("file:///srv/repos/proj.git", "proj")):
            with self.subTest(url):
                self.set_url(url)
                self.assertEqual(lanelib.project_name(self.repo()), want)

    def test_the_name_is_lowercased(self):
        # GitHub ignores case, and project_key lowercases: a clone of DotClaude on one device and
        # of dotclaude on another must title alike, or the send rule's prefix misses.
        self.set_url("https://github.com/O/DotClaude.git")
        self.assertEqual(lanelib.project_name(self.repo()), "dotclaude")

    def test_the_last_url_names_it_as_git_config_get_reads_it(self):
        # remote_url (the ledger's project) reads `git config --get`, which takes the last.
        self.set_url("https://github.com/o/first.git")
        self.git("config", "--file", os.path.join(self.common, "config"), "--add",
                 "remote.origin.url", "https://github.com/o/last.git")
        self.assertEqual(lanelib.project_name(self.repo()), "last")

    def test_the_local_origin_names_it_too(self):
        self.assertEqual(lanelib.project_name(self.repo()), "origin")  # origin.git

    def test_the_longest_remote_prefixing_the_base_wins(self):
        self.set_url("https://github.com/o/plain.git")
        self.set_url("https://github.com/fork/forked.git", remote="my/fork")
        self.set_url("https://github.com/my/shorter.git", remote="my")  # prefixes it too
        (cfg,) = self.config_files()
        self.write(cfg, self.read(cfg).replace('base = "origin/main"', 'base = "my/fork/main"'))
        self.assertEqual(lanelib.project_name(self.repo()), "forked")

    def test_none_without_config_remote_or_usable_url(self):
        plain = os.path.join(self.tmp, "plain")
        self.git("init", "-q", plain, cwd=self.tmp)
        self.assertIsNone(lanelib.project_name(lanelib.resolve(plain)))
        for url in ("https://github.com/o/" + "x" * 101, "https://github.com/o/a\tb",
                    "https://github.com/o/.git", "https://github.com/o/a b.git"):
            with self.subTest(url):
                self.set_url(url)
                self.assertIsNone(lanelib.project_name(self.repo()))
        self.git("remote", "remove", "origin")
        self.assertIsNone(lanelib.project_name(self.repo()))

    def test_one_git_call_with_no_inherited_git_env(self):
        calls = []
        real = lanelib.git

        def spy(args, cwd, **kw):
            calls.append((args, kw.get("env")))
            return real(args, cwd, **kw)
        with mock.patch.object(lanelib, "git", spy), \
                mock.patch.dict(os.environ, GIT_CONFIG_GLOBAL="/nonexistent"):
            self.assertEqual(lanelib.project_name(self.repo()), "origin")
        self.assertEqual(len(calls), 1, calls)
        args, env = calls[0]
        self.assertIn("--file", args)
        self.assertIsNotNone(env)  # lanelib.git drops every inherited GIT_* given an env


class ClaimBase(test_cli.LeadChain):
    """A fake session in the main checkout runs `lane lead` (LeadChain); coord.git, a local bare
    repo, is this device's (pc's) coordination repo once coord() runs."""

    def setUp(self):
        super().setUp()
        self.coord_dir = os.path.join(self.tmp, "coord.git")
        self.git("init", "-q", "--bare", "-b", "main", self.coord_dir, cwd=self.tmp)
        self.coord_url = "file://" + self.coord_dir

    def coord(self, *flags):
        self.lane("init", "--device", "pc", "--person", "Hayden", "--coord-repo", self.coord_url,
                  *flags)

    def repo(self):
        return lanelib.Repo(self.main, self.common)

    @property
    def claim_path(self):
        return self.repo().claim_path

    def ledger(self, device="pc"):
        names = self.git("--git-dir", self.coord_dir, "ls-tree", "-r", "--name-only",
                         f"refs/heads/device/{device}").split()
        self.assertEqual(len(names), 1, names)
        return json.loads(self.git("--git-dir", self.coord_dir, "show",
                                   f"refs/heads/device/{device}:{names[0]}"))

    def lead_driven(self, setup):
        """`lane lead` run by a fake session in a driver that first runs setup (Python source,
        with the CLI as mod), its stop signals at their defaults: a runner started in a shell's
        background hands SIGINT down ignored."""
        driver = (
            "import importlib.machinery, importlib.util, os, signal, sys\n"
            "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
            "for s in (signal.SIGTERM, signal.SIGHUP):\n"
            "    signal.signal(s, signal.SIG_DFL)\n"
            "loader = importlib.machinery.SourceFileLoader('lane_cli', sys.argv[1])\n"
            "mod = importlib.util.module_from_spec(\n"
            "    importlib.util.spec_from_loader('lane_cli', loader))\n"
            "loader.exec_module(mod)\n"
            + setup +
            "\nsys.exit(mod.main(['lead']))\n")
        (pid,), res = self.runs_in_chain([sys.executable, "-c", driver, LANE], [{}])
        return pid, res


class LeadClaim(ClaimBase):
    def test_lane_lead_writes_a_claim_beside_the_lead_record(self):
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(os.path.dirname(self.claim_path), os.path.dirname(self.lead_path))
        rec = json.loads(self.read(self.claim_path))
        self.assertEqual(list(rec), ["at"])
        self.assertIsNotNone(lanelib.parse_iso(rec["at"]))
        self.assertEqual(lanelib.read_claim(self.repo()), rec["at"])
        self.assertNotIn("coord", res["out"] + res["err"])  # no coordination repo here

    def test_the_heal_on_resume_never_stamps_a_claim(self):
        # `--expect-sid` is the lane-identity hook's heal: the same lead, carried on.
        pid, res = self.act(["lead", "--expect-sid", self.MAIN_SID])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertFalse(os.path.exists(self.claim_path))
        self.assertIsNone(lanelib.read_claim(self.repo()))

    def test_a_lead_act_never_stamps_a_claim(self):
        pid, res = self.act(["new", "api-docs"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertFalse(os.path.exists(self.claim_path))

    def test_lane_lead_publishes_the_claim_in_a_repo_not_opted_in(self):
        self.coord()
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertIn("coord: published device/pc's lead claim", res["out"])
        self.assertIn("its lanes aren't published", res["out"])
        rec = self.ledger()
        self.assertEqual((rec["device"], rec["person"], rec["lanes"]), ("pc", "Hayden", []))
        self.assertEqual(rec["lead"], lanelib.read_claim(self.repo()))

    def test_lane_lead_publishes_lanes_and_claim_in_an_opted_repo(self):
        self.coord("--push-ok")
        self.lane("sync")
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        rec = self.ledger()
        self.assertEqual([x["id"] for x in rec["lanes"]], ["chart-fix"])
        self.assertEqual(rec["lead"], lanelib.read_claim(self.repo()))

    def test_a_failed_sync_takes_the_lead_here_only(self):
        # Hayden's "Local lead only" (2026-12-13): unreachable, the coordination repo may hold
        # another device's newer notes, so the lead is recorded here but no claim is stamped,
        # and nothing this device publishes later passes over notes it never read.
        self.coord()
        os.rename(self.coord_dir, self.coord_dir + "-moved")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIn("coord:", res["err"])
        self.assertIn("Rerun `lane lead` once the sync works", res["err"])
        self.assertIsNone(lanelib.read_claim(self.repo()))

    def test_a_failed_sync_keeps_an_older_claim(self):
        # A claim stamped before stays as it was: a newer stamp would win over unread notes.
        self.coord()
        old = "2026-12-01T10:00:00+00:00"
        lanelib.write_claim(self.repo(), old)
        os.rename(self.coord_dir, self.coord_dir + "-moved")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(lanelib.read_claim(self.repo()), old)


class InterruptedPublish(ClaimBase):
    """A `lane lead` stopped between its stamp and the end of its publish takes its claim back,
    as one whose publish fails does: no other device saw it, and this device's next sync would
    publish it, with notes over ones never read."""

    OLD = "2026-12-01T10:00:00+00:00"
    STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

    def setUp(self):
        super().setUp()
        self.coord()

    def stopped_in_push(self, sig):
        """`lane lead` sent sig while its push hangs in the coordination repo's hook, which has
        ended once this returns."""
        if not UNIX_BIND:  # lead_driven's session socket; the finally's assert would hide it
            self.skipTest(NO_UNIX_BIND)
        with tempfile.TemporaryDirectory(dir=self.tmp) as d:
            started, go_on, ended, lane_pid = (os.path.join(d, n)
                                               for n in ("started", "go-on", "ended", "pid"))
            hook = os.path.join(self.coord_dir, "hooks", "pre-receive")
            self.write(hook, f"#!/bin/sh\n: > '{started}'\nn=0\n"
                             f"while [ ! -e '{go_on}' ] && [ $n -lt 1200 ]; do\n"
                             f"  sleep 0.05; n=$((n+1))\ndone\n: > '{ended}'\nexit 1\n")
            os.chmod(hook, 0o755)

            def stop():
                if self.appears(started):
                    os.kill(int(self.read(lane_pid)), sig)
            t = threading.Thread(target=stop)
            t.start()
            try:
                return self.lead_driven(f"open({lane_pid!r}, 'w').write(str(os.getpid()))")
            finally:
                t.join()
                self.write(go_on, "")
                self.assertTrue(self.appears(ended), "the orphaned hook still runs")
                os.unlink(hook)

    @staticmethod
    def appears(path):
        """Whether path exists within 50 s."""
        deadline = time.monotonic() + 50
        while not (there := os.path.exists(path)) and time.monotonic() < deadline:
            time.sleep(0.02)
        return there

    def test_a_signal_while_the_publish_hangs_takes_the_claim_back(self):
        for sig in self.STOPS:
            for old in (None, self.OLD):
                with self.subTest(sig=sig.name, old=old):
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(self.claim_path)
                    if old:
                        lanelib.write_claim(self.repo(), old)
                    pid, res = self.stopped_in_push(sig)
                    self.assertEqual(res["rc"], -sig, res["out"] + res["err"])  # it died of sig
                    self.assertEqual(lanelib.read_claim(self.repo()), old)
                    self.assertLead(pid)
                    self.assertIn(f"stopped by {sig.name}", res["err"])
                    self.assertIn("taken back" if old is None else "back to the one stamped "
                                  "before", res["err"])
                    self.assertNotIn("Traceback", res["err"])
                    self.assertIsNone(self.git("--git-dir", self.coord_dir, "for-each-ref",
                                               "refs/heads/device/pc") or None)

    STOP_AFTER_PUSH = ("real = mod.coord_push\n"
                       "def then_stop(*a, **k):\n"
                       "    out = real(*a, **k)\n"
                       "    os.kill(os.getpid(), signal.SIGTERM)\n"
                       "    return out\n"
                       "mod.coord_push = then_stop\n")

    def test_the_next_sync_withdraws_a_claim_pushed_before_the_signal(self):
        for old in (None, self.OLD):
            with self.subTest(old=old):
                if old:
                    lanelib.write_claim(self.repo(), old)
                _, res = self.lead_driven(self.STOP_AFTER_PUSH)
                self.assertEqual(res["rc"], -signal.SIGTERM, res["err"])
                self.assertEqual(lanelib.read_claim(self.repo()), old)
                self.assertNotIn(self.ledger().get("lead"), (None, old))  # the push went out
                self.assertIn("a bare `lane sync` withdraws it", res["err"])
                out = self.lane("sync")
                self.assertEqual(self.ledger().get("lead"), old)
                self.assertNotIn("no longer opted in", out)  # it never was
                if old is None:
                    self.assertIn("with no lead claim here", out)

    def test_more_signals_while_it_restores_change_nothing(self):
        _, res = self.lead_driven(
            self.STOP_AFTER_PUSH +
            "undo = mod.restore_claim\n"
            "def pressed_again(*a, **k):\n"
            "    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):\n"
            "        os.kill(os.getpid(), s)\n"
            "    return undo(*a, **k)\n"
            "mod.restore_claim = pressed_again\n")
        self.assertEqual(res["rc"], -signal.SIGTERM, res["err"])
        self.assertFalse(os.path.exists(self.claim_path))
        self.assertNotIn("Traceback", res["err"])

    def test_a_stop_python_drops_on_the_way_up_still_counts(self):
        # An exception raised in a __del__ or a weakref callback is printed and dropped.
        _, res = self.lead_driven(
            "def dropped(*a):\n"
            "    try:\n"
            "        os.kill(os.getpid(), signal.SIGTERM)\n"
            "    except mod.Stopped:\n"
            "        pass\n"
            "    return True\n"
            "mod.publish_claim = dropped\n")
        self.assertEqual(res["rc"], -signal.SIGTERM, res["err"])
        self.assertFalse(os.path.exists(self.claim_path))

    def test_a_stop_as_the_publish_returns_takes_the_claim_back(self):
        # The last moment a stop can raise: the line that turns raising off.
        _, res = self.lead_driven(
            "class Late(mod.Stops):\n"
            "    def __setattr__(self, name, value):\n"
            "        if name == 'raising' and value is False and self.__dict__.get('raising'):\n"
            "            os.kill(os.getpid(), signal.SIGTERM)\n"
            "        super().__setattr__(name, value)\n"
            "mod.Stops = Late\n")
        self.assertEqual(res["rc"], -signal.SIGTERM, res["err"])
        self.assertFalse(os.path.exists(self.claim_path))
        self.assertNotIn("Traceback", res["err"])

    def test_a_stop_before_the_stamp_publishes_nothing(self):
        # One noted as the handlers go in, before they may raise.
        asked = os.path.join(self.tmp, "published")
        _, res = self.lead_driven(
            "class Early(mod.Stops):\n"
            "    def __enter__(self):\n"
            "        super().__enter__()\n"
            "        os.kill(os.getpid(), signal.SIGTERM)\n"
            "        return self\n"
            "mod.Stops = Early\n"
            f"mod.publish_claim = lambda *a: open({asked!r}, 'w').close() or True\n")
        self.assertEqual(res["rc"], -signal.SIGTERM, res["err"])
        self.assertFalse(os.path.exists(asked), "it published after the stop")
        self.assertFalse(os.path.exists(self.claim_path))
        self.assertIn("no claim was stamped", res["err"])

    def test_one_lane_lead_runs_at_a_time_here(self):
        # Two at once each took the other's stamp for the claim before its own, or removed it.
        lock = self.claim_path + ".lock"
        _, res = self.lead_driven(
            "import fcntl\n"
            "def tried(*a):\n"
            f"    with open({lock!r}, 'a') as f:\n"
            "        try:\n"
            "            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "        except BlockingIOError:\n"
            "            return True\n"
            "    raise AssertionError('the lock is free during the publish')\n"
            "mod.publish_claim = tried\n")
        self.assertEqual(res["rc"], 0, res["err"])
        os.unlink(self.lead_path)
        claim = lanelib.read_claim(self.repo())
        with open(lock, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            _, res = self.act(["lead"])
            self.assertEqual(res["rc"], 1, res["out"])
            self.assertIn("another `lane lead`", res["err"])
            self.assertIn("The lead was not taken", res["err"])
            self.assertIsNone(self.lead())
            self.assertEqual(lanelib.read_claim(self.repo()), claim)
            _, res = self.act(["lead", "--expect-sid", self.MAIN_SID])  # the heal never waits
            self.assertEqual(res["rc"], 0, res["err"])

    def test_an_error_the_publish_has_no_handler_for_takes_the_claim_back(self):
        _, res = self.lead_driven(
            "def cant_tell(*a):\n"
            "    raise mod.lanelib.CantTell('no answer')\n"
            "mod.publish_claim = cant_tell\n")
        self.assertEqual(res["rc"], 1, res["err"])
        self.assertIn("no answer", res["err"])
        self.assertFalse(os.path.exists(self.claim_path))

    def test_a_hangup_the_caller_ignores_stops_nothing(self):
        # `nohup lane lead` outlives its terminal, as it did before the rollback.
        _, res = self.lead_driven(
            "signal.signal(signal.SIGHUP, signal.SIG_IGN)\n"
            + self.STOP_AFTER_PUSH.replace("SIGTERM", "SIGHUP"))
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.ledger()["lead"], lanelib.read_claim(self.repo()))


class ReadClaim(LanesRepo):
    def test_anything_odd_is_no_claim(self):
        repo = lanelib.Repo(self.main, self.common)
        self.assertIsNone(lanelib.read_claim(repo))
        good = "2026-12-08T10:00:00+00:00"
        lanelib.write_claim(repo, good)
        self.assertEqual(lanelib.read_claim(repo), good)
        for bad in ('{"at": "yesterday"}', '{"at": 5}', '["2026-12-08T10:00:00+00:00"]',
                    "not json", '{"at": "' + good + " " * 300 + '"}', "[" * 5000 + "]" * 5000):
            with self.subTest(bad[:40]):
                self.write(repo.claim_path, bad)
                self.assertIsNone(lanelib.read_claim(repo))
        os.unlink(repo.claim_path)
        self.write(os.path.join(self.tmp, "elsewhere.json"), json.dumps({"at": good}))
        os.symlink(os.path.join(self.tmp, "elsewhere.json"), repo.claim_path)
        self.assertIsNone(lanelib.read_claim(repo))  # read_head never follows a link


def ago(secs):
    """A UTC stamp secs ago (negative: ahead)."""
    then = time.time() - secs  # wall clock
    return datetime.datetime.fromtimestamp(then, datetime.timezone.utc).isoformat(
        timespec="seconds")


class Remote(test_coord.CoordBase):
    """This checkout is device pc; Device mac another, both opted in. A claim is written as
    `lane lead` writes it (lanelib.write_claim), in that device's state dir."""

    def setUp(self):
        super().setUp()
        self.join()
        self.mac = test_coord.Device(self, "mac", "Hayden")

    def repo(self):
        return lanelib.Repo(self.main, self.common)

    def claim(self, at, device=None):
        """Write a claim on this device, or on device (a Device), as `lane lead` would."""
        env = device.env if device else self.env
        with mock.patch.dict(os.environ, XDG_STATE_HOME=env["XDG_STATE_HOME"]):
            main = device.main if device else self.main
            lanelib.write_claim(lanelib.Repo(main, os.path.join(main, ".git")), at)

    def record_lead(self, at):
        lanelib.write_lead(self.repo(), {"pid": 1, "procStart": 1, "sessionId": "s-1",
                                         "tmux": None, "at": at})

    def mac_claims(self, secs_ago=60):
        """The mac's claim, secs_ago old, synced to both devices; returns its stamp."""
        at = ago(secs_ago)
        self.claim(at, self.mac)
        self.mac.lane("sync")
        self.lane("sync")
        return at

    def addr(self, lane_id):
        return self.run_lane("addr", lane_id)

    def assertRemote(self, p, key, *needles):
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout, key + "\n")
        self.assertEqual(len(p.stderr.splitlines()), 1, p.stderr)
        for needle in ("(on mac, ", "coordination copy synced", "no uds: address",
                       "Run ListAgents again", f'whose name starts "{key} · "',
                       f'a bare "{key}" doesn\'t reach it', *needles):
            self.assertIn(needle, p.stderr)

    def assertLocal(self, p, needle):
        """Today's answer: no session runs here in these tests, so the local path refuses."""
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertIn(needle, p.stderr)


class Board(Remote):
    def test_a_newer_claim_on_another_device_shows(self):
        at = self.mac_claims()
        board = self.lane("ls")
        # The claim is 60 s old, but the two syncs before ls can take minutes on a loaded machine:
        # allow the stamp's age once ls is done, and no more
        m = re.search(r"remote: lead claimed on mac \(Hayden\) (\d+)m ago", board)
        self.assertIsNotNone(m, board)
        self.assertLessEqual(1, int(m[1]), board)
        age = time.time() - lanelib.parse_iso(at)  # wall clock
        self.assertLessEqual(int(m[1]), int(age) // 60, board)
        self.assertNotIn("lead is on", board)  # no lead recorded here

    def test_a_lead_recorded_here_is_told_the_lead_is_elsewhere(self):
        self.record_lead(ago(3600))
        self.claim(ago(3600))
        self.mac_claims()
        board = self.lane("ls")
        self.assertIn("remote: lead claimed on mac", board)
        self.assertIn("the lead is on mac", board)

    def test_no_line_when_this_device_holds_the_newest_claim_or_none_exists(self):
        self.record_lead(ago(10))
        self.lane("sync")
        self.mac.lane("sync")
        self.assertNotIn("lead", self.lane("ls"))
        self.claim(ago(10))
        self.mac_claims(secs_ago=600)
        board = self.lane("ls")
        self.assertNotIn("lead claimed", board)
        self.assertNotIn("lead is on", board)

    def test_a_claim_alone_from_a_repo_not_opted_in_is_read(self):
        self.mac.lane("init", "--no-push-ok")
        self.mac_claims()
        names = self.git("--git-dir", self.coord, "ls-tree", "-r", "--name-only",
                         "refs/heads/device/mac").split()
        rec = json.loads(self.git("--git-dir", self.coord, "show",
                                  f"refs/heads/device/mac:{names[0]}"))
        self.assertEqual(rec["lanes"], [])
        self.assertIn("remote: lead claimed on mac", self.lane("ls"))


class SyncUnderTheLock(Remote):
    def test_a_claim_stamped_while_the_sync_waits_for_the_lock_is_the_one_pushed(self):
        # A sync waiting on the store's lock while a `lane lead` stamps a newer claim (and its
        # own sync pushes it) must push the claim current when it holds the lock, never the
        # older one it would have read before waiting.
        self.claim(ago(60))
        newer = ago(1)
        mod = load_lane_script()
        real = mod.store_guard

        @contextlib.contextmanager
        def guard(*a, **k):
            self.claim(newer)
            with real(*a, **k) as held:
                yield held
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(mod, "store_guard", guard):
            mod.coord_sync(self.repo(), mod.coord_config(), publish=True)
        self.assertEqual(self.ledger("pc")["lead"], newer)


class RemoteLeads(Remote):
    """remote_leads checks each field of other devices' ledgers, as remote_lanes does."""

    def test_each_field_is_checked(self):
        mod = load_lane_script()
        _, key = mod.own_project(self.repo())
        good = ago(60)
        snap = {"devices": {
            "mac": {key: {"lead": good, "person": "Hayden", "lanes": []}},
            "lin": {key: {"lead": good, "person": "a\nb"}},  # no lanes, a bad person
            "BAD!": {key: {"lead": good}},
            "long": {key: {"lead": good + " " * 40}},
            "word": {key: {"lead": "yesterday"}},
            "num": {key: {"lead": 5}},
            "ahead": {key: {"lead": ago(-3600)}},  # a claim from the future never wins
            "other": {"another__project": {"lead": good}},
            "list": {key: ["not", "a", "ledger"]},
            "pc": {key: {"lead": good}},  # this device's own
        }}
        coord = mod.Coord(self.coord_url, "pc", "Hayden")
        got = mod.remote_leads(self.repo(), coord, snap)
        self.assertEqual(got, [{"device": "lin", "person": "", "at": good},
                               {"device": "mac", "person": "Hayden", "at": good}])

    def test_a_claim_far_ahead_counts_once_the_clock_comes_within_the_skew(self):
        # As docs/lanes.md says: left out only until this clock is within CLAIM_SKEW of it, and
        # claim_after never stamps past it meanwhile.
        mod = load_lane_script()
        _, key = mod.own_project(self.repo())
        far = ago(-(mod.CLAIM_SKEW + 100))
        snap = {"devices": {"mac": {key: {"lead": far, "lanes": []}}}}
        coord = mod.Coord(self.coord_url, "pc", "Hayden")
        self.assertEqual(mod.remote_leads(self.repo(), coord, snap), [])
        now = ago(0)
        with mock.patch.object(mod, "coord_config", lambda: coord), \
                mock.patch.object(mod, "coord_snapshot", lambda c: snap):
            self.assertEqual(mod.claim_after(self.repo(), now), now)
        later = time.time() + 200  # wall clock
        with mock.patch.object(mod.time, "time", lambda: later):
            got = mod.remote_leads(self.repo(), coord, snap)
        self.assertEqual([x["at"] for x in got], [far])


class AddrRemote(Remote):
    def test_lead_on_another_device_answers_its_key(self):
        self.mac_claims()
        self.assertRemote(self.addr("lead"), "origin/lead/mac", "claimed 1m ago")

    def test_sandboxed_the_remote_answer_still_comes(self):
        self.mac_claims()
        self.env["_LANE_TEST_SANDBOXED"] = "1"
        self.assertRemote(self.addr("lead"), "origin/lead/mac")
        self.claim(ago(1))  # this device's claim is newer now: today's sandboxed refusal
        self.assertLocal(self.addr("lead"), "sandboxed")

    def test_a_newer_claim_here_keeps_todays_answer(self):
        self.claim(ago(1))
        self.mac_claims(secs_ago=600)
        self.assertLocal(self.addr("lead"), "no live session in the main checkout")

    def test_a_lane_only_another_device_lists_answers_its_key(self):
        self.mac.lane("new", "beta")
        self.lane("sync")
        self.assertRemote(self.addr("beta"), "origin/beta", "published")
        self.assertLocal(self.addr("nope"), "no lane nope")

    def test_a_local_lane_wins_over_a_remote_listing_of_its_id(self):
        self.mac.lane("new", "beta")
        self.lane("new", "beta")  # this device never synced before: nothing refuses the id
        self.lane("sync")
        self.assertIn("remote: lane beta", self.lane("ls"))
        self.assertLocal(self.addr("beta"), "no live session in lane beta")

    def test_no_snapshot_or_an_unreadable_one_keeps_todays_answer(self):
        self.claim(ago(60), self.mac)
        self.mac.lane("sync")
        self.assertLocal(self.addr("lead"), "no live session in the main checkout")  # no sync
        self.lane("sync")
        snap = os.path.join(os.path.dirname(self.store()), "coord.json")
        self.write(snap, "{not json")
        self.assertLocal(self.addr("lead"), "no live session in the main checkout")

    def test_no_project_name_or_coord_config_keeps_todays_answer(self):
        self.mac_claims()
        mod = load_lane_script()
        with mock.patch.dict(os.environ, HOME=self.home):
            self.assertEqual(mod.remote_addr(self.repo(), "lead")[0], "origin/lead/mac")
            with mock.patch.object(lanelib, "project_name", lambda repo: None):
                self.assertIsNone(mod.remote_addr(self.repo(), "lead"))
        self.assertRemote(self.addr("lead"), "origin/lead/mac")
        self.lane("init", "--machine-wide", "--device", "", "--coord-repo", "")
        self.assertLocal(self.addr("lead"), "no live session in the main checkout")

    def test_repo_flag_answers_for_that_repo(self):
        self.mac_claims()
        p = self.run_lane("addr", "--repo", self.main, "lead", cwd=self.tmp)
        self.assertRemote(p, "origin/lead/mac")

    def test_repo_flag_runs_git_in_the_handed_repo_without_global_config(self):
        # A repo `addr --repo` is only handed runs git under lanelib.HANDED_ENV: no global or
        # system config. A global config git can't parse fails any git that reads it.
        self.mac_claims()
        bad = os.path.join(self.tmp, "bad-global")
        self.write(bad, "[unclosed\n")
        self.env["GIT_CONFIG_GLOBAL"] = bad
        p = self.run_lane("addr", "--repo", self.main, "lead", cwd=self.tmp)
        self.assertRemote(p, "origin/lead/mac")


class TwoClones(test_coord.CoordBase):
    """Two clones of one origin on one device share a project key: the one opted in publishes
    its lanes there, and the other's claim must not replace that ledger."""

    def test_a_claim_from_a_clone_not_opted_in_never_replaces_the_others_ledger(self):
        self.join()
        self.lane("new", "alpha")
        other = os.path.join(self.tmp, "proj-b")
        self.git("clone", "-q", self.origin, other, cwd=self.tmp)
        self.lane("init", "--root", os.path.join(self.tmp, "proj-b-lanes"), "--no-push-ok",
                  cwd=other)
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"]):
            lanelib.write_claim(lanelib.Repo(other, os.path.join(other, ".git")), ago(5))
        out = self.lane("sync", cwd=other)
        self.assertEqual(self.ids("pc"), ["alpha"])
        self.assertNotIn("lead", self.ledger("pc"))
        self.assertIn("names another checkout: another clone of this project", out)
        self.assertNotIn("published device/pc's lead claim", out)
        # `lane lead`'s publish counts that refusal as a failure, so cmd_lead takes the claim
        # back: a claim no other device saw must not stay newest here (round 2 finding 2).
        mod = load_lane_script()
        with mock.patch.dict(os.environ, self.env, clear=True), \
                contextlib.redirect_stdout(open(os.devnull, "w")):
            ok = mod.publish_claim(lanelib.Repo(other, os.path.join(other, ".git")))
        self.assertFalse(ok)
        self.assertNotIn("lead", self.ledger("pc"))

    def test_this_clone_with_a_new_checkout_id_is_told_how_to_take_its_ledger_back(self):
        # A moved clone or a remade coord.salt gives this clone a new checkout id: its own old
        # ledger then reads as another clone's. The refusal says so and names the recovery,
        # which must work: opt in, sync, opt out, sync.
        self.lane("init", "--device", "pc", "--person", "Hayden", "--coord-repo", self.coord_url)
        self.lane("new", "alpha")
        repo = lanelib.Repo(self.main, self.common)
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"]):
            lanelib.write_claim(repo, ago(60))
        self.assertIn("published device/pc's lead claim", self.lane("sync"))
        old = self.ledger("pc")["checkout"]
        self.write(os.path.join(os.path.dirname(self.store()), "coord.salt"), "ab" * 16 + "\n")
        newer = ago(5)
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"]):
            lanelib.write_claim(repo, newer)
        out = self.lane("sync")
        for needle in ("the lead claim isn't published", "this clone from before a move",
                       "a new coord.salt", "lane init --push-ok", "a bare `lane sync`",
                       "lane init --no-push-ok", "turns on the standing push OKs",
                       "back to back"):
            self.assertIn(needle, out)
        self.assertEqual(self.ledger("pc")["checkout"], old)
        self.lane("init", "--push-ok")
        self.lane("sync")
        self.lane("init", "--no-push-ok")
        self.assertIn("published device/pc's lead claim", self.lane("sync"))
        rec = self.ledger("pc")
        self.assertNotEqual(rec["checkout"], old)
        self.assertEqual((rec["lead"], rec["lanes"]), (newer, []))


class Skew(ClaimBase):
    """Device mac's clock runs 200 s ahead (inside CLAIM_SKEW): its claim must not outlast a
    later explicit `lane lead` here."""

    def setUp(self):
        super().setUp()
        self.coord()
        self.mac = test_coord.Device(self, "mac", "Hayden")
        self.ahead = ago(-200)
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.mac.env["XDG_STATE_HOME"]):
            lanelib.write_claim(lanelib.Repo(self.mac.main, os.path.join(self.mac.main, ".git")),
                                self.ahead)
        self.mac.lane("sync")

    def lead_here_wins(self):
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        mine = lanelib.read_claim(self.repo())
        self.assertGreater(lanelib.parse_iso(mine), lanelib.parse_iso(self.ahead))
        self.assertEqual(self.ledger()["lead"], mine)
        p = self.run_lane("addr", "lead")
        self.assertNotIn("lead/mac", p.stdout + p.stderr)
        self.assertNotIn("lead claimed on mac", self.lane("ls"))
        return res

    def test_a_synced_claim_ahead_is_outstamped(self):
        self.lane("sync")  # the snapshot holds mac's claim before `lane lead` stamps
        res = self.lead_here_wins()
        # cmd_lead's own stamp is past mac's: one sync publishes it, with no re-stamp after.
        self.assertEqual(res["out"].count("coord: fetched"), 1, res["out"])
        self.assertEqual(res["out"].count("published device/pc's lead claim"), 1, res["out"])

    def test_a_claim_ahead_the_publish_brings_is_outstamped_once_more(self):
        self.lead_here_wins()  # the snapshot is older than mac's claim: the sync brings it


class Tie(Remote):
    def test_a_full_tie_goes_to_one_device_name_everywhere(self):
        # Same claim second and same publish second (both ran `lane lead` together): the device
        # name decides, which every device reads the same, never "this device".
        mod = load_lane_script()
        at, pushed = ago(60), ago(10)
        self.claim(at)
        _, key = mod.own_project(self.repo())
        for a, b in (("pc", "mac"), ("mac", "pc")):
            with self.subTest(here=a), mock.patch.dict(
                    os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"], HOME=self.home):
                snap = {"devices": {d: {key: {"lead": at, "lanes": [], "updated": pushed}}
                                    for d in (a, b)}}
                here = mod.newest_claim(self.repo(), mod.Coord(self.coord_url, a, "Hayden"),
                                        snap)
                there = mod.newest_claim(self.repo(), mod.Coord(self.coord_url, b, "Hayden"),
                                         snap)
                self.assertEqual(here["device"], there["device"])

    def test_claim_after_stamps_past_this_clones_old_name(self):
        # A rename leaves device/old with this clone's own claim: remote_leads drops it from the
        # lead pick, but a new `lane lead` must still stamp past it, or a clock stepped back
        # would leave other devices naming lead/old.
        mod = load_lane_script()
        salt = "cd" * 16
        self.write(os.path.join(os.path.dirname(self.store()), "coord.salt"), salt + "\n")
        _, key = mod.own_project(self.repo())
        ahead = ago(-30)
        snap = {"devices": {"old": {key: {"lead": ahead, "lanes": [], "updated": ago(60),
                                          "checkout": mod.checkout_id(self.repo(), salt)}}}}
        now = ago(0)
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"],
                             HOME=self.home), \
                mock.patch.object(mod, "coord_config",
                                  return_value=mod.Coord(self.coord_url, "new", "Hayden")), \
                mock.patch.object(mod, "coord_snapshot", return_value=snap):
            stamp = mod.claim_after(self.repo(), now)
        self.assertGreater(mod.lanelib.parse_iso(stamp), mod.lanelib.parse_iso(ahead))

    def test_a_tie_goes_to_the_ledger_pushed_last(self):
        # A renamed device leaves its old branch behind with the same claim: the ledger its new
        # name republished is newer, whichever name sorts first.
        mod = load_lane_script()
        at = ago(600)
        _, key = mod.own_project(self.repo())
        coord = mod.Coord(self.coord_url, "pc", "Hayden")
        for old, new in (("laptop", "mac"), ("mac", "laptop")):
            with self.subTest(old=old, new=new), \
                    mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"]):
                snap = {"devices": {
                    old: {key: {"lead": at, "lanes": [], "updated": ago(3600)}},
                    new: {key: {"lead": at, "lanes": [], "updated": ago(60)}}}}
                self.assertEqual(mod.newest_claim(self.repo(), coord, snap)["device"], new)
                snap["devices"][new][key]["updated"] = "yesterday"  # unreadable: no stamp
                self.assertEqual(mod.newest_claim(self.repo(), coord, snap)["device"], old)
                self.claim(at)  # this device's own claim ties too: the ledger's age decides
                snap["devices"]["pc"] = {key: {"lead": at, "lanes": [], "updated": ago(7200)}}
                self.assertEqual(mod.newest_claim(self.repo(), coord, snap)["device"], old)
                snap["devices"]["pc"][key]["updated"] = ago(1)
                self.assertEqual(mod.newest_claim(self.repo(), coord, snap)["device"], "pc")
                os.unlink(self.repo().claim_path)

    def test_a_same_second_tie_gets_one_answer_on_both_devices(self):
        # Two devices claim in the same second before either syncs: each must name the same
        # lead (the ledger pushed last), or both would answer `addr lead` locally, unseen.
        mod = load_lane_script()
        at = ago(60)
        self.claim(at)
        _, key = mod.own_project(self.repo())
        snap = {"devices": {"pc": {key: {"lead": at, "lanes": [], "updated": ago(30)}},
                            "mac": {key: {"lead": at, "lanes": [], "updated": ago(10)}}}}
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"],
                             HOME=self.home):
            here = mod.newest_claim(self.repo(), mod.Coord(self.coord_url, "pc", "Hayden"), snap)
            there = mod.newest_claim(self.repo(), mod.Coord(self.coord_url, "mac", "Hayden"),
                                     snap)
        self.assertEqual((here["device"], there["device"]), ("mac", "mac"))

    def test_a_renamed_device_keeps_the_lead_before_its_first_sync(self):
        # `lane init --device new` doesn't sync: the snapshot still holds device/old, written by
        # this same checkout (its checkout id), with this device's claim and no ledger under the
        # new name. That ledger is this clone's own, so its claim is left out: the lead stays.
        mod = load_lane_script()
        at = ago(600)
        self.claim(at)
        salt = "cd" * 16
        self.write(os.path.join(os.path.dirname(self.store()), "coord.salt"), salt + "\n")
        _, key = mod.own_project(self.repo())
        mine = mod.checkout_id(self.repo(), salt)
        snap = {"devices": {"old": {key: {"lead": at, "lanes": [], "updated": ago(60),
                                          "checkout": mine}}}}
        coord = mod.Coord(self.coord_url, "new", "Hayden")
        with mock.patch.dict(os.environ, XDG_STATE_HOME=self.env["XDG_STATE_HOME"],
                             HOME=self.home):
            top = mod.newest_claim(self.repo(), coord, snap)
            self.assertEqual((top["device"], top["own"]), ("new", True))
            snap["devices"]["old"][key]["checkout"] = "0" * 16  # another clone's: it counts
            self.assertEqual(mod.newest_claim(self.repo(), coord, snap)["device"], "old")


class TakeOver(ClaimBase, test_coord.NotesHelpers):
    """An explicit `lane lead` on pc (not opted in) takes the notes mac published, by the rules
    of the lead branch's base (lanelib.read_notes_base, else origin/main's notes)."""

    MAC_STATUS = test_coord.MAIN_STATUS + "mac's line\n"
    MAC_PLAN = test_coord.MAIN_PLAN + "mac's step\n"

    def setUp(self):
        super().setUp()
        test_coord.notes_fixture(self)
        self.coord()

    def tip(self, ref="lead"):
        return self.git("rev-parse", ref).strip()

    def assertNotTaken(self, res, *needles):
        self.assertEqual(res["rc"], 1, res["out"] + res["err"])
        for needle in ("The lead was not taken", *needles):
            self.assertIn(needle, res["err"])
        self.assertIsNone(self.lead())
        self.assertFalse(os.path.exists(self.claim_path))

    def test_notes_are_pulled_and_committed_on_a_clean_base(self):
        # No base file yet: the base is origin/main's notes, which pc's lead branch holds.
        before = self.tip()
        theirs = self.mac_notes(self.MAC_STATUS, self.MAC_PLAN)
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(self.git("log", "-1", "--format=%s", "lead").strip(),
                         f"STATUS, PLAN: the lead's notes, taken over at {theirs[:12]}")
        self.assertEqual(self.tip("lead^"), before)
        self.assertEqual((self.read(os.path.join(self.main, "STATUS.md")),
                          self.read(os.path.join(self.main, "PLAN.md"))),
                         (self.MAC_STATUS, self.MAC_PLAN))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIn("lead notes: committed mac's STATUS.md and PLAN.md", res["out"])
        mod = load_lane_script()
        want = mod.notes_hashes({"STATUS.md": self.MAC_STATUS.encode(),
                                 "PLAN.md": self.MAC_PLAN.encode()})
        self.assertEqual(lanelib.read_notes_base(self.repo()), want)
        # The claim's sync publishes them from here now, as the newest claim's.
        self.assertEqual(self.notes("pc")["STATUS.md"], self.MAC_STATUS)

    def test_the_base_file_is_the_base_once_written(self):
        self.mac_notes(self.MAC_STATUS)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        # pc's lead branch now holds mac's notes, not main's: only the base file says they
        # are no change of pc's own, so mac's next notes pull rather than refuse.
        again = self.mac_notes(self.MAC_STATUS + "mac again\n", secs_ago=-2)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.git("log", "-1", "--format=%s", "lead").strip(),
                         f"STATUS, PLAN: the lead's notes, taken over at {again[:12]}")

    def test_the_commit_names_no_device(self):
        # Review round 1: the lead branch may be pushed (in a private repo opted in with --push-ok,
        # with no ask), and device names stay off public GitHub. The terminal may name it.
        theirs = self.mac_notes(self.MAC_STATUS)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        msg = self.git("log", "-1", "--format=%B", "lead")
        self.assertIn(theirs[:12], msg)
        self.assertNotIn("mac", msg)
        self.assertIn("committed mac's STATUS.md and PLAN.md", res["out"])

    def test_a_file_new_to_the_lead_branch_is_committed(self):
        # Review round 1: `git commit -- <paths>` refuses a path neither the index nor HEAD
        # knows. pc's lead branch (and the notes it published, its base) has no PLAN.md; mac's
        # notes have one.
        self.git("rm", "-q", "PLAN.md")
        self.git("commit", "-q", "-m", "no plan")
        self.claim_on(test_coord.stamp(60))
        self.lane("sync")
        self.assertNotIn("PLAN.md", self.notes("pc"))
        before = self.tip()
        theirs = self.mac_notes(self.MAC_STATUS, secs_ago=5)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.tip("lead^"), before)
        self.assertEqual(self.git("log", "-1", "--format=%s", "lead").strip(),
                         f"STATUS, PLAN: the lead's notes, taken over at {theirs[:12]}")
        self.assertEqual((self.git("show", "lead:STATUS.md"), self.git("show", "lead:PLAN.md")),
                         (self.MAC_STATUS, test_coord.MAIN_PLAN))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_stale_base_after_the_lead_branch_merged_takes_the_switch(self):
        # Review round 1: pc published notes (its base), then its lead branch was merged and
        # deleted, and main's notes moved on. With no lead branch, pc's notes are main's, which
        # differ from the base: that read as a change on both sides, refused at every rerun, and
        # the switch it would need was never named. Main's notes lose nothing to a pull.
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        old = test_coord.stamp(60)
        self.claim_on(old)
        self.lane("sync")
        self.assertIsNotNone(lanelib.read_notes_base(self.repo()))
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--ff-only", "lead")
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\nmerged, moved on\n")
        self.git("push", "-q", "origin", "main")
        self.git("branch", "-q", "-D", "lead")
        theirs = self.mac_notes(self.MAC_STATUS, secs_ago=5)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 1, res["out"] + res["err"])
        for needle in ("The lead was not taken", "which this device doesn't have",
                       "`git switch --no-track -c lead origin/main`"):
            self.assertIn(needle, res["err"])
        self.assertIsNone(self.lead())
        self.assertEqual(lanelib.read_claim(self.repo()), old)
        self.git("switch", "-q", "--no-track", "-c", "lead", "origin/main")
        before = self.tip()
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(self.tip("lead^"), before)
        self.assertEqual(self.git("log", "-1", "--format=%s", "lead").strip(),
                         f"STATUS, PLAN: the lead's notes, taken over at {theirs[:12]}")
        self.assertEqual(self.read(os.path.join(self.main, "STATUS.md")), self.MAC_STATUS)

    def took_from_mac_then_wrote(self):
        """pc takes the lead (and mac's notes) from mac, which goes offline, its notes still on
        its device branch; pc commits a line of its own and syncs, publishing it. pc's tip."""
        self.mac_notes(self.MAC_STATUS)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.commit("STATUS.md", self.MAC_STATUS + "pc's line\n")
        self.lane("sync")
        self.assertIn("pc's line", self.notes("pc")["STATUS.md"])
        self.assertEqual(self.notes("mac")["STATUS.md"], self.MAC_STATUS)  # stale, still there
        return self.tip()

    def test_a_rerun_while_this_device_holds_the_newest_claim_pulls_nothing(self):
        # Review round 1: the pull read the newest *other* claim's notes, so a new session's
        # `lane lead` on pc pulled mac's stale notes over pc's own, which pc's newer claim
        # published.
        mine = self.took_from_mac_then_wrote()
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(self.tip(), mine)
        self.assertIn("pc's line", self.read(os.path.join(self.main, "STATUS.md")))
        self.assertNotIn("lead notes:", res["out"])

    def test_a_rerun_after_a_later_commit_here_refuses_nothing(self):
        # The same with a commit since pc's sync: pc's notes differ from those it published,
        # and mac's stale ones from both, which read as a change on both sides.
        self.took_from_mac_then_wrote()
        self.commit("STATUS.md", self.MAC_STATUS + "pc's line\npc's next line\n")
        mine = self.tip()
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(self.tip(), mine)
        self.assertNotIn("lead notes:", res["out"])
        # Nor are this device's own published notes ever compared as theirs: after a commit
        # here, with its base file gone (the base is then main's notes), they would read as a
        # change on both sides.
        self.commit("STATUS.md", self.MAC_STATUS + "pc's line\npc's last line\n")
        mine = self.tip()
        os.unlink(self.repo().notes_base_path)
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.tip(), mine)

    def refuse_pc_pushes(self):
        """The coordination repo refuses pushes to device/pc (a fetch still works) until the
        returned callable runs."""
        hook = os.path.join(self.coord_dir, "hooks", "pre-receive")
        self.write(hook, "#!/bin/sh\nwhile read old new ref; do\n  [ \"$ref\" = "
                         "refs/heads/device/pc ] && { echo refused in tests >&2; exit 1; }\n"
                         "done\nexit 0\n")
        os.chmod(hook, 0o755)
        return lambda: os.unlink(hook)

    def test_a_claim_whose_publish_fails_is_taken_back(self):
        # Review round 2: `lane lead` stamped its claim, its publish failed and only warned, so
        # pc held a claim no other device saw. pc's next sync published it, and with it pc's
        # notes over mac's later ones, never read; mac's next `lane lead` would pull pc's over
        # its own. Taken back, pc stays a local lead, publishes nothing, and its rerun sees both
        # sides changed.
        old = test_coord.stamp(600)
        self.claim_on(old)  # an older claim of pc's, stamped before mac led
        self.mac_notes(self.MAC_STATUS)
        allow = self.refuse_pc_pushes()
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIn("lead notes: committed mac's", res["out"])  # the fetch worked
        self.assertIn("coord: the lead claim isn't published", res["err"])
        self.assertIn("the lead is taken on this device only: its claim is back to the one "
                      "stamped before", res["err"])
        self.assertIn("Rerun `lane lead` once the sync works", res["err"])
        self.assertEqual(lanelib.read_claim(self.repo()), old)
        allow()
        # mac, still the lead everywhere else, writes on and syncs (no new claim); so does pc.
        self.commit("STATUS.md", self.MAC_STATUS + "mac's next line\n", cwd=self.mac.main)
        self.mac.lane("sync")
        self.commit("STATUS.md", self.MAC_STATUS + "pc's line\n")
        mine = self.tip()
        self.lane("sync")
        self.assertNotIn("pc's line", (self.notes("pc") or {}).get("STATUS.md", ""))
        self.assertIn("mac's next line", self.notes("mac")["STATUS.md"])
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 1, res["out"] + res["err"])
        for needle in ("The lead was not taken", "changed on both devices"):
            self.assertIn(needle, res["err"])
        self.assertEqual((self.tip(), lanelib.read_claim(self.repo())), (mine, old))

    def test_notes_from_an_earlier_lead_period_are_never_kept_under_a_new_claim(self):
        # Review round 3: pc published N1 while it led; mac took the lead and published N2; pc's
        # `lane lead` pulled N2 but its publish failed, so pc's branch still held N1. A rerun
        # whose main checkout doesn't vouch (uncommitted edits) kept "the notes the branch
        # holds", N1, under the new claim, and mac's next `lane lead` would pull N1 over N2.
        n1 = test_coord.MAIN_STATUS + "pc's N1\n"
        self.claim_on(test_coord.stamp(900))
        self.commit("STATUS.md", n1)
        self.lane("sync")
        self.assertEqual(self.notes("pc")["STATUS.md"], n1)
        self.mac_notes(self.MAC_STATUS)
        allow = self.refuse_pc_pushes()
        _, res = self.act(["lead"])
        allow()
        self.assertIn("lead notes: committed mac's", res["out"])
        self.assertEqual(self.notes("pc")["STATUS.md"], n1)  # the push was refused
        self.write(os.path.join(self.main, "STATUS.md"), self.MAC_STATUS + "unsaved\n")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIsNone(self.notes("pc"))  # N1 is not kept under the new claim
        self.assertIsNotNone(self.ledger("pc").get("lead"))  # which is published
        # Round 4: the warning says they were removed, and why, never that they stay.
        self.assertIn("removed", res["err"])
        self.assertIn("mac", res["err"])
        self.assertNotIn("the ones published before stay", res["err"])

    def test_a_leading_device_s_rerun_keeps_its_own_published_notes(self):
        # Review round 4: pc leads (no other device claims newer) and published N; a new pc
        # session runs `lane lead` with uncommitted notes. Its restamped claim is newer than N's
        # meta claim, but no other device led since: N stays and still travels.
        n = test_coord.MAIN_STATUS + "pc's N\n"
        self.claim_on(test_coord.stamp(900))
        self.commit("STATUS.md", n)
        self.lane("sync")
        self.assertEqual(self.notes("pc")["STATUS.md"], n)
        self.write(os.path.join(self.main, "STATUS.md"), n + "unsaved\n")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertEqual(self.notes("pc")["STATUS.md"], n)
        self.assertIn("the ones published before stay", res["err"])

    def test_notes_stay_when_the_other_device_claimed_before_they_went_out(self):
        # Review round 5: pins the comparison itself. mac's claim is older than the one pc
        # published its notes under, so a dirty rerun keeps them; a rule that removes kept
        # notes whenever any other device claims would drop the lead's own notes here.
        self.took_from_mac_then_wrote()
        self.write(os.path.join(self.main, "STATUS.md"), self.MAC_STATUS + "pc's line\nunsaved\n")
        time.sleep(1.1)  # the rerun's claim (stamped to the second) differs from the notes'
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertIn("pc's line", self.notes("pc")["STATUS.md"])
        self.assertIn("the ones published before stay", res["err"])

    def test_a_tie_with_the_claim_the_notes_went_out_under_keeps_them(self):
        # Review round 5: mac holds the same claim stamp as pc; pc wins the tie and published
        # its notes under it. A dirty sync keeps them: the claim they went out under is the one
        # this device holds now, which publish_notes has just found the newest.
        at = test_coord.stamp(60)
        self.claim_on(at, self.mac)
        self.mac.lane("sync")
        self.claim_on(at)
        n = test_coord.MAIN_STATUS + "pc's N\n"
        self.commit("STATUS.md", n)
        # pc's first sync pushes its ledger; the second finds pc the newest (a tie goes to the
        # ledger pushed last, then to the greater device name) and publishes.
        self.lane("sync")
        self.lane("sync")
        self.assertEqual(self.notes("pc")["STATUS.md"], n)
        self.write(os.path.join(self.main, "STATUS.md"), n + "unsaved\n")
        out = self.run_lane("sync")
        self.assertEqual(self.notes("pc")["STATUS.md"], n, out.stdout + out.stderr)
        self.assertNotIn("claimed the lead after", out.stderr)

    def test_a_refused_push_says_nothing_was_pushed(self):
        # Review round 6: not opted in, the device's ledger names another checkout (a new
        # coord.salt here), so the push is refused and the branch keeps its notes, superseded
        # or not: the warning says nothing was pushed, never that they were removed.
        n = test_coord.MAIN_STATUS + "pc's N\n"
        self.claim_on(test_coord.stamp(900))
        self.commit("STATUS.md", n)
        self.lane("sync")
        self.assertEqual(self.notes("pc")["STATUS.md"], n)
        self.mac_notes(self.MAC_STATUS, secs_ago=60)  # claimed after pc's notes went out
        self.claim_on(test_coord.stamp(5))  # pc newest again
        verified = os.path.join(self.home, ".local", "state", "dotclaude", "verified")
        self.write(os.path.join(verified, "coord.salt"), "ab" * 16 + "\n")
        self.write(os.path.join(self.main, "STATUS.md"), n + "unsaved\n")
        out = self.run_lane("sync")
        self.assertIn("no new lead notes are published, and nothing was pushed", out.stderr)
        self.assertNotIn("are removed", out.stderr)
        self.assertIn("the lead claim isn't published", out.stdout + out.stderr)
        self.assertEqual(self.notes("pc")["STATUS.md"], n)

    def test_a_dirty_first_sync_says_none_were_published_before(self):
        # Review round 5: with no notes on this device's branch yet, the warning said "the ones
        # published before stay" though there were none.
        self.claim_on(test_coord.stamp(60))
        self.write(os.path.join(self.main, "STATUS.md"), test_coord.MAIN_STATUS + "unsaved\n")
        out = self.run_lane("sync")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("no new lead notes are published, and none were published before",
                      out.stderr)
        self.assertNotIn("stay", out.stderr)
        self.assertIsNone(self.notes("pc"))

    def notes_out_then(self, fails):
        """pc, with notes mac's lead lacks, runs a `lane lead` that fails (Python source) right
        after its push and notes base went out: (pc's STATUS.md, the result)."""
        self.mac_notes(None)
        mine = test_coord.MAIN_STATUS + "pc's line\n"
        self.commit("STATUS.md", mine)
        base = lanelib.read_notes_base(self.repo())
        _, res = self.lead_driven(
            "real = mod.write_base\n"
            "def then_fail(*a):\n"
            "    real(*a)\n"
            f"    {fails}\n"
            "mod.write_base = then_fail\n")
        self.assertEqual(self.notes("pc")["STATUS.md"], mine, res["err"])  # they went out
        self.assertIsNone(lanelib.read_claim(self.repo()))
        self.assertEqual(lanelib.read_notes_base(self.repo()), base)
        self.assertIn("a bare `lane sync` withdraws it", res["err"])
        return mine, res

    def assertRerunKeeps(self, mine):
        self.assertIsNotNone(self.notes("mac"))  # else there is nothing to pull over them
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.read(os.path.join(self.main, "STATUS.md")), mine)

    def test_a_stop_after_the_notes_went_out_keeps_them_on_the_rerun(self):
        # The sync records the notes it pushed as this device's base. With the claim taken back
        # and that base kept, mac's older notes read as changed and this device's as unchanged,
        # so the rerun the warning asks for pulled mac's over them.
        mine, res = self.notes_out_then("os.kill(os.getpid(), signal.SIGTERM)")
        self.assertEqual(res["rc"], -signal.SIGTERM)
        self.assertRerunKeeps(mine)

    def test_an_error_after_the_notes_went_out_keeps_them_on_the_rerun(self):
        mine, res = self.notes_out_then("raise OSError(28, 'disk full')")
        self.assertEqual(res["rc"], 0)
        self.assertRerunKeeps(mine)

    FULL = ("def full(*a, **k):\n"
            "    raise OSError(28, 'No space left on device')\n")

    def test_a_full_disk_never_leaves_the_new_claim(self):
        # Neither old file can be written: both go, which claims nothing and pulls nothing over.
        self.claim_on(test_coord.stamp(600))
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        self.lane("sync")  # writes the base
        self.assertIsNotNone(lanelib.read_notes_base(self.repo()))
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's next line\n")
        _, res = self.lead_driven(
            self.FULL +
            "real = mod.write_base\n"
            "def then_full(*a):\n"
            "    real(*a)\n"
            "    mod.lanelib.write_notes_base = mod.lanelib.write_claim = full\n"
            "    full()\n"
            "mod.write_base = then_full\n")
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertFalse(os.path.exists(self.claim_path), res["err"])
        self.assertFalse(os.path.exists(self.repo().notes_base_path), res["err"])
        self.assertIn("the one stamped before can't be written", res["err"])

    def test_what_cant_be_put_back_is_all_named(self):
        # A state dir turned read-only: the base left behind is what makes a rerun pull older
        # notes over this device's, so the error names it beside the claim.
        self.claim_on(test_coord.stamp(600))
        self.lane("sync")
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        _, res = self.lead_driven(
            "real, unlink = mod.write_base, os.unlink\n"
            "def locked(path, *a, **k):\n"
            "    if str(path).endswith('.json') and not k:\n"
            "        raise OSError(30, 'Read-only file system')\n"
            "    return unlink(path, *a, **k)\n"
            "def ro(*a, **k):\n"
            "    raise OSError(30, 'Read-only file system')\n"
            "def then_ro(*a):\n"
            "    real(*a)\n"
            "    mod.lanelib.write_notes_base = mod.lanelib.write_claim = ro\n"
            "    os.unlink = locked\n"
            "    ro()\n"
            "mod.write_base = then_ro\n")
        self.assertEqual(res["rc"], 1, res["err"])
        for needle in (self.claim_path, self.repo().notes_base_path, "lane sync"):
            self.assertIn(needle, res["err"])
        self.assertNotIn("never published", res["err"])

    def test_a_sync_records_no_base_once_the_claim_it_pushed_is_gone(self):
        # A `lane sync` that read the claim just before a stopped `lane lead` took it back.
        self.claim_on(test_coord.stamp(60))
        self.lane("sync")
        base = lanelib.read_notes_base(self.repo())
        self.assertIsNotNone(base)
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        mod = load_lane_script()
        real = mod.coord_push

        def then_taken_back(*a, **k):
            out = real(*a, **k)
            os.unlink(self.claim_path)
            return out
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(mod, "coord_push", then_taken_back):
            mod.coord_sync(self.repo(), mod.coord_config(), publish=True)
        self.assertIn("pc's line", self.notes("pc")["STATUS.md"])  # it went out
        self.assertEqual(lanelib.read_notes_base(self.repo()), base)

    def test_a_base_that_didnt_change_is_left_alone(self):
        self.claim_on(test_coord.stamp(600))
        self.lane("sync")
        base = lanelib.read_notes_base(self.repo())
        os.unlink(self.claim_path)
        _, res = self.lead_driven(
            self.FULL + "mod.lanelib.write_notes_base = full\nmod.publish_claim = lambda *a: False\n")
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertFalse(os.path.exists(self.claim_path), res["err"])
        self.assertEqual(lanelib.read_notes_base(self.repo()), base)

    def test_a_first_claim_whose_publish_fails_is_removed(self):
        self.mac_notes(self.MAC_STATUS)
        allow = self.refuse_pc_pushes()
        pid, res = self.act(["lead"])
        allow()
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIn("the lead is taken on this device only: the claim it stamped was taken "
                      "back", res["err"])
        self.assertFalse(os.path.exists(self.claim_path))

    def lead_with_a_fifo_after(self, func):
        """`lane lead` run by a fake session, with a fifo planted over the lead tip's commit once
        func (a function of the CLI's) first returns: (tip, pid, result)."""
        sha = self.tip()
        loose = os.path.join(self.common, "objects", sha[:2], sha[2:])
        driver = (
            "import importlib.machinery, importlib.util, os, sys\n"
            "loader = importlib.machinery.SourceFileLoader('lane_cli', sys.argv[1])\n"
            "mod = importlib.util.module_from_spec(\n"
            "    importlib.util.spec_from_loader('lane_cli', loader))\n"
            "loader.exec_module(mod)\n"
            "real = getattr(mod, sys.argv[3])\n"
            "def then_plant(*a, **k):\n"
            "    out = real(*a, **k)\n"
            "    setattr(mod, sys.argv[3], real)\n"
            "    os.unlink(sys.argv[2])\n"
            "    os.mkfifo(sys.argv[2])\n"
            "    return out\n"
            "setattr(mod, sys.argv[3], then_plant)\n"
            "sys.exit(mod.main(['lead']))\n")
        (pid,), res = self.runs_in_chain([sys.executable, "-c", driver, LANE, loose, func], [{}])
        self.assertIn(f"objects/{sha[:2]}/{sha[2:]} is a fifo", res["err"])
        self.assertNotIn("gave no answer", res["err"])
        return pid, res

    def test_a_finding_after_the_pull_takes_the_claim_back(self):
        # LR9: a fifo planted once `lane lead`'s own tripwire checks passed. The publish checks
        # again before it reads the notes, so it fails at once (no git waits on the fifo), and
        # the claim no other device saw is taken back.
        pid, res = self.lead_with_a_fifo_after("take_notes")
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIn("the claim it stamped was taken back", res["err"])
        self.assertFalse(os.path.exists(self.claim_path))
        self.assertIsNone(self.device_tip("pc"))

    def test_a_finding_after_the_fetch_takes_no_lead(self):
        # LR9: the first check is as old as the store's lock wait and the fetch by the time the
        # pull reads this device's notes, so it checks again first.
        self.mac_notes(self.MAC_STATUS)
        _, res = self.lead_with_a_fifo_after("coord_sync")
        self.assertNotTaken(res, "Nothing was written")
        self.assertEqual(self.read(os.path.join(self.main, "STATUS.md")), test_coord.MAIN_STATUS)

    def test_a_git_timeout_in_the_notes_commit_says_they_are_uncommitted(self):
        # The files are already written then: the refusal says so, as for any other failure.
        mod = load_lane_script()
        real = mod.sgit
        for verb in ("add", "commit"):
            with self.subTest(verb=verb):
                self.mac_notes(self.MAC_STATUS + verb + "\n")

                def hung(args, *a, **k):
                    if args[0] == verb:
                        raise mod.LaneError(f"git {verb} gave no answer within 120 s")
                    return real(args, *a, **k)
                with mock.patch.dict(os.environ, self.env), \
                        mock.patch.object(mod, "sgit", hung), \
                        self.assertRaises(mod.LaneError) as cm:
                    mod.take_notes(self.repo())
                for needle in (f"git {verb} gave no answer within 120 s",
                               "STATUS.md and PLAN.md in", "hold them uncommitted",
                               "The lead was not taken"):
                    self.assertIn(needle, str(cm.exception))
                self.git("restore", "--staged", "--worktree", "STATUS.md", "PLAN.md")

    def test_a_lane_s_commit_on_the_lead_branch_never_reads_as_this_device_s_notes(self):
        # Review round 2: this device's notes were read at refs/heads/<lead>, which any lane can
        # move. A lane's commit holding mac's notes made pc's own (changed, in its checkout)
        # read as equal to mac's: nothing pulled, nothing refused, and pc's claim then won.
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        self.mac_notes(self.MAC_STATUS)
        lane_tip = self.lane_commit("refs/heads/lead", self.MAC_STATUS)
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "uncommitted changes to STATUS.md")
        self.assertEqual(self.tip(), lane_tip)
        self.assertIn("pc's line", self.read(os.path.join(self.main, "STATUS.md")))

    def test_a_lane_moved_base_ref_never_makes_local_notes_count_as_unchanged(self):
        # Review round 2: the base tip's notes (nothing unmerged to lose) came from
        # refs/remotes/origin/main, which any lane can move. A lane's commit there holding pc's
        # unpublished notes made them read as merged, and mac's were pulled over them. The base
        # tip is now the commit origin names (ls-remote), read with each object rehashed.
        self.claim_on(test_coord.stamp(60))
        self.lane("sync")  # pc's base: main's notes, published
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        mine = self.tip()
        self.mac_notes(self.MAC_STATUS)
        self.lane_commit("refs/remotes/origin/main", test_coord.MAIN_STATUS + "pc's line\n")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 1, res["out"] + res["err"])
        self.assertIn("changed on both devices", res["err"])
        self.assertNotIn("couldn't be read", res["err"])
        self.assertEqual(self.tip(), mine)

    def test_an_unreadable_base_tip_is_no_fallback_and_the_refusal_says_so(self):
        # No base file: the base is the base tip's notes, which pc's lead branch holds, so a
        # pull would lose nothing. With origin unreachable they can't be verified: no fallback.
        self.mac_notes(self.MAC_STATUS)
        os.rename(self.origin, self.origin + "-gone")
        self.addCleanup(os.rename, self.origin + "-gone", self.origin)
        before = self.tip()
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "changed on both devices", "origin/main's notes, which would "
                            "lose nothing to a pull, couldn't be read from the commit the remote "
                            "names now: ls-remote origin refs/heads/main failed")
        self.assertEqual(self.tip(), before)

    def test_a_hung_ls_remote_is_a_read_failure_not_a_traceback(self):
        # Review round 3: lanelib.git's 60 s timeout raised TimeoutExpired past main()'s
        # handlers. A hang reads as any other failed ls-remote: no fallback, said why.
        mod = load_lane_script()
        real = mod.git

        def hung(args, *a, **k):
            if args[:1] == ["ls-remote"]:
                raise subprocess.TimeoutExpired(["git", *args], 60)
            return real(args, *a, **k)
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "git", hung):
            notes, why = mod.base_notes(self.repo())
        self.assertIsNone(notes)
        self.assertIn("ls-remote origin refs/heads/main timed out", why)

    def test_a_planted_base_tip_object_is_no_fallback(self):
        # Each object of the base tip is hashed again before its notes count: sandboxed Bash
        # can overwrite a loose object, and git's read never checks it.
        import zlib
        oid = self.git("rev-parse", "origin/main:STATUS.md").strip()
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        self.mac_notes(self.MAC_STATUS)
        path = os.path.join(self.common, "objects", oid[:2], oid[2:])
        os.chmod(path, 0o644)
        planted = (test_coord.MAIN_STATUS + "pc's line\n").encode()
        with open(path, "wb") as f:
            f.write(zlib.compress(b"blob %d\0" % len(planted) + planted))
        before = self.tip()
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "changed on both devices", f"is blob {oid[:12]}, whose bytes "
                            "don't hash to it")
        self.assertEqual(self.tip(), before)

    def test_equal_notes_pull_nothing(self):
        before = self.tip()
        self.mac_notes(None)  # mac's branch holds main's notes
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.tip(), before)
        self.assertNotIn("lead notes:", res["out"])

    def test_notes_changed_on_both_sides_refuse_and_take_no_lead(self):
        self.commit("STATUS.md", test_coord.MAIN_STATUS + "pc's line\n")
        mine = self.tip()
        theirs = self.mac_notes(self.MAC_STATUS)
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "changed on both devices", f"lead at {mine[:12]}",
                            f"On mac: lead at {theirs[:12]}", "published ",
                            "projects/", ".notes/STATUS.md")
        self.assertEqual(self.tip(), mine)

    def test_uncommitted_changes_refuse(self):
        self.mac_notes(self.MAC_STATUS)
        for name in ("STATUS.md", "PLAN.md"):
            with self.subTest(name):
                path = os.path.join(self.main, name)
                kept = self.read(path)
                self.write(path, kept + "a draft\n")
                before = self.tip()
                _, res = self.act(["lead"])
                self.assertNotTaken(res, f"uncommitted changes to {name}")
                self.assertEqual((self.tip(), self.read(path)), (before, kept + "a draft\n"))
                self.write(path, kept)

    def test_the_main_checkout_on_another_branch_refuses(self):
        self.mac_notes(self.MAC_STATUS)
        self.git("switch", "-q", "main")
        before = self.tip()
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "is on main", "Switch it to lead")
        self.assertEqual(self.tip(), before)

    def test_no_local_lead_branch_names_the_switch(self):
        self.mac_notes(self.MAC_STATUS)
        self.git("switch", "-q", "main")
        self.git("branch", "-q", "-D", "lead")
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "which this device doesn't have",
                            "`git switch --no-track -c lead origin/main`")
        self.assertEqual(self.git("branch", "--list", "lead"), "")

    def test_no_email_set_refuses_before_writing(self):
        # git would guess <user>@<hostname>, and the lead branch's commits reach public PRs
        # (seen on a device with no user.email, 2026-12-15). Where the hostname has no dot, git
        # refuses to guess, so there this passes without useConfigOnly too: test_sync_main's
        # test_only_identity_and_credentials_read_the_users_git_config pins the option.
        self.mac_notes(self.MAC_STATUS)
        for who in ("AUTHOR", "COMMITTER"):
            for part in ("NAME", "EMAIL"):
                self.env.pop(f"GIT_{who}_{part}", None)
        self.env.pop("EMAIL", None)
        self.env["GIT_CONFIG_GLOBAL"] = "/dev/null"
        self.git("config", "user.name", "t")
        before, text = self.tip(), self.read(os.path.join(self.main, "STATUS.md"))
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "set user.name and user.email")
        self.assertEqual(self.tip(), before)
        self.assertEqual(self.read(os.path.join(self.main, "STATUS.md")), text)
        # With author.email alone, git gives the committer an empty address and exits 0.
        self.git("config", "author.email", "t@example.com")
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "set user.name and user.email")
        self.assertEqual(self.tip(), before)
        self.git("config", "--unset", "author.email")
        self.git("config", "user.email", "t@example.com")
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertEqual(self.git("log", "-1", "--format=%ae %ce", "lead").strip(),
                         "t@example.com t@example.com")

    def test_notes_that_dont_match_their_meta_refuse(self):
        self.mac_notes(self.MAC_STATUS)
        tip = self.device_tip("mac")
        path = next(n for n in self.git("--git-dir", self.coord_dir, "ls-tree", "-r",
                                        "--name-only", tip).split()
                    if n.endswith(".notes/STATUS.md"))
        env = dict(self.env, GIT_DIR=self.coord_dir,
                   GIT_INDEX_FILE=os.path.join(self.tmp, "tamper-index"))

        def run(*args, input=None):
            return subprocess.run(["git", *args], env=env, input=input, capture_output=True,
                                  text=True, check=True).stdout.strip()
        blob = run("hash-object", "-w", "--stdin", input="not what meta.json hashed\n")
        run("read-tree", tip)
        run("update-index", "--cacheinfo", f"100644,{blob},{path}")
        commit = run("commit-tree", run("write-tree"), "-p", tip, "-m", "tampered")
        run("update-ref", "refs/heads/device/mac", commit)
        before = self.tip()
        _, res = self.act(["lead"])
        self.assertNotTaken(res, "device mac's lead notes", "sha256 isn't the one")
        self.assertEqual(self.tip(), before)

    def test_the_heal_and_the_implicit_take_never_pull(self):
        before = self.tip()
        self.mac_notes(self.MAC_STATUS)
        self.lane("sync")
        for argv in (["lead", "--expect-sid", self.MAIN_SID], ["new", "api-docs"]):
            with self.subTest(argv[0]):
                pid, res = self.act(argv)
                self.assertEqual(res["rc"], 0, res["err"])
                self.assertLead(pid)
                self.assertEqual(self.tip(), before)
                self.assertNotIn("lead notes", res["out"])

    def test_private_words_reach_only_the_coordination_repo(self):
        # The notes may hold a word on the private denylist: they go to the private
        # coordination repo, and no public ref (origin's) changes in a publish-and-pull round.
        word = "Quuxcorp-Private-Codename"

        def origin_state():
            refs = self.git("--git-dir", self.origin, "for-each-ref")
            objs = subprocess.run(["git", "--git-dir", self.origin, "cat-file",
                                   "--batch-all-objects", "--batch"], capture_output=True,
                                  check=True).stdout
            return refs, objs
        before = origin_state()
        self.mac_notes(self.MAC_STATUS + word + "\n")
        _, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.lane("sync")
        self.assertIn(word, self.notes("pc")["STATUS.md"])  # published, privately
        self.assertIn(word, self.read(os.path.join(self.main, "STATUS.md")))
        after = origin_state()
        self.assertEqual(after, before)
        self.assertNotIn(word.encode(), after[1])
