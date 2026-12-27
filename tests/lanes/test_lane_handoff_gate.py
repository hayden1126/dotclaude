"""hooks/handoff_gate.py in a lanes repo: a lane's PR goes ready or merges only while its record
passes handoff-check and its board row's handoff? is clear, from the lane and from the main
checkout; a lead PR that no lane owns takes the plain rule.

judge runs in process. Its children (gh, git, `lane ls --json`, handoff-check) run for real in
the fixture's environment, through a wrapper gh first on PATH: it answers the gate's `pr view`
from FAKE_GATE_PR and `lane ls`'s full PR list from FAKE_GATE_PRS, and hands every other call to
the fixture's fake gh."""
import importlib.util
import json
import os
import subprocess
import time
from unittest import mock

from _fixture import HOOKS, LanesRepo

GOOD = """# STATUS: lead notes

## Direction
- Merge the chart lane.

## Notes for next session
- Review the chart PR, then merge it.
"""


def load():
    spec = importlib.util.spec_from_file_location("handoff_gate", os.path.join(HOOKS,
                                                                              "handoff_gate.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = load()


class Gate(LanesRepo):
    def setUp(self):
        super().setUp()
        # gh resolves o/r from this remote; origin stays the local bare repo.
        self.git("remote", "add", "github", "https://github.com/o/r.git")
        wrap = os.path.join(self.tmp, "gate-bin")
        os.makedirs(wrap)
        self.gh = os.path.join(wrap, "gh")
        with open(self.gh, "w") as f:
            f.write('#!/bin/sh\n'
                    'case "$1 $2" in\n'
                    '"pr view") printf "%s" "$FAKE_GATE_PR"; exit 0;;\n'
                    '"repo view") printf "%s" \'{"viewerPermission": "WRITE", '
                    '"defaultBranchRef": {"name": "main"}}\'; exit 0;;\n'
                    '"alias list") exit 0;;\n'
                    '"pr list") case " $* " in *" --head "*) ;; *) '
                    'printf "%s" "${FAKE_GATE_PRS:-[]}"; exit 0;; esac;;\n'
                    'esac\n'
                    f'exec "{self.fake_bin}/gh" "$@"\n')
        os.chmod(self.gh, 0o755)
        self.env.update(PATH=wrap + os.pathsep + self.env["PATH"], FAKE_GH_MERGED="[]")
        for patch in (mock.patch.object(G, "child_env", lambda: dict(self.env)),
                      mock.patch.object(G, "GH_PATHS", (self.gh,))):
            patch.start()
            self.addCleanup(patch.stop)
        self.lane("new", "chart", "--claim", "42")
        self.path = self.lane_path("chart")
        self.branch = self.lane_json("chart")["branch"]
        self.hook("lane-identity.sh", {"session_id": "sess-0001", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        self.body = self.read(self.record("chart")).replace(
            "## Next\n", "## Next\n- Write the axis test for #42, then run it.\n")
        self.commit("axis.py", "x = 1\n", cwd=self.path)
        self.pr(self.branch, self.git("rev-parse", "HEAD", cwd=self.path).strip())

    def pr(self, branch, oid):
        self.env["FAKE_GATE_PR"] = json.dumps({"number": 7, "headRefName": branch,
                                               "headRefOid": oid, "isCrossRepository": False,
                                               "files": [{"path": "axis.py"}]})

    def finish(self):
        time.sleep(1.05)  # past the session start's one-second resolution
        self.write(self.record("chart"), self.body)

    def judge(self, command, cwd):
        return G.judge({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd,
                        "session_id": "sess-0001"})

    def assertRefused(self, command, cwd, *words):
        verdict = self.judge(command, cwd)
        self.assertIsNotNone(verdict, (command, cwd))
        self.assertEqual(verdict[0], "deny")
        for w in words:
            self.assertIn(w, verdict[1], (command, cwd))
        return verdict[1]


class LaneRule(Gate):
    def test_ready_and_merge_refuse_while_the_record_fails_handoff_check(self):
        # The seeded record has an empty Next block.
        for cwd in (self.path, self.main):
            for command in ("gh pr ready 7", "gh pr merge 7 --squash", "gh pr merge --auto 7"):
                with self.subTest(command=command, cwd=cwd):
                    self.assertRefused(command, cwd, "lane chart", "FAIL",
                                       "Run the handoff skill, then rerun the same command")
        self.assertRefused("gh pr create -t x -b y", self.path, "lane chart", "FAIL")

    def test_merge_from_another_clone_of_the_repo_refuses(self):
        # Review 1, finding 1: the clone has no lanes of its own; the PR's repo does.
        clone = os.path.join(self.tmp, "clone2")
        self.git("clone", "-q", self.origin, clone, cwd=self.tmp)
        self.git("remote", "add", "github", "https://github.com/o/r.git", cwd=clone)
        self.assertRefused("gh pr merge 7", clone, "lane chart", "FAIL")
        self.finish()
        self.assertIsNone(self.judge("gh pr merge 7", clone))

    def test_a_fresh_record_passes_from_the_lane_and_from_main(self):
        self.finish()
        for cwd in (self.path, self.main):
            for command in ("gh pr ready 7", "gh pr merge 7 --squash"):
                with self.subTest(command=command, cwd=cwd):
                    self.assertIsNone(self.judge(command, cwd))
        self.assertIsNone(self.judge("gh pr create -t x -b y", self.path))
        self.assertIsNone(G.local_denies({"tool_input": {"command": "gh pr ready"},
                                          "cwd": self.path}))

    def test_a_record_written_before_a_pass_passes_after_the_new_session_starts(self):
        # Vulcan lane docs (#839): a Keep-open lane wrote its record seconds before /pass, and
        # the gate ran in the new session, which started in plan mode (no write but its plan
        # file) and had written nothing; the PR's head hadn't moved since the record.
        self.body = self.body.replace("## Next\n", "## Next\nKeep open: PR 2 follows for #42.\n")
        self.finish()
        time.sleep(1.05)
        self.hook("lane-identity.sh", {"session_id": "sess-0002", "cwd": self.path,
                                       "source": "startup", "hook_event_name": "SessionStart"})
        for cwd in (self.path, self.main):
            for command in ("gh pr ready 7", "gh pr merge 7 --squash"):
                with self.subTest(command=command, cwd=cwd):
                    self.assertIsNone(self.judge(command, cwd))
        self.assertIsNone(G.local_denies({"tool_input": {"command": "gh pr ready"},
                                          "cwd": self.path}))

    def test_a_record_no_session_of_the_lane_wrote_refuses(self):
        self.write(self.record("chart"), self.body)
        past = time.time() - 3600  # wall clock
        os.utime(self.record("chart"), (past, past))
        # HEAD older still, so only the session check can refuse.
        stamp = f"@{int(past) - 60}"
        subprocess.run(["git", "commit", "-q", "--amend", "--no-edit", "--date", stamp],
                       cwd=self.path, env=dict(self.env, GIT_COMMITTER_DATE=stamp), check=True)
        self.pr(self.branch, self.git("rev-parse", "HEAD", cwd=self.path).strip())
        self.assertRefused("gh pr ready 7", self.path, "lane chart",
                           "predates every session of the lane")

    def test_a_commit_newer_than_the_record_lights_handoff_and_refuses(self):
        self.finish()
        # handoff? wants the commit over a second past the record: dated, not slept for, since the
        # wall clock can step back meanwhile.
        at = int(os.path.getmtime(self.record("chart"))) + 5
        with mock.patch.dict(self.env, GIT_COMMITTER_DATE=f"{at} +0000"):
            self.commit("more.py", "y = 2\n", cwd=self.path)
        self.pr(self.branch, self.git("rev-parse", "HEAD", cwd=self.path).strip())
        (row,) = [r for r in G.lane_rows(self.main) if r["id"] == "chart"]
        self.assertEqual(row["handoff_why"], "a commit is newer than the record: write it again")
        for cwd in (self.path, self.main):
            with self.subTest(cwd=cwd):
                self.assertRefused("gh pr merge 7", cwd, "lane chart", "older than HEAD")
        self.assertIn("older than HEAD", G.local_denies(
            {"tool_input": {"command": "gh pr merge"}, "cwd": self.path}) or "")

    def test_a_merge_after_the_record_refuses_on_handoff_why_alone(self):
        # handoff-check passes; only the board knows a PR from the branch merged since.
        self.finish()
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 60))  # wall clock
        self.env["FAKE_GATE_PRS"] = json.dumps([{"number": 3, "state": "MERGED",
                                                 "headRefName": self.branch, "mergedAt": stamp,
                                                 "createdAt": stamp}])
        for cwd in (self.path, self.main):
            with self.subTest(cwd=cwd):
                self.assertRefused("gh pr merge 7", cwd, "Lane chart's board shows handoff? "
                                   "record last written before a merge")

    def test_a_lane_that_lost_its_record_refuses_until_it_is_back(self):
        # Left out of the board without a word, its merge would take the plain rule, which none
        # gates.
        self.finish()
        rec = os.path.join(self.common, "lanes", "chart", "lane.json")
        saved = self.read(rec)
        for lose in (os.unlink, lambda p: os.chmod(p, 0)):
            if lose is not os.unlink and os.geteuid() == 0:
                continue  # root reads any mode
            lose(rec)
            for cwd in (self.path, self.main):
                with self.subTest(cwd=cwd):
                    self.assertRefused("gh pr merge 7", cwd, "lanes/chart", "lane.json")
            if os.path.exists(rec):
                os.chmod(rec, 0o644)
            self.write(rec, saved)
        self.assertIsNone(self.judge("gh pr merge 7", self.main))

    def test_a_failing_board_fails_closed(self):
        self.finish()
        self.env["FAKE_GATE_PRS"] = "not json"
        # lane ls can't list merged PRs, so every lane's handoff? is lit with that reason.
        self.assertRefused("gh pr merge 7", self.main, "handoff?")


class LeadPr(Gate):
    def test_a_lead_pr_no_lane_owns_takes_the_plain_rule(self):
        self.git("switch", "-q", "-c", "lead-notes")
        self.commit("notes.py", "z = 3\n")
        self.pr("lead-notes", self.git("rev-parse", "HEAD").strip())
        self.assertRefused("gh pr ready 7", self.main,
                           f"cp ~/.claude/templates/STATUS.md {self.main}/STATUS.md")
        self.assertIsNone(self.judge("gh pr merge 7", self.main))  # merge: lanes only
        self.commit("STATUS.md", GOOD)
        self.pr("lead-notes", self.git("rev-parse", "HEAD").strip())
        self.assertIsNone(self.judge("gh pr ready 7", self.main))
        self.assertIsNone(self.judge("gh pr ready 7", self.path))  # from the lane too

    def test_a_lead_pr_after_a_pass_takes_the_plain_rule_by_head_alone(self):
        # A /pass in the main checkout: the session the gate runs in started after STATUS.md was
        # written. Outside a lane only HEAD counts.
        self.git("switch", "-q", "-c", "lead-notes")
        self.commit("STATUS.md", GOOD)
        self.pr("lead-notes", self.git("rev-parse", "HEAD").strip())
        self.write(os.path.join(self.home, ".claude", "sessions", "9.json"),
                   json.dumps({"sessionId": "sess-0001", "cwd": self.main, "pid": 9,
                               "startedAt": int((time.time() + 120) * 1000)}))  # wall clock
        self.assertIsNone(self.judge("gh pr ready 7", self.main))
