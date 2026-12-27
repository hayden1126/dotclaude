"""The Tray's store and its two commands (skills/tray/scripts): each rule by itself, on a store in a
temp state dir. orders.py checks the delivery rules against each other, in random orders."""
import contextlib
import io
import json
import multiprocessing
import os
import re
import select
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(REPO, "skills", "tray", "scripts")
sys.path[:0] = [SCRIPTS, os.path.join(REPO, "tests", "lanes")]
import _fixture  # noqa: E402  (tests/lanes)
import lanelib  # noqa: E402  (on sys.path through _fixture)
import test_park  # noqa: E402  (by module, or its tests would be collected here too)
import traylife  # noqa: E402
import trayhooks  # noqa: E402
import traystore  # noqa: E402

TRAY_STORE, TRAY = (os.path.join(SCRIPTS, name) for name in ("tray-store", "tray"))
ONE, TWO = "a" * 12, "b" * 12
# The tables as the first version made them.
SCHEMA_1 = (
    """create table item(id integer primary key, scope text not null, parent int, kind text not null,
         title text not null, body text not null, state text not null default 'open', answer text,
         author text not null, words int not null default 1, rev int not null default 1,
         reason text)""",
    "create index item_scope on item(scope)",
    """create table event(seq integer primary key autoincrement, item int not null,
         actor text not null, what text not null, data text, title text not null,
         words int not null, was text not null, t real not null)""",
    "create index event_item on event(item, seq)",
    """create table follow(item int, scope text, need int not null default 0, told int not null,
         heard int not null, done int not null, primary key(item, scope)) without rowid""",
    """create table reader(scope text primary key, session text not null, beat real not null)
         without rowid""")
# And as the second made them, over those.
SCHEMA_2 = (
    "alter table item add column opened int not null default 0",
    "alter table reader add column stopped text not null default 'no'",
    """create table pane(scope text primary key, id text not null, beside text not null,
         shown text not null, beat real not null) without rowid""",
    "create table draft(item integer primary key, text text not null)")
REAL_NOW = traystore.now  # the tests below put a clock of their own in its place


def make_stores(paths, ready, failed):
    """One of several processes that open each new store at the same moment."""
    for path in paths:
        ready.wait()
        try:
            traystore.connect(path).close()
        except sqlite3.Error as e:
            failed.put(repr(e))


class Store(unittest.TestCase):
    """A store in a temp state dir with the switch on, called in-process on a clock the test sets."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = 100_000.0
        self.parked = set()
        for patch in (mock.patch.dict(os.environ, XDG_STATE_HOME=self.tmp),
                      mock.patch.object(traystore, "now", lambda: self.clock),
                      mock.patch.object(traystore, "is_parked", self.is_parked)):
            patch.start()
            self.addCleanup(patch.stop)
        self.config = os.path.join(self.tmp, "lanes.toml")
        self.switch("true")
        self.path = traystore.store_path()
        self.d = traystore.connect(self.path)
        self.addCleanup(self.d.close)

    def is_parked(self, at, lane_id):
        return f"{at.key}/{lane_id}" in self.parked

    def switch(self, value):
        with open(self.config, "w") as f:
            f.write(f"tray = {value}\n")

    def at(self, lane="x", key=ONE):
        return traystore.At(f"{key}/{lane}", self.config, "")

    def op(self, action, lane="x", key=ONE, session=None, **fields):
        try:
            return traystore.op(self.d, self.at(lane, key), session or f"{key} {lane}",
                                {"action": action, **fields})
        except traystore.Refused as e:
            return {"error": str(e)}  # practices-allow: SEC-08 a refusal written for the caller

    def file(self, title="Run it", lane="x", key=ONE, kind="step", **fields):
        return self.op("add", lane, key, kind=kind, title=title, **fields)["id"]

    def rev(self, item):
        return self.d.execute("select rev from item where id=?", (item,)).fetchone()[0]

    def him(self, do, item, text=None, key=ONE, rev=None):
        return traystore.hayden(self.d, key, {"do": do, "id": item, "text": text,
                                              "rev": rev or self.rev(item)})

    def pending(self, lane="x", key=ONE, session=None):
        return self.op("turn", lane, key, session)["pending"]

    def confirm(self, lane="x", action="confirm"):
        waiting = self.pending(lane)
        self.assertEqual(self.op(action, lane, seqs=waiting["seqs"]), {"ok": 1})
        return waiting


class Fields(Store):
    def test_bad_input_is_refused_and_changes_nothing(self):
        item = self.file()
        good = {"add": {"kind": "step", "title": "x"}, "edit": {"id": item, "rev": 1, "title": "y"},
                "withdraw": {"id": item, "rev": 1, "reason": "done"}, "show": {"id": item},
                "confirm": {"seqs": []}, "turn": {},
                "state": {"stopped": "no"}}
        wrong = {"id": ["", "T", "t7", "7.0", "-7", "T7 ", "٧", 7.0, True, [7], {}, -1, 10 ** 30],
                 "rev": ["1", 1.0, True, [1]], "kind": ["Step", "", 1, ["step"], {}],
                 "title": ["", "  ", 5, ["x"], {}, False], "waits": [1, 0, "true", []],
                 "parent": ["guide", True, [], 10 ** 30], "reason": ["I decided", "", 1, []],
                 "body": ["text", [], 1, {"sql": "x"}, {"text": 1}, {"text": None},
                          {"parts": [1]}, {"parts": [["a"]]}, {"copy": {"text": "x"}},
                          {"file": "notes.sql"}, {"file": ""}, {"file": ["/a"]},
                          {"file": "/a\nb"}, {"file": "/" + "a" * 5000}],
                 "stopped": ["", "yes", 1, True],
                 "seqs": ["1/2/3", ["1"], [1], ["1/2"], ["1/2/3/4"], ["//"], {}],
                 "skip": [["x"], "1/2/3"],
                 "list": [1, "yes"], "lead": ["no"]}
        takes = {"id": ("edit", "withdraw", "show"), "rev": ("edit", "withdraw"), "kind": ("add",),
                 "title": ("add", "edit"), "waits": ("add", "edit"), "parent": ("add",),
                 "reason": ("withdraw",), "body": ("add", "edit"), "seqs": ("confirm",),
                 "skip": ("turn",), "list": ("turn",), "lead": ("turn",),
                 "stopped": ("state",)}
        for field, values in wrong.items():
            for action in takes[field]:
                for value in values:
                    with self.subTest(action=action, **{field: value}):
                        got = self.op(action, **{**good[action], field: value})
                        self.assertIn(field, got.get("error", ""), got)
        self.assertEqual([(i["id"], i["rev"], i["title"]) for i in self.op("list")["items"]],
                         [(item, 1, "Run it")])

    def test_a_request_must_be_an_object_with_a_known_action(self):
        for request in ([], "add", 7, None, {}, {"action": "tick"}, {"action": "hayden"},
                        {"action": ["add"]}, {"action": "pending"}):
            with self.subTest(request=request), self.assertRaises(traystore.Refused):
                traystore.op(self.d, self.at(), "s", request)

    def test_a_missing_field_is_named(self):
        item = self.file()
        for action, fields, missing in (
                ("add", {"title": "x"}, "kind"), ("add", {"kind": "step"}, "title"),
                ("edit", {}, "id"), ("show", {}, "id"), ("confirm", {}, "seqs"),
                ("withdraw", {"id": item, "rev": 1}, "reason")):
            with self.subTest(action=action):
                self.assertEqual(self.op(action, **fields)["error"], f"{missing} is missing")

    def test_a_null_counts_as_left_out(self):
        item = self.op("add", kind="step", title="x", parent=None, body=None, waits=None)["id"]
        self.assertEqual(self.op("edit", id=item, rev=1, title=None, waits=True)["rev"], 1)
        self.assertEqual(self.op("show", id=item)["body"], {})

    def test_ids_are_taken_in_three_ways_and_returned_as_numbers(self):
        item = self.file()
        for form in (item, str(item), f"T{item}"):
            self.assertEqual(self.op("show", id=form)["id"], item)

    def test_a_session_can_name_neither_its_lane_nor_its_author(self):
        item = self.file(lane="x", scope=f"{ONE}/main", author="Hayden", actor="Hayden")
        shown = self.op("show", id=item)
        self.assertEqual((shown["scope"], shown["author"], shown["state"]), ("x", "x", "open"))

    def test_a_title_is_one_line_of_visible_text(self):
        for bad in ("y" * 121, "a\x1b[2Jb", "a\u202eb", "a\u200bb", "a\x00b", "a\ud800b"):
            with self.subTest(title=bad):
                self.assertIn("title", self.op("add", kind="step", title=bad)["error"])
        self.assertEqual(self.op("show", id=self.file(" a\n b\t"))["title"], "a b")
        self.assertEqual(len(self.op("show", id=self.file("y" * 120))["title"]), 120)

    def test_details_have_no_hidden_characters_and_a_limit(self):
        for bad, code in (("rm\u202e x", "U+202E"), ("a\x1b[2J", "U+001B"), ("a\r\nb", "U+000D"),
                          ("a\u200b", "U+200B"), ("a\U000e0041", "U+E0041"), ("\ud800", "U+D800")):
            for body in ({"copy": bad}, {"parts": ["fine", bad]}):
                with self.subTest(body=body):
                    self.assertIn(code, self.op("add", kind="step", title="x", body=body)["error"])
        body = {"text": "one\n\ttwo é 語", "copy": "ls -l", "file": "/a/b"}
        self.assertEqual(self.op("show", id=self.file(body=body))["body"], body)
        room = traystore.BODY_MAX - len(json.dumps({"text": ""}))
        self.assertNotIn("error", self.op("add", kind="step", title="x", body={"text": "y" * room}))
        self.assertIn("20000", self.op("add", kind="step", title="x",
                                       body={"text": "y" * (room + 1)})["error"])

    def test_a_parent_is_an_open_guide_of_the_same_lane(self):
        guide, step = self.file(kind="guide"), self.file()
        self.assertNotIn("error", self.op("add", kind="step", title="x", parent=f"T{guide}"))
        self.assertIn("open guide", self.op("add", kind="step", title="x", parent=step)["error"])
        self.assertIn("different lane",
                      self.op("add", "y", kind="step", title="x", parent=guide)["error"])
        self.assertIn("doesn't exist",
                      self.op("add", key=TWO, kind="step", title="x", parent=guide)["error"])
        self.op("withdraw", id=guide, rev=1, reason="done")
        self.assertIn("open guide", self.op("add", kind="step", title="x", parent=guide)["error"])


class Guides(Store):
    """A guide's steps are items of their own that open, pause and close with each other."""

    def guide(self, *steps, lane="x", **fields):
        """(the guide's id, its steps' ids). A step is its details, or a title."""
        got = self.op("add", lane, kind="guide", title="Set it up", steps=[
            {"title": step} if isinstance(step, str) else {"title": f"s{n}", "body": step}
            for n, step in enumerate(steps, 1)], **fields)
        self.assertNotIn("error", got)
        return got["id"], got["steps"]

    def drawn(self, lane="x"):
        (guide,) = [i for i in traystore.board(self.d, self.at(lane))["items"] if i["kind"] == "guide"]
        return {step["id"]: step for step in guide["steps"]}

    def refused(self, why, do, item, text=None):
        with self.assertRaisesRegex(traystore.Refused, why):
            self.him(do, item, text)

    def test_unsent_words_show_however_many_there_are(self):
        for n in range(traystore.CLOSED_SHOWN + 1):
            item = self.file(f"n{n}")
            traystore.keep_draft(self.d, item, f"w{n}")
            self.op("withdraw", id=item, rev=1, reason="done")
        last = self.file("no words")
        self.op("withdraw", id=last, rev=1, reason="done")
        closed = traystore.board(self.d, self.at())["closed"]
        self.assertEqual([i["draft"] for i in closed][-2:], ["w0", ""])
        self.assertEqual(len(closed), traystore.CLOSED_SHOWN + 2)

    def test_an_old_answer_does_not_come_back_with_an_undone_removal(self):
        draft = lambda i: (self.d.execute("select text from draft where item=?", (i,)).fetchone() or [None])[0]
        item = self.file("Which region?", kind="waiting")
        self.him("answer", item, "eu-west")
        self.op("edit", id=item, rev=self.rev(item), title="Which database name?")
        self.him("remove", item)
        self.him("untick", item)
        self.assertIsNone(draft(item))  # it was about a different question
        self.him("answer", item, "5432")
        self.him("untick", item)
        self.assertEqual(draft(item), "5432")
        traystore.keep_draft(self.d, item, "")  # he clears it
        self.him("remove", item)
        self.him("untick", item)
        self.assertIsNone(draft(item))
        self.him("answer", item, "5433")
        self.him("remove", item)  # and one that stood as he took the item off comes back with it
        self.him("untick", item)
        self.assertEqual(draft(item), "5433")

    def test_choices_nobody_draws_are_refused(self):
        got = self.op("add", kind="waiting", title="Which region?", body={"options": ["eu-west", "us-east"]})
        self.assertIn("options", got["error"])
        self.assertIn("text", got["error"])

    def test_an_edit_with_the_same_words_is_no_answer(self):
        for do in ("problem", "question"):
            with self.subTest(do=do):
                guide, (a, b) = self.guide({"copy": "run x"}, {"needs": [1]})
                self.him(do, a, "bad")
                got = self.op("edit", id=a, rev=self.rev(a), body={"copy": "run x"})
                self.assertIn("reply", got.get("error", ""))
                self.assertIn("reply", self.op("edit", id=a, rev=self.rev(a), waits=True)["note"])
                self.op("reply", id=a, rev=self.rev(a), text="It is right.")
                self.assertEqual(self.op("edit", id=a, rev=self.rev(a), body={"copy": "run x"}), {"id": a, "rev": self.rev(a)})
                self.op("withdraw", id=guide, rev=self.rev(guide), reason="done")

    def test_the_lead_hears_a_question_on_a_step_he_then_ticked(self):
        guide, (a, b) = self.guide("A", "B")
        self.him("question", a, "why?")
        self.him("tick", a)
        self.op("finished", seqs=self.confirm()["seqs"])
        self.op("withdraw", id=guide, rev=self.rev(guide), reason="done")
        self.him("untick", guide)
        self.clock += traystore.GONE + 1
        self.assertIn('"why?"', self.op("turn", "main", lead=True)["alone"])

    def test_a_long_text_beside_add_is_told_where_it_goes(self):
        self.assertIn("body.text", self.op("add", kind="note", title="x", text="y" * 2500)["error"])

    def test_a_field_that_a_change_does_not_take_is_refused(self):
        """Passed over, the session would go on as if he saw it."""
        guide, (a,) = self.guide({"copy": "run x"})
        self.him("problem", a, "bad")
        for action, field, more in (
                ("reply", "body", {"id": a, "text": "Fixed.", "body": {"copy": "run y"}}),
                ("reply", "waits", {"id": a, "text": "Fixed.", "waits": True}),
                ("withdraw", "text", {"id": a, "reason": "done", "text": "Not needed any more."}),
                ("edit", "reason", {"id": a, "title": "B", "reason": "replaced"}),
                ("add", "id", {"id": a, "kind": "step", "title": "B"})):
            with self.subTest(action=action, field=field):
                if action != "add":
                    more["rev"] = self.rev(a)
                self.assertIn(f"{field}: {action} takes", self.op(action, **more).get("error", ""))
        self.assertTrue(self.drawn()[a]["wrong"])

    def test_his_texts_stay_what_they_are_when_the_question_goes(self):
        """Also with a key typed before the Tray had seen that the step asks for nothing any more."""
        guide, (a, b) = self.guide({"ask": "?"}, "B")
        words = lambda: (self.drawn()[a]["draft"], self.drawn()[a]["asides"])
        traystore.keep_draft(self.d, a, "dom_1")
        traystore.keep_draft(self.d, a, "why", "question")
        self.op("edit", id=a, rev=1, body={"text": "x"})
        self.assertEqual(words(), ("dom_1", {"question": "why"}))
        traystore.keep_draft(self.d, a, "why i", "question")
        traystore.keep_draft(self.d, a, "dom_12")
        self.assertEqual(words(), ("dom_12", {"question": "why i"}))
        with self.assertRaises(traystore.Refused):
            traystore.keep_draft(self.d, a, "sk-" + "ant-" + "a1" * 20)
        self.assertEqual(words(), ("", {"question": "why i"}))
        traystore.keep_draft(self.d, a, "dom_1")
        self.him("question", a, "why is that?")
        self.assertEqual(words(), ("dom_1", {}))
        self.op("edit", id=a, rev=self.rev(a), body={"ask": "?"})  # and it is in its field again
        self.assertEqual(words(), ("dom_1", {}))

    def test_the_lead_hears_of_a_pause_that_came_back(self):
        guide, (a, b) = self.guide("A", "B")
        self.him("problem", a, "bad")
        self.op("finished", seqs=self.confirm()["seqs"])
        self.op("withdraw", id=guide, rev=1, reason="done")
        self.him("untick", guide)
        self.assertTrue(self.drawn()[a]["wrong"])
        self.clock += traystore.GONE + 1
        self.assertIn('"bad"', self.op("turn", "main", lead=True)["alone"])

    def test_a_guide_is_filed_whole_or_not_at_all(self):
        guide, steps = self.guide("One", {"ask": "Paste it", "fills": "<id>"}, {"copy": "x <id>", "needs": [1, 2]},
                                  body={"then": "check it"})
        drawn = self.drawn()
        self.assertEqual([*drawn], steps)
        self.assertEqual(drawn[steps[2]]["body"]["needs"], steps[:2])
        for bad, why in (([], "1 to 60"), (["x"], "step 1"), ([{"body": {}}], "step 1"), ("One", "1 to 60"),
                         ([{"title": "a"}] * 61, "1 to 60"), ([{"title": "a", "id": 4}], "step 1"),
                         ([{"title": "a"}, {"title": "b", "body": {"needs": [2]}}], "step 2: needs"),
                         ([{"title": "a"}, {"title": "b", "body": {"needs": ["T1"]}}], "step 2: needs"),
                         ([{"title": "a", "body": {"needs": 1}}], "needs"),
                         ([{"title": "a", "body": {"then": "x"}}], "step 1: body.then"),
                         ([{"title": "a", "waits": 1}], "waits"),
                         ([{"title": "a", "body": {"ask": "?", "fills": "<a>"}}] * 2, "fills")):
            with self.subTest(steps=bad):
                self.assertIn(why, self.op("add", kind="guide", title="x", steps=bad)["error"])
        self.assertIn("steps", self.op("add", kind="step", title="x", steps=[{"title": "a"}])["error"])
        self.assertEqual(self.d.execute("select count(*) from item").fetchone()[0], 4)

    def test_what_the_tray_would_not_draw_is_refused(self):
        guide, (step,) = self.guide("One")
        for kind, parent, body in (("step", None, {"parts": ["a"]}), ("note", None, {"see": "x"}),
                                   ("guide", None, {"text": "x"}), ("step", guide, {"then": "x"}),
                                   ("step", guide, {"parts": ["a", "a"]}), ("step", guide, {"parts": [" "]}),
                                   ("step", guide, {"parts": "a"}), ("step", guide, {"see": ["a"]}),
                                   ("step", guide, {"fills": "<a>"}), ("step", guide, {"ask": "x", "fills": "a"}),
                                   ("step", guide, {"ask": " "}), ("step", guide, {"copy": ""}),
                                   ("step", guide, {"copy": ["", "ls"]}),
                                   ("step", guide, {"ask": "x", "fills": "<$(x)>"})):
            with self.subTest(kind=kind, body=body):
                self.assertIn("body", self.op("add", kind=kind, title="x", parent=parent, body=body)["error"])
        self.assertIn("then", self.op("edit", id=step, rev=1, body={"then": "x"})["error"])
        self.assertIn("kind", self.op("add", kind="note", title="x", parent=guide)["error"])

    def test_a_missed_step_goes_in_the_middle(self):
        guide, (a, b) = self.guide("A", "B")
        add = lambda **where: self.op("add", kind="step", title="new", parent=guide, **where)
        last, middle, first = add()["id"], add(after=a)["id"], add(after=guide)["id"]
        self.assertEqual([*self.drawn()], [first, a, middle, b, last])
        self.assertIn("after", add(after=self.file())["error"])
        self.assertIn("after", self.op("add", kind="step", title="x", after=a)["error"])

    def test_needs_stay_inside_the_guide_and_make_no_circle(self):
        guide, (a, b, c) = self.guide("A", {"needs": [1]}, {"needs": [2]})
        self.assertIn("circle", self.op("edit", id=a, rev=1, body={"needs": [c]})["error"])
        self.assertIn("circle", self.op("edit", id=a, rev=1, body={"needs": [a]})["error"])
        self.assertIn("no step of this guide", self.op("edit", id=a, rev=1, body={"needs": [self.file()]})["error"])
        self.assertEqual(self.rev(a), 1)
        self.assertEqual(self.op("edit", id=c, rev=1, body={"needs": [f"T{a}"]})["rev"], 2)

    def test_an_edit_leaves_the_other_steps_and_parts_alone(self):
        guide, (a, b, c) = self.guide("A", {"parts": ["one", "two", "three"]}, "C")
        self.him("tick", a)
        for part in ("one", "two"):
            traystore.tick_part(self.d, ONE, b, 1, part, True)
        self.assertEqual(self.op("edit", id=b, rev=1, body={"parts": ["one", "2", "three"]})["rev"], 2)
        drawn = self.drawn()
        self.assertEqual([drawn[s]["state"] for s in (a, b, c)], ["ticked", "open", "open"])
        self.assertEqual(drawn[b]["parts"], {"one"})
        self.assertEqual(drawn[b]["was"], {"parts": ["one", "two", "three"]})
        traystore.tick_part(self.d, ONE, b, 2, "one", False)
        self.assertEqual(self.drawn()[b]["parts"], set())
        for part, rev, why in (("two", 2, "isn't there"), ("one", 1, "changed")):
            with self.assertRaisesRegex(traystore.Refused, why):
                traystore.tick_part(self.d, ONE, b, rev, part, True)

    def test_an_edit_of_a_finished_step_keeps_the_parts_it_left_alone(self):
        guide, (a, _) = self.guide({"parts": ["one", "two"]}, "B")
        self.him("tick", a)
        self.op("edit", id=a, rev=2, body={"parts": ["one", "2"]})
        self.assertEqual(self.drawn()[a]["parts"], {"one"})
        self.him("tick", a)
        self.op("edit", id=a, rev=self.rev(a), again="the menu moved")
        self.assertEqual(self.drawn()[a]["parts"], set())  # all of it once more

    def test_again_brings_back_a_finished_step(self):
        guide, (a, b, c) = self.guide("A", {"needs": [1]}, "C")
        self.assertIn("finished", self.op("edit", id=a, rev=1, again="x")["error"])
        self.assertIn("finished", self.op("edit", id=self.file(), rev=1, again="x")["error"])
        self.him("tick", a)
        self.assertEqual(self.op("edit", id=a, rev=2, again="The server was reset.")["rev"], 3)
        self.assertEqual((self.drawn()[a]["state"], self.drawn()[a]["again"]), ("open", "The server was reset."))
        self.refused("waits on step 1", "tick", b)
        self.him("tick", c)
        self.him("tick", a)
        self.him("untick", a)
        self.assertEqual(self.drawn()[a]["again"], "The server was reset.")
        self.him("tick", a)
        self.him("tick", b)
        self.op("edit", id=a, rev=self.rev(a), title="A, new")
        self.assertEqual(self.drawn()[a]["again"], "")  # that was the time before

    def test_looks_wrong_pauses_the_step_and_what_builds_on_it(self):
        guide, (a, b, c, d) = self.guide({"parts": ["p"]}, {"needs": [1]}, {"needs": [2], "ask": "?"}, "D")
        self.him("problem", a, "")
        self.assertTrue(self.drawn()[a]["wrong"])
        self.refused("being checked", "tick", a)
        self.refused("waits on step 1", "tick", b)
        self.refused("waits on step 1", "value", c, "x")
        with self.assertRaisesRegex(traystore.Refused, "being checked"):
            traystore.tick_part(self.d, ONE, a, 2, "p", True)
        self.him("tick", d)  # the control
        ends = (lambda: self.him("fine", a),
                lambda: self.op("reply", id=a, rev=self.rev(a), text="It is right."),
                lambda: self.op("edit", id=a, rev=self.rev(a), title="A, new"))
        for n, end in enumerate(ends):
            with self.subTest(n):
                self.refused("being checked", "tick", a)
                end()
                self.him("tick", a)
                self.him("untick", a)
                self.him("problem", a, "again")
        self.op("withdraw", id=a, rev=self.rev(a), reason="replaced")
        self.him("tick", b)  # what it needed is no longer on the guide

    def test_only_a_wrong_one_can_be_fine(self):
        guide, (a,) = self.guide("A")
        self.refused("nothing to take back", "fine", a)
        self.him("problem", a, "x")
        self.him("fine", a)
        self.refused("nothing to take back", "fine", a)

    def test_who_hears_that_it_is_fine_after_all(self):
        def told(*acts):
            guide, (a, _) = self.guide("A", "B")
            heard = None
            for do in acts:
                if do == "hear":
                    heard = self.confirm()
                elif do == "die":
                    self.op("again", seqs=heard["seqs"])
                else:
                    self.him(do, a, "x" if do in ("problem", "note") else None)
            return self.confirm()["how"]
        self.assertEqual(told("problem", "fine"), "quiet")
        self.assertEqual(told("problem", "hear", "fine"), "wake")
        self.assertEqual(told("problem", "hear", "die", "fine"), "wake")
        self.assertEqual(told("problem", "hear", "problem", "fine"), "wake")
        self.assertEqual(told("problem", "fine", "problem"), "wake")
        self.assertEqual(told("problem", "fine", "note"), "soon")
        self.assertEqual(told("problem", "fine", "tick", "untick"), "quiet")

    def test_it_did_not_work_and_a_question_wake_and_pause_nothing(self):
        guide, (a, b) = self.guide("A", {"needs": [1]})
        for do in ("failed", "question"):
            self.him(do, a, f"{do}?")
            self.assertEqual(self.confirm()["how"], "wake")
            self.assertTrue(self.drawn()[a]["asked"])
            self.op("reply", id=a, rev=self.rev(a), text="Try the other one.")
            self.assertFalse(self.drawn()[a]["asked"])
        self.him("question", a, "Which?")
        self.him("tick", a)
        self.him("tick", b)
        self.assertEqual(self.drawn()[a]["talk"], [("Hayden", "failed?"), ("x", "Try the other one."),
                                                   ("Hayden", "question?"), ("x", "Try the other one."),
                                                   ("Hayden", "Which?")])

    def test_a_reply_goes_on_a_step_of_an_open_guide(self):
        guide, (a,) = self.guide("A")
        for item, why in ((guide, "only a step"), (self.file(), "only a step")):
            self.assertIn(why, self.op("reply", id=item, rev=1, text="x")["error"])
        for bad in ("", "  ", "a\u202e", "x" * 2001, 4):
            self.assertIn("text", self.op("reply", id=a, rev=1, text=bad)["error"])
        self.him("question", a, "why?")
        self.assertIn("now rev 2", self.op("reply", id=a, rev=1, text="x")["error"])
        self.confirm()
        self.op("withdraw", id=guide, rev=1, reason="done")
        self.assertIn("closed", self.op("reply", id=a, rev=self.rev(a), text="x")["error"])

    def test_a_value_finishes_its_step_and_comes_back_whole(self):
        guide, (a, b) = self.guide({"ask": "Paste it", "fills": "<id>"}, {"copy": "run <id>", "needs": [1]})
        self.refused("asks for a value", "tick", a)
        self.refused("no value", "value", a, " \n")
        traystore.keep_draft(self.d, a, "dom_7f")
        self.him("value", a, " dom_7f2c\n")
        step = self.drawn()[a]
        self.assertEqual((step["state"], step["answer"], step["draft"]), ("answered", "dom_7f2c", ""))
        self.assertEqual(self.pending()["how"], "wake")
        self.him("untick", a)
        self.assertEqual(self.pending()["how"], "wake")  # also when no session had heard the value
        step = self.drawn()[a]
        self.assertEqual((step["state"], step["answer"], step["draft"]), ("open", None, "dom_7f2c"))
        self.him("answer", a, "dom_1")  # as a pane from before guides sends it
        self.assertIn("gave the value", self.pending()["text"])
        self.op("edit", id=a, rev=self.rev(a), body={"ask": "Paste the other", "fills": "<id>"})
        self.assertEqual(self.drawn()[a]["draft"], "dom_1")

    def test_a_key_is_never_kept(self):
        guide, (a,) = self.guide({"ask": "Paste the ID"})
        for key in ("sk-" + "ant-" + "a1" * 20, "gh" + "p_" + "A1" * 18, "AK" + "IA" + "ABCDEFGH12345678",
                    "-----BEGIN " + "PRIVATE KEY-----", "s" + "k_live_" + "a1" * 12):
            with self.subTest(key[:6]):
                traystore.keep_draft(self.d, a, "started")
                with self.assertRaisesRegex(traystore.Refused, "never go on the Tray"):
                    traystore.keep_draft(self.d, a, key)
                self.assertEqual(self.drawn()[a]["draft"], "")
                self.refused("never go on the Tray", "value", a, key)
        self.assertEqual(self.d.execute("select count(*) from event where what='value'").fetchone()[0], 0)
        for value in ("dom_7f2c91", "3f1c9a3e-5a52-4d1e-9b0e-0a4c1f6f7f10", "a" * 40, "https://x.example/a?b=1"):
            self.him("value", a, value)
            self.him("untick", a)

    def test_words_for_each_purpose_are_kept_apart(self):
        guide, (a, b) = self.guide({"ask": "?"}, "B")
        words = lambda s: (self.drawn()[s]["draft"], self.drawn()[s]["asides"])
        for text, act in (("dom", ""), ("why do", "question"), ("odd", "problem"), ("why do I", "question")):
            traystore.keep_draft(self.d, a, text, act)
        self.assertEqual(words(a), ("dom", {"question": "why do I", "problem": "odd"}))
        self.him("question", a, "why do I?")
        self.assertEqual(words(a), ("dom", {"problem": "odd"}))
        traystore.keep_draft(self.d, a, "", "problem")
        self.him("value", a, "dom_1")
        self.assertEqual(words(a), ("", {}))

    def test_a_finished_step_stays_until_its_guide_goes(self):
        guide, (a, b, c) = self.guide("A", "B", {"ask": "?"})
        self.him("tick", a)
        self.assertIn(f"withdraw T{guide}", self.op("withdraw", id=a, rev=2, reason="done")["error"])
        self.op("withdraw", id=b, rev=1, reason="replaced")
        self.assertEqual([*self.drawn()], [a, c])
        self.him("value", c, "x")
        self.assertIn("haven't been told", self.op("withdraw", id=guide, rev=1, reason="done")["error"])
        self.confirm()
        self.assertEqual(self.op("withdraw", id=guide, rev=1, reason="done")["closed"], "done")
        self.assertEqual([i["title"] for i in traystore.board(self.d, self.at())["closed"]], ["Set it up", "B"])
        self.assertEqual(self.op("list")["items"], [])
        self.refused("closed with its guide", "untick", a)
        self.assertIn("edit that one first", self.op("edit", id=a, rev=self.rev(a), title="z")["error"])

    def test_a_guide_opens_again_with_its_steps_as_they_were(self):
        def close_mine():
            self.op("withdraw", id=guide, rev=self.rev(guide), reason="done")

        def close_his():
            self.him("remove", guide)

        def open_mine():
            self.op("edit", id=guide, rev=self.rev(guide), title="Again")

        def open_his():
            self.him("untick", guide)
        for close, open_ in ((close_mine, open_his), (close_his, open_his), (close_mine, open_mine),
                             (close_his, open_mine)):
            with self.subTest(close=close.__name__, open=open_.__name__):
                guide, (a, b, c, gone) = self.guide("A", {"ask": "?"}, {"parts": ["p", "q"]}, "D")
                self.him("tick", a)
                self.him("value", b, "dom_1")
                traystore.tick_part(self.d, ONE, c, 1, "p", True)
                self.him("problem", c, "x")
                self.op("withdraw", id=gone, rev=1, reason="replaced")
                self.confirm()
                seen = lambda: [(s["id"], s["state"], s["answer"], s["parts"], s["wrong"])
                                for s in self.drawn().values()]
                was = seen()
                close()
                self.assertEqual([i for i in traystore.board(self.d, self.at())["items"]], [])
                open_()
                self.assertEqual(seen(), was)
                close_mine()
                if self.pending():
                    self.confirm()

    def test_a_guide_itself_is_not_ticked(self):
        guide, (a,) = self.guide("A")
        for do in ("tick", "answer", "value", "problem", "failed"):
            self.refused("one of its steps", do, guide, "x")
        self.refused("goes with its guide", "remove", a)

    def test_a_step_that_fills_a_command_cannot_just_go(self):
        guide, (a, b) = self.guide({"ask": "?", "fills": "<id>"}, {"copy": ["ls", "run <id>"]})
        for request in ({"action": "withdraw", "reason": "replaced"}, {"action": "edit", "body": {"ask": "?"}}):
            self.assertIn(f"T{b} has <id> in a command", self.op(**request, id=a, rev=1)["error"])
        self.op("edit", id=b, rev=1, body={"copy": "ls"})
        self.assertEqual(self.op("withdraw", id=a, rev=1, reason="replaced")["closed"], "replaced")

    def test_the_list_has_one_entry_per_guide_and_the_steps_he_acted_on(self):
        self.file("Before")
        guide, (a, b, c, d) = self.guide("A", "B", "C", "D")
        self.file("After")
        self.him("tick", a)
        self.him("question", c, "why?")
        self.op("edit", id=d, rev=1, waits=True)
        items = self.op("list")["items"]
        self.assertEqual([(i["title"], i.get("guide"), i.get("step"), i.get("done")) for i in items],
                         [("Before", None, None, None), ("Set it up", None, None, "1 of 4 done"), ("A", guide, 1, None),
                          ("C", guide, 3, None), ("D", guide, 4, None), ("After", None, None, None)])
        self.assertEqual([i["for_him"] for i in items], [True, True, False, False, True, True])
        self.assertEqual([i.get("unanswered") for i in items], [None, None, False, True, False, None])
        shown = self.op("show", id=guide)
        self.assertEqual([(s["step"], s["title"], s["state"]) for s in shown["steps"]],
                         [(1, "A", "ticked"), (2, "B", "open"), (3, "C", "open"), (4, "D", "open")])
        self.assertEqual(self.op("show", id=c)["talk"], ["Hayden: why?"])

    def test_a_guide_is_for_him_while_he_can_do_a_step_of_it(self):
        guide, (a, b) = self.guide("A", {"needs": [1]})
        for_him = lambda: self.op("list")["items"][0]["for_him"]
        self.assertTrue(for_him())
        self.him("problem", a, "x")
        self.assertFalse(for_him())
        self.him("fine", a)
        self.him("tick", a)
        self.assertTrue(for_him())
        self.him("tick", b)
        self.assertFalse(for_him())

    def test_taking_a_withdrawal_back_leaves_a_guide_that_fits_together(self):
        guide, (a, c) = self.guide({"ask": "?", "fills": "<d>"}, "C")
        self.op("withdraw", id=a, rev=1, reason="replaced")
        b = self.op("add", kind="step", title="B", parent=guide, body={"ask": "?", "fills": "<d>"})["id"]
        self.op("edit", id=c, rev=1, body={"copy": "ping <d>"})
        self.refused("fits there no more", "untick", a)
        self.him("problem", c, "x")
        self.assertIn("rev", self.op("reply", id=c, rev=self.rev(c), text="ok"))
        for step in (c, b):
            self.op("withdraw", id=step, rev=self.rev(step), reason="replaced")
        self.refused("fits there no more", "untick", c)  # nothing would fill its command
        self.him("untick", b)
        self.him("untick", c)

    def test_no_more_steps_come_back_than_a_guide_holds(self):
        guide, steps = self.guide(*["s"] * traystore.STEPS_MAX)
        self.op("withdraw", id=steps[0], rev=1, reason="replaced")
        self.op("add", kind="step", title="One more", parent=guide)
        self.refused("fits there no more", "untick", steps[0])

    def test_a_session_is_told_of_a_name_that_no_step_fills(self):
        got = self.op("add", kind="guide", title="g", steps=[
            {"title": "A", "body": {"ask": "?", "fills": "<domain>"}},
            {"title": "B", "body": {"copy": ["ping <domain>", "curl <domian>/x"]}}])
        b = got["steps"][1]
        self.assertIn(f"T{b} has <domian>", got["note"])
        self.assertNotIn("<domain>", got["note"])
        self.assertNotIn("note", self.op("edit", id=b, rev=1, body={"copy": "ping <domain>"}))
        got = self.op("add", kind="step", title="C", parent=got["id"], body={"copy": "<div>"})
        self.assertIn(f"T{got['id']} has <div>", got["note"])

    def test_a_guide_with_no_steps_is_nothing_for_him(self):
        self.op("add", kind="guide", title="g")
        item, = self.op("list")["items"]
        self.assertEqual((item["for_him"], item["done"]), (False, "0 of 0 done"))

    def test_the_lead_hears_what_a_closing_lane_never_answered(self):
        guide, (a, b, c) = self.guide("A", "B", "C")
        self.him("problem", a, "bad")
        self.him("question", b, "why?")
        self.him("question", c, "and this?")
        self.op("reply", id=c, rev=self.rev(c), text="so")
        marks = self.confirm()["seqs"]
        self.op("finished", seqs=marks)
        traystore.give_to_lead(self.d, ONE, "x")
        got = self.pending("main")
        self.assertEqual(got["how"], "wake")
        self.assertIn('it\'s wrong: "bad"', got["text"])
        self.assertIn('asks: "why?"', got["text"])
        self.assertNotIn("and this?", got["text"])
        self.confirm("main")  # the lead's session heard it and died
        traystore.leave(self.d, f"{ONE}/main", f"{ONE} main")
        got = self.pending("main", session="the next")
        self.assertEqual(got["how"], "wake")
        self.assertIn('asks: "why?"', got["text"])

    def test_a_value_he_takes_back_outlives_a_question_he_was_writing(self):
        guide, (a,) = self.guide({"ask": "?"})
        draft = lambda: self.d.execute("select text from draft where item=?", (a,)).fetchone()[0]
        for undo in (lambda: self.him("untick", a), lambda: self.op("edit", id=a, rev=self.rev(a), body={"ask": "??"})):
            self.him("value", a, "dom_1")
            traystore.keep_draft(self.d, a, "is this", "question")
            undo()
            self.assertEqual((draft(), self.drawn()[a]["asides"]), ("dom_1", {"question": "is this"}))
            self.him("question", a, "is this right?")
            self.assertEqual((draft(), self.drawn()[a]["asides"]), ("dom_1", {}))

    def test_a_key_is_no_answer_on_a_loose_item_either(self):
        item, key = self.file("The project's id", kind="waiting"), "gh" + "p_" + "A1" * 18
        for keep in (lambda: traystore.keep_draft(self.d, item, key), lambda: self.him("answer", item, key)):
            with self.assertRaisesRegex(traystore.Refused, "looks like a key"):
                keep()
        self.assertNotIn(key, "\n".join(self.d.iterdump()))

    def test_a_session_hears_that_it_withdrew_the_last_open_step(self):
        guide, (a, b, c) = self.guide("A", "B", "C")
        self.him("tick", a)
        self.assertNotIn("note", self.op("withdraw", id=b, rev=1, reason="replaced"))
        self.assertIn(f"Every step of T{guide} is done", self.op("withdraw", id=c, rev=1, reason="replaced")["note"])
        guide, (a,) = self.guide("A")
        self.assertIn(f"T{guide} has no steps left", self.op("withdraw", id=a, rev=1, reason="replaced")["note"])

    def test_a_withdrawn_step_comes_back_with_other_details(self):
        guide, (a, c) = self.guide({"ask": "?", "fills": "<d>"}, "C")
        self.op("withdraw", id=a, rev=1, reason="replaced")
        self.op("add", kind="step", title="B", parent=guide, body={"ask": "?", "fills": "<d>"})
        self.op("edit", id=c, rev=1, body={"copy": "ping <d>"})
        self.assertEqual(self.op("edit", id=a, rev=self.rev(a), body={"text": "x"})["id"], a)

    def test_looking_for_news_costs_nothing_for_what_a_lane_closed(self):
        def queries():
            seen = []
            self.d.set_trace_callback(seen.append)
            self.assertEqual(traystore.waits_for(self.d, f"{ONE}/x"), [])
            self.d.set_trace_callback(None)
            return len(seen)
        before = queries()
        guide, _ = self.guide(*"ABCDEFGHIJ")
        self.op("withdraw", id=guide, rev=1, reason="done")
        self.assertEqual(queries(), before)

    def test_a_step_is_for_him_by_itself_only_where_the_session_stops_for_it(self):
        guide, (a, b) = self.guide("A", {"needs": [1]})
        self.op("edit", id=b, rev=1, waits=True)
        step = lambda: self.op("list")["items"][-1]
        self.assertEqual((step()["id"], step()["for_him"]), (b, True))
        self.him("problem", a, "x")
        self.assertEqual((step()["id"], step()["for_him"]), (b, False))  # paused: the session's turn
        self.him("fine", a)
        self.him("tick", a)
        self.op("edit", id=a, rev=self.rev(a), again="reset")
        self.assertEqual((step()["id"], step()["for_him"]), (b, True))  # his turn: a first, then b
        self.him("tick", a)
        self.him("tick", b)
        self.assertEqual((step()["id"], step()["for_him"]), (b, False))

    def test_a_new_session_hears_of_the_steps_again_once_all_are_done(self):
        guide, (a, b) = self.guide({"ask": "?"}, "B")

        def next_session(name):
            self.op("finished", seqs=self.confirm()["seqs"]) if self.pending() else None
            self.clock += traystore.LEASE + 1
            told = self.pending(session=name)
            self.clock += traystore.LEASE + 1
            return told
        self.him("value", a, "dom_1")
        self.assertIsNone(next_session("two"))
        self.him("tick", b)
        told = next_session("three")
        self.assertEqual(told["how"], "wake")
        for words in ('"dom_1"', "Hayden ticked it", f"Every step of T{guide} is done."):
            self.assertIn(words, told["text"])

    def test_a_value_alone_is_told_to_the_next_session(self):
        item = self.file(kind="waiting")
        self.him("value", item, "dom_1")
        self.op("finished", seqs=self.confirm()["seqs"])
        self.clock += traystore.LEASE + 1
        self.assertIn('"dom_1"', self.pending(session="next")["text"])

    def test_a_guide_is_new_to_him_again_when_a_step_changed(self):
        guide, (a, b) = self.guide("A", "B")
        new = lambda: next(i for i in traystore.board(self.d, self.at())["items"] if i["id"] == guide)["new"]
        self.assertTrue(new())
        changes = (lambda: self.op("edit", id=b, rev=self.rev(b), title="B2"),
                   lambda: self.op("reply", id=b, rev=self.rev(b), text="So."),
                   lambda: self.op("add", kind="step", title="C", parent=guide))
        for n, change in enumerate(changes):
            traystore.opened(self.d, ONE, guide, self.rev(guide))
            self.assertFalse(new())
            change()
            self.assertTrue(new(), n)
        self.him("tick", a)
        self.assertFalse(new())

    def test_a_closing_lane_hands_a_guide_over_as_one(self):
        guide, (a, b) = self.guide("A", "B")
        self.him("tick", a)
        self.op("finished", seqs=self.confirm()["seqs"])
        self.assertEqual(traystore.give_to_lead(self.d, ONE, "x"), 1)
        told = self.pending("main")
        self.assertEqual(told["text"], f'- T{guide} (rev 1, lead) "Set it up": x handed it over: "open, 1 of 2 done"')
        self.assertEqual([*self.drawn("main")], [a, b])

    def test_the_lead_hears_of_steps_in_a_lane_with_nobody_there(self):
        guide, (a, b) = self.guide("A", "B")
        self.him("question", b, "why?")
        self.clock += traystore.GONE + 1
        alone = lambda: self.op("turn", "main", lead=True)["alone"].splitlines()
        self.assertEqual(alone(), [f'- T{b} (rev 2, x, a step of T{guide}) "B": Hayden asks: "why?"'])
        self.him("remove", guide)
        self.assertEqual(len(alone()), 1)
        self.him("untick", guide)
        self.assertIn('"why?"', "".join(alone()))

    def test_the_lead_hears_what_a_lane_with_nobody_there_never_answered(self):
        for do in ("problem", "question", "failed"):
            with self.subTest(do=do):
                guide, (a, b) = self.guide("A", "B")
                self.him(do, a, "bad")
                self.op("finished", seqs=self.confirm()["seqs"])
                self.clock += traystore.GONE + 1
                alone = lambda: self.op("turn", "main", lead=True)["alone"]
                self.assertIn('"bad"', alone())
                self.op("reply", id=a, rev=self.rev(a), text="ok")
                self.clock += traystore.GONE + 1
                self.assertEqual(alone(), "")
                self.op("withdraw", id=guide, rev=self.rev(guide), reason="done")

    def test_a_closing_lane_hands_over_the_values_he_gave(self):
        guide, (a, b) = self.guide({"ask": "?"}, "B")
        self.him("value", a, "dom_1")
        self.op("finished", seqs=self.confirm()["seqs"])
        traystore.give_to_lead(self.d, ONE, "x")
        self.assertIn(f"open, 1 of 2 done, T{a} answered dom_1", self.pending("main")["text"])

    def test_a_closed_guide_still_says_how_far_he_was(self):
        guide, (a, b, c) = self.guide({"ask": "?"}, "B", "C")
        self.him("value", a, "dom_1")
        self.op("withdraw", id=c, rev=1, reason="no longer applies")
        self.him("remove", guide)
        item = self.op("list")["items"][-1]
        self.assertEqual((item["id"], item["done"]), (guide, "1 of 2 done"))
        steps = self.op("show", id=guide)["steps"]
        self.assertEqual([(s["id"], s["state"], s["answer"]) for s in steps], [(a, "answered", "dom_1"), (b, "open", None)])

    def test_a_value_does_not_come_back_where_none_is_asked_for(self):
        guide, (a, b) = self.guide({"ask": "?"}, "B")
        self.him("value", a, "dom_1")
        self.op("edit", id=a, rev=self.rev(a), body={"text": "x"})
        self.assertEqual(self.drawn()[a]["draft"], "")
        self.him("note", a, "ok")
        self.assertEqual(self.drawn()[a]["draft"], "")
        self.op("edit", id=a, rev=self.rev(a), body={"ask": "again?"})
        self.him("value", a, "dom_2")
        self.op("edit", id=a, rev=self.rev(a), body={"ask": "and now?"})
        self.assertEqual(self.drawn()[a]["draft"], "dom_2")

    def test_taking_a_guide_off_wakes_a_session_that_stops_for_a_step_of_it(self):
        guide, (a, b, c) = self.guide("A", "B", "C")
        self.him("tick", a)
        self.op("edit", id=b, rev=1, waits=True)
        self.op("edit", id=a, rev=self.rev(a), waits=True)  # done, so nothing waits for it any more
        self.confirm()
        self.him("remove", guide)
        told = self.pending()
        self.assertEqual(told["how"], "wake")
        self.assertIn(f"T{b}, which you stop for, went with T{guide}.", told["text"])
        self.assertNotIn(f"T{a}, ", told["text"])
        self.him("untick", guide)
        self.op("edit", id=b, rev=self.rev(b), waits=False)
        self.confirm()
        self.him("remove", guide)
        self.assertEqual(self.pending()["how"], "soon")

    def test_the_lead_hears_of_a_question_on_a_guide_that_was_opened_again(self):
        guide, (a, b) = self.guide("A", "B")
        self.him("question", b, "why?")
        self.him("remove", guide)
        self.op("finished", seqs=self.confirm()["seqs"])
        self.op("edit", id=guide, rev=self.rev(guide), title="Again")
        self.clock += traystore.GONE + 1
        self.assertIn('"why?"', self.op("turn", "main", lead=True)["alone"])

    def test_an_edit_that_leaves_an_item_closed_says_so(self):
        guide, (a,) = self.guide("A")
        loose = self.file()
        for item in (guide, loose):
            self.op("withdraw", id=item, rev=1, reason="done")
            for same in ({"title": self.d.execute("select title from item where id=?", (item,)).fetchone()[0]}, {"waits": True}):
                self.assertIn("still closed", self.op("edit", id=item, rev=2, **same)["error"])
        self.assertEqual(self.op("edit", id=guide, rev=2, title="Again")["rev"], 3)
        self.assertEqual(self.drawn()[a]["state"], "open")

    def test_a_value_goes_only_where_one_is_asked_for(self):
        """One he was typing when the session took the question away is no sign that he did the step."""
        guide, (a, b) = self.guide({"ask": "?"}, {"needs": [1]})
        self.op("edit", id=a, rev=1, body={"text": "Click Deploy"})
        for do in ("value", "answer"):
            self.refused("asks for no value", do, a, "dom_1")
        self.assertEqual(self.drawn()[a]["state"], "open")
        self.him("tick", a)

    def test_the_plugin_knows_every_detail_by_name(self):
        """It refuses one that is given beside body, which the store would never hear of."""
        with open(os.path.join(REPO, "skills", "tray", "hooks", "words.ts"), encoding="utf-8") as f:
            named = re.search(r"DETAILS = \[(.*?)\]", f.read(), re.DOTALL)[1]
        self.assertEqual({*re.findall(r"'(\w+)'", named)},
                         {*traystore.BODY_KEYS, *traystore.STEP_KEYS, *traystore.GUIDE_KEYS} - {"text"})

    def test_no_field_is_dropped_without_a_word(self):
        guide, (a, b) = self.guide("A", "B")
        loose = self.file()
        self.assertIn("body", self.op("add", kind="note", title="x", text="postgres")["error"])
        for item, field in ((loose, {"parent": guide}), (loose, {"kind": "note"})):
            self.assertIn([*field][0], self.op("edit", id=item, rev=1, title="other", **field)["error"])
        self.assertEqual(self.op("edit", id=a, rev=1, title="other", kind="step", parent=guide)["rev"], 2)

    def test_an_edit_says_which_fields_it_does_not_take(self):
        guide, (a, b) = self.guide("A", "B")
        for item, field in ((b, {"after": guide}), (guide, {"steps": [{"title": "new"}]}), (a, {"text": "x"})):
            with self.subTest(field=field):
                self.assertIn(f"{[*field][0]}:", self.op("edit", id=item, rev=1, title="other", **field)["error"])
                self.assertEqual(self.rev(item), 1)

    def test_a_badly_typed_field_is_refused_with_what_it_takes(self):
        guide, (a,) = self.guide("A")
        for body in ({"stop": ["a", "b"]}, {"ask": 4}, {"parts": 4}, {"copy": [4]}, {"strange": "x"}, ["x"]):
            with self.subTest(body=body):
                why = self.op("edit", id=a, rev=1, body=body)["error"]
                for name in ("stop", "see", "ask", "fills", "needs", "parts"):
                    self.assertIn(name, why)

    def test_words_he_typed_on_a_step_stay_when_its_guide_goes(self):
        guide, (a, b) = self.guide("A", "B")
        traystore.keep_draft(self.d, a, "wait", "question")
        self.op("withdraw", id=guide, rev=1, reason="done")
        self.assertEqual([i["title"] for i in traystore.board(self.d, self.at())["closed"]], ["A", "Set it up"])


class HisActs(Store):
    def test_he_never_acts_on_words_he_has_not_seen(self):
        item = self.file("cat a.sql")
        self.op("edit", id=item, rev=1, title="cat b.sql")
        with self.assertRaisesRegex(traystore.Refused, "changed since"):
            self.him("tick", item, rev=1)
        self.assertEqual(self.him("tick", item), {"ok": 1})  # the control

    def test_a_session_cannot_change_an_item_over_his_act(self):
        for do in ("tick", "answer", "note", "problem", "question", "value"):
            item = self.file(kind="question")
            self.him(do, item, "x")
            for request in ({"action": "edit", "title": "z"},
                            {"action": "withdraw", "reason": "replaced"}):
                with self.subTest(do=do, **request):
                    self.assertIn("now rev 2", self.op(**request, id=item, rev=1)["error"])

    def test_which_acts_an_item_takes(self):
        item = self.file()
        with self.assertRaisesRegex(traystore.Refused, "nothing to take back"):
            self.him("untick", item)
        with self.assertRaisesRegex(traystore.Refused, "no such act"):
            self.him("closed", item)
        self.him("answer", item, "Tabs")
        with self.assertRaisesRegex(traystore.Refused, "already"):
            self.him("tick", item)  # it would wipe his answer
        self.assertEqual(self.op("list")["items"][0]["answer"], "Tabs")
        self.op("withdraw", id=item, rev=2, reason="done")
        with self.assertRaisesRegex(traystore.Refused, "closed"):
            self.him("note", item, "x")
        self.him("untick", item)
        self.assertEqual(self.op("list")["items"][0]["state"], "open")

    def test_new_words_open_the_item_again_and_other_edits_do_not(self):
        item = self.file(body={"copy": "v1"})
        self.him("answer", item, "Tabs")
        self.assertEqual(self.op("edit", id=item, rev=2, waits=True, title="Run it",
                                 body={"copy": "v1"}), {"id": item, "rev": 2})
        self.assertEqual(self.op("list")["items"][0]["state"], "answered")
        self.assertEqual(self.op("edit", id=item, rev=2, body={"copy": "v2"})["rev"], 3)
        now = self.op("show", id=item)
        self.assertEqual((now["state"], now["answer"]), ("open", None))
        self.assertEqual(now["he_said"], ["Hayden answered: Tabs"])  # still there to read

    def test_the_list_carries_what_he_said_about_the_present_text(self):
        item = self.file()
        self.him("problem", item, "old menu")
        self.assertEqual(self.op("list")["items"][0]["he_said"], ["Hayden says it's wrong: old menu"])
        self.op("edit", id=item, rev=2, title="Use the new menu")
        self.assertEqual(self.op("list")["items"][0]["he_said"], [])

    def test_a_failed_act_leaves_nothing_half_done(self):
        item = self.file()
        with mock.patch.object(traystore, "add_event", side_effect=OSError), \
                self.assertRaises(OSError):
            self.him("tick", item)
        self.assertEqual((self.rev(item), self.op("list")["items"][0]["state"]), (1, "open"))


class NotForTheTray(Store):
    """He takes an item off because it doesn't belong there."""

    def test_it_closes_with_a_reason_of_its_own_and_can_be_taken_back(self):
        item = self.file()
        self.him("remove", item)
        self.assertEqual([(i["state"], i["reason"]) for i in self.op("list")["items"]],
                         [("closed", "not for the Tray")])  # until a turn has ended on it
        row = self.d.execute("select state, reason from item where id=?", (item,)).fetchone()
        self.assertEqual(tuple(row), ("closed", "not for the Tray"))
        with self.assertRaisesRegex(traystore.Refused, "closed"):
            self.him("remove", item)
        self.him("untick", item)
        self.assertEqual([i["id"] for i in self.op("list")["items"]], [item])

    def test_the_session_hears_it_and_wakes_only_if_it_stopped_for_the_item(self):
        self.him("remove", self.file("Loose"))
        told = self.pending()
        self.assertEqual(told["how"], "soon")
        self.assertIn("took it off the Tray", told["text"])
        self.him("remove", self.file("Needed", waits=True))
        self.assertEqual(self.pending()["how"], "wake")

    def test_taking_back_one_it_never_heard_of_wakes_nobody(self):
        for waits in (False, True):
            for acts in (["remove"], ["tick", "remove"], ["remove", "untick", "remove"]):
                with self.subTest(waits=waits, acts=acts):
                    item = self.file(waits=waits)
                    for do in [*acts, "untick"]:
                        self.him(do, item)
                    self.assertEqual(self.pending()["how"], "quiet")
                    self.confirm()

    def test_an_act_after_one_he_took_back_counts_as_the_first(self):
        for waits, acts, how in ((False, ["tick", "untick", "tick"], "soon"),
                                 (False, ["remove", "untick", "remove"], "soon"),
                                 (False, ["tick", "untick", "note", "tick"], "soon"),
                                 (True, ["tick", "untick", "tick"], "wake"),
                                 (True, ["tick", "untick", "remove"], "wake")):
            with self.subTest(waits=waits, acts=acts):
                item = self.file(waits=waits)
                for do in acts:
                    self.him(do, item, "look" if do == "note" else None)
                self.assertEqual(self.pending()["how"], how)
                self.confirm()

    def test_a_slip_taken_back_beside_an_unheard_note_leaves_only_the_note(self):
        for acts in (["note", "tick", "untick"], ["note", "remove", "untick"], ["tick", "note", "untick"],
                     ["tick", "untick", "note"]):
            with self.subTest(acts=acts):
                item = self.file(waits=True)
                for do in acts:
                    self.him(do, item, "look" if do == "note" else None)
                told = self.pending()
                self.assertEqual(told["how"], "soon")
                self.assertIn("look", told["text"])
                self.confirm()
        self.op("edit", id=(item := self.file()), rev=1, title="New")
        self.him("note", item, "look")
        self.him("tick", item)
        self.op("withdraw", id=item, rev=self.rev(item), reason="done")
        self.him("untick", item)  # that isn't a slip: it has closed the item
        self.assertEqual(self.pending()["how"], "wake")

    def test_taking_back_one_it_heard_of_or_closed_itself_wakes_it(self):
        heard, shut = self.file("HEARD"), self.file("SHUT")
        self.him("remove", heard)
        self.confirm()
        self.him("untick", heard)
        self.assertEqual(self.pending()["how"], "wake")
        self.confirm()
        ticked = self.file("TICKED")
        self.him("tick", ticked)
        self.confirm()
        self.him("remove", ticked)
        self.him("untick", ticked)
        self.assertEqual(self.pending()["how"], "wake")  # it knows the tick
        self.confirm()
        self.him("remove", shut)
        self.him("untick", shut)
        self.op("withdraw", id=shut, rev=self.rev(shut), reason="done")
        self.him("untick", shut)
        self.assertEqual(self.pending()["how"], "wake")

    def test_a_claude_cannot_give_that_reason(self):
        self.assertIn("reason", self.op("withdraw", id=self.file(), rev=1,
                                        reason="not for the Tray")["error"])


class ThePane(Store):
    """What the pane reads and leaves in the store."""

    def board(self, lane="x", key=ONE):
        return traystore.board(self.d, self.at(lane, key))

    def show(self, shown, lane="x", pane="%7", beside="%1", is_first=False):
        return traystore.pane_beat(self.d, f"{ONE}/{lane}", pane, beside, shown, is_first)

    def test_a_lanes_board(self):
        first = self.file("Run it", waits=True, body={"text": "now", "copy": "ls"})
        self.file("A freeze", kind="note")
        done = self.file("Done")
        self.him("tick", done)
        self.file("Elsewhere", lane="y")
        got = self.board()
        self.assertEqual((got["lane"], got["lanes"], got["closed"]), ("x", [], []))
        self.assertEqual([(i["title"], i["kind"], i["state"], i["waits"]) for i in got["items"]],
                         [("Run it", "step", "open", True), ("A freeze", "note", "open", False),
                          ("Done", "step", "ticked", False)])
        self.assertEqual((got["items"][0]["id"], got["items"][0]["body"], got["items"][0]["rev"]),
                         (first, {"text": "now", "copy": "ls"}, 1))

    def test_the_leads_board_has_its_lanes_and_no_other_repos(self):
        self.file("Mine", lane="main")
        self.file("Of x")
        self.file("Of y", lane="y")
        self.file("Not here", key=TWO)
        got = self.board("main")
        self.assertEqual([i["title"] for i in got["items"]], ["Mine"])
        self.assertEqual([(l["lane"], [i["title"] for i in l["items"]]) for l in got["lanes"]],
                         [("x", ["Of x"]), ("y", ["Of y"])])

    def test_an_item_is_new_until_he_opens_it_or_acts_on_it_and_again_with_new_words(self):
        item, other = self.file("One"), self.file("Two")
        new = lambda: [i["new"] for i in self.board()["items"]]
        self.assertEqual(new(), [True, True])
        traystore.opened(self.d, ONE, item, 1)
        self.him("tick", other)
        self.assertEqual(new(), [False, False])
        self.op("edit", id=item, rev=self.rev(item), waits=True)
        self.assertEqual(new(), [False, False])
        self.op("edit", id=item, rev=self.rev(item), title="One, changed")
        self.assertEqual(new(), [True, False])

    def test_opening_tells_the_session_nothing(self):
        item = self.file()
        traystore.opened(self.d, ONE, item, 1)
        traystore.opened(self.d, TWO, item, 1)  # not that repo's: nothing happens
        self.assertIsNone(self.pending())
        self.assertEqual(self.rev(item), 1)

    def test_what_he_typed_is_kept_until_it_is_sent_and_tells_nobody(self):
        item, other = self.file("One", kind="waiting"), self.file("Two")
        drafts = lambda: [i["draft"] for i in self.board()["items"]]
        self.assertEqual(drafts(), ["", ""])
        traystore.keep_draft(self.d, item, "the cust")
        traystore.keep_draft(self.d, item, "the customer's")
        traystore.keep_draft(self.d, other, "x")
        traystore.keep_draft(self.d, other, "")
        self.assertEqual(drafts(), ["the customer's", ""])
        self.assertIsNone(self.pending())
        self.op("withdraw", id=item, rev=1, reason="replaced")
        self.assertEqual(self.board()["closed"][0]["draft"], "the customer's")
        self.him("untick", item)
        self.assertEqual(drafts(), ["the customer's", ""])
        self.him("answer", item, "the customer's")
        self.assertEqual(drafts(), ["", ""])

    def test_the_lead_keeps_what_he_did_there_on_a_lanes_item_that_closed(self):
        ticked, typed, theirs = self.file("Ticked"), self.file("Typed on"), self.file("Not his")
        self.him("tick", ticked)
        traystore.keep_draft(self.d, typed, "wait")
        for item in (ticked, typed, theirs):
            self.op("withdraw", id=item, rev=self.rev(item), reason="done")
        self.assertEqual({i["title"] for i in self.board("main")["closed"]}, {"Ticked", "Typed on"})
        self.assertEqual(self.board("y")["closed"], [])
        self.file("Other repo", key=TWO)
        self.assertEqual(self.board("main", TWO)["closed"], [])

    def test_unsent_words_stay_whatever_closed_since(self):
        item = self.file("Typed on")
        traystore.keep_draft(self.d, item, "wait")
        for number in (item, *(self.file(f"n{n}") for n in range(traystore.CLOSED_SHOWN + 2))):
            self.op("withdraw", id=number, rev=1, reason="done")
        self.d.execute("update event set t=t-? where item=?", (traystore.RECENT + 9, item))
        self.assertIn("wait", [i["draft"] for i in self.board()["closed"]])

    def test_the_latest_act_is_the_one_with_the_highest_seq(self):
        one, two = self.file("One"), self.file("Two")
        self.him("tick", two)
        self.him("tick", one)
        self.assertEqual([i["id"] for i in sorted(self.board()["items"], key=lambda i: i["seq"])],
                         [two, one])

    def test_recently_closed_newest_first_with_a_limit(self):
        for n in range(traystore.CLOSED_SHOWN + 2):
            item = self.file(f"n{n}")
            self.op("withdraw", id=item, rev=1, reason="done")
        old = self.file("old")
        self.op("withdraw", id=old, rev=1, reason="done")
        self.d.execute("update event set t=t-? where item=?", (traystore.RECENT + 9, old))
        got = self.board()["closed"]
        self.assertEqual(len(got), traystore.CLOSED_SHOWN)
        self.assertEqual((got[0]["title"], got[0]["reason"]),
                         (f"n{traystore.CLOSED_SHOWN + 1}", "done"))

    def test_the_board_says_that_the_session_has_stopped(self):
        self.pending()
        self.assertEqual(self.board()["stopped"], "no")
        for why in ("esc", "error", "plan"):
            self.assertEqual(self.op("state", stopped=why), {"ok": 1})
            self.assertEqual(self.board()["stopped"], why)
            self.assertEqual(traystore.planning(self.d, self.at()), {"x"} if why == "plan" else set())
        self.op("state", stopped="no")
        self.assertEqual(self.board()["stopped"], "no")

    def test_the_next_session_has_not_stopped_and_a_second_one_cannot_say_so(self):
        self.pending(session="one")
        self.op("state", session="one", stopped="esc")
        self.assertEqual(self.op("state", session="two", stopped="no"), {"reader": False})
        self.assertEqual(self.board()["stopped"], "esc")
        traystore.leave(self.d, f"{ONE}/x", "one")
        self.pending(session="two")
        self.assertEqual(self.board()["stopped"], "no")

    def test_whether_a_session_is_there(self):
        self.assertFalse(self.board()["attended"])
        self.pending()
        self.assertTrue(self.board()["attended"])
        self.clock += traystore.LEASE + 1
        self.assertFalse(self.board()["attended"])

    def test_what_he_can_see(self):
        seen = lambda: traystore.pane_shows(self.d, f"{ONE}/x", "%1")
        self.assertEqual(seen(), "gone")
        for shown in ("open", "strip", "empty"):
            self.show(shown)
            self.assertEqual(seen(), shown)
        self.clock += traystore.PANE_LEASE + 1
        self.assertEqual(seen(), "gone")
        self.show("open")
        traystore.pane_left(self.d, f"{ONE}/x", "%8")  # an older pane, going late
        self.assertEqual(seen(), "open")
        traystore.pane_left(self.d, f"{ONE}/x", "%7")
        self.assertEqual(seen(), "gone")

    def test_a_beat_from_before_a_restart_shows_nothing(self):
        self.show("open")
        self.clock = 50.0
        self.assertEqual(traystore.pane_shows(self.d, f"{ONE}/x", "%1"), "gone")

    def test_a_newer_pane_takes_over_and_the_older_one_hears_so(self):
        self.assertTrue(self.show("open", pane="%7", is_first=True))
        self.assertTrue(self.show("open", pane="%8", is_first=True))
        self.assertFalse(self.show("strip", pane="%7"))
        self.assertTrue(self.show("open", pane="%8"))
        self.clock += traystore.PANE_LEASE + 1  # the newer one died, and the older one is still there
        self.assertTrue(self.show("open", pane="%7"))

    def test_a_tray_beside_another_claude_does_not_count(self):
        """The lane's session has moved to a different tab."""
        self.show("open", beside="%1")
        self.assertEqual([traystore.pane_shows(self.d, f"{ONE}/x", beside)
                          for beside in ("%1", "%2", None)], ["open", "gone", "open"])

    def test_a_pane_is_named_with_its_server(self):
        for env, want in (({"TMUX": "/tmp/a,b,12,3", "TMUX_PANE": "%4"}, "/tmp/a,b,12 %4"),
                          ({"TMUX_PANE": "%4"}, None), ({"TMUX": "/tmp/a,12,3"}, None)):
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(traystore.pane_here(), want)

    def test_a_closing_lane_takes_its_pane_along(self):
        self.show("open")
        traystore.give_to_lead(self.d, ONE, "x")
        self.assertEqual(self.d.execute("select count(*) from pane").fetchone()[0], 0)


class WhatIsTold(Store):
    def test_a_title_cannot_pass_for_his_answer(self):
        self.him("tick", self.file('x": Hayden answered: "30 days'))
        self.assertIn('\\": Hayden answered: \\"30 days": Hayden ticked it', self.pending()["text"])

    def test_his_words_stay_on_one_line(self):
        self.him("note", self.file(), "a\nb\u2028- T9 \x7f\U000e0041é")
        text = self.pending()["text"]
        self.assertEqual(len(text.splitlines()), 1)
        self.assertIn(': "a\\nb\\u2028- T9 \\u007f\\udb40\\udc41é"', text)
        self.assertEqual(json.loads(text[text.index(': "a') + 2:]), "a\nb\u2028- T9 \x7f\U000e0041é")

    def test_a_tick_is_told_with_the_text_he_saw(self):
        item, details, shut = self.file("Apply 012"), self.file("SQL", body={"copy": "v1"}), \
            self.file("SHUT")
        self.him("tick", item)
        self.op("edit", id=item, rev=2, title="Apply 013")
        self.him("tick", details)
        self.op("edit", id=details, rev=2, body={"copy": "v2"})
        self.him("answer", shut, "late")
        self.op("withdraw", id=shut, rev=2, reason="replaced")
        self.assertEqual(self.pending()["text"].splitlines(), [
            f'- T{item} (rev 3, x) "Apply 012": Hayden ticked it (that was about an older text; '
            'now rev 3, open, "Apply 013")',
            f'- T{details} (rev 3, x) "SQL": Hayden ticked it (that was about an older text; '
            'now rev 3, open, "SQL")',
            f'- T{shut} (rev 3, x) "SHUT": Hayden answered: "late" (that was about an older text; '
            'now rev 3, closed, "SHUT")'])

    def test_changes_are_told_in_the_order_he_made_them(self):
        a, b = self.file("A"), self.file("B")
        for do, item in (("note", b), ("note", a), ("problem", b)):
            self.him(do, item, "x")
        self.assertEqual([line.split('"')[1] for line in self.pending()["text"].splitlines()],
                         ["B", "A", "B"])

    def test_how_loud_each_act_is(self):
        def how(*acts, **fields):
            item = self.file(**fields)
            for do in acts:
                self.him(do, item, None if "tick" in do else "x")
            return self.confirm(action="confirm")["how"]
        self.assertEqual([how(do) for do in ("answer", "value", "problem", "question", "note")],
                         ["wake"] * 4 + ["soon"])
        self.assertEqual([how("tick"), how("tick", waits=True), how("tick", "untick", waits=True)],
                         ["soon", "wake", "quiet"])

    def test_the_undo_of_a_tick_it_acted_on_wakes(self):
        item = self.file()
        self.him("tick", item)
        self.confirm()
        self.op("withdraw", id=item, rev=2, reason="done")
        self.him("untick", item)
        self.assertEqual(self.pending()["how"], "wake")

    def test_the_undo_of_a_tick_it_saw_only_by_showing_the_item_wakes_once_it_closed_it(self):
        item = self.file(waits=True)
        self.him("tick", item)
        self.op("show", id=item)  # never told: it looked for itself
        self.op("withdraw", id=item, rev=2, reason="done")
        self.him("untick", item)
        self.assertEqual(self.pending()["how"], "wake")

    def test_the_undo_of_a_tick_it_heard_wakes_though_no_turn_ended_on_it(self):
        def turn_died(heard):
            self.op("again", seqs=heard["seqs"])

        def next_session(_):
            self.clock += 100
            self.assertTrue(self.op("turn", session="next")["reader"])
        for after, session in ((turn_died, None), (next_session, "next")):
            with self.subTest(after.__name__):
                item = self.file(waits=True)
                self.him("tick", item)
                after(self.confirm())
                self.him("untick", item)
                self.assertEqual(self.pending(session=session)["how"], "wake")

    def test_a_guide_is_quiet_until_a_problem_or_its_last_step(self):
        guide = self.file(kind="guide")
        steps = [self.file(f"g{n}", parent=guide) for n in range(3)]
        hows = []
        for do, step in (("tick", 0), ("problem", 1), ("tick", 1), ("tick", 2)):
            self.him(do, steps[step], "old menu" if do == "problem" else None)
            told = self.confirm()
            hows.append(told["how"])
            if do == "problem":
                self.op("reply", id=steps[step], rev=2, text="It moved.")
        self.assertEqual(hows, ["quiet", "wake", "quiet", "wake"])
        self.assertTrue(told["text"].endswith(f"\nEvery step of T{guide} is done."), told["text"])

    def test_a_confirmation_never_skips_news_that_was_put_back(self):
        item = self.file(waits=True)
        self.him("tick", item)
        first = self.confirm()
        self.him("note", item, "newer")
        flying = self.pending()
        self.op("again", seqs=first["seqs"])  # the turn that had heard the tick died
        self.op("confirm", seqs=flying["seqs"])
        self.op("finished", seqs=flying["seqs"])
        self.assertIn("ticked it", self.pending()["text"])
        self.clock += 100
        self.assertIn("ticked it", self.pending(session="next")["text"])

    def test_a_turn_that_dies_puts_back_what_an_earlier_session_had_finished(self):
        item = self.file(waits=True)
        self.him("tick", item)
        first = self.confirm()
        self.op("finished", seqs=first["seqs"])  # but it left the item ticked
        self.clock += 100
        second = self.pending(session="next")
        self.op("confirm", session="next", seqs=second["seqs"])
        self.assertIsNone(self.pending(session="next"))
        self.op("again", session="next", seqs=second["seqs"])
        self.assertEqual(self.pending(session="next")["how"], "wake")

    def test_a_finished_turn_never_covers_older_news_that_was_put_back(self):
        item = self.file()
        self.him("note", item, "older")
        first = self.confirm()
        self.him("note", item, "newer")
        flying = self.pending()
        self.op("again", seqs=first["seqs"])
        for action in ("confirm", "finished"):  # a turn that heard the newer one alone
            self.op(action, seqs=flying["seqs"])
        self.confirm()  # told of both again, and gone before that turn ended
        self.clock += 100
        self.assertIn('"older"', self.pending(session="next")["text"])

    def test_long_words_are_cut_with_a_way_to_read_them(self):
        item = self.file()
        self.him("note", item, "x" * 120_000 + "END")
        self.him("answer", item, "y" * 120_000)
        got = self.op("turn", list=True)
        self.assertLess(len(json.dumps(got)), 20_000)
        self.assertIn(f"(cut here: show T{item} has all 120003 characters)", got["pending"]["text"])
        shown = self.op("show", id=item)
        self.assertTrue(shown["he_said"][0].endswith("END"))
        self.assertEqual(len(shown["answer"]), 120_000)

    def test_too_much_for_one_message_comes_in_order_in_several(self):
        items = [self.file(f"i{n}", waits=n == 2) for n in range(3)]
        for n in range(60):
            self.him("note", items[n % 3], f"<{n}>" + "x" * 1900)
        self.him("tick", items[2])  # the last, and it still has to wake the lane now
        told, hows = "", []
        while waiting := self.pending():
            self.assertLess(len(waiting["text"]), traystore.AT_ONCE + 100)
            self.confirm()
            told, hows = told + waiting["text"] + "\n", [*hows, waiting["how"]]
        self.assertEqual(re.findall(r"<(\d+)>", told), [str(n) for n in range(60)])
        self.assertEqual(told.count("ticked it"), 1)
        self.assertGreater(len(hows), 3)
        self.assertEqual(set(hows), {"wake"})

    def test_an_item_whose_news_is_cut_comes_without_its_rev(self):
        # Its state now is news that comes later: with the rev, the lane could close what he reopened.
        a, b = self.file("A"), self.file("B")
        self.him("tick", a)
        for _ in range(20):
            self.him("note", b, "x" * 1900)
        self.him("untick", a)
        first, rest = self.confirm()["text"], self.confirm()["text"]
        self.assertIn(f'- T{a} (more about it follows, x) "A": Hayden ticked it', first)
        self.assertNotIn("(rev", first)
        self.assertIn(f'- T{a} (rev 3, x) "A": Hayden took that back', rest)

    def test_the_list_beside_a_cut_message_leaves_those_revs_out_too(self):
        a, b, c = self.file("A"), self.file("B"), self.file("C")
        self.him("tick", a)
        for _ in range(20):
            self.him("note", b, "x" * 1900)
        self.him("untick", a)
        got = self.op("turn", list=True)
        self.assertEqual({i["id"]: i["rev"] for i in got["items"]}, {a: None, b: None, c: 1})
        self.op("confirm", seqs=got["pending"]["seqs"])
        self.assertEqual([i["rev"] for i in self.op("turn", list=True)["items"]], [3, 21, 1])

    def test_the_list_leaves_out_the_rev_of_an_item_with_news_held_back(self):
        item = self.file("A")
        self.him("tick", item)
        flying = self.pending()["seqs"]
        self.assertEqual(self.op("turn", list=True, skip=flying)["items"][0]["rev"], 2)
        self.him("untick", item)
        got = self.op("turn", list=True, skip=flying)
        self.assertIsNone(got["pending"])
        self.assertIsNone(got["items"][0]["rev"])

    def test_a_long_history_is_listed_in_short(self):
        item = self.file()
        for n in range(40):
            self.him("note", item, f"<{n}>" + "x" * 300)
        (listed,) = self.op("list")["items"]
        self.assertLess(len(json.dumps(listed)), 3000)
        self.assertIn("<39>", listed["he_said"][-1])
        self.assertEqual(listed["he_said"][0], "(show has what he said before)")
        self.assertEqual(len(self.op("show", id=item)["he_said"]), 40)

    def test_what_is_on_its_way_is_not_offered_twice(self):
        a, b = self.file("A"), self.file("B")
        self.him("note", a, "one")
        flying = self.pending()["seqs"]
        self.him("note", a, "two")  # must not overtake the first
        self.assertIsNone(self.op("turn", skip=flying)["pending"])
        self.him("note", b, "three")
        self.assertEqual(self.op("turn", skip=flying)["pending"]["seqs"], [f"{b}/{b}/5"])
        self.op("confirm", seqs=flying)
        self.assertEqual(self.pending()["text"].count("Hayden wrote"), 2)
        self.assertNotIn('"one"', self.pending()["text"])


class Sessions(Store):
    def test_one_session_reads_for_a_lane(self):
        item = self.file(session="first")
        self.him("answer", item, "yes")
        self.assertEqual(self.op("turn", session="second", list=True), {"reader": False})
        for action in ("confirm", "finished", "again"):
            self.assertEqual(self.op(action, session="second", seqs=[f"{item}/1/2"]),
                             {"reader": False})
        self.assertIn("List this in your reply",
                      self.op("add", session="second", kind="step", title="x")["error"])
        self.assertEqual(self.op("list", session="second")["items"][0]["id"], item)  # reading is fine
        self.assertIn('"yes"', self.pending(session="first")["text"])

    def test_a_hung_reader_is_replaced_after_the_lease(self):
        self.op("turn", session="first")
        self.clock += traystore.LEASE
        self.assertEqual(self.op("turn", session="second"), {"reader": False})
        self.clock += 0.1
        self.assertTrue(self.op("turn", session="second")["reader"])
        self.assertEqual(self.op("turn", session="first"), {"reader": False})

    def test_a_beat_from_before_a_restart_of_the_machine_holds_no_place(self):
        self.op("turn", session="first")
        self.clock = 30.0  # the clock starts over with the machine
        self.assertTrue(self.op("turn", session="second")["reader"])

    def test_the_next_session_is_told_what_the_last_one_left_halfway(self):
        item = self.file()
        self.him("problem", item, "no such menu")
        heard = self.confirm()
        self.assertIsNone(self.pending())
        self.clock += traystore.LEASE + 1
        self.assertEqual(self.pending(session="next")["seqs"], heard["seqs"])
        self.op("confirm", session="next", seqs=heard["seqs"])
        self.op("finished", session="next", seqs=heard["seqs"])
        self.clock += traystore.LEASE + 1
        self.assertIsNone(self.pending(session="third"))

    def test_a_ticked_item_is_told_to_every_new_session(self):
        item = self.file()
        self.him("tick", item)
        self.confirm()
        self.op("finished", seqs=[f"{item}/1/2"])
        self.clock += traystore.LEASE + 1
        self.assertIn("ticked it", self.pending(session="next")["text"])

    def test_a_turn_that_died_is_told_again(self):
        item = self.file(waits=True)
        self.him("tick", item)
        heard = self.confirm()
        self.assertEqual(self.op("again", seqs=heard["seqs"]), {"ok": 1})
        self.assertEqual(self.pending(), heard)

    def test_turn_gives_only_what_it_was_asked_for(self):
        item = self.file(lane="main", waits=True)
        self.file(lane="x")
        self.assertEqual(self.op("turn", "main"),
                         {"reader": True, "pending": None, "items": None, "alone": None})
        got = self.op("turn", "main", list=True, lead=True)
        self.assertEqual(got["alone"], "")
        self.assertEqual([(i["id"], i["scope"], i["waits"]) for i in got["items"]],
                         [(item, "lead", True)])  # its own, not its lanes'
        self.assertIsNone(self.op("turn", "x", lead=True)["alone"])


class LeadAndLanes(Store):
    def test_only_its_lane_can_change_an_item(self):
        item = self.file(lane="x")
        for lane, why in (("main", "only that lane can change it: message it"),
                          ("y", "different lane")):
            for request in ({"action": "edit", "title": "z"},
                            {"action": "withdraw", "reason": "done"}):
                self.assertIn(why, self.op(**request, lane=lane, id=item, rev=1)["error"])

    def test_the_lead_reads_every_item_and_a_lane_its_own(self):
        own, x = self.file(lane="main"), self.file(lane="x")
        self.assertEqual([(i["id"], i["scope"]) for i in self.op("list", "main")["items"]],
                         [(own, "lead"), (x, "x")])
        self.assertEqual([i["id"] for i in self.op("list", "x")["items"]], [x])
        self.assertEqual(self.op("show", "main", id=x)["scope"], "x")
        self.assertIn("different lane", self.op("show", "x", id=own)["error"])

    def test_a_lane_whose_id_reads_as_a_pattern_sees_only_its_own(self):
        self.file(lane="a-b")
        item = self.file(lane="a_b")
        self.assertEqual([i["id"] for i in self.op("list", "a_b")["items"]], [item])

    def test_nothing_crosses_repos(self):
        items = {key: self.file(f"in {key}", lane="x", key=key) for key in (ONE, TWO)}
        for key, other in ((ONE, TWO), (TWO, ONE)):
            foreign = items[other]
            self.him("tick", items[key], key=key)
            for lane in ("main", "x"):
                self.assertEqual([i["id"] for i in self.op("list", lane, key)["items"]], [items[key]])
                for request in ({"action": "show"}, {"action": "edit", "rev": 1, "title": "z"},
                                {"action": "withdraw", "rev": 1, "reason": "done"}):
                    self.assertEqual(self.op(**request, lane=lane, key=key, id=foreign)["error"],
                                     f"T{foreign} doesn't exist")
            with self.assertRaisesRegex(traystore.Refused, "doesn't exist"):
                self.him("tick", foreign, key=key)
        self.clock += traystore.GONE + 1
        for key, other in ((ONE, TWO), (TWO, ONE)):
            alone = self.op("turn", "main", key, lead=True)["alone"]
            self.assertIn(f"in {key}", alone)
            self.assertNotIn(f"in {other}", alone)
        self.assertEqual(traystore.hand_over(ONE, "x"), 1)
        self.assertEqual(self.op("list", "x", TWO)["items"][0]["id"], items[TWO])
        self.assertIsNone(self.pending("main", TWO))

    def test_a_lane_with_nobody_there(self):
        item, live = self.file("LONELY", lane="x"), self.file("ATTENDED", lane="y")
        alone = lambda: self.op("turn", "main", lead=True)["alone"]
        self.him("tick", item)
        self.him("tick", live)
        self.parked.add(f"{ONE}/x")
        self.assertEqual(alone(), "")  # parked, and its session is still there
        self.clock += traystore.LEASE + 1
        traystore.take(self.d, f"{ONE}/y", f"{ONE} y", is_bell=True)
        self.assertEqual(alone(), f'- T{item} (rev 2, x) "LONELY": Hayden ticked it')
        self.parked.clear()
        self.assertEqual(alone(), "")  # only restarting, perhaps
        self.clock += traystore.GONE
        traystore.take(self.d, f"{ONE}/y", f"{ONE} y", is_bell=True)
        self.him("problem", item, "half ran")
        self.assertEqual(len(alone().splitlines()), 2)
        traystore.take(self.d, f"{ONE}/x", f"{ONE} x", is_bell=True)
        self.assertEqual(self.pending("x")["how"], "wake")  # the lane still gets it all
        self.assertEqual(alone(), "")

    def test_what_he_took_off_in_a_lane_with_nobody_there(self):
        item, shut = self.file("LONELY"), self.file("SHUT")
        self.op("withdraw", id=shut, rev=1, reason="done")
        alone = lambda: self.op("turn", "main", lead=True)["alone"]
        self.him("note", item, "half ran")
        self.clock += traystore.GONE + 1
        self.assertIn("half ran", alone())
        self.him("remove", item)
        self.assertEqual(len(alone().splitlines()), 2)
        self.assertIn("took it off the Tray", alone())
        self.assertNotIn("SHUT", alone())
        self.op("finished", seqs=self.confirm()["seqs"])
        self.clock += traystore.GONE + 1
        self.assertEqual(alone(), "")

    def test_after_a_restart_of_the_machine_lanes_get_time_to_come_back(self):
        item = self.file("LONELY")
        self.him("tick", item)
        self.op("turn")  # its last sign of life, on a clock that then starts again
        alone = lambda: self.op("turn", "main", lead=True)["alone"]
        for forget in (False, True):  # a lane no session was ever seen in is treated the same
            with self.subTest(forget=forget):
                if forget:
                    self.d.execute("delete from reader where scope=?", (f"{ONE}/x",))
                    self.d.commit()
                self.clock = traystore.GONE - 1
                self.assertEqual(alone(), "")
                self.parked.add(f"{ONE}/x")
                self.assertIn("LONELY", alone())
                self.parked.clear()
                self.clock = traystore.GONE + 1
                self.assertIn("LONELY", alone())

    def test_a_call_that_ends_after_the_session_left_does_not_take_its_place_back(self):
        self.op("turn", session="s1")
        traystore.leave(self.d, f"{ONE}/x", "s1")
        self.assertEqual(self.op("finished", session="s1", seqs=[]), {"ok": 1})
        self.assertTrue(self.op("turn", session="s2")["reader"])

    def test_a_beat_from_before_a_restart_never_counts_again(self):
        item = self.file("LONELY")
        self.him("tick", item)
        self.op("turn")
        beat, alone = self.clock, lambda: self.op("turn", "main", lead=True)["alone"]
        self.clock = beat / 2  # the machine started again since
        self.assertIn("LONELY", alone())
        self.clock = beat + 1
        self.assertIn("LONELY", alone())
        self.assertTrue(self.op("turn", session="next")["reader"])

    def test_a_closing_lane_leaves_everything_to_the_lead(self):
        handed, unread, shut = self.file("HANDED"), self.file("UNREAD"), self.file("SHUT")
        self.him("tick", shut)
        self.confirm()
        self.op("withdraw", id=shut, rev=2, reason="done")
        self.him("tick", handed)
        self.him("answer", unread, "go")
        self.assertEqual(traystore.hand_over(ONE, "x"), 2)
        got = self.pending("main")
        self.assertEqual(got["how"], "wake")
        self.assertIn('"HANDED": x handed it over: "ticked"', got["text"])
        self.assertIn('"UNREAD": Hayden answered: "go"', got["text"])
        self.assertIn('"UNREAD": x handed it over: "answered, answered go"', got["text"])
        self.assertNotIn("SHUT", got["text"])
        self.confirm("main")
        self.him("untick", shut)
        self.assertIn('"SHUT": Hayden took that back', self.pending("main")["text"])
        self.assertNotIn("error", self.op("withdraw", "main", id=handed, rev=2, reason="done"))
        self.assertEqual(self.op("list", "x")["items"], [])
        self.assertEqual(traystore.hand_over(ONE, "x"), 0)  # a rerun of `lane done`

    def test_the_lead_itself_cannot_be_closed(self):
        with self.assertRaises(ValueError):
            traystore.hand_over(ONE, "main")


class TheFile(Store):
    def test_it_is_his_alone_under_any_umask(self):
        old = os.umask(0o002)
        self.addCleanup(os.umask, old)
        path = os.path.join(self.tmp, "new", "dotclaude", "tray", "tray.db")
        d = traystore.connect(path)
        self.addCleanup(d.close)
        d.execute("insert into reader(scope,session,beat) values('a','b',1)")
        mode = {name: stat.S_IMODE(os.stat(os.path.join(os.path.dirname(path), name)).st_mode)
                for name in (".", "tray.db", "tray.db-wal", "tray.db-shm")}
        self.assertEqual(mode, {".": 0o700, "tray.db": 0o600, "tray.db-wal": 0o600,
                                "tray.db-shm": 0o600})

    def test_a_tick_is_on_disk_when_its_call_returns(self):
        pragmas = [self.d.execute(f"PRAGMA {name}").fetchone()[0]
                   for name in ("journal_mode", "synchronous", "busy_timeout", "user_version")]
        self.assertEqual(pragmas, ["wal", 2, 2000, traystore.SCHEMA])

    def test_a_newer_schema_fails_and_says_so(self):
        self.file()
        self.d.execute(f"PRAGMA user_version={traystore.SCHEMA + 1}")
        for call in (lambda: traystore.connect(self.path), lambda: traystore.hand_over(ONE, "x"),
                     lambda: traystore.connect_to_read(self.path)):
            with self.assertRaisesRegex(RuntimeError, "a newer dotclaude wrote it"):
                call()

    def old_store(self, name, schema):
        """A store as that schema's dotclaude left it, with a ticked item and, from 2 on, a draft."""
        path = os.path.join(self.tmp, name)
        with contextlib.closing(sqlite3.connect(path)) as old:
            old.execute("PRAGMA journal_mode=WAL")
            for statement in SCHEMA_1 + SCHEMA_2 * (schema == 2):
                old.execute(statement)
            old.execute("insert into item(id,scope,kind,title,body,state,author,rev) "
                        "values(4,'r/x','step','Kept','{}','ticked','r/x',2)")
            old.execute("insert into event values(1,4,'r/x','added',null,'Kept',1,'open',1)")
            old.execute("insert into event values(2,4,'Hayden','tick',null,'Kept',1,'open',2)")
            old.execute("insert into follow values(4,'r/x',1,1,1,1)")
            old.execute("insert into reader(scope,session,beat) values('r/x','s',5)")
            if schema == 2:
                old.execute("insert into draft values(4,'typed')")
            old.execute(f"PRAGMA user_version={schema}")
            old.commit()
        return path

    def test_a_store_of_an_older_schema_keeps_what_is_in_it(self):
        layout = lambda d: {name: [tuple(c)[1:] for c in d.execute(f"PRAGMA table_info({name})")]
                            for name, in d.execute("select name from sqlite_master where name not like 'sqlite%'")}
        for schema in (1, 2):
            with self.subTest(schema=schema), \
                    contextlib.closing(traystore.connect(self.old_store(f"{schema}.db", schema))) as d:
                self.assertEqual(traystore.version(d), traystore.SCHEMA)
                got = traystore.board(d, traystore.At("r/x", "", ""))
                self.assertEqual([(i["id"], i["title"], i["state"], i["draft"]) for i in got["items"]],
                                 [(4, "Kept", "ticked", "typed" if schema == 2 else "")])
                self.assertEqual(layout(d), layout(self.d))

    def test_a_store_no_session_has_upgraded_yet_can_be_listed(self):
        for schema in (1, 2):
            path = self.old_store(f"{schema}.db", schema)
            with self.subTest(schema=schema), contextlib.closing(traystore.connect_to_read(path)) as d:
                items = traystore.open_items(d, traystore.At("r/x", "", ""), own=False)
                self.assertEqual([i["title"] for i in items], ["Kept"])
            with contextlib.closing(sqlite3.connect(path)) as d:
                self.assertEqual(d.execute("PRAGMA user_version").fetchone()[0], schema)

    def test_eight_that_make_it_at_once_all_get_one(self):
        # SQLite answers "locked" at once here, whatever its busy timeout (traystore.use_wal)
        context = multiprocessing.get_context("spawn")
        ready, failed = context.Barrier(8, timeout=20), context.SimpleQueue()
        paths = [os.path.join(self.tmp, f"new-{n}", "tray.db") for n in range(30)]
        makers = [context.Process(target=make_stores, args=(paths, ready, failed))
                  for _ in range(8)]
        for maker in makers:
            maker.start()
        for maker in makers:
            maker.join()
        self.assertTrue(failed.empty(), "" if failed.empty() else failed.get())
        self.assertEqual([maker.exitcode for maker in makers], [0] * 8)

    def test_a_store_whose_making_was_cut_short_is_made_whole(self):
        path = os.path.join(self.tmp, "cut", "tray.db")
        traystore.make_file(path)  # and the process died there
        with contextlib.closing(traystore.connect(path)) as d:
            self.assertEqual(d.execute("select count(*) from item").fetchone()[0], 0)

    def test_handing_over_without_a_store_creates_none(self):
        with mock.patch.dict(os.environ, XDG_STATE_HOME=os.path.join(self.tmp, "none")):
            self.assertEqual(traystore.hand_over(ONE, "x"), 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "none")))

    def test_any_kind_of_busy_counts_as_locked(self):
        for code, want in ((sqlite3.SQLITE_BUSY, traystore.LOCKED),
                           (sqlite3.SQLITE_BUSY_RECOVERY, traystore.LOCKED),
                           (sqlite3.SQLITE_FULL, None)):
            failure = sqlite3.OperationalError("no")
            failure.sqlite_errorcode = code
            with self.subTest(code), mock.patch.object(traystore, "run_op", side_effect=failure), \
                    mock.patch.object(sys, "stdin", mock.Mock()), \
                    contextlib.redirect_stderr(io.StringIO()):
                if want is None:
                    with self.assertRaises(sqlite3.OperationalError):
                        traystore.main(["op", self.at().text(), "s"])
                else:
                    self.assertEqual(traystore.main(["op", self.at().text(), "s"]), want)

    def test_the_clock_without_boottime_is_the_monotonic_one(self):
        fake = types.SimpleNamespace(monotonic=lambda: 7.0)
        with mock.patch.object(traystore, "time", fake):
            self.assertEqual(REAL_NOW(), 7.0)


class Commands(unittest.TestCase):
    """tray-store as the plugin runs it, with the real clock."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {**os.environ, "XDG_STATE_HOME": self.tmp}
        self.config = os.path.join(self.tmp, "lanes.toml")
        self.switch(True)

    def switch(self, on):
        with open(self.config + ".new", "w") as f:
            f.write(f"tray = {str(on).lower()}\n")
        os.replace(self.config + ".new", self.config)

    def at(self, lane):
        return json.dumps({"scope": f"{ONE}/{lane}", "config": self.config, "common": ""})

    def raw(self, stdin, lane="x", session="s"):
        return subprocess.run([TRAY_STORE, "op", self.at(lane), session], input=stdin, env=self.env,
                              capture_output=True, timeout=60)

    def op(self, action, lane="x", session="s", **fields):
        p = self.raw(json.dumps({"action": action, **fields}).encode(), lane, session)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        (line,) = p.stdout.splitlines()
        return json.loads(line)

    def him(self, do, item, text=None):
        path = os.path.join(self.tmp, "dotclaude", "tray", "tray.db")
        with contextlib.closing(traystore.connect(path)) as d:
            rev = d.execute("select rev from item where id=?", (item,)).fetchone()[0]
            traystore.hayden(d, ONE, {"do": do, "id": item, "rev": rev, "text": text})

    def test_what_is_no_request_is_refused_not_a_crash(self):
        for stdin in (b"", b"{", b"\xff", b"[]", b"[" * 100_000, b"9" * 5000, b'{"action": "tick"}'):
            p = self.raw(stdin)
            self.assertEqual((p.returncode, p.stderr), (0, b""), stdin[:20])
            self.assertEqual(list(json.loads(p.stdout)), ["error"])

    def test_a_failure_is_a_traceback_and_exit_1(self):
        os.makedirs(os.path.join(self.tmp, "dotclaude", "tray", "tray.db"))
        p = self.raw(b'{"action": "list"}')
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"Traceback", p.stderr)

    def test_a_locked_store_has_an_exit_code_of_its_own(self):
        self.op("add", kind="step", title="x")  # makes the store
        with contextlib.closing(traystore.connect(
                os.path.join(self.tmp, "dotclaude", "tray", "tray.db"))) as d:
            d.execute("begin immediate")
            p = self.raw(b'{"action": "turn"}')
        self.assertEqual((p.returncode, p.stdout), (traystore.LOCKED, b""))
        self.assertIn(b"the store is locked", p.stderr)
        with open(os.path.join(REPO, "skills", "tray", "hooks", "store.ts")) as f:
            self.assertIn(f"const LOCKED = {traystore.LOCKED} ", f.read())

    def test_switched_off_in_mid_session(self):
        item = self.op("add", kind="step", title="x")["id"]
        self.switch(False)
        for action, fields in (("add", {"kind": "step", "title": "y"}), ("turn", {}),
                               ("withdraw", {"id": item, "rev": 1, "reason": "done"})):
            self.assertEqual(self.op(action, **fields), {"off": True})
        os.unlink(self.config)
        self.assertEqual(self.op("turn"), {"off": True})
        self.switch(True)
        self.assertEqual([i["id"] for i in self.op("list")["items"]], [item])

    def test_eight_writers_at_once_on_a_new_store(self):
        def write(n):
            return [self.op("add", f"lane-{n}", kind="step", title=f"w{n}-{k}").get("id")
                    for k in range(10)]
        with ThreadPoolExecutor(8) as pool:
            ids = sum(pool.map(write, range(8)), [])
        self.assertEqual(sorted(ids), list(range(1, 81)))
        self.assertEqual(len(self.op("list", "main")["items"]), 80)

    # ---- the bell
    def bell(self, session="s", lane="x"):
        p = subprocess.Popen([TRAY_STORE, "follow", self.at(lane), session], env=self.env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             bufsize=0)  # or select() misses a line that came along with another
        for pipe in (p.stdin, p.stdout, p.stderr):
            self.addCleanup(pipe.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def hears(self, bell, want, within=20):
        """The next thing it says, but for the pane, which none of these has."""
        said = {"pane": "gone"}
        while said == {"pane": "gone"}:
            if not select.select([bell.stdout], [], [], within)[0]:
                self.fail(f"the bell never said {want}")
            said = json.loads(bell.stdout.readline())
        self.assertEqual(said, want)

    def test_the_bell_rings_and_the_next_session_takes_over_at_once(self):
        items = [self.op("add", kind="step", title="x")["id"] for _ in range(3)]
        bell = self.bell()
        self.hears(bell, {"holder": True})
        for item in items:
            self.him("tick", item)
        self.hears(bell, {"ring": "soon"})
        self.him("problem", items[0], "no")
        self.hears(bell, {"ring": "wake"})
        self.assertEqual(self.op("turn", session="next"), {"reader": False})
        second = self.bell("next")
        self.hears(second, {"holder": False})
        bell.stdin.close()
        self.assertEqual(bell.wait(20), 0)
        self.assertEqual(bell.stdout.read(), b"")  # three ticks at once rang once
        self.assertEqual(self.op("turn", session="next")["pending"]["how"], "wake")
        self.hears(second, {"holder": True})

    def test_a_bell_that_is_told_to_end_gives_up_its_place(self):
        # Claude Code ends its helpers itself as it exits, often before their stdin closes.
        for number in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(number.name):
                bell = self.bell(lane=number.name)
                self.hears(bell, {"holder": True})
                bell.send_signal(number)
                self.assertEqual((bell.wait(20), bell.stderr.read()), (0, b""))
                self.assertTrue(self.op("turn", number.name, session="next")["reader"])

    def test_the_bell_ends_when_the_switch_goes_off(self):
        bell = self.bell()
        self.hears(bell, {"holder": True})
        self.switch(False)
        self.hears(bell, {"off": True})
        self.assertEqual((bell.wait(20), bell.stderr.read()), (0, b""))


class TheBell(Store):
    """The bell's timing, on the test's clock."""

    def setUp(self):
        super().setUp()
        self.item = self.file(waits=True)
        self.other = traystore.connect(self.path)  # his pane: a connection sees only others' writes
        self.addCleanup(self.other.close)
        with mock.patch.object(traystore, "pane_here", return_value="%1"):
            self.bell = traystore.Bell(self.d, f"{ONE}/x", f"{ONE} x")

    def act(self, do, text=None):
        traystore.hayden(self.other, ONE, {"do": do, "id": self.item, "rev": self.rev(self.item),
                                           "text": text})

    def said(self, seconds=0.0):
        """What it says over the next seconds, looking as often as it asks to."""
        out, end = io.StringIO(), self.clock + seconds
        with contextlib.redirect_stdout(out):
            self.clock += self.bell.step()
            while self.clock < end:
                self.clock += self.bell.step()
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def rings(self, seconds):
        """The same without what it says of the pane."""
        return [line for line in self.said(seconds) if "pane" not in line]

    def test_changes_made_together_ring_once(self):
        self.assertEqual(self.rings(1), [{"holder": True}])
        self.act("note", "one")
        self.assertEqual(self.said(0.2), [])
        self.act("tick")
        self.assertEqual(self.said(2), [{"ring": "wake"}])

    def test_it_rings_again_for_a_wake_that_still_waits(self):
        self.act("tick")
        self.assertEqual(self.rings(2), [{"holder": True}, {"ring": "wake"}])
        self.assertEqual(self.said(traystore.AGAIN - 4), [])
        self.assertEqual(self.said(6), [{"ring": "wake"}])
        self.confirm()
        self.assertEqual(self.said(2 * traystore.AGAIN), [])

    def test_it_does_not_ring_again_for_a_note(self):
        self.act("note", "x")
        self.assertEqual(self.rings(2 * traystore.AGAIN), [{"holder": True}, {"ring": "soon"}])

    def test_a_note_just_before_it_looks_again_rings_too(self):
        self.said(traystore.AGAIN - 0.1)
        self.act("note", "x")
        self.assertEqual(self.said(5), [{"ring": "soon"}])

    def test_it_says_what_he_can_see_of_the_tray_at_first_and_when_that_changes(self):
        self.assertEqual(self.said(2), [{"holder": True}, {"pane": "gone"}])
        traystore.pane_beat(self.other, f"{ONE}/x", "%7", "%1", "open")
        self.assertEqual(self.said(2), [{"pane": "open"}])
        traystore.pane_beat(self.other, f"{ONE}/x", "%7", "%1", "strip")
        self.assertEqual(self.said(2), [{"pane": "strip"}])
        self.assertEqual(self.said(traystore.PANE_LEASE + traystore.BEAT), [{"pane": "gone"}])

    def test_a_session_that_does_not_read_hears_nothing_of_the_pane(self):
        """It would open one beside the other session's."""
        self.bell.session = "next"  # setUp's session has the place
        traystore.pane_beat(self.other, f"{ONE}/x", "%7", "%1", "open")
        self.assertEqual(self.said(2), [{"holder": False}])
        self.d.execute("delete from reader")
        self.assertEqual(self.said(traystore.BEAT + 1), [{"holder": True}, {"pane": "open"}])

    def test_it_keeps_the_place_and_says_when_it_lost_it(self):
        self.said(4 * traystore.LEASE)
        self.assertEqual(self.op("turn", session="next"), {"reader": False})
        self.clock += traystore.LEASE + 1  # hung
        self.assertTrue(self.op("turn", session="next")["reader"])
        self.act("tick")
        self.assertEqual(self.said(1), [{"holder": False}])


class Identity(_fixture.LanesRepo):
    """`who` and `tray` in a real lanes repo."""

    def setUp(self):
        super().setUp()
        self.lane("init", "--tray")
        self.lane("new", "chart")
        self.key = lanelib.Repo(self.main, self.common).key

    def store(self, *args, stdin=None):
        p = subprocess.run([TRAY_STORE, *args], input=stdin, env=self.env, capture_output=True,
                           text=True, timeout=60)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)

    def who(self, root):
        return self.store("who", root)

    def assertOff(self, root, why):
        got = self.who(root)
        self.assertEqual(list(got), ["on", "why"])
        self.assertIs(got["on"], False)
        self.assertIn(why, got["why"])

    def scope(self, root):
        got = self.who(root)
        self.assertIs(got["on"], True, got)
        return json.loads(got["at"])["scope"]

    def file(self, root, **fields):
        return self.store("op", self.who(root)["at"], "s", stdin=json.dumps(
            {"action": "add", "kind": "step", **fields}))["id"]

    def tray(self, *args, cwd=None):
        return subprocess.run([TRAY, *args], cwd=cwd or self.main, env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_who_is_on(self):
        self.assertEqual(self.scope(self.main), f"{self.key}/main")
        self.assertEqual(self.scope(self.lane_path("chart")), f"{self.key}/chart")

    def test_only_a_real_checkout_of_a_lane_counts_as_its_folder(self):
        """The pane reads files there, and a sandboxed session can write a lane's record."""
        self.lane("new", "table")
        at = traystore.At(f"{self.key}/main", "", self.common)
        chart, table = self.lane_path("chart"), self.lane_path("table")
        self.assertEqual(traylife.folders_of(at), {"chart": chart, "table": table})
        self.assertEqual(trayhooks.other_lanes(at), ["chart", "table"])
        self.assertEqual(trayhooks.other_lanes(at._replace(scope=f"{at.key}/table")), ["lead", "chart"])
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.mkdir(elsewhere)
        with open(os.path.join(self.common, "lanes/table/lane.json"), "w") as f:
            json.dump({**self.lane_json("chart"), "id": "table", "path": elsewhere}, f)
        self.assertEqual(traylife.folders_of(at), {"chart": chart})

    def test_who_is_off(self):
        side, plain = os.path.join(self.tmp, "side"), os.path.join(self.tmp, "plain")
        self.git("worktree", "add", "-q", "-b", "side", side)
        self.git("init", "-q", plain)
        self.assertOff(side, "no registered lane")
        self.assertOff(plain, "no lanes config")
        self.assertOff(self.tmp, "not in a git checkout")
        self.assertOff(os.path.join(self.tmp, "gone"), "not in a git checkout")
        self.lane("init", "--root", os.path.join(self.tmp, "plain-lanes"), cwd=plain)
        self.assertOff(plain, "off in this repo")  # on in a different one
        self.lane("init", "--no-tray")
        self.assertOff(self.main, "no repo on this machine")

    def test_only_the_boolean_true_counts(self):
        (config,) = self.config_files()
        text = self.read(config)
        # A repo that is on, or the search over all configs would answer before this one is parsed.
        self.write(os.path.join(os.path.dirname(config), "other-0.toml"), "tray = true\n")
        for value in ('"yes"', '"true"', "1", "[true]"):
            self.write(config, text.replace("tray = true", f"tray = {value}"))
            self.assertOff(self.main, "off in this repo")
            self.assertFalse(traystore.switched_on(config))
        self.write(config, text + "broken")
        self.assertOff(self.main, "TOMLDecodeError")
        self.assertFalse(traystore.switched_on(config))

    def test_off_is_answered_without_the_lanes_library(self):
        self.lane("init", "--no-tray")
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import traystore; "
                "print(traystore.locate(sys.argv[2])); sys.exit('lanelib' in sys.modules)")
        p = subprocess.run([sys.executable, "-c", code, SCRIPTS, self.main], env=self.env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual((p.returncode, p.stdout), (0, "no repo on this machine has the Tray on\n"))

    def test_tray_lists_a_lanes_items_and_the_leads_whole_repo(self):
        self.assertEqual(self.tray().stdout, "Nothing open on the Tray.\n")
        self.assertFalse(os.path.exists(os.path.join(self.env["XDG_STATE_HOME"], "dotclaude", "tray")))
        chart = self.lane_path("chart")
        ours = self.file(self.main, title='Say "hi"')
        theirs = self.file(chart, title="Pick", waits=True)
        with contextlib.closing(traystore.connect(traystore.store_path())) as d:
            traystore.hayden(d, self.key, {"do": "answer", "id": theirs, "rev": 1, "text": "Tabs"})
        lane_line = f'T{theirs} answered step "Pick" chart, answered "Tabs"\n'
        self.assertEqual(self.tray(cwd=chart).stdout, lane_line)
        self.assertEqual(self.tray().stdout, f'T{ours} open step "Say \\"hi\\"" lead\n' + lane_line)
        got = json.loads(self.tray("--json").stdout)
        self.assertEqual([(i["id"], i["scope"]) for i in got["items"]],
                         [(ours, "lead"), (theirs, "chart")])

    def test_tray_where_it_is_off(self):
        self.lane("init", "--no-tray")
        p = self.tray()
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertEqual(p.stdout, "The Tray is off here: no repo on this machine has the Tray on.\n")
        self.assertIs(json.loads(self.tray("--json").stdout)["on"], False)

    @unittest.skipIf(os.geteuid() == 0, "root writes in a read-only dir")
    def test_tray_with_the_store_read_only(self):
        self.file(self.main, title="FIRST")
        folder = os.path.dirname(traystore.store_path())
        self.assertEqual(os.listdir(folder), ["tray.db"])  # the last connection took its files along
        self.addCleanup(os.chmod, folder, 0o700)
        os.chmod(folder, 0o500)
        p = self.tray()
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, 'T1 open step "FIRST" lead\n', ""))
        self.assertEqual(os.listdir(folder), ["tray.db"])

        os.chmod(folder, 0o700)
        d = sqlite3.connect(traystore.store_path())
        self.addCleanup(d.close)
        d.execute("update item set title='SECOND'")
        d.commit()
        for name in ("tray.db", "tray.db-wal"):  # as a killed process leaves them, less the -shm
            shutil.copy(os.path.join(folder, name), os.path.join(self.tmp, name))
        d.close()
        for name in ("tray.db", "tray.db-wal"):
            shutil.copy(os.path.join(self.tmp, name), os.path.join(folder, name))
        os.chmod(folder, 0o500)
        p = self.tray()
        self.assertEqual((p.returncode, p.stdout), (0, 'T1 open step "FIRST" lead\n'))
        self.assertIn("the newest changes may be missing", p.stderr)


class RealPark(test_park.ParkBase):
    """The flag `lane park` itself writes, and what removes it."""

    def test_a_parked_lane_is_read_as_parked(self):
        repo = lanelib.Repo(self.main, self.common)
        at = traystore.At(f"{repo.key}/main", repo.config_path, repo.common_dir)
        self.assertFalse(traystore.is_parked(at, "chart-fix"))
        self.ready()
        self.lane("park", "chart-fix")
        self.assertTrue(traystore.is_parked(at, "chart-fix"))
        for lane_id in ("gone", "main", "../x"):
            self.assertFalse(traystore.is_parked(at, lane_id))
        os.unlink(repo.parked_path("chart-fix"))
        self.assertFalse(traystore.is_parked(at, "chart-fix"))


if __name__ == "__main__":
    unittest.main()
