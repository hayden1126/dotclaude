"""hooks/lane-guard.sh and hooks/lane-identity.sh, run as Claude Code runs them: the event JSON on
stdin to the bash shim."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from _fixture import HOOKS, LanesRepo
import lanelib  # on sys.path through _fixture
from _fixture import REPO
import test_cli  # by module: a class imported by name would have its tests collected here too

RELATIVE = "Next: another session is building #42.\n"
CLEAN = "Next: lane api-docs builds #42.\n"


def load_down():
    """tests/setup/_down.py, by path: that dir stays off sys.path."""
    spec = importlib.util.spec_from_file_location(
        "_down", os.path.join(REPO, "tests", "setup", "_down.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DOWN = load_down()


class Guard(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("new", "chart-fix")
        self.lane("new", "api-docs")
        self.own = self.record("chart-fix")
        self.other = self.record("api-docs")
        self.status = os.path.join(self.main, "STATUS.md")
        self.cli_data = os.path.join(self.common, "lanes", "chart-fix", "lane.json")

    def write_call(self, cwd, path, content, tool="Write", **inp):
        event = {"session_id": "4c9dfc5e-0000", "cwd": cwd, "hook_event_name": "PreToolUse",
                 "tool_name": tool, "tool_input": {"file_path": path, **inp}}
        if tool == "Write":
            event["tool_input"]["content"] = content
        return self.hook("lane-guard.sh", event)

    def assertDenied(self, out, word):
        self.assertIsNotNone(out, "expected a deny")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(word, out["permissionDecisionReason"])

    def test_matrix(self):
        lane, main = self.lane_path("chart-fix"), self.main
        # (session cwd, target, text) -> denied by which rule, or None for allowed.
        cases = [
            (lane, self.own, CLEAN, None),
            (lane, self.own, RELATIVE, "relative identity"),
            (lane, self.other, CLEAN, "only that lane's own sessions"),
            (lane, self.other, RELATIVE, "only that lane's own sessions"),
            (lane, self.status, CLEAN, None),
            (lane, self.status, RELATIVE, "relative identity"),
            (lane, self.cli_data, CLEAN, "`lane` CLI"),
            (lane, self.cli_data, RELATIVE, "`lane` CLI"),
            (main, self.own, CLEAN, "only that lane's own sessions"),
            (main, self.status, CLEAN, None),
            (main, self.status, RELATIVE, "relative identity"),
            (main, self.cli_data, CLEAN, "`lane` CLI"),
            (main, os.path.join(main, "README.md"), RELATIVE, None),  # not a status file
        ]
        for cwd, path, text, rule in cases:
            with self.subTest(cwd=cwd, path=path, text=text):
                out = self.write_call(cwd, path, text)
                if rule is None:
                    self.assertIsNone(out)
                else:
                    self.assertDenied(out, rule)
        with open(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-guard.log")) as f:
            log = f.read()
        for kind in ("deny relative", "deny other-record", "deny cli-data"):
            self.assertIn(kind, log)

    def test_a_lane_root_status_is_linted_since_it_merges_into_main(self):
        lane = self.lane_path("chart-fix")
        root_status = os.path.join(lane, "STATUS.md")
        self.assertDenied(self.write_call(lane, root_status, RELATIVE), "relative identity")
        self.assertIsNone(self.write_call(lane, root_status, CLEAN))
        # Only the root one: a nested STATUS.md is ordinary content.
        self.assertIsNone(self.write_call(lane, os.path.join(lane, "docs", "STATUS.md"), RELATIVE))

    def test_a_write_through_a_symlinked_record_is_denied(self):
        # Resolved first, <lane>/.lane/STATUS.md through `.lane -> ..` has no .lane part left,
        # and lands outside any repo: both rules were skipped.
        lane = self.lane_path("chart-fix")
        shutil.rmtree(os.path.join(lane, ".lane"))
        os.symlink("..", os.path.join(lane, ".lane"))
        for raw in (os.path.join(lane, ".lane", "STATUS.md"), ".lane/STATUS.md"):
            with self.subTest(raw=raw):
                self.assertDenied(self.write_call(lane, raw, CLEAN), "symlink")

    def test_the_deny_names_the_fix_and_the_phrase(self):
        out = self.write_call(self.lane_path("chart-fix"), self.own, "The other lane owns it.")
        self.assertDenied(out, "the other lane")
        self.assertIn("lane id", out["permissionDecisionReason"])

    def test_each_phrase_is_caught_and_lookalikes_are_not(self):
        lane = self.lane_path("chart-fix")
        for text in ("another session", "Another Claude session", "other session",
                     "this session", "the other lane", "the other session", "my lane",
                     "my session", "another\nsession"):
            with self.subTest(text=text):
                self.assertIsNotNone(self.write_call(lane, self.own, text))
        for text in ("session 4c9dfc5e ended", "other lanes' records", "my lanes list",
                     "sessions overlap", "lane api-docs", "this sessionId"):
            with self.subTest(text=text):
                self.assertIsNone(self.write_call(lane, self.own, text))

    def test_an_edit_is_judged_by_what_it_adds(self):
        lane = self.lane_path("chart-fix")
        self.write(self.own, "## State\nanother session said so\n- a\n- c\n- x\n")
        keep = {"old_string": "another session said so", "new_string": "another session said so!"}
        self.assertIsNone(self.write_call(lane, self.own, None, tool="Edit", **keep))
        add = {"old_string": "x", "new_string": "this session owns it"}
        self.assertIsNotNone(self.write_call(lane, self.own, None, tool="Edit", **add))
        multi = {"edits": [{"old_string": "a", "new_string": "b"},
                           {"old_string": "c", "new_string": "my lane has #42"}]}
        self.assertIsNotNone(self.write_call(lane, self.own, None, tool="MultiEdit", **multi))

    def test_quoted_examples_pass_as_in_handoff_check(self):
        # One lint for both: comments and code quote a phrase, they don't claim anything.
        lane = self.lane_path("chart-fix")
        for text in ("Never write `another session`.", "<!-- not 'this session' -->",
                     "```\nmy lane\n```\n"):
            with self.subTest(text=text):
                self.assertIsNone(self.write_call(lane, self.own, text))
        add = {"old_string": "x", "new_string": "the guard denies `this session`"}
        self.assertIsNone(self.write_call(lane, self.own, None, tool="Edit", **add))
        add = {"old_string": "`this session`", "new_string": "this session"}
        self.assertIsNotNone(self.write_call(lane, self.own, None, tool="Edit", **add))

    def test_an_edit_anchored_on_a_closing_fence_is_judged_in_the_whole_file(self):
        # In the fragment alone the closer reads as an opener and hides the new prose.
        lane = self.lane_path("chart-fix")
        self.write(self.own, "# LANE\n```\ncode\n```\n## Next\n- ship\n")
        edit = {"old_string": "```\n## Next",
                "new_string": "```\nThe other lane owns the parser.\n## Next"}
        self.assertDenied(self.write_call(lane, self.own, None, tool="Edit", **edit),
                          "the other lane")
        multi = {"edits": [{"old_string": "- ship", "new_string": "- ship it"}, edit]}
        self.assertDenied(self.write_call(lane, self.own, None, tool="MultiEdit", **multi),
                          "the other lane")
        inside = {"old_string": "code\n", "new_string": "code\nmy lane\n"}  # inside the fence
        self.assertIsNone(self.write_call(lane, self.own, None, tool="Edit", **inside))

    def test_replace_all_is_applied_to_every_copy(self):
        lane = self.lane_path("chart-fix")
        self.write(self.own, "```\nc\n```\nx\n```\nd\n```\nx\n")
        edit = {"old_string": "```\nx", "new_string": "```\nmy lane: x", "replace_all": True}
        self.assertDenied(self.write_call(lane, self.own, None, tool="Edit", **edit), "my lane")

    def test_a_relative_path_resolves_against_the_session_cwd(self):
        lane = self.lane_path("chart-fix")
        self.assertIsNotNone(self.write_call(lane, ".lane/STATUS.md", RELATIVE))
        self.assertIsNone(self.write_call(lane, ".lane/STATUS.md", CLEAN))

    def lane_file_cases(self):
        """{name: (event, whether a guard that can't run must deny it)}."""
        lane, plain = self.lane_path("chart-fix"), os.path.join(self.tmp, "plain")
        os.makedirs(os.path.join(plain, ".git"))
        link = os.path.join(self.tmp, "link")
        os.symlink(lane, link)
        # Links whose own path shows no lane: a file, and a dir with a new subdir below it.
        alias, records = os.path.join(self.tmp, "notes.md"), os.path.join(self.tmp, "records")
        os.symlink(os.path.join(lane, "STATUS.md"), alias)
        os.symlink(os.path.join(lane, ".lane"), records)
        # A repo whose .lane links out of it, and one whose git dir isn't named .git.
        out, linked = os.path.join(self.tmp, "out"), os.path.join(self.tmp, "linked")
        os.makedirs(out)
        self.git("init", "-q", linked, cwd=self.tmp)
        os.makedirs(os.path.join(linked, ".git", "lanes"))
        os.symlink(out, os.path.join(linked, ".lane"))
        apart, gitdir = os.path.join(self.tmp, "apart"), os.path.join(self.tmp, "gitdir")
        self.git("init", "-q", "--separate-git-dir", gitdir, apart, cwd=self.tmp)
        os.makedirs(os.path.join(gitdir, "lanes", "a"))
        bad = os.path.join(self.tmp, "bad")
        os.makedirs(bad)
        self.write(os.path.join(bad, ".git"), "junk\n")

        def edit(path, cwd=lane, tool="Edit"):
            return {"tool_name": tool, "cwd": cwd, "tool_input": {
                "file_path": path, "old_string": "a", "new_string": "b"}}
        return {
            "own record": (edit(self.own), True), "other record": (edit(self.other), True),
            "write": (edit(self.own, tool="Write"), True),
            "new evidence": (edit(os.path.join(lane, ".lane", "a", "b", "c.md")), True),
            "relative": (edit(".lane/STATUS.md"), True),
            "through a link": (edit(os.path.join(link, "STATUS.md")), True),
            "linked file": (edit(alias), True),
            "below a linked record": (edit(os.path.join(records, "a", "b.md")), True),
            "record linked out": (edit(os.path.join(linked, ".lane", "a.md"), linked), True),
            "separate git dir": (edit(os.path.join(gitdir, "lanes", "a", "lane.json")), True),
            "separate git dir, status": (edit(os.path.join(apart, "STATUS.md")), True),
            "in a git dir": (edit(os.path.join(gitdir, "description")), False),
            "cli data": (edit(self.cli_data), True), "main status": (edit(self.status), True),
            "lane status": (edit(os.path.join(lane, "STATUS.md")), True),
            "unreadable .git": (edit(os.path.join(bad, "STATUS.md")), True),
            "readme": (edit(os.path.join(lane, "README.md")), False),
            "main readme": (edit(os.path.join(self.main, "README.md")), False),
            "nested status": (edit(os.path.join(lane, "docs", "STATUS.md")), False),
            "escaped": (edit(os.path.join(lane, 'a"b.md')), False),
            "no lanes": (edit(os.path.join(plain, "STATUS.md"), plain), False),
            "no lanes, .lane": (edit(os.path.join(plain, ".lane", "STATUS.md"), plain), False),
            "no repo": (edit(os.path.join(self.tmp, "STATUS.md"), self.tmp), False),
            "no path": ({"tool_name": "Edit", "tool_input": {}}, False)}

    def test_a_guard_that_cannot_run_denies_lane_files_only(self):
        cases = self.lane_file_cases()
        results = DOWN.run(self.tmp, "lane-guard.sh", {n: e for n, (e, _) in cases.items()},
                           self.env)
        DOWN.check(self, results, {n: d for n, (_, d) in cases.items()},
                   unseen=("linked file", "below a linked record"))
        with open(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-guard.log")) as f:
            self.assertIn("deny cannot-run it ran past 4 s", f.read())
        for key, (_, _, secs) in results.items():
            self.assertLess(secs, 5, key)  # the hook's own timeout, which allows

    def test_a_missing_git_is_no_verdict(self):
        # The module read "git failed" as "no repo" and allowed the write.
        tools = DOWN.tools_dir(os.path.join(self.tmp, "no-git"))
        env = dict(self.env, PATH=tools)
        for name, (event, denied) in self.lane_file_cases().items():
            with self.subTest(event=name):
                p = subprocess.run([shutil.which("bash"), os.path.join(HOOKS, "lane-guard.sh")],
                                   input=json.dumps(event), capture_output=True, text=True, env=env)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual("could not judge" in p.stdout, denied, p.stdout)

    def test_garbage_names_no_file_so_it_passes(self):
        for script in ("lane-guard.sh", "lane-identity.sh"):
            for payload in ("not json", "[]", '{"tool_name": "Write"}'):
                with self.subTest(script=script, payload=payload):
                    p = subprocess.run(["bash", os.path.join(HOOKS, script)], input=payload,
                                       capture_output=True, text=True, env=self.env)
                    self.assertEqual((p.returncode, p.stdout), (0, ""))


class GuardPlain(LanesRepo):
    init_lanes = False

    def test_a_repo_without_lanes_is_untouched(self):
        out = self.hook("lane-guard.sh", {
            "session_id": "s", "cwd": self.main, "tool_name": "Write",
            "tool_input": {"file_path": os.path.join(self.main, "STATUS.md"), "content": RELATIVE}})
        self.assertIsNone(out)

    def test_a_symlinked_lane_dir_in_a_repo_without_lanes_is_allowed(self):
        # The symlink deny is for lanes repos only; elsewhere `.lane` is just a name.
        os.symlink("..", os.path.join(self.main, ".lane"))
        out = self.hook("lane-guard.sh", {
            "session_id": "s", "cwd": self.main, "tool_name": "Write",
            "tool_input": {"file_path": os.path.join(self.main, ".lane", "STATUS.md"),
                           "content": RELATIVE}})
        self.assertIsNone(out)


class IdentityHook(LanesRepo):
    def setUp(self):
        super().setUp()
        # A branch apart from the id, so a line that named one for the other would show.
        self.lane("new", "chart-fix", "--claim", "42", "--branch", "fix/chart")
        self.lane_dir = self.lane_path("chart-fix")

    def start(self, cwd, source="startup", sid="sess-0001", **extra):
        return self.hook("lane-identity.sh", {"session_id": sid, "cwd": cwd, "source": source,
                                              "hook_event_name": "SessionStart", **extra})

    def test_a_lane_session_learns_its_identity_and_is_registered(self):
        out = self.start(os.path.join(self.lane_dir))
        ctx = out["additionalContext"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        for piece in ("`chart-fix`", "branch `fix/chart`", "#42", "port 5191",
                      self.record("chart-fix"), "read-only", "`lane who", "another session",
                      "`lane addr lead`", "just before each send",
                      # stop-check's wait line and its alternative, taught before any block
                      "`Waiting on <who>: <what>`", "`park me`",
                      # a Keep open lane plans its next item during the wait instead
                      "plans that item now, in plan mode, and never parks"):
            self.assertIn(piece, ctx)
        self.assertNotIn("re-read", ctx)
        (s,) = self.lane_json("chart-fix")["sessions"]
        self.assertEqual((s["session_id"], s["source"]), ("sess-0001", "startup"))
        self.assertIn("startedAt", s)

    def test_the_tray_has_a_line_only_where_it_is_on(self):
        off = self.start(self.lane_dir)["additionalContext"]
        self.assertNotIn("tray", off.lower())
        self.lane("init", "--tray")
        on = self.start(self.lane_dir)["additionalContext"].splitlines()
        (line,) = set(on) - set(off.splitlines())
        self.assertEqual("\n".join(x for x in on if x != line), off)
        for piece in ("Where you have the `tray` tool", "`Waiting on you: T7, T9`", "in the chat"):
            self.assertIn(piece, line)

    def test_plan_start_has_a_line_only_where_it_is_on(self):
        off = self.start(self.lane_dir)["additionalContext"]
        self.assertNotIn("## Start", off)
        self.lane("init", "--plan-start")
        on = self.start(self.lane_dir)["additionalContext"].splitlines()
        (line,) = set(on) - set(off.splitlines())
        self.assertEqual("\n".join(x for x in on if x != line), off)
        for piece in ("`Spend: none`", "`Open choices: none`", "`model: sonnet`", "`Review:`",
                      "not Hayden's approval"):
            self.assertIn(piece, line)
        self.lane("init", "--no-plan-start")
        self.assertEqual(self.start(self.lane_dir)["additionalContext"], off)

    def test_main_stays_main_beside_a_record_naming_it(self):
        # LR1: a record naming the main checkout neither tells main's session it is that lane
        # nor gets the session registered in it.
        rec = dict(self.lane_json("chart-fix"), id="forged", path=self.main)
        self.write(os.path.join(self.common, "lanes", "forged", "lane.json"), json.dumps(rec))
        ctx = self.start(self.main)["additionalContext"]
        self.assertTrue(ctx.startswith("Main checkout of a lanes repo"), ctx)
        self.assertNotIn("forged", ctx)
        self.assertEqual(self.lane_json("forged")["sessions"], [])

    def test_a_switched_lane_is_told_its_checked_out_branch(self):
        # A `git switch` for a follow-up PR leaves lane.json's branch behind.
        self.git("switch", "-q", "-c", "chart-more", cwd=self.lane_dir)
        ctx = self.start(self.lane_dir)["additionalContext"]
        self.assertIn("branch `chart-more`, claims #42", ctx)
        self.assertNotIn("fix/chart", ctx)

    def test_a_detached_lane_is_told_its_commit(self):
        self.git("switch", "-q", "--detach", cwd=self.lane_dir)
        sha = self.git("rev-parse", "HEAD", cwd=self.lane_dir).strip()
        ctx = self.start(self.lane_dir)["additionalContext"]
        self.assertIn(f"`chart-fix`: a detached HEAD at `{sha[:12]}`, claims #42", ctx)
        self.assertNotIn("branch `", ctx)

    def test_an_unusable_head_names_lane_json_s_branch_and_says_so(self):
        # The admin dir is sandbox-writable. git refuses the first; it reports the others, which
        # must not reach the context: a backtick ends the code span, a tag is no branch, and a
        # name that isn't UTF-8 fails the decode.
        admin = self.git("rev-parse", "--absolute-git-dir", cwd=self.lane_dir).strip()
        log = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-identity.log")
        # The hook decodes git's output in the locale's encoding; a single-byte one reads \xff
        # cleanly (valid_branch still refuses it), so the decode reason needs a UTF-8 locale.
        self.env["LC_ALL"] = "C.UTF-8"
        for head, why in ((b"ref: refs/heads/-bad name", "symbolic-ref exit 128"),
                          (b"ref: refs/heads/a`b", "symbolic-ref exit 0, 'refs/heads/a`b'"),
                          (b"ref: refs/tags/v1", "symbolic-ref exit 0, 'refs/tags/v1'"),
                          (b"ref: refs/heads/\xff", "UnicodeDecodeError")):
            with self.subTest(head=head):
                with open(os.path.join(admin, "HEAD"), "wb") as f:
                    f.write(head + b"\n")
                seen = len(self.read(log).splitlines()) if os.path.exists(log) else 0
                ctx = self.start(self.lane_dir)["additionalContext"]
                self.assertIn("branch `fix/chart` (lane.json's: the worktree's HEAD couldn't be "
                              "read), claims #42", ctx)
                self.assertNotIn("a`b", ctx)
                self.assertNotIn("refs/", ctx)
                (line,) = self.read(log).splitlines()[seen:]
                self.assertIn(f"head unreadable lane=chart-fix: {why}", line)

    def identity_module(self):
        spec = importlib.util.spec_from_file_location(
            "lane_identity_t", os.path.join(HOOKS, "lane_identity.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_git_failing_falls_back_to_lane_json_s_branch(self):
        mod = self.identity_module()
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        for error in (OSError("no git"), subprocess.TimeoutExpired(["git"], mod.GIT_WAIT)):
            with self.subTest(error=type(error).__name__):
                with mock.patch.object(mod.lanelib, "git", side_effect=error):
                    self.assertEqual(mod.checked_out(repo, lane),
                                     "branch `fix/chart` (lane.json's: the worktree's HEAD "
                                     "couldn't be read)")

    def test_the_git_calls_fit_inside_the_hook_s_timeout(self):
        # Claude Code kills the hook at its settings.json timeout, which costs the whole line, so
        # a HEAD read that hangs must time out first: the lock wait and both reads (a detached
        # HEAD makes two) fit inside it, with a second to spare for resolve() and the rest. A
        # git that hangs in resolve() leaves no lane to name, so its 60 s doesn't count here.
        mod = self.identity_module()
        with open(os.path.join(os.path.dirname(HOOKS), "settings.json")) as f:
            settings = json.load(f)
        (timeout,) = [h["timeout"] for group in settings["hooks"]["SessionStart"]
                      for h in group["hooks"] if "lane-identity.sh" in h["command"]]
        self.assertLessEqual(mod.LOCK_WAIT + 2 * mod.GIT_WAIT, timeout - 1)
        self.git("switch", "-q", "--detach", cwd=self.lane_dir)
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        with mock.patch.object(mod.lanelib, "git", wraps=mod.lanelib.git) as git:
            self.assertTrue(mod.checked_out(repo, lane).startswith("a detached HEAD at `"))
        self.assertEqual([c.kwargs.get("timeout") for c in git.call_args_list],
                         [mod.GIT_WAIT, mod.GIT_WAIT])

    def test_compact_says_reread_and_keeps_the_session_start(self):
        self.start(self.lane_dir)
        first = self.lane_json("chart-fix")["sessions"][0]["startedAt"]
        out = self.start(self.lane_dir, source="compact")
        self.assertIn("re-read your record", out["additionalContext"])
        sessions = self.lane_json("chart-fix")["sessions"]
        self.assertEqual([(s["session_id"], s["startedAt"]) for s in sessions],
                         [("sess-0001", first)])

    def test_a_fork_is_registered_as_its_own_session(self):
        # /branch and --fork-session start a new session id from a copy of the parent's
        # transcript; the parent's identity line in that copy doesn't register the fork.
        self.start(self.lane_dir)
        out = self.start(self.lane_dir, source="fork", sid="sess-0002")
        self.assertIn("`chart-fix`", out["additionalContext"])
        self.assertNotIn("re-read", out["additionalContext"])
        sessions = self.lane_json("chart-fix")["sessions"]
        self.assertEqual([(s["session_id"], s["source"]) for s in sessions],
                         [("sess-0001", "startup"), ("sess-0002", "fork")])

    def test_main_gets_one_board_line(self):
        out = self.start(self.main)
        self.assertEqual(out["additionalContext"].count("\n"), 0)
        self.assertIn("chart-fix (#42)", out["additionalContext"])
        self.assertIn("`lane ls`", out["additionalContext"])
        self.assertIn("`lane addr <id>`", out["additionalContext"])

    def test_subagents_and_plain_repos_get_nothing(self):
        self.assertIsNone(self.start(self.lane_dir, agent_id="a1"))
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        subprocess.run(["git", "init", "-q", plain], check=True, env=self.env)
        self.assertIsNone(self.start(plain))
        self.assertIsNone(self.start(self.tmp))  # not a repo at all

    def stop(self):
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "Stop"})

    def mirror(self, *parts):
        return os.path.join(self.common, "lanes", "chart-fix", "mirror", *parts)

    def test_a_mirror_left_mid_swap_is_restored_not_deleted(self):
        # A kill between the two renames leaves only mirror.old: the only copy once the worktree
        # is gone. The next run must put it back.
        old = self.mirror() + ".old"
        self.write(os.path.join(old, "STATUS.md"), "the only copy\n")
        shutil.rmtree(os.path.join(self.lane_dir, ".lane"))
        self.stop()
        self.assertEqual(self.read(self.mirror("STATUS.md")), "the only copy\n")
        self.assertFalse(os.path.exists(old))

    def test_the_mirror_never_follows_a_lane_dir_swapped_for_a_link_mid_copy(self):
        # The hook runs unsandboxed after every turn, and the lane's sandbox can write the common
        # dir: lanes/<id> swapped for a link once the lane's record was read had mirror.old
        # removed, and mirror and mirror.new renamed, by paths through it, wherever it led.
        mod = self.identity_module()
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        data = os.path.join(self.common, "lanes", "chart-fix")
        moved = os.path.join(self.tmp, "moved")
        victim = os.path.join(self.tmp, "victim")
        self.write(os.path.join(data, "mirror", "STATUS.md"), "the last mirror\n")
        for name in ("mirror", "mirror.old"):
            self.write(os.path.join(victim, name, "keep.txt"), "not the lane's\n")
        real = mod.lanelib.sync_record

        def sync(*args):
            os.rename(data, moved)
            os.symlink(victim, data)
            return real(*args)

        with mock.patch.object(mod.lanelib, "sync_record", side_effect=sync):
            mod.mirror(repo, lane)
        for name in ("mirror", "mirror.old"):
            with self.subTest(name=name):
                self.assertEqual(self.read(os.path.join(victim, name, "keep.txt")),
                                 "not the lane's\n")
        self.assertEqual(sorted(os.listdir(victim)), ["mirror", "mirror.old"])
        self.assertEqual(self.read(os.path.join(moved, "mirror", "STATUS.md")),
                         self.read(self.record("chart-fix")))

    def test_links_are_mirrored_as_links_and_never_followed(self):
        # Following them copied whatever they reached (`../..`, a home dir, keys) into the
        # mirror and every archive. Evidence must be real files in .lane/artifacts/.
        outside = os.path.join(self.tmp, "outside")
        self.write(os.path.join(outside, "key"), "secret")
        art = os.path.join(self.lane_dir, ".lane", "artifacts")
        os.makedirs(art)
        os.symlink("../..", os.path.join(art, "src"))
        os.symlink(outside, os.path.join(art, "out"))
        os.symlink(os.path.join(outside, "key"), os.path.join(art, "key"))
        self.stop()
        for name in ("src", "out", "key"):
            with self.subTest(name=name):
                self.assertTrue(os.path.islink(self.mirror("artifacts", name)))
        self.assertEqual(sorted(os.listdir(self.mirror("artifacts"))), ["key", "out", "src"])

    def test_a_symlinked_record_is_never_mirrored(self):
        rec = os.path.join(self.lane_dir, ".lane")
        shutil.rmtree(rec)
        os.symlink("..", rec)
        self.start(self.lane_dir)
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "SessionEnd", "reason": "other"})
        self.assertFalse(os.path.exists(self.mirror()))
        self.assertIn("endedAt", self.lane_json("chart-fix")["sessions"][0])
        with open(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-identity.log")) as f:
            self.assertIn("symlink", f.read())

    def test_the_end_is_stamped_before_the_mirror_runs(self):
        # A slow mirror killed at the hook timeout must not cost endedAt. A SystemExit from the
        # mirror stands in for the kill: nothing after it in end() runs.
        self.start(self.lane_dir)
        spec = importlib.util.spec_from_file_location(
            "lane_identity_t", os.path.join(HOOKS, "lane_identity.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        event = {"session_id": "sess-0001", "hook_event_name": "SessionEnd", "reason": "other"}
        with mock.patch.object(mod, "mirror", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                mod.end(repo, lane, event)
        self.assertIn("endedAt", self.lane_json("chart-fix")["sessions"][0])

    def test_dangling_links_and_loops_never_break_the_mirror_or_the_end_stamp(self):
        self.start(self.lane_dir)
        rec = os.path.join(self.lane_dir, ".lane")
        os.symlink(os.path.join(self.tmp, "missing.png"), os.path.join(rec, "gone.png"))
        os.symlink(rec, os.path.join(rec, "loop"))
        self.stop()
        self.assertTrue(os.path.isfile(self.mirror("STATUS.md")))
        self.assertTrue(os.path.islink(self.mirror("gone.png")))
        self.assertTrue(os.path.islink(self.mirror("loop")))
        self.assertTrue(os.path.isfile(self.mirror() + ".stamp"))
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "SessionEnd", "reason": "other"})
        self.assertIn("endedAt", self.lane_json("chart-fix")["sessions"][0])

    @unittest.skipIf(os.geteuid() == 0, "root reads a chmod 0 file")
    def test_a_failed_mirror_still_stamps_the_session_end(self):
        self.start(self.lane_dir)
        secret = os.path.join(self.lane_dir, ".lane", "unreadable.txt")
        self.write(secret, "x")
        os.chmod(secret, 0)
        self.addCleanup(os.chmod, secret, 0o644)
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "SessionEnd", "reason": "other"})
        self.assertIn("endedAt", self.lane_json("chart-fix")["sessions"][0])

    def test_an_unchanged_record_is_not_copied_again(self):
        self.stop()
        self.write(self.mirror("STATUS.md"), "marker\n")  # stands in for a copy the run skipped
        self.stop()
        self.assertEqual(self.read(self.mirror("STATUS.md")), "marker\n")
        time.sleep(0.01)
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- ship\n")
        self.stop()
        self.assertEqual(self.read(self.mirror("STATUS.md")), "# LANE: chart-fix\n## Next\n- ship\n")
        os.remove(self.record("chart-fix"))  # a deletion counts as a change too
        self.stop()
        self.assertFalse(os.path.exists(self.mirror("STATUS.md")))

    def test_a_changed_record_leaves_the_artifacts_mirror_alone(self):
        art = os.path.join(self.lane_dir, ".lane", "artifacts", "big.png")
        self.write(art, "png")
        self.stop()
        inode = os.stat(self.mirror("artifacts", "big.png")).st_ino
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- ship\n")
        self.stop()
        self.assertIn("- ship", self.read(self.mirror("STATUS.md")))
        self.assertEqual(os.stat(self.mirror("artifacts", "big.png")).st_ino, inode)

    def test_a_cut_off_mirror_is_logged_and_finished_by_later_stops(self):
        # No stamp until a run finishes: a stamp on part of a copy would stop the rest for good.
        mod = self.identity_module()
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        for i in range(3):
            self.write(os.path.join(self.lane_dir, ".lane", "artifacts", f"{i}.png"), "png")
        with mock.patch.object(mod, "log") as log:
            mod.mirror(repo, lane, deadline=0)
        self.assertIn("unfinished", log.call_args.args[0])
        self.assertTrue(os.path.isfile(self.mirror("STATUS.md")))
        self.assertEqual(len(os.listdir(self.mirror("artifacts"))), 1)
        self.assertFalse(os.path.exists(self.mirror() + ".stamp"))
        self.stop()
        self.assertEqual(len(os.listdir(self.mirror("artifacts"))), 3)
        self.assertTrue(os.path.isfile(self.mirror() + ".stamp"))

    def test_a_cut_off_mirror_is_never_taken_for_the_one_before_it(self):
        # Moved out and back with their times, the artifacts give the stamped digest again, but
        # the run between, cut off, had taken them out of the mirror.
        mod = self.identity_module()
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        art = os.path.join(self.lane_dir, ".lane", "artifacts")
        extra = [os.path.join(self.lane_dir, ".lane", n) for n in ("x", "y")]
        self.write(os.path.join(art, "a.png"), "png")
        self.stop()
        os.rename(art, os.path.join(self.tmp, "aside"))
        for path in extra:
            self.write(path, "x")
        mod.mirror(repo, lane, deadline=0)
        self.assertFalse(os.path.exists(self.mirror("artifacts")))
        os.rename(os.path.join(self.tmp, "aside"), art)
        for path in extra:
            os.unlink(path)
        self.stop()
        self.assertTrue(os.path.isfile(self.mirror("artifacts", "a.png")))

    def test_a_link_planted_at_the_mirror_is_replaced_never_followed(self):
        victim = os.path.join(self.tmp, "victim")
        self.write(os.path.join(victim, "keep"), "x")
        for old in (False, True):
            with self.subTest(old=old):
                if old:
                    shutil.rmtree(self.mirror())
                    os.unlink(self.mirror() + ".stamp")
                    self.write(os.path.join(self.mirror() + ".old", "STATUS.md"), "old\n")
                os.symlink(victim, self.mirror())
                self.stop()
                self.assertFalse(os.path.islink(self.mirror()))
                self.assertEqual(self.read(self.mirror("STATUS.md")),
                                 self.read(self.record("chart-fix")))
                self.assertEqual(os.listdir(victim), ["keep"])

    def test_a_late_start_shortens_the_mirror_s_time(self):
        # Seconds spent before the copy (git, the lock) come out of it, not out of the margin
        # ahead of the kill.
        mod = self.identity_module()
        repo = mod.lanelib.resolve(self.lane_dir)
        lane = repo.lane_at(self.lane_dir)
        event = {"session_id": "sess-0001", "hook_event_name": "Stop"}
        for spent, left in ((0, mod.MIRROR_BUDGET), (3.5, mod.MIRROR_BY - 3.5)):
            with self.subTest(spent=spent), mock.patch.object(mod, "mirror") as mirror, \
                    mock.patch.object(mod, "T0", time.monotonic() - spent):
                before = time.monotonic()
                mod.end(repo, lane, event)
                self.assertAlmostEqual(mirror.call_args.args[2] - before, left, delta=0.4)

    def test_a_planted_temp_dir_never_blocks_the_mirror(self):
        victim = os.path.join(self.tmp, "victim")
        self.write(os.path.join(victim, "keep"), "x")
        os.symlink(victim, self.mirror() + ".new")
        self.stop()
        self.assertTrue(os.path.isfile(self.mirror("STATUS.md")))
        self.assertEqual(os.listdir(victim), ["keep"])
        self.assertFalse(os.path.lexists(self.mirror() + ".new"))

    @unittest.skipIf(os.geteuid() == 0 or sys.platform == "darwin",
                     "root reads a chmod 0 file; APFS takes no such name")
    def test_a_skipped_name_that_is_not_utf_8_is_still_logged(self):
        path = os.path.join(os.fsencode(self.lane_dir), b".lane", b"\xff")
        with open(path, "w"):
            pass
        os.chmod(path, 0)
        self.stop()
        with open(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-identity.log")) as f:
            self.assertIn("lane=chart-fix skipped 1", f.read())

    def test_a_future_mtime_never_freezes_the_mirror(self):
        # The stamp was the newest mtime: one file dated ahead hid every later change.
        ahead = os.path.join(self.lane_dir, ".lane", "ahead")
        self.write(ahead, "x")
        os.utime(ahead, (4e9, 4e9))
        self.stop()
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- ship\n")
        self.stop()
        self.assertIn("- ship", self.read(self.mirror("STATUS.md")))
        os.chmod(ahead, 0o600)  # nor does a change that moves no mtime
        self.stop()
        self.assertEqual(os.stat(self.mirror("ahead")).st_mode & 0o777, 0o600)

    @unittest.skipIf(os.geteuid() == 0, "root reads a chmod 0 dir")
    def test_an_unlistable_dir_costs_only_itself_and_is_tried_again(self):
        locked = os.path.join(self.lane_dir, ".lane", "locked")
        self.write(os.path.join(locked, "x"), "x")
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o755)
        self.stop()
        self.assertTrue(os.path.isfile(self.mirror("STATUS.md")))
        self.assertFalse(os.path.exists(self.mirror() + ".stamp"))  # or it would never be tried
        os.chmod(locked, 0o755)
        self.stop()
        self.assertTrue(os.path.isfile(self.mirror("locked", "x")))
        self.assertTrue(os.path.isfile(self.mirror() + ".stamp"))

    def test_what_an_older_hook_left_of_a_killed_copy_is_removed(self):
        self.stop()
        for name in (".new", ".old"):
            self.write(os.path.join(self.mirror() + name, "STATUS.md"), "stale\n")
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- ship\n")
        self.stop()
        self.assertIn("- ship", self.read(self.mirror("STATUS.md")))
        for name in (".new", ".old"):
            self.assertFalse(os.path.exists(self.mirror() + name), name)

    def test_the_mirror_s_budget_fits_the_lock_wait_and_the_hook_s_timeout(self):
        mod = self.identity_module()
        with open(os.path.join(os.path.dirname(HOOKS), "settings.json")) as f:
            settings = json.load(f)
        (limit,) = [h["timeout"] for group in settings["hooks"]["Stop"] for h in group["hooks"]
                    if "lane-identity.sh" in h["command"]]
        self.assertLess(mod.MIRROR_BUDGET, mod.LOCK_WAIT)  # a waiting lane still gets the lock
        self.assertLessEqual(mod.MIRROR_BY, limit - 1)

    def test_stop_mirrors_the_record_and_session_end_stamps_it(self):
        self.start(self.lane_dir)
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- ship\n")
        self.write(os.path.join(self.lane_dir, ".lane", "artifacts", "a.png"), "png")
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "Stop"})
        mirror = os.path.join(self.common, "lanes", "chart-fix", "mirror")
        self.assertEqual(self.read(os.path.join(mirror, "STATUS.md")),
                         "# LANE: chart-fix\n## Next\n- ship\n")
        self.assertTrue(os.path.isfile(os.path.join(mirror, "artifacts", "a.png")))
        self.assertNotIn("endedAt", self.lane_json("chart-fix")["sessions"][0])
        self.write(self.record("chart-fix"), "# LANE: chart-fix\n## Next\n- review\n")
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.lane_dir,
                                       "hook_event_name": "SessionEnd", "reason": "clear"})
        self.assertIn("- review", self.read(os.path.join(mirror, "STATUS.md")))
        s = self.lane_json("chart-fix")["sessions"][0]
        self.assertEqual(s["reason"], "clear")
        self.assertIn("endedAt", s)
        # A resume after the end is a new work block: a new entry.
        self.start(self.lane_dir, source="resume")
        self.assertEqual(len(self.lane_json("chart-fix")["sessions"]), 2)


class LeadHeal(test_cli.LeadChain):
    """In the main checkout, the hook relinks the lead record on proof that the session running
    it continues the recorded lead (lanelib.lead_relink): a resume of the recorded session id
    while the recorded process is gone or stopped, a /clear in the recorded process, or a /pass
    successor the pass-last marker names. Each session is a fake claude that runs the hook as
    its child, as Claude Code does, so the `lane lead` the hook runs finds it above."""

    OLD, NEW = "sess-main-0001", "sess-main-0002"  # the recorded session id, and another

    def setUp(self):
        super().setUp()
        self.log_path = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "lane-identity.log")

    def write_record(self, pid, start, sid=OLD, pane="%3"):
        """A lead record as `lane lead` writes one, on this test's server (the runner)."""
        tmux = [self.tmux_sock, os.getpid(), lanelib.proc_start(os.getpid()), pane]
        self.write(self.lead_path, json.dumps({"pid": pid, "procStart": start, "sessionId": sid,
                                               "tmux": tmux if pane else None,
                                               "at": "2026-10-17T09:00:00+00:00"}))
        return self.read(self.lead_path)

    def exited(self):
        """The pid of a process that has exited and been reaped: a lead that is gone."""
        p = subprocess.Popen(["true"])
        p.wait()
        return p.pid

    def marker(self, pane="%3", tab_pane=None, **fields):
        """pass-respawn's pass-last marker for pane, as write_last writes it: the session that
        passed (OLD by default) and the tab it passed in (pane on this test's server)."""
        tab = {"socket": self.tmux_sock, "server_start": int(time.time()) - 600,  # wall clock
               "server_pid": os.getpid(), "pane": tab_pane or pane}
        self.write(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "pass-last", pane[1:] + ".json"),
                   json.dumps({"tab": tab, "from_session": self.OLD,
                               "written_at": time.time() - 1, "shown": False,  # wall clock
                               "replies": [{"prompt_id": "p1", "text": "done", "time": 1.0}],
                               **fields}))

    def run_hook(self, sid, name="SessionStart", source="resume", at=None, before=None,
                 **session):
        """A fake session (session(): its keywords; its session id is sid and its launch dir
        at unless they say) runs hooks/lane_identity.py as its child from at (the main
        checkout by default), with an event for sid there; its pid and the hook's
        {rc, out, err}."""
        at = at or self.main
        event = {"session_id": sid, "cwd": at, "hook_event_name": name,
                 **({"source": source} if name == "SessionStart" else {})}
        session.setdefault("sid", sid)
        session.setdefault("cwd", at)
        (pid,), res = self.runs_in_chain(
            [sys.executable, "-I", os.path.join(HOOKS, "lane_identity.py")], [session],
            run_in=at, stdin=json.dumps(event), before=before)
        self.assertEqual((res["rc"], res["err"]), (0, ""))
        return pid, res

    def hook_in_chain(self, sid, sessions, before=None):
        """run_hook's Stop for sid, from the nearest of a chain of fake sessions (session()
        keywords, file=False for one whose file isn't written yet), each started by the one
        before it; their pids and the hook's {rc, out, err}."""
        event = {"session_id": sid, "cwd": self.main, "hook_event_name": "Stop"}
        pids, res = self.runs_in_chain(
            [sys.executable, "-I", os.path.join(HOOKS, "lane_identity.py")], sessions,
            stdin=json.dumps(event), before=before)
        self.assertEqual((res["rc"], res["err"]), (0, ""))
        return pids, res

    def relinks(self):
        """The hook's relink lines in lane-identity.log."""
        try:
            return [line for line in self.read(self.log_path).splitlines() if " relink " in line]
        except FileNotFoundError:
            return []

    def assertBoardOnly(self, res):
        """SessionStart's output is the board line alone, as before the heal."""
        out = json.loads(res["out"])
        self.assertEqual(list(out), ["hookSpecificOutput"])
        self.assertTrue(out["hookSpecificOutput"]["additionalContext"].startswith(
            "Main checkout of a lanes repo; lanes: chart-fix"))

    def test_a_resume_of_a_gone_lead_relinks_it(self):
        self.write_record(self.exited(), 1)
        pid, res = self.run_hook(self.OLD)
        self.assertLead(pid, self.OLD)
        self.assertBoardOnly(res)
        (line,) = self.relinks()
        self.assertIn(f" relink resume sid={self.OLD} rc=0: lead of {self.main}: session "
                      f"{self.OLD} in proj:@3", line)

    def test_a_resume_beside_the_stopped_lead_relinks_it(self):
        # The incident: the lead sits stopped (Ctrl+Z) while `claude --resume` runs it again.
        (stopped,) = self.start(self.fake(self.main))
        self.session(stopped, sid=self.OLD)  # with its socket: present, yet no twin
        self.stop(stopped)
        self.write_record(stopped, self.starts[stopped])
        pid, _ = self.run_hook(self.OLD)
        self.assertLead(pid, self.OLD)

    def test_a_pass_successor_beside_a_resume_heals_neither(self):
        # lead_of's two continuations are no pick, a successor in the recorded pane and a resume
        # of the recorded id, so neither heals ahead of the other: Hayden picks.
        before = self.write_record(self.exited(), 1)
        self.marker()
        (resumed,) = self.start(self.fake(self.main))
        self.session(resumed, sid=self.OLD, pane="%4")
        self.run_hook(self.NEW, source="startup")  # the successor, in the recorded pane
        self.assertEqual(self.read(self.lead_path), before)
        cfg = self.fake(self.main)
        cfg["env"].update(TMUX=f"{self.tmux_sock},{os.getpid()},0", TMUX_PANE="%3")
        (successor,) = self.start(cfg)
        self.session(successor, sid=self.NEW)
        self.run_hook(self.OLD, pane="%5")  # a resume, in a tab of its own
        self.assertEqual(self.read(self.lead_path), before)
        self.assertEqual(self.relinks(), [])

    def test_a_running_lead_is_never_displaced(self):
        # A resume of its session id elsewhere, and a side chat: the recorded process runs.
        (lead,) = self.start(self.fake(self.main))
        before = self.write_record(lead, self.starts[lead])
        self.run_hook(self.OLD)
        self.run_hook(self.NEW, source="startup", pane="%4")
        self.assertEqual(self.read(self.lead_path), before)
        self.assertEqual(self.relinks(), [])

    def test_a_resume_proves_only_the_session_holding_the_id(self):
        # `claude -p --resume <lead id>` run from a side chat: `lane lead` records the nearest
        # session above the hook, so the proof is about that one. Before the -p's own file
        # exists, the nearest is the side chat, which holds another id; once it does, the -p
        # (no socket) is the nearest, and `lane lead` refuses it.
        before = self.write_record(self.exited(), 1)
        self.hook_in_chain(self.OLD, [dict(sid=self.NEW, pane="%4"), dict(file=False)])
        self.assertEqual(self.read(self.lead_path), before)
        self.assertEqual(self.relinks(), [])
        self.hook_in_chain(self.OLD, [dict(sid=self.NEW, pane="%4"), dict(sid=self.OLD,
                                                                          sock=False)])
        self.assertEqual(self.read(self.lead_path), before)
        (line,) = self.relinks()
        self.assertIn(f" relink resume sid={self.OLD} rc=1: ", line)

    def test_two_resumes_heal_neither(self):
        # Two running resumes of the lead's id are no pick (lanelib.lead_of), so the heal
        # leaves the choice to Hayden, not to whichever heals first.
        before = self.write_record(self.exited(), 1)
        (other,) = self.start(self.fake(self.main))
        self.session(other, sid=self.OLD, pane="%4")
        self.run_hook(self.OLD, name="Stop")
        self.assertEqual(self.read(self.lead_path), before)
        self.assertEqual(self.relinks(), [])

    def test_a_claude_the_running_lead_started_is_no_clear(self):
        # An interactive claude under the lead (its own file, a new id) has the lead above it,
        # but `lane lead` would record the child: only the recorded process itself clears.
        def lead(pids):
            self.before = self.write_record(pids[0], self.starts[pids[0]])

        self.hook_in_chain(self.NEW, [dict(sid=self.OLD), dict(sid=self.NEW)], before=lead)
        self.assertEqual(self.read(self.lead_path), self.before)
        self.assertEqual(self.relinks(), [])

    def test_lane_lead_records_only_the_expected_session(self):
        # The hook passes the proved id along, so a session that changed between the proof
        # and the write is never recorded.
        pid, res = self.act(["lead", "--expect-sid", self.NEW], sid=self.OLD)
        self.assertEqual(res["rc"], 1, res)
        self.assertIn(f"session {self.OLD} runs this, not {self.NEW}", res["err"])
        self.assertIsNone(self.lead())
        pid, res = self.act(["lead", "--expect-sid", self.OLD], sid=self.OLD)
        self.assertEqual(res["rc"], 0, res)
        self.assertLead(pid, self.OLD)

    def test_a_clear_updates_the_session_id(self):
        # /clear keeps the process and starts a new session id, which its session file holds.
        pid, res = self.run_hook(self.NEW, source="clear", before=lambda pids: self.write_record(
            pids[0], self.starts[pids[0]], sid=self.OLD))
        self.assertLead(pid, self.NEW)
        self.assertBoardOnly(res)
        (line,) = self.relinks()
        self.assertIn(f" relink clear sid={self.NEW} rc=0: ", line)

    def test_a_pass_successor_relinks_by_the_marker(self):
        before = self.write_record(self.exited(), 1)
        cases = {
            "no marker": dict(),
            "a stale marker": dict(written_at=time.time() - 300),  # wall clock
            "another session's pass": dict(from_session="sess-other-0001"),
            "another pane's pass": dict(pane="%4"),
            "a tab naming another pane": dict(tab_pane="%4"),
            "a tab on another server": dict(tab=dict(socket=self.tmux_sock, server_start=1,
                                                     server_pid=1, pane="%3")),
            "a written_at that isn't a time": dict(written_at=True),
            "a successor in another pane": dict(at="%4"),
        }
        for why, kw in cases.items():
            with self.subTest(why):
                shutil.rmtree(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "pass-last"), True)
                at = kw.pop("at", "%3")
                if why != "no marker":
                    self.marker(**kw)
                pid, _ = self.run_hook(self.NEW, source="startup", pane=at)
                self.assertEqual(self.read(self.lead_path), before)
                # Ended, or the next case's successor would heal beside a second one in the
                # pane, which is no pick.
                self.kill_ours([pid])
        self.assertEqual(self.relinks(), [])
        self.marker()
        pid, res = self.run_hook(self.NEW, source="startup")
        self.assertLead(pid, self.NEW)
        self.assertBoardOnly(res)
        (line,) = self.relinks()
        self.assertIn(f" relink pass sid={self.NEW} rc=0: ", line)

    def test_a_fresh_session_never_takes_it(self):
        before = self.write_record(self.exited(), 1)
        self.run_hook(self.NEW, source="startup", pane="%9")
        self.run_hook(self.NEW, name="Stop", pane="%9")
        self.assertEqual(self.read(self.lead_path), before)
        self.assertEqual(self.relinks(), [])

    def test_a_lane_session_with_the_recorded_id_never_takes_it(self):
        before = self.write_record(self.exited(), 1)
        _, res = self.run_hook(self.OLD, at=self.path)  # its event and session file in the lane
        self.assertIn("You are lane `chart-fix`", res["out"])
        self.assertEqual(self.relinks(), [])
        # One cd'd to main: the hook sees main, and `lane lead` refuses by its launch dir.
        self.run_hook(self.OLD, name="Stop", cwd=self.path)
        self.assertEqual(self.read(self.lead_path), before)
        (line,) = self.relinks()
        self.assertIn(f" relink resume sid={self.OLD} rc=1: lane: session {self.OLD} launched "
                      f"in {self.path}, outside the main checkout", line)

    def test_a_stop_heals_as_session_start_does(self):
        self.write_record(self.exited(), 1)
        pid, res = self.run_hook(self.OLD, name="Stop")
        self.assertEqual(res["out"], "")
        self.assertLead(pid, self.OLD)

    def test_the_fast_path_runs_no_lane_lead(self):
        # The recorded process runs and runs the hook, with the recorded session id.
        def lead(pids):
            self.before = self.write_record(pids[0], self.starts[pids[0]])

        for name in ("SessionStart", "Stop"):
            with self.subTest(name):
                self.run_hook(self.OLD, name=name, before=lead)
                self.assertEqual(self.read(self.lead_path), self.before)
        self.assertEqual(self.relinks(), [])

    def test_a_malformed_record_changes_nothing(self):
        for bad in ("{not json", json.dumps({"pid": "1", "procStart": 1, "sessionId": self.OLD}),
                    "[" * 100000):
            with self.subTest(bad=bad[:20]):
                self.write(self.lead_path, bad)
                _, res = self.run_hook(self.OLD, source="startup")
                self.assertBoardOnly(res)
                self.run_hook(self.OLD, name="Stop")
                self.assertEqual(self.read(self.lead_path), bad)
        self.assertEqual(self.relinks(), [])

    def test_the_relink_fits_inside_the_hook_s_timeout(self):
        # Claude Code kills the hook at its settings.json timeout: `lane lead` must give up a
        # second ahead of it, leaving room for resolve() and the proof.
        spec = importlib.util.spec_from_file_location(
            "lane_identity_t", os.path.join(HOOKS, "lane_identity.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with open(os.path.join(os.path.dirname(HOOKS), "settings.json")) as f:
            settings = json.load(f)
        timeouts = [h["timeout"] for event in ("SessionStart", "Stop")
                    for group in settings["hooks"][event] for h in group["hooks"]
                    if "lane-identity.sh" in h["command"]]
        self.assertEqual(len(timeouts), 2)
        self.assertLessEqual(mod.RELINK_WAIT, min(timeouts) - 1)


if __name__ == "__main__":
    unittest.main()
