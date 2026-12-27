"""hooks/plan-check.sh: the PreToolUse(ExitPlanMode) research gate (stdlib only).

A plan with no valid `## Research` section is denied every time; a `none needed:` skip beside a
scope trigger is denied once per window. The transcripts are synthetic, in the shapes 2.1.334
writes (the research-gate spike): a typed prompt is a user entry with string content, a tool_use
sits in an assistant entry, and its tool_result in the next user entry, is_error with
"PreToolUse:ExitPlanMode hook error: <reason>" on a deny.
"""
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOK = os.path.join(REPO, "hooks", "plan-check.sh")
MODULE = os.path.join(REPO, "hooks", "plan_check.py")
FUTURE = "2999-12-31"
SKIP_PLAN = "# Plan\n\n## Research\n\nnone needed: a one-line fix\n\n## Steps\n\n1. {}\n"


def load_module():
    spec = importlib.util.spec_from_file_location("plan_check", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PC = load_module()


def typed(text="plan it"):
    return {"type": "user", "message": {"role": "user", "content": text}}


def use(tid, name="ExitPlanMode", **inp):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(tid, text, error=False):
    block = {"tool_use_id": tid, "type": "tool_result", "content": text}
    if error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}}


def denied(tid, marker="[practices:RESEARCH:skip]"):
    return result(tid, f"PreToolUse:ExitPlanMode hook error: {marker} The plan says ...",
                  error=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.proj = os.path.join(self.tmp, "proj")
        self.pw = os.path.join(self.tmp, "pw")
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.proj)
        self.transcript = os.path.join(self.tmp, "sid.jsonl")
        self.entries(typed())
        self.env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        self.env.update(XDG_STATE_HOME=self.state, CLAUDE_PROJECT_DIR=self.proj)
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        home = mock.patch.object(PC.pc, "passwd_home", return_value=self.pw)
        home.start()
        self.addCleanup(home.stop)

    def entries(self, *rows):
        with open(self.transcript, "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")

    def event(self, plan, **over):
        e = {"session_id": "sid", "transcript_path": self.transcript, "cwd": self.proj,
             "permission_mode": "plan", "hook_event_name": "PreToolUse",
             "tool_name": "ExitPlanMode", "tool_use_id": "t9",
             "tool_input": {"plan": plan, "planFilePath": os.path.join(self.tmp, "p.md")}}
        e.update(over)
        return e

    def decide(self, plan, **over):
        out = PC.decide(self.event(plan, **over))
        return out["hookSpecificOutput"]["permissionDecisionReason"] if out else None

    def log(self):
        try:
            with open(os.path.join(self.state, "dotclaude", "practices", "errors.log")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def research_file(self, rel="research/notes.md", text="# Notes\nsources\n"):
        path = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
        return path


class Missing(Base):
    def assert_missing(self, reason, why):
        self.assertIsNotNone(reason)
        self.assertTrue(reason.startswith("[practices:RESEARCH:missing] "), reason)
        self.assertIn(why, reason)
        self.assertIn("a `## Research` heading followed by a line `none needed: <why>` or a path "
                      "to the saved research file", reason)

    def test_no_section(self):
        self.assert_missing(self.decide("# Plan\n\n1. Do it.\n"), "no Research section")

    def test_heading_present_but_empty(self):
        self.assert_missing(self.decide("# Plan\n\n## Research\n\n## Steps\n1. x\n"),
                            "section is empty")
        self.assert_missing(self.decide("# Plan\n\n## Research\n"), "section is empty")

    def test_none_needed_with_an_empty_why(self):
        for line in ("none needed:", "none needed:   ", "none needed: 42 -", "none needed",
                     "- `none needed:`"):
            with self.subTest(line=line):
                self.assert_missing(self.decide(f"## Research\n{line}\n"), "empty why")

    def test_a_missing_path_is_denied_every_time(self):
        plan = "## Research\nresearch/gone.md\n"
        self.assert_missing(self.decide(plan), "path not found: research/gone.md")
        # a missing deny already in the window doesn't let it through: no deny-once here
        self.entries(typed(), use("t1"), denied("t1", "[practices:RESEARCH:missing]"))
        self.assert_missing(self.decide(plan), "path not found: research/gone.md")

    def test_an_empty_file_or_a_folder_is_no_research_file(self):
        self.research_file("research/empty.md", "")
        self.assert_missing(self.decide("## Research\nresearch/empty.md\n"), "path not found")
        self.assert_missing(self.decide("## Research\nresearch/\n"), "path not found")

    def test_other_text_is_neither_form(self):
        for line in ("I looked around a bit.", "notes.md", "see research/x.md for details"):
            with self.subTest(line=line):
                reason = self.decide(f"## Research\n{line}\n")
                self.assert_missing(reason, "first line is neither `none needed: <why>` nor a "
                                            f"path to an existing non-empty file; got: {line}")
                self.assertNotIn("path not found", reason)

    def test_a_line_that_plainly_is_a_path_says_path_not_found(self):
        for line in ("/abs/gone.md", "~/gone.md", "./gone.md", "a/gone.md", "`a/gone.md`",
                     "[notes](gone.md)"):
            with self.subTest(line=line):
                self.assert_missing(self.decide(f"## Research\n{line}\n"), "path not found: ")

    def test_near_miss_skips_with_no_why(self):
        for line in ("**none needed:**", "> none needed", "1. __none needed__:",
                     "none needed - 42", "None needed ()", "none needed —",
                     "***none needed***:", "**_none needed:_**"):
            with self.subTest(line=line):
                self.assert_missing(self.decide(f"## Research\n{line}\n"), "empty why")

    def test_a_heading_inside_a_fenced_block_does_not_count(self):
        for fence in ("```", "~~~~", "```markdown"):
            with self.subTest(fence=fence):
                close = fence.rstrip("markdown")
                plan = f"# Plan\n\n{fence}\n## Research\nnone needed: example\n{close}\n"
                self.assert_missing(self.decide(plan), "no Research section")

    def test_a_section_after_a_closed_fence_counts(self):
        plan = "# Plan\n\n```\n## Research\n```\n\n### research\n- none needed: a typo\n"
        self.assertIsNone(self.decide(plan))

    def test_the_heading_text_must_be_research(self):
        self.assert_missing(self.decide("## Research notes\nnone needed: x\n"),
                            "no Research section")
        self.assert_missing(self.decide("#Research\nnone needed: x\n"), "no Research section")


class Skip(Base):
    def test_a_skip_with_no_trigger_passes(self):
        self.assertIsNone(self.decide(SKIP_PLAN.format("Fix the typo in the README.")))

    def test_near_miss_skip_forms_count(self):
        for line in ("**none needed:** a typo", "__none needed__: a typo", "*none needed: a typo*",
                     "_none needed: a typo_", "> none needed: a typo", "1. none needed: a typo",
                     "2) none needed: a typo", "> - `none needed: a typo`",
                     "***none needed***: a typo", "**_none needed_**: a typo",
                     "_**none needed:**_ a typo", "_**none needed: a typo**_",
                     "***`none needed`***: a typo"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n\n## Steps\n1. Fix.\n"))
                self.assertIsNotNone(self.decide(f"## Research\n{line}\n\n## Steps\n"
                                                 "1. Add an endpoint.\n"))

    def test_skip_labels_without_a_colon(self):
        for line in ("None needed - a typo fix", "None needed, just a rename",
                     "none needed (rename only)", "none needed; a rename", "none needed. Rename",
                     "none needed – a rename", "none needed—a rename",
                     "none needed a rename", "**None needed** - a typo fix"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))

    def test_unwrap_is_linear(self):
        line = "> " * 150_000 + "none needed: x"
        start = time.monotonic()
        self.assertEqual(PC.unwrap(line), "none needed: x")
        self.assertIsNone(self.decide(f"## Research\n{line}\n"))
        self.assertLess(time.monotonic() - start, 1.0)

    def test_heading_forms_that_count(self):
        for heading in ("# Research", "###### RESEARCH", "## Research ##", "## **Research**",
                        "   ## Research:"):
            with self.subTest(heading=heading):
                self.assertIsNone(self.decide(f"{heading}\n\n`none needed: a typo`\n"))

    def test_a_skip_with_a_trigger_is_denied_once(self):
        plan = SKIP_PLAN.format("Add a new endpoint that checks the access token, then npm "
                                "install zod and write a migration.")
        reason = self.decide(plan)
        self.assertTrue(reason.startswith("[practices:RESEARCH:skip] "), reason)
        self.assertIn("names: endpoint, access token, npm install, migration.", reason)
        self.assertIn("resend the plan unchanged to confirm the skip", reason)
        self.assertIn("a decision record, a new dependency, service, endpoint or table across a "
                      "trust boundary, or a sign-in, permission or data-model change", reason)
        # the resend: the deny's tool_result is in the window
        self.entries(typed(), use("t1", plan="..."), denied("t1"))
        self.assertIsNone(self.decide(plan))

    def test_a_marker_before_the_last_typed_prompt_is_stale(self):
        plan = SKIP_PLAN.format("Change the RLS policy on the orders table.")
        self.entries(typed(), use("t1"), denied("t1"), typed("now do the other thing"))
        self.assertIsNotNone(self.decide(plan))
        # a typed prompt with text blocks counts as typed too
        self.entries(typed(), use("t1"), denied("t1"),
                     {"type": "user", "message": {"content": [{"type": "text", "text": "go"}]}})
        self.assertIsNotNone(self.decide(plan))

    def test_a_dialog_answer_ends_the_window(self):
        # the reviewer's case: skip deny t1, the resend t2 passes and the user rejects it with
        # feedback; a new none-needed plan naming OAuth is a new plan and is denied again
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        rejected = result("t2", "The user doesn't want to proceed with this tool use. The user "
                                "said: use the other provider", error=True)
        self.entries(typed(), use("t1"), denied("t1"), use("t2"), rejected)
        self.assertIn("[practices:RESEARCH:skip]", self.decide(plan))
        # an approval between ends it too
        approved = result("t2", "User has approved your plan. You can now start coding.")
        self.entries(typed(), use("t1"), denied("t1"), use("t2"), approved,
                     use("t3", "Bash"), result("t3", "ok"))
        self.assertIn("[practices:RESEARCH:skip]", self.decide(plan))

    def test_a_plan_a_hook_started_ends_the_window(self):
        # The next plan is a new one, whoever accepted the last.
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        started = dict(result("t2", "User has approved your plan. You can now start coding."),
                       toolUseResult={"plan": "# Plan", "isAgent": False, "filePath": "/p.md"},
                       permissionDecision={"decision": "accept", "source": "hook",
                                           "reasonType": "hook", "reasonCode": "unknown"})
        self.entries(typed(), use("t1"), denied("t1"), use("t2"), started)
        self.assertIn("[practices:RESEARCH:skip]", self.decide(plan))

    def test_an_approval_quoting_the_marker_still_ends_the_window(self):
        # the reviewer's repro: an approval is never is_error and repeats the plan
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        approved = result("t2", "User has approved your plan. You can now start coding.\n\n"
                                "## Approved Plan:\n# Plan\nWe saw [practices:RESEARCH:skip].")
        self.entries(typed(), use("t1"), denied("t1"), use("t2"), approved)
        self.assertIn("[practices:RESEARCH:skip]", self.decide(plan))

    def test_a_rejection_whose_feedback_quotes_the_marker_ends_the_window(self):
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        # Claude Code puts the feedback on a later line than its rejection wording
        rejected = result("t2", "The user doesn't want to proceed with this tool use. The tool "
                                "use was rejected (eg. if it was a file edit, the new_string was "
                                "NOT written to the file). To tell you how to proceed, the user "
                                "said:\n[practices:RESEARCH:skip] is wrong, use the other provider",
                          error=True)
        self.entries(typed(), use("t1"), denied("t1"), use("t2"), rejected)
        self.assertIn("[practices:RESEARCH:skip]", self.decide(plan))

    def test_a_deny_whose_tool_use_is_not_in_the_window_counts(self):
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        self.entries(typed(), denied("t1"))
        self.assertIsNone(self.decide(plan))
        # a missing deny of an unknown id neither counts nor ends the window
        self.entries(typed(), denied("t1"), denied("t2", "[practices:RESEARCH:missing]"))
        self.assertIsNone(self.decide(plan))
        self.entries(typed(), denied("t2", "[practices:RESEARCH:missing]"))
        self.assertIsNotNone(self.decide(plan))
        # an unknown id's other results are ignored, error or not
        self.entries(typed(), denied("t1"), result("t2", "ok"), result("t3", "no", error=True))
        self.assertIsNone(self.decide(plan))

    def test_a_missing_deny_quoting_the_skip_marker_is_no_skip_deny(self):
        # the round-4 reviewer's case: a missing deny's reason quotes the plan's bad line
        bad = "## Research\n[practices:RESEARCH:skip]\n## Steps\nAdd an OAuth sign-in.\n"
        reason = self.decide(bad)
        self.assertTrue(reason.startswith("[practices:RESEARCH:missing]"), reason)
        self.entries(typed(), use("t1"),
                     result("t1", "PreToolUse:ExitPlanMode hook error: " + reason, error=True))
        self.assertIsNotNone(self.decide(SKIP_PLAN.format("Add an OAuth sign-in.")))

    def test_a_marker_counts_only_on_the_first_line(self):
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        # a longer prefix from a later Claude Code still reads as this hook's deny
        self.entries(typed(), use("t1"),
                     result("t1", "x" * 200 + " [practices:RESEARCH:skip] why", error=True))
        self.assertIsNone(self.decide(plan))
        # a marker on a later line is feedback, not a deny
        self.entries(typed(), use("t1"),
                     result("t1", "x" * 20 + "\n[practices:RESEARCH:skip]", error=True))
        self.assertIsNotNone(self.decide(plan))

    def test_a_missing_deny_neither_ends_the_window_nor_counts(self):
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        self.entries(typed(), use("t1"), denied("t1"), use("t2"),
                     denied("t2", "[practices:RESEARCH:missing]"))
        self.assertIsNone(self.decide(plan))
        self.entries(typed(), use("t2"), denied("t2", "[practices:RESEARCH:missing]"))
        self.assertIsNotNone(self.decide(plan))

    def test_a_toolsearch_result_naming_exitplanmode_is_not_an_answer(self):
        plan = SKIP_PLAN.format("Add an OAuth sign-in.")
        found = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t2",
             "content": [{"type": "tool_reference", "tool_name": "ExitPlanMode"}]}]}}
        self.entries(typed(), use("t1"), denied("t1"), use("t2", "ToolSearch"), found)
        self.assertIsNone(self.decide(plan))

    def test_meta_rows_and_tool_results_do_not_end_the_window(self):
        plan = SKIP_PLAN.format("Add a sign-in page.")
        self.entries(typed(), use("t1"), denied("t1"),
                     {"type": "user", "isMeta": True, "message": {"content": "skill body"}},
                     use("t2", "Read"), result("t2", "file text"))
        self.assertIsNone(self.decide(plan))

    def test_the_marker_in_another_tools_result_does_not_count(self):
        plan = SKIP_PLAN.format("Add a sign-in page.")
        self.entries(typed(), use("t1", "Read"), result("t1", "[practices:RESEARCH:skip]"),
                     use("t2", "Bash"), result("t2", "[practices:RESEARCH:skip]", error=True))
        self.assertIsNotNone(self.decide(plan))

    def test_triggers_only_inside_the_section_pass(self):
        plan = ("# Plan\n\n## Research\n\nnone needed: no new endpoint, table or auth change\n"
                "Not a migration either.\n\n## Steps\n\n1. Rename a variable.\n")
        self.assertIsNone(self.decide(plan))

    def test_a_section_runs_to_the_next_heading_of_any_level(self):
        # a sub-heading under Research is plan text, scanned for triggers
        plan = ("## Research\nnone needed: small\n### Detail\nadds an endpoint\n"
                "## Steps\n1. Rename a variable.\n")
        self.assertIn("names: endpoint.", self.decide(plan))
        # a top-level Research above a lower-level Steps no longer hides the steps
        plan = "# Research\nnone needed: small\n## Steps\n1. Add an endpoint.\n"
        self.assertIn("names: endpoint.", self.decide(plan))
        plan = "### Research\nnone needed: small\n## Steps\n1. Add an endpoint.\n"
        self.assertIsNotNone(self.decide(plan))

    def test_a_deeper_research_heading_with_a_file_is_a_decoy(self):
        # the reviewer's case: the plan's own section skips; a step's `### Research` links an
        # existing file under an OAuth step, which mustn't stand in for the plan's research
        path = self.research_file()
        plan = ("# Plan\n\n## Research\n\nnone needed: small\n\n## Steps\n\n"
                f"1. Switch to OAuth\n### Research\n{path}\n")
        self.assertIn("names: OAuth.", self.decide(plan))
        # the round-4 reviewer's cases: the plan's own section is an H1 Research
        plan = ("# Research\n\nnone needed: small\n\n## Steps\n\n"
                f"1. Switch to OAuth\n### Research\n{path}\n")
        self.assertIn("names: OAuth.", self.decide(plan))
        plan = f"# Research\nCompare libs.\n## Steps\n1. Add OAuth\n### Research\n{path}\n"
        self.assertIn("[practices:RESEARCH:missing]", self.decide(plan))

    def test_a_title_named_research_is_no_section(self):
        # the round-3 reviewer's case: an H1 title "Research" above the plan's real section
        plan = ("# Research\n\nCompare two caching libraries.\n\n## Research\n\n"
                "none needed: reading only\n\n## Steps\n1. Read docs.\n")
        self.assertIsNone(self.decide(plan))
        # alone, it is the section
        self.assertIsNone(self.decide("# Research\nnone needed: reading only\n"))
        # not the first heading: an H1 Research is a section like any other
        plan = "## Steps\n1. Read.\n# Research\nnot a path\n### Research\nnone needed: x\n"
        self.assertIsNotNone(self.decide(plan))

    def test_headings_are_linear(self):
        start = time.monotonic()
        for line in ("# a" + " " * 50_000 + "b", "# a" + " " * 50_000 + "#b",
                     "#" + " " * 50_000 + "#", "#" + "\t " * 25_000 + "x ##"):
            PC.headings([line])
        self.assertLess(time.monotonic() - start, 1.0)
        self.assertEqual(PC.headings(["## Research ##", "## a #b", "# #", "#  Re  #  "]),
                         [(0, 2, "Research"), (1, 2, "a #b"), (2, 1, ""), (3, 1, "Re")])

    def test_several_research_sections(self):
        # the reviewer's case: a sub-step titled Research above the plan's real section
        plan = ("# Plan\n\n## Steps\n\n1. Explore\n### Research\nread the old hook\n\n"
                "## Research\n\nnone needed: a rename\n")
        self.assertIsNone(self.decide(plan))
        self.assertIn("names: OAuth.", self.decide(plan + "\n## Notes\nTouches OAuth.\n"))
        # a valid path in any section wins over a skip or a bad one
        path = self.research_file()
        self.assertIsNone(self.decide(f"## Research\nnone needed: x\n## Research\n{path}\n"
                                      "Add an endpoint.\n"))
        self.assertIsNone(self.decide(f"## Research\n{path}\n## Research\n\n"))
        # round 1's case: a deeper Research first, the plan's own later; the `##` one judges
        reason = self.decide("### Research\n\n## Research\nresearch/gone.md\n")
        self.assertIn("path not found: research/gone.md", reason)
        self.assertIsNone(self.decide(f"### Research\n{path}\n## Research\nnone needed: x\n"))
        # none valid: the last section's problem is the reason
        reason = self.decide("## Research\n\n## Research\nresearch/gone.md\n")
        self.assertIn("path not found: research/gone.md", reason)
        reason = self.decide("## Research\nresearch/gone.md\n## Research\nnone needed:\n")
        self.assertIn("empty why", reason)

    def test_words_that_mean_something_else_here_do_not_trigger(self):
        plan = SKIP_PLAN.format("Update the session title, count tokens, give the writer role "
                                "a table of options.")
        self.assertIsNone(self.decide(plan))

    def test_the_trigger_list_is_capped_and_deduped(self):
        plan = SKIP_PLAN.format("endpoint Endpoint webhook schema migration password OAuth "
                                "permissions RLS")
        reason = self.decide(plan)
        self.assertIn("names: endpoint, webhook, schema, migration, password, OAuth.", reason)

    def test_no_transcript_allows_and_logs(self):
        plan = SKIP_PLAN.format("Add an endpoint.")
        self.assertIsNone(self.decide(plan, transcript_path=os.path.join(self.tmp, "gone.jsonl")))
        self.assertIn("transcript-unread", self.log())


class Paths(Base):
    def test_an_absolute_path(self):
        path = self.research_file()
        self.assertIsNone(self.decide(f"## Research\n{path}\n\n1. Add a new endpoint.\n"))

    def test_a_home_path(self):
        self.research_file()
        with mock.patch.dict(os.environ, HOME=self.proj):
            self.assertIsNone(self.decide("## Research\n`~/research/notes.md`\n"))

    def test_a_relative_path_against_the_project_dir(self):
        self.research_file()
        for line in ("research/notes.md", "- `research/notes.md`",
                     "[notes](research/notes.md)", "* [the notes](<research/notes.md>)"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n\n{line}\nresearch/other.md\n"))

    def test_the_payload_cwd_when_no_project_dir(self):
        self.research_file()
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_PROJECT_DIR"]
            self.assertIsNone(self.decide("## Research\nresearch/notes.md\n"))
            self.assertIsNotNone(self.decide("## Research\nresearch/notes.md\n", cwd=self.tmp))

    def test_a_link_to_a_file_counts(self):
        target = self.research_file()
        os.symlink(target, os.path.join(self.proj, "link.md"))
        self.assertIsNone(self.decide("## Research\nlink.md\n"))

    def test_a_path_with_trailing_words(self):
        path = self.research_file()
        for line in (f"{path} (the Research record below)", f"{path}, saved by the researcher",
                     f"{path}: the notes", f"{path}. Sources inside.",
                     "- research/notes.md (the record)", "research/notes.md; see its sources"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))

    def test_trailing_words_after_a_missing_path_name_the_token(self):
        for line, token in (("/nope/x.md (notes)", "/nope/x.md"),
                            ("research/gone.md, saved later", "research/gone.md"),
                            ("research/x.md for details", "research/x.md")):
            with self.subTest(line=line):
                reason = self.decide(f"## Research\n{line}\n")
                self.assertIn(f"(path not found: {token}).", reason)
                self.assertNotIn(line, reason)

    def test_a_path_with_a_space(self):
        self.research_file("research/my notes.md")
        for line in ("`research/my notes.md`", "research/my notes.md",
                     "[notes](<research/my notes.md>)"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))
        # bare with trailing words, only the token before the space is tried
        reason = self.decide("## Research\nresearch/my notes.md (the record)\n")
        self.assertIn("(path not found: research/my).", reason)

    def test_a_marked_path_with_trailing_words(self):
        self.research_file("research/my notes.md")
        for line in ("`research/my notes.md` (the record)", "`research/my notes.md`: the notes",
                     "[notes](<research/my notes.md>) (the record)"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))
        self.assertIn("(path not found: research/gone.md).",
                      self.decide("## Research\n`research/gone.md` (saved later)\n"))

    def test_a_first_word_that_is_no_path_shape_is_not_tried(self):
        # review 1: a prose line whose first word names a project file isn't a Research path
        self.research_file("TODO", "later\n")
        for line in ("TODO: research the OAuth flow first", "TODO, no research yet"):
            with self.subTest(line=line):
                self.assertIn("is neither", self.decide(f"## Research\n{line}\n"))

    def test_known_limits_of_the_first_word(self):
        # a root file with no / isn't tried with trailing words: bare or backticked holds
        self.research_file("NOTES.md")
        self.assertIn("is neither", self.decide("## Research\nNOTES.md (the record)\n"))
        for line in ("NOTES.md", "`NOTES.md` (the record)"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))

    def test_a_link_then_a_colon_and_words(self):
        self.research_file()
        self.assertIsNone(self.decide("## Research\n[notes](research/notes.md): the record\n"))

    def test_two_backticked_paths_the_first_holds(self):
        self.research_file()
        self.assertIsNone(
            self.decide("## Research\n`research/notes.md` and `research/more.md`\n"))

    def test_a_link_is_read_in_linear_time(self):
        # review 1: the old pattern backtracked quadratically on a long unclosed link; with a
        # bare target holding no space, a match never rescans, so a long line costs one pass
        line = "[a](x" + " " * 50000 + '"' + "y" * 50000
        start = time.monotonic()
        self.assertIsNone(PC.LINK.match(line))
        self.assertLess(time.monotonic() - start, 1.0)
        # the change that makes it linear: a bare target holds no space (bracket it instead)
        self.assertIsNone(PC.LINK.fullmatch("[a](research/my notes.md)"))
        self.assertEqual(PC.LINK.fullmatch("[a](<research/my notes.md>)").group(1),
                         "research/my notes.md")
        self.assertEqual(PC.path_of(line)[0][0], line)

    def test_only_one_trailing_mark_is_dropped(self):
        self.research_file()
        self.assertIsNone(self.decide("## Research\nresearch/notes.md.\n"))
        self.assertIn("path not found: research/notes.md.",
                      self.decide("## Research\nresearch/notes.md.. (x)\n"))

    def test_skip_lines_are_not_paths(self):
        self.research_file("none")
        self.assertIsNone(self.decide("## Research\nnone needed: a typo fix\n"))
        for line in ("`none needed`: a typo fix", "`none needed:` a typo fix",
                     "**`none needed`**: a typo fix", "`None needed -` a typo fix"):
            with self.subTest(line=line):
                self.assertIsNone(self.decide(f"## Research\n{line}\n"))
        self.assertIn("empty why", self.decide("## Research\n`none needed:` 42\n"))
        self.assertIn("empty why", self.decide("## Research\nnone needed: 42\n"))
        self.assertIn("[practices:RESEARCH:skip]",
                      self.decide(SKIP_PLAN.format("Add a new endpoint.")))


class OffAndSkipped(Base):
    def plant(self, **over):
        path = os.path.join(self.pw, ".local", "state", "dotclaude", "practices-off.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"version": 1, "entries": [{"dir": self.proj, "until": FUTURE, **over}]}, f)
        os.chmod(path, 0o600)

    def test_engine_wide_off_turns_both_checks_off(self):
        self.plant()
        self.assertIsNone(self.decide("# Plan\n"))
        self.assertIsNone(self.decide(SKIP_PLAN.format("Add an endpoint.")))

    def test_the_research_rule_off(self):
        for rule in ("RESEARCH", "research-discipline:RESEARCH"):
            with self.subTest(rule=rule):
                self.plant(rule=rule, reason="a spike")
                self.assertIsNone(self.decide("# Plan\n"))
                self.assertIsNone(self.decide(SKIP_PLAN.format("Add an endpoint.")))

    def test_another_rule_off_leaves_it_on(self):
        self.plant(rule="SEC-17", reason="zod")
        self.assertIsNotNone(self.decide("# Plan\n"))

    def test_a_repo_setting_cannot_turn_it_off(self):
        os.makedirs(os.path.join(self.proj, ".claude", "practices"))
        with open(os.path.join(self.proj, ".claude", "practices", "config.toml"), "w") as f:
            f.write("enabled = false\ndisable = [\"RESEARCH\"]\n")
        self.assertIsNotNone(self.decide("# Plan\n"))

    def test_a_subagent_payload_is_skipped(self):
        self.assertIsNone(self.decide("# Plan\n", agent_id="a1"))

    def test_another_tool_is_skipped(self):
        self.assertIsNone(self.decide("# Plan\n", tool_name="AskUserQuestion"))

    def test_a_missing_plan_is_allowed_and_logged(self):
        for inp in ({}, {"plan": 3}, None):
            with self.subTest(inp=inp):
                self.assertIsNone(PC.decide({**self.event(""), "tool_input": inp}))
        self.assertIn("plan-missing", self.log())

    def test_an_exception_allows_and_logs(self):
        out = io.StringIO()
        with mock.patch.object(PC, "judge", side_effect=RuntimeError("boom")), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(self.event("# Plan\n")))), \
                mock.patch("sys.stdout", out):
            PC.run()
        self.assertEqual(out.getvalue(), "")
        self.assertIn("crash plan_check: RuntimeError: boom", self.log())


class Launcher(Base):
    """The shim end to end, the payload on stdin."""

    def run_hook(self, stdin, hook=HOOK):
        p = subprocess.run(["bash", hook], input=stdin, capture_output=True, text=True,
                           env=self.env, cwd=self.proj, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_a_deny_has_the_hook_output_shape(self):
        out = json.loads(self.run_hook(json.dumps(self.event("# Plan\n1. x\n"))))
        hso = out["hookSpecificOutput"]
        self.assertEqual((hso["hookEventName"], hso["permissionDecision"]),
                         ("PreToolUse", "deny"))
        self.assertTrue(hso["permissionDecisionReason"].startswith("[practices:RESEARCH:missing]"))

    def test_a_valid_plan_prints_nothing(self):
        self.assertEqual(self.run_hook(json.dumps(self.event(SKIP_PLAN.format("Fix a typo.")))),
                         "")

    def test_bad_json_fails_open_and_logs(self):
        self.assertEqual(self.run_hook("{not json"), "")
        self.assertIn("crash plan_check: JSONDecodeError", self.log())

    def test_a_module_python_cannot_run_says_the_gate_is_down(self):
        d = os.path.join(self.tmp, "hooks")
        os.makedirs(d)
        shutil.copy(HOOK, d)
        with open(os.path.join(d, "plan_check.py"), "w") as f:
            f.write("def (:\n")
        out = json.loads(self.run_hook("{}", hook=os.path.join(d, "plan-check.sh")))
        self.assertIn("the research gate is down", out["systemMessage"])

    def test_a_module_that_hangs_is_stopped_and_says_the_gate_is_down(self):
        # settings.json kills the hook at 5 s, so the shim's own limit has to come first.
        d = os.path.join(self.tmp, "hooks")
        os.makedirs(d)
        shutil.copy(HOOK, d)
        with open(os.path.join(d, "plan_check.py"), "w") as f:
            f.write("import time\ntime.sleep(30)\n")
        start = time.monotonic()
        out = json.loads(self.run_hook("{}", hook=os.path.join(d, "plan-check.sh")))
        self.assertLess(time.monotonic() - start, 15)  # far under the 30 s, loose for a busy PC
        self.assertIn("the research gate is down", out["systemMessage"])
        self.assertIn("4 s", out["systemMessage"])

    def test_without_a_timeout_command_the_module_still_runs(self):
        tools = os.path.join(self.tmp, "tools")
        os.makedirs(tools)
        for name in ("bash", "readlink", "python3"):
            os.symlink(shutil.which(name), os.path.join(tools, name))
        self.env["PATH"] = tools
        out = json.loads(self.run_hook(json.dumps(self.event("# Plan\n1. x\n"))))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_settings_entry_runs_the_shim_and_is_silent_without_it(self):
        with open(os.path.join(REPO, "settings.json")) as f:
            entries = json.load(f)["hooks"]["PreToolUse"]
        (entry,) = [e for e in entries if e.get("matcher") == "ExitPlanMode"]
        h, _ = entry["hooks"]  # beside plan-start's form
        self.assertEqual(h["timeout"], 5)
        home = os.path.join(self.tmp, "home")
        env = {**self.env, "HOME": home}
        payload = json.dumps(self.event("# Plan\n"))
        p = subprocess.run(["sh", "-c", h["command"]], input=payload, capture_output=True,
                           text=True, env=env, timeout=30)
        self.assertEqual((p.returncode, p.stdout), (0, ""))  # no shim installed: silent
        os.makedirs(os.path.join(home, ".claude", "hooks"))
        os.symlink(HOOK, os.path.join(home, ".claude", "hooks", "plan-check.sh"))
        p = subprocess.run(["sh", "-c", h["command"]], input=payload, capture_output=True,
                           text=True, env=env, timeout=30)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
