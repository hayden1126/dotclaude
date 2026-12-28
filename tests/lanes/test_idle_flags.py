"""The board's idle flags and `lane asks`'s chat waits (lane stop-check, 2026-11-09).

stalled: a lane whose live sessions are all idle, whose record's Next holds an item and whose
Asks for Hayden is empty, while its last reply names no wait and it isn't waiting its merge turn.
unanswered: an idle session whose transcript ends on a prompt (typed, a peer's, a notice) older
than a grace period, with no reply after it. `lane asks` also prints the Waiting on you list of
each lane's newest session's last reply, from the stop record stop-ring writes at each Stop.

Live sessions are this test's own pid and its parent's, as tests/lanes/test_lead.py's Ctx does.
"""
import contextlib
import json
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _fixture import LANE as CLI, LanesRepo, lanelib  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(CLI), "..", "..", "tray", "scripts"))
import traystore  # noqa: E402

LANE = "chart-fix"


class Idle(LanesRepo):
    def setUp(self):
        super().setUp()
        self.lane("new", LANE)
        self.path = self.lane_path(LANE)
        # `lane new` seeds an excluded-guard ask here (the test origin is a local path)
        self.section("Asks for Hayden", "<!-- none -->")

    # ---- fixtures ----
    def session(self, pid, sid, status="idle"):
        self.write(os.path.join(self.home, ".claude", "sessions", f"{pid}.json"),
                   json.dumps({"pid": pid, "sessionId": sid, "cwd": self.path,
                               "procStart": str(lanelib.proc_start(pid)),
                               "tmux": "proj:@3.%7", "status": status}))

    def section(self, name, body):
        """Replace the record section `## <name>` with body (comments and all)."""
        path = self.record(LANE)
        with open(path) as f:
            text = f.read()
        new, n = re.subn(rf"(?ms)^(## {re.escape(name)}[^\n]*\n).*?(?=^## |\Z)",
                         lambda m: m.group(1) + body + "\n\n", text)
        self.assertEqual(n, 1, name)
        with open(path, "w") as f:
            f.write(new)

    def stop_record(self, sid, reply, transcript=None, age=30):
        """stop-ring's record, which names the session's transcript."""
        at = time.time() - age  # wall clock
        rec = {"session_id": sid, "time": at, "waits": [], "tasks": [],
               "replies": [{"prompt_id": "p1", "text": reply, "time": at}]}
        if transcript:
            rec["transcript_path"] = transcript
        self.write(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "stops", sid + ".json"),
                   json.dumps(rec))

    def verdict(self, sid, why="block", waits=(), age=30):
        """The stop-check hook's record of the session's last Stop (hooks/stop_check.py)."""
        self.write(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "stop-check",
                                sid + ".json"),
                   json.dumps({"prompt_id": "p1", "time": time.time() - age,  # wall clock
                               "why": why, "waits": list(waits), "blocked": None}))

    def transcript(self, sid, *rows):
        d = os.path.join(self.home, ".claude", "projects", "-proj-lanes-" + LANE)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, sid + ".jsonl")
        with open(path, "w") as f:
            for r in rows:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        return path

    def registered(self, *sessions, proof=True):
        """lane.json's sessions[], as lane-identity writes them at SessionStart, and (proof)
        each one's transcript, whose first cwd places it in the lane (lanelib.lane_sid)."""
        for entry in sessions if proof else ():
            self.transcript(entry["session_id"], dict(reply(), cwd=self.path))
        rec = self.lane_json(LANE)
        rec["sessions"] = list(sessions)
        self.write(os.path.join(self.common, "lanes", LANE, "lane.json"), json.dumps(rec))

    def row(self):
        rows = {r["id"]: r for r in json.loads(self.lane("ls", "--json"))}
        return rows[LANE]

    def flags(self):
        head, *lines = self.lane("ls").splitlines()
        line = next(line for line in lines if line.split()[0] == LANE)
        return set(self.row()["flags"]), line


def prompt(text="go on", kind="human", age=600):
    when = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age))  # wall clock
    return {"type": "user", "promptId": "p9", "origin": {"kind": kind}, "timestamp": when,
            "message": {"role": "user", "content": text}}


def reply(text="Done.", age=590):
    when = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age))  # wall clock
    return {"type": "assistant", "timestamp": when,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


class Stalled(Idle):
    def setUp(self):
        super().setUp()
        self.section("Next", "- Step 2: build the axis labels, tests first.")
        self.session(os.getpid(), "s-1")
        self.verdict("s-1")
        self.env["FAKE_GH_OUT"] = "[]"  # gh answers: no PR

    def test_an_idle_lane_with_work_in_next_and_no_asks_is_stalled(self):
        flags, cell = self.flags()
        self.assertIn("stalled", flags)
        self.assertIn("stalled", cell)
        self.assertEqual(self.row()["stalled_why"], "- Step 2: build the axis labels, tests first.")

    def test_a_busy_session_is_not_stalled(self):
        self.session(os.getppid(), "s-2", "busy")
        self.assertNotIn("stalled", self.flags()[0])

    def test_no_live_session_is_orphan_not_stalled(self):
        os.unlink(os.path.join(self.home, ".claude", "sessions", f"{os.getpid()}.json"))
        flags = self.flags()[0]
        self.assertNotIn("stalled", flags)
        self.assertIn("orphan", flags)

    def test_an_empty_or_keep_open_only_next_is_not_stalled(self):
        for body in ("<!-- nothing yet -->", "- Keep open: two more PRs follow."):
            with self.subTest(body=body):
                self.section("Next", body)
                self.assertNotIn("stalled", self.flags()[0])

    def test_an_open_ask_is_not_stalled(self):
        self.section("Asks for Hayden", "<!-- -->\n- pick the chip row or the dropdown")
        self.assertNotIn("stalled", self.flags()[0])

    def test_a_stop_the_hook_let_through_is_not_stalled(self):
        # the hook's own verdict: a wait line, a message to the lead, a running agent, a
        # pass, Hayden's own turn
        for why in ("waiting-list", "message", "background", "pass-pending", "hayden",
                    "no-turn"):
            with self.subTest(why=why):
                self.verdict("s-1", why)
                self.assertNotIn("stalled", self.flags()[0])
        self.verdict("s-1", "block")
        self.assertIn("stalled", self.flags()[0])

    def test_no_hook_record_or_no_gh_answer_is_not_stalled(self):
        os.unlink(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "stop-check",
                               "s-1.json"))
        self.assertNotIn("stalled", self.flags()[0])
        self.verdict("s-1")
        del self.env["FAKE_GH_OUT"]  # gh fails: whether it waits its merge turn is unknown
        self.assertNotIn("stalled", self.flags()[0])

    def test_a_lane_waiting_its_merge_turn_is_not_stalled(self):
        branch = self.lane_json(LANE)["branch"]
        self.commit("axis.txt", "x\n", cwd=self.path)
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 5, "state": "OPEN",
                                               "headRefName": branch, "mergedAt": None,
                                               "createdAt": "2026-11-01T00:00:00Z"}])
        self.assertIn("stalled", self.flags()[0])  # an open PR, but HEAD isn't pushed
        self.git("update-ref", f"refs/remotes/origin/{branch}", head)
        self.assertNotIn("stalled", self.flags()[0])

    def test_a_push_to_another_remote_counts_too(self):
        branch = self.lane_json(LANE)["branch"]
        head = self.git("rev-parse", "HEAD", cwd=self.path).strip()
        self.env["FAKE_GH_OUT"] = json.dumps([{"number": 5, "state": "OPEN",
                                               "headRefName": branch, "mergedAt": None,
                                               "createdAt": "2026-11-01T00:00:00Z"}])
        self.git("update-ref", f"refs/remotes/fork/{branch}", head)
        self.assertNotIn("stalled", self.flags()[0])


class Unanswered(Idle):
    def setUp(self):
        super().setUp()
        self.session(os.getpid(), "s-1")

    def test_a_prompt_with_no_reply_is_flagged(self):
        for kind in ("human", "peer", "task-notification"):
            with self.subTest(kind=kind):
                path = self.transcript("s-1", reply(age=900), prompt(kind=kind))
                self.stop_record("s-1", "Done.", transcript=path)
                self.assertIn("unanswered", self.flags()[0])

    def test_found_without_a_stop_record_too(self):
        # the session that never replied to its first prompt has never stopped
        self.transcript("s-1", prompt("You are lane `chart-fix`. Read your lane record ..."))
        self.assertIn("unanswered", self.flags()[0])

    def test_a_reply_a_compaction_or_a_fresh_prompt_is_not(self):
        cases = {
            "reply": (prompt(), reply()),
            "compaction": (reply(age=900), {"type": "system", "subtype": "compact_boundary"},
                           {"type": "user", "isCompactSummary": True, "timestamp":
                            prompt()["timestamp"], "message": {"role": "user",
                                                               "content": "This session is..."}}),
            "compaction with an origin": (
                reply(age=900), {"type": "system", "subtype": "compact_boundary"},
                dict(prompt("This session is being continued..."), isCompactSummary=True)),
            "fresh": (reply(age=900), prompt(age=20)),
            "tool result": (prompt(), {"type": "user", "timestamp": prompt()["timestamp"],
                                       "message": {"role": "user", "content": [
                                           {"type": "tool_result", "tool_use_id": "t",
                                            "content": "ok"}]}}),
        }
        for name, rows in cases.items():
            with self.subTest(name=name):
                self.stop_record("s-1", "Done.", transcript=self.transcript("s-1", *rows))
                self.assertNotIn("unanswered", self.flags()[0])

    def test_a_busy_session_is_not(self):
        self.session(os.getpid(), "s-1", "busy")
        self.stop_record("s-1", "Done.", transcript=self.transcript("s-1", reply(), prompt()))
        self.assertNotIn("unanswered", self.flags()[0])


class ChatAsks(Idle):
    LIST = ("approve the push", "pick A or B")

    def test_the_newest_live_sessions_waiting_list_is_listed(self):
        self.registered({"session_id": "s-old", "startedAt": "2026-11-08T01:00:00Z"},
                        {"session_id": "s-new", "startedAt": "2026-11-09T01:00:00Z"})
        self.verdict("s-old", "waiting-list", ["stale ask"], age=3600)
        self.verdict("s-new", "waiting-list", self.LIST)
        out = self.lane("asks")
        self.assertIn(f"{LANE}: - approve the push (chat, session s-new)", out)
        self.assertIn(f"{LANE}: - pick A or B (chat, session s-new)", out)
        self.assertNotIn("stale ask", out)
        self.assertNotIn("no open asks", out)

    def test_record_asks_come_first_and_both_show(self):
        self.section("Asks for Hayden", "- merge #5")
        self.registered({"session_id": "s-1", "startedAt": "2026-11-09T01:00:00Z"})
        self.verdict("s-1", "waiting-list", self.LIST)
        lines = self.lane("asks").strip().splitlines()
        self.assertEqual(lines[0], f"{LANE}: - merge #5")
        self.assertEqual(len(lines), 3)

    def test_an_ended_session_or_a_stop_with_no_list_shows_nothing(self):
        cases = (({"session_id": "s-1", "startedAt": "x", "endedAt": "y"}, self.LIST),
                 ({"session_id": "s-1", "startedAt": "x"}, ()))
        for entry, waits in cases:
            with self.subTest(ended="endedAt" in entry):
                self.registered(entry)
                self.verdict("s-1", "waiting-list", waits)
                self.assertIn("no open asks", self.lane("asks"))

    def test_a_session_claude_code_doesnt_place_in_the_lane_is_ignored(self):
        # sandboxed Bash can write lane.json's sessions[]: a forged entry proves nothing
        self.registered({"session_id": "s-1", "startedAt": "x"}, proof=False)
        self.verdict("s-1", "waiting-list", self.LIST)
        self.assertIn("no open asks", self.lane("asks"))

    def test_a_lone_surrogate_in_an_old_record_breaks_nothing(self):
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.verdict("s-1", "waiting-list", ["a\ud800b"])
        self.assertIn(f"{LANE}: - a?b (chat, session s-1)", self.lane("asks"))

    def test_junk_in_the_record_shows_nothing_and_breaks_nothing(self):
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.verdict("s-1", "waiting-list", [3, None, "real ask\x1b[2J"])
        out = self.lane("asks")
        self.assertIn(f"{LANE}: - real ask?[2J (chat, session s-1)", out)


class Tray(Idle):
    """With the Tray on (skills/tray), its items are what a lane asks of Hayden too."""

    def setUp(self):
        super().setUp()
        self.db = os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "tray", "tray.db")
        repo = lanelib.Repo(self.main, self.common)
        self.at = traystore.At(f"{repo.key}/{LANE}", os.path.join(self.tmp, "on.toml"), self.common)
        self.write(self.at.config, "tray = true\n")

    def on(self):
        self.lane("init", "--tray")

    def op(self, scope=LANE, **request):
        at = self.at._replace(scope=f"{self.at.key}/{scope}")
        with contextlib.closing(traystore.connect(self.db)) as d:
            got = traystore.op(d, at, f"s-{scope}", request)
        self.assertNotIn("error", got)
        return got

    def file(self, title, kind="step", scope=LANE, **more):
        return self.op(scope, action="add", kind=kind, title=title, **more)["id"]

    def him(self, do, item):
        with contextlib.closing(traystore.connect(self.db)) as d:
            traystore.hayden(d, self.at.key, {"do": do, "id": item, "rev": 1, "text": None})

    def test_asks_lists_what_waits_on_him_there_the_leads_too(self):
        self.on()
        self.lane("new", "api-docs")
        self.section("Asks for Hayden", "- merge #5")
        self.file("Run 012.sql", waits=True)
        self.file("The new project id", kind="waiting")
        self.file("The console's address", kind="note")
        self.him("tick", self.file("Already done"))
        self.file("Check the page", scope="api-docs")
        self.file("Renew the token", scope="main")
        lines = [line for line in self.lane("asks").splitlines() if "excluded-guard" not in line]
        self.assertEqual(lines, [
            "api-docs: - T5 Check the page (on the Tray, step)",
            f"{LANE}: - merge #5",
            f"{LANE}: - T1 Run 012.sql (on the Tray, step, the lane stops for it)",
            f"{LANE}: - T2 The new project id (on the Tray, waiting)",
            "lead: - T6 Renew the token (on the Tray, step)"])

    def test_a_chat_line_of_ids_alone_is_not_repeated(self):
        self.on()
        self.file("Run 012.sql", waits=True)
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.him("tick", self.file("Ticked a moment ago", waits=True))
        self.verdict("s-1", "waiting-list", ["T1 and T2", "**T1**", "your yes to push (T1 is done)"])
        out = self.lane("asks")
        self.assertEqual(out.count("(chat, session"), 1, out)
        self.assertIn(f"{LANE}: - your yes to push (T1 is done) (chat, session s-1)", out)

    def test_a_chat_line_with_an_id_not_listed_still_shows(self):
        self.on()
        self.file("Run 012.sql", waits=True)
        self.file("The console's address", kind="note")
        self.registered({"session_id": "s-1", "startedAt": "x"})
        for line in ("T2", "T1, T9"):  # a note he can only read, and one the store doesn't have
            with self.subTest(line=line):
                self.verdict("s-1", "waiting-list", [line])
                self.assertIn(f"{LANE}: - {line} (chat, session s-1)", self.lane("asks"))

    def test_a_note_the_lane_stops_for_is_listed(self):
        self.on()
        self.file("The console's address", kind="note", waits=True)
        self.assertEqual(self.lane("asks"), f"{LANE}: - T1 The console's address (on the Tray, "
                                            "note, the lane stops for it)\n")

    def guide(self, *titles, **more):
        """A guide and its steps, by id."""
        got = self.op(action="add", kind="guide", title="Set it up", steps=[{"title": t} for t in titles], **more)
        return got["id"], got["steps"]

    def test_a_guide_is_one_line_and_its_steps_none_but_one_the_lane_stops_for(self):
        self.on()
        guide, (a, b, c) = self.guide("A", "B", "C")
        self.him("tick", a)
        self.him("question", b)
        line = f"{LANE}: - T{guide} Set it up (on the Tray, guide)\n"
        self.assertEqual(self.lane("asks"), line)
        self.op(action="edit", id=c, rev=1, waits=True)
        self.assertEqual(self.lane("asks"),
                         f"{line}{LANE}: - T{c} C (on the Tray, step, the lane stops for it)\n")

    def test_a_guide_that_waits_on_the_lane_is_not_asked_of_him(self):
        self.on()
        guide, (a,) = self.guide("A", waits=True)
        self.him("problem", a)
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.verdict("s-1", "waiting-list", [f"T{guide}", f"T{a}"])
        self.assertEqual(self.lane("asks"), "no open asks\n")

    def test_a_step_the_lane_stops_for_is_no_stall(self):
        self.on()
        self.section("Next", "- Step 2: build the axis labels, tests first.")
        self.session(os.getpid(), "s-1")
        self.verdict("s-1")
        self.env["FAKE_GH_OUT"] = "[]"
        guide, (a, b) = self.guide("A", "B")
        self.assertIn("stalled", self.flags()[0])
        self.op(action="edit", id=b, rev=1, waits=True)
        self.assertNotIn("stalled", self.flags()[0])

    def test_off_or_without_a_store_nothing_changes(self):
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.verdict("s-1", "waiting-list", ["T1"])
        before = f"{LANE}: - T1 (chat, session s-1)\n"
        p = self.run_lane("asks")
        self.assertEqual((p.stdout, p.stderr), (before, ""))
        self.file("Run 012.sql")  # filed before it was switched off
        p = self.run_lane("asks")
        self.assertEqual((p.stdout, p.stderr), (before, ""))

    def test_on_with_no_store_yet_says_that_nothing_waits(self):
        self.on()
        p = self.run_lane("asks")
        self.assertEqual((p.stdout, p.stderr), ("no open asks\n", ""))
        self.assertFalse(os.path.exists(os.path.dirname(self.db)))

    def test_a_folder_it_cannot_write_is_read_all_the_same(self):
        self.on()  # as in the Bash sandbox
        self.file("Run 012.sql")
        folder = os.path.dirname(self.db)
        self.addCleanup(os.chmod, folder, 0o700)
        os.chmod(folder, 0o500)
        p = self.run_lane("asks")
        self.assertEqual((p.stdout, p.stderr),
                         (f"{LANE}: - T1 Run 012.sql (on the Tray, step)\n", ""))

    def test_a_store_it_cannot_read_costs_only_its_own_lines(self):
        self.on()
        self.file("Run 012.sql")
        self.section("Asks for Hayden", "- merge #5")
        self.registered({"session_id": "s-1", "startedAt": "x"})
        self.verdict("s-1", "waiting-list", ["T1"])
        with contextlib.closing(traystore.connect(self.db)) as d:
            d.execute("PRAGMA user_version=99")
        p = self.run_lane("asks")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout, f"{LANE}: - merge #5\n{LANE}: - T1 (chat, session s-1)\n")
        self.assertIn("couldn't read the Tray", p.stderr)

    def test_an_item_the_lane_stops_for_is_no_stall(self):
        self.section("Next", "- Step 2: build the axis labels, tests first.")
        self.session(os.getpid(), "s-1")
        self.verdict("s-1")
        self.env["FAKE_GH_OUT"] = "[]"
        self.file("Run 012.sql", waits=True)
        self.assertIn("stalled", self.flags()[0])  # off: the store isn't asked
        self.on()
        self.assertNotIn("stalled", self.flags()[0])
        self.him("tick", 1)  # which wakes it, so an idle session has nothing left to wait for
        self.file("Tonight, whenever")  # it doesn't stop for this one
        self.assertIn("stalled", self.flags()[0])
        with contextlib.closing(traystore.connect(self.db)) as d:
            d.execute("PRAGMA user_version=99")
        self.assertNotIn("stalled", self.row()["flags"])  # it can't be known


class Helpers(unittest.TestCase):
    def test_next_items_keeps_its_own_bullet_rule(self):
        # the wait-list parser's bullet pattern once replaced lanelib.BULLET, merging a bare
        # marker line into the step before it (pass's approval reads next_items too)
        self.assertEqual(lanelib.next_items("- step one\n- \n- step two"),
                         ["- step one", "- ", "- step two"])



if __name__ == "__main__":
    unittest.main()
