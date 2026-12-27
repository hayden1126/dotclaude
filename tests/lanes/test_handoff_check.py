"""skills/handoff/scripts/handoff-check: each check passing and failing, in a plain repo and in a
lane."""
import datetime
import importlib.machinery
import json
import os
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

from _fixture import HANDOFF_CHECK, REPO, LanesRepo, fifo_readers

import lanelib  # on sys.path through _fixture

GOOD = """# STATUS: chart work

## Direction
- Ship the chart fix.

## Notes for next session
- Run the chart tests, then open the PR for #42.
"""
FIRST = "- Run the chart tests, then open the PR for #42."


def marked(marker, text=GOOD):
    """text with marker on the Next block's first item."""
    return text.replace(FIRST, f"{FIRST[:-1]} {marker}.")


class Check(LanesRepo):
    def check(self, cwd=None, *args, **env):
        p = subprocess.run([sys.executable, HANDOFF_CHECK, *args], cwd=cwd or self.main,
                           env=dict(self.env, **env), capture_output=True, text=True, timeout=60)
        self.assertIn(p.returncode, (0, 1), p.stderr)
        return p.returncode, p.stdout

    def session(self, cwd, started, sid="sess-0001", pid=1):
        self.write(os.path.join(self.home, ".claude", "sessions", f"{pid}.json"),
                   json.dumps({"sessionId": sid, "cwd": cwd, "startedAt": int(started * 1000),
                               "pid": pid}))

    def transcript(self, *rows, sid="sess-0001", project="-proj"):
        """Session sid's transcript, holding rows (accepted, prompt, or a line as is)."""
        self.write(os.path.join(self.home, ".claude", "projects", project, f"{sid}.jsonl"),
                   "".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))

    def assertGap(self, result, words):
        code, out = result
        self.assertEqual(code, 1, out)
        self.assertIn(words, out)

    def assertPasses(self, result):
        code, out = result
        self.assertEqual(code, 0, out)
        self.assertIn("handoff complete", out)


def prompt(text="go on"):
    return {"type": "user", "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}}


def accepted(source):
    """An accepted plan's row; source is who decided: "hook", or his click's "user_temporary"."""
    return {"type": "user", "permissionDecision": {"decision": "accept", "source": source},
            "toolUseResult": {"plan": "# Plan", "isAgent": False, "filePath": "/p.md"},
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_1",
                 "content": "User has approved your plan."}]}}


def answered():
    return {"type": "user", "toolUseResult": {"answers": {"Pick?": "A"}, "questions": []},
            "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_2", "content": "answered"}]}}


UNCLICKED = "started without Hayden's click"


class Templates(unittest.TestCase):
    def test_the_seeded_templates_pass_the_lint(self):
        # Both seed status files the guard and handoff-check lint, so a relative phrase in a
        # template would fail every handoff made from it.
        for name in ("STATUS.md", "LANE.md"):
            with open(os.path.join(REPO, "templates", name)) as f:
                self.assertEqual(lanelib.relative_phrases(f.read()), [], name)


    def test_the_handoff_skill_calls_the_script_by_its_skill_path(self):
        # The skill dir is linked live; the ~/.local/bin link waits for the next setup.sh.
        with open(os.path.join(REPO, "skills", "handoff", "SKILL.md")) as f:
            self.assertIn("~/.claude/skills/handoff/scripts/handoff-check", f.read())
        self.assertTrue(os.access(HANDOFF_CHECK, os.X_OK))

    def test_the_lane_template_keeps_no_lane_open(self):
        # Its Next comment names `Keep open:`, and a comment is no line: a fresh lane can close.
        with open(os.path.join(REPO, "templates", "LANE.md")) as f:
            text = f.read()
        self.assertIn("Keep open:", text)
        self.assertIsNone(lanelib.kept_open(lanelib.next_block(text)))

    def test_only_the_lead_runs_lane_done_after_a_merge(self):
        # One owner per ask (design B): the lane sends the lead `merged #N` and never proposes
        # `lane done`, which only the lead can run.
        with open(os.path.join(REPO, "skills", "handoff", "SKILL.md")) as f:
            handoff = f.read()
        self.assertNotIn("Propose `lane done", handoff)
        self.assertIn("merged #N", handoff)
        for doc in (("skills", "lanes", "SKILL.md"), ("docs", "lanes.md")):
            with open(os.path.join(REPO, *doc)) as f:
                text = f.read()
            self.assertIn("Keep open:", text, doc)
            self.assertIn("merged #N", text, doc)

    def test_a_keep_open_lane_passes_itself_once_its_install_is_released(self):
        # `lane done` refuses a Keep open lane, so nothing ends its session: it passes itself
        # (plan-wait, 2026-12-01). CLAUDE.md loads at session start, so a lane holding the
        # install waits for the lead's reinstall to release it (`lane next wait-release`); the
        # lead's "#N chain done" message it replaced was lost in a compaction elsewhere.
        for doc, phrases in (
                (("skills", "handoff", "SKILL.md"),
                 ("as that turn's last act", "run the `pass` skill", "Send the lead `merged #N`",
                  "doesn't repeat step 3", "`[pass]` notice", "`lane next wait-release`",
                  "passes itself, with no message from the lead")),
                (("skills", "lanes", "SKILL.md"),
                 ("Merged with `Keep open:` in its Next", "as its turn's last act",
                  "runs the `pass` skill", "`[pass]` notice", "`lane next wait-release`",
                  "passes itself, with no message from the lead",
                  "with no `Keep open:` line, sending `merged #N` again",
                  "A `Keep open:` lane only writes the record")),
                (("skills", "pass", "SKILL.md"), ("own post-merge pass",)),
                (("docs", "lanes.md"), ("Using the merge wait", "wait-release"))):
            with open(os.path.join(REPO, *doc)) as f:
                text = " ".join(f.read().split())
            for phrase in phrases:
                self.assertIn(phrase, text, doc)
            self.assertNotIn("hold your pass", text, doc)
        with open(os.path.join(REPO, "skills", "lanes", "SKILL.md")) as f:
            lanes = " ".join(f.read().split())
        self.assertNotIn('"#N chain done: run /pass"', lanes)

    def test_a_lane_with_a_next_item_plans_it_during_the_merge_wait(self):
        # Hayden's picks (plan-wait, 2026-12-01): plan at once, keep the cap slot, build early
        # only in .lane-next and only off the queued PR's files, a gh name check first.
        with open(os.path.join(REPO, "skills", "lanes", "SKILL.md")) as f:
            text = " ".join(f.read().split())
        for phrase in ("never sends `park me`", "keeps its cap slot", "`lane next start <b>`",
                       "`lane next check`", "`gh pr list --head <b> --state all`",
                       "`lane next drop`", "`lane next adopt`", "never by switching its folder",
                       "A failed merge", "merge turn that comes before the approval"):
            self.assertIn(phrase, text)
        with open(os.path.join(REPO, "skills", "handoff", "SKILL.md")) as f:
            self.assertNotIn("as the session's last act", f.read())
        with open(os.path.join(REPO, "skills", "lanes", "SKILL.md")) as f:
            text = " ".join(f.read().split())
        self.assertNotIn("as its last act (the lead's `lane done` ends its session)", text)

    def test_the_lead_chain_carries_the_leads_notes_and_names_a_released_hold(self):
        # Hayden readies and merges a draft in one step, so the lead's notes ride every push, not
        # only the ready step; and a PR merged out of order releases the next lane's install,
        # which the lead tells it.
        rules = {("skills", "lanes", "SKILL.md"): (
                     "Lead branch:", "before each push", "the lead's notes through",
                     "git show <sha>:STATUS.md > STATUS.md", "git apply -3 --allow-empty",
                     "lane sync-main <n>",
                     "git merge-base --is-ancestor origin/main",
                     "released your install: merge origin/main, then reinstall"),
                 ("docs", "lanes.md"): ("Lead branch:", "before each push",
                                        "released your install")}
        for doc, phrases in rules.items():
            with open(os.path.join(REPO, *doc)) as f:
                text = f.read()
            self.assertEqual([p for p in phrases if p not in text], [], doc)


class PlainRepo(Check):
    init_lanes = False

    def setUp(self):
        super().setUp()
        self.started = time.time() - 60  # wall clock
        self.session(self.main, self.started)
        # Marker dates count from the session's start date, as handoff-check's do: never from
        # a date the module or test read, which is yesterday's once a run crosses midnight.
        self.day = datetime.date.fromtimestamp(self.started)
        self.status = os.path.join(self.main, "STATUS.md")
        self.commit("STATUS.md", GOOD, msg="Handoff")

    def test_a_complete_handoff_passes(self):
        self.assertPasses(self.check())

    def test_the_tripwire_runs_only_with_lanes(self):
        # A plain repo has no lanes sharing its common dir (DA15/DA16).
        self.write(os.path.join(self.common, "shallow"), "")
        self.assertPasses(self.check())

    def test_leftovers_must_be_named(self):
        self.write(os.path.join(self.main, "scratch.txt"), "x")
        self.assertGap(self.check(), "scratch.txt")
        self.commit("STATUS.md", GOOD + "- scratch.txt is a deliberate local probe, uncommitted.\n")
        self.assertPasses(self.check())

    def test_the_status_file_must_postdate_head(self):
        self.commit("code.py", "x = 1\n")
        past = time.time() - 3600  # wall clock
        os.utime(self.status, (past, past))
        self.session(self.main, past - 60)
        self.assertGap(self.check(), "older than HEAD")

    def test_the_status_file_must_be_written_in_this_session(self):
        self.session(self.main, time.time() + 120)  # wall clock
        self.assertGap(self.check(), "not written during this session")

    def test_gate_skips_the_session_check_outside_a_lane(self):
        # A /pass in a plain checkout: the new session started after the write, and per-process
        # session files are no history to judge the writer by. HEAD still counts.
        self.session(self.main, time.time() + 120)  # wall clock
        self.assertGap(self.check(), "not written during this session")
        self.assertPasses(self.check(None, "--gate"))
        self.commit("code.py", "x = 1\n")
        past = time.time() - 3600  # wall clock
        os.utime(self.status, (past, past))
        self.assertGap(self.check(None, "--gate"), "older than HEAD")

    def test_gate_outside_a_lane_still_fails_a_bad_approval_marker(self):
        self.session(self.main, time.time() + 120)  # wall clock
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        self.assertPasses(self.check(None, "--gate"))
        later = self.day + datetime.timedelta(days=2)
        self.commit("STATUS.md", marked(f"(approved by Hayden {later})"))
        self.assertGap(self.check(None, "--gate"), "dated in the future")
        self.commit("STATUS.md", marked("(approved by Hayden 2026-13-40)"))
        self.assertGap(self.check(None, "--gate"), "malformed approval marker")

    def test_the_session_id_env_picks_the_session(self):
        self.session(self.tmp, time.time() + 120, sid="other-sess", pid=2)  # wall clock
        self.assertPasses(self.check())  # the other session's cwd is elsewhere
        self.assertGap(self.check(CLAUDE_CODE_SESSION_ID="other-sess"), "during this session")

    def test_no_session_found_warns_and_skips(self):
        os.remove(os.path.join(self.home, ".claude", "sessions", "1.json"))
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("warn  session start unknown", out)

    def test_next_must_be_non_empty(self):
        self.commit("STATUS.md", GOOD.split("## Notes")[0] +
                    "## Notes for next session\n<!-- the next step -->\n- <step>\n")
        self.assertGap(self.check(), "## Next")

    def test_relative_identity_only_warns_in_a_plain_repo(self):
        # Old text in a repo with no lanes ("this session's ..." in a long-lived STATUS.md) must
        # not fail every handoff there; with no peers, nobody misreads it.
        self.commit("STATUS.md", GOOD + "- Another session is building #43.\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("warn  relative identity: another session", out)

    def test_agent_worktrees_are_never_leftovers(self):
        agent = os.path.join(self.main, ".claude", "worktrees", "agent-1234")
        self.write(os.path.join(agent, "notes.txt"), "x")
        subprocess.run(["git", "init", "-q", agent], check=True, env=self.env)
        self.write(os.path.join(self.main, ".claude", "worktrees", "loose.txt"), "x")
        self.assertPasses(self.check())

    def plant_filter(self, *scope):
        """A clean and a process filter that would mark a file when run, routed to a tracked file
        made stat-dirty at its size (so `git status` would re-hash it); the marker's path."""
        marker = os.path.join(self.tmp, "filter-ran")
        prog = os.path.join(self.tmp, "filter.sh")
        self.write(prog, f"#!/bin/sh\ntouch {marker}\ncat\n")
        os.chmod(prog, 0o755)
        for key in ("clean", "process"):
            subprocess.run(["git", "config", *scope, f"filter.probe.{key}", prog], cwd=self.main,
                           env=self.env, check=True)
        self.commit("data.txt", "data\n")
        self.write(os.path.join(self.main, ".git", "info", "attributes"), "data.txt filter=probe\n")
        self.commit("STATUS.md", GOOD + "- data.txt holds the fixture.\n")
        os.remove(marker)  # the fixture's own git add ran the filter
        # Last, since a commit refreshes the index and would record the new stat.
        past = time.time() - 7200  # wall clock
        os.utime(os.path.join(self.main, "data.txt"), (past, past))
        return marker

    def test_a_filter_in_the_repos_own_config_fails_and_never_runs(self):
        marker = self.plant_filter()
        result = self.check()
        self.assertFalse(os.path.exists(marker), "the check ran the repo's filter")
        self.assertGap(result, "filter")

    def test_a_repo_local_lfs_extension_fails(self):
        # git-lfs, a filter installed globally, runs an lfs.extension's clean command, so the
        # repo's own one counts as the repo's filter (not probed: no git-lfs at hand).
        subprocess.run(["git", "config", "lfs.extension.x.clean", "prog %f"], cwd=self.main,
                       env=self.env, check=True)
        self.assertGap(self.check(), "sets lfs.extension.x.clean,")
        subprocess.run(["git", "config", "--unset", "lfs.extension.x.clean"], cwd=self.main,
                       env=self.env, check=True)
        subprocess.run(["git", "config", "--global", "lfs.extension.x.clean", "prog %f"],
                       cwd=self.main, env=self.env, check=True)
        self.assertPasses(self.check())

    def test_a_filter_value_holding_a_newline_reads_whole(self):
        # git prints values raw, so a newline in one would split a line-based read.
        subprocess.run(["git", "config", "--global", "filter.x.clean", "a\nb"], cwd=self.main,
                       env=self.env, check=True)
        self.assertPasses(self.check())
        subprocess.run(["git", "config", "filter.y.clean", "c\nd"], cwd=self.main, env=self.env,
                       check=True)
        self.assertGap(self.check(), "sets filter.y.clean,")

    def test_a_signed_head_never_runs_the_repos_gpg_program(self):
        # log.showSignature makes `git log` verify HEAD's signature with gpg.program, which the
        # repo's own config names (review round 1).
        marker = os.path.join(self.tmp, "gpg-ran")
        prog = os.path.join(self.tmp, "gpg.sh")
        self.write(prog, f"#!/bin/sh\ntouch {marker}\nexit 1\n")
        os.chmod(prog, 0o755)
        git = lambda *a: subprocess.run(["git", *a], cwd=self.main, env=self.env, check=True,
                                        capture_output=True, text=True).stdout.strip()
        body = (f"tree {git('rev-parse', 'HEAD^{tree}')}\nparent {git('rev-parse', 'HEAD')}\n"
                "author t <t@t> 1700000000 +0000\ncommitter t <t@t> 1700000000 +0000\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n \n abc\n -----END PGP SIGNATURE-----\n"
                "\nsigned\n")
        raw = os.path.join(self.tmp, "commit")
        self.write(raw, body)
        git("update-ref", "HEAD", git("hash-object", "-t", "commit", "-w", raw))
        git("config", "log.showSignature", "true")
        git("config", "gpg.program", prog)
        # Control: a plain git log does run it, so the check's own run proves something.
        subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=self.main, env=self.env,
                       capture_output=True)
        self.assertTrue(os.path.exists(marker), "the fixture's gpg.program never ran")
        os.remove(marker)
        self.check()
        self.assertFalse(os.path.exists(marker), "the check ran the repo's gpg.program")

    def test_a_filter_from_global_config_passes(self):
        # git lfs install writes its filter to the global config, which the session can't write.
        self.plant_filter("--global")
        self.assertPasses(self.check())

    def test_sandbox_stubs_are_never_leftovers(self):
        # The Bash sandbox mounts /dev/null over protected paths a repo lacks (.claude/hooks in
        # dotclaude); git lists the stub as untracked. A link to /dev/null stands in for the
        # mount, which a test can't make.
        os.makedirs(os.path.join(self.main, ".claude"))
        os.symlink(os.devnull, os.path.join(self.main, ".claude", "hooks"))
        self.assertPasses(self.check())

    def test_an_unreadable_session_file_fails_unless_a_readable_one_names_the_session(self):
        # It may be this session's, holding a later start: the newest readable one in this
        # checkout can't stand in for it. A readable file with the session's id still decides.
        sleeper = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (sleeper.kill(), sleeper.wait()))
        junk_path = os.path.join(self.home, ".claude", "sessions", f"{sleeper.pid}.json")
        for why, junk in {"junk": "{", "deep": "[" * 100000}.items():  # RecursionError in json
            with self.subTest(why):
                self.write(junk_path, junk)
                for env in ({}, {"CLAUDE_CODE_SESSION_ID": "sess-other"}):
                    with self.subTest(env=env):
                        self.assertGap(self.check(**env), f"{junk_path} can't be read")
                self.assertPasses(self.check(CLAUDE_CODE_SESSION_ID="sess-0001"))
        os.unlink(junk_path)
        self.assertPasses(self.check())

    def test_a_dead_pids_unreadable_session_file_never_fails(self):
        # This session's claude runs, so a file named for a pid that is gone isn't its own.
        # Sandboxed, every pid looks gone, so there it still fails.
        dead = subprocess.Popen(["true"])
        dead.wait()
        junk_path = os.path.join(self.home, ".claude", "sessions", f"{dead.pid}.json")
        for why, junk in {"junk": "{", "deep": "[" * 100000}.items():  # RecursionError in json
            with self.subTest(why):
                self.write(junk_path, junk)
                self.assertPasses(self.check())
                self.assertGap(self.check(_LANE_TEST_SANDBOXED="1"), f"{junk_path} can't be read")

    def test_a_leftover_needs_its_repo_relative_path(self):
        self.write(os.path.join(self.main, "src", "scratch.txt"), "x")
        self.commit("STATUS.md", GOOD + "- scratch.txt is a deliberate local probe.\n")
        self.assertGap(self.check(), "src/scratch.txt")
        self.commit("STATUS.md", GOOD + "- src/scratch.txt is a deliberate local probe.\n")
        self.assertPasses(self.check())

    def test_any_heading_starting_with_next_counts(self):
        body = GOOD.split("## Notes")[0]
        for heading in ("## Next session: start here", "## NEXT", "## Next steps"):
            with self.subTest(heading=heading):
                self.commit("STATUS.md", body + heading + "\n- Run the chart tests.\n")
                self.assertPasses(self.check())

    def test_no_status_file_fails(self):
        self.git("rm", "-q", "STATUS.md")
        self.git("commit", "-q", "-m", "drop")
        self.assertGap(self.check(), "no status file")

    def test_a_fifo_status_file_fails_at_once(self):
        # LR8: one that is no regular file reads as none.
        path = os.path.join(self.main, "STATUS.md")
        os.unlink(path)
        os.mkfifo(path)
        self.assertGap(self.check(), "no status file")

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode-000 file")
    def test_an_unreadable_status_file_says_so(self):
        path = os.path.join(self.main, "STATUS.md")
        os.chmod(path, 0)
        try:
            self.assertGap(self.check(), "can't be read")
        finally:
            os.chmod(path, 0o644)

    def test_a_status_file_past_the_limit_fails(self):
        loader = importlib.machinery.SourceFileLoader("handoff_check", HANDOFF_CHECK)
        mod = types.ModuleType(loader.name)
        mod.__file__ = HANDOFF_CHECK
        loader.exec_module(mod)
        self.commit("STATUS.md", GOOD + "x" * mod.STATUS_MAX)
        self.assertGap(self.check(), "runs past")

    def test_a_crlf_status_file_reads_as_lf(self):
        self.commit("STATUS.md", GOOD.replace("\n", "\r\n"))
        self.assertPasses(self.check())

    def test_a_dated_approval_marker_passes(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        self.assertPasses(self.check())

    def test_an_approval_marker_from_before_the_session_fails(self):
        old = self.day - datetime.timedelta(days=1)
        self.commit("STATUS.md", marked(f"(approved by Hayden {old})"))
        self.assertGap(self.check(), "approval marker predates this session: remove it or get a "
                       "fresh approval")

    def test_an_old_marker_on_a_later_item_is_ignored(self):
        old = self.day - datetime.timedelta(days=3)
        self.commit("STATUS.md", GOOD + f"- Then merge it (approved by Hayden {old}).\n")
        self.assertPasses(self.check())

    def test_an_approval_marker_without_a_valid_date_fails(self):
        for marker in ("(approved by Hayden)", "(approved by Hayden 2026-13-40)",
                       "(approved by Hayden yesterday)", "(approved by Hayden 2026-10-12"):
            self.commit("STATUS.md", GOOD + f"- Then merge it {marker}.\n")
            self.assertGap(self.check(), "approval marker")

    def test_an_approval_marker_dated_in_the_future_fails(self):
        # Two days on: past handoff-check's today on either side of a midnight the run crosses.
        later = self.day + datetime.timedelta(days=2)
        self.commit("STATUS.md", marked(f"(approved by Hayden {later})"))
        self.assertGap(self.check(), "approval marker is dated in the future")

    def test_a_first_item_marker_with_an_unknown_session_start_fails(self):
        os.remove(os.path.join(self.home, ".claude", "sessions", "1.json"))
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        self.assertGap(self.check(), "can't confirm this session's start: remove the marker or "
                       "run inside the session")
        # a marker on a later item is still ignored
        self.commit("STATUS.md", GOOD + f"- Then merge it (approved by Hayden {self.day}).\n")
        self.assertPasses(self.check())

    def test_a_marker_after_a_plan_a_hook_started_fails(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        for rows in ([prompt(), accepted("hook")],
                     [prompt(), accepted("user_temporary"), accepted("hook")],
                     [prompt(), accepted("hook"), prompt("/compact Keep the ids.")]):
            self.transcript(*rows)
            for env in ({}, {"CLAUDE_CODE_SESSION_ID": "sess-0001"}):
                with self.subTest(rows=len(rows), env=env):
                    self.assertGap(self.check(**env), "approval marker on the first Next item, "
                                   f"but the newest plan in this session {UNCLICKED}")
        # Without the marker the same session passes: the failure can always be cleared.
        self.commit("STATUS.md", GOOD)
        self.assertPasses(self.check())
        self.commit("STATUS.md", GOOD + f"- Then merge it (approved by Hayden {self.day}).\n")
        self.assertPasses(self.check())

    def test_a_marker_haydens_own_input_can_back_passes(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        for name, rows in (("clicked", [accepted("user_temporary")]),
                           ("typed since", [accepted("hook"), prompt("yes, ship it")]),
                           ("answered since", [accepted("hook"), answered()]),
                           ("clicked since", [accepted("hook"), accepted("user_temporary")]),
                           ("no plan", [prompt()])):
            with self.subTest(name):
                self.transcript(*rows)
                code, out = self.check()
                self.assertPasses((code, out))
                self.assertNotIn("warn", out)

    def test_a_marker_with_no_transcript_only_warns(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        code, out = self.check()
        self.assertPasses((code, out))
        self.assertIn("warn  no transcript found for this session (sess-0001)", out)

    def test_a_marker_with_an_unreadable_transcript_fails_until_it_is_removed(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        self.transcript(prompt(), '{"type":"user","mess')
        self.assertGap(self.check(), "can't confirm Hayden approved the newest plan in this session")
        self.commit("STATUS.md", GOOD)
        self.assertPasses(self.check())

    def test_every_transcript_of_the_session_is_read(self):
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        self.transcript(accepted("user_temporary"))
        self.transcript(prompt(), project="-zother")
        self.assertPasses(self.check())
        self.transcript(accepted("hook"), project="-zother")
        self.assertGap(self.check(), UNCLICKED)

    def test_gate_outside_a_lane_reads_no_transcript(self):
        # No writer session is known there, so whose plan it was can't be asked.
        self.transcript(accepted("hook"))
        self.commit("STATUS.md", marked(f"(approved by Hayden {self.day})"))
        code, out = self.check(None, "--gate", CLAUDE_CODE_SESSION_ID="sess-0001")
        self.assertPasses((code, out))
        self.assertNotIn("warn", out)

    def test_an_approval_marker_outside_next_is_not_checked(self):
        self.commit("STATUS.md", GOOD.replace("## Direction\n", "## Direction\n"
                                              "- Old step (approved by Hayden).\n"))
        self.assertPasses(self.check())


class Approval(unittest.TestCase):
    """lanelib.approval over the Next block: approved, malformed or none (the resume mode)."""

    DAY = datetime.date(2026, 10, 12)

    def state(self, text):
        # A session spanning the year, so only the marker's form decides.
        return lanelib.approval(lanelib.next_block(text), datetime.date(2026, 1, 1),
                                today=datetime.date(2026, 12, 31))

    def test_a_dated_marker_on_the_first_item_is_approved(self):
        self.assertEqual(self.state(marked("(approved by Hayden 2026-10-12)")), lanelib.APPROVED)
        self.assertEqual(self.state(marked("(Approved by Hayden 2026-02-28)", GOOD.replace(
            "Notes for next session", "Next step"))), lanelib.APPROVED)

    def test_a_marker_on_a_later_item_does_not_approve(self):
        self.assertEqual(self.state(GOOD + "- Merge (approved by Hayden 2026-10-12).\n"),
                         lanelib.UNAPPROVED)
        nested = GOOD + "  - Then merge (approved by Hayden 2026-10-12).\n"
        self.assertEqual(self.state(nested), lanelib.UNAPPROVED)

    def test_the_first_items_wrapped_lines_count(self):
        wrapped = GOOD.replace(FIRST, FIRST + "\n  Merge after (approved by Hayden 2026-10-12).")
        self.assertEqual(self.state(wrapped + "- Later step.\n"), lanelib.APPROVED)
        plain = GOOD.replace(FIRST, "Run the chart tests,\nthen merge (approved by Hayden "
                             "2026-10-12).\n- Later step.")
        self.assertEqual(self.state(plain), lanelib.APPROVED)
        self.assertEqual(lanelib.first_item("Do this\n- then that"), "Do this")

    def test_a_marker_dated_before_since_is_stale(self):
        text = marked("(approved by Hayden 2026-10-11)")
        block = lanelib.next_block(text)
        self.assertEqual(lanelib.approval(block, datetime.date(2026, 10, 12)), lanelib.STALE)
        self.assertEqual(lanelib.approval(block, datetime.date(2026, 10, 11)), lanelib.APPROVED)
        # An unknown session start can't confirm the marker is this session's.
        self.assertEqual(lanelib.approval(block, None), lanelib.STALE)
        self.assertEqual(lanelib.approval(lanelib.next_block(GOOD), None), lanelib.UNAPPROVED)
        later = GOOD + "- Merge (approved by Hayden 2020-01-01).\n"
        self.assertEqual(lanelib.approval(lanelib.next_block(later), datetime.date(2026, 10, 12)),
                         lanelib.UNAPPROVED)

    def test_a_marker_dated_after_today_is_stale(self):
        block = lanelib.next_block(marked("(approved by Hayden 2026-10-13)"))
        self.assertEqual(lanelib.approval(block, self.DAY, today=self.DAY), lanelib.STALE)
        self.assertEqual(lanelib.approval(block, self.DAY,
                                          today=datetime.date(2026, 10, 13)), lanelib.APPROVED)

    def test_no_marker_is_unapproved(self):
        self.assertEqual(self.state(GOOD), lanelib.UNAPPROVED)
        self.assertEqual(self.state("# x\n"), lanelib.UNAPPROVED)
        self.assertEqual(lanelib.approval(None), lanelib.UNAPPROVED)
        # Only the Next block counts, and an HTML comment there is not text.
        self.assertEqual(self.state(GOOD.replace("## Direction\n", "## Direction\n- (approved "
                                                 "by Hayden 2026-10-12)\n")), lanelib.UNAPPROVED)
        self.assertEqual(self.state(GOOD + "<!-- (approved by Hayden 2026-10-12) -->\n"),
                         lanelib.UNAPPROVED)

    def test_a_marker_with_a_missing_or_invalid_date_is_malformed(self):
        for marker in ("(approved by Hayden)", "(approved by Hayden 2026-02-30)",
                       "(approved by Hayden on 2026-10-12)", "(approved by Hayden 2026-10-12",
                       "(approved by Hayden 26-10-12)"):
            self.assertEqual(self.state(GOOD + f"- Merge {marker}\n"), lanelib.MALFORMED, marker)

    def test_one_malformed_marker_beside_a_good_one_is_malformed(self):
        self.assertEqual(self.state(marked("(approved by Hayden 2026-10-12)") +
                                    "- B (approved by Hayden)\n"), lanelib.MALFORMED)

    def test_a_keep_open_line_is_a_flag_not_the_first_step(self):
        # A lane with more PRs to come starts Next with `Keep open: <why>`; the step /pass
        # resumes with is the item after it.
        kept = GOOD.replace(FIRST, "Keep open: PR 2 follows.\n" + FIRST)
        self.assertEqual(lanelib.first_item(lanelib.next_block(kept)), FIRST)
        self.assertEqual(self.state(marked("(approved by Hayden 2026-10-12)", kept)),
                         lanelib.APPROVED)
        wrapped = GOOD.replace(FIRST, "- Keep open: PR 2\n  follows.\n" + FIRST)
        self.assertEqual(self.state(marked("(approved by Hayden 2026-10-12)", wrapped)),
                         lanelib.APPROVED)
        # Only an indented line continues the flag, so a plain-text step after it is a step of
        # its own, with or without a blank line between.
        for gap in ("\n", "\n\n"):
            plain = GOOD.replace(FIRST, f"Keep open: PR 2 follows.{gap}Run the chart tests "
                                 "(approved by Hayden 2026-10-12).")
            self.assertEqual(self.state(plain), lanelib.APPROVED, repr(gap))
        # The flag alone is no step, so a marker on it approves nothing.
        alone = GOOD.replace(FIRST, "- Keep open: PR 2 follows (approved by Hayden 2026-10-12).")
        self.assertEqual(lanelib.first_item(lanelib.next_block(alone)), "")
        self.assertEqual(self.state(alone), lanelib.UNAPPROVED)


    def test_the_status_path_follows_the_lane_from_the_toplevel(self):
        # In a lane the toplevel is the lane; lane.json's path (sandbox-writable) is never read.
        repo = lanelib.Repo("/r/lanes/x", "/r/proj/.git")
        self.assertEqual(lanelib.status_path(repo, None), "/r/lanes/x/STATUS.md")
        self.assertEqual(lanelib.status_path(repo, {"path": "/r/lanes/$(evil)\nx"}),
                         "/r/lanes/x/.lane/STATUS.md")


class KeepOpen(unittest.TestCase):
    """lanelib.kept_open: a `Keep open:` item anywhere in Next keeps a merged lane open."""

    def kept(self, body):
        return lanelib.kept_open(lanelib.next_block(f"# LANE: x\n\n## Next\n{body}"))

    def test_each_form_of_the_line_counts(self):
        for body in ("Keep open: PR 2 follows.\n- Write the test.\n",
                     "- Keep open: PR 2 follows.\n",
                     "1. Keep open: PR 2 follows.\n",
                     "**Keep open:** PR 2 follows.\n",
                     "- **Keep open**: PR 2 follows.\n",
                     "keep OPEN: PR 2 follows.\n",
                     "- Write the test.\n- Keep open: PR 2 follows.\n",
                     # A plain line after a step is its own item, never the step's wrap.
                     "- Write the test.\nKeep open: PR 2 follows.\n",
                     "1. Run the smoke.\n\n**Keep open:** PR 2 follows.\n",
                     "Keep open:\n"):
            self.assertIsNotNone(self.kept(body), body)
        self.assertEqual(self.kept("- Step.\n- Keep open: PR 2\n  follows.\n- Last.\n"),
                         "- Keep open: PR 2\n  follows.")

    def test_a_mention_a_comment_or_another_section_does_not(self):
        for body in ("- Drop the `Keep open:` line at the last merge.\n",
                     "<!-- start with `Keep open: <why>` while more PRs follow -->\n- Step.\n",
                     "- Keep it open until PR 2.\n",
                     "- Keep open the PR until review.\n"):
            self.assertIsNone(self.kept(body), body)
        self.assertIsNone(lanelib.kept_open(lanelib.next_block(
            "## State\nKeep open: PR 2.\n\n## Next\n- Step.\n")))
        # A mention that wraps to the start of an indented line is the step's text, not a flag.
        wrapped = "- After PR 2 merges, drop the\n  `Keep open:` line (approved by Hayden 2026-10-12).\n"
        self.assertIsNone(self.kept(wrapped))
        block = lanelib.next_block(f"## Next\n{wrapped}")
        self.assertEqual(lanelib.first_item(block), wrapped.strip())
        self.assertEqual(lanelib.approval(block, datetime.date(2026, 1, 1),
                                          today=datetime.date(2026, 12, 31)), lanelib.APPROVED)
        # A nested bullet is an item of its own, so it can be the flag, and so is an indented
        # first line, which no step wraps into.
        self.assertIsNotNone(self.kept("- Step.\n  - Keep open: PR 2.\n"))
        self.assertIsNotNone(self.kept("  Keep open: PR 2 follows.\n- Step.\n"))
        self.assertIsNone(lanelib.kept_open(None))


class KeptFlag(unittest.TestCase):
    """lanelib.kept_flag: no comment hides `Keep open:`, whatever a renderer takes for one."""

    def test_a_flag_inside_a_comment_still_holds(self):
        for body in ("<!-- Keep open: PR 2 follows. -->\n- Step.\n",
                     "- Step.\n<!--\nKeep open: PR 2 follows.\n-->\n",
                     # Opened in a list item: markdown ends the comment with the item.
                     "-   <!--\nKeep open: PR 2\nx-->\n",
                     # `--` inside: CommonMark 0.30 and GitHub read no comment here at all.
                     "x <!--\nKeep open: PR 2\ny <!--->\n"):
            text = f"# LANE: x\n\n## Next\n{body}"
            self.assertIsNone(lanelib.kept_open(lanelib.next_block(text)), body)
            self.assertIsNotNone(lanelib.kept_flag(text), body)

    def test_a_flag_behind_a_comment_or_commented_under_a_bullet_holds(self):
        # A line-start comment with text in it: the marker-deleting read kept its text in front.
        text = "## Next\nx <!--\n<!-- c -->Keep open: PR 2\n"
        self.assertIsNone(lanelib.comment_flaw(text))
        self.assertEqual(lanelib.kept_flag(text), "Keep open: PR 2")
        # Indented under a bullet, a commented flag still holds, as the docs say.
        self.assertEqual(lanelib.kept_flag("## Next\n- Step.\n  <!-- Keep open: PR 2 -->\n"),
                         "Keep open: PR 2")
        # A whole-line comment once read as a template placeholder (`<...>`) and was dropped.
        self.assertEqual(lanelib.kept_flag("## Next\n- Step.\n<!-- Keep open: PR 2 -->\n"),
                         "Keep open: PR 2")

    def test_a_commented_fence_never_upsets_where_next_ends(self):
        # The commented-out fence's closer has `-->` after it, so it never closes, and the real
        # fence's opener read as its closer: the shell comment then ended Next.
        text = ("## Next\n<!-- old:\n```sh\nmake\n``` -->\n```\n# install first\n```\n"
                "Keep open: PR 2\n")
        self.assertEqual(lanelib.kept_flag(text), "Keep open: PR 2")

    def test_a_heading_in_a_fence_never_ends_next_for_it(self):
        # section() ends Next at the shell comment, so the flag after the fence was lost.
        text = "## Next\n- Run:\n```sh\n# install first\nmake\n```\nKeep open: PR 2.\n"
        self.assertIsNone(lanelib.kept_open(lanelib.next_block(text)))
        self.assertEqual(lanelib.kept_flag(text), "Keep open: PR 2.")

    def test_mentions_and_other_sections_still_dont(self):
        for text in ("## Next\n<!-- start with `Keep open: <why>` while more PRs follow -->\n"
                     "- Step.\n",
                     "## State\n<!-- Keep open: PR 2. -->\n## Next\n- Step.\n",
                     "## Next\n- Step.\n```\n## Other\n```\n## State\nKeep open: PR 2.\n"):
            self.assertIsNone(lanelib.kept_flag(text), text)
        self.assertIsNone(lanelib.kept_flag(None))


class Lane(Check):
    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix", "--claim", "42")
        self.path = self.lane_path("chart-fix")
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.body = self.read(self.record("chart-fix")).replace(
            "## Next\n", "## Next\n- Write the axis test for #42, then run it.\n")

    def finish(self, extra=""):
        time.sleep(1.05)  # past the session start's one-second resolution
        self.write(self.record("chart-fix"), self.body + extra)

    def test_a_complete_lane_handoff_passes(self):
        self.finish()
        self.assertPasses(self.check(cwd=self.path))

    def test_each_tripwire_finding_fails(self):
        # DA15/DA16: the common dir every lane shares.
        self.finish()
        self.write(os.path.join(self.common, "shallow"), "")
        self.write(os.path.join(self.common, "objects", "info", "alternates"), "/x/objects\n")
        code, out = self.check(cwd=self.path)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL  git: shallow exists", out)
        self.assertIn("FAIL  git: objects/info/alternates is not empty", out)

    def test_a_finding_stops_the_check_before_its_git_reads_objects(self):
        # LR9: a fifo over a loose object git status reads (HEAD's commit) would hold that git;
        # on a tripwire finding the check runs no git of its own and fails with the finding.
        self.finish()
        sha = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        loose = os.path.join(self.common, "objects", sha[:2], sha[2:])
        self.assertTrue(os.path.isfile(loose), "HEAD's commit is packed: the case needs it loose")
        os.rename(loose, loose + ".real")
        self.addCleanup(os.rename, loose + ".real", loose)
        self.addCleanup(os.unlink, loose)
        opened = fifo_readers(self, loose)
        code, out = self.check(cwd=self.path)
        self.assertEqual(code, 1, out)
        self.assertIn(f"FAIL  git: objects/{sha[:2]}/{sha[2:]} is a fifo", out)
        self.assertEqual(opened, [])

    def test_a_commondir_in_the_main_checkouts_git_dir_fails(self):
        # DA15/DA16: git takes a commondir file in the main checkout's own .git too, and then
        # answers with that dir, where no lanes config lives. The check still runs, on .git.
        self.finish()
        clean = os.path.join(self.tmp, "clean.git")
        subprocess.run(["git", "init", "-q", "--bare", clean], check=True)
        self.write(os.path.join(self.main, ".git", "commondir"), clean + "\n")
        code, out = self.check(cwd=self.main)
        self.assertEqual(code, 1, out)
        self.assertIn("commondir", out)
        self.assertIn("FAIL  git:", out)

    def test_an_unreadable_lane_record_fails_in_its_checkout(self):
        # Left out of the lanes, the lane's checkout would read as unregistered and check the
        # root STATUS.md instead of the lane record.
        self.finish()
        lane_json = os.path.join(self.common, "lanes", "chart-fix", "lane.json")
        for why, junk in {"junk": "{", "deep": "[" * 100000}.items():  # RecursionError in json
            with self.subTest(why):
                self.write(lane_json, junk)
                code, out = self.check(cwd=self.path)
                self.assertEqual(code, 1, out)
                self.assertIn("FAIL  ", out)
                self.assertIn("matches no lane record", out)
                self.assertIn("lanes/chart-fix/lane.json is not JSON", out)

    def test_the_main_status_is_not_the_lane_record(self):
        self.finish()
        # From main, the root STATUS.md is the file, and there is none.
        self.assertGap(self.check(), "no status file")

    def test_relative_identity_fails_in_a_lanes_repo(self):
        self.finish("\nThe other lane owns #43.\n")
        self.assertGap(self.check(cwd=self.path), "relative identity: the other lane")

    def test_comments_and_code_are_not_linted(self):
        self.finish("\n<!-- never write 'another session' -->\nThe guard denies `this session`.\n"
                    "```\nmy lane: example only\n```\n")
        self.assertPasses(self.check(cwd=self.path))

    def test_claims_must_be_named(self):
        self.body = self.body.replace("#42", "the request")
        self.finish()
        self.assertGap(self.check(cwd=self.path), "claims not named in the record: #42")

    def test_unpushed_commits_warn_until_noted(self):
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.finish()
        code, out = self.check(cwd=self.path)
        self.assertEqual(code, 0, out)
        self.assertIn("1 unpushed commit", out)
        self.finish("\nBranch is unpushed: push waits for Hayden.\n")
        self.assertNotIn("unpushed commit", self.check(cwd=self.path)[1])

    def test_unpushed_counts_the_branch_checked_out_not_lane_json_s(self):
        # A switch for a follow-up PR leaves lane.json's branch behind.
        self.git("switch", "-q", "-c", "chart-more", cwd=self.path)
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.finish()
        self.assertIn("branch chart-more has 1 unpushed commit", self.check(cwd=self.path)[1])

    def test_an_old_pushed_copy_of_lane_json_s_branch_counts_nothing(self):
        # lane.json's name was an old PR's head: its pushed copy is unrelated to the lane's work,
        # so measured against it the fresh branch looked hundreds of commits ahead.
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        old = self.git("commit-tree", tree, "-m", "an old PR's head").strip()
        self.git("update-ref", "refs/remotes/origin/chart-fix", old)
        self.git("switch", "-q", "-c", "chart-more", cwd=self.path)
        self.finish()
        self.assertNotIn("unpushed commit", self.check(cwd=self.path)[1])

    def test_an_unpruned_copy_of_the_checked_out_branch_counts_nothing(self):
        # `lane new --reuse-branch` on a merged PR's old head: fetch never prunes its pushed
        # copy, which sits behind base commits the lane's branch has.
        old = self.git("rev-parse", "HEAD").strip()
        self.commit("later.txt", "on main\n")
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin")
        self.lane("new", "reused", "--branch", "fix/old", "--reuse-branch")
        self.git("update-ref", "refs/remotes/origin/fix/old", old)
        path = self.lane_path("reused")
        self.commit("chart.txt", "axis\n", cwd=path)
        out = self.check(cwd=path)[1]
        self.assertIn("branch fix/old has 1 unpushed commit", out)
        self.git("push", "-q", "origin", "fix/old", cwd=path)  # pushed under its own name
        self.assertNotIn("unpushed commit", self.check(cwd=path)[1])

    def test_a_detached_head_counts_its_own_commits(self):
        self.git("switch", "-q", "--detach", cwd=self.path)
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.finish()
        self.assertIn("detached HEAD has 1 unpushed commit", self.check(cwd=self.path)[1])
        # Pushed under another name, it is not unpushed.
        self.git("push", "-q", "origin", "HEAD:refs/heads/chart-elsewhere", cwd=self.path)
        self.git("fetch", "-q", "origin")
        self.assertNotIn("unpushed commit", self.check(cwd=self.path)[1])

    def test_a_base_no_ref_can_be_fails_without_a_traceback(self):
        # A hand-edited config: the count against its base raised, so no check was reported.
        self.finish()
        (cfg,) = self.config_files()
        text = self.read(cfg)
        good = 'base = "origin/main"\n'
        self.assertIn(good, text)
        for bad in ("base = 5\n", 'base = "origin/ma\\u0000in"\n', "base = [unclosed\n"):
            self.write(cfg, text.replace(good, bad))
            for mode in ((), ("--gate",), ("--closing",)):
                with self.subTest(bad=bad, mode=mode):
                    code, out = self.check(self.path, *mode)
                    self.assertEqual(code, 1, out)
                    self.assertNotIn("Traceback", out)
                    self.assertIn("FAIL  pushed: ", out)
                    self.assertIn(cfg, out)

    def test_a_planted_head_name_falls_back_to_lane_json_s_branch(self):
        # The admin dir is sandbox-writable: a name valid_branch refuses is never used or shown.
        self.commit("chart.txt", "axis\n", cwd=self.path)
        admin = self.git("rev-parse", "--absolute-git-dir", cwd=self.path).strip()
        self.write(os.path.join(admin, "HEAD"), "ref: refs/heads/-bad`name\n")
        self.finish()
        out = self.check(cwd=self.path)[1]
        self.assertIn("branch chart-fix has 1 unpushed commit", out)
        self.assertNotIn("-bad", out)

    def test_a_commit_after_the_record_fails(self):
        self.finish()
        past = time.time() - 3600  # wall clock
        os.utime(self.record("chart-fix"), (past, past))
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.assertGap(self.check(cwd=self.path), "older than HEAD")

    def test_a_record_from_before_the_session_fails(self):
        past = time.time() - 3600  # wall clock
        self.write(self.record("chart-fix"), self.body)
        os.utime(self.record("chart-fix"), (past, past))
        self.assertGap(self.check(cwd=self.path), "during this session")

    def test_closing_judges_freshness_by_head_alone(self):
        # After /pass, the idle new session started after the handoff: the plain check fails
        # the record that `lane done` must accept.
        self.finish()
        time.sleep(1.05)
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.assertGap(self.check(self.path), "during this session")
        code, out = self.check(self.path, "--closing")
        self.assertPasses((code, out))
        self.assertIn("handoff-check --closing: chart-fix", out)
        # HEAD still counts: a commit after the record fails it.
        past = time.time() - 3600  # wall clock
        os.utime(self.record("chart-fix"), (past, past))
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.assertGap(self.check(self.path, "--closing"), "older than HEAD")

    def test_closing_skips_approval(self):
        (start,) = [s["startedAt"] for s in self.lane_json("chart-fix")["sessions"]]
        old = datetime.date.fromtimestamp(lanelib.parse_iso(start)) - datetime.timedelta(days=1)
        self.body = self.body.replace("then run it.", f"then run it (approved by Hayden {old}).")
        self.finish()
        self.assertGap(self.check(self.path), "predates this session")
        self.assertPasses(self.check(self.path, "--closing"))

    def test_gate_accepts_a_record_an_earlier_session_of_the_lane_wrote(self):
        # Vulcan lane docs (#839): the record was written seconds before a /pass, and the new
        # session's start is newer than it. The gate's check accepts any of the lane's sessions.
        self.finish()
        time.sleep(1.05)
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.assertGap(self.check(self.path), "during this session")
        code, out = self.check(self.path, "--gate")
        self.assertPasses((code, out))
        self.assertIn("handoff-check --gate: chart-fix", out)

    def test_gate_still_needs_the_record_newer_than_head(self):
        self.finish()
        past = time.time() - 3600  # wall clock
        os.utime(self.record("chart-fix"), (past, past))
        self.commit("chart.txt", "axis\n", cwd=self.path)
        self.assertGap(self.check(self.path, "--gate"), "older than HEAD")

    def test_gate_fails_a_record_no_session_of_the_lane_wrote(self):
        # Written before the lane's first session started: the brief `lane new` seeded, untouched.
        self.write(self.record("chart-fix"), self.body)
        past = time.time() - 3600  # wall clock
        os.utime(self.record("chart-fix"), (past, past))
        self.assertGap(self.check(self.path, "--gate"), "predates every session of the lane")

    def test_gate_judges_approval_by_the_writers_session(self):
        (start,) = [s["startedAt"] for s in self.lane_json("chart-fix")["sessions"]]
        day = datetime.date.fromtimestamp(lanelib.parse_iso(start))
        old = day - datetime.timedelta(days=1)
        self.body = self.body.replace("then run it.", f"then run it (approved by Hayden {old}).")
        self.finish()
        self.assertGap(self.check(self.path, "--gate"),
                       "approval marker predates the session that wrote the record")
        self.body = self.body.replace(str(old), str(day))
        self.finish()
        time.sleep(1.05)
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.assertPasses(self.check(self.path, "--gate"))

    def set_sessions(self, *starts):
        """lane.json's sessions[], one per start (epoch seconds), as lane-identity writes them."""
        rec = self.lane_json("chart-fix")
        rec["sessions"] = [{"session_id": f"sess-{i:04d}", "source": "startup", "startedAt":
                            datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat()}
                           for i, t in enumerate(starts, 1)]
        self.write(os.path.join(self.common, "lanes", "chart-fix", "lane.json"), json.dumps(rec))

    def test_gate_dates_approval_by_the_writer_not_the_newest_session(self):
        # A record written two days into a session, with that day's approval, then a /pass: the
        # new session starts on a later day. The marker is the writer's, so --gate keeps it.
        now = time.time()  # wall clock
        written = now - 2 * 86400
        day = datetime.date.fromtimestamp(written)
        self.body = self.body.replace("then run it.", f"then run it (approved by Hayden {day}).")
        self.finish()
        self.set_sessions(written - 60, now + 60)
        self.assertPasses(self.check(self.path, "--gate"))
        self.assertGap(self.check(self.path), "not written during this session")

    def mark_today(self):
        """A record with a marker of the lane's first session's day, written now."""
        (start,) = [s["startedAt"] for s in self.lane_json("chart-fix")["sessions"]]
        day = datetime.date.fromtimestamp(lanelib.parse_iso(start))
        self.body = self.body.replace("then run it.", f"then run it (approved by Hayden {day}).")
        self.finish()

    def test_a_marker_after_a_plan_a_hook_started_fails_in_a_lane(self):
        self.mark_today()
        self.transcript(accepted("hook"))
        for mode, who in ((), "this session"), (("--gate",), "the session that wrote the record"):
            with self.subTest(mode=mode):
                self.assertGap(self.check(self.path, *mode), f"newest plan in {who} {UNCLICKED}")
        # The lead's id, as `lane park` passes it on, names no session of the lane.
        self.transcript(accepted("user_temporary"), sid="sess-lead")
        self.assertGap(self.check(self.path, "--gate", CLAUDE_CODE_SESSION_ID="sess-lead"),
                       UNCLICKED)
        self.assertGap(self.check(self.path, CLAUDE_CODE_SESSION_ID="sess-lead"), UNCLICKED)
        self.assertPasses(self.check(self.path, "--closing"))  # approval is skipped there
        self.transcript(accepted("hook"), prompt("yes"))
        self.assertPasses(self.check(self.path))

    def test_gate_reads_the_writers_transcript_not_the_newest_sessions(self):
        self.mark_today()
        time.sleep(1.05)
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.transcript(accepted("user_temporary"))
        self.transcript(accepted("hook"), sid="sess-0002")
        env = {"CLAUDE_CODE_SESSION_ID": "sess-0002"}
        self.assertPasses(self.check(self.path, "--gate", **env))
        self.transcript(accepted("hook"))
        self.transcript(prompt(), sid="sess-0002")
        self.assertGap(self.check(self.path, "--gate", **env), UNCLICKED)

    def test_in_a_lane_the_calling_sessions_own_transcript_is_read(self):
        # A second session started in the lane; the one that runs the check hands off.
        time.sleep(1.05)  # past the first one's start, at its one-second resolution
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.transcript(accepted("hook"))
        self.transcript(accepted("user_temporary"), sid="sess-0002")
        start = max(s["startedAt"] for s in self.lane_json("chart-fix")["sessions"])
        day = datetime.date.fromtimestamp(lanelib.parse_iso(start))
        self.body = self.body.replace("then run it.", f"then run it (approved by Hayden {day}).")
        self.finish()
        self.assertGap(self.check(self.path, CLAUDE_CODE_SESSION_ID="sess-0001"), UNCLICKED)
        self.assertPasses(self.check(self.path, CLAUDE_CODE_SESSION_ID="sess-0002"))
        self.assertPasses(self.check(self.path))  # none named: the newest session of the lane

    def test_gate_in_a_lane_with_no_session_start_fails_a_first_item_marker(self):
        # No writer to date the marker by: in a lane --gate fails it, as the plain check does.
        self.body = self.body.replace("then run it.", "then run it (approved by Hayden 2025-01-01).")
        self.finish()
        self.set_sessions()
        self.assertGap(self.check(self.path, "--gate"), "can't confirm this session's start")

    def test_gate_and_closing_do_not_combine(self):
        self.finish()
        p = subprocess.run([sys.executable, HANDOFF_CHECK, "--gate", "--closing"], cwd=self.path,
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("not allowed with", p.stderr)

    def test_closing_refuses_a_kept_lane(self):
        # More PRs to come: the plain handoff passes, the check `lane done` runs does not.
        self.body = self.body.replace("## Next\n", "## Next\nKeep open: PR 2 follows for #42.\n")
        self.finish()
        self.assertPasses(self.check(self.path))
        self.assertGap(self.check(self.path, "--closing"), "Keep open: PR 2 follows for #42.")
        # `lane done --abandon` passes --abandon on, since it closes a kept lane anyway.
        self.assertPasses(self.check(self.path, "--closing", "--abandon"))

    def test_an_unclosed_comment_fails_naming_its_line(self):
        # The comment's text would read as the record's, hiding a `Keep open:` from --closing.
        # At the end: the template's own comment comes first in Next, and its `-->` would close it.
        self.finish("<!-- Keep open: PR 2 follows.\n")
        line = len(self.body.splitlines()) + 1
        self.assertGap(self.check(self.path), f"an unclosed `<!--` at line {line}")
        self.assertGap(self.check(self.path, "--closing"), f"an unclosed `<!--` at line {line}")
        # `lane done --abandon` closes the lane anyway, as it does a kept one.
        self.assertPasses(self.check(self.path, "--closing", "--abandon"))

    def test_an_opener_quoted_in_code_passes(self):
        self.finish("\n## Backlog\n- An unclosed `<!--` hides `Keep open:`.\n")
        self.assertPasses(self.check(self.path))

    def test_closing_refuses_a_flag_inside_a_comment(self):
        # Whether a renderer shows it depends on the dialect: it holds either way.
        self.finish("<!-- Keep open: PR 2 follows. -->\n")
        self.assertGap(self.check(self.path, "--closing"), "Keep open: PR 2 follows.")
        self.assertPasses(self.check(self.path, "--closing", "--abandon"))

    def test_a_next_with_only_keep_open_has_no_step(self):
        # The flag is no step, so /pass would have nothing to resume with.
        self.body = self.body.replace("- Write the axis test for #42, then run it.\n",
                                      "Keep open: PR 2 follows for #42.\n")
        self.finish()
        self.assertGap(self.check(self.path), "only a `Keep open:` line")
        self.assertPasses(self.check(self.path, "--closing", "--abandon"))

    def test_closing_still_wants_next_a_clean_tree_and_claims(self):
        self.finish()
        self.assertPasses(self.check(self.path, "--closing"))
        self.write(os.path.join(self.path, "scratch.txt"), "x")
        self.assertGap(self.check(self.path, "--closing"), "uncommitted and not named")
        os.remove(os.path.join(self.path, "scratch.txt"))
        self.write(self.record("chart-fix"), self.read(self.record("chart-fix")).replace(
            "- Write the axis test for #42, then run it.\n", ""))
        self.assertGap(self.check(self.path, "--closing"), "## Next")
        self.body = self.body.replace("#42", "the request")
        self.finish()
        self.assertGap(self.check(self.path, "--closing"), "claims not named in the record: #42")



def sized(n):
    """A complete status file of exactly n lines (n >= 7): GOOD with filler in Direction."""
    filler = "".join(f"- Note {i}.\n" for i in range(n - 7))
    text = GOOD.replace("\n## Notes", filler + "\n## Notes")
    assert text.count("\n") == n, n
    return text


class StatusSize(Check):
    """The size check: in a repo opted in with `lane init --status-limit N` a root STATUS.md over
    N lines may not grow past the base's copy, and a lane record may not run past N at all. Every
    other repo only warns, against the default."""

    LIMIT = "10"

    def setUp(self):
        super().setUp()
        self.started = time.time() - 60  # wall clock
        self.session(self.main, self.started)
        self.lane("init", "--status-limit", self.LIMIT)

    def publish(self, n):
        """STATUS.md at n lines on origin/main, the base."""
        self.commit("STATUS.md", sized(n), msg="Handoff on main")
        self.git("push", "-q", "origin", "main")

    def hand_off(self, n):
        """The main checkout's own handoff: STATUS.md at n lines, committed, not pushed."""
        self.commit("STATUS.md", sized(n), msg="Handoff")

    def config(self, line):
        (cfg,) = self.config_files()
        self.write(cfg, self.read(cfg).replace(f"status-limit = {self.LIMIT}\n", "") + line)

    def test_over_the_limit_and_longer_than_main_fails(self):
        self.publish(12)
        self.hand_off(13)
        code, out = self.check()
        self.assertGap((code, out), "13 lines, past the limit of 10")
        self.assertIn("origin/main", out)
        self.assertIn("12", out)
        self.assertGap(self.check(None, "--gate"), "past the limit of 10")

    def test_over_the_limit_but_not_longer_than_main_passes(self):
        # The ratchet: a repo opts in with its STATUS.md already long, and passes while the file
        # doesn't grow past main's copy.
        self.publish(14)
        for n in (13, 14):
            with self.subTest(n=n):
                self.hand_off(n)
                self.assertPasses(self.check())

    def test_under_the_limit_passes_even_when_longer_than_main(self):
        self.publish(7)
        self.hand_off(10)
        self.assertPasses(self.check())

    def test_a_status_file_main_lacks_counts_main_as_empty(self):
        self.hand_off(11)
        self.assertGap(self.check(), "11 lines, past the limit of 10, and grew past its copy at "
                                     "the base (origin/main, 0 lines)")

    def test_a_base_copy_that_is_not_utf8_still_counts(self):
        # Review round 1: a strict decode read main's copy as unreadable and failed a file that
        # shrank.
        text = sized(12).replace("- Note 0.", "- Note caf\xe9.").encode("latin-1")
        with open(os.path.join(self.main, "STATUS.md"), "wb") as f:
            f.write(text)
        self.git("add", "STATUS.md")
        self.git("commit", "-q", "-m", "Handoff on main")
        self.git("push", "-q", "origin", "main")
        self.hand_off(11)
        self.assertPasses(self.check())
        self.hand_off(13)
        self.assertGap(self.check(), "(origin/main, 12 lines)")

    def test_an_unreadable_base_fails_in_an_opted_in_repo(self):
        self.publish(12)
        self.hand_off(13)
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertGap(self.check(), "can't be read to compare: origin/main doesn't resolve")

    def test_a_base_git_cannot_take_fails_without_a_traceback(self):
        # Review round 2: a NUL in the config's base made subprocess raise ValueError, which
        # escaped the check.
        self.publish(12)
        self.hand_off(13)
        (cfg,) = self.config_files()
        text = self.read(cfg)
        self.assertIn('base = "origin/main"\n', text)
        for bad in ('"origin/ma\\u0000in"', "5"):  # review round 3: a number crashed too
            with self.subTest(bad=bad):
                self.write(cfg, text.replace('base = "origin/main"\n', f"base = {bad}\n"))
                code, out = self.check()
                self.assertEqual(code, 1, out)
                self.assertIn("can't be read to compare", out)

    def test_a_bad_limit_fails_in_place_of_opting_out(self):
        self.publish(7)
        self.hand_off(8)
        self.assertPasses(self.check())
        for bad in ('"ten"', "0", "-3", "true", "1.5"):
            with self.subTest(bad=bad):
                self.config(f"status-limit = {bad}\n")
                self.assertGap(self.check(), "status-limit")
                (cfg,) = self.config_files()
                self.write(cfg, self.read(cfg).replace(f"status-limit = {bad}\n",
                                                       f"status-limit = {self.LIMIT}\n"))

    def test_not_opted_in_only_warns(self):
        # Against the default 120. A file in the repo opts nothing in: the opt-in lives in the
        # device's lanes config only (Hayden, 2026-12-19).
        self.lane("init", "--status-limit", "0")
        (cfg,) = self.config_files()
        self.assertNotIn("status-limit", self.read(cfg))
        self.commit(".handoff.toml", "status-limit = 10\nstatus_limit = 10\n")
        self.publish(121)
        self.hand_off(125)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("warn  ", out)
        self.assertIn("125 lines, past the limit of 120", out)
        self.hand_off(119)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("past the limit", out)

    def test_a_lane_record_fails_on_the_limit_alone(self):
        self.lane("new", "chart-fix", "--claim", "42")
        path = self.lane_path("chart-fix")
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        body = self.read(self.record("chart-fix")).replace(
            "## Next\n", "## Next\n- Write the axis test for #42, then run it.\n")
        time.sleep(1.05)  # past the session start's one-second resolution
        self.write(self.record("chart-fix"), body)
        n = body.count("\n")
        self.assertGreater(n, 10)
        self.assertGap(self.check(path), f"{n} lines, past the limit of 10")
        self.assertGap(self.check(path, "--gate"), "past the limit of 10")
        # --closing: the record is about to be archived, so its size stops nothing.
        self.assertPasses(self.check(path, "--closing"))
        self.lane("init", "--status-limit", str(n))
        self.assertPasses(self.check(path))
        self.lane("init", "--status-limit", "0")  # not opted in: at most a warning
        code, out = self.check(path)
        self.assertEqual(code, 0, out)
        self.assertNotIn("past the limit", out)  # the template is far under 120


class StatusSizePlain(Check):
    init_lanes = False

    def test_a_plain_repo_only_warns(self):
        self.session(self.main, time.time() - 60)  # wall clock
        self.commit("STATUS.md", sized(121))
        self.git("push", "-q", "origin", "main")
        self.commit("STATUS.md", sized(130))
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("warn  ", out)
        self.assertIn("130 lines, past the limit of 120", out)


    def test_a_partial_clone_never_fetches_the_base_copy(self):
        # Review round 1: handoff-check runs sandbox-off under park and /pass, and a lazy fetch
        # would run the transport the repo's config names. GIT_NO_LAZY_FETCH keeps it local.
        self.git("config", "uploadpack.allowFilter", "true", cwd=self.origin)
        self.commit("STATUS.md", sized(121))
        self.git("push", "-q", "origin", "main")
        part = os.path.join(self.tmp, "part")
        self.git("clone", "-q", "--filter=blob:none", f"file://{self.origin}", part,
                 cwd=self.tmp)
        self.commit("STATUS.md", sized(122))  # on origin only: the clone lacks this blob
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=part)
        sha = self.git("rev-parse", "origin/main:STATUS.md", cwd=part).strip()
        missing = subprocess.run(["git", "cat-file", "-e", sha], cwd=part, env=dict(
            self.env, GIT_NO_LAZY_FETCH="1"), capture_output=True)
        self.assertNotEqual(missing.returncode, 0, "the clone holds the blob: no case")
        with open(os.path.join(part, "STATUS.md"), "w") as f:
            f.write(sized(130))
        self.git("commit", "-q", "-am", "Handoff", cwd=part)
        self.session(part, time.time() - 60)  # wall clock
        code, out = self.check(part)
        self.assertEqual(code, 0, out)
        self.assertIn("a partial clone may lack the blob", out)
        self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", sha], cwd=part, env=dict(
            self.env, GIT_NO_LAZY_FETCH="1"), capture_output=True).returncode, 0)

    def test_no_transport_runs_on_a_git_without_no_lazy_fetch(self):
        # Review round 2: GIT_NO_LAZY_FETCH exists only from git 2.44 (the PC runs 2.43), so on
        # older git a lazy fetch would run the uploadpack the repo's config names, sandbox-off.
        # GIT_ALLOW_PROTOCOL=none must stop it alone: the variable is dropped here, as such a
        # git ignores it, and a canary uploadpack shows whether any transport ran.
        self.git("config", "uploadpack.allowFilter", "true", cwd=self.origin)
        self.commit("STATUS.md", sized(121))
        self.git("push", "-q", "origin", "main")
        part = os.path.join(self.tmp, "part")
        self.git("clone", "-q", "--filter=blob:none", f"file://{self.origin}", part,
                 cwd=self.tmp)
        self.commit("STATUS.md", sized(122))
        self.git("push", "-q", "origin", "main")
        self.git("fetch", "-q", "origin", cwd=part)
        marker = os.path.join(self.tmp, "uploadpack-ran")
        canary = os.path.join(self.tmp, "canary")
        self.write(canary, f'#!/bin/sh\ntouch "{marker}"\nexec git-upload-pack "$@"\n')
        os.chmod(canary, 0o755)
        self.git("config", "remote.origin.uploadpack", canary, cwd=part)
        loader = importlib.machinery.SourceFileLoader("handoff_check", HANDOFF_CHECK)
        mod = types.ModuleType(loader.name)
        mod.__file__ = HANDOFF_CHECK
        loader.exec_module(mod)
        real = subprocess.run
        repo = lanelib.resolve(part)

        def gap(drop):
            def run(*a, **kw):
                if "env" in kw:
                    kw["env"] = {k: v for k, v in kw["env"].items() if k not in drop}
                return real(*a, **kw)
            with mock.patch.object(mod.subprocess, "run", run), \
                    mock.patch.dict(os.environ, self.env):
                return mod.size_gap(repo, None, sized(130))

        out = gap({"GIT_NO_LAZY_FETCH"})
        self.assertFalse(os.path.exists(marker), "a transport ran")
        self.assertIn("a partial clone may lack the blob", out[1])
        # The canary works: with neither variable, the same read fetches through it.
        out = gap({"GIT_NO_LAZY_FETCH", "GIT_ALLOW_PROTOCOL"})
        self.assertTrue(os.path.exists(marker), "the canary never ran: no case")
        self.assertIn("(origin/main, 122 lines)", out[1])

if __name__ == "__main__":
    unittest.main()
