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
