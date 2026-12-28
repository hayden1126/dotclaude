"""The Tray's big window (skills/tray/scripts/traywindow.py, traypopup.py): what its keys and clicks do, on
a store of its own, and its life in a tmux server of the test's own. There a second tmux server is the
terminal he sits at, since only a terminal shows what a popup draws. That part needs the Bash sandbox
off, and skips without."""
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pane  # noqa: E402  (by module, or its tests would be collected here too)
import trayback  # noqa: E402  (on sys.path through test_pane)
import traylife  # noqa: E402
import traypane  # noqa: E402
import traypopup  # noqa: E402
import traystore  # noqa: E402
import traywindow  # noqa: E402
from trayterm import Key, Mouse, Text, width  # noqa: E402

KEY = test_pane.KEY
CONF = Path(__file__).resolve().parents[2] / "tmux/claude.conf"
STEPS = [
    {"title": "Open the account", "body": {"parts": ["Owned by the shop", "Starter plan"]}},
    {"title": "Add the domain", "body": {"text": "Domains, Add.", "see": "it in the list."}},
    {"title": "Point the domain at it", "body": {"stop": "a record is there already.", "needs": [2]}},
    {"title": "Give me the ID", "body": {"ask": "Paste the ID", "fills": "<domain>", "needs": [2]}},
    {"title": "Save the key", "body": {"copy": "read -rs K"}},
    {"title": "Turn on the reports", "body": {"copy": ["hook --dry-run <domain>", "hook <domain>"], "needs": [4, 5]}},
    *({"title": f"Step number {n}", "body": {"text": f"Do {n}."}} for n in range(7, 12)),
    {"title": "Turn it on", "body": {"copy": "flag on", "needs": [6]}},
]


def plain(row: str) -> str:
    return re.sub(r"\x1b\[[0-9;:]*m", "", row)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class OnAStore(unittest.TestCase):
    """The window's program with no tmux: events in, what is on the screen and in the store out."""

    is_whole, columns, lines = False, 150, 44

    def setUp(self):
        self.d = traystore.connect(":memory:")
        self.addCleanup(self.d.close)
        self.at = traystore.At(f"{KEY}/lane-a", "/none", "/none/.git")
        got = self.op("add", kind="guide", title="Set up the mail", body={"then": "watch it."}, steps=STEPS)
        self.guide, self.steps = got["id"], got["steps"]
        self.loose = self.op("add", kind="step", title="Look at the page", body={"copy": "http://x"})["id"]
        self.clock = Clock()
        self.start()

    def start(self):
        view = traywindow.WindowView(traylife.Settings(), self.is_whole, None if self.is_whole else self.guide)
        view.clock = self.clock
        self.program = traylife.Program(self.d, self.at, "%2", mock.Mock(), view)
        self.program.do_shut = self.shut
        self.view, self.closed = view, None
        self.look()

    def shut(self, by):
        self.closed = by

    def op(self, action, **fields):
        got = traystore.op(self.d, self.at, "s", {"action": action, **fields})
        return got

    def rev(self, item):
        return self.d.execute("select rev from item where id=?", (item,)).fetchone()[0]

    def item(self, item):
        return dict(self.d.execute("select * from item where id=?", (item,)).fetchone())

    def look(self):
        self.program.stamp = None
        self.program.read_store(True)
        picture = trayback.Picture(self.columns, self.lines, [], [])
        self.rows = [plain(row) for row in self.view.draw(self.program.board, picture, self.columns, self.lines)]
        self.assertEqual(len(self.rows), self.lines)
        self.text = "\n".join(row.rstrip() for row in self.rows)

    def does(self, *events):
        """Each after a moment, so that none counts as doubled or as a word."""
        for event in events:
            self.clock.now += 1
            event = Text(event) if isinstance(event, str) and len(event) == 1 else event
            self.program.on(Key(event) if isinstance(event, str) else event)
            self.look()

    def place(self, text):
        return next((row.index(text), y) for y, row in enumerate(self.rows) if text in row)

    def asked(self):
        """What he said of any step."""
        return [tuple(r) for r in self.d.execute("select item, what, data from event where actor='Hayden' and what!='tick'")]

    def click(self, text, nth=0):
        found = [(row.index(text) + 1, y) for y, row in enumerate(self.rows) if text in row]
        self.assertGreater(len(found), nth, f"no {text!r}:\n{self.text}")
        self.does(Mouse("press", *found[nth]))

    def shown(self):
        return self.view.step_of(self.view.shown_guide())["id"]

    def states(self):
        return "".join({"open": ".", "ticked": "x", "answered": "v"}[self.item(s)["state"]] for s in self.steps)


class TheGuide(OnAStore):
    def test_the_whole_guide_by_keys(self):
        """Read, ticked, marked wrong, undone and finished."""
        self.assertIn("lane-a: Set up the mail", self.text)
        self.does("d", " ")
        self.assertEqual((self.states()[:3], self.shown()), ("xx.", self.steps[2]))
        self.does("l", Text("no such menu", True), "enter")
        self.assertIn("lane-a's turn", self.text)
        self.does("d")
        self.assertIn("being checked", self.text)
        self.assertEqual(self.states()[:3], "xx.")
        self.op("reply", id=self.steps[2], rev=self.rev(self.steps[2]), text="It is under DNS.")
        self.look()
        self.assertIn("It is under DNS.", self.text)
        self.does("d", "d", Text("dom_7f2c", True), "enter")  # it asks for a value, so `d` opens the field
        self.assertEqual(self.item(self.steps[3])["answer"], "dom_7f2c")
        self.does("d")
        self.assertIn("hook --dry-run dom_7f2c", self.text)
        self.does("u")
        self.assertEqual((self.states(), self.shown()), ("xxxv........", self.steps[4]))
        self.does("d", *"ddddddd")
        self.assertEqual(self.states(), "xxxvxxxxxxxx")
        self.assertIn("12 of 12 done", self.text)

    def test_up_and_down_go_through_the_steps_and_a_look_ticks_nothing(self):
        self.does("down", "down")
        self.assertEqual(self.shown(), self.steps[2])
        self.does(*["down"] * 20)
        self.assertEqual(self.shown(), self.steps[-1])
        self.does(*["up"] * 20)
        self.assertEqual((self.shown(), self.states()), (self.steps[0], "." * 12))

    def test_tab_goes_to_the_parts_and_space_ticks_the_one_he_is_on(self):
        self.does("tab", " ", "tab", " ")
        parts = lambda: {r[0] for r in self.d.execute("select text from part where item=?", (self.steps[0],))}
        self.assertEqual(parts(), {"Owned by the shop", "Starter plan"})
        self.does(" ")
        self.assertEqual((parts(), self.states()[0]), ({"Owned by the shop"}, "."))
        self.click("Starter plan")
        self.assertEqual(len(parts()), 2)

    def test_a_question_and_what_he_saw_go_with_their_step(self):
        self.does("a", Text("Which plan?", True), "enter")
        self.assertRegex(self.text, r"You +Which plan\?")
        self.does("p", "enter")  # that alone says enough
        self.assertRegex(self.text, r"You +It didn't work\.")
        self.assertEqual([tuple(r) for r in self.d.execute("select what,data from event where actor='Hayden'")],
                         [("question", "Which plan?"), ("failed", "")])

    def test_what_he_typed_and_what_it_is_for_outlive_the_window(self):
        self.does("a", Text("Which", True))
        self.start()
        self.assertIn("Your question goes with this step", self.text)
        self.click("Which")
        self.does(Text(" plan?", True), "enter")
        self.assertEqual(self.d.execute("select data from event where what='question'").fetchone()[0], "Which plan?")

    def test_enter_on_words_begun_with_a_click_goes_back_to_claude(self):
        pane, draw = self.pane(); self.program.view = pane
        left = []; self.program.do_leave = lambda: left.append(1)
        draw()
        x, y = next((a, y) for y, r in enumerate(pane.hits) for a, _, t in r if t == ("say", "question", self.steps[0]))
        for e in (Mouse("press", x, y), Text("why", True), Key("enter"), Text("d")):
            self.clock.now += 1; self.program.on(e); draw()
        self.assertEqual((left, self.states()[0]), ([1], "."))

    def test_a_double_click_loses_no_words_while_a_locked_store_takes_its_time(self):
        now = [100.0]
        def locked(*_):
            now[0] += traystore.BUSY
            raise traystore.sqlite3.OperationalError("locked")
        self.does("a")
        self.program.warned = self.program.closed_by = None
        with mock.patch.object(traystore, "keep_draft", locked), \
                mock.patch.object(traypopup.time, "monotonic", lambda: now[0]):
            self.program.on(Text("why", True))
            for _ in range(3):
                traypopup.Window.do_shut(self.program, "ctrl-c")
        self.assertIsNone(self.program.closed_by)

    def test_what_waits_beside_his_words_outlives_the_question(self):
        self.op("edit", id=self.steps[5], rev=1, body={}); self.look()
        self.does(*["down"] * 3, "a", Text("Which ", True), "esc", "d", Text("dom", True))
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click"})
        self.does("x")
        self.assertIn("Which", self.text)

    def test_words_the_store_missed_outlive_the_question(self):
        self.op("edit", id=self.steps[5], rev=1, body={}); self.look()
        self.does(*["down"] * 3, "d")
        with mock.patch.object(traystore, "keep_draft", side_effect=traystore.sqlite3.OperationalError("locked")):
            self.program.on(Text("dom_1", True))
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click"})
        self.program.stamp = None; self.program.read_store(False)
        self.view.draw(self.program.board, trayback.Picture(150, 44, [], []), 150, 44)
        self.look()
        self.assertIn("dom_1", self.text)

    def test_a_key_that_the_store_missed_is_refused_before_it_closes(self):
        self.does(*["down"] * 3, "d")
        with mock.patch.object(traystore, "keep_draft", side_effect=traystore.sqlite3.OperationalError("locked")):
            for part in "sk-" + "ant-", "a1" * 20:  # as when he types it by hand
                self.program.on(Text(part, True))
        self.program.warned = self.program.closed_by = None
        traypopup.Window.do_shut(self.program, "esc")
        self.assertIn("never go on the Tray", self.view.message)
        self.assertIsNone(self.program.closed_by)
        traypopup.Window.do_shut(self.program, "esc")
        self.assertEqual(self.program.closed_by, "esc")

    def test_a_store_that_was_never_read_is_said(self):
        p = self.program
        p.board, p.resumes, p.picture, p.warned = None, (0,), None, None
        p.view.trouble = "The Tray's store doesn't answer (it is damaged)"
        p.screen.size.return_value = (150, 44)
        traypopup.Window.draw(p)
        rows = p.screen.draw.call_args[0][0]
        self.assertEqual(len(rows), 44)
        self.assertIn("it is damaged", "".join(map(plain, rows)))
        self.assertEqual(self.view.guide, self.guide)  # there once it can be read

    def test_x_removes_a_guide_whose_step_is_below_the_edge(self):
        for n in range(8):
            self.op("add", kind="step", title=f"Loose {n}", waits=True)
        pane = traywindow.View(traylife.Settings())
        pane.clock = self.clock
        draw = lambda: pane.rows(traystore.board(self.d, self.at), 52, 20)
        draw()
        for _ in range(9):
            self.clock.now += 1
            pane.on(Key("down"))
            draw()
        self.assertEqual(pane.selected, ("open", self.guide))
        self.assertIn("x remove", "".join(map(plain, draw())))
        self.clock.now += 1
        self.assertEqual(pane.on(Text("x")), [("item", "remove", self.guide, 1)])

    def test_a_key_the_store_missed_is_not_kept_once_the_question_goes(self):
        self.op("edit", id=self.steps[5], rev=1, body={})
        self.look()
        self.does(*["down"] * 3, "d")
        with mock.patch.object(traystore, "keep_draft", side_effect=traystore.sqlite3.OperationalError("locked")):
            for part in "sk-" + "ant-", "a1" * 20:  # as when he types it by hand
                self.program.on(Text(part, True))
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click"})
        self.program.stamp = None
        self.program.read_store(False)
        self.view.draw(self.program.board, trayback.Picture(150, 44, [], []), 150, 44)
        self.look()
        self.assertNotIn("a1a1", "\n".join(self.d.iterdump()) + self.text)
        self.assertIn("never go on the Tray", self.text)

    def locked(self, *names):
        return mock.patch.multiple(traystore, **{name: mock.Mock(
            side_effect=traystore.sqlite3.OperationalError("locked")) for name in names or ("keep_draft",)})

    def test_a_lock_that_has_ended_is_not_on_the_screen(self):
        with self.locked("opened"):
            self.does("down")
        self.look()
        self.assertEqual(self.view.trouble, "")

    def test_words_the_store_missed_outlive_their_guide(self):
        p = self.program
        self.does("a")
        with self.locked():
            p.on(Text("why", True))
            p.on(Key("esc"))
        self.op("withdraw", id=self.guide, rev=1, reason="done")
        p.stamp = None
        p.read_store(False)
        self.view.draw(p.board, trayback.Picture(150, 44, [], []), 150, 44)
        self.look()
        self.assertEqual([r[0] for r in self.d.execute("select text from aside")], ["why"])

    def test_a_text_he_has_sent_is_not_missed_any_more(self):
        p, step = self.program, self.steps[3]
        self.does(*["down"] * 3, "d")
        with self.locked():
            p.on(Text("dom_1", True))
        self.clock.now += 1
        p.on(Key("enter"))
        self.op("edit", id=step, rev=self.rev(step), title="Give me the new ID")
        self.look()
        self.assertEqual([r[0] for r in self.d.execute("select text from draft")], ["dom_1"])

    def test_words_on_a_step_that_was_answered_elsewhere_show(self):
        step = self.steps[3]
        self.does(*["down"] * 3, "d", Text("dom", True))
        traystore.hayden(self.d, KEY, {"do": "value", "id": step, "rev": self.rev(step), "text": "dom_7"})
        self.look()
        self.does(Text("later", True))
        self.assertIn("it was answered while you wrote", self.text)
        self.does("esc")
        self.assertRegex(self.text, "not sent: later .* clear ")
        self.assertIn("dom_7", self.text)

    def test_a_pasted_key_takes_nothing_with_it(self):
        self.does(*["down"] * 3, "d", Text("the log: ", True), Text("sk-" + "ant-" + "a1" * 20, True))
        self.assertIn("never go on the Tray", self.text)
        self.assertEqual([r[0] for r in self.d.execute("select text from draft")], ["the log: "])
        self.assertIn("the log:", self.text)

    def test_an_answer_shows_after_a_long_log(self):
        self.does("p", Text("\n".join(f"line {n}" for n in range(200)), True), "enter")
        self.op("reply", id=self.steps[0], rev=self.rev(self.steps[0]), text="Run it as root.")
        self.look()
        self.assertIn("Run it as root.", self.text)
        self.assertRegex(self.text, r"You +line 0")
        self.assertRegex(self.text, r"\d+ more rows")

    def test_down_gets_past_a_value_that_is_not_sent(self):
        step = self.steps[0]
        self.op("edit", id=step, rev=1, body={"copy": "ls"})
        traystore.keep_draft(self.d, step, "dom_1")
        pane, draw = self.pane()
        draw()
        seen = []
        for _ in range(12):
            self.clock.now += 1
            pane.on(Key("down"))
            draw()
            seen.append(pane.selected)
        self.assertIn(("open", self.loose), seen)

    def test_enter_copies_no_command_that_has_just_changed(self):
        copied = []
        self.program.do_text = lambda text, target: copied.append(text)
        self.does(*["down"] * 4, "tab")
        self.assertEqual(self.view.selected, ("copy", self.steps[4], 0))
        self.op("edit", id=self.steps[4], rev=1, body={"copy": "other"})
        self.look()
        self.clock.now += .1
        self.program.on(Key("enter"))
        self.assertEqual(copied, [])
        self.clock.now += 1
        self.look()
        self.program.on(Key("enter"))
        self.assertEqual(copied, ["other"])

    def test_a_lane_that_closes_while_the_lead_writes_on_its_step(self):
        lead = self.at._replace(scope=f"{KEY}/main")
        pane = traywindow.View(traylife.Settings())
        pane.clock = self.clock
        draw = lambda: pane.rows(traystore.board(self.d, lead), 52, 60)
        draw()
        for target in ("lane", "lane-a"), ("open", self.guide), ("say", "question", self.steps[0]):
            pane.act(target)
            draw()
        self.assertEqual(pane.field, self.steps[0])
        traystore.give_to_lead(self.d, KEY, "lane-a")
        draw()
        self.assertEqual(pane.field, self.steps[0])

    def test_a_key_never_reaches_the_store(self):
        self.does(*["down"] * 3)
        for step in self.steps[1:2]:
            traystore.hayden(self.d, KEY, {"do": "tick", "id": step, "rev": 1, "text": None})
        self.does("d", Text("sk-" + "ant-" + "a1" * 20, True))
        self.assertIn("never go on the Tray", self.text)
        self.assertNotIn("a1a1", self.text)
        for table in ("event", "draft", "item"):
            self.assertNotIn("a1a1", str([tuple(r) for r in self.d.execute(f"select * from {table}")]))

    def test_it_is_fine_after_all(self):
        self.does("l", "enter")
        self.assertIn("lane-a's turn", self.text)
        self.click("take it back")
        self.assertIn("Your turn", self.text)
        self.does("l", "enter", "l")
        self.assertIn("Your turn", self.text)

    def test_copying_fills_in_what_he_gave(self):
        copied = []
        self.program.do_text = lambda text, target: copied.append((text, target))
        self.does(*["down"] * 5)
        self.does("c")
        self.assertIn("needs step 4", self.text)
        self.assertEqual(copied, [])
        for do, step, text in (("tick", 1, None), ("value", 3, "dom_7f")):
            traystore.hayden(self.d, KEY, {"do": do, "id": self.steps[step], "rev": 1, "text": text})
        self.look()
        self.does("c", "tab", "tab", "enter")
        self.assertEqual(copied, [("hook --dry-run dom_7f", ("copy", self.steps[5], 0)),
                                  ("hook dom_7f", ("copy", self.steps[5], 1))])
        traystore.hayden(self.d, KEY, {"do": "untick", "id": self.steps[3], "rev": 2, "text": None})
        for bad in ("a b", "$(x)", "`x`", "a;b", "-rf", "a\nb", "a'b", 'a"b', "a|b", "a&b", "a>b", "a*"):
            traystore.hayden(self.d, KEY, {"do": "value", "id": self.steps[3], "text": bad,
                                           "rev": self.rev(self.steps[3])})
            self.look()
            self.does("c")
            self.assertIn("isn't safe", self.text)
        self.assertEqual(len(copied), 2)

    def test_what_closes_it(self):
        for event, by in ((Key("esc"), "esc"), (Key("ctrl-c"), "ctrl-c"), (Key("ctrl-f"), "ctrl-f"),
                          (Mouse("press", 0, 20), "click"), (Mouse("press", 149, 20), "click")):
            with self.subTest(by):
                self.start()
                self.does(event)
                self.assertEqual(self.closed, by)
        self.start()
        self.click(" close ")
        self.assertEqual(self.closed, "click")
        self.start()
        self.does("a", Text("why", True), "esc")
        self.assertIsNone(self.closed)  # it ended the writing
        self.does(Key("ctrl-d"))
        self.assertIsNone(self.closed)

    def type(self, text):
        for char in text:
            self.clock.now += 0.05
            self.program.on(Text(char))
            self.look()

    def test_words_typed_as_it_opens_tick_nothing(self):
        self.type("did it paused?")
        self.assertEqual(self.states(), "." * 12)

    def test_a_word_that_starts_with_no_key_of_the_window_does_nothing(self):
        for word in ("what", "make a plan", "have", "xargs", "try a d"):
            with self.subTest(word=word):
                self.does("esc" if self.view.field else "up")
                self.clock.now += 1
                self.type(word)
                self.assertIsNone(self.view.field)
                self.assertEqual(self.states(), "." * 12)
        self.does("up", "d")  # an arrow ends the talking
        self.assertEqual(self.states(), "x" + "." * 11)

    def test_letters_that_come_together_are_a_word(self):
        """As from a phone, or while the Tray was busy."""
        for word in ("hall", "cd ", "lamp", "dump", "pull", "dd", "  "):
            with self.subTest(word=word):
                self.does("up", Text(word))
                self.assertEqual(self.states(), "." * 12)
                self.assertIsNone(self.view.field)
        self.does("up", Text("why not"))
        self.clock.now += 0.5
        self.program.on(Text("d"))
        self.look()
        self.assertEqual(self.states(), "." * 12)

    def test_he_goes_on_writing_in_a_window_that_opened_again(self):
        """In the same field, at the same place, also with nothing typed yet."""
        def again():
            was = self.view.field, self.view.doing, self.view.at, self.view.rev
            self.start()
            self.view.resume(*was)
            self.look()
        self.does("a", Text("wy ", True), "left", "left")
        again()
        self.does("h", "end", "d", "enter")
        self.assertEqual(self.states(), "." * 12)
        self.assertEqual(self.d.execute("select data from event where what='question'").fetchone()[0], "why d")
        self.does("l")
        again()
        self.does("d", "enter")
        self.assertEqual(self.d.execute("select data from event where what='problem'").fetchone()[0], "d")
        self.op("withdraw", id=self.steps[1], rev=1, reason="replaced")
        self.view.resume(self.steps[1], "", 0, 1)  # gone meanwhile: what he goes on with is no key
        self.look()
        self.does("d")
        self.assertEqual({self.item(step)["state"] for step in self.steps[2:]}, {"open"})

    def test_words_for_one_thing_are_not_sent_as_another(self):
        said = lambda what: [row[0] for row in self.d.execute("select data from event where what=?", (what,))]
        self.does(*["down"] * 3, "a", Text("Which ", True), "esc", "d", Text("sk-" + "ant-" + "a1" * 20, True))
        self.assertNotIn("a1a1", "\n".join(self.d.iterdump()))
        self.does(Text("dom_7f2c", True), "enter")
        self.assertEqual((said("question"), said("value")), ([], ["dom_7f2c"]))
        self.does("up", "down")
        self.does("u")
        self.does("l", "enter")
        self.assertEqual(said("problem"), [""])
        self.assertIn("Which", self.text)  # the question he began is still there, and so is his value
        self.assertIn("dom_7f2c", self.text)

    def test_a_key_is_never_for_a_step_that_has_just_come_in_anothers_place(self):
        self.clock.now += 1
        self.look()
        self.op("withdraw", id=self.steps[0], rev=1, reason="replaced")
        self.look()
        self.clock.now += 0.1
        self.program.on(Text("d"))
        self.assertEqual(self.item(self.steps[1])["state"], "open")
        self.does("d")
        self.assertEqual(self.item(self.steps[1])["state"], "ticked")

    def replaced(self, view=None):
        """A session puts a different step in the place of the one he is at."""
        if view:
            view.clock, self.program.view = self.clock, view

        def show():
            self.program.stamp = None
            self.program.read_store(True)
            view.rows(self.program.board, 60, 44) if view else self.look()
        show()
        self.clock.now += 1
        if view:
            view.on(Key("down"))
        show()
        self.clock.now += 1
        show()
        self.op("withdraw", id=self.steps[0], rev=1, reason="replaced")
        show()
        return show

    def test_nor_are_the_letters_after_it(self):
        """In the window and in the pane."""
        for words in ("add ", "dddddddd", " d", "d ", "look", "p d"):
            for is_pane in (False, True):
                with self.subTest(words=words, is_pane=is_pane):
                    self.setUp()
                    show = self.replaced(traywindow.View(traylife.Settings()) if is_pane else None)
                    for char in words:
                        self.clock.now += 0.11
                        self.program.on(Text(char))
                        show()
                    self.assertEqual((self.item(self.steps[1])["state"], self.program.view.field), ("open", None))

    def test_u_takes_back_nothing_outside_the_guide(self):
        traystore.hayden(self.d, KEY, {"do": "tick", "id": self.loose, "rev": 1, "text": None})
        self.look()
        self.does("u")
        self.assertEqual(self.item(self.loose)["state"], "ticked")
        self.assertIn("nothing to take back", self.text)

    def test_he_goes_on_writing_when_the_session_answers_a_different_step(self):
        self.does("d", "d", "l", "enter", "down", "a", Text("why ", True))
        self.op("reply", id=self.steps[2], rev=self.rev(self.steps[2]), text="It is under DNS.")
        self.look()
        self.assertEqual((self.shown(), self.view.field, self.view.cut), (self.steps[3], self.steps[3], None))
        self.does(Text("now", True), "enter")
        self.assertEqual(self.d.execute("select data from event where what='question'").fetchone()[0], "why now")

    def test_he_stays_at_a_step_he_began_to_write_on(self):
        self.does("d", "d", "l", "enter", "down", "a", "esc")
        self.op("reply", id=self.steps[2], rev=self.rev(self.steps[2]), text="It is under DNS.")
        self.look()
        self.assertEqual(self.shown(), self.steps[3])

    def test_the_last_row_says_that_his_words_go_nowhere(self):
        self.does("a", Text("why", True))
        self.op("withdraw", id=self.steps[0], rev=1, reason="replaced")
        self.look()
        self.assertIsNotNone(self.view.cut)
        self.assertIn("your words are kept", self.text)
        self.assertNotIn("d done", self.text)

    def test_an_empty_command_from_an_older_store_is_no_command(self):
        for copy, there in (("", 0), ([""], 0), (["", "ls"], 1)):
            with self.subTest(copy=copy):
                self.d.execute("update item set body=? where id=?", (json.dumps({"copy": copy}), self.steps[0]))
                copied = []
                self.program.do_text = lambda text, target: copied.append(text)
                self.look()
                found = {hit[2] for row in self.view.hits for hit in row if hit[2] and hit[2][0] == "copy"}
                self.assertEqual((len(found), "c copy" in self.text), (there, bool(there)))
                self.does("c")
                self.assertEqual(copied, ["ls"] * there)

    def test_a_double_click_on_a_part_ticks_it_once(self):
        ticked = lambda: self.d.execute("select count(*) from part").fetchone()[0]
        for event in (Mouse, Key):
            with self.subTest(event=event):
                y = next(n for n, row in enumerate(self.rows) if "Starter plan" in row)
                self.view.selected = "part", self.steps[0], "Starter plan"
                was = ticked()
                self.clock.now += 1
                for _ in range(4):
                    self.program.on(Mouse("press", self.rows[y].index("Starter plan") + 1, y) if event is Mouse
                                    else Key("enter"))
                    self.look()
                    self.clock.now += 0.3
                self.assertEqual(ticked(), 1 - was)

    def test_no_key_reaches_a_step_that_does_not_show(self):
        self.columns = 19
        self.look()
        self.does("d", " ", "a", "p", "l")
        self.assertEqual((self.states(), self.view.field), ("." * 12, None))
        self.columns = 150
        self.look()
        self.does("up", "d")
        self.assertEqual(self.states()[0], "x")

    def test_a_file_keeps_its_label_when_the_store_is_read_again(self):
        self.op("edit", id=self.steps[0], rev=1, body={"file": "/a/b"})
        self.look()
        for _ in range(2):
            self.assertEqual([i["id"] for i in self.view.open_files(self.program.board)], [self.steps[0]])
            self.program.read_store(True)

    def test_space_is_for_a_part_and_never_for_the_step_that_has_them(self):
        for lost in (Mouse("move", 75, 20), Key("page down")):
            with self.subTest(lost=lost):
                self.does("tab", lost)
                self.view.selected = None
                self.does(" ")
                self.assertEqual(self.states(), "." * 12)

    def test_space_with_something_else_of_the_step_selected(self):
        self.op("edit", id=self.steps[0], rev=1, body={"parts": ["one"], "copy": "ls"})
        self.look()
        self.does("a", "esc", " ", "tab", "tab", " ")
        self.assertEqual(self.states(), "." * 12)
        self.clock.now += 1
        self.type(" did it")  # a Space that ticks nothing is still the start of words
        self.assertEqual(self.states(), "." * 12)

    def pane(self):
        """The Tray beside the window, on the same store, and what draws it."""
        pane = traywindow.View(traylife.Settings())
        pane.clock = self.clock
        return pane, lambda: pane.rows(traystore.board(self.d, self.at), 52, 44)

    def test_enter_on_a_step_keeps_a_row_selected(self):
        traystore.keep_draft(self.d, self.steps[0], "why", "question")
        self.does("d")
        pane, draw = self.pane()
        draw()
        pane.selected = "step", self.steps[0]
        self.assertIn("not sent on step 1", "\n".join(map(plain, draw())))
        self.clock.now += 1
        pane.on(Key("enter"))
        draw()
        self.assertEqual(pane.selected, ("at", self.steps[0]))

    def test_words_on_a_lane_show_on_the_leads_tray(self):
        for item in (self.guide, self.loose):
            self.op("withdraw", id=item, rev=1, reason="done")
        a, b = self.op("add", kind="guide", title="G", steps=[{"title": "A"}, {"title": "B", "body": {"needs": [1]}}])["steps"]
        traystore.keep_draft(self.d, b, "why", "question")
        traystore.hayden(self.d, KEY, {"do": "problem", "id": a, "rev": 1, "text": "x"})
        pane, _ = self.pane()
        board = traystore.board(self.d, self.at._replace(scope=f"{KEY}/main"))
        self.assertRegex("\n".join(map(plain, pane.rows(board, 52, 40))), r"lane-a .* 1 not sent")
        self.assertTrue(pane.has_items(board))

    def test_u_after_the_last_step_that_was_open(self):
        for n in range(1, 12):
            do, text = ("value", "dom") if n == 3 else ("tick", None)
            traystore.hayden(self.d, KEY, {"do": do, "id": self.steps[n], "rev": 1, "text": text})
        self.look()
        self.does("d")
        self.assertIn("All done", self.text)
        self.does("u")
        self.assertEqual(self.states(), ".xxvxxxxxxxx")

    def test_an_answer_leaves_no_row_for_his_next_words(self):
        item = self.op("add", kind="waiting", title="Which?", waits=True)["id"]
        pane, _ = self.pane()
        self.program.view = pane

        def draw():
            self.program.stamp = None
            self.program.read_store(True)
            pane.rows(self.program.board, 52, 44)
        draw()
        pane.selected = "open", item
        draw()
        for event in (Text("a"), Text("Pro", True), Key("enter"), Key("enter"), Text("d")):
            self.clock.now += 1
            self.program.on(event)
            draw()
        self.assertEqual((self.item(item)["answer"], self.states()[0], pane.is_open(("open", self.guide))), ("Pro", ".", True))

    def test_u_after_a_slip_in_the_pane(self):
        self.does("d")
        pane, _ = self.pane()
        self.program.view = pane

        def draw():
            self.program.stamp = None
            self.program.read_store(True)
            pane.rows(self.program.board, 52, 44)
        draw()
        pane.selected = "open", self.loose
        draw()
        for key in "xu":
            self.clock.now += 1
            self.program.on(Text(key))
            draw()
        self.assertEqual((self.states()[0], self.item(self.loose)["state"]), ("x", "open"))

    def test_words_on_a_lanes_note_show_as_it_unfolds(self):
        note = self.op("add", kind="note", title="Good to know")["id"]
        for item in (self.guide, self.loose):
            self.op("withdraw", id=item, rev=1, reason="done")
        traystore.keep_draft(self.d, note, "half a note")
        pane, _ = self.pane()
        draw = lambda: "\n".join(map(plain, pane.rows(traystore.board(self.d, self.at._replace(scope=f"{KEY}/main")), 52, 40)))
        self.assertIn("1 not sent", draw())
        pane.act(("lane", "lane-a"))
        self.assertIn("half a note", draw())

    def test_a_note_on_a_lane_emptied_and_written_anew(self):
        note = self.op("add", kind="note", title="Good to know")["id"]
        for item in (self.guide, self.loose):
            self.op("withdraw", id=item, rev=1, reason="done")
        traystore.keep_draft(self.d, note, "ab")
        pane, _ = self.pane()
        self.program.view, self.program.at = pane, self.at._replace(scope=f"{KEY}/main")

        def draw(view=pane):
            self.program.stamp = None
            self.program.read_store(True)
            return "\n".join(map(plain, view.rows(self.program.board, 52, 40)))
        draw()
        window = traywindow.WindowView(traylife.Settings(), True, None)
        rows = window.draw(self.program.board, trayback.Picture(150, 44, [], []), 150, 44)
        self.assertRegex("\n".join(map(plain, rows)), "ab +not sent")
        for target in (("lane", "lane-a"), ("type", note)):
            pane.act(target)
            draw()
        for event in (Key("backspace"), Key("backspace"), Text("new", True), Key("enter")):
            self.clock.now += 1
            self.program.on(event)
            draw()
        self.assertEqual([said for *_, said in self.asked()], ["new"])

    def test_x_and_h_are_no_keys_of_a_step(self):
        pane, draw = self.pane()
        for step in (0, 3):  # one asks for a value
            pane.steps[self.guide] = self.steps[step]
            for key in "xhmw":
                with self.subTest(step=step, key=key):
                    draw()
                    pane.selected = "at", self.steps[step]
                    draw()
                    self.clock.now += 1
                    self.assertEqual([act for act in pane.on(Text(key)) if act[0] not in ("small", "width")], [])
                    self.assertIsNone(pane.field)

    def test_a_guide_that_gets_its_first_step(self):
        pane, draw = self.pane()
        new = self.op("add", kind="guide", title="Later")["id"]
        draw()
        self.op("add", kind="step", parent=new, title="One")
        pane.open_files(traystore.board(self.d, self.at))
        draw()

    def test_opening_the_window_gives_up_the_row_in_the_pane(self):
        pane, draw = self.pane()
        for event in (Key("ctrl-f"), None):
            draw()
            pane.on(Key("down"))
            draw()
            self.assertIsNotNone(pane.selected)
            pane.on(event) if event else pane.act(("window", self.guide))
            draw()
            self.assertIsNone(pane.selected)

    def test_a_value_he_was_typing_when_none_is_asked_for_any_more(self):
        """It stays where he sees it, for him to copy or clear, and goes out as nothing else."""
        self.does(*["down"] * 3, "d", Text("dom_1", True))
        self.op("edit", id=self.steps[5], rev=1, body={})  # its commands use the value
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click Deploy"})
        self.look()
        self.assertIn("it asks for no value any more. Your words are kept with it, not sent.", self.text)
        self.assertRegex(self.text, r"not sent: dom_1 .* copy .* clear ")
        self.does(Text("2", True), "enter", "enter")  # still a part of his text, until he ends it
        self.assertEqual(self.item(self.steps[3])["state"], "open")
        self.assertEqual(self.d.execute("select count(*) from event where actor='Hayden'").fetchone()[0], 0)
        self.assertRegex(self.text, "not sent: dom_12 ")
        self.does("a", Text("which?", True), "enter")
        self.assertRegex(self.text, "not sent: dom_12 ")
        self.click("clear")
        self.assertNotIn("dom_1", self.text)
        self.assertEqual(self.d.execute("select count(*) from draft").fetchone()[0], 0)

    def test_the_same_as_the_window_opens_again(self):
        self.op("edit", id=self.steps[5], rev=1, body={})
        self.look()
        self.does(*["down"] * 3, "d", Text("dom_1", True))
        p, was = self.program, (self.view.field, self.view.doing, self.view.at, self.view.rev)
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click"})
        p.view = traywindow.WindowView(traylife.Settings(), False, self.guide)
        p.view.clock, p.resumes = self.clock, was
        p.board = p.stamp = p.picture = p.warned = None
        p.screen.size.return_value = (150, 44)
        p.read_store(True)
        traypopup.Window.draw(p)
        p.on(Text("x"))
        self.assertEqual([tuple(r) for r in self.d.execute("select * from draft")], [(self.steps[3], "dom_1x")])

    def test_words_missed_on_one_step_for_two_things(self):
        self.op("edit", id=self.steps[5], rev=1, body={})
        self.look()

        def show():
            self.clock.now += 1
            self.program.stamp = None
            self.program.read_store(False)
            self.view.draw(self.program.board, trayback.Picture(150, 44, [], []), 150, 44)
        self.does(*["down"] * 3, "a")
        with mock.patch.object(traystore, "keep_draft", side_effect=traystore.sqlite3.OperationalError("locked")):
            self.program.on(Text("Which", True))
        for event in Key("esc"), Text("d"), Text("dom", True):
            show()
            self.program.on(event)
        show()
        self.op("edit", id=self.steps[3], rev=1, body={"text": "Click"})
        show()
        self.look()
        self.assertIn("Which", self.text)
        self.assertIn("not sent: dom ", self.text)

    def test_what_fails_is_said_until_that_works_again(self):
        p = self.program
        with mock.patch.object(traystore, "board", side_effect=traystore.sqlite3.DatabaseError("malformed")):
            p.stamp = None
            p.read_store(True)
            with mock.patch.object(traypopup, "tmux", return_value="%2\n"):
                traypopup.Window.is_tray_gone(p)
            self.assertIn("malformed", p.view.trouble)
        self.look()
        self.assertEqual(p.view.trouble, "")

    def test_that_words_are_not_saved_is_said_until_they_are(self):
        self.does("a")
        p = self.program
        p.warned = p.closed_by = None
        with mock.patch.object(traystore, "keep_draft", side_effect=traystore.sqlite3.OperationalError("locked")):
            p.on(Text("why", True))
            traypopup.Window.do_shut(p, "esc")
        self.assertIn("aren't saved", self.view.message)
        self.look()
        self.assertNotIn("aren't saved", self.text)

    def test_a_letter_on_a_step_below_the_edge_brings_it_into_sight(self):
        for n in range(8):
            self.op("add", kind="step", title=f"Loose {n}", waits=True)
        for key in "dpla ":
            with self.subTest(key=key):
                pane = traywindow.View(traylife.Settings())
                pane.clock = self.clock
                draw = lambda: "\n".join(map(plain, pane.rows(traystore.board(self.d, self.at), 52, 20)))
                draw()
                for _ in range(9):
                    self.clock.now += 1
                    pane.on(Key("down"))
                    text = draw()
                self.assertEqual(pane.selected, ("open", self.guide))
                self.assertNotIn("Open the account", text)
                self.clock.now += 1
                self.assertEqual((pane.on(Text(key)), pane.field), ([], None))
                self.assertIn("Open the account", draw())

    def test_a_key_on_a_paused_step_sends_nothing(self):
        """The pause may have ended since the last look, and then the store would take a tick."""
        self.does("d", "l", "enter", "down")
        for key in "dp ":
            with self.subTest(key=key):
                self.op("edit", id=self.steps[1], rev=self.rev(self.steps[1]), title=f"Add it {key}")
                self.clock.now += 1
                self.program.on(Text(key))
                self.assertEqual(self.states()[2], ".")
                self.assertIn("waits on step 2", self.view.message)
                self.look()
                traystore.hayden(self.d, KEY, {"do": "problem", "id": self.steps[1], "rev": self.rev(self.steps[1]), "text": ""})
                self.look()

    def test_a_low_window(self):
        """What a key acts on is on the screen, also under a long message."""
        for self.lines in range(1, 32):
            for text in ("", "too long to copy from here (over 200,000 bytes). " * 4):
                with self.subTest(lines=self.lines, text=bool(text)):
                    self.setUp()
                    self.columns = 44
                    self.view.say(text, "ssh pc cat /a/b/c | pbcopy" if text else None)
                    self.look()
                    is_there = "Open the account" in self.text
                    self.does("d")
                    self.assertGreaterEqual(is_there, self.states()[0] == "x")
                    self.assertGreaterEqual(self.states()[0] == "x", self.lines > 8)

    def test_an_edit_that_changes_no_command_says_so(self):
        self.op("edit", id=self.steps[4], rev=1, title="Save the key now")
        self.op("edit", id=self.steps[5], rev=1, body={"copy": ["ls", "hook <domain>"]})
        self.look()
        self.does(*["down"] * 4)
        self.assertNotIn("Was ", self.text)
        self.does("down")
        self.assertRegex(self.text, r"Was +hook --dry-run <domain>")
        self.assertNotRegex(self.text, r"Was +hook <domain>")

    def test_it_draws_at_any_size(self):
        """With each step in turn, one of them paused and one done again."""
        traystore.hayden(self.d, KEY, {"do": "tick", "id": self.steps[0], "rev": 1, "text": None})
        self.op("edit", id=self.steps[0], rev=2, again="once more")
        traystore.hayden(self.d, KEY, {"do": "problem", "id": self.steps[4], "rev": 1, "text": "x"})
        pane = traywindow.View(traylife.Settings())
        pane.opened.add(("open", self.guide))
        for self.columns in (*range(1, 32), 44, 89, 90):
            for self.lines in (1, 2, 3, 5, 8, 14, 60):
                for step in (self.steps[0], *self.steps[3:6]):
                    self.view.steps[self.guide] = pane.steps[self.guide] = step
                    self.look()
                    self.assertEqual({width(row) for row in self.rows}, {self.columns})
                    rows = [plain(row) for row in pane.rows(self.program.board, self.columns, self.lines)]
                    self.assertEqual({width(row) for row in rows}, {self.columns})

    def test_a_guide_that_closes_under_him_leaves_the_whole_tray(self):
        self.does("a", Text("why", True))
        self.op("withdraw", id=self.guide, rev=1, reason="done")
        self.look()
        self.assertIn("this guide was closed", self.text)
        self.assertIn("Look at the page", self.text)
        self.assertEqual(self.d.execute("select text from aside").fetchone()[0], "why")

    def test_an_edit_shows_at_once_and_keeps_the_others(self):
        self.does("d", "d")
        self.op("edit", id=self.steps[2], rev=1, body={"stop": "it is there.", "copy": "dig x", "needs": [self.steps[1]]})
        self.look()
        self.assertIn("dig x", self.text)
        self.assertEqual(self.states()[:3], "xx.")

    def test_every_step_fits_every_width(self):
        for self.columns, self.lines in ((188, 47), (150, 24), (60, 40), (52, 40), (44, 40), (44, 18), (30, 12)):
            self.start()
            for _ in self.steps:
                for row in self.rows:
                    self.assertEqual(traywindow.width(row), self.columns, (self.columns, row))
                self.assertIn("close", self.text)
                self.does("down")


class TheWhole(OnAStore):
    is_whole = True

    def test_what_he_answers_stays_in_sight(self):
        item = self.op("add", kind="waiting", title="Which?", body={"text": "Starter or Pro"})["id"]
        self.look()
        self.click("Answer")
        self.assertEqual(self.view.field, item)
        self.assertIn("Starter or Pro", self.text)
        self.does("esc")
        self.assertIn("Starter or Pro", self.text)

    def test_letters_are_for_the_step_that_shows_with_nothing_selected(self):
        """Hayden's first try: he ticked two steps with the mouse, and then no letter did anything until Tab."""
        self.assertIn("d done", self.text)
        self.click(" done ")
        self.assertIsNone(self.view.selected)
        self.does("d")
        self.assertEqual(self.states()[:3], "xx.")
        for key, act in (("l", "problem"), ("p", "failed"), ("a", "question")):
            self.does(key)
            self.assertEqual((self.view.field, self.view.doing), (self.steps[2], act))
            self.does("esc")
        self.does("u")
        self.assertEqual(self.states()[:3], "x..")

    def test_no_other_letter_does_anything_with_nothing_selected(self):
        self.does("x", " ", "h", "m", "w")
        self.assertEqual((self.states(), self.item(self.guide)["state"], self.item(self.loose)["state"]),
                         ("." * 12, "open", "open"))

    def test_a_folded_guide_or_a_step_out_of_sight_takes_no_letter(self):
        self.view.act(("open", self.guide))
        self.look()
        self.does("d")
        self.assertEqual(self.states(), "." * 12)
        self.view.act(("open", self.guide))
        self.lines = 9
        self.look()
        self.view.offsets["left"] = 99
        self.look()
        self.does("d")
        self.assertEqual(self.states(), "." * 12)

    def test_not_while_a_different_item_is_lit(self):
        """A row under the pointer looks like a selected one."""
        item = self.op("add", kind="waiting", title="Which plan?")["id"]
        self.look()
        self.does(Mouse("move", *self.place("Which plan?")))
        self.assertNotIn("d done", self.text)
        self.does("a", Text("Starter", True), "enter", "esc", "d", "c")
        self.assertEqual((self.states()[0], self.item(item)["state"], self.asked()), (".", "open", []))
        self.does(Mouse("move", *self.place("Open the account")))
        self.assertIn("d done", self.text)
        self.does("d")
        self.assertEqual(self.states()[0], "x")

    def test_nor_while_a_different_step_is_lit(self):
        self.does("d", "d")
        self.click("step 3 of 12")
        self.does(Mouse("move", *self.place("Open the account")), "u")
        self.assertEqual(self.states()[:3], "xx.")
        self.click("Give me the ID")  # there the pointer is on the step that shows, and stays as he goes on
        self.does(Mouse("move", *self.place("Save the key")))
        self.click("Save the key")
        self.does("d", "d")
        self.assertEqual(self.states(), "xxx.x.......")  # and on to the first that is left

    def test_u_takes_back_what_he_did_last(self):
        """Also when that was no step: a slip, and then `u`."""
        self.does("d")
        at = self.place(self.view.icons.box)
        self.does(Mouse("move", *at), Mouse("press", *at))
        self.assertIn("u undo", self.text)
        self.does("u")
        both = lambda: (self.states()[0], self.item(self.loose)["state"])
        self.assertEqual(both(), ("x", "open"))
        self.does(Mouse("move", 0, 0))
        self.view.selected = "open", self.loose
        self.look()
        self.does("x")
        self.assertEqual(both(), ("x", "closed"))
        self.does("u")
        self.assertEqual(both(), ("x", "open"))
        self.does("u")
        self.assertEqual(both(), (".", "open"))

    def test_u_on_a_row_he_chose_is_for_that_one(self):
        self.does("d")
        self.click(self.view.icons.box)
        self.does("down")
        self.assertEqual(self.view.selected, ("open", self.guide))
        self.does("u")
        self.assertEqual((self.states()[0], self.item(self.loose)["state"]), (".", "ticked"))

    def test_a_row_that_moved_from_under_the_pointer_is_not_lit(self):
        self.lines = 18
        self.look()
        self.does(Mouse("wheel down", 40, 8))
        at = self.place("Look at the page")
        self.does(Mouse("move", *at), Mouse("wheel up", *at))
        self.assertIn("Look at the page", self.text)
        self.assertIn("d done", self.text)
        self.does("d")
        self.assertEqual(self.states()[0], "x")

    def test_letters_work_beside_a_copied_command(self):
        self.program.do_text = lambda *_: None
        self.view.say("too long to copy", "ssh pc cat x | pbcopy")
        self.look()
        at = self.place("copy the command")
        self.does(Mouse("move", *at), Mouse("press", *at), "d")
        self.assertEqual(self.states()[0], "x")

    def test_u_is_for_the_finished_step_he_went_to(self):
        self.does("d", "d", "d")
        self.click("step 4 of 12")
        self.click("Open the account")
        self.does("u")
        self.assertEqual(self.states()[:3], ".xx")

    def test_u_is_for_the_slip_he_made_after_he_went_there(self):
        self.does("d", "d")
        self.view.act(("step", self.steps[0]))
        self.look()
        self.click(self.view.icons.box)
        self.does("u")
        self.assertEqual((self.states()[:2], self.item(self.loose)["state"]), ("xx", "open"))

    def test_u_stays_in_the_guide_he_went_to(self):
        self.does("d", "d")
        self.click(self.view.icons.box)
        self.does("down", "u", "u")
        self.assertEqual((self.states()[:2], self.item(self.loose)["state"]), ("..", "ticked"))

    def test_u_on_a_finished_step_he_asked_about(self):
        self.does("d")
        self.click(self.view.icons.box)
        self.click("step 2 of 12")
        while self.view.selected != ("step", self.steps[0]):
            self.does("down")
        self.does("enter", "a", Text("why", True), "enter", "u")
        self.assertEqual((self.states()[0], self.item(self.loose)["state"]), (".", "ticked"))

    def test_u_after_a_slip_with_no_guide(self):
        self.op("withdraw", id=self.guide, rev=1, reason="done")
        self.look()
        self.assertNotIn("u undo", self.text)
        self.click(self.view.icons.box)
        self.assertIn("u undo", self.text)
        self.does("u")
        self.assertEqual(self.item(self.loose)["state"], "open")

    def test_the_last_row_offers_no_undo_while_his_keys_are_text(self):
        item = self.op("add", kind="waiting", title="Which?")["id"]
        self.look()
        self.does("d")
        self.click("Answer")
        self.does(Text("Pro", True))
        self.op("withdraw", id=item, rev=self.rev(item), reason="done")
        self.look()
        self.assertIn("your words are kept", self.text)
        self.assertNotIn("u undo", self.text)

    def test_the_last_row_offers_no_undo_where_there_is_none(self):
        self.click(self.view.icons.box, sum(self.view.icons.box in row for row in self.rows) - 1)
        self.assertEqual(self.item(self.loose)["state"], "ticked")
        self.view.act(("step", self.steps[3]))
        self.look()
        self.assertNotIn("u undo", self.text)

    def test_u_once_the_closed_ones_are_out_of_sight(self):
        self.op("withdraw", id=self.loose, rev=1, reason="done")
        self.columns, self.lines = 100, 14
        self.look()
        self.does("d", "h", "page up")
        self.assertIn("u undo", self.text)
        self.does("u")
        self.assertEqual(self.states()[0], ".")

    def test_u_after_h_and_a_letter_that_is_no_key(self):
        self.op("withdraw", id=self.loose, rev=1, reason="done")
        self.look()
        self.does("d", "h", "z")
        self.clock.now += 1.5
        self.look()
        self.assertIn("u undo", self.text)
        self.does("u")
        self.assertEqual(self.states()[0], ".")

    def test_u_where_a_removal_led_back_to_the_closed_ones(self):
        for number in (self.loose, self.guide):
            self.op("withdraw", id=number, rev=1, reason="done")
        guide = self.op("add", kind="guide", title="Solo", steps=[{"title": "Only"}])["id"]
        self.look()
        self.does("h", "z")
        self.clock.now += 1.5
        self.does("l", "esc", "d", "enter", "x")
        self.assertEqual((self.view.selected, self.item(guide)["state"]), (("closed",), "closed"))
        self.does("u")
        self.assertEqual(self.item(guide)["state"], "open")

    def test_u_after_h_and_a_window_that_was_too_small(self):
        self.op("withdraw", id=self.loose, rev=1, reason="done")
        self.look()
        self.does("d", "h")
        size = self.columns, self.lines
        self.columns, self.lines = 20, 4
        self.look()
        self.columns, self.lines = size
        self.look()
        self.clock.now += 1.5
        self.assertIn("u undo", self.text)
        self.does("u")
        self.assertEqual(self.states()[0], ".")

    def test_the_last_row_lists_every_letter_that_does_something(self):
        last = lambda: next(row for row in reversed(self.rows) if "╰─ " in row)
        self.op("edit", id=self.steps[0], rev=1, body={"file": "/a/b.md"})
        self.look()
        self.clock.now += 1
        self.assertIn("c copy", last())
        self.does("d")
        self.view.act(("step", self.steps[0]))
        self.look()
        self.clock.now += 1
        self.assertIn("a ask", last())
        self.does("a")
        self.assertEqual(self.view.field, self.steps[0])

    def test_u_after_an_answer(self):
        self.op("withdraw", id=self.guide, rev=1, reason="done")
        item = self.op("add", kind="waiting", title="Which?")["id"]
        self.look()
        self.view.selected = "open", item
        self.look()
        self.does("a", Text("Pro", True), "enter", "u")
        self.assertEqual(self.item(item)["state"], "open")

    def test_nor_while_a_folded_row_is_lit(self):
        self.does("d")
        self.click(self.view.icons.box)
        self.does(Mouse("move", *self.place("1 done, the session")), "u")
        self.assertEqual((self.states()[0], self.item(self.loose)["state"]), ("x", "ticked"))

    def test_a_pointer_on_nothing_that_is_lit_changes_nothing(self):
        self.does("d")
        self.view.act(("checked", ""))
        self.look()
        at = self.place(self.view.icons.box)
        self.does(Mouse("move", *at), Mouse("press", *at))
        self.assertIn("p didn't work", self.text)
        self.does(Mouse("move", 0, 0), "d")  # beside the window
        self.assertEqual(self.states()[:3], "xx.")

    def test_a_nudge_of_the_pointer_hands_no_letter_on_at_once(self):
        self.view.act(("step", self.steps[4]))
        self.look()
        self.view.selected = "open", self.loose
        self.look()
        self.does(Mouse("move", 0, 0))
        self.clock.now += 0.1
        self.assertEqual(self.view.on(Text("c")), [])
        self.clock.now += 1
        self.assertEqual(self.view.on(Text("c")), [("copy", self.steps[4], 0)])

    def test_what_a_session_takes_away_leaves_its_letters_to_nobody(self):
        """He meant the item or guide that was there a moment ago."""
        for which in ("item", "guide"):
            for is_soon in (True, False):
                with self.subTest(which=which, is_soon=is_soon):
                    self.setUp()
                    other = self.op("add", kind="guide", title="Second", steps=[{"title": "Other 1"}, {"title": "Other 2"}])
                    self.look()
                    self.view.used = other["id"]
                    gone = self.loose if which == "item" else self.guide
                    self.view.selected = "open", gone
                    self.clock.now += 1
                    self.look()
                    self.op("withdraw", id=gone, rev=1, reason="done")
                    self.look()
                    self.clock.now += 0.1 if is_soon else 1
                    self.program.on(Text("d"))
                    self.assertEqual(self.item(other["steps"][0])["state"], "open" if is_soon else "ticked")

    def test_any_key_of_his_words_keeps_letters_silent(self):
        for key in ("backspace", "enter"):
            self.does("I")
            for _ in range(4):
                self.clock.now += 0.3
                self.program.on(Key(key))
            self.clock.now += 0.1
            self.program.on(Text("d"))
            self.assertEqual(self.states(), "." * 12, key)

    def test_a_letter_leaves_nothing_selected(self):
        for key in "dddu":
            self.does(key)
            self.assertIsNone(self.view.selected)
            self.assertIn("u undo", self.text)
        only = self.op("add", kind="guide", title="Second", steps=[{"title": "Only"}])
        self.look()
        self.view.used = only["id"]
        self.does("d", "x")
        self.assertEqual((self.item(only["steps"][0])["state"], self.item(only["id"])["state"]), ("ticked", "open"))

    def test_the_guide_he_used_last_changes_with_each_use(self):
        other = self.op("add", kind="guide", title="Second", steps=[{"title": f"Other {n}"} for n in range(3)])
        self.look()
        for nth, guide in enumerate((self.guide, other["id"], self.guide)):
            self.click(" done ", nth % 2)
            self.assertEqual(self.view.aim(), self.view.step_of(self.view.item(guide))["id"])

    def test_each_letter_that_the_last_row_lists_does_something(self):
        def called_wrong(): self.does("l", "enter")
        def after_h(): self.does("d", "h", Mouse("move", 0, 0))
        def on_a_fold(): self.does("l", "enter"); self.view.selected = "fold", self.steps[0], "step"
        def to_copy(): self.view.act(("step", self.steps[4]))
        def finished(): self.does("d"); self.view.act(("step", self.steps[0]))
        for case in (lambda: None, called_wrong, after_h, on_a_fold, to_copy, finished):
            for self.is_whole in (True, False):
                for key in "dplacu":
                    with self.subTest(case=case.__name__, is_whole=self.is_whole, key=key):
                        self.setUp()
                        self.op("withdraw", id=self.loose, rev=1, reason="done")
                        self.look()
                        case()
                        self.look()
                        self.clock.now += 1
                        if f" {key} " not in self.rows[max(y for y, row in enumerate(self.rows) if "╰" in row)]:
                            continue
                        acts = self.view.on(Text(key))
                        self.assertTrue(acts or self.view.field)

    def test_the_buttons_in_sight_are_enough(self):
        """A step longer than the window, scrolled to its end."""
        self.does("d", "d", "d")
        self.view.act(("step", self.steps[5]))
        self.op("edit", id=self.steps[5], rev=1, body={"copy": [f"run {n}" for n in range(30)]})
        self.lines = 14
        self.look()
        self.view.offsets["left"] = 45
        self.look()
        self.assertNotIn("Turn on the reports", self.text)
        self.assertIn("run ", self.text)
        self.assertIn("d done", self.text)
        self.does("l")
        self.assertEqual((self.view.field, self.view.doing), (self.steps[5], "problem"))

    def test_of_two_guides_letters_are_for_the_one_he_last_used(self):
        other = self.op("add", kind="guide", title="Second", steps=[{"title": f"Other {n}"} for n in range(3)])
        self.look()
        self.does("d")
        done = lambda: (self.states()[0], self.item(other["steps"][0])["state"], self.item(other["steps"][1])["state"])
        self.assertEqual(done(), (".", "open", "open"))
        self.click(" done ", 1)
        self.assertEqual(done(), (".", "ticked", "open"))
        self.does("d")
        self.assertEqual(done(), (".", "ticked", "ticked"))
        self.op("withdraw", id=other["id"], rev=1, reason="no longer applies")
        self.look()
        self.does("d")
        self.assertEqual(self.states()[0], "x")

    def test_letters_work_again_a_second_after_a_key_that_is_none(self):
        for self.is_whole in (True, False):
            with self.subTest(is_whole=self.is_whole):
                self.start()
                was = self.states().count("x")
                self.does("I")
                self.assertIn("goes nowhere", self.text)
                for _ in range(3):  # he goes on typing
                    self.clock.now += 0.7
                    self.program.on(Text("d"))
                    self.look()
                self.assertEqual(self.states().count("x"), was)
                self.clock.now += 1
                self.look()
                self.assertNotIn("goes nowhere", self.text)
                self.does("d")
                self.assertEqual(self.states().count("x"), was + 1)

    def test_a_guide_opens_over_it_and_closes_to_it(self):
        self.assertIn("Look at the page", self.text)
        self.click(" window ")
        self.assertIsNotNone(self.view.shown_guide())
        self.does("esc")
        self.assertIsNone(self.view.shown_guide())
        self.assertIsNone(self.closed)
        self.does("esc")
        self.assertEqual(self.closed, "esc")
        self.closed = None
        self.does(Mouse("move", 0, 0))
        self.view.guide = self.guide
        self.look()
        self.does("ctrl-f")
        self.assertEqual(self.closed, "ctrl-f")

    def test_a_guide_opens_at_its_top(self):
        self.lines = 9
        self.look()
        self.view.act(("window", self.guide))
        self.look()
        self.does("page down", "page down")
        self.assertGreater(self.view.offsets["step"], 0)
        self.does("esc")
        self.view.act(("window", self.guide))
        self.look()
        self.assertEqual(self.view.offsets["step"], 0)

    def test_a_guide_that_is_folded_here_has_its_keys_in_its_own_window(self):
        self.does("down")
        self.view.act(("open", self.guide))
        self.look()
        self.view.act(("window", self.guide))
        self.look()
        self.does("d")
        self.assertEqual(self.states(), "x" + "." * 11)

    def test_u_on_the_row_of_a_finished_step(self):
        for n in (self.steps[0], self.loose):
            traystore.hayden(self.d, KEY, {"do": "tick", "id": n, "rev": 1, "text": None})
        self.look()
        self.click("step 2 of 12")
        self.view.selected = "step", self.steps[0]
        self.does("u")
        self.assertEqual((self.item(self.steps[0])["state"], self.item(self.loose)["state"]), ("open", "ticked"))

    def test_a_guide_with_no_steps_is_not_called_closed(self):
        new = self.op("add", kind="guide", title="Later")["id"]
        self.look()
        self.view.act(("window", new))
        self.look()
        self.assertIn("no steps yet", self.text)
        self.assertNotIn("was closed", self.text)

    def test_u_after_h_ticks_nothing(self):
        self.op("withdraw", id=self.loose, rev=1, reason="done")
        self.look()
        self.does("h")
        self.view.act(("window", self.guide))
        self.look()
        self.does("down", "u")
        self.assertEqual(self.states(), "." * 12)

    def test_a_draft_on_a_step_of_a_closed_guide(self):
        self.view.guide = self.guide
        self.look()
        self.does("a", Text("why", True))
        self.op("withdraw", id=self.guide, rev=1, reason="done")
        self.look()
        self.view.open_files(self.program.board)
        self.op("edit", id=self.guide, rev=2, title="Once more")
        self.program.read_store(True)
        self.view.open_files(self.program.board)

    def test_a_double_click_closes_one_layer(self):
        for x, y in ((0, 20), (None, None)):
            with self.subTest(x=x):
                self.view.guide = self.guide
                self.look()
                self.clock.now += 1
                if x is None:
                    y, x = next((y, row.index(" close ") + 2) for y, row in enumerate(self.rows) if " close " in row)
                for _ in range(2):
                    self.program.on(Mouse("press", x, y))
                    self.look()
                    self.clock.now += 0.2
                self.assertIsNone(self.view.guide)
                self.assertIsNone(self.closed)
                self.clock.now += 1
        self.program.on(Mouse("press", 0, 20))
        self.assertEqual(self.closed, "click")

    def test_tab_goes_from_box_to_box(self):
        self.op("add", kind="note", title="Good to know")
        self.look()
        for self.columns in (150, 60):  # beside each other, and below
            with self.subTest(columns=self.columns):
                self.view.selected = None
                self.does("tab")
                first = self.view.selected
                self.does("tab")
                self.assertNotEqual(self.view.selected, first)
                self.does("tab")
                self.assertEqual(self.view.selected, first)

    def test_a_loose_item_and_a_step_are_ticked_there(self):
        self.does("down", "d")
        self.assertEqual(self.states()[0], "x")
        self.click(self.view.icons.box, sum(self.view.icons.box in row for row in self.rows) - 1)
        self.assertEqual(self.item(self.loose)["state"], "ticked")


EAR = """import os,sys,tty
tty.setraw(0); log=open(sys.argv[1],'ab',0); os.write(1,b'CLAUDE '*9)
while data := os.read(0,4096): log.write(data)
"""


class ItsLook(OnAStore):
    """What a step shows, in the whole Tray's window. The Tray beside Claude draws it with the same code."""

    is_whole = True

    def below(self, text):
        """The rows from the one with this text."""
        return self.text[self.text.index(text):]

    def test_all_steps_show_on_a_click_with_an_undo_on_each_finished_one(self):
        self.does("d", "d")
        for text in ("Step number 9", "Open the account", "Then lane-a"):
            self.assertNotIn(text, self.text)
        self.click("step 3 of 12")
        for text in ("Step number 9", "Then lane-a: watch it."):
            self.assertIn(text, self.text)
        undo = [y for y, row in enumerate(self.rows) if self.view.icons.undo in row]
        self.assertEqual([("Open the account" in self.rows[y], "Add the domain" in self.rows[y]) for y in undo],
                         [(True, False), (False, True)])
        self.does(Mouse("press", self.rows[undo[0]].index(self.view.icons.undo) + 1, undo[0]))
        self.assertEqual(self.states()[:3], ".x.")  # the one he clicked, not the last one
        self.click("step 1 of 12")
        self.assertNotIn("Step number 9", self.text)

    def test_a_step_he_called_wrong_folds_and_keeps_his_words(self):
        self.does("d", "l", Text("no such menu", True), "enter")
        self.assertRegex(self.text, r"● lane-a's turn[ │]+\n[ │]+It checks what you wrote")
        self.assertRegex(self.text, r"You +no such menu")
        self.assertNotIn("Domains, Add.", self.text)
        self.assertNotIn(" done ", self.below("Add the domain"))
        self.does("a", Text("or is it", True), "esc")
        self.assertRegex(self.text, r"or is it +not sent")  # words are never folded away with the step
        self.click("show the step")
        self.assertRegex(self.text, r"Do +Domains, Add\.")
        self.click("hide the step")
        self.assertNotIn("Domains, Add.", self.text)
        self.assertRegex(self.text, r"or is it +not sent")

    def test_a_step_that_waits_says_on_which(self):
        self.does("d", "l", "enter")
        self.view.act(("step", self.steps[2]))
        self.look()
        self.assertRegex(self.text, r"● Waits on step 2 +That one is being checked\.")
        self.assertNotIn("a record is there already", self.text)
        self.assertNotIn("didn't work", self.text)
        self.click("show the step")
        self.assertRegex(self.text, r"Stop if +a record is there already")

    def test_the_newest_words_show_and_the_rest_unfolds(self):
        step = self.steps[0]
        for his, answer in (("first", "one"), ("second", "two")):
            self.does("a", Text(his, True), "enter")
            self.op("reply", id=step, rev=self.rev(step), text=answer)
            self.look()
        self.assertRegex(self.text, r"● Your turn +lane-a answered\.")
        self.assertRegex(self.text, r"(?s)You +second.*Answer +two.*Do ")
        self.assertNotIn("first", self.text)
        self.click("2 earlier")
        self.assertRegex(self.text, r"(?s)You +first.*Answer +one.*You +second.*Answer +two")

    def test_an_answer_that_changed_the_step_says_so(self):
        step = self.steps[4]
        self.view.act(("step", step))
        self.look()
        self.does("l", Text("renamed", True), "enter")
        self.op("edit", id=step, rev=self.rev(step), body={"copy": "read -r K"})
        self.look()
        self.assertRegex(self.text, r"● Your turn +lane-a changed the step\.")
        self.assertRegex(self.text, r"(?s)Was +read -rs K.*Now[ │]+read -r K +copy")

    def test_why_to_do_it_again_stays_while_he_writes_about_it(self):
        step = self.steps[0]
        self.does("d")
        self.op("edit", id=step, rev=self.rev(step), again="use the shop account")
        self.look()
        self.does("p", "enter")
        self.assertIn("use the shop account", self.text)
        self.assertRegex(self.text, r"lane-a is[ │\n]+reading what you wrote|lane-a is reading")

    def test_words_left_on_a_step_that_does_not_show_leave_a_mark(self):
        self.does("a", Text("Which plan", True), "esc", "d")
        self.assertIn("not sent on step 1: Which plan", self.text)
        self.click("step 2 of 12")
        self.assertRegex(self.text, r"Open the account +not sent ")
        self.click("step 2 of 12")
        self.view.act(("open", self.guide))
        self.look()
        self.assertRegex(self.text, r"Set up the mail +.*not sent 1 of 12")
        self.view.act(("open", self.guide))
        self.look()
        self.click("not sent on step 1")
        self.assertRegex(self.text, r"(?s)1\. Open the account.*Which plan +not sent")
        self.does("esc")
        self.view.guide = self.guide  # its own window, wide with the list of steps and narrow without
        self.view.go_to(self.view.item(self.guide)["steps"][1])
        for self.columns, text in ((150, r"Open the account +not sent "), (60, "not sent on step 1: Which plan")):
            self.look()
            self.assertRegex(self.text, text)

    def test_a_finished_step_he_calls_wrong_is_being_checked(self):
        self.does("l", Text("no such menu", True), "esc", "d")
        self.click("not sent on step 1")
        self.click("no such menu")
        self.does("enter")
        self.assertIn("● lane-a's turn", self.text)
        self.click("take it back")
        self.assertIn("● Done", self.text)

    def test_a_long_ask_shows_whole_also_while_he_types(self):
        ask = "Paste the project ref from Settings, General: the 20 letters that stand under its name there, not its title"
        self.op("edit", id=self.steps[3], rev=1, body={"fills": "<domain>", "ask": ask})
        self.view.act(("step", self.steps[3]))
        self.look()
        whole = lambda: " ".join(re.sub(r"[│╭╮╰╯─]", " ", self.text).split())
        self.assertIn("not its title", whole())
        self.does("d", Text("abc", True))
        self.assertIn("not its title", whole())

    def test_going_to_a_step_shows_whose_turn_it_is(self):
        self.op("edit", id=self.steps[1], rev=1, body={"text": "\n".join(f"line {n}" for n in range(80))})
        self.look()
        self.does("d")
        self.assertIn("● Your turn", self.text)

    def test_how_old_it_is_shows_once_that_matters(self):
        self.assertNotIn("written", self.text)
        with mock.patch.object(traystore.time, "time", lambda now=time.time: now() + 90000):  # wall clock
            self.look()
        self.assertIn("written 1 d ago", self.text)

    def test_every_word_to_press_fits_at_any_width(self):
        for self.columns in range(44, 100):
            with self.subTest(columns=self.columns):
                self.look()
                for text in ("done", "didn't work", "looks wrong", "ask", "step 1 of 12"):
                    self.assertIn(text, self.text)
                hits = {hit for row in self.view.hits for *_, hit in row}
                self.assertLessEqual({("say", act, self.steps[0]) for act in ("failed", "problem", "question")}
                                     | {("tick", self.steps[0]), ("window", self.guide)}, hits)

    def test_a_new_item_says_so_in_a_word(self):
        self.assertRegex(self.text, r"new step 1 of 12")
        self.assertRegex(self.text, r"Look at the page +new +copy")
        for _ in range(2):  # unfolding it is what counts as having seen it
            self.click("Look at the page")
        self.assertNotRegex(self.text, r"Look at the page +new")


class Behind(unittest.TestCase):
    """The picture of the tab."""

    def test_a_tab_wider_than_his_terminal(self):
        panes = [trayback.Pane(left, 0, 52, trayback.captured("x" * 52)) for left in (0, 40, 52, 53, 148)]
        rows = trayback.Picture(52, 4, [], panes).rows
        self.assertEqual({len(row) for row in rows}, {52})

    def test_a_link_shows_as_its_text(self):
        for end in ("\x1b\\", "\x07"):
            row, = trayback.captured(f"a\x1b]8;;http://x{end}b\x1b]8;;{end}\x1b[1mc\x1b(Bd")
            self.assertEqual("".join(c for c, _ in row), "abcd")


class ItsLife(unittest.TestCase):
    """What the two programs do around their loop, with no tmux."""

    def test_it_opens_again_on_the_terminal_it_was_on(self):
        said = "@1\n@1 0 50 /dev/pts/1\n@1 0 90 /dev/pts/2\n@2 0 99 /dev/pts/3\n"
        with mock.patch.object(traypane, "tmux", lambda *a: said):
            self.assertEqual(traypane.client_of("%2"), "/dev/pts/2")
            self.assertEqual(traypane.client_of("%2", "/dev/pts/1"), "/dev/pts/1")
            self.assertEqual(traypane.client_of("%2", "/dev/pts/3"), "/dev/pts/2")  # it shows a different tab now
        pane = self.program(traypane.Pane)
        pane.me, pane.client, pane.window = "%2", "/dev/pts/1", mock.Mock(poll=lambda: 0)
        with mock.patch.object(traypane, "tmux", lambda *a: "1 0 0 0 0"), \
                mock.patch.object(traypane, "client_of", return_value=None) as client_of:
            pane.look_at_window()
        client_of.assert_called_once_with("%2", "/dev/pts/1")

    def program(self, kind=traylife.Program):
        out = kind.__new__(kind)
        out.view, out.screen, out.to_copy, out.window = mock.Mock(unsaved=lambda: []), mock.Mock(), None, None
        return out

    def test_nothing_is_left_undone_when_it_closes(self):
        program = self.program()
        program.view.unsaved = lambda: [(4, "why", "question")]
        program.do_draft, program.look = mock.Mock(), lambda: "closed"
        program.to_copy = time.monotonic() + 0.05, "ls"
        with mock.patch.object(traylife, "wake_on"):
            self.assertEqual(program.run(), "closed")
        program.do_draft.assert_called_once_with(4, "why", "question")
        program.screen.copy.assert_called_once_with("ls")

    def test_what_reaches_the_tray_beside_an_open_window(self):
        """While it is up, his terminal sends the Tray nothing, so a key then is from a different one."""
        pane = self.program(traypane.Pane)
        pane.me, pane.asked, pane.ended, said = "%2", 0.0, float("-inf"), [""]
        pane.view.on = mock.Mock(return_value=[])
        events = Text(" "), Mouse("press", 3, 3), Key("ctrl-c")
        with mock.patch.object(traypane, "tmux", lambda *a: said[0]):
            for running, option, counts in ((None, "", 0), (None, "up", 3), (None, "1 0 0 0 0", 0), (0, "", 1)):
                with self.subTest(running=running, option=option):
                    pane.window, said[0] = mock.Mock(poll=lambda: running), option
                    pane.view.on.reset_mock()
                    for event in events:
                        pane.on(event)
                    self.assertEqual(pane.view.on.call_count, counts)  # just after it, only a key with a name
        pane.ended -= 1
        pane.on(Text(" "))
        self.assertEqual(pane.view.on.call_count, 2)

    def test_it_keeps_words_the_store_does_not_take(self):
        window = self.program(traypopup.Window)
        window.closed_by = window.warned = window.board = window.picture = None
        window.screen.size.return_value = (150, 44)
        window.do_draft, window.view.unsaved = mock.Mock(), lambda: [(4, "why", "")]
        now = [100.0]
        with mock.patch.object(traypopup.time, "monotonic", lambda: now[0]):
            for _ in range(4):  # Ctrl-C pressed fast, or a double click
                window.do_shut("esc")
                self.assertIsNone(window.closed_by)
                self.assertIn("aren't saved", window.view.say.call_args[0][0])
                now[0] += 2  # a look at a locked store, before he can see any of that
                window.draw()
                now[0] += 0.5
            now[0] += 1
            window.do_shut("esc")
        self.assertEqual(window.closed_by, "esc")

    def test_the_window_waits_for_words_the_store_does_not_take(self):
        pane = self.program(traypane.Pane)
        pane.do_draft, pane.open_window, missed = mock.Mock(), mock.Mock(), [(4, "why", "")]
        pane.view.unsaved = lambda: missed
        pane.do_window(None)
        pane.do_draft.assert_called_once_with(4, "why", "")
        pane.open_window.assert_not_called()
        self.assertIn("aren't saved", pane.view.say.call_args[0][0])
        pane.do_draft.side_effect = lambda *_: missed.clear()
        pane.do_window(None)
        pane.open_window.assert_called_once()

    def test_a_tray_that_says_nothing_for_a_while_is_still_there(self):
        window = self.program(traypopup.Window)
        window.d, window.at, window.me = None, mock.Mock(scope="k/x"), "%2"
        here = f"{traystore.pane_here('%2')} 77"
        with mock.patch.object(traystore, "pane_row") as row, mock.patch.object(traypopup, "tmux") as tmux:
            row.return_value = {"id": here}
            self.assertFalse(window.is_tray_gone())
            row.return_value = {"id": "a newer one"}
            self.assertTrue(window.is_tray_gone())
            row.return_value = None  # a locked store keeps it from saying so
            tmux.return_value = "%2"
            self.assertFalse(window.is_tray_gone())
            tmux.side_effect = traylife.TmuxFailed
            self.assertTrue(window.is_tray_gone())


class InTmux(test_pane.InTmux):
    """Claude's pane is a program that keeps each byte it gets."""

    def setUp(self):
        super().setUp()
        Path(self.tmp, "ear.py").write_text(EAR)
        line = next(line for line in CONF.read_text().splitlines() if line.startswith("bind -n C-f "))
        Path(self.tmp, "keys.conf").write_text(line + "\n")
        for option in (("-g", "mouse", "on"), ("-s", "set-clipboard", "on"), ("-g", "status-position", "top"),
                       ("-s", "escape-time", "10")):
            self.tmux("set-option", *option)
        self.tmux("source-file", f"{self.tmp}/keys.conf")
        self.listen(self.claude, "claude")
        self.outer = os.path.join(self.tmp, "o")
        self.term("new-session", "-d", "-s", "o", "-x", "188", "-y", "47",
                  f"env -u TMUX -u TMUX_PANE tmux -u -S {self.sock} attach -t t")
        self.addCleanup(self.term, "kill-server", check=False)
        self.term("set-option", "-g", "status", "off")
        self.wait(lambda: "CLAUDE" in self.seen(), "no terminal")
        got = self.attended("add", kind="guide", title="Set up the mail", body={"then": "watch it."}, steps=STEPS)
        self.guide, self.steps = got["id"], got["steps"]

    def listen(self, pane, name):
        self.tmux("respawn-pane", "-k", "-t", pane, f"exec {sys.executable} -I {self.tmp}/ear.py {self.tmp}/{name}.log")

    def heard(self, name="claude"):
        """What a pane got, without the reports a terminal sends by itself."""
        path = Path(self.tmp, f"{name}.log")
        return path.read_bytes() if path.exists() else b""

    def attended(self, action, **fields):
        self.attend(600)
        return traystore.op(self.d, self.at, "s", {"action": action, **fields})

    def term(self, *args, check=True):
        p = subprocess.run(["tmux", "-u", "-S", self.outer, "-f", "/dev/null", *args], env=self.env,
                           capture_output=True, text=True, timeout=20)
        if check:
            self.assertEqual(p.returncode, 0, (args, p.stderr))
        return p.stdout

    def seen(self):
        """What is on his terminal."""
        return self.term("capture-pane", "-p", "-t", "o")

    def sees(self, *texts):
        self.wait(lambda: all(text in self.seen() for text in texts), f"{texts} never showed", 15)

    def no_more(self, text):
        self.wait(lambda: text not in self.seen(), f"{text!r} is still there")

    def press(self, *keys):
        """Keys at his terminal, each after a moment as a hand's are: longer than trayview.STILL also on a
        busy machine, or a second `d` counts as the first one held down."""
        for key in keys:
            time.sleep(0.6)
            self.term("send-keys", "-t", "o", key)

    def click_at(self, x, y):
        time.sleep(0.6)
        self.term("send-keys", "-t", "o", "-l", f"\x1b[<0;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m")

    def click_on(self, text, nth=0):
        found = [(row.index(text) + 1, y) for y, row in enumerate(self.seen().splitlines()) if text in row]
        self.assertGreater(len(found), nth, self.seen())
        self.click_at(*found[nth])

    def open_guide(self):
        """From the whole Tray, by the button in the guide's row. The picture behind has one too."""
        rows = self.seen().splitlines()
        name = next(name for name in (" window ", traylife.trayview.NERD.expand) if any(name in row for row in rows))
        self.click_at(*min((row.index(name) + (name == " window "), y) for y, row in enumerate(rows) if name in row))
        self.sees("lane-a: Set up", "of 12")  # the title of its window, which is cut in a narrow one

    def states(self):
        return "".join({"open": ".", "ticked": "x", "answered": "v"}[self.item(s)["state"]] for s in self.steps)

    def active(self):
        return self.show("#{pane_id}", "t:")

    def with_tray(self):
        self.assertEqual(self.open().returncode, 0)
        self.wait(lambda: self.shows() == "open", "no Tray")
        (tray,) = self.trays()
        self.sees("Set up the mail")
        self.tmux("select-pane", "-t", self.claude)
        return tray

    def in_window(self):
        """The Tray's pane, with its window open at the guide."""
        tray = self.with_tray()
        self.press("C-f")
        self.sees(" close ")
        return tray


class TheWindow(InTmux):
    def test_ctrl_f_opens_it_from_claude_and_esc_gives_the_focus_back(self):
        tray = self.with_tray()
        self.press("C-f")
        self.sees(" close ", "lane-a")
        self.assertEqual(self.active(), tray)
        self.press("Escape")
        self.no_more(" close ")
        self.wait(lambda: self.active() == self.claude, "the focus stayed")
        self.press("z")
        self.wait(lambda: self.heard() == b"z", self.heard())

    def test_ctrl_f_passes_through_where_there_is_no_tray(self):
        self.with_tray()
        third = self.tmux("split-window", "-v", "-d", "-P", "-F", "#{pane_id}", "-t", self.claude, "sleep 600").stdout.strip()
        other = self.tmux("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", "t:", "sleep 600").stdout.strip()
        for pane, name in ((third, "third"), (other, "other")):
            self.listen(pane, name)
            self.tmux("select-window", "-t", pane)
            self.tmux("select-pane", "-t", pane)
            self.wait(lambda: self.active() == pane, name)
            time.sleep(0.5)
            self.press("C-f")
            self.wait(lambda: self.heard(name) == b"\x06", (name, self.heard(name)))
        self.assertEqual(self.heard(), b"")

    def goes_through(self, columns, tray=None):
        """The whole guide, read, ticked, marked wrong, undone and finished: in the window, or in the pane
        where that is given."""
        self.term("resize-window", "-t", "o", "-x", str(columns), "-y", "47")
        time.sleep(0.5)
        if tray:
            self.tmux("select-pane", "-t", tray)
            self.press("Down")
        else:
            self.press("C-f")
            self.sees(" close ")
            self.open_guide()
        self.sees("step 1 of 12" if tray else "0 of 12", "Owned by the shop")
        self.press("d", "d")
        self.sees("Point the domain")
        self.press("l", "Enter")
        self.sees("lane-a's turn")
        self.attended("reply", id=self.steps[2], rev=self.item(self.steps[2])["rev"], text="Look under DNS.")
        self.sees("Look under DNS.")
        self.press("d")
        self.sees("Paste the ID")
        self.press("d")
        self.term("send-keys", "-t", "o", "-l", "\x1b[200~dom_7f\x1b[201~")
        self.press("Enter")
        self.wait(lambda: self.states()[:4] == "xxxv", self.states())
        self.press("u")
        self.wait(lambda: self.states()[:4] == "xxx.", self.states())
        self.press("d", "Enter")  # what he gave is in the field again
        self.press(*"dddddddd")
        self.wait(lambda: self.states() == "xxxvxxxxxxxx", self.states())
        self.sees("All done", "Now it's lane-a's turn.")

    def test_a_guide_in_the_window_at_188(self):
        self.with_tray()
        self.goes_through(188)

    def test_a_guide_in_the_window_at_60(self):
        self.with_tray()
        self.goes_through(60)

    def test_a_guide_in_the_window_at_52(self):
        self.with_tray()
        self.goes_through(52)

    def test_a_guide_in_the_window_at_44(self):
        self.with_tray()
        self.goes_through(44)
        self.press("Escape", "Escape")
        self.no_more(" close ")
        self.assertEqual(self.heard(), b"")

    def in_the_pane(self, wide, presses):
        tray = self.with_tray()
        self.tmux("select-pane", "-t", tray)
        self.press(*"w" * presses)
        self.wait(lambda: self.trays() == {tray: wide}, self.trays())
        self.goes_through(188, tray)

    def test_a_guide_in_the_pane_at_52(self):
        self.in_the_pane(52, 0)

    def test_a_guide_in_the_pane_at_60(self):
        self.in_the_pane(60, 1)

    def test_a_guide_in_the_pane_at_44(self):
        self.in_the_pane(44, 2)

    def test_ctrl_c_three_times_fast_never_reaches_claude(self):
        tray = self.with_tray()
        for zoomed in (False, True):
            with self.subTest(zoomed=zoomed):
                time.sleep(0.5)
                if zoomed:
                    self.tmux("select-pane", "-t", self.claude)
                    self.tmux("resize-pane", "-Z", "-t", self.claude)
                self.press("C-f")
                self.sees(" close ")
                self.term("send-keys", "-t", "o", "C-c", "C-c", "C-c")
                self.no_more(" close ")
                time.sleep(0.5)
                self.assertNotIn(b"\x03", self.heard())
                self.assertEqual(self.active(), tray)
                self.assertEqual(self.show("#{window_zoomed_flag}"), "0")

    def test_keys_right_after_ctrl_f_and_during_a_resize_never_reach_claude(self):
        self.with_tray()
        time.sleep(0.5)
        self.term("send-keys", "-t", "o", "C-f", "q", "q", "q")
        self.sees(" close ")
        for columns in (120, 188, 150, 188):
            self.term("resize-window", "-t", "o", "-x", str(columns), "-y", "47")
            for _ in range(12):
                self.term("send-keys", "-t", "o", "q")
                time.sleep(0.05)
        self.sees(" close ")
        self.assertEqual(self.heard(), b"")

    def test_it_grows_with_the_terminal_and_stays_at_its_step(self):
        self.with_tray()
        self.press("C-f")
        self.sees(" close ")
        self.open_guide()
        self.sees("0 of 12 done")
        self.press("Down", "Down")
        self.sees("a record is there already")
        self.term("resize-window", "-t", "o", "-x", "100", "-y", "40")
        time.sleep(1)
        self.term("resize-window", "-t", "o", "-x", "200", "-y", "50")
        edge = lambda: next((len(row.rstrip()) for row in self.seen().splitlines() if " close " in row), 0)
        self.wait(lambda: edge() > 150 and "a record is there already" in self.seen(), "it didn't grow", 15)

    def test_a_wider_terminal_on_a_different_session_changes_nothing(self):
        self.tmux("new-session", "-d", "-s", "other", "sleep 600")
        self.in_window()
        self.term("new-session", "-d", "-s", "o2", "-x", "230", "-y", "60",
                  f"env -u TMUX -u TMUX_PANE tmux -u -S {self.sock} attach -t other")
        self.wait(lambda: "230" in self.tmux("list-clients", "-F", "#{client_width}").stdout, "no second terminal")
        self.term("send-keys", "-t", "o2", "x")  # it is the last one used now
        popup = lambda: [row.split()[0] for row in subprocess.run(
            ["ps", "-eo", "pid,args"], capture_output=True, text=True).stdout.splitlines()
            if " window " in row and self.at.text() in row and "display-popup" not in row]
        was = popup()
        self.assertTrue(was)
        time.sleep(2)
        self.assertEqual(popup(), was)

    def test_it_grows_while_he_writes(self):
        self.in_window()
        self.open_guide()
        self.press("a", "w", "h", "y")
        self.term("resize-window", "-t", "o", "-x", "200", "-y", "50")
        edge = lambda: next((len(row.rstrip()) for row in self.seen().splitlines() if " close " in row), 0)
        self.wait(lambda: self.show("#{client_width}", "t:") and edge() > 165, "it didn't grow", 15)
        self.press("d", "Enter")
        self.wait(lambda: [r[0] for r in self.d.execute("select data from event where what='question'")] == ["whyd"],
                  self.seen())
        self.assertEqual(self.states(), "." * 12)

    def test_the_tray_answers_a_second_terminal(self):
        self.in_window()
        self.term("new-session", "-d", "-s", "o2", "-x", "188", "-y", "47",
                  f"env -u TMUX -u TMUX_PANE tmux -u -S {self.sock} attach -t t")
        there = lambda: self.term("capture-pane", "-p", "-t", "o2")
        self.wait(lambda: "Owned by the shop" in there(), "no second terminal")
        self.assertNotIn(" close ", there())
        for key in ("Down", "d"):
            time.sleep(0.6)
            self.term("send-keys", "-t", "o2", key)
        self.wait(lambda: self.states()[0] == "x", there())
        self.assertIn(" close ", self.seen())
        time.sleep(0.6)
        self.term("send-keys", "-t", "o2", "C-f")
        self.wait(lambda: " close " in there() and " close " not in self.seen(), "it didn't move over")

    def test_with_two_trays_in_a_tab_it_opens_the_one_beside_him(self):
        tray = self.with_tray()
        self.tmux("resize-window", "-t", "t:", "-x", "188", "-y", "47")
        for name in ("one", "two"):
            pane = self.tmux("split-window", "-v", "-d", "-P", "-F", "#{pane_id}", "-t", self.claude, "sleep 600").stdout.strip()
            self.listen(pane, name)
            self.tmux("set-option", "-p", "-t", pane, "@tray_of", {"one": "%98", "two": "%99"}[name])
        self.press("C-f")
        self.sees(" close ")
        self.assertEqual(self.active(), tray)
        self.assertEqual(self.heard(), b"")

    def test_a_click_beside_it_closes_it(self):
        self.in_window()
        self.click_at(1, 30)
        self.no_more(" close ")
        self.wait(lambda: self.active() == self.claude, "the focus stayed")
        self.assertEqual(self.heard(), b"")

    def test_behind_it_is_the_tab_and_the_tab_bar(self):
        self.in_window()
        time.sleep(1)
        self.assertIn("[t]", self.seen().splitlines()[0])
        self.assertIn("CLAU", self.seen())

    def test_a_copy_in_it_reaches_the_clipboard(self):
        self.in_window()
        for step in self.steps[:3]:
            traystore.hayden(self.d, KEY, {"do": "tick", "id": step, "rev": 1, "text": None})
        self.open_guide()
        self.sees("Paste the ID")
        self.press("Down")
        self.sees("read -rs K")
        time.sleep(0.5)
        self.term("send-keys", "-t", "o", "c", "C-f")  # and closes it at once
        self.no_more(" close ")
        self.wait(lambda: self.clipboard() == "read -rs K", self.clipboard())

    def test_it_closes_with_its_tray_and_with_the_switch(self):
        tray = self.in_window()
        self.tmux("kill-pane", "-t", tray)
        self.no_more(" close ")
        self.in_window()
        self.switch(False)
        self.no_more(" close ")

    def test_what_he_typed_is_there_after_it_was_killed(self):
        self.in_window()
        self.open_guide()
        self.sees("0 of 12 done")
        self.press("a", "w", "h", "y")
        self.wait(lambda: [r[0] for r in self.d.execute("select text from aside")] == ["why"], "not kept")
        clients = self.tmux("list-clients", "-F", "#{client_name}").stdout.split()
        self.tmux("display-popup", "-C", "-c", clients[0])
        self.no_more(" close ")
        self.sees("why", "not sent")


if __name__ == "__main__":
    unittest.main()
