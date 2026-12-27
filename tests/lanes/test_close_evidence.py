"""What `lane done`, `lane next` and handoff-check go by before a lane's folder is deleted: files
`git status` doesn't show, a base this device didn't fetch, a record dated ahead of the clock, and
the branch tips the archive keeps."""
import argparse
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

import test_cli  # by module: a class imported by name would have its tests collected here too
from _fixture import HANDOFF_CHECK, LanesRepo

import lanelib  # on sys.path through _fixture

RUNTIME = "**/.claude/scheduled_tasks.lock"  # a line Claude Code itself adds to info/exclude


class Merged(LanesRepo):
    """A lane, chart-fix, whose one commit is in origin/main and whose handoff is complete."""

    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix")
        self.path = self.lane_path("chart-fix")
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)
        self.write_record()

    def write_record(self):
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n\n## Next\n- Close the lane.\n")

    def exclude(self, *lines):
        with open(os.path.join(self.common, "info", "exclude"), "a") as f:
            f.write("".join(line + "\n" for line in lines))

    def check(self, *args, cwd=None):
        p = subprocess.run([sys.executable, HANDOFF_CHECK, *args], cwd=cwd or self.path,
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertIn(p.returncode, (0, 1), p.stderr)
        return p.returncode, p.stdout

    def assertKept(self, p, *words):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        for w in words:
            self.assertIn(w, p.stderr)
        self.assertTrue(os.path.isdir(self.path))

    def archived(self):
        closed = os.path.join(self.common, "lanes", "_closed")
        (name,) = os.listdir(closed)
        return json.loads(self.read(os.path.join(closed, name, "lane.json")))


class HiddenFiles(Merged):
    def test_a_file_only_info_exclude_hides_refuses_until_it_is_gone(self):
        self.exclude("notes.txt")
        self.write(os.path.join(self.path, "notes.txt"), "an hour's work\n")
        for flags in ((), ("--abandon",)):  # as with any untracked file, --abandon deletes none
            with self.subTest(flags=flags):
                self.assertKept(self.run_lane("done", "chart-fix", *flags),
                                "notes.txt", "info/exclude")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("notes.txt", out)
        os.unlink(os.path.join(self.path, "notes.txt"))
        self.assertEqual(self.check()[0], 0)
        self.assertIn("closed", self.lane("done", "chart-fix"))

    def test_a_hidden_file_deep_in_an_untracked_dir_and_a_hidden_dir_are_both_found(self):
        self.exclude("*.draft", "/drafts/")
        self.write(os.path.join(self.path, "new", "sub", "a.draft"), "x")
        self.write(os.path.join(self.path, "drafts", "b.txt"), "x")
        self.assertEqual([p for p, _ in lanelib.hidden_files(self.path)],
                         ["drafts/", "new/sub/a.draft"])

    def test_an_edit_to_a_flagged_file_refuses_until_the_flag_is_off(self):
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", f"--{flag}", "chart.txt", cwd=self.path)
                self.write(os.path.join(self.path, "chart.txt"), "axis, then an unseen edit\n")
                self.assertKept(self.run_lane("done", "chart-fix"), "chart.txt",
                                f"--no-{flag}")
                code, out = self.check()
                self.assertEqual(code, 1, out)
                self.assertIn(f"--no-{flag}", out)
                self.git("update-index", f"--no-{flag}", "chart.txt", cwd=self.path)
                self.git("checkout", "-q", "chart.txt", cwd=self.path)
        self.write_record()
        self.assertIn("closed", self.lane("done", "chart-fix"))

    def test_a_flagged_file_that_is_not_on_disk_loses_nothing(self):  # a sparse checkout's
        self.git("update-index", "--skip-worktree", "chart.txt", cwd=self.path)
        os.unlink(os.path.join(self.path, "chart.txt"))
        self.assertEqual(lanelib.hidden_files(self.path), [])

    def test_the_tools_own_lines_and_the_repos_ignore_rules_never_refuse(self):
        self.exclude(RUNTIME)
        self.write(os.path.join(self.path, ".claude", "scheduled_tasks.lock"), "1")
        self.commit(".gitignore", "build/\n", cwd=self.path)
        self.git("push", "-q", "origin", "chart-fix:main", cwd=self.path)
        self.write(os.path.join(self.path, "build", "out.o"), "x")
        self.write_record()
        self.assertEqual(lanelib.hidden_files(self.path), [])
        self.assertEqual(self.check()[0], 0)
        self.assertIn("closed", self.lane("done", "chart-fix"))

    def test_a_wider_line_after_the_tools_own_never_makes_the_record_hidden_work(self):
        for line in (".lane*", ".*"):
            with self.subTest(line=line):
                self.exclude(line)
                self.assertEqual(lanelib.hidden_files(self.path), [])
        self.assertIn("closed", self.lane("done", "chart-fix"))

    def test_a_repo_rule_for_the_same_file_wins_over_the_exclude_line(self):
        self.exclude("*.log")
        self.commit(".gitignore", "*.log\n", cwd=self.path)
        self.write(os.path.join(self.path, "run.log"), "x")
        self.assertEqual(lanelib.hidden_files(self.path), [])

    def test_odd_names_are_read_whole(self):
        self.exclude("*.draft", ":*")  # `:*` covers the first only when its name is read whole
        names = [":(top)a.md", " lead.draft", "new\nline.draft", 'q"uote.draft']
        for n in names:
            self.write(os.path.join(self.path, n), "x")
        self.assertEqual(sorted(p for p, _ in lanelib.hidden_files(self.path)), sorted(names))

    def test_handoff_check_takes_a_hidden_file_the_record_names_and_done_still_refuses(self):
        self.exclude("notes.txt")
        self.write(os.path.join(self.path, "notes.txt"), "x")
        self.write(self.record("chart-fix"),
                   "# LANE: chart-fix\n\n## Next\n- Move notes.txt out, then close.\n")
        self.assertEqual(self.check()[0], 0)
        self.assertKept(self.run_lane("done", "chart-fix"), "notes.txt")

    def test_a_record_that_names_one_file_of_a_hidden_dir_answers_for_that_one(self):
        self.exclude("/keys/")
        self.write(os.path.join(self.path, "keys", "mine.key"), "x")
        for name, text in (("keys/mine.key", "Move keys/mine.key out, then close."),
                           ("keys/", "Move keys/ out, then close.")):
            with self.subTest(name=name):
                self.write(self.record("chart-fix"),
                           f"# LANE: chart-fix\n\n## Next\n- {text}\n")
                self.assertEqual(self.check()[0], 0, self.check()[1])
        self.write(self.record("chart-fix"),
                   "# LANE: chart-fix\n\n## Next\n- Move keys/mine.key out, then close.\n")
        self.write(os.path.join(self.path, "keys", "other.key"), "x")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("it holds keys/other.key", out)
        os.rename(os.path.join(self.path, "keys", "mine.key"),
                  os.path.join(self.path, "keys", ".env"))
        self.write(self.record("chart-fix"),  # a dotfile names no more than itself either
                   "# LANE: chart-fix\n\n## Next\n- Move keys/.env out, then close.\n")
        self.assertIn("it holds keys/other.key", self.check()[1])

    def test_outside_a_lane_a_personal_exclude_line_is_fine(self):
        self.exclude("notes.txt")
        self.write(os.path.join(self.main, "notes.txt"), "x")
        self.write(os.path.join(self.main, "STATUS.md"), "# STATUS\n\n## Next\n- Go on.\n")
        self.git("add", "STATUS.md")
        self.git("commit", "-qm", "status")
        code, out = self.check(cwd=self.main)
        self.assertEqual(code, 0, out)

    def test_a_real_file_the_stub_lines_hide_counts_and_a_stub_does_not(self):
        with open(lanelib.STUB_IGNORES) as f:
            self.write(os.path.join(self.home, ".config", "git", "ignore"), f.read() + "*.swp\n")
        self.write(os.path.join(self.path, "a.swp"), "x")  # any other line there: disposable
        stub = os.path.join(self.path, ".claude", "settings.json")
        self.write(stub, "")
        os.chmod(stub, 0o444)
        self.assertEqual(self.check()[0], 0)
        self.write(os.path.join(self.path, ".mcp.json"), "{}")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn(".mcp.json (hidden by the line `/.mcp.json`", out)
        self.assertNotIn("a.swp", out)
        self.assertNotIn("settings.json", out)
        self.assertKept(self.run_lane("done", "chart-fix"), ".mcp.json", "git add -f")

    def test_the_stub_lines_count_in_a_global_ignore_named_gitignore_too(self):
        everywhere = os.path.join(self.home, ".gitignore")
        with open(lanelib.STUB_IGNORES) as f:
            self.write(everywhere, f.read() + "*.swp\n")
        self.git("config", "core.excludesFile", everywhere)
        self.write(os.path.join(self.path, "a.swp"), "x")
        self.write(os.path.join(self.path, ".mcp.json"), "{}")
        self.assertEqual([p for p, _ in lanelib.hidden_files(self.path)], [".mcp.json"])

    def test_a_name_that_reads_as_a_pattern_of_a_tracked_one_is_found(self):
        self.commit("a.draft", "x\n", cwd=self.path)
        self.exclude("*.draft")
        self.write(os.path.join(self.path, "[a].draft"), "x")
        self.assertEqual([p for p, _ in lanelib.hidden_files(self.path)], ["[a].draft"])

    def test_a_hidden_dir_with_no_file_in_it_holds_nothing(self):
        self.exclude("/drafts/")
        os.makedirs(os.path.join(self.path, "drafts", "old"))
        self.assertEqual(lanelib.hidden_files(self.path), [])
        self.assertIn("closed", self.lane("done", "chart-fix"))

    def test_what_new_copied_in_refuses_only_once_it_differs(self):
        # `new` copies what .worktreeinclude names whatever ignores it, info/exclude included.
        self.exclude("/.worktreeinclude", "/.env", "/keys/", "/link", "/up")
        self.write(os.path.join(self.main, ".worktreeinclude"), "/.env\n/keys/\n/link\n/up\n")
        self.write(os.path.join(self.main, ".env"), "PORT=1\n")
        self.write(os.path.join(self.main, "keys", "sub", "dev.key"), "k1\n")
        os.symlink("keys/sub/dev.key", os.path.join(self.main, "link"))  # copied as absolute
        os.symlink("/nowhere", os.path.join(self.main, "up"))
        self.lane("new", "tick-fix")
        self.path = self.lane_path("tick-fix")
        for name in (".env", "keys/sub/dev.key", "link", "up"):
            self.assertTrue(os.path.lexists(os.path.join(self.path, name)), name)
        self.commit("ticks.txt", "ticks\n", cwd=self.path)
        self.git("push", "-q", "origin", "tick-fix:main", cwd=self.path)
        self.write(self.record("tick-fix"), "# LANE: tick-fix\n\n## Next\n- Close the lane.\n")
        self.assertEqual(self.check()[0], 0, self.check()[1])
        for name, text in ((".env", "PORT=2\n"), ("keys/sub/dev.key", "k2\n"),
                           ("keys/mine.key", "k\n")):
            with self.subTest(name=name):
                path = os.path.join(self.path, name)
                old = self.read(path) if os.path.exists(path) else None
                self.write(path, text)
                code, out = self.check()
                self.assertEqual(code, 1, out)
                self.assertIn(name, out)
                self.assertKept(self.run_lane("done", "tick-fix"), name)
                os.unlink(path) if old is None else self.write(path, old)
        self.assertIn("closed", self.lane("done", "tick-fix"))

    def test_a_twin_is_the_same_file_only_in_a_place_of_its_own(self):
        self.exclude("/drafts/", "/notes/", "/a.key", "/b.key", "/c.key", "/d.key")
        self.write(os.path.join(self.path, "drafts", "b.txt"), "x")
        # The main checkout's dir is a link into the lane: its "copy" goes with the lane.
        os.symlink(os.path.join(self.path, "drafts"), os.path.join(self.main, "drafts"))
        # Nor does a link to another of the lane's files with the same content.
        self.write(os.path.join(self.path, "notes", "b.txt"), "x")
        os.symlink(os.path.join(self.path, "drafts"), os.path.join(self.main, "notes"))
        self.write(os.path.join(self.path, "a.key"), "x")
        self.write(os.path.join(self.path, "b.key"), "")  # as a FIFO reads with no writer
        os.symlink(os.path.join(self.path, "a.key"), os.path.join(self.main, "a.key"))
        os.mkfifo(os.path.join(self.main, "b.key"))  # nor is one waited on
        os.symlink("/one", os.path.join(self.path, "c.key"))
        os.symlink("/two", os.path.join(self.main, "c.key"))
        os.symlink("d.txt", os.path.join(self.path, "d.key"))
        self.write(os.path.join(self.main, "d.key"), "d.txt")
        self.assertEqual([p for p, _ in lanelib.hidden_files(self.path, self.main)],
                         ["a.key", "b.key", "c.key", "d.key", "drafts/", "notes/"])
        # Nor does a checkout vouch for itself.
        self.assertEqual(len(lanelib.hidden_files(self.path, self.path)), 6)

    def test_the_listing_runs_no_clean_filter(self):
        ran = os.path.join(self.tmp, "ran")
        self.git("config", "filter.f.clean", f"touch {ran}; cat")
        self.write(os.path.join(self.common, "info", "attributes"), "*.txt filter=f\n")
        self.write(os.path.join(self.path, "chart.txt"), "axes\n")  # its stat differs: status
        self.assertEqual(lanelib.hidden_files(self.path), [])        # would read it
        self.assertFalse(os.path.exists(ran))
        self.git("status", cwd=self.path)
        self.assertTrue(os.path.exists(ran), "the filter is live, so the check above means it")

    def test_a_line_that_is_not_utf8_is_named_all_the_same(self):
        with open(os.path.join(self.common, "info", "exclude"), "ab") as f:
            f.write(b"caf\xe9.txt\n")
        with open(os.path.join(os.fsencode(self.path), b"caf\xe9.txt"), "w") as f:
            f.write("x")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("caf\ufffd.txt", out)

    def test_handover_refuses_over_a_hidden_file(self):
        self.git("push", "-q", "origin", "chart-fix", cwd=self.path)
        self.exclude("notes.txt")
        self.write(os.path.join(self.path, "notes.txt"), "x")
        self.assertKept(self.run_lane("handover", "chart-fix"), "notes.txt", "`handover` never")

    def test_no_answer_is_never_nothing_hidden(self):
        lane_mod = test_cli.load_lane_script()
        spec = importlib.util.spec_from_loader("handoff_check", importlib.machinery.SourceFileLoader(
            "handoff_check", HANDOFF_CHECK))
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        down = mock.patch.object(lanelib, "hidden_files", side_effect=OSError(5, "index broken"))
        with mock.patch.dict(os.environ, self.env, clear=True), down:
            repo = lanelib.resolve(self.main)
            for ask in (lambda: lane_mod.removable(repo, "chart-fix", self.path),
                        lambda: lane_mod.next_hidden(repo, self.path)):
                with self.assertRaisesRegex(lane_mod.LaneError, "index broken"):
                    ask()
            _, fails, _ = check.check(self.path)
        self.assertTrue([f for f in fails if "index broken" in f], fails)

    def test_a_listing_git_cannot_give_refuses(self):
        # A pattern file git can't read is no answer, so it's never "nothing is hidden".
        real = lanelib.subprocess.run

        def failing(argv, *a, **kw):
            if "ls-files" in argv:
                return subprocess.CompletedProcess(argv, 128, b"", b"fatal: index file corrupt")
            return real(argv, *a, **kw)
        with mock.patch.object(lanelib.subprocess, "run", failing):
            with self.assertRaisesRegex(OSError, "index file corrupt"):
                lanelib.hidden_files(self.path)


class UnfetchedBase(Merged):
    """origin/main as this device last fetched it proves a merge only when the fetch works."""

    def setUp(self):
        super().setUp()
        self.git("fetch", "-q", "origin")

    def offline(self):
        os.rename(self.origin, self.origin + ".gone")

    def test_a_failed_fetch_never_closes_on_the_local_copy_of_the_base(self):
        self.offline()
        self.assertKept(self.run_lane("done", "chart-fix"), "origin/main", "fetch", "--abandon")
        os.rename(self.origin + ".gone", self.origin)
        self.assertIn("closed (fully in origin/main)", self.lane("done", "chart-fix"))

    def test_abandon_still_closes(self):
        self.offline()
        self.assertIn("closed (abandoned)", self.lane("done", "chart-fix", "--abandon"))

    def test_a_merged_pr_github_names_at_the_tip_closes_all_the_same(self):
        tip = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 8, "headRefOid": tip}])
        self.offline()
        self.assertIn("PR #8 merged", self.lane("done", "chart-fix"))

    def test_a_base_the_remote_no_longer_has_proves_no_merge(self):
        # A plain fetch succeeds there and leaves the old copy.
        self.git("update-ref", "-d", "refs/heads/main", cwd=self.origin)
        self.git("fetch", "-q", "origin")
        self.assertKept(self.run_lane("done", "chart-fix"), "origin/main", "fetch failed")

    def test_the_base_s_own_remote_is_the_one_fetched(self):
        # The base is on `up`; origin answers, `up` doesn't.
        up = os.path.join(self.tmp, "up.git")
        self.git("clone", "-q", "--bare", self.origin, up, cwd=self.tmp)
        self.git("remote", "add", "up", up)
        self.git("fetch", "-q", "up")
        (cfg,) = self.config_files()
        self.write(cfg, self.read(cfg).replace('"origin/main"', '"up/main"'))
        os.rename(up, up + ".gone")
        self.assertKept(self.run_lane("done", "chart-fix"), "up/main", "fetch")
        os.rename(up + ".gone", up)
        self.assertIn("closed (fully in up/main)", self.lane("done", "chart-fix"))


class AheadOfTheClock(Merged):
    """A record dated past now hides every later turn, commit and merge from what reads its date."""

    def dated(self, off):
        t = time.time() + off  # wall clock
        os.utime(self.record("chart-fix"), (t, t))

    def test_handoff_check_fails_in_each_mode_until_the_record_is_written_again(self):
        self.dated(3600)
        for args in ((), ("--gate",), ("--closing",)):
            with self.subTest(args=args):
                code, out = self.check(*args)
                self.assertEqual(code, 1, out)
                self.assertIn("in the future", out)
        self.assertNotIn("in the future", self.check("--closing", "--abandon")[1])
        self.write_record()
        self.assertEqual(self.check()[0], 0)

    def test_a_clock_step_of_a_few_seconds_passes(self):
        self.dated(lanelib.CLOCK_SLACK - 3)
        self.assertEqual(self.check()[0], 0)

    def test_the_board_lights_handoff(self):
        self.env["FAKE_GH_OUT"] = "[]"
        self.assertIsNone(json.loads(self.lane("ls", "--json"))[0]["handoff_why"])
        self.dated(3600)
        self.assertIn("in the future", json.loads(self.lane("ls", "--json"))[0]["handoff_why"])


class Tips(Merged):
    def test_the_archive_names_each_closed_branch_s_tip(self):
        fix = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.git("switch", "-q", "-c", "chart-more", cwd=self.path)
        self.commit("more.txt", "labels\n", cwd=self.path)
        more = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.lane("done", "chart-fix", "--abandon")
        self.assertEqual(self.archived()["tips"], {"chart-fix": fix, "chart-more": more})

    def test_a_close_cut_short_after_the_removal_keeps_them_for_the_rerun(self):
        self.git("switch", "-q", "--detach", cwd=self.path)
        self.commit("more.txt", "labels\n", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        lane_mod = test_cli.load_lane_script()
        real = lane_mod.remove_worktree

        def then_dies(*args):
            real(*args)
            raise KeyboardInterrupt
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "remove_worktree", then_dies), \
                    self.assertRaises(KeyboardInterrupt):
                lane_mod.cmd_done(argparse.Namespace(id="chart-fix", abandon=True))
        finally:
            os.chdir(cwd)
        self.assertFalse(os.path.isdir(self.path))
        self.lane("done", "chart-fix", "--abandon")
        self.assertEqual(self.archived()["tips"]["HEAD"], head)

    def test_a_removal_refused_with_the_tree_in_place_leaves_none(self):
        # The lane goes on, and a detached commit it leaves behind is not what it closes at.
        self.git("switch", "-q", "--detach", cwd=self.path)
        self.commit("more.txt", "labels\n", cwd=self.path)
        lane_mod = test_cli.load_lane_script()
        cwd = os.getcwd()
        os.chdir(self.main)
        try:
            with mock.patch.dict(os.environ, self.env, clear=True), \
                    mock.patch.object(lane_mod, "remove_worktree",
                                      side_effect=lane_mod.LaneError("two admin dirs")), \
                    self.assertRaisesRegex(lane_mod.LaneError, "two admin dirs"):
                lane_mod.cmd_done(argparse.Namespace(id="chart-fix", abandon=True))
        finally:
            os.chdir(cwd)
        self.assertNotIn("tips", self.lane_json("chart-fix"))
        self.git("switch", "-q", "chart-fix", cwd=self.path)
        self.write_record()
        self.lane("done", "chart-fix")
        self.assertEqual(list(self.archived()["tips"]), ["chart-fix"])

    def test_a_detached_head_is_named_too(self):
        self.git("switch", "-q", "--detach", cwd=self.path)
        self.commit("more.txt", "labels\n", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.lane("done", "chart-fix", "--abandon")
        self.assertEqual(self.archived()["tips"]["HEAD"], head)


if __name__ == "__main__":
    unittest.main()
