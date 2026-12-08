"""The lead across devices (PR 3b part 1): lanelib.project_name names a repo by its base remote's
URL; an explicit `lane lead` writes a claim beside the lead record and publishes it in this
device's ledger (in a repo opted in with --push-ok or not); the board names a newer claim on
another device; and `lane addr` answers a lead or lane on another device with the key its
session's title starts with, never a uds: address."""
import json
import os
import subprocess
from unittest import mock

import _fixture
import test_cli
from _fixture import LanesRepo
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

    def test_a_failed_publish_only_warns(self):
        self.coord()
        os.rename(self.coord_dir, self.coord_dir + "-moved")
        pid, res = self.act(["lead"])
        self.assertEqual(res["rc"], 0, res["err"])
        self.assertLead(pid)
        self.assertIn("coord:", res["err"])
        self.assertIn("lane sync", res["err"])
        self.assertIsNotNone(lanelib.read_claim(self.repo()))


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
