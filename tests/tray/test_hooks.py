"""The Tray plugin's command hooks (skills/tray/scripts/trayhooks.py): what goes back to Claude as a reply
ends, and what it is told again after a compaction."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_store  # noqa: E402  (by module, or its tests would be collected here too)
import trayhooks  # noqa: E402  (on sys.path through test_store)
import traystore  # noqa: E402


class Replies(test_store.Store):
    def setUp(self):
        super().setUp()
        self.plain, self.waits = self.file("PLAIN"), self.file("NEEDED", waits=True)

    def assertJudged(self, text, lane="x", unfiled=(), stale=(), closed=(), done=(), yours=()):
        with traystore.transaction(self.d):
            got = trayhooks.judge(self.d, self.at(lane), trayhooks.waiting_entries(text))
        self.assertEqual(got, trayhooks.Verdict(*map(list, (unfiled, stale, closed, done, yours))))

    def guide(self, *bodies):
        got = self.op("add", kind="guide", title="GUIDE", steps=[
            {"title": f"s{n}", "body": body} for n, body in enumerate(bodies, 1)])
        return got["id"], got["steps"]

    def test_steps_of_a_guide(self):
        guide, (a, b, c) = self.guide({}, {"needs": [1]}, {"needs": [1]})
        for lane in ("x", "main"):
            self.assertJudged(f"Waiting on you: T{guide}", lane=lane)
            self.assertJudged(f"Waiting on you: T{b}, no rush", lane=lane)  # he did nothing on it yet
        self.assertJudged(f"Waiting on you: T{b}", lane="y", closed=[b])
        self.him("tick", a)
        self.confirm()
        self.assertJudged(f"Waiting on you: T{a}", done=[a])
        self.him("untick", a)
        self.confirm()
        self.him("problem", a, "old menu")
        self.assertJudged(f"Waiting on you: T{guide}, T{a}")  # the wake is on its way
        self.confirm()
        self.assertJudged(f"Waiting on you: T{guide}, T{a}", yours=[guide, a])
        self.assertJudged(f"Waiting on you: T{b}", yours=[b])  # paused by the other
        self.op("reply", id=a, rev=self.rev(a), text="It moved.")
        self.assertJudged(f"Waiting on you: T{guide}, T{a}")
        self.him("tick", a)
        self.op("edit", id=a, rev=self.rev(a), again="It was reset.")
        self.assertJudged(f"Waiting on you: T{b}")  # his to do, after the other
        for step in (a, b, c):
            self.him("tick", step)
        self.confirm()
        self.assertJudged(f"Waiting on you: T{guide}", yours=[guide])

    def waits_for(self, item):
        return self.d.execute("select need from follow where item=?", (item,)).fetchone()[0] == 1

    def test_what_went_back_on_the_first_day(self):
        """2026-12-26: three replies went back, and each time he got something worse."""
        with mock.patch.object(trayhooks, "other_lanes", lambda at: ["settings-rules"]):
            self.assertJudged("Waiting on you:\n- **settings-rules (tab 16):** answer its two questions; "
                              "its plan comes after that.", lane="main")
        first, second = self.file(lane="main"), self.file(lane="main")
        self.assertJudged(f"Waiting on you:\n- T{first} and T{second} on your Tray; neither holds me up.\n"
                          "- May I close lane false-alarms with `lane done false-alarms --abandon`?",
                          lane="main")
        self.assertFalse(self.waits_for(first) or self.waits_for(second))
        self.assertJudged("Waiting on you:\n- Shall I open a lane now for that small PR, with PR 3 after "
                          "it? Or straight to PR 3?", lane="main")

    def test_what_a_different_lane_asks_is_neither_filed_nor_repeated(self):
        lanes = ["shop", "docs-2"]
        with mock.patch.object(trayhooks, "other_lanes", lambda at: ["lead", *lanes]):
            for entry in ("Shop: choose **Yes** on the prompt.", "**docs-2:** pick the fix.",
                          "`shop`: choose the fix.", "Lane shop: choose the fix.",
                          "Tab 9 (shop): try the page from your phone.",
                          "**Tab 4 (gone-lane):** answer its question or press Esc.",
                          "Tab 5 (`gone-lane`): answer it so it can start building.",
                          "**gone-lane (tab 15 when I last checked):** choose the fix.",
                          "Answer the permission prompt in tab 11 (gone-lane): it's stopped until you do.",
                          "Look at tab 11 (shop) and answer what it's asking.",
                          "In shop's window: accept its plan.", "In the lead's window: pick the order.",
                          "The question in lane docs-2's window."):
                with self.subTest(entry=entry):
                    self.assertJudged(f"Waiting on you:\n- {entry}")
            for entry in ("Tab 1, 8 or 9: run `apply.py`.", "Shopping list: paste it here.", "Shop page: check it on your phone.",
                          "docs-20: paste the log.", "Run the page's test and tell `shop` what it shows.",
                          "Paste the block in tab 3 here.", "Try the shop on your phone.",
                          "After the restart, type `back` in tab 1 (this window).",
                          "Tell me whether the block in tab 3 (`Ctrl-b 3`) is orange.",
                          "In a new tab, run `apply.py`.", "Run `apply.py` in tab 3."):
                with self.subTest(entry=entry):
                    self.assertJudged(f"Waiting on you:\n- {entry}", unfiled=[entry])

    def test_its_own_tab_and_a_shell_are_not_a_different_lane(self):
        for lane, name in (("x", "x"), ("main", "lead"), ("main", "main")):
            for entry in (f"Run 012.sql in tab 14 ({name})", f"**{name} (tab 14):** run 012.sql",
                          f"Tab 14 (`{name}`): run 012.sql", "Run the migration in tab 4 (zsh)."):
                with self.subTest(lane=lane, entry=entry):
                    self.assertJudged(f"Waiting on you:\n- {entry}", lane=lane, unfiled=[entry])
        self.assertJudged("Waiting on you:\n- Tab 14 (x-2): pick the fix.")
        with mock.patch.object(trayhooks, "other_lanes", lambda at: []):
            self.assertJudged("Waiting on you:\n- (5 min) run apply.py", unfiled=["(5 min) run apply.py"])

    def test_a_question_the_reply_asks_is_left_alone(self):
        for entry in ("Should I plan for a font without icons?", "Which of the two names do you want?",
                      "**Answer here, no rush:** should I open a small lane for it?",
                      "Do you want the one-key version, or is this enough? (this window)",
                      "Here: what time should I have the lanes ready?", "What port is it on?",
                      "Not urgent, answer in this window: which look is better?",
                      "**Open question:** PR 3 needs a guide first. Should I draft it?",
                      "Open a lane for it now vs. later, or should I wait?"):
            with self.subTest(entry=entry):
                self.assertJudged(f"Waiting on you:\n- {entry}")

    def test_an_item_it_stops_for_is_marked_with_no_second_reply(self):
        for reply in ("Waiting on you: T{}", "Waiting on you:\n- T{}: run it, then tell me",
                      "Waiting on you:\n- Run it (T{})."):
            with self.subTest(reply=reply):
                item = self.file()
                self.assertJudged(reply.format(item))
                self.assertTrue(self.waits_for(item))
                self.assertEqual(self.rev(item), 1)  # or his next click would be refused
                self.him("tick", item)
                self.assertEqual(self.pending()["how"], "wake")
                self.confirm()

    def test_one_it_says_it_does_not_stop_for_is_not_marked(self):
        for words in ("no rush", "not urgent", "doesn't block me", "neither of them stops me",
                      "nothing waits for it"):
            with self.subTest(words=words):
                item = self.file()
                self.assertJudged(f"Waiting on you: T{item}, {words}")
                self.assertFalse(self.waits_for(item))
        for words in ("I can't go on, it blocks me", "not done yet: the build waits for it"):
            with self.subTest(words=words):
                item = self.file()
                self.assertJudged(f"Waiting on you: T{item}, {words}")
                self.assertTrue(self.waits_for(item))

    def test_a_tick_before_the_mark_still_wakes_it(self):
        self.him("tick", self.plain)
        self.assertEqual(self.pending()["how"], "soon")
        self.assertJudged(f"Waiting on you: T{self.plain}")
        self.assertEqual(self.pending()["how"], "wake")

    def test_a_list_of_things_that_wait(self):
        self.assertJudged("Done.\n\n**Waiting on you:**\n- run 012.sql\n- your yes to push x\n"
                          "- T99, once more\n1. nothing", unfiled=["run 012.sql"], closed=[99])

    def test_an_item_named_must_wake_and_still_be_open(self):
        self.assertJudged(f"Waiting on you: T{self.waits}")
        self.assertJudged(f"Waiting on you: T{self.plain}, T{self.waits}, T{self.plain}")
        self.him("tick", self.waits)
        self.assertJudged(f"Waiting on you: T{self.waits}")  # the wake is on its way
        self.confirm()
        self.assertJudged(f"Waiting on you: T{self.waits}", stale=[self.waits])
        self.him("note", self.waits, "by the way")  # which wouldn't wake it
        self.assertJudged(f"Waiting on you: T{self.waits}", stale=[self.waits])

    def test_one_he_takes_off_while_the_reply_is_written(self):
        self.him("remove", self.waits)
        self.assertJudged(f"Waiting on you: T{self.waits}")  # the wake is on its way
        self.confirm()
        self.assertJudged(f"Waiting on you: T{self.waits}", closed=[self.waits])
        self.him("remove", self.plain)  # which wouldn't wake it if it didn't stop for it
        self.assertJudged(f"Waiting on you: T{self.plain}, no rush", closed=[self.plain])
        self.assertJudged(f"Waiting on you: T{self.plain}")

    def test_items_nothing_reaches_it_from(self):
        theirs, shut = self.file(lane="y"), self.file()
        self.op("withdraw", id=shut, rev=1, reason="done")
        self.assertJudged(f"Waiting on you: T{theirs}, T{shut}", closed=[theirs, shut])
        self.assertJudged(f"Waiting on you: T{theirs}, T{shut}", lane="main", closed=[shut])
        self.assertFalse(self.waits_for(theirs))

    def test_approvals_and_nothing_are_left_alone(self):
        for entry in ("nothing", "None.", "n/a", "your approval of T1", "your OK to delete it",
                      "push T1?", "**Merge** it", "the go-ahead", "--", "Deploy to prod"):
            with self.subTest(entry=entry):
                self.assertJudged(f"Waiting on you:\n- {entry}")

    def test_an_item_told_in_words_is_still_that_item(self):
        for entry in (f"T{self.plain}: approve the consent screen",
                      f"**Approve** the consent screen (T{self.plain})."):
            with self.subTest(entry=entry):
                self.d.execute("update follow set need=0")
                self.assertJudged(f"Waiting on you:\n- {entry}")
                self.assertTrue(self.waits_for(self.plain))

    def test_an_approval_asked_in_other_words_stays_in_the_chat(self):
        for entry in ("Yes or no in this window to pushing `fix/axis` and opening a draft PR.",
                      "Say if I may delete the three old index entries.",
                      "May I run the case once more, at more than $0.31 of usage?",
                      "Can I merge #12 after the docs PR?",
                      "In the lead's window: say yes when it asks to close lane docs.",
                      "Say **go** for the deploy.", "OK to push `fix/axis`?",
                      "Is it okay if I drop the table?", "Shall I push `fix/axis`?",
                      "Should I merge #12?", "Want me to deploy?", "Your go to push",
                      "Yes or no: push `fix/axis`?", "Yes or no to the merge of #12",
                      "Say **OK** to push `fix/axis`", "Say ok and I push.", "Neither of these blocks step 8."):
            with self.subTest(entry=entry):
                self.assertJudged(f"Waiting on you:\n- {entry}")

    def test_a_step_that_mentions_an_approval_word_still_belongs_on_the_tray(self):
        for entry in ("Paste the output here so I can go on.",
                      "After #12 merges, post the note from its body.",
                      "Before the deploy, create the `release` environment.",
                      "Say **ready** when you are at the browser.",
                      "Say in this window which month the form shows; it may be May.",
                      "Tell me whether the page looks OK on the phone.",
                      "Tell me whether the page looks OK to you.",
                      "Run setup.sh and say ok when it finishes.",
                      "Tell me which port can I use.",
                      "Try it and tell me if it attaches. If it does, do you want the one-key version?",
                      "Run the installer and say yes to its first prompt.",
                      "Open the page and tell me yes or no: does the chart show?"):
            with self.subTest(entry=entry):
                self.assertJudged(f"Waiting on you:\n- {entry}", unfiled=[entry])



class StopHook(test_store.Store):
    """Whether a reply goes back, as the hook asks it."""

    def setUp(self):
        super().setUp()
        self.op("turn", session="77.5-ab")  # this session has the Tray
        found = mock.patch.object(traystore, "locate", lambda root: self.at())
        found.start()
        self.addCleanup(found.stop)

    def check(self, reply, pid="77", **payload):
        got = trayhooks.answer({"hook_event_name": "Stop", "last_assistant_message": reply,
                                "stop_hook_active": False, **payload},
                               {"CLAUDE_PID": pid, "CLAUDE_PROJECT_DIR": "/lane"})
        if got is None:
            return None
        self.assertEqual(got.pop("decision"), "block")
        return got.pop("reason")

    def test_what_goes_back_says_to_drop_before_it_says_to_file(self):
        back = self.check("Waiting on you:\n- run 012.sql\n- your yes to push x")
        self.assertIn('scroll away: "run 012.sql". First drop each', back)
        self.assertLess(back.index("drop each"), back.index("Put what is left on the Tray"))
        for text in ("a different lane or tab asks it there", "your reply asks it already",
                     "a question you haven't asked yet goes in the question dialog",
                     "a request to push, merge, deploy, delete or spend stays in the chat",
                     "ids only: Waiting on you: T7, T9.", "asks for an approval, end with that list again"):
            self.assertIn(text, back)

    def test_a_ticked_item_and_a_closed_one(self):
        ticked, shut = self.file(waits=True), self.file()
        self.him("tick", ticked)
        self.op("confirm", session="77.5-ab", seqs=self.pending(session="77.5-ab")["seqs"])
        self.op("withdraw", session="77.5-ab", id=shut, rev=1, reason="done")
        back = self.check(f"Waiting on you: T{ticked}, T{shut}")
        self.assertIn(f"already ticked or answered T{ticked}, so", back)
        self.assertIn(f"don't wait there: T{shut}.", back)

    def file(self, *args, **fields):
        return self.op("add", session="77.5-ab", kind="step", title="Run it", **fields)["id"]

    def test_a_reply_that_goes_on_after_one_marks_items_and_is_left_alone(self):
        item = self.file()
        self.assertIsNone(self.check(f"Waiting on you:\n- T{item}\n- run 012.sql", stop_hook_active=True))
        self.assertEqual(self.d.execute("select need from follow").fetchone()[0], 1)

    def test_only_the_session_that_has_the_tray_is_judged(self):
        text = "Waiting on you: run 012.sql"
        self.assertIsNotNone(self.check(text))
        for who in ({"pid": "7"}, {"pid": "770"}, {"pid": None}, {"pid": ""}, {"agent_id": "a1"}):
            with self.subTest(who=who):
                self.assertIsNone(self.check(text, **who))
        with mock.patch.object(traystore, "locate", lambda root: "the Tray is off in this repo"):
            self.assertIsNone(self.check(text))
        self.d.execute("delete from reader")
        self.assertIsNone(self.check(text))

    def test_no_list_does_not_open_the_store(self):
        for text in ("All done.", "", "> Waiting on you: T1", "Waiting on you: nothing", None):
            with self.subTest(text=text), mock.patch.object(traystore, "connect") as connect:
                self.assertIsNone(self.check(text))
                connect.assert_not_called()

    def run_hook(self, payload, attended="1", **env):
        """The hook as Claude Code runs it, in a folder with no Tray."""
        return subprocess.run([os.path.join(test_store.SCRIPTS, "tray-hook")], input=payload, text=True, timeout=30,
                              capture_output=True, cwd=self.tmp, env={
            "PATH": os.environ["PATH"], "HOME": self.tmp, "XDG_STATE_HOME": self.tmp, "CLAUDE_PID": "77",
            "CLAUDE_PROJECT_DIR": self.tmp, "CLAUDE_CODE_SESSION_ATTENDED": attended, **env})

    def test_the_hook_never_fails_a_reply(self):
        errors = os.path.join(self.tmp, "dotclaude/tray/hook.err")
        wait = json.dumps({"hook_event_name": "Stop", "last_assistant_message": "Waiting on you: run it"})
        for payload, attended in ((wait, "1"), ("waiting on {", "0"), ("not json", "1"), ("", "1")):
            with self.subTest(payload=payload):
                run = self.run_hook(payload, attended)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
                self.assertFalse(os.path.exists(errors) and os.path.getsize(errors))
        run = self.run_hook("waiting on {")
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
        with open(errors) as f:
            self.assertIn("JSONDecodeError", f.read())


class AfterACompaction(test_store.Store):
    """What the session is told again, since the summary may have dropped it."""

    ME = "77.5-ab"

    def setUp(self):
        super().setUp()
        self.lane = "x"
        for patch in (mock.patch.object(traystore, "locate", lambda root: self.at(self.lane)),
                      mock.patch.dict(os.environ, TMUX="/tmp/t,1,0", TMUX_PANE="%1")):
            patch.start()
            self.addCleanup(patch.stop)
        self.op("turn", session=self.ME)
        self.shows("open")

    def shows(self, what):
        traystore.pane_beat(self.d, f"{test_store.ONE}/{self.lane}", "p", traystore.pane_here(), what)

    def add(self, title, **fields):
        return self.op("add", self.lane, session=self.ME, kind="step", title=title, **fields)["id"]

    def told(self, source="compact", pid="77"):
        got = trayhooks.answer({"hook_event_name": "SessionStart", "source": source},
                               {"CLAUDE_PID": pid, "CLAUDE_PROJECT_DIR": "/lane"})
        if got is None:
            return ""
        self.assertEqual(got["hookSpecificOutput"].pop("hookEventName"), "SessionStart")
        return got["hookSpecificOutput"]["additionalContext"]

    def test_a_tick_it_had_heard_and_not_dealt_with_is_told_again(self):
        item = self.add("Run it")
        self.him("tick", item)
        self.op("confirm", session=self.ME, seqs=self.pending(session=self.ME)["seqs"])
        self.op("finished", session=self.ME, seqs=[f"{item}/1/2"])
        self.assertIsNone(self.pending(session=self.ME))  # nothing else would tell it
        told = self.told()
        self.assertIn(f'- T{item} (x, step, ticked, rev 2) "Run it"', told)
        self.assertIn("withdraw it with its rev", told)
        self.assertIn("None of it approves a push, merge, deploy, delete or spend", told)

    def test_a_guide_and_its_steps(self):
        got = self.op("add", session=self.ME, kind="guide", title="GUIDE",
                      steps=[{"title": f"s{n}"} for n in range(1, 5)])
        guide, (a, b, c, _) = got["id"], got["steps"]
        self.him("tick", a)
        self.him("problem", c, "old menu")
        self.op("confirm", session=self.ME, seqs=self.pending(session=self.ME)["seqs"])
        told = self.told()
        for line in (f'- T{guide} (x, guide, 1 of 4 done, rev 1) "GUIDE"',
                     f'- T{a} (x, step 1 of T{guide}, ticked, rev 2) "s1"',
                     f'- T{c} (x, step 3 of T{guide}, open, rev 2) "s3", he said ["Hayden says it\'s wrong: '
                     'old menu"], and he waits for your reply'):
            self.assertIn(line + "\n", told)
        self.assertNotIn(f"T{b} ", told)
        self.assertIn("withdraw the guide once", told)
        self.assertNotIn("Once you have dealt with a ticked", told)

    def test_an_answer_and_what_he_said(self):
        item = self.add("Which name?")
        self.him("note", item, "so\u2028on")
        self.him("answer", item, "Teal")
        self.op("confirm", session=self.ME, seqs=self.pending(session=self.ME)["seqs"])
        self.assertIn('(x, step, answered, rev 3) "Which name?", answered "Teal", he said ["Hayden wrote: '
                      'so\\u2028on"]', self.told())

    def test_news_that_waits_still_comes_from_the_plugin(self):
        item = self.add("Run it")
        self.him("tick", item)
        self.assertIn(f"- T{item} (x, step, ticked, more about it follows)", self.told())
        self.assertEqual(self.pending(session=self.ME)["how"], "soon")

    def test_whether_he_can_see_the_tray(self):
        self.assertEqual(self.told(), "")
        self.add("Run it")
        self.assertNotIn("can't see", self.told())
        for shown in ("strip", None):
            with self.subTest(shown=shown):
                if shown:
                    self.shows(shown)
                else:
                    self.d.execute("delete from pane")
                self.assertIn("The user can't see the Tray now", self.told())

    def test_the_lead_hears_of_lanes_with_nobody_there(self):
        self.lane = "main"
        self.op("turn", "main", session=self.ME)
        self.shows("open")
        item = self.file("THEIRS", lane="y")
        self.him("tick", item)
        self.parked.add(f"{test_store.ONE}/y")
        self.clock += traystore.LEASE + 1
        self.assertIn('"THEIRS": Hayden ticked', self.told())

    def hears(self, item, what, text=None):
        self.him(what, item, *([text] if text else []))
        seqs = self.pending(session=self.ME)["seqs"]
        self.op("confirm", session=self.ME, seqs=seqs)
        return seqs

    def test_all_of_it_fits_what_claude_code_shows_of_a_hook(self):
        """Past 10,000 characters Claude gets the first 2,000 and a path. What he did comes first."""
        for n in range(150):
            self.add(f"{n} x" + "\U0001f600" * 100)
        long, ticked = self.add("LONG"), self.add("TICKED")
        self.hears(long, "note", "n" * 1900)
        self.hears(long, "answer", "\u2028" * 1900)
        self.hears(ticked, "tick")
        told = self.told()
        self.assertLess(len(told.encode("utf-16-le")) // 2, trayhooks.TEXT_MAX + 1)
        self.assertLess(told.index('"LONG", more than fits here: call tray with action show'), told.index('"0 x'))
        self.assertLess(told.index('"TICKED"'), told.index('"0 x'))
        self.assertRegex(told, r"- and [0-9]+ more: call tray with action list")

    def test_the_lanes_with_nobody_there_fit_too(self):
        self.lane = "main"
        self.op("turn", "main", session=self.ME)
        self.shows("open")
        for n in range(8):
            self.him("note", self.file(f"THEIRS {n}", lane="y"), "n" * 1900)
        off = [self.file("OFF", lane="y") for _ in range(12)]
        for item in off:
            self.him("remove", item)
        self.parked.add(f"{test_store.ONE}/y")
        self.clock += traystore.LEASE + 1
        told = self.told()
        self.assertLess(len(told), trayhooks.TEXT_MAX + 1)
        self.assertIn("Nobody is in these lanes", told)
        self.assertIn("- and more like these: call tray with action list", told)
        listed = self.op("list", "main", session=self.ME)["items"]
        self.assertLessEqual(set(off), {i["id"] for i in listed if i.get("reason")})

    def test_one_he_took_off_is_told_until_a_turn_has_ended_on_it(self):
        item = self.add("Run it")
        seqs = self.hears(item, "remove")
        self.assertIn(f'- T{item} (x, step, taken off the Tray by the user) "Run it"', self.told())
        listed = lambda lane: [(i["id"], i["state"]) for i in self.op("list", lane)["items"]]
        self.assertEqual((listed("x"), listed("main"), listed("y")), ([(item, "closed")], [(item, "closed")], []))
        self.op("finished", session=self.ME, seqs=seqs)
        self.assertEqual((self.told(), listed("x")), ("", []))

    def test_a_store_that_is_locked_is_said(self):
        self.add("Run it")
        with mock.patch.object(traystore, "connect", side_effect=sqlite3.OperationalError("locked")):
            self.assertIn("call tray with action list", self.told())
            self.assertEqual(self.told(source="startup"), "")

    def test_only_this_session_and_only_after_a_compaction(self):
        self.add("Run it")
        self.assertTrue(self.told())
        for who in ({"source": "startup"}, {"source": "clear"}, {"pid": "78"}):
            with self.subTest(who=who):
                self.assertEqual(self.told(**who), "")


class OutOfReach(unittest.TestCase):
    """On a machine with managed settings Claude Code skips what a personal plugin hangs on these events
    (code.claude.com/docs/en/plugins/mods/admin.md, 2026-12-26), without a word but in its debug log."""

    EVENTS = {"prompt.compose", "prompt.section", "prompt.context", "prompt.attachment", "skill.prompt",
              "attribution.text", "telemetry.log", "session.compact", "session.append", "settings.read"}

    def test_no_handler_is_on_an_event_that_is_skipped(self):
        files = sorted(Path(test_store.REPO, "skills").glob("*/hooks/*.ts"))
        found = {}
        for path in files:
            for event in re.findall(r"""\bon\(\s*["'`]([^"'`]+)["'`]""", path.read_text()):
                found.setdefault(event, set()).add(path.parts[-3])
        self.assertLessEqual({"autopass", "tray"}, set().union(*found.values()))
        self.assertEqual({e: s for e, s in found.items()
                          if e in self.EVENTS or e == "*" or e.startswith("classic.")}, {})

    def test_what_replaces_them_is_a_command_hook(self):
        hooks = json.loads(Path(test_store.REPO, "skills/tray/hooks/hooks.json").read_text())["hooks"]
        self.assertEqual({event: [group.get("matcher") for group in groups]
                          for event, groups in hooks.items()},
                         {"Stop": [None], "SessionStart": ["compact"]})
        for groups in hooks.values():
            for hook in groups[0]["hooks"]:
                path = hook["command"].strip('"').replace("${CLAUDE_PLUGIN_ROOT}",
                                                           f"{test_store.REPO}/skills/tray")
                self.assertTrue(os.access(path, os.X_OK), path)


if __name__ == "__main__":
    unittest.main()
