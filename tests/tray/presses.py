"""Random stories of what he presses, clicks and types in the Tray or its big window, while a session and a
different Tray change the items under him. After each event it checks, against its own idea of the keys:

 1. Nothing he does ends the program, at any size.
 2. A letter does only what that letter is for, a paste nothing, a word only what its first letter is for,
    and a click or Enter only what the place says that he is on. Space ticks no step of the window's that
    has parts.
 3. What a key acts on shows on the screen, and no session or other Tray put it there less than STILL ago.
    `u` takes back the item of the row he is on, if that has something to take back.
    limit: stories get there too seldom to rely on; test_window.TheWhole has that case.
 4. What he types goes to the field he sees, all of it, and from there to the session as what the field was for.
    The field stays for as long as its item is open and there is room for it, whatever a session does with the
    others.
 5. With a store that doesn't answer for a while, his words are there once it does.
 6. Every text he hasn't sent or cleared stays on its item, and stays what he began it as, whatever else he types
    there and whatever a session does with the item, also between two looks of the Tray and as the window opens again.
 7. Enter on a text that he began with a click gives the focus back to Claude, in the pane.

    python3 tests/tray/presses.py SECONDS [FIRST_SEED]
"""
import os
import random
import re
import sqlite3
import sys
import time
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "skills", "tray", "scripts"))
import trayback  # noqa: E402  (on sys.path through the line above)
import traylife  # noqa: E402
import traystore  # noqa: E402
import trayview  # noqa: E402
import traywindow  # noqa: E402
from trayterm import Key, Mouse, Text  # noqa: E402

KEY = "a" * 12
TOKEN = "sk-" + "ant-" + "a1" * 20  # what never may be kept as a value
STEPS = 60  # events of a story
NAMES = ("up", "down", "tab", "back tab", "enter", "esc", "ctrl-c", "ctrl-d", "ctrl-f", "left", "right", "home", "end",
         "backspace", "delete", "page up", "page down", "blur", "focus")
WORDS = ("a plan", "add it", "did it", "have a look", "x", "xargs", "help", "cd ", "undo that", " ", "what", "please",
         "look", "make", "why not", "dddd", "    ")
# What each letter may do, by the act the store gets
FOR = {" ": {"tick", "part"}, "c": {"copy"}, "d": {"tick"}, "u": {"untick"}, "x": {"remove"}, "l": {"fine"}}
OPENS = {"a": "question", "p": "failed", "l": "problem", "d": "", " ": ""}  # what a letter's field on a step is for
SENT = {"answer", "value", "note", "question", "failed", "problem"}
LETTERS = set("dplacu")
ENDS_TALK = {"up", "down", "tab", "back tab", "enter", "esc", "ctrl-c", "blur"}
PLACES = {"part": {"part"}, "copy": {"copy"}, "tick": {"tick"}, "undo": {"untick"}, "remove": {"remove"}, "fine": {"fine"}}


class Broken(AssertionError):
    """The Tray did something the rules rule out."""


class Story:
    def __init__(self, seed):
        self.random, self.now, self.log = random.Random(seed), 100.0, []
        self.last = set()  # the guide he did something in last, and those he may have since: clicked or selected in
        self.aim, self.turned = None, -9.0  # what his letters are for, and when a session last changed that
        self.had, self.but, self.is_due, self.is_clicked = {}, set(), True, False  # see kept(); rule 7
        self.changes = self.texts = 0
        self.d = traystore.connect(":memory:")
        self.at = traystore.At(f"{KEY}/lane-a", "/none", "/none/.git")
        self.n, self.acts, self.closed, self.is_down = 0, [], None, False
        for _ in range(3):
            self.session()
        self.is_window = seed % 3 > 0
        self.columns, self.lines = (150, 44) if self.is_window else (52, 44)
        self.start(seed % 3 == 1)

    def start(self, is_whole):
        guides = [row[0] for row in self.d.execute("select id from item where kind='guide' and state='open'")]
        if self.is_window:
            self.view = traywindow.WindowView(traylife.Settings(), is_whole or not guides, None if is_whole or not guides
                                              else self.random.choice(guides))
        else:
            self.view = trayview.View(traylife.Settings())
        self.view.clock, self.closed, self.changes = lambda: self.now, None, 0
        self.program = traylife.Program(self.d, self.at, "%2", mock.Mock(), self.view)
        self.program.do_shut = lambda by: setattr(self, "closed", by)
        for name in ("window", "small", "width", "text"):
            setattr(self.program, f"do_{name}", lambda *_: None)
        self.program.do_leave = lambda: setattr(self, "has_left", True)
        take = self.program.do_item

        def do_item(do, item, rev, text=None):
            last = "select max(seq) from event where actor='Hayden'"
            self.acts.append((do, item, text))
            was = self.d.execute(last).fetchone()
            take(do, item, rev, text)
            if self.d.execute(last).fetchone() == was:
                return
            if do in SENT:  # the store has it
                self.but.add((item, do if do in traystore.ASIDES else ""))
            if do in ("tick", "value", "answer", "remove", "untick"):
                self.mine = [n for n in self.mine if n != item] + [item] * (do != "untick")
                self.is_last = self.is_last or do != "untick"
        self.program.do_item = do_item
        tick = self.program.do_part
        self.program.do_part = lambda item, rev, text, is_on: (
            self.acts.append(("part", item, text)), tick(item, rev, text, is_on))
        self.program.do_copy = lambda item, block=None: self.acts.append(("copy", item, block))
        self.mine = []  # what he ticked, answered or removed here, and `u` takes back
        self.is_last, self.goal = False, None  # whether that is the last he did, and else the step whose row he clicked last
        self.is_talking = False  # a letter that is no key came, so those after it are for Claude too
        self.last_text = float("-inf")  # in the window only until a pause
        self.shown = {}  # by guide: the step it shows, and when one came there that he didn't go to
        self.look(False)

    def open_again(self):
        """The terminal has grown, so the window opens anew at what he is typing (traypopup.Window.open_again)."""
        was, field = self.view, self.view.typing_on()
        self.log.append("opens again")
        self.start(was.is_whole)
        if self.view.is_whole == was.is_whole:
            self.view.guide = was.guide
            self.view.steps = dict(was.steps)
        if field:
            if self.random.random() < .5:
                self.session()
            self.view.board = self.program.board = traystore.board(self.d, self.at)
            self.view.resume(field, was.doing, was.at, was.rev)
            if (item := self.view.item(field)) and item["state"] != "closed":
                self.rule((self.view.field, self.view.doing) == (field, was.doing), "opened again at something else", field)
        self.look(True)

    # ---- the others
    def op(self, **request):
        try:
            return traystore.op(self.d, self.at, "s", request)
        except traystore.Refused:
            return {}

    def has_two(self, step):
        """Whether he has more than one text there that he hasn't sent."""
        return sum(item == step for item, _ in self.had) > 1

    def has_missed_beside(self):
        """Whether he writes on an item with words for something else on it that the store doesn't have yet."""
        own = trayview.slot(self.view.field, self.view.doing) if self.view.field else None
        return bool(own) and any(at != own and self.view.field in (at if type(at) is tuple else (at,)) for at in self.view.missed)

    def body(self):
        some = {"text": "Do this.", "copy": ["ls -l", "echo <domain>"], "parts": ["one", "two"], "see": "green", "stop": "red",
                "ask": "the domain", "file": "/etc/hostname"}
        return {k: v for k, v in some.items() if self.random.random() < .3}

    def session(self):
        """A session or a different Tray does something."""
        self.n += 1
        rows = [dict(row) for row in self.d.execute("select * from item")]
        row = self.random.choice(rows) if rows else None
        near = [r for r in rows if r["parent"] in getattr(self, "shown", ()) and r["state"] != "closed"]
        if near and self.random.random() < .7:  # one he may be at
            here = {step for step, _ in self.shown.values()}
            row = self.random.choice([r for r in near if r["id"] in here] or near) if self.random.random() < .5 \
                else self.random.choice(near)
        if self.random.random() < .2 and (news := self.op(action="turn").get("pending")):  # it hears of what he did
            self.op(action="confirm", seqs=news["seqs"])
            return self.op(action="finished", seqs=news["seqs"])
        body = self.body()
        missed = [n[0] if type(n) is tuple else n for n in getattr(getattr(self, "view", None), "missed", ())]
        if missed and self.random.random() < .3 and (lost := next((r for r in rows if r["id"] == missed[0]), None)):
            lost = next((r for r in rows if r["id"] == lost["parent"]), lost)  # his words are nowhere but in the Tray
            return self.op(action="withdraw", id=lost["id"], rev=lost["rev"], reason="done")
        if (writing := self.view.field if hasattr(self, "view") else None) and self.random.random() < (
                .8 if self.has_two(writing) or self.view.missed else .3):
            row, body = next((r for r in rows if r["id"] == writing), row), {"text": "It asks for nothing."}
            what = "edit"
        else:
            what = self.random.choice(("guide", "loose", "step", "edit", "edit", "withdraw", "withdraw", "reply", "again", "him", "him"))
        if what == "guide" or not row:
            steps = [{"title": f"Step{self.n}-{k}", "body": self.body()} for k in range(1, self.random.choice((2, 4, 9)))]
            return self.op(action="add", kind="guide", title=f"Guide{self.n}", **({"steps": steps} if self.random.random() < .8 else {}))
        if what == "loose":
            kind = self.random.choice(("step", "waiting", "note"))
            return self.op(action="add", kind=kind, title=f"Loose{self.n}", body={"text": "It is so."})
        if what == "step":
            return self.op(action="add", kind="step", parent=row["parent"] or row["id"], title=f"Step{self.n}", body=self.body())
        if what == "him":
            do = self.random.choice(("tick", "untick", "problem", "fine", "value", "answer", "question", "remove"))
            self.but |= {(row["id"], do), *([(row["id"], "")] if do in ("value", "answer", "untick") else [])}  # sent there
            try:
                return traystore.hayden(self.d, KEY, {"do": do, "id": row["id"], "rev": row["rev"], "text": None if do in (
                    "tick", "untick", "fine", "remove") else "yes"})
            except traystore.Refused:
                return None
        more = {"edit": {"title": f"{'Step' if row['parent'] else 'Edit'}{self.n}", "body": body if row["parent"] else {}},
                "withdraw": {"reason": "done"}, "reply": {"text": "so"}, "again": {"again": "once more"}}[what]
        self.op(action="edit" if what == "again" else what, id=row["id"], rev=row["rev"], **more)

    # ---- him
    def event(self, is_after_a_change):
        kind = self.random.random()
        boxes = [(first, y) for y, row in enumerate(self.view.hits) for first, _, target in row
                 if target and target[0] in ("tick", "remove") and not (self.view.item(target[1]) or {}).get("parent")]
        done = [(first, y) for y, row in enumerate(self.view.hits) for first, _, target in row
                if target and target[0] == "step" and target[1] in self.mine[:-1]]
        if done and self.is_window and not self.view.field and self.random.random() < .4:
            return [Mouse("press", *self.random.choice(done)), Text("u")]  # that one after all
        if boxes and not self.view.field and self.random.random() < .06:
            return [Mouse("press", *self.random.choice(boxes)), Text("u")]  # a slip
        if self.mine and self.is_window and self.view.selected == ("closed",) and self.random.random() < .5:
            return [self.random.choice((Text("z"), Key("page up"), Key("page down"))), "wait", Text("u")]  # after `h`, the last thing he did
        if self.view.selected and self.view.selected[0] == "step" and kind < .4:
            return [Text("u")]
        if kind < .9 and self.has_missed_beside():
            return [Key("enter")]
        if self.view.field and kind < .25:
            return [Key(self.random.choice(("enter", "enter", "esc", *NAMES)))]
        if self.is_window and not (self.view.selected or self.view.field or self.view.shown_guide()) and kind > .9:
            rows = [(first, y) for y, row in enumerate(self.view.hits) for first, _, target in row if target and target[0] in ("step", "undo", "open")]
            first = Mouse("move", *self.random.choice(rows)) if rows and kind > .94 else Key("page down")
            return [first, Text(self.random.choice("dplacu"))]  # with something else lit, or the step out of sight
        if self.view.field and self.random.random() < (.9 if self.view.missed else .3) and (beside := [
                (first, y) for y, row in enumerate(self.view.hits) for first, _, target in row
                if target and target[0] in ("say", "type") and trayview.number_of(target) == self.view.field]):
            there = Mouse("press", *self.random.choice(beside))  # to write something else on the same step
            self.texts += 1
            return [there] if self.random.random() < .8 else [
                "locked", Text(f"{self.texts}w", True), there, Text("so", True), "free", Key("enter")]
        if self.view.field and kind < .4:  # each text is one of a kind, so none can pass for a different one
            self.texts += 1
            return [Text(TOKEN if self.random.random() < .1 else f"{self.texts}w", True)]
        if self.view.field and kind < .6 or is_after_a_change and kind < .7:
            return [Text(self.random.choice("dpl d" if is_after_a_change else "de"))]
        if kind < .3:
            return [Key(self.random.choice(NAMES))]
        if kind < .55:
            return [Text(self.random.choice(" xucamwhdpl"))]
        if kind < .65:
            return [Text(c) for c in self.random.choice(WORDS)]
        if kind < .7:
            return [Text(self.random.choice(WORDS), self.random.random() < .5)]
        folds = [(first, y) for y, row in enumerate(self.view.hits) for first, _, target in row if target and target[-1] == "steps"]
        if folds and kind > .97:
            return [Mouse("press", *self.random.choice(folds))]
        spots = [(first, y) for y, row in enumerate(self.view.hits) for first, end, target in row if target and target != ("shut",)]
        if kind < .95 and spots:
            x, y = self.random.choice(spots)
        else:
            x, y = self.random.randrange(self.columns), self.random.randrange(self.lines)
        return [Mouse(self.random.choice(("press", "press", "press", "move", "wheel down", "wheel up")), x, y)]

    def look(self, is_his):
        """What the program does between two events, and which steps came to show by nobody's key."""
        was = self.aim
        self.is_due = self.random.random() < (.4 if self.view.missed else .8)
        if self.d.total_changes != self.changes:  # as with a store that a different process writes to
            self.program.stamp, self.changes = None, self.d.total_changes
        self.program.read_store(self.is_due)
        self.program.look_at_files(self.now)
        board = self.program.board
        rows = self.view.draw(board, trayback.Picture(self.columns, self.lines, [], []), self.columns, self.lines) \
            if self.is_window else self.view.rows(board, self.columns, self.lines)
        self.text = re.sub(r"\x1b\[[0-9;:]*m", "", "\n".join(rows))
        if not board:  # it opened while the store was locked
            return self.rule(self.is_down and self.view.trouble, "nothing to see")
        items = {i["id"]: i["state"] for i in self.view.all_items(board)}
        if not self.is_down:  # what a session opened again is his to take back no more, also once it is closed
            state = dict(self.d.execute("select id, state from item"))
            self.mine = [n for n in self.mine if not items.get(n) == state[n] == "open"]
        shown = {i["id"]: self.view.step_of(i)["id"] for i in board["items"] if i["kind"] == "guide" and i["steps"]}
        self.shown = {guide: (step, self.now if not is_his and guide in self.shown and self.shown[guide][0] != step
                              else self.shown.get(guide, (0, 0))[1]) for guide, step in shown.items()}
        self.aim = (self.view.selected, self.view.aim())
        if not is_his and was and self.aim != was:
            self.turned = self.now
        self.kept()

    def kept(self):
        """Rule 6. but: the texts, by item and what for, that he has changed, sent or cleared since the last look."""
        view, now = self.view, {}
        for item in view.all_items(view.board):
            now.update({(item["id"], act): text for act in ("", *traystore.ASIDES) if (text := view.draft(item, act))})
        now.update({(item, act): text for item, text, act in view.unsaved() if text})  # also of an item off the board
        for (item, act), text in self.had.items():
            self.rule((item, act) in self.but or now.get((item, act)) == text or not text.strip(), "lost words", item, act, text, now)
        if self.is_window and self.columns > 80 and self.lines > 40 and view.field is None and (guide := view.shown_guide()):
            step = view.step_of(guide)
            unsent = [act for item, act in now if item == step["id"]]
            self.rule(self.text.count("not sent") >= len(unsent), "his words don't show", step["id"], unsent)
        values = {row[0] for row in self.d.execute("select id from item where kind='waiting' or parent is not null")}
        kept = [text for item, text in self.d.execute("select item, text from draft") if item in values]
        self.rule(not any(TOKEN in text for text in [*kept, *(now[at] for at in now if at[1] == "" and at[0] in values)]),
                  "a key was kept", kept)
        self.rule(self.is_down or not view.trouble, "trouble that is over", view.trouble)
        self.had, self.but = now, set()

    def rule(self, holds, *what):
        if not holds:
            raise Broken(*what, "after", *self.log[-12:])

    def press(self, event, is_in_a_word):
        """is_in_a_word: it came right after a different letter of the same word."""
        since = self.now - self.last_text
        if self.is_window and since >= traywindow.QUIET:
            self.is_talking = False
        is_talking = self.is_talking
        if isinstance(event, Text) and self.view.typing_on() is None:
            self.last_text = self.now
        if is_talking and self.is_window and isinstance(event, Key) and event.name in traywindow.IN_WORDS \
                and self.view.typing_on() is None:
            self.last_text = self.now
        elif isinstance(event, Mouse) and event.what == "press" or isinstance(event, Key) and event.name in ENDS_TALK:
            self.is_talking = False
        elif isinstance(event, Text) and self.view.typing_on() is None and (
                event.is_paste or {*event.text} - {*" xucamwhdpl"} or self.is_window and event.text in ("m", "w")):
            self.is_talking = True
        view = self.view
        self.acts, field, was, self.has_left = [], view.typing_on(), view.selected, False
        is_typing = view.field is not None
        before = view.words(field) if field is not None else None
        at, doing, self.typed = view.at, view.doing, None
        place = view.hit(view.hits, event.x, event.y) if isinstance(event, Mouse) else None
        items = {i["id"]: dict(i) for i in view.all_items(view.board)}
        mine = [n for n in self.mine if n in items and items[n]["state"] != "open"]
        shown, text, is_hidden = self.shown, self.text, self.columns < trayview.SMALL
        there = {trayview.number_of(stop.target) for stop in view.stops if stop.target[0] != "step" and view.is_shown(stop.target)}
        lit = {target for row in view.hits for *_, target in row if target == view.hover and target[0] not in (
            "at", "typing", "shut", "window", "command")}
        last = [row for row in text.split("\n") if "╰─ " in row or not self.is_window][-1:] or [""]  # the keys that act
        listed = self.is_quiet and not is_talking and isinstance(event, Text) and field is None and event.text in LETTERS \
            and re.search(f"[·─ ] {event.text} [a-z]", last[0])
        said, is_last, goal = view.message, self.is_last, self.goal
        if isinstance(event, Key) or isinstance(event, Mouse) and event.what == "press":
            self.is_last, self.goal = False, None
        if field is not None and (isinstance(event, Text) or event in (Key("backspace"), Key("delete"))):
            self.but.add((field, doing))
        if place and place[0] == "clear":
            self.but.add((place[1], "".join(place[2:])))
        for target in (was, place if isinstance(event, Mouse) and event.what == "press" else None):
            if target and (number := next((n for n in target[1:] if type(n) is int), None)) in items:
                self.last.add(items[number].get("parent") or number)
        did = self.program.on(event)
        is_due = event == Text("u") and self.is_quiet and since > traywindow.QUIET + .1 and self.is_window and not (is_talking or was or lit or field or view.guide) \
            and mine and not getattr(view, "is_hidden", False)
        self.rule(not is_due or did or view.message != said and not is_last or self.is_down, "u is dead", mine)  # or says why not
        self.rule(not listed or did or view.field is not None or view.message != said or self.is_down, "a listed letter is dead", event, was, view.hover)
        if isinstance(event, Text) and field is None and not was:
            for number in {item for _, item, _ in self.acts} | ({view.field} if view.field is not None else set()):
                if event.text != "u" or number not in mine[-1:]:  # that is for what he did last, wherever it was
                    self.alone(event, items, number, text, there, lit, shown.get(items[number].get("parent"), (None,))[0])
        if place and place[0] == "step" and isinstance(event, Mouse) and event.what == "press" and view.went == items[place[1]]["parent"]:
            self.goal = place[1]
        step_shows = shown.get(items[goal]["parent"], (None,))[0] if goal in items else None
        opened = isinstance(event, Text) and field is None and view.field
        self.rule(not opened or not is_talking and (not is_in_a_word or event.text[0] == "a"), "a word opened a field", event)
        for number in {item for _, item, _ in self.acts} | ({view.field} if opened else set()):
            if isinstance(event, Text) and field is None:
                self.rule(self.now - self.turned >= trayview.STILL, "a letter for what has just come", event, number)
            if (it := items.get(number)) and (it.get("parent") or it["kind"] == "guide"):
                self.last = {it.get("parent") or number}
        if view.field is not None and view.field != field:
            self.is_clicked = isinstance(event, Mouse)
            if isinstance(event, Text) and len(event.text) > 1:  # "add it" is `a` and the first words
                self.but.add((view.field, view.doing))
        if is_typing and view.field is None and event == Key("enter"):
            self.rule(self.has_left or not self.is_clicked or self.is_window, "the focus stayed", field, doing)
        if view.field is not None and field is None and items[view.field].get("parent"):
            means = OPENS.get(event.text) if isinstance(event, Text) else \
                place and (place[1] if place[0] == "say" else "".join(place[2:])) if isinstance(event, Mouse) else None
            self.rule(means is None or view.doing == means, "a field for something else", event, place, view.doing)
        for do, item, words in self.acts:
            if isinstance(event, Text):
                self.rule(field is None and len(event.text) == 1 and not event.is_paste and do in FOR.get(event.text, ()),
                          "a letter did", do, event)
                self.rule(not (is_in_a_word or is_talking), "a word did", do, event)
                self.rule(not (event.text == " " and self.is_window and items[item].get("parent")
                               and "parts" in items[item]["body"] and do == "tick"), "Space ticked a step with parts", item)
            elif isinstance(event, Key):
                target = was or ("",)
                self.rule(event.name == "enter" and (do in SENT and field == item if field is not None
                          else do in PLACES.get(target[0], ()) and target[1] == item), "a key did", do, item, was, event)
                own = {"waiting": "answer"}.get(items[item]["kind"], "value" if items[item].get("parent") else "note")
                self.rule(field is None or (do, words) == (doing or own, before.strip()), "sent as something else", do, words, doing, before)
            else:
                self.rule(event.what == "press" and place and do in PLACES.get(place[0], ()) and place[1] == item,
                          "a click did", do, item, place)
            it = items[item]
            if isinstance(event, Mouse) or field is not None:
                continue
            self.rule(not is_hidden, "a key on what doesn't show", do, item, event)
            if do == "untick" and mine and is_last and not (self.is_window and view.guide):
                self.rule(item == mine[-1], "u took back something else than the last", item, mine)
            if do == "untick" and goal and items.get(goal, {}).get("state") in ("ticked", "answered") and step_shows == goal:
                self.rule(item == goal, "u took back something else than the step he went to", item, goal)
            if do == "untick" and was and was[0] in ("at", "step") and items[was[1]]["state"] in ("ticked", "answered"):
                self.rule(item == was[1], "u took back something else", item, was)
            if do != "untick" and was and was[0] == "open" and it.get("parent") and self.columns >= 40 and not getattr(view, "guide", None):
                self.rule(it["title"] in text or item in there, "a key on a step below the edge", do, item)
            if do != "untick" and it.get("parent"):
                step, came = shown.get(it["parent"], (None, 0))
                self.rule(step == item, "a key on a step that doesn't show", do, item, step)
                self.rule(self.now - came >= trayview.STILL, "a key on a step that has just come", do, item)
            elif do != "untick":
                self.rule(was and (it["title"][:8] in text or f"T{item} ·" in text or self.columns < 40), "a key on an item that doesn't show", do, item, was)
        if isinstance(event, Text) and field is not None:
            self.typed, self.was_typed = (field, before[:at] + event.text + before[at:]), before

    def alone(self, event, items, number, text, there, lit, step):
        """A letter did something with nothing selected: only in the window, on the step that shows, and with more than
        one guide unfolded only in one he has used."""
        it, view = items[number], self.view
        guide = view.shown_guide() if self.is_window else None  # its own window, where the step is all there is
        self.rule(self.is_window and (guide or event.text[0] in "dplacu"), "a letter with nothing selected", event, number)
        self.rule(it.get("parent") or event.text == "u", "a letter with nothing selected, on no step", event, number)
        if it.get("parent") and not guide:
            others = [i for i in items.values() if i["kind"] == "guide" and i["state"] == "open" and i["steps"]
                      and i["id"] != it["parent"] and view.is_open(("open", i["id"]))]
            self.rule(not others or it["parent"] in self.last, "a letter for one of several guides", event, number)
            self.rule({trayview.number_of(target) for target in lit} <= {step, it["parent"]}, "a letter while something else is lit", event, lit)
            self.rule(event.text == "u" or self.columns < 40 or it["title"] in text or number in there,
                      "a letter for a step that isn't on the screen", event, number)

    def failing(self, real):
        """A function of the store that finds it locked while it is down."""
        def call(*args):
            if self.is_down:
                raise sqlite3.OperationalError("locked")
            return real(*args)
        return call

    def run(self):
        with mock.patch.multiple(traystore, **{name: self.failing(getattr(traystore, name)) for name in (
                "keep_draft", "hayden", "tick_part", "opened", "board")}):
            self.turns()

    def turns(self):
        for _ in range(STEPS):
            waits = self.has_missed_beside()
            self.is_down = self.random.random() < (.3 if waits else .7 if self.is_down else .3 if self.view.field and not self.view.doing else
                                                   .15 if self.view.field else .04)
            is_changed = self.random.random() < (.1 if waits else .5 if self.view.missed else .3) and not self.is_down
            if is_changed:
                self.log.append("session")
                field, was = self.view.field, self.view.item(self.view.field) if self.view.field else None
                self.session()
                self.now += self.random.choice((0, .1, .3))
                if self.random.random() < (.7 if self.view.field and self.has_two(self.view.field) else .3):
                    field = None  # he acts before the Tray has looked
                else:
                    self.look(False)
                now = self.view.item(field) if field else None
                if now and now["rev"] == was["rev"] and self.view.item(now["parent"] or field)["state"] == "open":
                    self.rule(self.view.field == field or self.lines < 30, "his field went", field)
            if self.random.random() < .06:
                self.columns = self.random.choice((1, 5, 19, 20, 24, 44, 52, 60, 90, 150))
                self.lines = self.random.choice((1, 3, 6, 9, 14, 30, 44))
                self.log.append((self.columns, self.lines))
                self.look(True)
                if not self.is_down:
                    self.rule(not self.is_due or not self.view.unsaved(), "words the store doesn't have", self.view.unsaved())
            if self.is_window and not self.is_down and not self.view.missed and self.random.random() < (.1 if self.view.field else .01):
                self.open_again()
            pause = self.random.choice((.05, .2, .5, 1))
            self.is_quiet = pause >= .5 and not is_changed  # so that no guard of a moment keeps a letter from acting
            events = self.event(is_changed)
            for n, event in enumerate(events):
                if event in ("locked", "free"):
                    self.is_down = event == "locked"
                    self.log.append(event)
                    continue
                if event == "wait":
                    self.now, self.is_quiet = self.now + traywindow.QUIET + .2, not is_changed
                    continue
                self.now += pause
                self.log.append((round(self.now, 2), event))
                self.press(event, n > 0 and isinstance(events[n - 1], Text) and pause < trayview.STILL)
                self.look(True)
                if self.typed and self.view.typing_on() == self.typed[0]:
                    item = self.view.item(self.typed[0]) or {}
                    is_value = event.text == TOKEN and not self.view.doing and (item.get("parent") or item.get("kind") == "waiting")
                    self.rule(self.view.words(self.typed[0]) == (self.was_typed if is_value else self.typed[1]),
                              "a lost letter", event, self.typed, self.view.words(self.typed[0]))
                self.rule(self.is_down or not self.is_due or not self.view.unsaved(), "words the store doesn't have", self.view.unsaved())
                field = self.view.field
                self.rule(field is None or self.view.stop_of(("typing", field)), "a field he doesn't see", field)
                if self.closed and self.view.unsaved():
                    self.closed = None  # the program says so first (test_window.ItsLife)
                if self.closed:
                    self.rule(self.is_window, "the pane closed")
                    self.start(self.random.random() < .5)
        self.d.close()


def run(seed):
    story = Story(seed)
    try:
        story.run()
    except Broken as e:
        raise Broken(f"seed {seed}", *e.args) from None
    except Exception as e:
        raise Broken(f"seed {seed}", repr(e), *story.log[-12:]) from e


def main(argv):
    seconds, first = float(argv[0]), int(argv[1]) if len(argv) > 1 else 0
    end, seed = time.monotonic() + seconds, first
    while time.monotonic() < end:
        run(seed)
        seed += 1
    print(f"PASS presses: {seed - first} stories from seed {first}, {STEPS} turns each, every rule held")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
