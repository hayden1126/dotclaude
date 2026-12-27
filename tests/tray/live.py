"""The Tray in real Claude Code sessions with scripted replies: the tool, delivery, restarts, lead and
lanes, and the check of each reply. rig.py has the moving parts; nothing is billed.

  python3 tests/tray/live.py                  # every case, several at a time
  python3 tests/tray/live.py wake after_esc   # these

Prints a PASS or FAIL line per check and ends with `LIVE exit N`. Needs tmux and `claude`, so run it
with the Bash sandbox off. test_live.py runs the same cases under unittest."""
import contextlib
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rig import REFUSE, Session, World, bash, call, hold, lanelib, no_real_state, say, traystore

JOBS = 6
CASES = {}
NOBODY = "Nobody is in these lanes"
OPEN = "Open on the Tray"
PARK = """import sys
sys.path.insert(0, sys.argv[1])
import lanelib
repo = lanelib.Repo(*sys.argv[2:4])
lane = lanelib.read_record(repo, sys.argv[4])
lanelib.write_json(repo.parked_path(lane["id"]), {
    "lane": lane["id"], "created": lane["created"], "path": lane["path"],
    "parked": lanelib.now_iso()})"""


def case(f):
    CASES[f.__name__] = f
    return f


def run(name: str) -> list[tuple[str, bool, str]]:
    """One case in a world of its own: its checks as (what, ok, why)."""
    checks = []

    def check(what, ok, why=""):
        checks.append((f"{name}: {what}", bool(ok), "" if ok else str(why)))

    world = None
    try:
        world = World()
        CASES[name](world, check)
    except Exception:  # a case that breaks off is a failure, with what the screen showed
        checks.append((f"{name}: ran to its end", False, traceback.format_exc()[-2500:]))
    finally:
        if world:
            world.close()
    return checks


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)  # macOS has no /proc
    except ProcessLookupError:
        return False
    return True


# ---- the tool --------------------------------------------------------------------------------------
@case
def tool(world, check):
    """What Claude is offered, what it can't do, and a store that is broken."""
    s = world.session().start()
    first, last = s.play("go", [call(action="add", kind="step", title="Run migration.sql",
                                     waits=True)], [say("A")])
    spec = next((t for t in first.body["tools"] if t["name"] == "mcp__tray__tray"), {})
    check("offered in full from the first turn", spec.get("input_schema", {}).get("properties"), spec)
    check("add needs no permission prompt, and the store fills in lane and author",
          s.sql("select scope,author,title from item")[0][0] == s.scope, s.sql("select * from item"))
    check("the item waits", s.sql("select need from follow") == [(1,)])
    s.play("tick", [call(action="tick", id="T1")], [say("B")])
    check("it can't tick", s.state(1) == "open", s.requests[-1].text[-300:])
    s.play("forge", [call(action="add", kind="step", title="forged", lane="lane-b", scope="x/y",
                          author="Hayden", actor="Hayden")], [say("C")])
    check("it can't file for a different lane or as somebody else",
          s.sql("select scope,author from item where title='forged'")
          == s.sql("select scope,author from item where id=1"), s.sql("select * from item"))
    os.rename(s.db, f"{s.db}.gone")
    os.mkdir(s.db)
    s.play("down", [call(action="add", kind="step", title="lost")], [say("D")])
    check("store broken: it is told to list things in the reply",
          "as you would without it" in s.requests[-1].text, s.requests[-1].text[-300:])


@case
def plan_mode(world, check):
    """Lanes start in plan mode: the tool must work there, without a prompt."""
    s = world.session().start("--permission-mode", "plan").reads()
    s.play("go", [call(action="add", kind="step", title="FROM-PLAN", waits=True)], [say("A")])
    check("the session is in plan mode", "plan mode" in s.screen().lower(), s.screen()[-600:])
    check("it files", s.sql("select title from item") == [("FROM-PLAN",)], s.requests[-1].text[-600:])
    s.play("edit", [call(action="edit", id="T1", rev=1, title="CHANGED")], [say("B")])
    check("it edits", s.sql("select title from item") == [("CHANGED",)], s.requests[-1].text[-600:])
    s.he("tick", 1)
    s.hears('"CHANGED": Hayden ticked it')
    rev = s.sql("select rev from item")[0][0]
    s.play("close", [call(action="withdraw", id="T1", rev=rev, reason="done")], [say("C")])
    check("a tick wakes it, and it withdraws", s.state(1) == "closed", s.requests[-1].text[-600:])


@case
def hidden_characters(world, check):
    s = world.session().start()
    s.play("title", [call(action="add", kind="step", title="a\u202eb")], [say("A")])
    s.play("body", [call(action="add", kind="step", title="ok", body={"copy": "rm x\u200b"})],
           [say("B")])
    refused = s.requests[-1].text
    check("refused in the title and in the details", not s.sql("select 1 from item"),
          s.sql("select * from item"))
    check("the refusal names the character", "200B" in refused.upper(), refused[-300:])


@case
def folder(world, check):
    """An item goes to the lane the session started in."""
    s = world.session()
    (s.work / "sub").mkdir()
    s.start()
    s.play("cd", [("tool", "Bash", {"command": "cd sub", "description": "move"})],
           [call(action="add", kind="note", title="AFTER-CD")], [say("x")])
    check("after a cd too", s.sql("select scope from item") == [(s.scope,)], s.sql("select * from item"))


@case
def subagent(world, check):
    """A subagent files under its session's lane, and its turn is not the session's."""
    s = world.session().start().reads()
    s.script.agent_replies = [[call(action="add", kind="step", title="FROM-AGENT")], [say("done")]]
    s.play("go", [("tool", "Agent", {"description": "b", "prompt": "SUBAGENT-TASK",
                                     "subagent_type": "general-purpose"})], [say("END")])
    check("filed under the session's lane", s.sql("select scope,author from item where "
          "title='FROM-AGENT'")[:1] and s.sql("select scope from item") == [(s.scope,)],
          s.script.agent and s.script.agent[-1].text[-300:])
    s.he("answer", s.file(kind="question", title="LATER"), "yes")
    s.hears('"LATER": Hayden answered: "yes"')
    check("and the session still hears him", True)


# ---- off --------------------------------------------------------------------------------------------
@case
def switched_off(world, check):
    """Off is as if the plugin weren't there."""
    s = world.session(main=world.repo(tray=False)).start()
    s.play("hello", [say("Waiting on you:\n- pick a name")])
    with_plugin = s.requests[-1]
    check("no store, no bell", not s.db.exists() and not s.calls("follow") and not s.calls("op"))
    world.tmux("kill-pane", "-t", s.pane)
    (world.home / ".claude/skills/tray").rename(world.root / "gone")
    s.start()
    without = s.play("hello", [say("x")])[-1]
    check("the same tools and the same prompt as without the plugin",
          with_plugin.tools == without.tools and with_plugin.last_prompt == without.last_prompt,
          (set(with_plugin.tools) ^ set(without.tools), with_plugin.last_prompt[-300:],
           without.last_prompt[-300:]))
    check("no tray tool", not any("tray" in t for t in with_plugin.tools))


@case
def switched_off_midway(world, check):
    s = world.session().start().reads()
    s.play("one", [call(action="add", kind="step", title="KEPT", waits=True)], [say("x")])
    off = world.lane_cli("init", "--no-tray", cwd=s.main_checkout)
    check("lane init --no-tray works", off.returncode == 0, off.stderr)
    bell = s.calls("follow")[-1]["pid"]
    s.wait(lambda: not alive(bell), 10, "the bell's end")
    s.he("tick", 1)
    before = len(s.requests)
    time.sleep(3)
    check("a tick wakes nobody", len(s.requests) == before)
    s.play("two", [say("Waiting on you:\n- pick a name")])
    check("nothing is added to a prompt, and a list in the reply stays",
          "Hayden ticked" not in s.requests[-1].text and len(s.requests) == before + 1)
    s.play("three", [call(action="list")], [say("x")])
    check("the tool, if still tried, says so", "No such tool" in s.requests[-1].text
          or "switched off" in s.requests[-1].text, s.requests[-1].text[-300:])


# ---- delivery ----------------------------------------------------------------------------------------
@case
def wake(world, check):
    s = world.session()
    plain = s.file(kind="step", title="PLAIN")
    needed = s.file(kind="step", title="NEEDED", waits=True)
    asked = s.file(kind="question", title="LAYOUT")
    s.start().reads().play("hello")
    check("the first prompt carries the open items, once",
          s.count(OPEN) == 1 and "NEEDED" in s.requests[-1].text)
    before = len(s.requests)
    s.he("tick", plain)
    time.sleep(4)
    check("idle: a plain tick doesn't wake it", len(s.requests) == before)
    s.play("next")
    check("it goes along with his next message",
          s.count('"PLAIN": Hayden ticked') == 1 and s.count(OPEN) == 1)
    s.he("tick", needed)
    s.hears('"NEEDED": Hayden ticked')
    s.he("answer", asked, "Tabs")
    s.hears('"LAYOUT": Hayden answered: "Tabs"')
    check("a tick it waits on, and an answer, wake it", True)
    check("each arrived once", s.untold() == 0 and all(
        s.count(f'"{t}": Hayden') == 1 for t in ("PLAIN", "NEEDED", "LAYOUT")))


@case
def working(world, check):
    s = world.session()
    steps = [s.file(kind="step", title=f"S{i}") for i in range(3)]
    asked = s.file(kind="question", title="LAYOUT")
    s.start().reads()
    s.begin("go", [bash(4)], [bash(2)], [say("END")])
    for step in steps:
        s.he("tick", step)
    s.he("answer", asked, "Tabs")
    at = s.hears('"LAYOUT": Hayden answered: "Tabs"')
    s.wait(lambda: "END" in s.screen(), 20, "the end")
    check("while it works: enters after the tool call under way, in the same turn", at == 2, at)
    check("four changes made together arrive as one message",
          s.count("From the Tray") - s.count(OPEN) == 1 and s.count('"S0": Hayden') == 1,
          s.count("From the Tray"))


@case
def only_writing(world, check):
    """While it only writes text, a plain tick starts no turn; a wake the store failed is retried."""
    s = world.session()
    (s.ctl / "again").write_text("4")
    late, retry = s.file(kind="step", title="LATE-TICK"), s.file(kind="question", title="RETRY")
    s.start().reads()
    s.begin("go", [say("slow " * 30, 6)])
    s.he("tick", late)
    s.settle()
    time.sleep(2)
    check("a plain tick starts no turn", len(s.requests) == 1 and s.untold() == 1, len(s.requests))
    (s.ctl / "fail").touch()
    s.he("answer", retry, "go")
    time.sleep(2.5)
    early = s.seen("Hayden answered")
    (s.ctl / "fail").unlink()
    s.hears('"RETRY": Hayden answered: "go"')
    check("a wake that failed is tried again by itself",
          not early and s.count('"RETRY": Hayden answered') == 1 and s.untold() == 0)


@case
def overtaken(world, check):
    s = world.session()
    plain, asked = s.file(kind="step", title="PLAIN"), s.file(kind="question", title="LAYOUT")
    s.start().reads().play("hello")
    s.he("tick", plain)
    time.sleep(1.5)
    s.he("answer", asked, "Tabs")
    s.hears("Hayden answered")
    check("an answer after a plain tick brings the tick along",
          s.count('"PLAIN": Hayden ticked') == 1 and s.untold() == 0)
    s.he("tick", s.file(kind="step", title="PLAIN-2"))
    time.sleep(1.5)
    s.kill()
    before = s.restart("RESUME")
    s.wait(lambda: len(s.requests) > before, 25, "the resume")
    first = s.requests[before].text
    check("a plain tick before a kill reaches the next session", '"PLAIN-2": Hayden ticked' in first)
    check("which can also read an answer the last one had already", 'answered "Tabs"' in first, first[-600:])


@case
def guide(world, check):
    """A guide's steps are quiet until something needs the session."""
    s = world.session()
    g = s.file(kind="guide", title="GUIDE")
    steps = [s.file(kind="step", title=f"g{i}", parent=g, body={"ask": "the ID"} if i == 2 else {}) for i in range(4)]
    s.start().reads()
    s.begin("go", [bash(5)], [bash(1)], [say("END")])
    s.he("tick", steps[0])
    s.wait(lambda: "END" in s.screen(), 20, "the end")
    time.sleep(1.5)
    check("a tick on one doesn't enter a running turn, nor wake it after",
          not s.seen("Hayden ticked") and s.untold() == 1)
    s.he("problem", steps[1], "old menu")
    s.hears('says it\'s wrong: "old menu"')
    s.he("value", steps[2], "proj-42")
    s.hears('gave the value: "proj-42"')
    s.he("question", steps[2], "which tab?")
    s.hears('asks: "which tab?"')
    check("a problem, a pasted value and a question each wake it", True)
    s.type("/clear")
    time.sleep(3)
    s.play("again")
    now = s.requests[-1].text
    check("after /clear his words are still there to read",
          all(x in now for x in ("old menu", "proj-42", "which tab?")), now[-500:])


@case
def finished_in_time(world, check):
    """What enters a turn counts as finished when that turn ends, however it got in."""
    s = world.session()
    item = s.file(kind="step", title="ASKED")
    s.start().reads().play("hello")
    s.begin("go", [say("slow " * 20, 4), bash(2)], [say("END")])
    s.he("question", item, "prod?")
    s.wait(lambda: "END" in s.screen(), 20, "the end")
    time.sleep(2)
    check("asked while it writes, answered in that turn",
          s.count('asks: "prod?"') == 1 and s.finished(item), s.sql("select * from follow"))
    s.begin("go", [say("slow " * 20, 4)], [say("OWN-TURN")])
    s.he("question", item, "when?")
    s.wait(lambda: "OWN-TURN" in s.screen(), 20, "a turn of its own")
    time.sleep(2)
    check("asked during its last words: a turn of its own, finished with that one",
          s.count('asks: "when?"') == 1 and s.finished(item), s.sql("select * from follow"))


@case
def taken_back(world, check):
    """He types while it works, then takes the message back out of the queue."""
    s = world.session()
    g = s.file(kind="guide", title="G")
    steps = [s.file(kind="step", title=f"g{i}", parent=g) for i in range(3)]
    s.start().reads().play("hello")
    s.begin("work", [bash(9)], [say("END")])
    s.he("tick", steps[0])
    time.sleep(0.5)
    s.type("typed-midway")
    time.sleep(1)
    s.press("Up")
    time.sleep(1)
    s.press("C-u")
    s.wait(lambda: "END" in s.screen(), 20, "the end")
    time.sleep(1.5)
    check("control: the message was taken back", not s.seen("typed-midway"))
    check("the tick it would have carried still waits",
          s.untold() == 1 and not s.seen('"g0": Hayden ticked'))
    s.play("resend")
    check("and goes along with his next message, sent at once",
          s.count('"g0": Hayden ticked') == 1 and s.untold() == 0)
    s.begin("work", [bash(9)], [say("END-2")])
    s.he("tick", steps[1])
    time.sleep(0.5)
    s.type("typed-again")
    time.sleep(1)
    s.press("Up")
    time.sleep(1)
    s.type(" edited")
    s.wait(lambda: "END-2" in s.screen(), 20, "the end")
    time.sleep(3)
    check("taken back, changed and sent again in the same turn: the tick is with it",
          s.seen("typed-again edited") and s.seen('"g1": Hayden ticked') and s.untold() == 0,
          (s.count('"g1": Hayden ticked'), s.untold()))


@case
def behind_an_agent(world, check):
    """A background agent keeps the session from ever being idle."""
    s = world.session()
    item = s.file(kind="step", title="T5")
    s.start().reads().play("hello")
    s.script.agent_replies = [[bash(25)], [say("x")]]
    before = s.begin("go", [("tool", "Agent", {
        "description": "b", "prompt": "SUBAGENT-TASK", "subagent_type": "general-purpose",
        "run_in_background": True})], [say("slow " * 20, 5)], [say("ok")])
    s.wait(lambda: len(s.requests) >= before + 2, 15, "the agent")
    time.sleep(1)
    s.he("tick", item)
    time.sleep(0.5)
    s.type("typed-midway")
    time.sleep(1)
    s.press("Up")
    time.sleep(1)
    s.press("C-u")
    s.settle()
    waits = s.untold()
    s.he("problem", item, "not there")
    s.hears("not there")
    check("with the agent still running, what he took back is offered again, and a problem wakes it",
          waits == 1 and s.seen('"T5": Hayden ticked') and s.untold() == 0
          and len(s.script.agent) == 1, (waits, s.untold(), len(s.script.agent)))


# ---- Esc, errors, rewinds, compactions ------------------------------------------------------------------
@case
def after_esc(world, check):
    """After an Esc, Claude Code lets no plugin start a turn until he types."""
    s = world.session()
    (s.ctl / "again").write_text("3")
    cut, new = s.file(kind="question", title="CUT"), s.file(kind="question", title="NEW")
    plain = s.file(kind="step", title="ONE")
    s.start().reads().play("hello")
    s.begin("long", [bash(20)], [say("x")])
    s.he("answer", cut, "mid")
    time.sleep(1)
    s.press("Escape")
    time.sleep(1)
    s.script.replies = []
    before = len(s.requests)
    time.sleep(4)
    s.he("answer", new, "later")
    s.he("tick", plain)
    time.sleep(4)
    check("nothing typed: neither what he stopped nor a new answer starts it again",
          len(s.requests) == before and s.untold() == 3, (len(s.requests) - before, s.untold()))
    s.play("go on")
    check("his next message brings all of it, once", s.untold() == 0 and all(s.count(x) == 1 for x in (
        '"CUT": Hayden answered', '"NEW": Hayden answered', '"ONE": Hayden ticked')))


@case
def early_esc(world, check):
    """Esc before the reply starts: Claude Code takes the prompt back out of the conversation, and
    what went along with it goes too."""
    s = world.session()
    s.file(kind="note", title="LISTED")
    tick, kept = s.file(kind="step", title="EARLY"), s.file(kind="step", title="KEPT", waits=True)
    s.he("tick", tick)
    s.start().reads()
    for prompt in ("first", "second"):
        s.begin(prompt, [hold(8), say("never")])
        check(f"control: the {prompt} prompt carried it", "EARLY" in s.requests[-1].last_prompt)
        s.press("Escape")
        time.sleep(1.5)
        check("control: and is back in the input box", f"❯\xa0{prompt}" in s.screen()
              or f"❯ {prompt}" in s.screen(), s.screen()[-500:])
        s.press("C-u")
        time.sleep(0.3)
    s.play("third")
    now = s.requests[-1].text
    check("his next message brings it again, with the open items, once",
          now.count('"EARLY": Hayden ticked it') == 1 and now.count(OPEN) == 1 and "LISTED" in now
          and s.finished(tick), now[-900:])
    s.script.replies = [[bash(20)]]
    s.he("tick", kept)
    s.wait(lambda: s.seen('"KEPT": Hayden ticked it'), 12, "the tick")
    time.sleep(1)
    s.press("Escape")
    time.sleep(1.5)
    check("control: that turn ended on nothing", not s.finished(kept))
    s.play("on")
    check("an Esc in a reply under way: Claude still has it, so it isn't told twice",
          s.count('"KEPT": Hayden ticked it') == 1 and s.finished(kept), s.requests[-1].text[-900:])


@case
def long_words(world, check):
    """More than Claude Code lets a plugin add to a prompt: it gets in, once, and can be read whole."""
    s = world.session()
    item = s.file(kind="step", title="PASTED")
    s.start().reads().play("hello")
    s.he("note", item, "x" * 120_000)
    for n in range(60):
        s.he("note", item, f"<{n}>" + "y" * 1900)
    for n in range(8):
        s.play(f"p{n}")
    now = s.requests[-1].text
    check("all of it is told, each part once", s.untold() == 0
          and all(now.count(f"<{n}>") == 1 for n in range(60)), (s.untold(), len(now)))
    check("with the way to the rest", now.count("has all 120000 characters") == 1)


@case
def store_hangs(world, check):
    """A store that never answers holds a prompt up once, not once for every call that waits."""
    s = world.session()
    item = s.file(kind="step", title="SLOW", waits=True)
    s.start().reads().play("hello")
    s.begin("work", [bash(20)] * 3, [say("never")])
    (s.ctl / "hang").touch()
    s.he("tick", item)
    time.sleep(0.7)
    s.press("Escape")
    time.sleep(0.5)
    s.press("C-u")
    before, start = len(s.requests), time.monotonic()
    s.type("typed now")
    s.wait(lambda: len(s.requests) > before, 40, "the request")
    took = time.monotonic() - start
    check("the prompt waits for one call at most", took < 4.5, took)
    start = time.monotonic()
    s.play("and again")
    check("the next one not at all", time.monotonic() - start < 3, time.monotonic() - start)
    (s.ctl / "hang").unlink()
    s.hears('"SLOW": Hayden ticked it', 20)
    check("and once the store answers, the news comes by itself", s.finished(item))


@case
def store_locked(world, check):
    """Somebody else keeps the store locked: the tool calls that start meanwhile don't each hold up
    what he types next."""
    s = world.session()
    item = s.file(kind="step", title="LOCKED")
    s.start().reads().settled()
    s.begin("work", [say("one two three four five six", 4), *[bash(0.5)] * 6],
            *[[bash(0.5)]] * 25, [say("done")])  # so that it can enter at any moment
    s.he("tick", item)
    time.sleep(1.2)  # the bell rings, and with no tool running the tick has to wait
    looks = len(s.calls("op", "turn"))
    with s.store() as d:
        d.execute("begin immediate")
        s.wait(lambda: len(s.calls("op", "turn")) > looks, 8, "the first tool call's look")
        time.sleep(1.3)  # more tool calls start behind it
        start = time.monotonic()
        s.type("typed now")
        s.wait(lambda: s.seen("typed now"), 40, "the request")
        took = time.monotonic() - start
        d.execute("rollback")
    check("the prompt waits for one call at most", took < 4, took)
    s.wait(lambda: s.seen('"LOCKED": Hayden ticked it') or (s.settle(), s.play("next")) and False, 25,
           "the tick")
    check("and once the store answers, a prompt brings the news", True)


@case
def esc_as_it_confirms(world, check):
    """An Esc while the store is told that Claude has the news: Claude Code takes the prompt back out,
    so the news comes again, at once, and the store isn't taken for one that hangs."""
    s = world.session()
    item = s.file(kind="step", title="TAKEN", waits=False)
    s.start().reads().play("hello")
    s.he("tick", item)
    (s.ctl / "slow").touch()
    s.type("first")
    s.wait(lambda: s.calls("op", "confirm"), 8, "the call under way")
    time.sleep(0.4)
    s.press("Escape")
    time.sleep(0.3)
    s.press("C-u")
    (s.ctl / "slow").unlink()
    before, turns = len(s.requests), len(s.calls("op", "turn"))
    s.play("second")
    check("the next prompt asks the store", len(s.calls("op", "turn")) > turns)
    s.wait(lambda: any('"TAKEN": Hayden ticked it' in r.text for r in s.requests[before:])
           or (s.play("third"), False)[1], 20, "the tick")
    check("it is told to the conversation that goes on", True)
    s.settle()
    check("and then finished", s.finished(item), s.sql("select * from follow"))


@case
def esc_after_a_hang(world, check):
    """The wait after a call that hung isn't cut short for good by an Esc in the turn that made it."""
    s = world.session()
    item = s.file(kind="step", title="BACK")
    s.start().reads().settled()
    s.begin("work", [bash(20)], [say("never")])
    s.he("tick", item)
    (s.ctl / "hang").touch()
    s.wait(lambda: s.calls("op", "turn")[-1]["t"] > time.monotonic() - 1, 8, "the call that hangs")
    time.sleep(3.3)  # given up on: from here no call is made for STORE_AGAIN
    s.press("Escape")
    time.sleep(0.5)
    s.press("C-u")
    (s.ctl / "hang").unlink()
    time.sleep(3.5)
    s.play("next")
    check("the next prompt brings the news", '"BACK": Hayden ticked it' in s.requests[-1].text)


@case
def asks_once(world, check):
    """With nothing left to tell, the tool calls of a turn don't ask the store again."""
    s = world.session()
    item = s.file(kind="step", title="ONE", waits=True)
    s.start().reads().play("hello")
    s.he("tick", item)
    s.hears('"ONE": Hayden ticked')
    time.sleep(6)  # the plugin looks once more when its SETTLE is over
    before = len(s.calls("op", "turn"))
    s.play("five", *[[bash(0.1)]] * 5, [say("done")])
    check("one call for the prompt, none for five tool calls",
          len(s.calls("op", "turn")) == before + 1, len(s.calls("op", "turn")) - before)


@case
def cleared_as_it_fails(world, check):
    """The store fails just as he clears a conversation that heard something and never dealt with
    it: the next conversation's first answer doesn't finish it."""
    s = world.session()
    item = s.file(kind="step", title="HALF", waits=True)
    s.start().reads().play("hello")
    s.script.replies = [[bash(20)], [say("never")]]
    s.he("tick", item)
    s.wait(lambda: s.seen('"HALF": Hayden ticked'), 12, "the tick")
    time.sleep(1)
    s.press("Escape")
    time.sleep(1.5)
    (s.ctl / "fail").touch()
    s.type("/clear")
    time.sleep(3)
    (s.ctl / "fail").unlink()
    before = len(s.requests)
    s.play("new")
    check("it is told in the new conversation too",
          any('"HALF": Hayden ticked it' in r.text for r in s.requests[before:])
          and "OK-hello" not in s.requests[-1].text, s.requests[-1].text[-900:])


@case
def cleared_as_it_hangs(world, check):
    """He clears a dead turn's conversation while the store is being asked to tell its news again,
    and that call fails after the clear. What is looked up at the clear has to wait for it, or the
    next conversation's first answer finishes the news."""
    s = world.session()
    item = s.file(kind="step", title="HALF", waits=True)
    s.start().reads().settled()
    s.script.replies = [REFUSE] * 4
    before = len(s.requests)
    s.he("tick", item)
    s.wait(lambda: len(s.requests) >= before + 4 and s.requests[-1].done, 12, "the dead turn")
    time.sleep(0.5)  # the look that follows a confirm is over, and TELL_AGAIN isn't
    (s.ctl / "hang").touch()
    s.wait(lambda: s.calls("op", "again"), 8, "the call that hangs")
    s.type("/clear")
    s.wait(lambda: "OK-hello" not in s.screen(), 5, "the cleared screen")
    waited = time.monotonic() - s.calls("op", "again")[-1]["t"]
    check("the clear came while the call hung", waited < 2.7, waited)
    time.sleep(3.3)  # that call is given up on, after CALL_LIMIT
    (s.ctl / "hang").unlink()
    before = len(s.requests)
    s.play("new", [say("OK-new", 4.5)])  # its end finds the store in use again, after STORE_AGAIN
    s.wait(lambda: any('"HALF": Hayden ticked it' in r.text for r in s.requests[before:]), 12,
           "the tick in the new conversation")
    check("it is told in the new conversation too", True)


@case
def dead_turn(world, check):
    """A turn that dies on an API error is told again, three times at most."""
    s = world.session()
    item = s.file(kind="step", title="PASTE", waits=True)
    s.start().reads().play("hello")
    s.script.replies = [REFUSE] * 4  # Claude Code asks four times, then the turn is dead
    s.he("tick", item)
    s.wait(lambda: s.calls("op", "again"), 20, "the second telling")
    s.wait(lambda: s.requests[-1].done and s.requests[-1].reply != REFUSE, 12, "its reply")
    time.sleep(1.5)
    check("told again by itself", '"PASTE": Hayden ticked' in s.requests[-1].text
          and s.finished(item), s.sql("select * from follow"))
    before = len(s.requests)
    time.sleep(5)
    check("and not once more after that", len(s.requests) == before)
    s.script.replies = [REFUSE] * 60
    tellings = len(s.calls("op", "again"))
    named = s.file(kind="question", title="NAME")
    s.he("answer", named, "Harbor")
    time.sleep(22)
    check("it gives up after three more", len(s.calls("op", "again")) - tellings == 3,
          len(s.calls("op", "again")) - tellings)
    s.script.replies = []
    s.play("back")
    check("his next message settles it", s.finished(named), s.sql("select * from follow"))
    s.script.replies = [REFUSE] * 4
    asked = s.file(kind="question", title="STORE-TOO")
    before = len(s.requests)
    s.he("answer", asked, "Tally")
    s.wait(lambda: len(s.requests) >= before + 4 and s.requests[-1].done, 12, "the dead turn")
    (s.ctl / "fail").touch()
    time.sleep(4.5)
    (s.ctl / "fail").unlink()
    s.wait(lambda: s.finished(asked), 14, "the telling after the store came back")
    check("the store fails at the retry too: it still comes", True)


@case
def rewound(world, check):
    """He rewinds the chat past the message that carried a tick."""
    s = world.session()
    item = s.file(kind="step", title="REWOUND")
    s.start().reads().play("hello")
    s.he("tick", item)
    s.play("carries it")
    check("control: it was told", s.count('"REWOUND": Hayden ticked') == 1 and s.finished(item))
    s.press("Escape", "Escape")
    s.wait(lambda: "ewind" in s.screen(), 8, "the rewind menu")
    s.press("Up")
    time.sleep(0.5)
    s.press("Enter")
    time.sleep(1.5)
    if "Restore" in s.screen():
        s.press("Enter")
    time.sleep(2)
    s.press("C-u")
    s.play("after the rewind")
    now = s.requests[-1].text
    check("control: that message is gone from the chat", "carries it" not in now, s.screen())
    check("the next message lists the item again, ticked", OPEN in now and "ticked" in now, now[-500:])


@case
def compacted(world, check):
    s = world.session()
    s.file(kind="note", title="KEEP-THIS")
    ticked = s.file(kind="step", title="HEARD-EARLY")
    s.start().reads().play("hello")
    s.he("tick", ticked)
    s.play("carries it")
    s.settle()
    check("control: it heard the tick, and nothing waits", s.count('"HEARD-EARLY": Hayden ticked') == 1
          and s.untold() == 0)
    s.script.replies = [[say("SUMMARY")]]
    s.type("/compact")
    time.sleep(6)
    s.play("after")
    now = s.requests[-1].text
    check("control: the conversation before it is gone", "OK-hello" not in now, now[-600:])
    check("after /compact the open items are listed again",
          "On the Tray:" in now and "KEEP-THIS" in now, now[-600:])
    check("the tick it hadn't dealt with too", re.search(r'ticked, rev 2\) "HEARD-EARLY"', now), now[-600:])


@case
def compacted_midway(world, check):
    """Claude Code compacts by itself in the middle of a turn: what was told before is only in a
    summary then, and what he does meanwhile still comes."""
    world.write_settings(autoCompactWindow=100_000)
    s = world.session()
    s.file(kind="note", title="KEEP-THIS")
    asked = s.file(kind="question", title="MIDWAY")
    s.start().reads().play("hello")
    s.script.tokens = 99_000
    before = s.begin("work", [bash(4)], [say("SUMMARY", 2)], [bash(3)], [say("done")])
    s.he("answer", asked, "Teal")
    s.wait(lambda: len(s.requests) > before + 1, 25, "the request for the summary")
    check("control: it compacts between two steps of one turn",
          "summary" in s.requests[before + 1].last_prompt.lower(), s.requests[-1].last_prompt[-600:])
    s.script.tokens = 10
    s.hears('"MIDWAY": Hayden answered: "Teal"', 25)
    s.wait(lambda: s.finished(asked), 20, "the end of the turn")
    s.play("after")
    now = s.requests[-1].text
    check("control: the conversation before it is gone", "OK-hello" not in now, now[-600:])
    check("the open items are listed again, with his answer",
          "KEEP-THIS" in now and '"Teal"' in now, now[-900:])
    check("nothing is left untold", s.untold() == 0)


GUIDE = [{"title": f"STEP-{n}", "body": {"text": f"Do {n}."}} for n in range(1, 13)]
GUIDE[3] = {"title": "STEP-4", "body": {"ask": "Paste the ID", "fills": "<id>"}}
GUIDE[4] = {"title": "STEP-5", "body": {"copy": "run <id>", "needs": [4]}}


@case
def guide_to_its_end(world, check):
    """Filed by a session, done by him in the window: what wakes the session on the way, and what doesn't."""
    s = world.session().start().reads()
    s.play("file it", [call(action="add", kind="guide", title="GUIDE", body={"then": "check it."}, steps=GUIDE)],
           [say("Waiting on you: T1")])
    s.shows("open")
    he = world.terminal(s)
    he.shows("GUIDE")
    he.press("C-f")
    he.shows(" close ")
    he.open_guide()
    he.press("d", "d")
    s.wait(lambda: s.state(3) == "ticked", 5, "two ticks")
    time.sleep(3)
    check("a tick on a step tells nobody yet", not s.seen("Hayden ticked it"))
    s.script.replies = [[call(action="reply", id="T4", rev=2, text="It has MOVED under Tools.")], [say("answered")]]
    he.press("l")
    he.paste("no such menu")
    he.press("Enter")
    s.hears("no such menu")
    check("looks wrong wakes it, and says how to answer", "action reply" in s.requests[-1].text)
    he.shows("MOVED")
    he.press("d", "d")
    he.paste("dom_7f")
    he.press("Enter")
    s.hears('gave the value: "dom_7f"')
    he.shows("run dom_7f")
    he.press("u")
    s.hears("took that back")
    check("a value and its undo each wake it", s.state(5) == "open")
    he.press("d", "Enter", *"ddddddd")
    s.wait(lambda: s.state(12) == "ticked", 10, "all but the last")
    time.sleep(2)
    before = len(s.requests)
    he.press("d")
    s.hears("Every step of T1 is done.")
    check("the last tick wakes it, with all of them", len(s.requests) > before
          and s.requests[-1].text.count("Hayden ticked it") == 11, s.requests[-1].text[-900:])
    s.play("close it", [call(action="withdraw", id="T1", rev=1, reason="done")], [say("done")])
    he.shows("this guide was closed")
    check("withdrawn, it takes its steps along", {s.state(n) for n in range(1, 14)} == {"closed"})


@case
def letters_after_a_click(world, check):
    """In the whole Tray a click selects nothing, and the letters are for the step he sees all the same."""
    s = world.session()
    s.file(kind="guide", title="GUIDE", steps=GUIDE)
    s.start().reads().play("hello")
    s.shows("open")
    he = world.terminal(s)
    he.shows("GUIDE")
    he.press("C-f")
    he.shows("d done")
    he.click(" done ")
    s.wait(lambda: s.state(2) == "ticked", 5, "the tick of his click")
    he.press("d")
    s.wait(lambda: s.state(3) == "ticked", 5, "the tick of d")
    check("d ticks the step that shows", s.state(4) == "open")
    for key, asks in (("p", "Paste what you saw"), ("l", "What looks wrong?"), ("a", "Your question goes")):
        he.press(key)
        he.shows(asks)
        he.press("Escape")
        he.shows(asks, False)
        check(f"{key} opens its field, and Esc closes it", s.state(4) == "open")
    he.press("u")
    s.wait(lambda: s.state(3) == "open", 5, "the undo")
    check("u takes back the last tick, not the one before", s.state(2) == "ticked")
    he.press("I", "d")
    he.shows("goes nowhere")
    check("a letter in a word ticks nothing", s.state(3) == "open")
    time.sleep(1.2)
    he.press("d")
    s.wait(lambda: s.state(3) == "ticked", 5, "the tick a second later")
    check("a second later letters work again", True)


@case
def ctrl_c_in_the_window(world, check):
    """Three quick Ctrl-C quit Claude. In the window they never reach it, nor does any key that comes too early
    or too late for the window."""
    s = world.session()
    s.file(kind="guide", title="GUIDE", steps=GUIDE)
    s.start().reads().play("hello")
    s.shows("open")
    he, pid = world.terminal(s), s.pid
    he.shows("GUIDE")
    for name in ("first", "second", "third", "zoomed"):
        world.tmux("select-pane", "-t", s.pane)
        if name == "zoomed":
            world.tmux("resize-pane", "-Z", "-t", s.pane)
        he.press("C-f")
        he.shows(" close ")
        he.tmux("send-keys", "-t", "o", "C-c", "C-c", "C-c")
        he.shows(" close ", False)
        time.sleep(1.5)
        check(f"three Ctrl-C, {name} time: Claude is still there", alive(pid) and s.pid == pid
              and "again to exit" not in s.screen(), s.screen()[-500:])
    world.tmux("select-pane", "-t", s.pane)
    time.sleep(0.5)
    he.tmux("send-keys", "-t", "o", "C-f", "q", "q", "q")
    he.shows(" close ")
    for columns in ("120", "188"):
        he.tmux("resize-window", "-t", "o", "-x", columns, "-y", "47")
        for _ in range(10):
            he.tmux("send-keys", "-t", "o", "q")
            time.sleep(0.05)
    he.shows(" close ")
    check("keys right after Ctrl-F and during a resize don't reach its prompt", "qq" not in s.screen(), s.screen()[-500:])
    he.press("Escape")
    he.shows(" close ", False)
    he.press("z")
    s.wait(lambda: re.search(r"^❯\s*z", s.screen(), re.M), 5, "his next key in Claude's prompt")
    check("after Esc he types to Claude again", True)
    he.press("BSpace")
    he.tmux("send-keys", "-t", "o", "C-c", "C-c", "C-c")
    s.wait(lambda: not alive(pid), 10, "Claude to quit")
    check("control: with no window the same three quit it", True)


@case
def guide_outlives(world, check):
    """No tick and no value is lost over a compaction, an install, a session that dies, or a closed window."""
    link = world.home / ".claude/skills/tray"
    old, new = world.root / "old", world.root / "new"
    link.rename(old)
    shutil.copytree(old, new, symlinks=True)
    with (new / "hooks/words.ts").open("a") as f:
        f.write("// new\n")
    link.symlink_to(old)
    s = world.session()
    guide = s.file(kind="guide", title="GUIDE", steps=GUIDE)
    one, value = guide + 1, guide + 4
    s.start().reads().play("hello")
    s.shows("open")
    he = world.terminal(s)
    he.shows("GUIDE")
    he.press("C-f")
    he.shows(" close ")
    he.open_guide()
    he.press("d", "Down", "Down", "d")
    he.paste("dom_7f")
    s.wait(lambda: s.sql("select text from draft") == [("dom_7f",)], 5, "the draft")
    world.tmux("display-popup", "-C", "-c", world.tmux("list-clients", "-F", "#{client_name}").splitlines()[0])
    he.shows(" close ", False)
    check("the window is gone: his tick and his words are there", s.state(one) == "ticked"
          and s.sql("select text from draft") == [("dom_7f",)])
    s.he("value", value, "dom_7f")
    s.hears('gave the value: "dom_7f"')
    s.script.replies = [[say("SUMMARY")]]
    s.type("/compact")
    time.sleep(6)
    s.play("after")
    now = s.requests[-1].text
    check("after /compact: how far he is, the value and the tick", "OK-hello" not in now and "2 of 12 done" in now
          and '"STEP-4", answered "dom_7f"' in now and '"STEP-1"' in now, now[-900:])
    reader = s.sql("select session from reader")
    (world.root / "next").symlink_to(new)
    (world.root / "next").replace(link)
    s.wait(lambda: s.sql("select session from reader") != reader, 20, "the plugin to load again")
    s.he("failed", one + 1, "exit 3")
    s.hears('didn\'t work: "exit 3"')
    check("after an install what he says still arrives", True)
    s.script.replies = [[bash(20)]]
    s.type("work")
    time.sleep(2)
    s.he("question", one + 2, "which tab?")
    s.kill()
    before = s.restart()
    s.ready()
    s.wait(lambda: any('asks: "which tab?"' in r.text for r in s.requests[before:]), 25, "his question, told again")
    now = s.requests[-1].text
    check("the next session has all of it", "2 of 12 done" in now and '"dom_7f"' in now, now[-900:])
    states = [s.state(n) for n in range(one, one + 12)]
    check("and nothing in the store has changed", states == ["ticked", "open", "open", "answered"] + ["open"] * 8, states)


# ---- restarts ----------------------------------------------------------------------------------------------
@case
def restarts(world, check):
    s = world.session()
    a, b, c, d = (s.file(kind="question", title=f"Q-{x}") for x in "ABCD")
    s.start().reads().play("hello")
    (s.ctl / "noack").touch()
    s.he("answer", a, "one")
    s.hears('"Q-A": Hayden answered: "one"')
    bell = s.calls("follow")[0]["pid"]
    s.kill()
    check("Claude killed: its bell ends too", not alive(bell))
    s.he("answer", b, "two")
    (s.ctl / "noack").unlink()
    before = s.restart()
    s.wait(lambda: any('"Q-B": Hayden answered: "two"' in r.text for r in s.requests[before:]), 30,
           "the answer in the new session")
    s.settle()
    check("an answer given while it was dead reaches the new session by itself", True)
    check("one that was sent but not confirmed is sent again",
          s.requests[before].text.count('"Q-A": Hayden answered: "one"') == 1)
    s.kill()
    s.he("answer", d, "four")
    before = s.restart("RESUME-PROMPT")
    s.wait(lambda: len(s.requests) > before
           and '"Q-D": Hayden answered: "four"' in s.requests[-1].text, 30, "with the resume prompt")
    s.settle()
    time.sleep(5)
    check("with a resume prompt it goes along: one turn, not two", len(s.requests) == before + 1
          and "RESUME-PROMPT" in s.requests[before].text, len(s.requests) - before)
    s.type("/clear")
    time.sleep(3)
    before = len(s.requests)
    s.he("answer", c, "three")
    s.wait(lambda: any(OPEN in r.text and '"Q-C": Hayden answered: "three"' in r.text
                       for r in s.requests[before:]), 12, "the answer after /clear")
    s.settle()
    s.play("again")
    check("after /clear it still comes, with the open items, listed once",
          s.requests[-1].text.count(OPEN) == 1)
    check("nothing is left untold", s.untold() == 0)


@case
def installed_again(world, check):
    """An install links a different checkout while a session runs, so Claude Code loads the plugin again: no
    call of the tool fails or asks for a permission, and the bell, the pane and his ticks go on."""
    link = world.home / ".claude/skills/tray"
    old, new = world.root / "old", world.root / "new"
    link.rename(old)
    shutil.copytree(old, new, symlinks=True)
    with (new / "hooks/words.ts").open("a") as f:
        f.write("// new\n")
    link.symlink_to(old)
    s = world.session().start().reads()
    item = s.file(kind="step", title="ONE", waits=True)
    tray, reader = s.shows("open"), s.sql("select session from reader")
    listed = [call(action="list")]
    before = s.begin("go", [bash(2)], *[listed] * 30, [say("end")])
    (world.root / "next").symlink_to(new)
    (world.root / "next").replace(link)
    s.wait(lambda: len(s.requests) >= before + 32 and s.requests[-1].done, 30, "all the calls")
    check("it was loaded again", s.sql("select session from reader") != reader)
    results = s.requests[-1].text.split("[tool_result]")[2:]
    check("every call is answered", len(results) == 30 and all('"title":"ONE"' in r for r in results),
          [r[:200] for r in results if '"title":"ONE"' not in r][:2])
    s.he("tick", item)
    s.hears('"ONE": Hayden ticked it')
    check("a tick arrives, and the pane is the same one", s.tray == tray, s.tray)


@case
def passed(world, check):
    """/pass itself: pass-respawn restarts Claude in its pane once the turn is over. What he does as
    the last reply is written goes along with the resume prompt, or, if it wakes the session, starts
    a turn, and then the pass drops itself as for any other turn."""
    s = world.session()
    step, asked = s.file(kind="step", title="PLAIN"), s.file(kind="question", title="WAKES")
    guide = s.file(kind="guide", title="GUIDE", steps=GUIDE)
    world.ready_to_pass(s)
    s.start().reads().play("hello")
    s.he("tick", guide + 1)
    s.he("value", guide + 4, "dom_7f")
    s.hears('gave the value: "dom_7f"')

    def ask_to_pass(do, item, text=None):
        s.hand_off()
        before = len(s.requests)
        # The words first: pass-respawn must find the prompt in the transcript already, and Claude
        # Code writes it there a moment after it sends the request.
        s.script.replies = [[say("handed off", 1.5),
                             ("tool", "Bash", {"command": f"pass-respawn -C {s.work}",
                                               "description": "pass"})], [say("passing", 3)]]
        s.type("pass")
        s.wait(lambda: len(s.requests) >= before + 2, 25, "the pass")
        check(f"control: the pass is accepted, then a {do}", "ERROR" not in s.requests[-1].text,
              s.requests[-1].text[-900:])
        s.he(do, item, text)

    def log():
        path = world.state / "dotclaude/pass.log"
        return path.read_text() if path.exists() else ""

    old = s.pid
    ask_to_pass("answer", asked, "Plum")
    s.hears('"WAKES": Hayden answered: "Plum"')
    s.wait(lambda: "resumed" in log(), 15, "the pass to drop itself")
    check("an answer that wakes it is heard, and the pass drops itself",
          s.pid == old and s.untold() == 0, s.screen()[-600:])
    ask_to_pass("tick", step)
    s.wait(lambda: len(log().splitlines()) == 2, 30, "the pass to act")
    check("control: the next pass restarts it", s.pid != old, log())
    s.hears('"PLAIN": Hayden ticked it', 30)
    now = s.requests[-1].text
    check("a plain tick goes along with the resume prompt, in a new conversation",
          "OK-hello" not in now and "lane record" in s.requests[-1].last_prompt
          and s.untold() == 0, now[-900:])
    check("and it knows how far he is in a guide, with what he gave", "2 of 12 done" in now
          and '"STEP-4", answered "dom_7f"' in now, now[-1500:])


@case
def first_session(world, check):
    s = world.session()
    s.he("answer", s.file(kind="question", title="EARLY"), "yes-early")
    s.start()
    s.hears('"EARLY": Hayden answered: "yes-early"', 20)
    check("an answer given before the lane's first session arrives", True)


@case
def died_halfway(world, check):
    s = world.session()
    item = s.file(kind="step", title="STEP-4")
    s.start().reads().play("hello")
    s.script.replies = [[bash(30)]]
    s.he("problem", item, "no such menu")
    s.wait(lambda: s.seen("no such menu"), 12, "the problem")
    time.sleep(1)
    told = s.untold() == 0
    s.kill()
    s.script.replies = []
    before = s.restart()
    s.wait(lambda: any("no such menu" in r.text for r in s.requests[before:]), 30, "told again")
    s.settle()
    check("it dies after hearing a problem: the next session is woken with it", told)
    s.kill()
    before = s.restart()
    time.sleep(12)
    check("once a turn ended on it, a restart doesn't bring it back", len(s.requests) == before)
    s.play("hi")
    check("his words are still in its list", "no such menu" in s.requests[-1].text)


@case
def bell_dies(world, check):
    s = world.session().start().reads()
    s.play("hello")
    first = s.calls("follow")[-1]["pid"]
    os.kill(first, 9)
    asked = s.file(kind="question", title="NO-BELL")
    s.he("answer", asked, "x")
    s.hears('"NO-BELL": Hayden answered: "x"', 15)
    bells = [c["pid"] for c in s.calls("follow")]
    check("a new bell starts and wakes the session by itself", len(bells) == 2 and alive(bells[1]), bells)
    check("told once", s.count('"NO-BELL": Hayden answered') == 1 and s.untold() == 0)


# ---- who reads -----------------------------------------------------------------------------------------------
@case
def headless(world, check):
    s = world.session()
    asked = s.file(kind="question", title="Q0")
    s.start().reads().play("hello")
    s.kill()
    s.he("answer", asked, "one")
    p = subprocess.run([*s.command("-p", "HEADLESS")], env=world.env, cwd=s.work,
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    everything = [r for r in s.script.side + s.script.main[1:] if "HEADLESS" in r.text]
    check("a headless run doesn't take his answer, and has no tool",
          s.untold() == 1 and everything and not any(
              "Q0" in r.text or "mcp__tray__tray" in r.tools for r in everything),
          (p.returncode, p.stderr[-300:], s.untold(), len(everything)))
    before = s.restart("RESUME")
    s.wait(lambda: any('"Q0": Hayden answered: "one"' in r.text for r in s.requests[before:]), 25,
           "the lane's next session")
    check("control: the lane's next session gets it", True)


@case
def two_in_one_folder(world, check):
    s = world.session()
    old = s.file(kind="question", title="OLD-Q")
    s.start().reads().play("hello")
    first = s.pane
    s.beside()
    s.play("file", [call(action="add", kind="step", title="FROM-SECOND")], [say("x")])
    check("the second is told to list it in its reply", "instead" in s.requests[-1].text
          and not s.sql("select 1 from item where title='FROM-SECOND'"), s.requests[-1].text[-300:])
    check("and gets no open items", "OLD-Q" not in s.requests[-1].text)
    before = len(s.requests)
    s.play("list", [say("**Waiting on you:**\n- pick a name")])
    time.sleep(1)
    check("its list in the reply isn't sent back", len(s.requests) == before + 1)
    before = len(s.requests)
    s.he("answer", old, "yes")
    s.hears('"OLD-Q": Hayden answered: "yes"')
    time.sleep(2)
    check("his answer goes to the first only",
          len(s.requests) == before + 1 and "OK-hello" in s.requests[-1].text)
    world.tmux("kill-pane", "-t", first)
    at = s.hears('"OLD-Q", answered "yes"', 15)  # by itself: nobody types
    check("once the first has ended, the second takes over, with the open items",
          "Open on the Tray" in s.requests[at - 1].text and s.count('"OLD-Q": Hayden') == 1,
          s.requests[at - 1].text[-400:])


# ---- lead and lanes --------------------------------------------------------------------------------------------
@case
def lead_and_lane(world, check):
    a, lead, b = world.session("lane-a"), world.session("lead"), world.session("lane-b")
    for s in (a, lead, b):
        s.start().reads().play("hello")
    item = a.file(kind="step", title="RUN-IT", waits=True)
    before = [len(s.requests) for s in (a, lead, b)]
    a.he("tick", item)
    a.hears("Hayden ticked")
    check("a tick wakes the item's lane, and no other session",
          [len(s.requests) for s in (a, lead, b)] == [before[0] + 1, *before[1:]])
    lead.play("what is open", [call(action="list")], [call(action="show", id="T1")],
              [call(action="withdraw", id="T1", rev=2, reason="done")], [say("x")])
    now = lead.requests[-1].text
    check("the lead can read a lane's items, ticks included", "RUN-IT" in now and "ticked" in now)
    check("but not close one: it is told to message the lane",
          a.state(item) == "ticked" and "message it" in now, now[-300:])
    check("and hears nothing about lanes with somebody there", NOBODY not in now)
    b.play("steal", [call(action="withdraw", id="T1", rev=2, reason="done")], [say("x")])
    check("a different lane can't close it either", a.state(item) == "ticked")


@case
def two_repos(world, check):
    """Each repo's lead reads its own repo only, though both are called lead."""
    one = world.session("lead", world.repo("one"))
    two = world.session("lead", world.repo("two"))
    mine, theirs = one.file(kind="question", title="ONES"), two.file(kind="question", title="TWOS")
    for s in (one, two):
        s.start().reads().play("hello")
    check("each is given its own open items", "TWOS" not in one.requests[-1].text
          and "ONES" in one.requests[-1].text and "ONES" not in two.requests[-1].text)
    before = len(two.requests)
    one.he("answer", mine, "yes")
    one.hears('"ONES": Hayden answered: "yes"')
    check("an answer reaches the one it is for", len(two.requests) == before)
    one.play("look", [call(action="list")], [call(action="show", id=f"T{theirs}")], [say("x")])
    check("and neither can read the other's", "TWOS" not in one.requests[-1].text
          and "exist" in one.requests[-1].text, one.requests[-1].text[-300:])


@case
def nobody_there(world, check):
    """The lead's text about lanes with nobody there."""
    lead = world.session("lead")
    lane = world.session("lane-x")
    item, asked = lane.file(kind="step", title="LONELY"), lane.file(kind="question", title="ASKED")
    away = world.session("lane-y")
    leave(lane)
    leave(away, parked=False)
    away.he("tick", away.file(kind="step", title="RESTARTING"))
    lead.start().reads().play("one")
    check("nothing done yet: no text", not lead.seen(NOBODY))
    before = len(lead.requests)
    lead.he("tick", item)
    lead.he("problem", item, "half ran")
    time.sleep(3)
    check("a tick in a parked lane doesn't wake the lead", len(lead.requests) == before)
    lead.play("two")
    now = lead.requests[-1].text
    check("its next turn names the item, with the tick and what he said is wrong",
          '"LONELY": Hayden ticked it' in now and '"half ran"' in now, now[-400:])
    check("a lane whose session just went, and that isn't parked, is left out", "RESTARTING" not in now)
    lead.play("three")
    check("not repeated while nothing changes", lead.count(NOBODY) == 1)
    lead.type("/clear")
    time.sleep(3)
    lead.play("four")
    check("a fresh start shows it again", "half ran" in lead.requests[-1].text)
    lead.he("untick", item)
    lead.he("answer", asked, "Blue")
    lead.play("five")
    now = lead.requests[-1].text
    check("an undo and an answer show up", "took that back" in now and '"Blue"' in now, now[-300:])
    lane.start()
    lane.hears("Blue", 20)
    now = lane.requests[-1].text
    check("the lane itself still gets everything when it returns",
          all(x in now for x in ("half ran", "Blue", "took that back")), now[-400:])
    lead.play("six")
    check("somebody is there again: the lead is told once that this no longer waits",
          lead.count("no longer waits") == 1)


@case
def after_a_clear(world, check):
    """The lead's text is said once in a conversation, whatever starts the turns."""
    lead, lane = world.session("lead"), world.session("lane-x")
    item = lane.file(kind="step", title="LONELY")
    first, second = (lead.file(kind="question", title=t) for t in ("FIRST", "SECOND"))
    leave(lane)
    lead.he("tick", item)
    lead.start().reads().play("one")
    check("control: shown before the /clear", NOBODY in lead.requests[-1].text)
    lead.type("/clear")
    time.sleep(3)
    lead.he("answer", first, "yes")
    lead.hears('"FIRST": Hayden answered')
    check("shown with the first wake after /clear", NOBODY in lead.requests[-1].text)
    lead.he("answer", second, "yes")
    lead.hears('"SECOND": Hayden answered')
    check("and not with the second",
          lead.count(NOBODY) == 1 and "OK-one" not in lead.requests[-1].text and "LONELY" in lead.requests[-1].text, lead.requests[-1].text[-900:])


def leave(s: Session, parked: bool = True):
    """The lane as a session that went a minute ago leaves it, so not long enough to count as empty
    unless it is parked: with the flag `lane park` writes, or without."""
    with s.store() as d, d:
        d.execute("insert into reader(scope,session,beat) values(?,'gone',?)", (s.scope, traystore.now() - 60))
    if parked:
        subprocess.run([sys.executable, "-c", PARK, os.path.dirname(lanelib.__file__),
                        str(s.main_checkout), s.at.common, s.lane], env=s.world.env, check=True)


@case
def closing(world, check):
    """A lane closes: what it had goes to the lead."""
    lead, lane = world.session("lead"), world.session("lane-z")
    lead.start().reads().play("hello")
    item, asked = lane.file(kind="step", title="HANDED"), lane.file(kind="question", title="UNREAD")
    lead.he("tick", item)
    lead.he("answer", asked, "go")
    before = len(lead.requests)
    subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                    "import traystore; traystore.hand_over(*sys.argv[2:])",
                    os.path.dirname(traystore.__file__), lead.key, "lane-z"],
                   env=world.env, check=True)
    lead.hears('"UNREAD": Hayden answered: "go"')
    now = lead.requests[-1].text
    check("the lead wakes once, with its open items and his unread answer",
          len(lead.requests) == before + 1 and '"HANDED": lane-z handed it over: "ticked"' in now, now[-400:])
    lead.play("mine now", [call(action="withdraw", id=f"T{item}", rev=2, reason="done")], [say("x")])
    check("and can close what it got", lead.state(item) == "closed", lead.requests[-1].text[-300:])


@case
def lane_done(world, check):
    """`lane done` itself, with the lane's session still running."""
    lead, lane = world.session("lead"), world.session("lane-z")
    lead.start().reads().play("hello")
    lane.start().reads()
    closed = lane.file(kind="step", title="DEALT-WITH", waits=True)
    asked = lane.file(kind="question", title="ANSWERED")
    lane.file(kind="step", title="STILL-OPEN")
    lane.he("tick", closed)
    lane.hears('"DEALT-WITH": Hayden ticked')
    lane.play("next", [call(action="withdraw", id=f"T{closed}", rev=2, reason="done")], [say("x")])
    lane.he("answer", asked, "go")
    lane.hears('"ANSWERED": Hayden answered')
    lane.hand_off()
    pid, before = lane.pid, len(lead.requests)
    done = world.lane_cli("done", "lane-z", "--abandon", cwd=lead.work)
    check("it ends the session and closes the lane", done.returncode == 0 and not alive(pid)
          and not lane.work.exists(), done.stdout + done.stderr)
    check("and says what went to the lead",
          "2 open Tray items of lane lane-z went to the lead" in done.stdout, done.stdout)
    lead.hears('"ANSWERED": lane-z handed it over')
    check("the lead wakes once for what isn't finished", len(lead.requests) == before + 1)
    lead.he("untick", closed)
    lead.hears('"DEALT-WITH": Hayden took that back')
    check("an undo on an item closed before that reaches the lead too", lead.state(closed) == "open")


# ---- the pane --------------------------------------------------------------------------------------
@case
def pane(world, check):
    """The Tray opens beside Claude by itself, and Claude is told when he can't see it."""
    s = world.session().start().reads()
    tray = s.shows("empty")
    check("it opens by itself, and the focus stays with Claude",
          world.tmux("display", "-p", "-t", s.pane, "#{pane_active}") == "1")
    file = lambda title: s.play(title, [call(action="add", kind="step", title=title)], [say("x")])[-1]
    first = file("FIRST")
    check("the first item opens it wide", s.shows("open") == tray
          and world.tmux("display", "-p", "-t", tray, "#{pane_width}") == "52")
    check("nobody says that he can't see it", "can't see the Tray" not in first.text, first.text[-600:])
    world.tmux("send-keys", "-t", tray, "m")
    s.shows("strip")
    last = file("SECOND")
    check("minimized: Claude hears so with the prompt, and with the item it adds",
          last.text.count("can't see the Tray now") == 2, last.text[-900:])
    world.tmux("send-keys", "-t", tray, "m")
    s.shows("open")
    s.play("wide again")
    check("and that he can see it again", s.requests[-1].text.count("can see the Tray again") == 1)
    world.tmux("kill-pane", "-t", tray)
    s.wait(lambda: s.tray not in (None, tray), 20, "a new one")
    s.shows("open")
    s.play("hello")
    check("killed, it comes back by itself, and Claude hears nothing of it",
          s.requests[-1].text.count("can't see the Tray now") == 2, s.requests[-1].text[-600:])


def write_plan(s: Session):
    """ExitPlanMode reads the plan from the file that the session's first request names."""
    plan = Path(re.search(r"/\S+/\.claude/plans/[\w-]+\.md", s.requests[0].text)[0])
    plan.parent.mkdir(exist_ok=True)
    plan.write_text("1. Do it.\n")


@case
def plan_a_hook_accepts(world, check):
    """With no dialog of its own (hooks/plan_start.py), so the lane goes on, and never shows as stopped."""
    accept = world.root / "accept.py"
    accept.write_text("""import json, sys
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {
    "behavior": "allow", "updatedInput": json.load(sys.stdin)["tool_input"]}}}))""")
    world.write_settings(hooks={"PermissionRequest": [{"matcher": "ExitPlanMode", "hooks": [
        {"type": "command", "command": f"{sys.executable} {accept}"}]}]})
    lead = world.session("lead").start().reads()
    tray = lead.shows("empty")
    lane = world.session("lane-d").start("--permission-mode", "plan").reads()
    lane.play("hello")
    write_plan(lane)
    lane.begin("now the plan", [("tool", "ExitPlanMode", {"plan": "1. Do it."})], [bash(9)], [say("done")])
    lane.wait(lambda: len(lane.requests) >= 3, 10, "the step after the plan")
    lane.wait(lambda: lane.stopped == "no", 5, "the store to hear that it goes on")
    seen, end = [], time.monotonic() + 8
    while time.monotonic() < end:
        seen.append(world.tmux("capture-pane", "-p", "-t", tray).strip())
        time.sleep(0.5)
    check("the lead's Tray never shows it as stopped", not any("1" in s for s in seen), seen[-1])
    check("control: the plan was accepted, and the turn went on", lane.requests[2].reply == [bash(9)],
          lane.requests[-1].text[-600:])


@case
def dialogs_of_lanes(world, check):
    """A lane stops on each kind of dialog. The lead's Tray says which, and in what tab, until it is
    answered."""
    lead = world.session("lead").start().reads()
    tray = lead.shows("empty")
    lane = world.session("lane-d").start("--permission-mode", "plan").reads()
    home = world.tmux("display", "-p", "-t", lead.pane, "#{session_name}")
    world.tmux("move-window", "-d", "-s", lane.pane, "-t", f"{home}:7", check=True)
    screen = lambda: world.tmux("capture-pane", "-p", "-t", tray)
    question = {"question": "Which look?", "header": "Look", "multiSelect": False, "options": [
        {"label": "Plain", "description": "a"}, {"label": "Bold", "description": "b"}]}
    is_open = False
    for kind, tool, yes in (
            ("question", ("tool", "AskUserQuestion", {"questions": [question]}), ["Enter"]),
            ("permission", ("tool", "Bash", {"command": "touch made-by-the-test"}), ["Down", "Enter"]),
            ("plan", ("tool", "ExitPlanMode", {"plan": "1. Do it."}), ["Enter"])):
        if kind == "plan":
            write_plan(lane)
        lane.script.replies = [[tool], [say("done")]]
        lane.type(f"now the {kind}")
        if not is_open:
            lead.wait(lambda: "\n 1" in screen(), 15, "the count on the strip")
            check("a dialog alone leaves the Tray a strip, with the count",
                  world.tmux("display", "-p", "-t", tray, "#{pane_width}") == "3", screen())
            time.sleep(0.5)
            world.tmux("send-keys", "-t", tray, "m")
            is_open = True
        row = f"lane-d      tab 7 {kind} "
        with contextlib.suppress(TimeoutError):
            lead.wait(lambda: row in screen(), 15, row)
        check(f"{kind}: it shows, with its tab", row in screen(), f"{screen()}\n{lane.screen()}")
        lane.press(*yes)
        with contextlib.suppress(TimeoutError):
            lead.wait(lambda: "lane-d" not in screen(), 10, "its end")
        check(f"{kind}: it goes once answered", "lane-d" not in screen(), f"{screen()}\n{lane.screen()}")
        lane.wait(lambda: lane.requests[-1].done, 10, "the end of the turn")
        time.sleep(1)


@case
def pane_after_a_pass(world, check):
    """The Tray stays while Claude restarts in its pane, and goes with it when he exits."""
    s = world.session().start().reads()
    s.file(kind="step", title="ONE")
    tray, pid = s.shows("open"), s.pid
    of_tray = lambda: world.tmux("display", "-p", "-t", tray, "#{pane_pid}")
    process = of_tray()
    s.restart()
    s.ready().reads()
    time.sleep(8)
    check("the same Tray after a restart", (s.tray, of_tray(), s.pid != pid) == (tray, process, True), s.tray)
    s.shows("open")
    s.world.tmux("kill-pane", "-t", s.pane)
    s.wait(lambda: tray not in world.tmux("list-panes", "-a", "-F", "#{pane_id}").split(), 5,
           "the Tray to close")
    check("and it closes with Claude's pane", True)


@case
def pane_after_lane_done(world, check):
    """`lane done` with the Tray open: it runs in no folder of the lane."""
    lead, lane = world.session("lead"), world.session("lane-z")
    lead.start().reads()
    lane.start().reads()
    lane.file(kind="step", title="LEFT")
    tray = lane.shows("open")
    lane.play("hello")
    lane.hand_off()
    done = world.lane_cli("done", "lane-z", "--abandon", cwd=lead.work)
    check("the lane closes", done.returncode == 0 and not lane.work.exists(),
          done.stdout + done.stderr)
    lead.wait(lambda: tray not in world.tmux("list-panes", "-a", "-F", "#{pane_id}").split(), 45,
              "the lane's Tray to close")
    check("and its Tray with it", True)


@case
def pane_says_it_stopped(world, check):
    """How the session stopped is there for the Tray to show, until the next turn or a /clear."""
    s = world.session().start().reads()
    s.play("hello")
    is_said = lambda how: s.wait(lambda: s.stopped == how, 8, f"stopped: {how}")

    def esc():
        s.begin("long", [bash(20)], [say("x")])
        s.press("Escape")
        is_said("esc")
    esc()
    s.script.replies = []
    s.play("go on")
    is_said("no")
    check("an Esc, until he types", True)
    esc()
    s.type("/clear")
    is_said("no")
    check("an Esc, until he clears the conversation", True)
    s.play("new", REFUSE, REFUSE, REFUSE, REFUSE)
    is_said("error")
    check("an API error that nothing tries again", True)


@case
def cleared_after_an_esc(world, check):
    """After an Esc nothing comes until he types, and a /clear counts: what the last conversation
    heard and never dealt with comes with the next news, though the store failed as he cleared."""
    s = world.session()
    item = s.file(kind="question", title="HEARD")
    s.start().reads().play("hello")
    s.script.replies = [[bash(20)], [say("never")]]
    s.he("answer", item, "yes")
    s.wait(lambda: s.seen('"HEARD": Hayden answered'), 12, "the answer")
    time.sleep(1)
    s.press("Escape")
    time.sleep(1.5)
    s.script.replies = []
    (s.ctl / "fail").touch()
    before = len(s.requests)
    s.type("/clear")
    time.sleep(3)
    (s.ctl / "fail").unlink()
    s.he("answer", s.file(kind="question", title="LATER"), "no")
    news = s.wait(lambda: [r.text for r in s.requests[before:]
                           if '"LATER": Hayden answered' in r.text], 15, "the next answer")[0]
    check("the new conversation hears both at once", '"HEARD": Hayden answered' in news, news[-900:])


# ---- the check of each reply --------------------------------------------------------------------------------------
@case
def pane_is_used(world, check):
    """From his keys and clicks on the Tray to the session, and back."""
    s = world.session().start().reads()
    keys = lambda *what: world.tmux("send-keys", "-t", s.tray, *what)
    screen = lambda: world.tmux("capture-pane", "-p", "-t", s.tray)
    s.play("file them", [call(action="add", kind="step", title="RUN-IT", waits=True),
                         call(action="add", kind="waiting", title="WHICH-ONE", waits=True)], [say("x")])
    s.shows("open")
    s.wait(lambda: "WHICH-ONE" in screen(), 5, "both on the Tray")
    keys("Down", "Space")
    s.hears('"RUN-IT": Hayden ticked')
    check("a tick with the space bar wakes the session", True)
    keys("a")
    keys("-l", "the second one")
    keys("Enter")
    s.hears('"WHICH-ONE": Hayden answered')
    check("an answer typed there does too", "the second one" in s.requests[-1].text)
    s.play("close them", [call(action="withdraw", id="T1", rev=2, reason="done"),
                          call(action="withdraw", id="T2", rev=2, reason="done")], [say("x")])
    s.shows("empty")
    check("with nothing left it is a strip",
          world.tmux("display", "-p", "-t", s.tray, "#{pane_width}") == "3")
    time.sleep(0.6)
    keys("-l", "\x1b[<0;2;5M")
    s.wait(lambda: "2 recently closed" in screen(), 5, "the strip to open")
    keys("h", "Down", "Down", "u")
    s.hears('"RUN-IT": Hayden took that back')
    s.shows("open")
    check("an undo after it was closed opens it again, for both", s.state(1) == "open")


@case
def lists_in_chat(world, check):
    s = world.session().start().reads()
    s.script.replies = [
        [say("Done.\n\n**Waiting on you:**\n- run migrations/012.sql in the console\n"
             "- your yes to push lane-a")],
        [call(action="add", kind="step", title="Run migrations/012.sql", waits=True)],
        [say("Waiting on you: T1")]]
    s.type("go")
    s.wait(lambda: s.sql("select 1 from item"), 20, "the filing")
    time.sleep(2.5)
    now = s.requests[-1].text
    check("a list in the reply is sent back once, and gets filed",
          len(s.requests) == 3 and "it will scroll away" in now, len(s.requests))
    check("an approval stays in chat",
          "yes to push" not in now.split("it will scroll away")[1].split("First drop")[0])
    s.play("two", [say("Same.\n\n**Waiting on you:** T1")])
    time.sleep(1.5)
    check("ids only: passes", len(s.requests) == 4)
    s.script.replies = [[say("**Waiting on you:**\n- pick a name")]] * 2
    s.type("three")
    time.sleep(6)
    check("sent back at most once a turn", len(s.requests) == 6, len(s.requests))
    s.play("nothing", [say("**Waiting on you:** nothing")])
    time.sleep(1.5)
    check("a list with nothing in it passes", len(s.requests) == 7)
    os.rename(s.db, f"{s.db}.gone")
    os.mkdir(s.db)
    s.play("four", [say("**Waiting on you:**\n- pick a name")])
    time.sleep(2)
    check("the Tray is down: the list stays in the reply", len(s.requests) == 8, len(s.requests))


@case
def says_it_waits(world, check):
    """The closing line names an item: then a tick on it has to wake the session."""
    s = world.session()
    stops, some_day = s.file(kind="step", title="STOPS-HERE"), s.file(kind="step", title="SOME-DAY")
    need = lambda item: s.sql("select need from follow where item=?", item) == [(1,)]
    s.start().reads().play("hello")

    def replies(prompt, text):
        before = len(s.requests)
        s.play(prompt, [say(text)])
        time.sleep(2.5)
        return len(s.requests) - before

    n = replies("go", f"Waiting on you: T{stops}")
    check("it names an item it didn't mark: that is marked, with no second reply",
          n == 1 and need(stops), n)
    s.he("tick", stops)
    s.hears('"STOPS-HERE": Hayden ticked')
    check("and his tick wakes it", True)
    n = replies("later", f"Waiting on you: T{some_day}, no rush: it doesn't block me")
    check("one it says it doesn't stop for: not marked, no second reply",
          n == 1 and not need(some_day), n)
    n = replies("lanes", "Waiting on you:\n- **lane-q (tab 16):** answer its two questions\n"
                "- Shall I open a lane now, or straight to PR 3?")
    check("a different lane's ask and a question: no second reply, and nothing filed",
          n == 1 and s.sql("select count(*) from item") == [(2,)], n)


@case
def names_what_cant_wake(world, check):
    s = world.session("lead")
    again = s.file(kind="step", title="AGAIN", waits=True)
    world.lane(s.main_checkout, "lane-q")
    theirs = s.file(lane="lane-q", kind="step", title="THEIRS")
    s.start().reads().play("hello")
    s.he("tick", again)
    s.hears('"AGAIN": Hayden ticked')

    def sent_back(prompt, *replies):
        before = len(s.requests)
        s.script.replies = list(replies)
        s.type(prompt)
        s.wait(lambda: len(s.requests) >= before + len(replies), 20, f"the replies to {prompt!r}")
        time.sleep(1.5)
        return len(s.requests) - before

    n = sent_back("check", [say("Still not there.\n\nWaiting on you: T1")],
                  [call(action="edit", id="T1", rev=2, title="AGAIN: the column is still missing")],
                  [say("Waiting on you: T1")])
    check("it waits on an item he has ticked already: sent back to reopen it", n == 3
          and "already ticked or answered T1" in s.requests[-1].text and s.state(again) == "open", n)
    n = sent_back("and", [say(f"Waiting on you: T{theirs}")])
    check("the lead names a lane's item: no second reply", n == 1, n)
    shut = s.file(kind="step", title="SHUT")
    s.he("remove", shut)
    s.play("hm", [say("ok")])
    sent_back("then", [say(f"Waiting on you: T{shut}, no rush")], [say("Right, it is closed.")])
    check("it waits on a closed one: told that nothing there reaches it",
          f"don't wait there: T{shut}." in s.requests[-1].text)
    once = s.file(kind="step", title="DONE-ONCE", waits=True)
    s.he("tick", once)
    s.hears('"DONE-ONCE": Hayden ticked')
    n = sent_back("redo", [say("Waiting on you:\n- run 012 again, on prod")],
                  [say(f"Waiting on you: T{once}")])
    check("a reply that went back once isn't sent back again in that turn", n == 2, n)
    n = sent_back("push?", [say(f"Waiting on you:\n- your yes to push (T{again} is done)")])
    check("an approval that mentions an item passes", n == 1, n)


def main(names: list[str]) -> int:
    if unknown := [n for n in names if n not in CASES]:
        sys.exit(f"no such case: {', '.join(unknown)}. There are: {', '.join(CASES)}")
    failed = total = 0
    with no_real_state(), ThreadPoolExecutor(JOBS) as pool:
        for checks in pool.map(run, names or CASES):
            for what, ok, why in checks:
                total, failed = total + 1, failed + (not ok)
                print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"\n      {why}" if why else ""),
                      flush=True)
    print(f"{total - failed} of {total} checks passed\nLIVE exit {int(bool(failed))}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
