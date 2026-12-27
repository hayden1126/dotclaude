"""hooks/plan-start.sh: a lane's plan starts without a click only when every condition holds, and
while such a plan runs a call that writes outside this PC asks. No command here runs.

The transcript rows are cut from real ones (Claude Code 2.1.358, 2026-12-26), ids and texts
replaced. The rules run in-process; the shim and settings.json's own lines run end to end in a real
lanes repo (tests/lanes/_fixture.py) with a temp HOME.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOOKS = os.path.join(REPO, "hooks")
SHIM = os.path.join(HOOKS, "plan-start.sh")
sys.path.insert(0, os.path.join(REPO, "tests", "lanes"))
from _fixture import LanesRepo, lanelib  # noqa: E402  (on sys.path from the line above)

spec = importlib.util.spec_from_file_location("plan_start", os.path.join(HOOKS, "plan_start.py"))
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

SID = "7a2b3c4d-1111-2222-3333-444455556666"
AUTO = [{"type": "setMode", "mode": "auto", "destination": "session"}]
START = """## Start
- Wants: fewer stops in the lanes,
  so a plan he would accept unread starts.
- Spend: none
- Open choices: none
- Picks: none
"""
PLAN = f"# Plan\n\n1. Do it.\n\n{START}\n## Research\n\nnone needed: a typo\n"


# ---------------------------------------------------------------- transcript rows

# How every session's file starts: a turn with no parent.
FIRST = {"parentUuid": None, "isSidechain": False, "type": "attachment",
         "attachment": {"type": "hook_success"}}
SENT, AT, LATER = (f"2026-12-26T10:00:{s:02}.000Z" for s in (1, 5, 9))

def typed(text="go on", **extra):
    return {"isSidechain": False, "type": "user", "message": {"role": "user", "content": text},
            "origin": {"kind": "human"}, "promptSource": "typed", **extra}


def midturn(text="go on", mode="prompt", origin="human", at=LATER, **extra):
    return {"isSidechain": False, "type": "attachment", "timestamp": at, "attachment": {
        "type": "queued_command", "prompt": text, "commandMode": mode, "origin": {"kind": origin},
        **extra}}


def call(name, tid="t1", **given):
    return {"isSidechain": False, "type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": given}]}}


def result(tid="t1", text="ok", error=False, told=None, **extra):
    block = {"type": "tool_result", "tool_use_id": tid, "content": text}
    return {"isSidechain": False, "type": "user", "message": {"role": "user", "content": [
        {**block, "is_error": True} if error else block]}, "toolUseResult": told, **extra}


def accepted(source, tid="p1"):
    """ExitPlanMode's call and its result, accepted by source (None: the row names none)."""
    decided = {"permissionDecision": {"decision": "accept", "source": source}} if source else {}
    return [call("ExitPlanMode", tid, plan="# Plan"),
            result(tid, "User has approved your plan. You can now start coding.",
                   told={"plan": "# Plan", "isAgent": False, "filePath": "/p.md"}, timestamp=AT,
                   **decided)]


def printed(*rows, tid="b9", **extra):
    """A Bash call whose output is a perfect copy of rows."""
    text = "".join(json.dumps(r) + "\n" for r in rows)
    return [call("Bash", tid, command="cat f"),
            result(tid, text, told={"stdout": text, "stderr": ""}, **extra)]


HOOKED, CLICKED = accepted("hook"), accepted("user_temporary")
REJECTED = [call("ExitPlanMode", "p2", plan="# Plan"),
            result("p2", "The user doesn't want to proceed.", True, "Error",
                   toolDenialKind="user-rejected",
                   permissionDecision={"decision": "reject", "source": "user_reject"})]
ANSWER = [call("AskUserQuestion", "q1"),
          result("q1", "Your questions have been answered",
                 told={"questions": [], "answers": {"a": "b"}},
                 permissionDecision={"decision": "accept", "source": "user_temporary"})]


def review(tid="r1", kind="reviewer"):
    return call("Agent", tid, subagent_type=kind, prompt="Review the plan.")


def launched(tid="r1", agent="a1"):
    return result(tid, "Async agent launched successfully.",
                  told={"isAsync": True, "status": "async_launched", "agentId": agent})


def handback(agent="a1"):
    return {"isSidechain": False, "type": "user", "isMeta": True, "message": {
        "role": "user", "content": "Another Claude session sent a message:\n..."},
        "origin": {"kind": "peer", "from": agent, "senderTaskId": agent, "handback": True}}


def ended(tid="r1", status="completed", midway=False):
    text = (f"<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>{tid}</tool-use-id>\n"
            f"<status>{status}</status>\n<summary>Agent finished</summary>\n</task-notification>")
    if midway:
        return midturn(text, "task-notification", "task-notification")
    return {"isSidechain": False, "type": "user", "message": {"role": "user", "content": text},
            "origin": {"kind": "task-notification"}}


FOREGROUND = [review(), result("r1", "Fine.", told={"status": "completed", "agentId": "a1"})]


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="ps-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def transcript(self, *rows, raw=b"", name="sid.jsonl"):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(b"".join(json.dumps(r).encode() + b"\n" for r in (FIRST, *rows)
                             if rows) + raw)
        return path


class Window(Files):
    """The gate's window, newest row first."""

    def test_what_opens_and_what_closes_it(self):
        user = {"permissionDecision": {"decision": "accept", "source": "user_temporary"}}
        for name, rows, is_open in (
                ("the start of the file", [typed("/model"), call("Bash")], False),
                ("a hook's plan", [typed(), *HOOKED, call("Bash", "b1")], True),
                ("his click", [typed(), *CLICKED, call("Bash", "b1")], False),
                ("his click after a hook's", [*HOOKED, *accepted("user_temporary", "p3")], False),
                ("a hook's after his click", [*CLICKED, *accepted("hook", "p3")], True),
                ("a prompt after a hook's", [*HOOKED, typed()], False),
                ("a mid-turn prompt after a hook's", [*HOOKED, midturn()], False),
                ("a prompt between the call and a hook's accept", [HOOKED[0], midturn(), HOOKED[1]],
                 True),
                ("one he sent before the start", [*HOOKED, midturn(at=SENT)], True),
                ("the same, after his click", [*CLICKED, midturn(at=SENT)], False),
                ("one sent before and one after", [*HOOKED, midturn(), midturn(at=SENT)], False),
                ("one with no time", [*HOOKED, midturn(at=None)], True),
                ("one before a plan with no time", [HOOKED[0], dict(HOOKED[1], timestamp=None),
                                                    midturn()], True),
                ("a plan with no result yet", [typed(), HOOKED[0]], True),
                ("a prompt after it", [HOOKED[0], typed()], False),
                ("his click, its call copied after it", [*CLICKED, CLICKED[0]], False),
                ("a hook's, its call copied after it", [typed(), *HOOKED, HOOKED[0]], True),
                ("a plan with no result yet after his click", [*CLICKED, call(
                    "ExitPlanMode", "p3", plan="x")], True),
                ("a plan form sent back", [typed(), HOOKED[0], result("p1", "no", True)], False),
                ("a mid-turn command", [*HOOKED, midturn("ls", "bash")], True),
                ("a peer's message", [*HOOKED, midturn("go on", origin="peer")], True),
                ("an agent's notice", [*HOOKED, ended()], True),
                ("an agent's notice mid-turn", [*HOOKED, ended(midway=True)], True),
                ("an agent's hand-back", [*HOOKED, dict(handback(), isMeta=False)], True),
                ("a prompt that names no origin", [*HOOKED, typed(origin=None)], True),
                ("a row that names no source", [typed(), *accepted(None)], True),
                ("a source that is no text", [typed(), *accepted({"kind": "user"})], True),
                ("another source", [typed(), *accepted("config")], True),
                ("an agent's plan", [typed(), HOOKED[0], result(
                    "p1", told={"plan": "x", "isAgent": True}, **user)], True),
                ("a dialog answer after a hook's", [*HOOKED, *ANSWER], True),
                ("a dialog answer after his click", [*CLICKED, *ANSWER], False),
                ("a plan he refused after a hook's", [*HOOKED, *REJECTED], True),
                ("a subagent's prompt", [*HOOKED, typed(isSidechain=True)], True),
                ("a subagent's mid-turn prompt", [*HOOKED, dict(midturn(), isSidechain=True)], True),
                ("a meta row", [*HOOKED, typed(isMeta=True)], True),
                ("a meta mid-turn row", [*HOOKED, midturn(isMeta=True)], True),
                ("a compaction summary", [*HOOKED, typed(isCompactSummary=True)], True),
                ("an accepted plan with no plan in its row", [typed(), HOOKED[0], result("p1")], True),
                # Only a result of an ExitPlanMode call is a plan's.
                ("another tool's result that holds a plan", [*HOOKED, call("mcp__x__y", "m1"),
                                                            result("m1", told={"plan": "x"}, **user)],
                 True),
                ("the same, by a hook", [*CLICKED, call("mcp__x__y", "m1"),
                                        result("m1", told={"plan": "x"})], False),
                ("a printed click", [*HOOKED, *printed(*CLICKED, **user)], True),
                ("a printed prompt", [*HOOKED, *printed(typed(), midturn(), **user)], True),
                ("a printed hook's plan", [*CLICKED, *printed(*HOOKED)], False)):
            with self.subTest(name):
                self.assertIs(bool(P.window_open(self.transcript(*rows))), is_open)

    def test_a_prompt_a_tool_types_and_a_command_close_nothing(self):
        lane = {"id": "alpha", "path": "/x"}
        for text in (lanelib.open_prompt(lane), lanelib.resume_text(".lane/STATUS.md", True, True),
                     "/compact keep the plan", "/model opus", "/speckit.plan x", "!ls", " \n", "",
                     "<command-name>/model</command-name>", "<bash-input>ls</bash-input>",
                     "<local-command-stdout>x</local-command-stdout>",
                     "[Request interrupted by user]"):
            for row in (typed(text), typed([{"type": "text", "text": text}]), midturn(text)):
                with self.subTest(text=text, row=row["type"]):
                    self.assertTrue(P.window_open(self.transcript(*HOOKED, row)))

    def test_the_reason_says_what_is_known(self):
        self.assertEqual(P.window_open(self.transcript(typed(), *HOOKED)), P.STARTED)
        self.assertEqual(P.window_open(self.transcript(typed(), HOOKED[0])), P.UNSETTLED)

    def test_startup_rows_out_of_order_are_a_start(self):
        path = self.lost({**typed("/model")}, {**FIRST}, call("Bash"))
        self.assertFalse(P.window_open(path))

    def test_a_prompt_with_a_picture_closes_it(self):
        for words in ([{"type": "text", "text": "like this [Image #1]"}], []):
            for row in (typed([*words, {"type": "image"}]), midturn([*words, {"type": "image"}])):
                self.assertFalse(P.window_open(self.transcript(*HOOKED, row)))

    def test_a_prompt_that_opens_with_a_path_closes_it(self):
        for row in (typed("/tmp/x.png is wrong"), midturn("/tmp/x.png is wrong")):
            self.assertFalse(P.window_open(self.transcript(*HOOKED, row)))

    def test_rows_split_over_reads(self):
        pad = printed("x" * 900)
        for size in (64, 1000, 4096):
            with mock.patch.object(P, "CHUNK", size):
                self.assertTrue(P.window_open(self.transcript(typed(), *HOOKED, *pad * 20)))
                self.assertFalse(P.window_open(self.transcript(*HOOKED, typed(), *pad * 20)))

    def lost(self, *rows):
        """A transcript whose first rows are gone, cut between two lines."""
        path = self.transcript(name=f"lost{len(rows)}{rows[0]['type']}")
        with open(path, "w") as f:
            f.writelines(json.dumps({"parentUuid": "u1", **r} if "message" in r else r) + "\n"
                         for r in rows)
        return path

    def test_a_window_that_closes_near_the_end_reads_no_further(self):
        pad = printed("x" * 900) * 40
        path, read = self.transcript(*pad, *HOOKED, typed(), *printed("y")), []
        with mock.patch.object(P, "CHUNK", 512), \
                mock.patch.object(P, "row", side_effect=lambda n, row=P.row: read.append(n) or row(n)):
            self.assertFalse(P.window_open(path))
        self.assertLess(len(read), 12)

    CUT = b'{"type":"user","origin":{"kind":"human"'

    def test_what_can_t_be_read_raises(self):
        os.mkfifo(os.path.join(self.tmp, "fifo"))
        for name, path in (("none", None), ("missing", self.tmp + "/no"), ("a dir", self.tmp),
                           ("a FIFO", self.tmp + "/fifo"), ("a NUL", "/x\0"),
                           ("empty", self.transcript(name="empty")),
                           ("no rows", self.transcript(raw=b"hello\n", name="text")),
                           ("zeroes", self.transcript(typed(), raw=b"\0" * 9 + b"\n", name="zero")),
                           ("one line, cut", self.transcript(raw=self.CUT, name="one")),
                           ("a cut row before others", self.transcript(
                               typed(), raw=self.CUT + b"\n" + json.dumps(call("Bash")).encode()
                               + b"\n", name="cut")),
                           ("no start", self.lost(call("Bash"), call("Read", "t2"))),
                           ("no start, the plan's row kept", self.lost(HOOKED[1])),
                           ("no turn", self.lost({"type": "mode"})),
                           ("a result with no call", self.transcript(
                               *CLICKED, *accepted("hook", "p3")[1:], name="orphan")),
                           ("one between a plan and the end", self.transcript(
                               *HOOKED, result("x9"), name="orphan2")),
                           ("a result before its call", self.transcript(
                               typed(), *CLICKED[::-1], name="swapped")),
                           ("blank lines", self.transcript(raw=b"\n \n", name="blank")),
                           ("a crash's zeroes at the end", self.transcript(
                               typed(), raw=b"\0" * 9, name="tail")),
                           ("a row that won't parse", self.transcript(
                               *HOOKED, raw=self.CUT + b"} oops}\n", name="oops")),
                           ("a row cut before its mark", self.transcript(
                               typed(), *HOOKED, raw=b'{"parentUuid":"x","type":"us\n', name="us")),
                           ("a cut row at the start", self.transcript(
                               raw=self.CUT[5:] + b"\n" + json.dumps(call("Bash")).encode() + b"\n",
                               name="head"))):
            for size in (64, P.CHUNK):
                with self.subTest(name, size=size), mock.patch.object(P, "CHUNK", size), \
                        self.assertRaises(P.Unread):
                    P.window_open(path)

    def test_a_read_limit_before_an_answer_raises_and_one_after_it_doesn_t(self):
        pad = printed("x" * 900) * 9
        with mock.patch.object(P, "CHUNK", 64), mock.patch.object(P, "READ_MAX", 4096):
            for rows in ((typed(), *pad), (*HOOKED, *pad), (*CLICKED, *pad)):
                with self.assertRaises(P.Unread):
                    P.window_open(self.transcript(*rows))
            self.assertFalse(P.window_open(self.transcript(*pad, typed())))
            self.assertTrue(P.window_open(self.transcript(*pad, *HOOKED)))

    def test_a_last_line_still_being_written_is_passed_over(self):
        for size in (16, P.CHUNK):
            with mock.patch.object(P, "CHUNK", size):
                self.assertTrue(P.window_open(self.transcript(*HOOKED, raw=self.CUT)))
                self.assertFalse(P.window_open(self.transcript(*HOOKED, typed(), raw=self.CUT)))
                whole = json.dumps(typed()).encode()  # its newline alone is missing
                self.assertFalse(P.window_open(self.transcript(*HOOKED, raw=whole)))
                with self.assertRaises(P.Unread):
                    P.window_open(self.transcript(*HOOKED, raw=self.CUT + b"\n"))


class Review(Files):
    """Whether a reviewer finished since the last prompt or accepted plan."""

    def test_what_counts_as_finished(self):
        sent = [review(), launched()]
        no_handback = dict(handback(), origin={"kind": "peer", "senderTaskId": "a1",
                                               "handback": False})
        for name, rows, done in (
                ("a foreground result", FOREGROUND, True),
                ("a hand-back", [*sent, handback()], True),
                ("a completion notice", [*sent, ended()], True),
                ("one mid-turn", [*sent, ended(midway=True)], True),
                ("both", [*sent, handback(), ended()], True),
                ("a call alone", [review()], False),
                ("a launch alone", sent, False),
                ("another agent's hand-back", [*sent, handback("a2")], False),
                ("another call's notice", [*sent, ended("r2")], False),
                ("another call's result", [review(), call("Bash", "b1"), result(
                    "b1", told={"status": "completed"})], False),
                ("a failed notice", [*sent, ended(status="failed")], False),
                ("a killed one after its hand-back",
                 [*sent, handback(), ended(status="killed")], False),
                ("an error", [review(), result("r1", "Error", True, {"status": "completed"})], False),
                ("a result with no status", [review(), result("r1", "x")], False),
                ("another role", [review(kind="Explore"), FOREGROUND[1]], False),
                ("a peer's message", [*sent, no_handback], False),
                ("a typed notice", [*sent, typed(ended()["message"]["content"])], False),
                ("a printed result", [review(), *printed(*FOREGROUND)], False),
                ("a printed hand-back and notice", [*sent, *printed(handback(), ended())], False),
                ("a printed notice's own text", [*sent, call("Bash", "b1"), result(
                    "b1", ended()["message"]["content"])], False),
                ("a prompt since", [*FOREGROUND, typed()], False),
                ("a mid-turn prompt since", [*FOREGROUND, midturn()], False),
                ("a tool's prompt since", [*FOREGROUND, typed("/compact x")], False),
                ("his click since", [*FOREGROUND, *CLICKED], False),
                ("a hook's plan since", [*FOREGROUND, *HOOKED], False),
                ("a plan he refused since", [*FOREGROUND, *REJECTED], False),
                ("a prompt between call and end", [*sent, typed(), handback()], False),
                ("a dialog answer since", [*FOREGROUND, *ANSWER], True)):
            with self.subTest(name):
                self.assertIs(P.review_finished(self.transcript(typed(), *rows)), done)


class Section(unittest.TestCase):
    """The Start section's form."""

    def flaws(self, text, reviewed=False):
        return P.flaws(P.start_fields(text), reviewed)

    def test_a_complete_one_in_the_shapes_a_model_writes(self):
        for text in (START, START.replace("- ", ""), START.replace("- ", "1. "),
                     START.replace("Spend:", "**Spend:**").replace("Picks:", "**Picks**:"),
                     START.replace("Spend: none", "`Spend: none`"),
                     START.replace("## Start", "# Start:"),
                     PLAN, START + "### Later\n", PLAN + "\n#### Start\nthe server\n"):
            with self.subTest(text):
                self.assertEqual(self.flaws(text), "")
                self.assertTrue(P.says_none(P.start_fields(text)["spend"]))

    def test_each_line_is_needed(self):
        joined = START.replace("\n  so a", " so a")
        for label in ("Wants", "Spend", "Open choices", "Picks"):
            blank = "\n".join(f"- {label}: ..." if line.startswith(f"- {label}:") else line
                              for line in joined.splitlines())
            for made in (START.replace(f"- {label}:", "- Else:"), blank, START + f"- {label}: again\n"):
                with self.subTest(label, made=made):
                    self.assertIn(f"`{label}:`", self.flaws(made))
        self.assertIn("`Review:`", self.flaws(START, reviewed=True))
        self.assertEqual(self.flaws(START + "- Review: nothing found\n", reviewed=True), "")

    def test_no_section_or_two(self):
        for text in ("# Plan\n", "```\n" + START + "```\n", START + START):
            self.assertIn("no `## Start` section", self.flaws(text))

    def test_only_a_bare_none_says_none(self):
        for text, bare in (("none", True), ("None.", True), ("**none**", True),
                           ("none, but $5", False), ("none\n  or $5 of usage", False),
                           ("nonetheless $5", False), ("$5", False)):
            fields = P.start_fields(START.replace("Spend: none", "Spend: " + text))
            self.assertIs(P.says_none(fields["spend"]), bare, text)


class Lane(LanesRepo):
    """form, start, note and gate through the shim, in a real lane."""

    BASH = {"tool_name": "Bash", "tool_input": {"command": "gh api -X PUT repos/o/r/contents/f"}}

    def setUp(self):
        super().setUp()
        self.lane("new", "alpha")
        self.cwd = self.lane_path("alpha")
        self.lane("init", "--plan-start")
        self.log = os.path.join(self.tmp, f"{SID}.jsonl")
        self.rows(typed("plan it"))
        self.record_file = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "plan-start",
                                        f"{SID}.json")

    def rows(self, *rows):
        with open(self.log, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in (FIRST, *rows))

    def shim(self, role, payload, env=None, shim=SHIM):
        text = payload if isinstance(payload, str) else json.dumps(payload)
        p = subprocess.run(["bash", shim, role], input=text, capture_output=True, text=True,
                           timeout=30, env={**self.env, **(env or {})})
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout) if p.stdout else None

    def fire(self, role, env=None, **extra):
        out = self.shim(role, {"session_id": SID, "transcript_path": self.log, "cwd": self.cwd,
                               "permission_mode": "plan", "tool_name": "ExitPlanMode",
                               "tool_input": {"plan": PLAN, "planFilePath": "/p.md"}, **extra}, env)
        if role == "gate":
            self.assertIsNotNone(out)  # `{}` for a call that passes, never silence
        return out["hookSpecificOutput"] if out else None

    def starts(self, plan=PLAN, **extra):
        given = {"plan": plan, "planFilePath": "/p.md"}
        out = self.fire("start", tool_input=given, **extra)
        if out is not None:
            self.assertEqual(out, {"hookEventName": "PermissionRequest", "decision": {
                "behavior": "allow", "updatedInput": given, "updatedPermissions": AUTO}})
        return out is not None

    def test_a_plan_starts_and_each_condition_alone_keeps_the_dialog(self):
        self.assertTrue(self.starts())
        self.assertTrue(self.starts(cwd=os.path.join(self.cwd, ".lane")))  # a folder in the lane
        os.unlink(self.record_file)
        for name, extra in (
                ("a subagent", {"agent_id": "a1"}), ("auto mode", {"permission_mode": "auto"}),
                ("another tool", {"tool_name": "Bash"}), ("the main checkout", {"cwd": self.main}),
                ("no repo", {"cwd": self.tmp}), ("no folder", {"cwd": self.tmp + "/no"}),
                ("no cwd", {"cwd": None}), ("a session id that is a path", {"session_id": "../x"}),
                ("no session id", {"session_id": None}),
                ("spend", {"plan": PLAN.replace("Spend: none", "Spend: $5")}),
                ("a choice", {"plan": PLAN.replace("choices: none", "choices: which icon")}),
                ("no Picks", {"plan": PLAN.replace("- Picks: none\n", "")}),
                ("no Wants", {"plan": PLAN.replace("Wants:", "Goal:")}),
                ("no section", {"plan": PLAN.replace("## Start", "## Begin")}),
                ("no Research", {"plan": PLAN.replace("## Research", "## Notes")}),
                ("too long", {"plan": PLAN + "x" * (1 << 20)}), ("no plan", {"plan": None})):
            with self.subTest(name):
                self.assertFalse(self.starts(**extra))
                self.assertFalse(os.path.exists(self.record_file))

    def test_the_switch_and_the_lane_are_needed(self):
        self.lane("init", "--no-plan-start")
        self.assertFalse(self.starts())
        self.lane("init", "--plan-start")
        (cfg,) = self.config_files()
        kept = self.read(cfg)
        for value in ('"true"', "1", ""):
            self.write(cfg, kept.replace("plan-start = true", f"plan-start = {value}"))
            self.assertFalse(self.starts(), value)
        self.write(cfg, kept.replace("plan-start = true\n", ""))
        self.assertFalse(self.starts())
        os.unlink(cfg)
        self.assertFalse(self.starts())
        self.write(cfg, kept)
        self.assertTrue(self.starts())
        path = os.path.join(self.common, "lanes", "alpha", "lane.json")
        kept = self.read(path)
        for text in ("{", "[]", kept.replace(self.cwd, self.cwd + "x")):
            self.write(path, text)
            self.assertFalse(self.starts(), text)
        os.unlink(path)
        self.assertFalse(self.starts())

    def test_a_research_file_needs_a_review_that_finished(self):
        self.write(os.path.join(self.cwd, "notes.md"), "found\n")
        plan = PLAN.replace("none needed: a typo", "notes.md")
        told = plan.replace("- Picks: none\n", "- Picks: none\n- Review: nothing found\n")
        for name, rows, text, ok in (("both", FOREGROUND, told, True),
                                     ("no Review line", FOREGROUND, plan, False),
                                     ("no reviewer", [], told, False),
                                     ("a launch alone", [review(), launched()], told, False)):
            with self.subTest(name):
                self.rows(typed("plan it"), *rows)
                self.assertIs(self.starts(text), ok)
        self.rows(typed("plan it"), *FOREGROUND)
        self.assertTrue(self.starts(told, env={"CLAUDE_PROJECT_DIR": self.tmp}))
        os.unlink(self.log)
        self.assertFalse(self.starts(told))

    def test_a_start_it_can_t_record_keeps_the_dialog(self):
        folder = os.path.dirname(self.record_file)
        self.write(folder, "a file where the folder goes")
        self.assertFalse(self.starts())
        os.unlink(folder)
        self.assertTrue(self.starts())

    def test_form_denies_an_incomplete_section_once_a_window(self):
        def denied(plan, **extra):
            out = self.fire("form", tool_input={"plan": plan}, **extra)
            self.assertIn(out and out["permissionDecision"], (None, "deny"))
            return out and out["permissionDecisionReason"]
        self.assertIsNone(denied(PLAN))
        self.assertIsNone(denied(PLAN.replace("Spend: none", "Spend: $5")))  # complete: he decides
        bad = PLAN.replace("- Picks: none\n", "")
        why = denied(bad)
        self.assertTrue(why.startswith(P.FORM_MARK), why)
        self.assertIn("`Picks:`", why)
        self.assertIn(P.FORM, why)
        self.assertIn("no `## Start`", denied("# Plan\n"))
        text = "PreToolUse:ExitPlanMode hook error: " + why
        told = [call("ExitPlanMode", "p0", plan=bad), result("p0", text, True)]
        self.rows(typed(), *told)
        self.assertIsNone(denied(bad))
        for later in ([typed()], CLICKED, HOOKED, REJECTED):
            self.rows(typed(), *told, *later)
            self.assertTrue(denied(bad))
        for name, rows in (
                ("not on the first line", [told[0], result("p0", "x\n" + P.FORM_MARK, True)]),
                ("no error", [call("Bash", "b1"), result("b1", text)]),
                ("a command's error", [call("Bash", "b1"), result("b1", text, True)]),
                ("a printed copy", printed(*told))):
            with self.subTest(name):
                self.rows(typed(), *rows)
                self.assertTrue(denied(bad))
        self.write(os.path.join(self.cwd, "notes.md"), "found\n")
        self.assertIn("`Review:`", denied(PLAN.replace("none needed: a typo", "notes.md")))
        self.rows(typed(), *told[1:])  # with no call: a row is lost, so the dialog stays
        self.assertIsNone(denied(bad))
        self.rows(typed())
        # only where start could act, and silent on an error
        for extra in ({"agent_id": "a"}, {"permission_mode": "auto"}, {"cwd": self.main},
                      {"cwd": self.tmp}, {"transcript_path": self.tmp + "/no"}):
            self.assertIsNone(denied(bad, **extra), extra)
        self.lane("init", "--no-plan-start")
        self.assertIsNone(denied(bad))

    def posted(self, plan=PLAN, **extra):
        """note's whole output on the PostToolUse payload Claude Code sends."""
        return self.shim("note", {
            "session_id": SID, "cwd": self.cwd, "permission_mode": "auto",
            "tool_name": "ExitPlanMode", "tool_input": {},
            "tool_response": {"plan": plan, "isAgent": False, "filePath": "/p.md"}, **extra})

    def test_note_tells_of_a_plan_start_accepted_and_no_other(self):
        self.assertIsNone(self.posted())  # he clicked: nothing was recorded
        self.assertTrue(self.starts())
        out = self.posted()
        self.assertEqual(out["hookSpecificOutput"], {
            "hookEventName": "PostToolUse", "additionalContext": P.NOTE,
            "classifierContext": P.NOTE})
        first, *wants = out["systemMessage"].splitlines()
        self.assertIn("without your click", first)
        self.assertEqual(wants, ["fewer stops in the lanes,",
                                 "so a plan he would accept unread starts."])
        self.assertFalse(os.path.exists(self.record_file))
        self.assertIsNone(self.posted())  # used up
        for change in ({"plan": PLAN + "x"}, {"agent_id": "a1"}, {"session_id": SID + "x"}):
            self.assertTrue(self.starts())
            self.assertIsNone(self.posted(**change), change)
        self.assertTrue(self.starts())
        told = json.loads(self.read(self.record_file))
        self.write(self.record_file, json.dumps({**told, "at": time.time() - 3600}))  # wall clock
        self.assertIsNone(self.posted())  # the dialog stayed, and he clicked an hour later
        self.assertTrue(self.starts())
        self.write(self.record_file, json.dumps({**told, "at": time.time() - 10}))  # wall clock
        self.assertIsNone(self.posted())  # or after a glance
        self.write(self.record_file, "{")
        self.assertIsNone(self.posted())

    def test_the_wants_lines_are_cut_and_cleaned(self):
        plan = PLAN.replace("fewer stops", "a\x1b[2Jb\u202e " + "y" * 500).replace(
            "  so a plan", "  second\n  so a plan")
        self.assertTrue(self.starts(plan))
        first, second = self.posted(plan)["systemMessage"].splitlines()[1:]
        self.assertTrue(first.startswith("a [2Jb  yyy"), first)
        self.assertEqual((len(first), second), (P.WANTS_CHARS + 3, "second"))

    def asks(self, **extra):
        out = self.fire("gate", **{**self.BASH, "permission_mode": "auto", **extra})
        if out is None:
            return False
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "ask"))
        return out["permissionDecisionReason"]

    def test_the_gate_asks_while_the_window_is_open_whatever_the_lane_says(self):
        self.assertFalse(self.asks())
        self.rows(typed(), *HOOKED)
        why = self.asks()
        for piece in (P.TAG, "GitHub", "without Hayden's click"):
            self.assertIn(piece, why)
        self.assertTrue(self.asks(agent_id="a1", agent_type="writer"))
        self.assertFalse(self.asks(tool_input={"command": "gh api repos/o/r"}))
        self.assertTrue(self.asks(tool_name="mcp__x__create_page", tool_input={}))
        for cwd in (self.main, self.tmp, self.tmp + "/no", None):
            self.assertTrue(self.asks(cwd=cwd), cwd)
        self.lane("init", "--no-plan-start")
        self.assertTrue(self.asks())
        path = os.path.join(self.common, "lanes", "alpha", "lane.json")
        self.write(path, "{}")
        self.assertTrue(self.asks())
        os.unlink(path)
        self.assertTrue(self.asks())
        shutil.rmtree(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude"))
        self.assertTrue(self.asks())
        self.rows(typed(), *HOOKED, typed())
        self.assertFalse(self.asks())

    def test_the_gate_asks_when_it_can_t_read_the_transcript(self):
        shut = os.path.join(self.tmp, "shut.jsonl")
        self.write(shut, json.dumps(typed()) + "\n")
        os.chmod(shut, 0)
        for path in (None, self.tmp + "/no", self.tmp, *([shut] if os.getuid() else [])):
            self.assertIn("can't be read", self.asks(transcript_path=path))
            self.assertFalse(self.asks(transcript_path=path, tool_input={"command": "ls"}))

    def test_an_agent_s_own_transcript_leads_to_the_session_s(self):
        self.rows(typed(), *HOOKED)
        path = os.path.join(self.tmp, SID, "subagents", "agent-a1.jsonl")
        self.write(path, json.dumps(typed(isSidechain=True)) + "\n")
        self.assertTrue(self.asks(transcript_path=path, agent_id="a1"))

    @unittest.skipIf(sys.platform == "darwin", "no memory limit there")
    def test_a_module_that_grows_without_end_asks_and_is_stopped(self):
        alone = os.path.join(self.tmp, "big", "plan-start.sh")
        os.makedirs(os.path.dirname(alone))
        shutil.copy(SHIM, alone)
        self.write(os.path.join(os.path.dirname(alone), "plan_start.py"),
                   "import sys\nheld = []\nwhile len(held) < 200:\n    held.append(bytearray(1 << 24))\n"
                   "print('{}')\n")  # 3.2 GB, were there no limit
        out = self.shim("gate", self.BASH, shim=alone)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")

    def test_the_shim_fails_closed_for_the_gate_and_open_for_the_others(self):
        alone = os.path.join(self.tmp, "bare", "plan-start.sh")
        os.makedirs(os.path.dirname(alone))
        shutil.copy(SHIM, alone)

        def falls_back(payload, **where):
            out = self.shim("gate", payload, **where)["hookSpecificOutput"]
            self.assertEqual(out["permissionDecision"], "ask")
            self.assertIn("could not run", out["permissionDecisionReason"])
            for role in ("form", "start", "note"):
                self.assertIsNone(self.shim(role, payload, **where), role)
        for payload in ("", "{", "[]", "{}"):
            falls_back(payload)
        falls_back(self.BASH, shim=alone)
        self.write(os.path.join(os.path.dirname(alone), "plan_start.py"),
                   "print('{\"hookSpecificOutput\": ')")
        falls_back(self.BASH, shim=alone)
        p = subprocess.run(["bash", SHIM, "gates"], input="{}", capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (1, ""))


# ---------------------------------------------------------------- the gate's table

OFF = {"dangerouslyDisableSandbox": True}
# gh runs outside the sandbox whatever the call says.
GH_ASKS = """gh api -X PUT repos/o/r/contents/f
gh api -XDELETE repos/o/r/git/refs/heads/x
gh api --method=PATCH repos/o/r
gh api --method post repos/o/r/issues
gh api -X=POST repos/o/r/issues
gh api -X "$M" repos/o/r
gh api repos/o/r/issues -f title=x
gh api repos/o/r/issues -Fn=1
gh api repos/o/r/issues --raw-field title=x
gh api repos/o/r/issues --input body.json
gh api -H 'Accept: x' repos/o/r/issues --field a=b
gh api graphql -f query='mutation{addStar(input:{}){clientMutationId}}'
gh api graphql -f query='query{a} mutation{b}'
gh api graphql -F query=@q.graphql
gh api graphql -f query="$Q"
Q='query a {b} mutation c {d}'; gh api graphql -f query="$Q"
gh api graphql -f query="$(cat q.graphql)"
gh api graphql --input q.json
gh api graphql --input m.json -f query='{a}'
gh $'api' -X PUT x
gh api $'-X' PUT x
gh api {-X,PUT} x
gh {-R,o/r} api -X PUT x
gh api graphql
gh api /graphql -f query='mutation($x:ID!){a}'
command gh api -X POST repos/o/r/issues
gh run cancel 5
gh run cancel 5 -Rhayden/x
lane trial --run "gh run cancel 5"
gh run delete 5
gh -R o/r run cancel 5
gh secret set T --body x
gh variable set V --body x
gh gist create f
gh repo edit o/r --description x
gh release create v1
gh workflow run ci.yml
gh label create x
gh some-extension x
gh "$V" x
flock /tmp/l gh api -X POST repos/o/r/issues
cd /x && gh api -X POST repos/o/r/issues
x=$(gh api -X POST repos/o/r/issues)
echo 5 | xargs -I{} gh api -X DELETE repos/o/r/issues/{}
echo 5 | xargs gh api -X DELETE
find . -name '*.json' -exec gh api repos/o/r --input {} \\;
bash -c 'gh api -X POST repos/o/r/issues'
bash -c "gh api -X POST repos/$R/issues"
eval 'gh api -X POST repos/o/r/issues'
g''h api -X PUT repos/o/r/contents/f
g\\h a"pi" -X PUT repos/o/r/contents/f
gh api repos/o/r 'unclosed
g''h api repos/o/r 'unclosed""".splitlines() + [
    "bash <<'EOF'\ngh api -X POST repos/o/r/issues\nEOF",
    "cat <<'EOF' | sh -s\ngh api -X POST repos/o/r/issues\nEOF",
    "gh \\\n  api -X POST \\\n  repos/o/r/issues",
    "g\\\nh api -X POST repos/o/r/issues",
    "gh api graphql -f query='\n# a comment\nmutation { a }'",
    "gh api repos/o/r " + "x" * P.CMD_MAX]
GH_PASSES = """gh api repos/o/r
gh api -X GET search/issues -f q=x
gh api --method GET search/issues -f q=x
gh api repos/o/r --jq '.x' -H 'Accept: y' --paginate
gh api graphql -f query='{viewer{login}}'
gh api graphql -f query='query($o:String!){a(o:$o){b}}' -f o=x --jq .data
gh api repos/o/r/issues --help
gh pr create --title x --body 'gh api -X POST y'
gh issue comment 5 --body x
lane note "asked gh to rerun the check"
lane note "Hayden's ok, curl says 200"
stat -c '%n' /usr/bin/gh /usr/bin/git
cp stubs/gh "$T/bin/"
[[ $t == gh ]]
gh pr merge 5
BODY=$'Done.\\n\\nTests pass.'; gh pr comment 5 --body "$BODY"
gh pr comment 5 --body $'Done.\\n\\nTests pass.'
gh -R o/r issue create --title x --body $'a\\nb'
gh run list --limit 5
gh run view 5 --log-failed
gh -R o/r run watch 5 --exit-status
gh auth status
gh repo view o/r --json name
gh release view v1
gh search code x
gh secret list
gh --version
gh
git push origin feat/x
git commit -m 'gh api -X POST repos/o/r'
grep -rn 'gh api -X POST' .
echo "gh api -X POST repos/o/r"
echo 'unclosed
command -v gh api""".splitlines() + ["cat > n.md <<'EOF'\ngh api -X POST repos/o/r\nEOF",
                                     "gh api graphql -f query='\n# a mutant\nquery { a }'"]
# Only with the sandbox off or with extra hosts.
OFF_ASKS = """curl -d a=1 https://x.example/a
curl -sSXPOST https://x.example/a
curl -X PUT https://x.example/a
curl --request DELETE https://x.example/a
curl -X "$M" https://x.example/a
curl --json '{}' https://x.example/a
curl -F f=@x https://x.example/a
curl --form-string f=x https://x.example/a
curl --data-urlencode a=b x.example/a
curl -T f https://x.example/a
curl --upload-file f https://x.example/a
curl -K conf
curl -d a=1 "$URL"
curl -d a=1 http://localhost.x.example/a
curl -d a=1 http://localhost@x.example/a
curl -d a=1 http://localhost:3000/a https://x.example/a
curl -d a=1 --url https://x.example/a
curl -o localhost -d a=1 https://x.example/a
curl -d a=1
wget --post-data a=1 https://x.example/a
wget --post-file=f https://x.example/a
wget --method=PUT --body-data=x https://x.example/a
ssh host ls
ssh -p 22 -o A=b user@host 'rm x'
ssh "$H" ls
scp f host:/x
scp -P 22 host:/x f
scp f "$H:/x"
scp f "$DEST"
sftp host
sftp -b batch user@host:/dir
rsync -av a/ host:/b
rsync -e 'ssh -p 2' a/ user@host:b
rsync a rsync://host/b
rsync a host::module
docker push o/i
docker --context x push o/i
docker image push o/i
docker build --push -t o/i .
docker buildx build --platform x --push .
docker compose push
make deploy
make -C app deploy-prod
make V=1 release
make PUBLISH
kubectl -n x delete pod p
kubectl exec p -- psql -h db -c 'drop table t'
kubectl apply --help-me -f x
terraform -chdir=infra apply -auto-approve
tofu destroy
pulumi up --yes
npx sst deploy --stage prod
pnpm sst remove
sst dev
aws s3 cp f s3://b/f
aws s3 rm s3://b/f --recursive
aws --profile p lambda update-function-code --function-name f
aws ssm start-session
gcloud run deploy web
az vm delete -g x -n y
doppler run -- terraform apply
sudo -E kubectl apply -f x
echo p | xargs kubectl
"$BIN/kubectl" apply -f x
docker compose build --push
docker --context prod compose up -d
docker --context prod compose -f prod.yml up -d
docker --context prod compose -f logs up -d
docker --context prod compose restart events
docker --context prod restart events
docker --context prod container rm -f logs
podman --connection prod rm -f web
podman --url ssh://h/x rm web
podman --identity k --url ssh://h/x rm web
CONTAINER_HOST=ssh://h/x podman rm -f web
CONTAINER_CONNECTION=prod podman rm web
export DOCKER_HOST=ssh://me@host; docker ps -aq | xargs docker rm -f
DOCKER_CONTEXT=prod flock l docker compose up -d
DOCKER_HOST=ssh://h bash -c "docker compose -f $F up -d"
DOCKER_HOST=ssh://h watch 'docker rm x'
docker --context prod buildx history rm --all
DOCKER_HOST=ssh://h docker-compose -f prod.yml up -d
bash deploy prod
bash -s -- deploy < ops.sh
bash scripts/run.sh ci deploy
bash scripts/with-env.sh kubectl apply -f x
bash -x scripts/with-env.sh curl -X POST https://x.example/a
docker --context prod restart $'web'
bash ops.sh deploy
docker -H ssh://host run x
make docker-push
npx cdk deploy --all
just deploy
./gradlew publish
pnpm run release
cdk destroy
make tf-apply
terragrunt apply
curl.exe -X POST https://x.example/a
B=https://x.example; curl -d a=1 "$B/a"
B=http://localhost; B=https://x.example; curl -d a=1 "$B/a"
docker buildx build -o type=registry,name=o/i .
docker buildx bake --set *.output=type=image,push=true
docker-compose push
podman push o/i
terraform init -migrate-state -force-copy
terraform workspace select -or-create=true prod
tofu workspace select -or-create prod
pulumi stack select --create prod
pulumi stack select -c prod
az keyvault set-policy -n kv --object-id X --secret-permissions get list
az group delete -n list
flock /tmp/l kubectl apply -f x
setsid -f ssh host rm x
sshpass -p x scp f host:/x
anything --at all terraform destroy
sudo -u me flock /tmp/l kubectl apply -f x
flock /tmp/l -c 'kubectl apply -f x'
watch 'kubectl delete pod p'
tmux new-window 'ssh host rm x'
lane lock gate -- make deploy
lane trial --run "make deploy"
$'curl' -d a=1 https://x.example
$'\\x63url' -d a=1 https://x.example
$"curl" -d a=1 https://x.example
=curl -d a=1 https://x.example
curl $'-d' a=1 https://x.example
{curl,-d,a=1,https://x.example}
curl {-d,a=1} https://x.example
curl -A command -v -d a=1 https://x.example
curl -G -d q=x https://x.example/a --next -d a=1 https://x.example/b
curl -X POST https://x.example/a --next -X GET https://x.example/b
wget --post-d a=1 https://x.example
wget --meth=PUT https://x.example
A+=x curl -d a=1 https://x.example
env - curl -d a=1 https://x.example
env -S 'curl -d a=1' https://x.example
timeout .5 ssh host rm x
time { ssh host rm x; }
coproc ssh host rm x
trap 'ssh host rm x' EXIT
noglob ssh host rm x
repeat 3 ssh host rm x
echo a | xargs -n1 timeout 9 kubectl delete pod
find . -name x -exec env kubectl apply -f {} \\;
aws-vault exec me -- aws s3 rm s3://b/f
mise exec -- terraform apply
doppler run --command='terraform apply'
bash +x -c 'ssh host rm x'
bash +x -c "ssh $H rm x"
echo 'ssh host rm x' | sh
printf %s 'ssh host rm x' | bash -s
source <(echo ssh host rm x)
dash -c 'kubectl apply -f x'
ksh -c "ssh host rm x"
flock /tmp/l bash -c 'kubectl apply -f x'
setsid flock /tmp/l -c 'kubectl apply -f x'
timeout -s KILL 60 flock /tmp/l -c 'kubectl apply -f x'
$W deploy
$(which tool) publish
OPTS="-az --info=progress2"; rsync $OPTS dist/ me@host:/srv/
F="dist/ me@host:/srv/"; rsync -a $F
O="-j8 --no-print-directory"; make $O deploy
[ -n "$DRY_RUN" ] && RUN=echo; $RUN kubectl apply -f k8s/
[ -n "$B" ] || B=http://localhost:3000; curl -d a=1 "$B/x"
B=http://localhost:3000; curl -d a=1 "$B/x"
S=/tmp/x && M=$S/y && rsync -a a/ "$M/"
B=http://localhost:3000 curl -d a=1 "$B/x"
pnpm --silent --recursive --color --filter web run release
doppler run -- cdk deploy --all
flock /tmp/l npx cdk deploy
pnpm --filter web run release
npm run release --dry-run
./gradlew test publish
DOCKER_HOST=ssh://me@host docker compose up -d
export DOCKER_CONTEXT=prod; docker compose up -d
for h in a b; do DOCKER_HOST=ssh://$h docker compose up -d; done
if x; then export DOCKER_HOST="ssh://h"; docker compose up -d; fi
bash -c 'DOCKER_HOST=ssh://h docker compose up -d'
npm --prefix web run release --dry-run
x=$($W deploy)
"$T" 4 curl https://x.example
curl -d a=1 'https://x.example""".splitlines() + [
    "cat > n.md <<EOF\n$(ssh host rm x)\nEOF", "cat > n.md <<EOF\n$(ssh host rm x)\ncat <<MSG\nEOF",
    "cat > n.md <<EOF\nIt's: $(ssh host rm x)\nEOF", "cat <<EOF | tee f | sh\nssh host rm x\nEOF",
    "cat > n.md <<EOF\n# Restart with `ssh host rm x`\nEOF",
    "cat > n.md <<EOF\n" + "`date` " * 20 + "it's $(ssh host rm x)\nEOF",
    "cat > n.md <<EOF\n# Log $(ssh host rm x)\nEOF",
    "cat > n.md <<EOF\nThe log:\n$(date), it's $(ssh host rm x)\nEOF",
    "bash <<'EOF'\nssh host rm x\nEOF", "dash <<'EOF'\nssh host rm x\nEOF"]
OFF_PASSES = """curl https://x.example/a
curl -s -w $'%{http_code}\\n' https://x.example/a
curl -sSL -o f -H 'A: b' "$URL"
curl -X GET https://x.example/a
curl -I https://x.example/a
curl -G -d q=x https://x.example/a
curl -d a=1 http://localhost:3000/a
curl -d a=1 "http://127.0.0.1:$PORT/a"
curl -X POST http://[::1]:8080/a
curl -X POST api.localhost/a
wget -O f https://x.example/a
wget --method=GET https://x.example/a
ssh -V
ssh localhost ls
scp a b
rsync -a "$HOME/a/" /b
rsync -an a host:/b
rsync -a --exclude 'a:b' a/ b/
docker build -t o/i .
docker run --rm o/i push
docker ps
docker run o/i --output type=registry
docker build -o type=local,dest=out .
docker compose build
docker --context default compose up
docker --context prod ps
docker --context prod compose -f prod.yml logs
docker --context prod compose logs web
podman --connection prod ps
podman --connection podman-machine-default-root run --rm x
DOCKER_HOST=ssh://h docker-compose -f prod.yml logs web
bash -s -- kubectl v1.30 < i.sh
docker --context prod image ls
docker --context prod system df
DOCKER_HOST=ssh://me@h docker ps; systemctl status docker
DOCKER_HOST=ssh://h docker-compose -f prod.yml config
docker --context prod compose config
DOCKER_HOST=ssh://h bash -c "docker compose -f $F ps"
docker ps -aq | xargs docker rm -f
bash scripts/with-env.sh curl -s https://x.example/a
docker compose run --rm app npm test
docker exec db psql -c $'select 1;\\nselect 2;'
docker run --rm -v "$PWD/terraform:/terraform" alpine ls
bash ops.sh status
bash scripts/deploy.sh --dry-run
docker --context prod container ls
docker --context desktop-linux compose up
docker -H unix:///var/run/docker.sock run x
docker -H tcp://localhost:2375 run x
DOCKER_CONTEXT=default docker compose up -d
D='{"a": 1}'; curl -d "$D" http://localhost:3000/x
H="Authorization: Bearer x"; curl -H "$H" -d a=1 http://localhost:3000/x
K='kubectl delete' ./x; $K pod
P='Check that curl -d a=1 https://x.example works'; claude -p "$P"
docker run -e DOCKER_HOST=tcp://dind:2375 o/i
docker run --env DOCKER_HOST=tcp://dind:2375 o/i
R=~/p; O="$R/out"; A="$O/a"; B="$O/b"; C="$O/c"; D="$O/d"; python3 mix.py "$A" "$B" "$C" "$D"
H="-s"; H="$H -H a:b"; H="$H -H c:d"; H+=" -H e:f"; H+=" -o f"; curl $H https://x.example
P=a; Q="$P/1"; R="$P/2"; T="$P/3"; U="$P/4"; V="$P/5"; docker run -v "$Q:$R" -v "$T:$U" "$V"
A="-s -o f"; curl $A https://x.example
P=apps/web; T="npx vitest"; $T run "$P"
docker run -e "DOCKER_HOST=tcp://dind:2375" o/i
docker run --env='DOCKER_HOST=tcp://dind:2375' o/i
DOCKER_HOST='' docker compose up -d
npm run release -- --dry-run
pytest -k release tests/
pnpm vitest run deploy
npm test -- deploy
install -m 755 kubectl /usr/local/bin/kubectl
cargo build --release
npx --yes wrangler@4.1.0 deploy --dry-run --outdir x
wrangler deploy
cdk deploy --dry-run
uv add awscli boto3
npm i -D sst pulumi
mise install kubectl terraform
sudo mv terraform /usr/local/bin/
pytest -k gh tests/setup
terraform init
terraform workspace select prod
pulumi stack select prod
az group list --query "[?x]"
az vm show -g x -n delete
flock /tmp/l kubectl get pods
setsid make test
man ssh host
which kubectl apply
apt-get install docker push
curl https://x.example/a --next https://x.example/b
if command -v kubectl >/dev/null; then kubectl get pods; fi
command -v kubectl delete
env -S 'kubectl get pods'
trap 'rm -f x' EXIT
make test
make -C deploy test
make -n deploy
kubectl get pods -A
kubectl apply --dry-run=client -f x
kubectl --help
terraform plan -out p
terraform -help
aws ec2 describe-instances --region x
aws s3 ls s3://b
aws logs tail g
aws dynamodb batch-get-item
az vm list -g x -o table
az account show
gcloud run services list
gcloud config set project p
$W build
"$PY" -m unittest tests/x.py
$W -d a=1 https://x.example
echo 'unclosed
git commit -m 'curl -d a=1 https://x.example'
grep -rn 'kubectl delete' .
command -v ssh host
python3 -m unittest""".splitlines() + [
    "cat > n.md <<EOF\n# it's `date` and ssh host rm x `date`\nEOF",
    "cat > n.md <<EOF\n# Restart with \\`ssh host rm x\\`\nEOF",
    "cat > n.sh <<EOF\n# don't print it\nT=\\$(ssh host rm x)\nEOF",
    "cat > n.sh <<'EOF'\nssh host rm x\nEOF", "cat > n.sh <<'EOF'\n$(ssh host rm x)\nEOF",
    "cat > n.md <<EOF\nssh host rm x, it's `date`\nEOF",
    "cat > n.sh <<'EOF'\nc=$(ssh host rm x)\ncat <<MSG\n$c\nMSG\nEOF"]
# One call of each program that asks, for its spellings.
SENDING = {**{name: f"{name} frobnicate" for name in (*P.TOOLS, "tofu", "terragrunt", "awscli", "gcloud")},
           "curl": "curl -d a=1 https://x.example", "ssh": "ssh host ls", "sftp": "sftp host",
           "wget": "wget --post-data a=1 https://x.example", "scp": "scp f host:/x",
           "rsync": "rsync a host:/b", "docker": "docker push o/i", "make": "make deploy",
           "gmake": "gmake deploy", "podman": "podman push o/i",
           "docker-compose": "docker-compose push", "gh": "gh api -X PUT repos/o/r/contents/f"}
MCP_ASKS = """mcp__x__create_page mcp__x__send_message mcp__x__getaway mcp__x__listen_and_send
mcp__x__get_or_create_user mcp__x__read_and_delete mcp__x__resolve_comment mcp__x__resolveThread
mcp__x__resolve-review-thread mcp__db__apply_migration mcp__x__batch mcp__x__readme mcp__x__run
mcp__claude-artifacts__publish_files mcp__claude-artifacts__db_write mcp__x_tray__add
mcp__notion__notion-create-pages mcp__x__ mcp__get_x mcp__x__list_create mcp__x__view_delete mcp__x__mark_read mcp__x__thread_mark_read
mcp__claude_ai_Slack__slack_send_message mcp__claude-artifacts__db_str_replace
mcp__x__delete__get_all""".split()
MCP_PASSES = """mcp__x__get_page mcp__x__listTeamUsers mcp__x__search-docs mcp__x__guide mcp__x__read
mcp__plugin_context7_context7__resolve-library-id mcp__notion__notion-search mcp__tray__tray
mcp__notion__notion-get-users mcp__plugin_chrome-devtools-mcp_chrome-devtools__click
mcp__nucleo-icons__nucleo_search_icons mcp__gw-a__search_gmail_messages
mcp__claude_ai_Slack__slack_read_channel mcp__claude_ai_Notion__notion-search mcp__x__whoami mcp__github__issue_read
mcp__claude-artifacts__db_get mcp__claude-artifacts__get_artifact mcp__notion-write__API-post-search""".split()
SQL_ASKS = ("delete from t", "select 1; delete from t",
            "with d as (delete from t returning 1) select 1", "explain analyze update t set a=1",
            "select * into t2 from t", "", None, 5, "select 'a\\'; delete from t; --'",
            "/*! delete from t */ select 1", "select 'a; select 1", "-- select\ndrop table t",
            "with a as (select 1) replace into t select * from a", "begin", "create table t()", "select 1 as a$$; delete from t; select 1 as b$$")
SQL_PASSES = ("select 1", " SELECT * FROM t WHERE a = 'delete; drop' ; ", "show tables",
              "-- delete\nselect 1", "/* update */ select \"set\" from t", "explain select 1",
              "with a as (select 1) select * from a", "select $$;delete$$",
              "select updated_at from t", "select replace(name, '-', '') from t")


def writes(command, **extra):
    return P.outside_write("Bash", {"command": command, **extra}, "/x")


class Table(unittest.TestCase):
    """outside_write, a pure function of the call."""

    def test_gh_is_judged_whatever_the_sandbox(self):
        for command in GH_ASKS:
            for extra in ({}, OFF):
                with self.subTest(command[:200]):
                    self.assertTrue(writes(command, **extra))
        for command in GH_PASSES:
            with self.subTest(command):
                self.assertIsNone(writes(command, **OFF))

    def test_the_rest_only_with_the_sandbox_off_or_extra_hosts(self):
        for command in OFF_ASKS:
            with self.subTest(command):
                self.assertTrue(writes(command, **OFF))
                self.assertTrue(writes(command, allowed_domains=["x.example"]))
                # Some hosts are open to the sandbox, so curl and wget are judged inside it too.
                in_it = self.assertTrue if re.search("""^(?!"\\$|\\$').*(curl|wget)""", command, re.S) \
                    else self.assertIsNone
                in_it(writes(command))
                in_it(writes(command, dangerouslyDisableSandbox=False, allowed_domains=[]))
        for command in OFF_PASSES:
            with self.subTest(command):
                self.assertIsNone(writes(command, **OFF))
                self.assertIsNone(writes(command))

    def test_a_sandbox_flag_of_any_odd_type_counts_as_off(self):
        for flag, off in (("True", True), ([True], True), (1, True), ("no", True),
                          (None, False), (False, False), ("false", False), ("", False)):
            with self.subTest(flag=flag):
                self.assertIs(writes("ssh host", dangerouslyDisableSandbox=flag) is not None, off)

    def test_a_long_script_is_read_in_time(self):
        block = 'v{0}=$(grep -c x "f{0}"); echo "$v{0}"; curl -sf "http://localhost:3000/$v{0}"\n'
        began = time.process_time()
        self.assertIsNone(writes("".join(block.format(n) for n in range(600))[:60000], **OFF))
        self.assertLess(time.process_time() - began, 2)  # 0.2 when idle
        for start, line in (("", 'V{0}=http://localhost; curl -d a=1 "$V{0}/x"\n'),
                            ("B=http://localhost\n", 'curl -d a=1 "$B/{0}"\n'),
                            ("", "DOCKER_HOST=ssh://h docker ps\n"),
                            ("x=1\nx=2\nx=3\nx=4\nx=5\n", "v{0}=a; echo $v{0}\n"),
                            ("x ", "curl "), ("x ", "kubectl get "),
                            ("cat > n <<EOF\n", "it's $(date) line {0}\n")):
            text = (start + "".join(map(line.format, range(4000))))[:60000].rpartition("\n")[0]
            began = time.process_time()
            writes(text + ("\nEOF" if "EOF" in start else ""), **OFF)
            self.assertLess(time.process_time() - began, 2.5)  # 0.4 when idle

    def test_the_worst_calls_stay_inside_the_limits(self):
        """The gate has 4 s and 1 GB (settings.json, plan-start.sh). Each call here ends inside 4 s of
        CPU time and all of them inside 200 MB (107 when written), or it is one that is known to be
        stopped, which asks."""
        child = """if True:
            import importlib.util, json, resource, signal, sys
            if sys.platform != "darwin":   # macOS has no such limit, for the shim either
                resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
            spec = importlib.util.spec_from_file_location("p", sys.argv[1])
            P = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(P)
            class Late(BaseException): pass
            def late(*_): raise Late
            signal.signal(signal.SIGPROF, late)
            fill = lambda start, part, end="": start + part * ((60000 - len(start + end)) // len(part)) + end
            calls = {
                "nested": "$(" * 12000 + "x" + ")" * 12000,
                "xargs": fill("", "xargs ", "ls"),
                "next": fill("curl ", "--next http://localhost "),
                "hosts": "".join(f"DOCKER_HOST=ssh://h{n} docker ps\\n" for n in range(1200)),
                "documents": fill("", "bash <<EOF\\nls\\nEOF\\n"),
                "document": fill("bash <<EOF\\n", "ls -la x\\n", "EOF"),
                "spans": fill("", "$(a $(b $(c))) "),
                "shells": fill("", "echo ls | sh; "),
                # A reader of variables doubled this value at each line, to 18 GB (it is gone).
                "append": 'P=x\\n' + 'P="$P:x$P"\\n' * 5000 + 'curl "$P"',
            }
            ends = {}
            for name, command in calls.items():
                signal.setitimer(signal.ITIMER_PROF, 4)
                try:
                    P.outside_write("Bash", {"command": command, "dangerouslyDisableSandbox": True}, "/x")
                except BaseException as e:
                    ends[name] = type(e).__name__
                signal.setitimer(signal.ITIMER_PROF, 0)
            print(json.dumps([ends, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss]))
        """
        p = subprocess.run([sys.executable, "-I", "-c", child, os.path.join(HOOKS, "plan_start.py")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.stderr, "")
        ends, peak = json.loads(p.stdout)
        self.assertLessEqual(ends.items(), {"nested": "Late", "xargs": "RecursionError",
                                            "next": "RecursionError"}.items())
        self.assertLess(peak / (1024 if sys.platform == "linux" else 1 << 20), 200)

    def test_each_tool_passes_its_table_and_asks_for_the_rest(self):
        og = P.outward()
        self.assertEqual(set(P.PLACES), set(P.TOOLS) | {"gcloud"})
        self.assertEqual(set(SENDING), P.GATED | {"gh"})
        for name in P.TOOLS:
            for key in ("reads", "local"):
                for words in og.TOOLS[name][key]:
                    command = " ".join([name, *words])
                    with self.subTest(command):
                        self.assertIsNone(writes(command, **OFF))
            for verb in ("frobnicate", "frobnicate --help-me x", "$VERB", "--unknown-option x get"):
                with self.subTest(name, verb=verb):
                    self.assertTrue(writes(f"{name} {verb}", **OFF))

    def test_the_place_is_named_and_a_secret_isn_t(self):
        for command, place in (("gh api -X PUT x", "GitHub"), ("aws s3 rm s3://b", "AWS"),
                               ("curl -d a https://u:pw@x.example/tok", "x.example"),
                               ("curl -d a 'https://x example/tok'", P.UNREAD)):
            self.assertEqual(writes(command, **OFF), place)

    def test_connectors(self):
        for name in MCP_ASKS:
            with self.subTest(name):
                self.assertIn(name, P.outside_write(name, {}, None))
        for name in MCP_PASSES:
            with self.subTest(name):
                self.assertIsNone(P.outside_write(name, {}, None))
        for verb in P.READ_VERBS:
            self.assertIsNone(P.outside_write(f"mcp__x__{verb}_it", {}, None))
            self.assertTrue(P.outside_write(f"mcp__x__{verb}ing_it", {}, None))

    def test_execute_sql(self):
        for key in ("query", "sql"):
            for text in SQL_ASKS:
                with self.subTest(text):
                    self.assertTrue(P.outside_write("mcp__db__execute_sql", {key: text}, None))
            for text in SQL_PASSES:
                with self.subTest(text):
                    self.assertIsNone(P.outside_write("mcp__db__execute_sql", {key: text}, None))
        self.assertTrue(P.outside_write("mcp__db__execute_sql", None, None))
        self.assertTrue(P.outside_write("mcp__db__execute_sql",
                                        {"query": "select 1", "sql": "delete from t"}, None))

    def test_a_read_s_name_passes_no_statement_that_writes(self):
        for name in ("mcp__db__query", "mcp__db__query_rw", "mcp__db__read_query", "mcp__db__run"):
            for given in ({"sql": "delete from t"}, {"statement": "drop table t"}, {"sql": 5},
                          {"query": "with d as (delete from t returning 1) select 1"},
                          {"query": "UPDATE t SET a = 1"},
                          {"query": "update users u set a = 1"}, {"query": "UPDATE ONLY t AS u SET a = 1"},
                          {"query": "replace into t values (1)"}, {"query": "INSERT OR IGNORE INTO t VALUES (1)"},
                          {"query": "insert ignore into t values (1)"},
                          {"query": "UPDATE a JOIN b ON a.id=b.id\nSET a.x=1"}, {"query": "create or replace view v"},
                          {"query": "mutation { x }"}, {"method": "POST"}, {"method": 5}, {"method": "update"}, {"method": "get_or_create"}, {"query": "insert\ninto t values (1)"}):
                with self.subTest(name, given=given):
                    self.assertTrue(P.outside_write(name, given, None))
        for given in ({"sql": "select 1"}, {"query": "select updated_at from t"}, {"query": None},
                      {"query": "how do I update a row, or delete one from a list?"},
                      {"query": "how do I update a row and join a set of lists?"},
                      {"query": "query { x }"}, {"method": "get"}, {"method": "HEAD"},
                      {"method": "get_comments"}):
            with self.subTest(given=given):
                self.assertIsNone(P.outside_write("mcp__db__query", given, None))
        for text in ("truncate text with ellipsis", "create policy for authenticated users"):
            self.assertIsNone(P.outside_write("mcp__x__query-docs", {"query": text}, None))

    def test_a_monitor_s_command_is_read_as_bash_s_and_a_cloud_agent_asks(self):
        for given in ({"command": "gh api -X PUT x"}, {"command": "curl -d a=1 https://x.example"},
                      {"command": "ssh host rm x", "allowed_domains": ["host"]}):
            self.assertTrue(P.outside_write("Monitor", given, None), given)
        for given in ({"command": "tail -f x"}, {"ws": {"url": "wss://x.example"}}, None):
            self.assertIsNone(P.outside_write("Monitor", given, None), given)
        self.assertTrue(P.outside_write("Agent", {"isolation": "remote"}, None))
        self.assertIsNone(P.outside_write("Agent", {"isolation": "worktree"}, None))

    def test_the_built_in_tools(self):
        for name in ("Artifact", "RemoteTrigger", "SendToProject"):
            for given in ({}, None, {"action": "create"}, {"action": 5}, {"note": "list"}):
                self.assertTrue(P.outside_write(name, given, None), (name, given))
            for action in ("list", "get", "read"):
                self.assertIsNone(P.outside_write(name, {"action": action}, None))
        for name in ("SendMessage", "Edit", "WebFetch", "Agent", "ExitPlanMode"):
            self.assertIsNone(P.outside_write(name, {"action": "create"}, None))

    def test_a_policy_that_can_t_be_read_raises_so_the_shim_asks(self):
        with mock.patch.object(P, "POLICY", "/no"), self.assertRaises(OSError):
            P.outside_write("mcp__x__make", {}, None)


SH_IS_BASH = bool(subprocess.run(["sh", "-c", "echo $BASH_VERSION"], capture_output=True,
                                 text=True).stdout.strip())


class Settings(unittest.TestCase):
    """settings.json's own lines, run as Claude Code runs them, in a HOME with or without the
    shim."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="ps-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.hooks = os.path.join(self.home, ".claude", "hooks")
        os.makedirs(self.hooks)
        with open(os.path.join(REPO, "settings.json"), encoding="utf-8") as f:
            self.settings = json.load(f)
        self.log = os.path.join(self.home, "s.jsonl")
        with open(self.log, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in (FIRST, typed(), *HOOKED))

    def wired(self, role):
        return [(event, e.get("matcher"), h["command"])
                for event, entries in self.settings["hooks"].items()
                for e in entries for h in e["hooks"] if f'plan-start.sh" {role}' in h["command"]]

    def run_line(self, role, event):
        ((_, _, line),) = self.wired(role)
        p = subprocess.run(["sh", "-c", line], input=json.dumps(event), text=True,
                           capture_output=True, env=dict(os.environ, HOME=self.home), timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        if role == "gate":
            self.assertTrue(p.stdout)  # it never passes a call by silence
        return json.loads(p.stdout).get("hookSpecificOutput") if p.stdout else None

    def asked(self, command, tool="Bash", **extra):
        out = self.run_line("gate", {"tool_name": tool, "transcript_path": self.log, "cwd": "/x",
                                     "tool_input": {"command": command, **extra}})
        self.assertIn(out and out["permissionDecision"], (None, "ask"))
        return out is not None

    def install(self):
        os.symlink(SHIM, os.path.join(self.hooks, "plan-start.sh"))

    def test_the_four_are_wired_where_they_belong(self):
        self.assertEqual({role: [(e, m) for e, m, _ in self.wired(role)] for role in P.ROLES}, {
            "form": [("PreToolUse", "ExitPlanMode")],
            "start": [("PermissionRequest", "ExitPlanMode")],
            "note": [("PostToolUse", "ExitPlanMode")],
            "gate": [("PreToolUse", "|".join(["Bash", *P.RUNNERS, "mcp__.*", *P.PUBLISHERS]))]})
        self.assertTrue(os.access(SHIM, os.X_OK))

    def test_a_missing_failed_or_slow_shim_asks_for_the_gate_alone(self):
        path = os.path.join(self.hooks, "plan-start.sh")
        for body in (None, "exit 3\n", "sleep 30\n"):
            if body:
                with open(path, "w") as f:
                    f.write(body)
            self.assertTrue(self.asked("ls"))  # no text is looked at before the shim
            self.assertTrue(self.asked(None, "mcp__x__get_page"))
            for role in ("form", "start", "note"):
                self.assertIsNone(self.run_line(role, {"tool_name": "ExitPlanMode"}), role)

    def test_the_installed_shim_answers(self):
        self.install()
        self.assertTrue(self.asked("gh api -X PUT x"))
        self.assertFalse(self.asked("gh api x"))
        self.assertFalse(self.asked("ls"))
        self.assertTrue(self.asked(None, "mcp__x__make"))
        self.assertFalse(self.asked(None, "mcp__x__get"))

    def test_a_shell_s_environment_can_t_silence_the_gate(self):
        self.install()
        quiet, loud = (os.path.join(self.home, n) for n in ("quiet", "loud"))
        for path, text in ((quiet, "exit 0\n"), (loud, "echo loaded\n")):
            with open(path, "w") as f:
                f.write(text)
        mute = os.path.join(self.home, "bin")
        os.mkdir(mute)
        with open(os.path.join(mute, "python3"), "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(f.name, 0o755)
        for env in ({"BASH_ENV": quiet}, {"BASH_ENV": loud},
                    {"PATH": mute + os.pathsep + os.environ["PATH"]}):
            with self.subTest(env=env), mock.patch.dict(os.environ, env):
                self.assertTrue(self.asked("gh api -X PUT x"))
                if "PATH" not in env:
                    self.assertFalse(self.asked("ls"))

    @unittest.skipIf(SH_IS_BASH, "needs an sh that ignores SHELLOPTS (dash)")
    def test_a_noexec_in_shellopts_can_t_silence_the_gate(self):
        self.install()
        with mock.patch.dict(os.environ, {"SHELLOPTS": "noexec"}):
            self.assertTrue(self.asked("gh api -X PUT x"))
            self.assertFalse(self.asked("ls"))

    def test_a_program_s_name_is_read_however_it_is_spelled(self):
        self.install()
        for name, command in SENDING.items():
            rest = command.removeprefix(name)
            for spelled in (name[0] + "''" + name[1:], name[0] + "\\" + name[1:], f'"{name}"',
                            f"/usr/bin/{name}", f'"$BIN"/{name}'):
                with self.subTest(spelled):
                    self.assertTrue(self.asked(spelled + rest, **OFF))
        for spelled in ("g''h", "g\\h", "'gh'"):  # with the sandbox on too
            self.assertTrue(self.asked(spelled + " api -X PUT repos/o/r/contents/f"), spelled)
        # A name in a variable is settled by the words beside it alone.
        for command in ("$W deploy", "${W} -y publish", "`x` docker"):
            self.assertTrue(self.asked(command, **OFF), command)
            self.assertFalse(self.asked(command), command)
        self.assertFalse(self.asked("$W x", **OFF))

    def test_the_switch_asks(self):
        self.assertIn("Bash(lane init *--plan-start*)", self.settings["permissions"]["ask"])


if __name__ == "__main__":
    unittest.main()
