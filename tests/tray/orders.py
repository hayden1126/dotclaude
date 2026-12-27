"""Random orders of what can happen to the Tray's items, checked by books of its own.

  python3 tests/tray/orders.py SECONDS [FIRST_SEED]    # one story per seed, until time is up

A story is 70 events in two repos, a lead and lanes in each, one of them with the same id in both:
ticks, answers, edits, closes, guides of three steps, replies, messages read, landed or dropped, turns
ending or dying, restarts, lanes parked, left and closed. After each event the store has to agree with the books on:

 1. Everything Hayden does on an item reaches its lane, in order, with his words. A closed lane's
    items: its repo's lead.
 2. No other lane is told anything about it, nor lists it, a different repo's lead least of all.
 3. What he did that no session heard and ended its turn on, and the lane's present session hasn't
    heard, waits for it. An answer, value, problem or question, and that something didn't work, waits
    as a wake. So does a tick or a removal of an item the lane needs, the tick that ends a guide, the
    undo of a tick any session was told of, and the end of a problem one was told of.
    What he said of a step that a closing lane never answered waits for the lead again.
 4. An item still ticked or answered is told to each new session, whatever the last one heard. A
    guide's step: to each that starts once every step is done.
 5. The lead's text names, in lanes of its repo with nobody there, exactly what he did since the
    lane last changed the item: all of it while the item is ticked or answered, else from the
    first act on that no session ended its turn on.
 6. A session can't change an item of a different lane, nor one he touched since it last saw it.
 7. He can't finish a step that he said is wrong, or one that builds on such a step or on one to be
    done again, until the session has answered. Steps close and open with their guide, as they were.
    The parts he ticked stay ticked until the step has to be done again.

test_orders.py runs fixed seeds, and test_breakages.py checks that each rule notices a broken store.
"""
import itertools
import os
import random
import sys
import time
from dataclasses import dataclass, field
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "skills", "tray", "scripts"))
import traystore  # noqa: E402  (on sys.path from the line above)

ONE, TWO = "a" * 12, "b" * 12
PARTS = {"p", "q"}
LANES = [f"{ONE}/main", f"{ONE}/x", f"{ONE}/y", f"{ONE}/z", f"{TWO}/main", f"{TWO}/x"]
STEPS = 70
ITEMS = 4  # few, so that much happens to each
AT_ONCE = traystore.AT_ONCE  # as it ships: half the stories have a shorter one
NOW = 100_000.0  # the stories' clock stands still, and the readers' beats are moved instead
RESTARTING, LONG_GONE = 60, 700  # seconds without a session: under and over traystore.GONE

HIS = ["tick", "tick", "answer", "answer", "untick", "value", "problem", "question", "note", "remove"]
ON_GUIDES = ["tick", "fine", "failed"]  # as well, in the stories that have guides: every other pair
WAKES = ("answer", "value", "problem", "question", "failed")
WORDLESS = {"tick": "ticked it", "untick": "took that back", "remove": "took it off the Tray",
            "fine": "isn't wrong after all"}
EVENTS = {"add": 2, "guide": 1, "reply": 1, "again": 1, "part": 1, "him": 9, "edit": 1, "close": 1, "need": 1, "steal": 1, "read": 3, "land": 3,
          "drop": 1, "finish": 2, "die": 2, "turn": 6, "restart": 3, "gone": 1, "back": 1, "park": 1,
          "unpark": 1, "shut": 1}
GUIDES = ("guide", "reply", "again", "part")
NEEDS_A_SESSION = {"add", "guide", "steal", "read", "land", "drop", "finish", "die", "turn", "restart"}


class Broken(AssertionError):
    """The store did something the rules rule out."""


def rule(holds, *what):
    if not holds:
        raise Broken(*what)


@dataclass
class Act:
    number: int
    kind: str
    words: str  # what his line has to say
    event: int  # the store's number for it


@dataclass
class Item:
    lane: str
    need: bool
    state: str = "open"
    is_off: bool = False  # closed, and it was he who took it off the Tray
    kind: str = "step"
    guide: int | None = None  # the guide it is a step of
    needs: tuple = ()         # the steps it builds on
    was: str | None = None    # its state before it closed with its guide
    is_wrong: bool = False
    is_again: bool = False
    asks: bool = False        # a step that asks for a value
    parts: set = field(default_factory=set)  # those he ticked
    is_owed: bool = False     # a step of a guide that was done as the present session started
    acts: list = field(default_factory=list)
    since: list = field(default_factory=list)   # his acts since a session last changed it
    before: list = field(default_factory=list)  # those from before it closed its guide, which answers none of them
    told: list = field(default_factory=list)    # every line handed over about it
    heard: set = field(default_factory=set)     # numbers of the acts the present session was told
    ever: set = field(default_factory=set)      # of those any session was told
    ended: set = field(default_factory=set)     # and of those a session ended its turn on


def ids_and_lines(text):
    return [(int(line[3:].split(" ")[0]), line) for line in text.splitlines() if line.startswith("- T")]


def key_of(lane):
    return lane.split("/")[0]


class Story:
    def __init__(self, store, seed):
        self.store, self.random = store, random.Random(seed)
        self.d = store.connect(":memory:")
        self.has_guides = seed // 2 % 2 == 0
        self.his = HIS + ON_GUIDES if self.has_guides else HIS
        self.events = {name: weight for name, weight in EVENTS.items() if self.has_guides or name not in GUIDES}
        self.lanes = list(LANES)
        self.session = {lane: f"{lane} 0" for lane in LANES}
        self.away, self.parked = {}, set()
        self.items = {}
        self.flying = dict.fromkeys(LANES)  # read for a session and not in its context yet
        self.unended = {lane: [] for lane in LANES}  # heard in its turn: (marks, {item: numbers})
        self.acts = 0

    # ---- the store, as a session calls it
    def op(self, lane, **request):
        at = self.store.At(lane, "", "")
        try:
            return self.store.op(self.d, at, self.session[lane], request)
        except self.store.Refused as e:
            return {"error": str(e)}  # practices-allow: SEC-08 a refusal written for the caller

    def rev(self, i):
        return self.d.execute("select rev from item where id=?", (i,)).fetchone()[0]

    def beat(self, lane, ago):
        self.d.execute("update reader set beat=? where scope=?", (NOW - ago, lane))

    # ---- the events
    def event(self, n):
        name = self.random.choices(list(self.events), self.events.values())[0]
        i = self.random.choice(list(self.items)) if self.items else None
        if i is None:
            name = "add"
        elif name in ("add", "guide") and len(self.items) >= ITEMS:
            name = "him"
        lane = self.random.choice(self.lanes)
        if i and name not in ("add", "guide") and self.random.random() < .5:
            lane = self.items[i].lane  # where something happens more often than elsewhere
        if lane in self.away and name in NEEDS_A_SESSION:
            return
        getattr(self, name)(lane, i, n)

    def add(self, lane, _, n):
        need = self.random.random() < .4
        i = self.op(lane, action="add", kind="step", title=f"t{n}.", waits=need)["id"]
        self.items[i] = Item(lane, need)

    def guide(self, lane, _, n):
        """Three steps, the second on the first and the third on the second. The first has parts, the second
        asks for a value."""
        got = self.op(lane, action="add", kind="guide", title=f"g{n}.", steps=[
            {"title": f"s{n}-1.", "body": {"parts": [*PARTS]}}, {"title": f"s{n}-2.", "body": {"needs": [1], "ask": "?"}},
            {"title": f"s{n}-3.", "body": {"needs": [2]}}])
        self.items[got["id"]] = Item(lane, False, kind="guide")
        for k, i in enumerate(got["steps"]):
            self.items[i] = Item(lane, False, guide=got["id"], needs=tuple(got["steps"][k - 1:k]) if k else (), asks=k == 1)

    def steps(self, guide):
        return [item for item in self.items.values() if item.guide == guide]

    def is_shut(self, item):
        """Whether it is a step of a closed guide, and so out of reach."""
        return item.guide is not None and self.items[item.guide].state == "closed"

    def is_done(self, item):
        """Whether the item ends a guide: a step, and every one that is on it is done."""
        return item.guide is not None and item.state in ("ticked", "answered") and all(
            step.state != "open" for step in self.steps(item.guide))

    def is_paused(self, item):
        return item.is_wrong and item.guide is not None or self.is_held(item)

    def is_held(self, item):
        return any(self.items[n].state != "closed" and (
            self.items[n].is_wrong or self.items[n].is_again and self.items[n].state == "open"
            or self.is_held(self.items[n])) for n in item.needs)

    def may(self, item, do):
        """Whether he can do it to the item as it is: rule 7, and what goes on which kind."""
        if item.guide and do in ("tick", "answer", "value") and item.asks != (do != "tick"):
            return False
        if self.is_shut(item) or item.guide and do == "remove" or item.kind == "guide" and do in (
                "tick", "answer", "value", "problem", "fine", "failed"):
            return False
        if do == "untick":
            return item.state != "open"
        if item.state == "closed" or do == "tick" and item.state != "open" or do == "fine" and not item.is_wrong:
            return False
        return do not in ("tick", "answer", "value") or not self.is_paused(item)

    def part(self, _, i, n):
        """He ticks a part of a step, or takes that back."""
        item, text = self.items[i], self.random.choice(sorted(PARTS))
        is_on = text not in item.parts
        may = item.guide and not item.needs and item.state == "open" and not (is_on and self.is_paused(item))
        try:
            self.store.tick_part(self.d, key_of(item.lane), i, self.rev(i), text, is_on)
        except self.store.Refused:
            rule(not may, "a part he can tick", i, text)
        else:
            rule(may, "a part he can't tick", i, text)
            item.parts ^= {text}

    def with_steps(self, i, item, is_open):
        """The guide closed or opened, and its steps with it."""
        for step in self.steps(i) if item.kind == "guide" else ():
            if is_open and step.was:
                step.state, step.was = step.was, None
            elif not is_open and step.state != "closed":
                step.state, step.was = "closed", step.state

    def him(self, _, i, n):
        item, do, rev = self.items[i], self.random.choice(self.his), self.rev(i)
        may = self.may(item, do)
        act = {"id": i, "rev": rev, "do": do, "text": None if do in WORDLESS else f"{do}-{n}."}
        for key, allowed in ((TWO if key_of(item.lane) == ONE else ONE, False),
                             (key_of(item.lane), may)):
            try:
                self.store.hayden(self.d, key, act)
                done = True
            except self.store.Refused:
                done = False
            rule(done == allowed, "his act", do, item.state, key, done)
        if not may:
            return
        if do == "answer" and item.guide:
            do = "value"  # what a step takes
        item.state = {"tick": "ticked", "answer": "answered", "value": "answered", "untick": "open",
                      "remove": "closed"}.get(do, item.state)
        item.is_off = item.state == "closed"
        item.is_wrong = do == "problem" or item.is_wrong and do != "fine"
        if do in ("remove", "untick"):
            self.with_steps(i, item, do == "untick")
        self.acts += 1
        event = self.d.execute("select max(seq) from event").fetchone()[0]
        made = Act(self.acts, do, act["text"] or WORDLESS[do], event)
        item.acts.append(made)
        item.since.append(made)
        if item.lane not in self.away:
            rule("error" in self.op(item.lane, action="edit", id=i, rev=rev, title="z"),
                 "an edit over an act it hasn't seen")  # rule 6

    def changed(self, item, state):
        """Its lane changed the item, so it acted on what it had heard."""
        item.state, item.is_off, item.is_wrong, item.since, item.before = state, False, False, [], []
        item.ended |= item.heard

    @staticmethod
    def is_unanswered(item):
        return item.is_wrong or any(act.kind in ("question", "failed") for act in item.before + item.since)

    def edit(self, _, i, n):
        item = self.items[i]
        if item.lane not in self.away:
            got = self.op(item.lane, action="edit", id=i, rev=self.rev(i), title=f"e{n}.")
            rule(("error" in got) == self.is_shut(item), "an edit", i, got)
            if self.is_shut(item):
                return
            if item.state != "open":
                item.is_again = False
            if item.guide and not item.needs and item.state in ("ticked", "answered"):
                item.parts = {*PARTS}  # he had done it whole
            if item.state == "closed":
                self.with_steps(i, item, True)
            self.changed(item, "open")

    def again(self, _, i, n):
        item = self.items[i]
        if item.lane not in self.away and item.guide and item.state in ("ticked", "answered"):
            self.op(item.lane, action="edit", id=i, rev=self.rev(i), again=f"a{n}.")
            self.changed(item, "open")
            item.is_again, item.parts = True, set()

    def reply(self, _, i, n):
        item = self.items[i]
        if item.lane not in self.away and item.guide and item.state != "closed":
            self.op(item.lane, action="reply", id=i, rev=self.rev(i), text=f"r{n}.")
            self.changed(item, item.state)

    def close(self, _, i, n):
        item = self.items[i]
        if item.lane in self.away or item.state == "closed":
            return
        got = self.op(item.lane, action="withdraw", id=i, rev=self.rev(i), reason="done")
        steps = [step for step in self.steps(i) if step.state != "closed"]
        if "error" in got:  # a finished step, or a guide with something its session hasn't been told
            rule(item.guide and item.state != "open" or any(
                step.is_owed or {act.number for act in step.acts} - step.heard - step.ended for step in steps),
                "it can't close", i, got)
            return
        rule(not item.guide or item.state == "open", "a finished step closed alone", i)
        rule(not any(act.kind in ("value", "question", "failed") and act.number not in step.heard | step.ended
                     for step in steps for act in step.acts), "a guide closed over what its session never heard", i)
        self.with_steps(i, item, False)
        self.changed(item, "closed")
        for step in steps:
            wrong, before = step.is_wrong, step.before + step.since
            self.changed(step, "closed")
            step.is_wrong, step.before = wrong, before

    def need(self, _, i, n):
        item = self.items[i]
        if item.lane not in self.away and not self.is_shut(item):
            got = self.op(item.lane, action="edit", id=i, rev=self.rev(i), waits=not item.need)
            rule(("error" in got) == (item.state == "closed"), "a wait for a closed item", i, got)
            if item.state != "closed":
                item.need = not item.need

    def steal(self, lane, i, n):
        if self.items[i].lane != lane:
            action, more = self.random.choice([("edit", {"title": "x"}), ("withdraw", {"reason": "done"})])
            got = self.op(lane, action=action, id=i, rev=self.rev(i), **more)
            rule("error" in got, "a different lane changed it", lane, i)  # rule 6

    def read(self, lane, *_):
        if not self.flying[lane]:
            pending = self.op(lane, action="turn")["pending"]
            self.flying[lane] = pending and {**pending, "at": self.acts}

    def land(self, lane, *_):
        """What was read gets into the session's context."""
        message, self.flying[lane] = self.flying[lane], None
        if not message:
            return
        self.op(lane, action="confirm", seqs=message["seqs"])
        new, last = {}, {}
        for mark in message["seqs"]:  # two ticks read the same, and a cut can fall between them
            i, _, end = map(int, mark.split("/"))
            last[i] = end
        for i, line in ids_and_lines(message["text"]):
            rule(i in self.items and self.items[i].lane == lane,
                 "told of a different lane's item", lane, line)  # rule 2
            item = self.items[i]
            item.told.append(line)
            told = [act for act in item.acts if act.event <= last[i]]
            hit = {act.number for act in self.meant_by(told, line) if act.number <= message["at"]}
            item.heard |= hit
            item.ever |= hit
            new[i] = new.get(i, set()) | hit
        for i, line in ids_and_lines(message["text"]):
            unseen = [act for act in self.items[i].acts
                      if act.number <= message["at"] and act.number not in self.items[i].ever]
            rule("(rev " not in line or not unseen, "a rev, though he did more", line)  # rule 6
        self.unended[lane].append((message["seqs"], new))

    def meant_by(self, acts, line):
        """His acts a line tells of. A hand-over names the item's state, so the act behind it."""
        if "handed it over" not in line:
            return [act for act in acts if act.words in line]
        kinds = ("tick",) if ': "ticked' in line else ("answer", "value") if ': "answered' in line else ()
        return [act for act in acts if act.kind in kinds][-1:]

    def drop(self, lane, *_):
        self.flying[lane] = None

    def finish(self, lane, *_):
        """The session's turn ends with an answer."""
        for marks, new in self.unended[lane]:
            self.op(lane, action="finished", seqs=marks)
            for i, numbers in new.items():
                self.items[i].ended |= numbers
        self.unended[lane] = []

    def die(self, lane, *_):
        """The turn breaks off, so all it had heard waits again. A newer message may still be on its
        way in, or may have been the turn's first."""
        self.read(lane)
        if self.random.random() < .5:
            self.land(lane)
        for marks, new in self.unended[lane]:
            self.op(lane, action="again", seqs=marks)
            for i, numbers in new.items():
                self.items[i].heard -= numbers
        self.unended[lane] = []

    def turn(self, lane, *_):
        """A whole turn at once, so that longer stories fit in 70 events."""
        self.read(lane)
        self.land(lane)
        self.finish(lane)

    def restart(self, lane, _, n):
        self.leaves(lane)
        self.session[lane] = f"{lane} {n}"
        for item in self.items.values():
            if item.lane == lane:
                item.heard, item.is_owed = set(), self.is_done(item)
        self.beat(lane, self.store.LEASE + 1)
        self.store.take(self.d, lane, self.session[lane])

    def leaves(self, lane):
        self.flying[lane], self.unended[lane] = None, []

    def gone(self, lane, *_):
        if not lane.endswith("/main"):
            self.away[lane] = self.random.choice([RESTARTING, LONG_GONE])
            self.leaves(lane)
            self.beat(lane, self.away[lane])

    def back(self, lane, i, n):
        if lane in self.away:
            del self.away[lane]
            self.restart(lane, i, n)

    def park(self, lane, *_):
        if not lane.endswith("/main"):
            self.parked.add(lane)

    def unpark(self, lane, *_):
        self.parked.discard(lane)

    def shut(self, lane, *_):
        if lane.endswith("/main") or self.random.random() < .6:
            return
        key, lane_id = lane.split("/")
        self.store.give_to_lead(self.d, key, lane_id)
        self.lanes.remove(lane)
        self.away.pop(lane, None)
        self.parked.discard(lane)
        self.unended[lane] = []
        for item in self.items.values():
            if item.lane == lane:
                item.lane, item.heard, item.is_owed = f"{key}/main", set(), False
                if not item.guide:
                    item.since = []
                elif item.state != "closed" and self.is_unanswered(item):
                    item.ended -= {act.number for act in item.before + item.since}  # nobody answered, so the lead hears it all

    # ---- the rules
    def check(self):
        for i, item in self.items.items():
            if item.lane not in self.away:
                self.check_waiting(i, item)
            if item.kind == "guide" and item.state == "open":
                self.check_steps(i)
        for lane in self.lanes:
            if lane not in self.away:
                self.check_list(lane)
        self.check_left_alone(f"{ONE}/main")
        self.check_left_alone(f"{TWO}/main")

    def check_steps(self, guide):
        """Rule 7: each step is as he left it, whatever became of the others."""
        found = {step["id"]: (step["state"], step["parts"]) for step in self.store.steps_of(self.d, guide)}
        want = {i: (item.state, item.parts) for i, item in self.items.items()
                if item.guide == guide and item.state != "closed"}
        rule(found == want, "the steps", guide, want, found)

    def check_waiting(self, i, item):
        """Rules 3 and 4."""
        waiting = [w for w in self.store.waits_for(self.d, item.lane) if w.item == i]
        text = "\n".join(self.store.event_line(w.row, e) for w in waiting for e in w.news)
        wakes = any(w.how == "wake" for w in waiting)
        for act in item.acts:
            if act.number in item.heard | item.ended:
                continue
            handed = act.kind in ("tick", "answer", "value") and f': "{item.state}' in text
            rule(act.words in text or handed, "not waiting", i, act, text)
            alarms = [a for a in item.acts if a.kind == "problem" and a in item.since]
            if act.kind in WAKES and not (act.kind == "problem" and any(
                    a.kind == "fine" and a.number > act.number for a in item.acts)):
                rule(wakes, "doesn't wake", i, act, waiting)
            if act.kind == "fine" and act in item.since:
                before = max((a.number for a in item.acts if a.kind == "fine" and a.number < act.number), default=0)
                rule(wakes or not any(before < a.number < act.number and a.number in item.ever for a in alarms),
                     "the end of a problem a session had heard of doesn't wake", i, act, waiting)
            if act.kind == "tick" and act is item.acts[-1] and self.is_done(item):
                rule(wakes, "the end of a guide doesn't wake", i, act, waiting)
            if act.kind == "remove" and not any(  # one he took back isn't why it is closed
                    a.kind == "untick" and a.number > act.number for a in item.acts):
                needed = item.need or any(step.need and step.was == "open" for step in self.steps(i))
                rule(wakes or not needed or item.state != "closed",
                     "it stops for an item he took off", i, act, waiting)
            if act.kind == "untick":
                undone = [a for a in item.acts if a.number < act.number
                          and a.kind in ("tick", "answer", "value", "remove", "untick")]
                last = max((n for n, a in enumerate(undone) if a.kind == "untick"), default=-1)
                since = {a.number for a in item.since}
                undone = [a for n, a in enumerate(undone) if n == len(undone) - 1
                          or n > last and a.number in since]
                rule(wakes or not any(a.number in item.ever for a in undone),
                     "the undo of something a session had heard doesn't wake", i, act, waiting)
        for state, kinds in (("ticked", ("tick",)), ("answered", ("answer", "value"))):
            if item.state == state and (not item.guide or item.is_owed) and not any(
                    act.kind in kinds and act.number in item.heard for act in item.acts):
                rule(state in text or "gave the value" in text, "not told to this session", i, state, waiting)
                rule(wakes or state == "ticked" and not item.need and not self.is_done(item),
                     "still waits and doesn't wake", i, state, waiting)

    def check_list(self, lane):
        """Rule 2: a lane lists its own open items, a lead its repo's, and with them each that he took off
        until a session has ended its turn on that. Where the store will tell it once more, it stays.
        A step he did nothing on may be left out."""
        listed = {item["id"]: item["state"] for item in self.op(lane, action="list")["items"]}
        lead = lane.endswith("/main")
        want = {i: item.state for i, item in self.items.items()
                if (item.state != "closed" or item.is_off and (
                    item.acts[-1].number not in item.ended
                    or i in {w.item for w in self.store.waits_for(self.d, item.lane)}))
                and (item.lane == lane or lead and key_of(item.lane) == key_of(lane))}
        for i in {*want} - {*listed}:
            item = self.items[i]
            if item.guide and item.state == "open" and not (item.need or item.is_wrong or any(
                    act.kind in ("question", "failed", "note") for act in item.before + item.since)):
                del want[i]
        rule(listed == want, "the list", lane, want, listed)

    def check_left_alone(self, lead):
        """Rule 5."""
        said = {}
        with mock.patch.object(self.store, "AT_ONCE", AT_ONCE):  # it all: a count ends it
            alone = self.op(lead, action="turn", lead=True)["alone"]
        for i, line in ids_and_lines(alone):
            said.setdefault(i, []).append(line)
        want = {}
        for i, item in self.items.items():
            empty = self.away.get(item.lane) == LONG_GONE or (
                item.lane in self.away and item.lane in self.parked)
            if key_of(item.lane) == key_of(lead) and empty and not item.was:
                is_unanswered = item.guide and item.state != "closed" and self.is_unanswered(item)
                is_told_whole = item.state in ("ticked", "answered") or is_unanswered  # as when the lane closes
                is_ended = lambda act: act.number in item.ended and not is_told_whole
                acts = item.before * bool(is_unanswered) + item.since
                want[i] = [act.words for act in itertools.dropwhile(is_ended, acts)]
        for i in {*said, *want}:
            words, lines = want.get(i, []), said.get(i, [])
            rule(len(words) == len(lines) and all(w in x for w, x in zip(words, lines)),
                 "the lead's line", lead, i, words, lines)

    def settle(self):
        """Everybody is back and every turn ends: then nothing waits any more, and rule 1 holds."""
        for lane in list(self.away):
            self.back(lane, None, "end")
        for lane in self.lanes:
            for _ in range(STEPS):
                self.turn(lane)
            rule(self.op(lane, action="turn")["pending"] is None, "never settles", lane)
        for i, item in self.items.items():
            words = [act.words for act in item.acts]
            for w in words:
                rule(any(w in line for line in item.told), "lost", i, w, item.told)
            first = [next(j for j, line in enumerate(item.told) if w in line)
                     for w in words if w not in WORDLESS.values()]
            rule(first == sorted(first), "out of order", i, item.told)
            for kind, w in WORDLESS.items():
                rule(sum(w in line for line in item.told) >= sum(a.kind == kind for a in item.acts),
                     "lost one", kind, i, item.told)

    def run(self):
        for lane in self.lanes:
            self.store.take(self.d, lane, self.session[lane])
        for n in range(STEPS):
            self.event(n)
            self.check()
        self.settle()


def run(seed, store=traystore):
    """One story. Raises Broken when the store breaks a rule."""
    story = Story(store, seed)

    def parked(at, lane_id):
        return f"{at.key}/{lane_id}" in story.parked

    at_once = AT_ONCE if seed % 2 else 200  # every other story: two or three lines a message
    with mock.patch.multiple(store, now=lambda: NOW, is_parked=parked, AT_ONCE=at_once):
        try:
            story.run()
        finally:
            story.d.close()


def main(argv):
    seconds, first = float(argv[0]), int(argv[1]) if len(argv) > 1 else 0
    end, seed = time.monotonic() + seconds, first
    while time.monotonic() < end:
        try:
            run(seed)
        except Broken as e:
            print(f"FAIL orders: seed {seed}: {e}")
            return 1
        seed += 1
    print(f"PASS orders: {seed - first} stories from seed {first}, {STEPS} events each, every "
          "rule held")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
