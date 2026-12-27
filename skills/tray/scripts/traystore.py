"""The Tray's store: what waits on Hayden, kept so that none of his ticks or answers gets lost.

One SQLite file, $XDG_STATE_HOME/dotclaude/tray/tray.db, holds every repo's items. An item belongs
to one lane: only that lane is told what he does with it, and only it can change it. The lead reads
all of its repo's items. Nothing crosses repos: an id from a different repo "doesn't exist".

One rule for delivery. Every act on an item is an event, kept in order. Per item, `follow.told` is
the last event its lane was told, and what waits is everything he did after it. An item's events go
together and are confirmed together, so none can be skipped. Whether they wake the lane is worked
out when they are read, never stored. `follow.done` is the last event a session heard and then
ended a turn on: what it only heard is told to the next session again. So a session may
be told something twice, but nothing is ever left out. `follow.heard` is the last event any session
was told, which telling it again doesn't take back: the undo of a tick somebody heard always wakes.

`follow` has a row per item and lane, though today only the item's lane has one: sharing an item
between lanes later adds rows and changes none.

A guide is an item whose steps are items of their own (`item.parent`), so what he does on one leaves
the others alone, and so does an edit. traysteps.py has their rules. A guide closes and opens with its
steps, and a finished step stays on it until then.

A tick is information, never permission. No command here ticks or answers: hayden() is a function
for the pane that draws the Tray (traypane.py), and nothing Claude runs calls it.

tray-store runs outside the Bash sandbox, tray inside it. The switch is `tray = true` in the repo's
lanes config (`lane init --tray`), read at every call, so switching it off works at once.
"""
import argparse
import contextlib
import glob
import json
import os
import re
import select
import signal
import sqlite3
import sys
import time
import tomllib
from typing import NamedTuple
from urllib.parse import quote

import traysteps

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
LANE_SCRIPTS = os.path.join(REPO, "skills", "lanes", "scripts")
HOOKS = os.path.join(REPO, "hooks")

SCHEMA = 3
BUSY = 2.0       # seconds a call waits for a different writer
LEASE = 15.0     # seconds without a beat before the lane's next session may take over
BEAT = 5.0       # seconds between the bell's beats
GONE = 600.0     # seconds with no session after which nobody is in a lane: longer than a restart
PANE_LEASE = 12.0  # seconds without a beat after which the pane counts as gone
RECENT = 3 * 86400.0  # seconds a closed item is still shown to him
CLOSED_SHOWN = 10  # and at most so many
LOCKED = 75      # exit code of a call that found the store locked for BUSY seconds
AGAIN = 30.0     # seconds after which the bell rings again for something that should wake
TOGETHER = 0.5   # seconds the bell waits, so that changes made close together ring once

KINDS = ("step", "waiting", "guide", "note", "question")
REASONS = ("answered elsewhere", "replaced", "no longer applies", "done")
NOT_FOR_THE_TRAY = "not for the Tray"  # his own reason, when he removes one
WITH_ITS_GUIDE = "with its guide"  # why a step is closed that nobody closed by itself
SHOWN = ("open", "strip", "empty")  # what the pane shows: all of it, a count, or nothing to show
STOPPED = ("no", "esc", "error", "plan")
CLAUDES = ("add", "edit", "withdraw", "reply", "list", "show")
TITLE_MAX = 120
BODY_MAX = 20_000  # characters of an item's details, as JSON
STEPS_MAX = 60  # of a guide
# What an item's details may hold. What the Tray wouldn't draw is refused, or he would never see it.
BODY_KEYS = ("text", "copy", "file", "options")
GUIDE_KEYS = ("then",)  # what the session does after the last step
# parts: what he ticks off one by one. stop: when not to go on. see: what it looks like when it worked.
# ask: the value he gives there. fills: what stands for it in the guide's commands, such as <domain>.
# needs: the steps it builds on.
STEP_KEYS = ("text", "copy", "file", "parts", "stop", "see", "ask", "fills", "needs")
LISTS = ("copy", "options", "parts")  # those that may be a list of texts
PATH_MAX = 4096
# Claude Code cuts what goes along with a prompt at 100,000 characters, and the plugin's mark, which
# says that the text got in, is at its end.
WORDS_SHOWN = 2_000  # characters of one thing he wrote; `show` has it all
AT_ONCE = 30_000     # characters of news in one message; the rest follows
SAID = {"tick": "Hayden ticked it",
        "untick": "Hayden took that back, so it is open again",
        "answer": "Hayden answered",
        "note": "Hayden wrote",
        "remove": "Hayden took it off the Tray, since it doesn't belong there",
        "problem": "Hayden says it's wrong",
        "fine": "Hayden says it isn't wrong after all",
        "failed": "Hayden did it and it didn't work",
        "question": "Hayden asks",
        "value": "Hayden gave the value"}
GIVES = ("tick", "answer", "value")  # what finishes a step
ASIDES = ("failed", "problem", "question")  # what he says of a step, with words that wait beside its value
ON_STEPS = (*GIVES, "problem", "fine", "failed")  # what he does on a guide's steps, not on the guide
# Strongest first. soon enters a running turn but starts none; quiet waits for his next message.
HOWS = ("wake", "soon", "quiet")

TABLES = (
    """create table item(id integer primary key, scope text not null, parent int, kind text not null,
         title text not null, body text not null, state text not null default 'open', answer text,
         author text not null, words int not null default 1, rev int not null default 1,
         reason text, opened int not null default 0, place int)""",  # place: a step's in its guide
    "create index item_scope on item(scope)",
    # title, words and was (its state) are the item's as they were before the act
    """create table event(seq integer primary key autoincrement, item int not null,
         actor text not null, what text not null, data text, title text not null,
         words int not null, was text not null, t real not null)""",
    "create index event_item on event(item, seq)",
    # need: the lane stops for this item, so his tick wakes it
    """create table follow(item int, scope text, need int not null default 0, told int not null,
         heard int not null, done int not null, primary key(item, scope)) without rowid""",
    # stopped: why nothing starts a turn there until he types (STOPPED)
    """create table reader(scope text primary key, session text not null, beat real not null,
         stopped text not null default 'no') without rowid""",
    # the pane that draws a scope's Tray and the Claude it is beside, each as pane_here says it, and
    # what he can see of it (SHOWN)
    """create table pane(scope text primary key, id text not null, beside text not null,
         shown text not null, beat real not null) without rowid""",
    # what he typed on an item and hasn't sent
    "create table draft(item integer primary key, text text not null)",
    # and the same for what he says of a step (ASIDES), each apart from the others and from the value it asks for
    "create table aside(item int, act text, text text not null, primary key(item, act)) without rowid",
    # the parts he ticked of a step he hasn't finished, by their text, so an edit keeps the others
    "create table part(item int, text text, primary key(item, text)) without rowid",
    "create index item_parent on item(parent)")
# From the schema before, by its number. What each one added is written out or named: a list cut from the
# end of TABLES would change with the next table.
PANE_TABLE, DRAFT_TABLE, ASIDE_TABLE, PART_TABLE, PARENT_INDEX = TABLES[-5:]
UPGRADES = {
    1: ("alter table item add column opened int not null default 0",  # the words he last opened
        "alter table reader add column stopped text not null default 'no'", PANE_TABLE, DRAFT_TABLE),
    2: ("alter table item add column place int", ASIDE_TABLE, PART_TABLE, PARENT_INDEX)}


class Refused(Exception):
    """A request that is turned down with a reason, as opposed to a failure."""


class At(NamedTuple):
    """Where a session files: its lane, and the two paths that say whether the Tray is on there
    and whether a lane of the repo is parked. `who` prints it and the caller hands it back."""

    scope: str   # <repo key>/<lane id>, the lead's <repo key>/main
    config: str
    common: str

    @property
    def key(self) -> str:
        return self.scope.split("/")[0]

    @property
    def is_lead(self) -> bool:
        return self.scope == lead_scope(self.key)

    def text(self) -> str:
        return json.dumps(self._asdict())

    @classmethod
    def read(cls, text: str) -> "At":
        return cls(**json.loads(text))


def lead_scope(key: str) -> str:
    return f"{key}/main"  # `main` can't be a lane's id


def lane_name(scope: str) -> str:
    """A scope as Claude and Hayden read it."""
    lane_id = scope.split("/", 1)[1]
    return "lead" if lane_id == "main" else lane_id


# ---- the switch and the session's identity --------------------------------------------------
def state_dir() -> str:
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                        "dotclaude")


def lanelib():
    """The lanes CLI's library, imported on first use: `who` runs at every session's start, and
    in most repos the Tray is off."""
    if LANE_SCRIPTS not in sys.path:
        sys.path.insert(0, LANE_SCRIPTS)
    import lanelib as lib
    return lib


def on_somewhere() -> bool:
    """Whether any lanes config on this machine seems to turn the Tray on: a text search, so the
    usual answer, no, costs no parsing. The repo's own config is then parsed."""
    line = re.compile(rb"""^[ \t]*["']?tray["']?[ \t]*=[ \t]*true""", re.MULTILINE)
    for path in glob.glob(os.path.join(glob.escape(state_dir()), "lanes", "*.toml")):
        try:
            with open(path, "rb") as f:
                if line.search(f.read()):
                    return True
        except OSError:
            continue
    return False


def switched_on(config: str) -> bool:
    """Whether this lanes config says `tray = true`. Only the boolean counts, and a config that
    won't read is off: the switch is also the emergency stop."""
    try:
        with open(config, "rb") as f:
            return tomllib.load(f).get("tray") is True
    except (OSError, ValueError):
        return False


def locate(root: str) -> At | str:
    """Where a session started in root files, or why the Tray is off there. Read from git and the
    lane records, never from anything Claude passes."""
    if not on_somewhere():
        return "no repo on this machine has the Tray on"
    try:
        repo = lanelib().resolve(root)
        if repo is None:
            return "not in a git checkout"
        if not repo.has_lanes:
            return "this repo has no lanes config"
        if repo.config().get("tray") is not True:
            return "the Tray is off in this repo"
        kind, lane = repo.identity()
    except Exception as e:  # whatever is wrong there, the session must start, without the Tray
        return f"{type(e).__name__}: {e}"
    if kind not in ("main", "lane"):
        return "this checkout is no registered lane"
    return At(f"{repo.key}/{lane['id'] if lane else 'main'}", repo.config_path, repo.common_dir)


def is_parked(at: At, lane_id: str) -> bool:
    """Whether lane_id of at's repo is parked, from the flag `lane park` writes: a record of our own
    could disagree with it. Any failure to read means not parked."""
    try:
        lib = lanelib()
        repo = lib.Repo(os.path.dirname(at.common), at.common)
        return lib.parked_stamp(repo, lib.read_record(repo, lane_id)) is not None
    except Exception:
        return False


# ---- the file -------------------------------------------------------------------------------
def store_path() -> str:
    return os.path.join(state_dir(), "tray", "tray.db")


def make_file(path: str) -> None:
    """The store's folder and file, readable by him only whatever the umask; SQLite gives its own
    side files the mode of the main one. An existing file isn't opened: closing it here would drop
    the locks a connection of this process holds on it."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    with contextlib.suppress(FileExistsError):
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


def version(d: sqlite3.Connection) -> int:
    """The store's schema version: 0 when it is new. Raises on one a newer dotclaude wrote."""
    found = d.execute("PRAGMA user_version").fetchone()[0]
    if found > SCHEMA:
        raise RuntimeError(f"the Tray's store has schema {found} and this dotclaude reads up to "
                           f"{SCHEMA}: a newer dotclaude wrote it, so update this one")
    return found


def use_wal(d: sqlite3.Connection) -> None:
    """WAL mode, which the file then keeps. SQLite may answer "locked" at once when several
    connections switch a new file together, whatever the busy timeout, so this waits itself."""
    deadline = time.monotonic() + BUSY
    while True:
        try:
            d.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.02)


@contextlib.contextmanager
def transaction(d: sqlite3.Connection):
    """All of it or none, with the write lock from the start, so what is read in it stays true."""
    d.execute("begin immediate")
    try:
        yield
        d.execute("commit")
    except BaseException:
        if d.in_transaction:
            d.execute("rollback")
        raise


def connect(path: str) -> sqlite3.Connection:
    """The store at path, created if it is new. A tick is on disk before its call returns
    (synchronous=FULL)."""
    if path != ":memory:":
        make_file(path)
    d = sqlite3.connect(path, isolation_level=None, timeout=BUSY)
    d.row_factory = sqlite3.Row
    d.execute("PRAGMA synchronous=FULL")
    if version(d) == 0:
        use_wal(d)
    upgrade(d)
    return d


def upgrade(d: sqlite3.Connection) -> None:
    """The tables, new or from the schema that is there."""
    while version(d) < SCHEMA:
        with transaction(d):
            was = version(d)  # again: a different process may have made or upgraded it meanwhile
            if was < SCHEMA:
                for statement in UPGRADES[was] if was else TABLES:
                    d.execute(statement)
                d.execute(f"PRAGMA user_version={was + 1 if was else SCHEMA}")


# ---- events ---------------------------------------------------------------------------------
def now() -> float:
    """One clock for every process, which steps of the wall clock don't move. It restarts with the
    machine, so a beat later than now is from before a restart."""
    if hasattr(time, "CLOCK_BOOTTIME"):
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    return time.monotonic()  # macOS


def quoted(text: str) -> str:
    """Text someone typed, as a JSON string on one line, so it can't pass for words of ours.
    Whatever doesn't print is escaped too: a U+2028 would read as a new line."""
    return "".join(c if c.isprintable() else json.dumps(c)[1:-1] if ord(c) > 0x7f
                   else f"\\u{ord(c):04x}" for c in json.dumps(text, ensure_ascii=False))


GUIDE = "guide"  # who closes or opens a step when he does that to its guide. A lane's scope has a slash


def item_row(d: sqlite3.Connection, key: str, item: int) -> sqlite3.Row:
    row = d.execute("select * from item where id=? and scope like ?", (item, f"{key}/%")).fetchone()
    if row is None:
        raise Refused(f"T{item} doesn't exist")
    return row


def add_event(d: sqlite3.Connection, row: sqlite3.Row, actor: str, what: str,
    data: str | None = None,
) -> int:
    """Record an act. row is the item as it was before it: he is told the text he acted on."""
    return d.execute("insert into event(item,actor,what,data,title,words,was,t) "
                     "values(?,?,?,?,?,?,?,?)", (row["id"], actor, what, data, row["title"],
                                                 row["words"], row["state"], time.time())).lastrowid


IS_NEWS = "(actor='Hayden' or what='handed over')"  # of an event


def news_since(d: sqlite3.Connection, item: int, seq: int) -> list[sqlite3.Row]:
    """What a lane has to hear about an item: everything he did after event seq, and a closing
    lane's hand-over."""
    return d.execute(f"select * from event where item=? and seq>? and {IS_NEWS} order by seq",
                     (item, seq)).fetchall()


def event_line(row: sqlite3.Row, event: sqlite3.Row, more: bool = False) -> str:
    """One act on one line, told as he saw the item then, and saying so if its text has changed.
    more: newer acts on the item aren't told yet, so its rev, which a change needs, is left out."""
    his = event["actor"] == "Hayden"
    did = SAID[event["what"]] if his else f"{lane_name(event['actor'])} handed it over"
    data = event["data"] or ""
    words = f": {quoted(data[:WORDS_SHOWN])}" if data else ""
    if len(data) > WORDS_SHOWN:
        words += f" (cut here: show T{row['id']} has all {len(data)} characters)"
    since = ""
    rev = "more about it follows" if more else f"rev {row['rev']}"
    if his and event["words"] != row["words"]:
        since = (f" (that was about an older text; now {'' if more else rev + ', '}{row['state']}, "
                 f"{quoted(row['title'])})")
    guide = f", a step of T{row['parent']}" if row["parent"] else ""
    return (f"- T{row['id']} ({rev}, {lane_name(row['scope'])}{guide}) "
            f"{quoted(event['title'])}: {did}{words}{since}")


# ---- what waits for a lane ------------------------------------------------------------------
class Waiting(NamedTuple):
    """What an item's lane hasn't been told yet."""

    row: sqlite3.Row  # the item
    after: int  # the last event the lane was told
    how: str
    news: list[sqlite3.Row]  # its events

    @property
    def item(self) -> int:
        return self.row["id"]

    @property
    def mark(self) -> str:
        """<item>/<after>/<last>, what a caller confirms: the news from after one event to one."""
        return f"{self.item}/{self.after}/{self.news[-1]['seq']}"


def facts_of(d: sqlite3.Connection, item: int, before: int | None = None) -> dict:
    """traysteps.facts of an item, now or as it was before an event."""
    return traysteps.facts(d.execute("select * from event where item=? and (? is null or seq<?) order by seq",
                                     (item, before, before)).fetchall(), lane_name)


def guide_finished(d: sqlite3.Connection, guide: int) -> bool:
    return not d.execute("select 1 from item where parent=? and state='open'", (guide,)).fetchone()


def without_slips(news: list[sqlite3.Row]) -> list[sqlite3.Row]:
    """News no session was told, without what he took back himself: only his notes are left of that.
    Not if the lane had closed the item in between, since it must hear that it is open again."""
    end, last = 0, None
    for n, e in enumerate(news):
        if e["what"] == "note":
            continue
        if e["what"] not in ("tick", "untick", "remove") or last is None and e["was"] != "open" \
                or last and e["was"] == "closed" and last != "remove":
            break
        last = e["what"]
        if last == "untick":
            end = n + 1
    return [e for e in news[:end] if e["what"] == "note"] + news[end:]


def without_alarms(d: sqlite3.Connection, news: list[sqlite3.Row]) -> list[sqlite3.Row]:
    """News no session was told, without each "it's wrong" that he took back himself. All of it when the
    session already took the item for wrong, since it must hear that it isn't."""
    end = max((n for n, e in enumerate(news) if e["what"] == "fine"), default=-1)
    if end < 0 or facts_of(d, news[0]["item"], news[0]["seq"])["wrong"]:
        return news
    return [e for e in news[:end] if e["what"] != "problem" and e["what"] != "fine"] + news[end + 1:]


def how_to_tell(d: sqlite3.Connection, row: sqlite3.Row, need: int, news: list[sqlite3.Row],
    unheard: bool,
) -> str:
    """wake, soon or quiet. unheard: no session was ever told any of the news."""
    acts = {e["what"] for e in (without_slips(without_alarms(d, news)) if unheard else news)}
    if acts & {"answer", "value", "problem", "fine", "failed", "question", "untick"}:
        return "wake"
    if row["state"] == "answered" and "handed over" in acts:
        return "wake"
    if "remove" in acts and (need or gone_with(d, row)):
        return "wake"
    guide = row["parent"]
    if row["state"] == "ticked" and acts & {"tick", "handed over"}:
        if need or guide and guide_finished(d, guide):
            return "wake"
    if acts & {"note", "remove", "handed over"} or "tick" in acts and not guide:
        return "soon"
    return "quiet"


def gone_with(d: sqlite3.Connection, guide: sqlite3.Row) -> list[int]:
    """The steps its lane stops for that closed with this guide before he had done them."""
    return [row["id"] for row in d.execute(
        "select id from item join follow on item=id and follow.scope=item.scope where parent=? and need "
        "and state='closed' and reason=? order by id", (guide["id"], WITH_ITS_GUIDE)).fetchall()
        if state_before(d, row["id"]) == "open"]


def item_of(mark: str) -> int:
    return int(mark.split("/")[0])


def waits_for(d: sqlite3.Connection, scope: str, skip: list[str] | tuple = ()) -> list[Waiting]:
    """What waits for a lane, one entry per item. skip: marks on their way in, whose items wait
    until those land or are dropped, so that nothing arrives out of order."""
    out, busy = [], {item_of(mark) for mark in skip}
    for f in d.execute(f"select * from follow where scope=? and exists(select 1 from event where "
                       f"item=follow.item and seq>told and {IS_NEWS}) order by item", (scope,)).fetchall():
        news = news_since(d, f["item"], f["told"])
        if f["item"] in busy:
            continue
        row = d.execute("select * from item where id=?", (f["item"],)).fetchone()
        how = how_to_tell(d, row, f["need"], news, news[0]["seq"] > f["heard"])
        out.append(Waiting(row, f["told"], how, news))
    return out


def strongest(waiting: list[Waiting]) -> str:
    return min((w.how for w in waiting), key=HOWS.index)


def bundle(d: sqlite3.Connection, waiting: list[Waiting]) -> dict | None:
    """What waits, as one message: the lines in the order he did them, also across items. The oldest
    first when it is too long for one, and the rest waits on, as urgent as before. With the end of a guide
    comes a line that says so, since a tick alone doesn't show that it was the last."""
    if not waiting:
        return None
    last, size = 0, 0
    for event, row in sorted(((e, w.row) for w in waiting for e in w.news),
                             key=lambda pair: pair[0]["seq"]):
        size += len(event_line(row, event)) + 1
        if last and size > AT_ONCE:
            break
        last = event["seq"]
    parts, lines = [], []
    for w in waiting:
        if now := [e for e in w.news if e["seq"] <= last]:
            parts.append(w._replace(news=now))
            more = len(now) < len(w.news)
            lines += [(e["seq"], event_line(w.row, e, more)) for e in now]
    ends = {w.row["parent"] for w in parts if w.row["parent"] and w.row["state"] in ("ticked", "answered")}
    done = [f"Every step of T{guide} is done." for guide in sorted(ends) if guide_finished(d, guide)]
    done += [f"T{step}, which you stop for, went with T{w.item}." for w in parts
             if any(e["what"] == "remove" for e in w.news) for step in gone_with(d, w.row)]
    return {"seqs": [w.mark for w in parts], "how": strongest(waiting),
            "text": "\n".join([*(text for _, text in sorted(lines)), *done])}


def take(d: sqlite3.Connection, scope: str, session: str, is_bell: bool = False) -> bool:
    """Whether session reads for the lane, taking the place if it is free. One at a time: with
    two, each would hear half. A new one is told again what the last one heard and didn't end its
    turn on, and any item still ticked or answered, a guide's steps once all of them are. Only the
    bell renews a place that was given up or has lapsed, so a call that ends after its session left
    can't hold up the next one."""
    # From before the machine started again. Gone at the first look of any session, or the lane
    # would seem to be attended once the clock gets back to there.
    d.execute("delete from reader where beat>?", (now(),))
    reader = d.execute("select * from reader where scope=?", (scope,)).fetchone()
    new = reader is None or reader["session"] != session
    lapsed = reader is None or now() - reader["beat"] > LEASE
    if new and not lapsed:
        return False
    if lapsed and not new and not is_bell:
        return True
    if new:
        d.execute("update follow set told=min(told,done) where scope=?", (scope,))
        d.execute("update follow set told=min(told, (select max(seq) from event "
                  "where item=follow.item and what in ('tick','answer','value','handed over'))-1) "
                  "where scope=? and item in "
                  "(select id from item where scope=? and state in ('ticked','answered') and not exists("
                  "select 1 from item step where step.parent=item.parent and step.state='open'))",
                  (scope, scope))
        d.execute("update reader set stopped='no' where scope=?", (scope,))
    d.execute("insert into reader(scope,session,beat) values(?,?,?) on conflict(scope) "
              "do update set session=excluded.session, beat=excluded.beat", (scope, session, now()))
    return True


def leave(d: sqlite3.Connection, scope: str, session: str) -> None:
    """The session is going: the lane's next one may take over at once."""
    with transaction(d):
        d.execute("update reader set beat=? where scope=? and session=?",
                  (now() - LEASE - 1, scope, session))


# ---- lanes with nobody there ----------------------------------------------------------------
def nobody_in(d: sqlite3.Connection, at: At, scope: str) -> bool:
    """No live session is in the lane, and it is parked or has had none for longer than a restart
    takes."""
    row = d.execute("select beat from reader where scope=?", (scope,)).fetchone()
    ago = now() - (row["beat"] if row else 0)  # none: as long as the machine has been up
    return ago > LEASE and (ago > GONE or is_parked(at, scope.split("/", 1)[1]))


def left_alone(d: sqlite3.Connection, at: At) -> str:
    """For the lead, as it starts a turn: what isn't finished on items of lanes with nobody there.
    That is what he did since the lane last changed the item, less what it heard and ended a turn
    on, unless the item is still ticked or answered. Read from the items as they are now, and
    nothing is marked as told, so a restart or an undo can't put it out of step. One he took off the
    Tray is closed, and named until its lane has dealt with that."""
    out, empty = [], {}  # empty: whether nobody is in a lane, looked up once
    for row in d.execute("select * from item where scope like ? and scope<>? and (state<>'closed' "
                         "or reason=? and exists(select 1 from follow where item=id "
                         "and follow.scope=item.scope and "
                         "done<(select max(seq) from event where event.item=id))) "
                         "order by scope, id",
                         (f"{at.key}/%", at.scope, NOT_FOR_THE_TRAY)).fetchall():
        facts = facts_of(d, row["id"]) if row["parent"] and row["state"] == "open" else {"wrong": 0, "asked": 0}
        is_unanswered = bool(facts["wrong"] or facts["asked"])  # then a turn that ended on it finished nothing
        # A guide that a session opens again opens its steps, which says nothing on what he did there. Nor does
        # one it closed, where he waits for an answer on a step now that the guide is open again.
        handled = d.execute("select coalesce(max(seq),0) from event where item=? and what<>'guide opened' "
                            "and not (? and what='guide closed') and actor<>'Hayden' and actor<>?",
                            (row["id"], is_unanswered, GUIDE)).fetchone()[0]
        if row["state"] in ("open", "closed") and not is_unanswered:
            handled = max(handled, d.execute("select done from follow where item=? and scope=?",
                                             (row["id"], row["scope"])).fetchone()[0])
        news = news_since(d, row["id"], handled)
        if news and row["scope"] not in empty:
            empty[row["scope"]] = nobody_in(d, at, row["scope"])
        if news and empty[row["scope"]]:
            out += [event_line(row, e) for e in news]
    size = 0
    for n, line in enumerate(out):
        size += len(line) + 1
        if n and size > AT_ONCE:
            return "\n".join([*out[:n], f"- and {len(out) - n} more like these: list has the items"])
    return "\n".join(out)


# ---- Claude's requests: their fields --------------------------------------------------------
def whole_number(value, name: str) -> int:
    if type(value) is not int:  # a bool is an int too
        raise Refused(f"{name} must be a whole number")
    return value


def item_id(value, name: str) -> int:
    """T7, "7" or 7."""
    if isinstance(value, str) and re.fullmatch(r"T?[0-9]{1,18}", value):
        return int(value.removeprefix("T"))
    if type(value) is int and 0 <= value < 10 ** 18:  # SQLite's integers end at 2^63
        return value
    raise Refused(f"{name} must be an item's id, such as T7")


def yes_or_no(value, name: str) -> bool:
    if not isinstance(value, bool):
        raise Refused(f"{name} must be true or false")
    return value


def string(value, name: str) -> str:
    if not isinstance(value, str):
        raise Refused(f"{name} must be text")
    return value


def path_text(value, name: str) -> str:
    """The path of a file whose contents he pastes. Whether the pane may read it is worked out when
    it draws it (traypane.py)."""
    if not (isinstance(value, str) and value.startswith("/") and value.isprintable()
            and len(value) <= PATH_MAX):
        raise Refused(f"{name} must be an absolute path, with no control or hidden characters")
    return value


def one_of(names: tuple):
    def check(value, name: str) -> str:
        if value not in names:
            raise Refused(f"{name} must be one of {', '.join(names)}")
        return value
    return check


def one_line(value, name: str) -> str:
    out = " ".join(string(value, name).split())
    if not 1 <= len(out) <= TITLE_MAX or not out.isprintable():
        raise Refused(f"{name}: one line, 1 to {TITLE_MAX} characters, no control or hidden ones")
    return out


def visible(text: str, name: str) -> str:
    """Text he reads or pastes into a shell, so nothing in it may be invisible."""
    for c in text:
        if not c.isprintable() and c not in "\n\t":
            raise Refused(f"{name}: no control or hidden characters, and it has U+{ord(c):04X}")
    return text


def is_text(value, may_be_list: bool) -> bool:
    return isinstance(value, str) or may_be_list and isinstance(value, list) and all(
        isinstance(line, str) for line in value)


def details(value, name: str) -> dict:
    """An item's details, each of its type. Which of them a kind takes is check_details'."""
    known = dict.fromkeys((*BODY_KEYS, *STEP_KEYS, *GUIDE_KEYS))
    if not (isinstance(value, dict) and value.keys() <= known.keys() and all(
            is_text(part, key in LISTS) for key, part in value.items() if key != "needs")):
        texts = [key for key in known if key not in (*LISTS, "needs")]
        raise Refused(f"{name} must be an object. {', '.join(texts)} are texts, {', '.join(LISTS)} are a text or "
                      "a list of texts, and needs is a list of steps")
    for key, part in value.items():
        for text in [part] if isinstance(part, str) else part if key != "needs" else ():
            visible(text, name)
    if "needs" in value:
        if not isinstance(value["needs"], list):
            raise Refused(f"{name}.needs must be a list of steps")
        value = {**value, "needs": [item_id(step, f"{name}.needs") for step in value["needs"]]}
    if "file" in value:
        path_text(value["file"], f"{name}.file")
    if len(json.dumps(value, ensure_ascii=False)) > BODY_MAX:
        raise Refused(f"{name}: {BODY_MAX} characters at most, as JSON")
    return value


def check_details(body: dict, kind: str, is_step: bool, name: str = "body") -> None:
    takes = STEP_KEYS if is_step else GUIDE_KEYS if kind == "guide" else BODY_KEYS
    if strange := [key for key in body if key not in takes]:
        what = "a step of a guide" if is_step else "a guide" if kind == "guide" else "an item that is no step"
        raise Refused(f"{name}.{strange[0]}: {what} takes {', '.join(takes)}")
    parts = body.get("parts", [])
    if isinstance(parts, str) or not all(map(str.strip, parts)) or len({*parts}) < len(parts):
        raise Refused(f"{name}.parts must be a list of texts that differ, and none of them empty")
    if is_step and (empty := [key for key in ("copy", "ask") if key in body and not all(
            map(str.strip, [body[key]] if isinstance(body[key], str) else body[key]))]):
        raise Refused(f"{name}.{empty[0]} is empty: leave it out")
    if "fills" in body:
        if not re.fullmatch(traysteps.NAME, body["fills"]):
            raise Refused(f"{name}.fills must be a name in angle brackets, such as <domain>")
        if "ask" not in body:
            raise Refused(f"{name}.fills needs ask, which says what value to give")


def guide_steps(value, name: str) -> list[dict]:
    """The steps of a new guide, in order. Their ids don't exist yet, so `needs` has their numbers."""
    if not (isinstance(value, list) and 1 <= len(value) <= STEPS_MAX):
        raise Refused(f"{name} must be a list of 1 to {STEPS_MAX} steps")
    out = []
    for number, step in enumerate(value, 1):
        here = f"{name}: step {number}"
        if not isinstance(step, dict) or not {"title"} <= step.keys() <= {"title", "body", "waits"}:
            raise Refused(f"{here} must be an object with title, and body and waits where they apply")
        given = {key: FIELDS[key](part, f"{here}: {key}") for key, part in step.items() if part is not None}
        needs = needed(given, "title") and given.get("body", {}).get("needs", [])
        if not all(type(n) is int and 1 <= n < number for n in (step.get("body") or {}).get("needs", [])):
            raise Refused(f"{here}: needs must be the numbers of steps before it, such as [{max(1, number - 1)}]")
        check_details(given.get("body", {}), "step", True, f"{here}: body")
        out.append({"body": {}, "waits": False, **given, "needs": needs})
    return out


def words_of_mine(value, name: str) -> str:
    """What the session says to him under a step."""
    out = visible(string(value, name), name).strip()
    if not 1 <= len(out) <= WORDS_SHOWN:
        raise Refused(f"{name}: 1 to {WORDS_SHOWN} characters")
    return out


def marks(value, name: str) -> list[str]:
    if not (isinstance(value, list) and all(
            isinstance(mark, str) and re.fullmatch(r"[0-9]{1,18}(/[0-9]{1,18}){2}", mark)
            for mark in value)):
        raise Refused(f"{name} must be a list of marks, as `turn` gave them")
    return value


FIELDS = {"action": string, "id": item_id, "rev": whole_number, "kind": one_of(KINDS),
          "title": one_line, "body": details, "parent": item_id, "waits": yes_or_no,
          "reason": one_of(REASONS), "skip": marks, "seqs": marks, "list": yes_or_no,
          "lead": yes_or_no, "stopped": one_of(STOPPED), "steps": guide_steps, "after": item_id,
          "text": words_of_mine, "again": one_line}


def checked(request) -> dict:
    """The request's known fields, each of its type. A null counts as left out, and a field of a
    different name (a lane, an author) as not there: who asks comes from `who` alone."""
    if not isinstance(request, dict):
        raise Refused("the request must be a JSON object")
    return {name: check(request[name], name) for name, check in FIELDS.items()
            if request.get(name) is not None}


def needed(request: dict, name: str):
    if name not in request:
        raise Refused(f"{name} is missing")
    return request[name]


# ---- Claude's requests ----------------------------------------------------------------------
def his_words(d: sqlite3.Connection, item: int, words: int) -> list[str]:
    """What he said about the item since its text became version words, or ever with 0. The present
    answer has a field of its own. A session that has just started must be able to read it all."""
    rows = d.execute("select what, data from event where item=? and actor='Hayden' "
                     "and data is not null and (?=0 or what not in ('answer','value')) and words>=? "
                     "and not (what='problem' and exists(select 1 from event later where later.item=event.item "
                     "and later.seq>event.seq and later.what='fine')) order by seq", (item, words, words))
    return [f"{SAID[row['what']]}: {row['data']}" for row in rows]


def in_short(said: list[str]) -> list[str]:
    """The newest of what he said, as much as a list has room for."""
    out, size = [], 0
    for text in reversed(said):
        size += len(text)
        if size > WORDS_SHOWN:
            out.append(text[:WORDS_SHOWN] + "... (cut here: show has it all)" if not out
                       else "(show has what he said before)")
            break
        out.append(text)
    return out[::-1]


def open_items(d: sqlite3.Connection, at: At, own: bool) -> list[dict]:
    """The lane's open items; the lead's are all of its repo's, unless own. His words in short."""
    whole_repo = at.is_lead and not own
    return in_a_list(d, "state<>'closed' and (item.scope=? or ? and item.scope like ?) "
                        "order by item.scope<>?, item.scope, coalesce(parent,id), parent is not null, place, id",
                     at.scope, whole_repo, f"{at.key}/%", at.scope)


def taken_off(d: sqlite3.Connection, at: At, own: bool) -> list[dict]:
    """The items of the same lanes that he took off the Tray, until their lane has ended a turn on that."""
    found = in_a_list(d, "state='closed' and reason=? and (item.scope=? or ? and item.scope like ?) and "
                         "done<(select max(seq) from event where event.item=id) "
                         "order by item.scope<>?, item.scope, id",
                      NOT_FOR_THE_TRAY, at.scope, at.is_lead and not own, f"{at.key}/%", at.scope)
    return [{**item, "reason": NOT_FOR_THE_TRAY} for item in found]


def in_a_list(d: sqlite3.Connection, where: str, *args) -> list[dict]:
    """Items as a session lists them. A guide says how far he is, and of its steps come only those he did
    something on or the session waits for. for_him: whether it is one more thing for him to do. A step is
    that only where the session stops for it and hasn't something to do there first: its guide says the
    rest."""
    rows = d.execute("select id, item.scope, parent, kind, title, state, rev, answer, words, need as waits "
                     f"from item join follow on item=id and follow.scope=item.scope where {where}",
                     args).fetchall()
    out, guides = [], {row["id"]: steps_as_left(d, row["id"]) for row in rows if row["kind"] == "guide"}
    for row in rows:
        said = in_short(his_words(d, row["id"], row["words"]))
        item = {**dict(row), "scope": lane_name(row["scope"]), "waits": bool(row["waits"]),
                "answer": row["answer"] and in_short([row["answer"]])[0], "he_said": said, "for_him": True}
        del item["parent"]
        if (steps := guides.get(row["id"])) is not None:
            item |= {"done": traysteps.progress(steps), "for_him": traysteps.waits_on_him(steps)}
        if steps := guides.get(row["parent"]):
            step = next(s for s in steps if s["id"] == row["id"])
            is_unanswered = step["wrong"] or step["asked"]
            if row["state"] == "open" and not (said or row["waits"] or is_unanswered):
                continue
            is_checked = traysteps.is_checked(step, steps)
            is_for_him = item["waits"] and row["state"] == "open" and not is_checked
            item |= {"guide": row["parent"], "step": traysteps.number(step, steps), "for_him": is_for_him,
                     "unanswered": is_unanswered, "checked": is_checked}
        out.append(item)
    return out


def show(d: sqlite3.Connection, at: At, request: dict) -> dict:
    row = item_row(d, at.key, needed(request, "id"))
    if row["scope"] != at.scope and not at.is_lead:
        raise Refused("that item belongs to a different lane")
    out = {**dict(row), "scope": lane_name(row["scope"]), "author": lane_name(row["author"]),
           "body": json.loads(row["body"]), "he_said": his_words(d, row["id"], 0)}
    steps = steps_of(d, row["parent"]) if row["parent"] else steps_as_left(d, row["id"])
    if row["kind"] == "guide":
        out["steps"] = [as_shown(step, steps) for step in steps]
    elif step := next((s for s in steps if s["id"] == row["id"]), None):
        out |= as_shown(step, steps)
    return out


def as_shown(step: dict, steps: list[dict]) -> dict:
    """A step with all that was said about it, for the session."""
    out = {key: step[key] for key in ("id", "rev", "state", "title", "body", "answer", "wrong", "asked", "again")}
    return {**out, "step": traysteps.number(step, steps), "parts_ticked": sorted(step["parts"]),
            "paused": traysteps.is_paused(step, steps), "talk": [f"{who}: {text}" for who, text in step["talk"]]}


def check_parent(d: sqlite3.Connection, at: At, parent: int, kind: str) -> None:
    row = item_row(d, at.key, parent)
    if row["scope"] != at.scope:
        raise Refused("the parent item belongs to a different lane")
    if (row["kind"], row["state"]) != ("guide", "open"):
        raise Refused(f"the parent must be an open guide, and T{parent} is a {row['kind']}, "
                      f"{row['state']}")
    if kind != "step":
        raise Refused(f"kind: what a guide holds are steps, and this is a {kind}")


# The fields that each of Claude's changes takes. One that is left out here and given all the same is refused, not
# passed over: the session would go on as if he had been shown it.
TAKES = {"add": ("kind", "title", "body", "parent", "after", "steps", "waits"),
         "edit": ("id", "rev", "title", "body", "waits", "again", "kind", "parent"),
         "withdraw": ("id", "rev", "reason"),
         "reply": ("id", "rev", "text")}
INSTEAD = {"text": "What he reads on an item goes in body.text, and reply answers under a step",
           "steps": "add with parent puts one more step in a guide", "after": "add puts a step in its place",
           "body": "edit changes the details", "title": "edit changes the title",
           "id": "edit changes an item that is there"}


def check_fields(action: str, request: dict) -> None:
    if strange := [key for key in request if key != "action" and key not in TAKES[action]]:
        more = f". {INSTEAD[strange[0]]}" if strange[0] in INSTEAD else ""
        raise Refused(f"{strange[0]}: {action} takes {', '.join(TAKES[action])}{more}")


def file(d: sqlite3.Connection, at: At, kind: str, name: str, body: dict, waits: bool,
    parent: int | None = None, place: int | None = None,
) -> int:
    item = d.execute("insert into item(scope,parent,kind,title,body,author,place) values(?,?,?,?,?,?,?)",
                     (at.scope, parent, kind, name, json.dumps(body), at.scope, place)).lastrowid
    seq = add_event(d, item_row(d, at.key, item), at.scope, "added")
    d.execute("insert into follow(item,scope,need,told,heard,done) values(?,?,?,?,?,?)",
              (item, at.scope, waits, seq, seq, seq))
    return item


def add(d: sqlite3.Connection, at: At, request: dict) -> dict:
    kind, name, parent = needed(request, "kind"), needed(request, "title"), request.get("parent")
    body, waits = request.get("body", {}), request.get("waits", False)
    if parent is not None:
        check_parent(d, at, parent, kind)
    elif "after" in request:
        raise Refused("after goes with parent: the guide this step is for")
    if "steps" in request and kind != "guide":
        raise Refused(f"steps: only a guide has them, and this is a {kind}")
    check_details(body, kind, parent is not None)
    if parent is not None:
        item = file(d, at, kind, name, body, waits, parent, make_room(d, parent, request.get("after")))
        step_changed(d, parent)
        return {"id": item, "rev": 1, **unfilled(d, parent, item)}
    item, ids = file(d, at, kind, name, body, waits), []
    for place, step in enumerate(request.get("steps", ()), 1):
        needs = {"needs": [ids[n - 1] for n in step["needs"]]} if step["needs"] else {}
        ids.append(file(d, at, "step", step["title"], {**step["body"], **needs}, step["waits"], item, place))
    if not ids:
        return {"id": item, "rev": 1}
    step_changed(d, item)
    return {"id": item, "rev": 1, "steps": ids, **unfilled(d, item)}


# ---- guides ---------------------------------------------------------------------------------
def all_steps(d: sqlite3.Connection, guide: int) -> list[dict]:
    """A guide's steps in order, closed ones too, with what traysteps works on."""
    rows = d.execute("select * from item where parent=? order by place is null, place, id", (guide,)).fetchall()
    events, parts = {row["id"]: [] for row in rows}, {row["id"]: set() for row in rows}
    for event in d.execute("select event.* from event join item on item.id=event.item where parent=? "
                           "order by seq", (guide,)):
        events[event["item"]].append(event)
    for item, text in d.execute("select part.item, text from part join item on id=part.item where parent=?",
                                (guide,)):
        parts[item].add(text)
    return [{**dict(row), "body": json.loads(row["body"]), "parts": parts[row["id"]],
             **traysteps.facts(events[row["id"]], lane_name)} for row in rows]


def steps_of(d: sqlite3.Connection, guide: int) -> list[dict]:
    """The steps that are on the guide."""
    return [step for step in all_steps(d, guide) if step["state"] != "closed"]


def steps_as_left(d: sqlite3.Connection, guide: int) -> list[dict]:
    """steps_of, also of a guide that is closed: then the steps that closed with it, in the state each had."""
    if not is_closed(d, guide):
        return steps_of(d, guide)
    return [{**step, "state": state_before(d, step["id"])} for step in all_steps(d, guide)
            if step["reason"] == WITH_ITS_GUIDE]


def state_before(d: sqlite3.Connection, step: int) -> str:
    """The state a step had when it closed with its guide."""
    return d.execute("select was from event where item=? and what='guide closed' order by seq desc",
                     (step,)).fetchone()["was"]


def make_room(d: sqlite3.Connection, guide: int, after: int | None) -> int:
    """The place of a new step: after one that is there, first when `after` is the guide itself, or else last."""
    steps = all_steps(d, guide)
    if after is None:
        at = len(steps)
    elif after == guide:
        at = 0
    elif found := [n for n, step in enumerate(steps, 1) if step["id"] == after]:
        at = found[0]
    else:
        raise Refused(f"after must be a step of T{guide}, or T{guide} itself to put this one first")
    for place, step in enumerate(steps, 1):
        d.execute("update item set place=? where id=?", (place + (place > at), step["id"]))
    return at + 1


def flaw_of(d: sqlite3.Connection, guide: int) -> str:
    """Why a guide's steps don't fit together, or ""."""
    steps = all_steps(d, guide)
    if len(steps) > STEPS_MAX and sum(step["state"] != "closed" for step in steps) > STEPS_MAX:
        return f"a guide has {STEPS_MAX} steps at most"
    why = traysteps.flaw(steps)
    return why and f"body.{why}"


def step_changed(d: sqlite3.Connection, guide: int) -> None:
    """A session wrote on a guide's steps: they still fit together, or nothing of it counts, and the guide
    is new to him again."""
    if why := flaw_of(d, guide):
        raise Refused(why)
    d.execute("update item set opened=0 where id=?", (guide,))


def unfilled(d: sqlite3.Connection, guide: int, item: int | None = None) -> dict:
    """A note for the session on what looks like a placeholder in its commands and that no step fills. It is
    no refusal, since <div> in something to paste looks the same. item: the one step it wrote."""
    steps = steps_of(d, guide)
    known = traysteps.values(steps)
    found = [f"T{step['id']} has {name}" for step in steps if item in (None, step["id"])
             for name in dict.fromkeys(traysteps.named_in(step)) if name not in known]
    if not found:
        return {}
    return {"note": f"{', '.join(found)} in a command, and no step fills that, so he copies it as it stands. If "
                    "it stands for a value of his, give a step ask and fills for it."}


def is_closed(d: sqlite3.Connection, item: int | None) -> bool:
    row = d.execute("select state from item where id=?", (item,)).fetchone()
    return row is not None and row["state"] == "closed"


def close_steps(d: sqlite3.Connection, guide: int, actor: str) -> None:
    """The guide closes, and its steps with it. Each one's event keeps the state it had."""
    for row in d.execute("select * from item where parent=? and state<>'closed'", (guide,)).fetchall():
        d.execute("update item set state='closed', reason=?, rev=rev+1 where id=?", (WITH_ITS_GUIDE, row["id"]))
        add_event(d, row, actor, "guide closed")
        if actor != GUIDE:
            acted_on(d, row)


def open_steps(d: sqlite3.Connection, guide: int, actor: str) -> None:
    """The guide opens again, and the steps that closed with it are as they were."""
    for row in d.execute("select * from item where parent=? and state='closed' and reason=?",
                         (guide, WITH_ITS_GUIDE)).fetchall():
        was = state_before(d, row["id"])
        d.execute("update item set state=?, reason=null, rev=rev+1 where id=?", (was, row["id"]))
        add_event(d, row, actor, "guide opened")


def check_unheard(d: sqlite3.Connection, at: At, guide: int) -> None:
    """A guide's rev doesn't show what he did on its steps. A tick may go with the guide, but not a question
    or a value that the session is about to be told."""
    if ids := [w.item for w in waits_for(d, at.scope) if w.row["parent"] == guide and w.how != "quiet"]:
        raise Refused(f"he did something on T{ids[0]} that you haven't been told yet. It is on its way to "
                      "you: deal with it first")


def check_filled(d: sqlite3.Connection, row: sqlite3.Row, fills: str | None) -> None:
    """A step's value goes into commands of the others. Without that step, they would hold a <name>, which
    a shell takes for a file. fills: what the step will fill from now on."""
    was = json.loads(row["body"]).get("fills") if row["state"] != "closed" else None  # closed: it fills nothing
    for step in steps_of(d, row["parent"]) if was and was != fills else ():
        if step["id"] != row["id"] and any(was in block for block in traysteps.blocks(step["body"])):
            raise Refused(f"T{step['id']} has {was} in a command, which this step fills: edit that one first")


def own_item(d: sqlite3.Connection, at: At, request: dict) -> sqlite3.Row:
    """The item a session may change: its lane's, and as it last saw it, since he may have ticked
    or answered it meanwhile."""
    row = item_row(d, at.key, needed(request, "id"))
    if row["scope"] != at.scope:
        raise Refused(f"that item belongs to lane {lane_name(row['scope'])}, and only that lane can "
                      "change it: message it" if at.is_lead
                      else "that item belongs to a different lane")
    if request.get("rev") != row["rev"]:
        raise Refused(f"T{row['id']} changed (now rev {row['rev']}, {row['state']}): show it first")
    return row


def acted_on(d: sqlite3.Connection, row: sqlite3.Row) -> None:
    """The lane changed the item, so it is finished with what it had heard about it."""
    d.execute("update follow set done=max(done,told) where item=? and scope=?",
              (row["id"], row["scope"]))


def withdraw(d: sqlite3.Connection, at: At, request: dict) -> dict:
    row, reason = own_item(d, at, request), needed(request, "reason")
    if row["state"] == "closed":
        return {"id": row["id"], "closed": row["reason"]}
    if row["kind"] == "guide":
        check_unheard(d, at, row["id"])
        close_steps(d, row["id"], at.scope)
    if row["parent"]:
        if row["state"] != "open":
            raise Refused(f"T{row['id']} is done, and a finished step stays on its guide: withdraw "
                          f"T{row['parent']} once you have dealt with all of it")
        check_filled(d, row, None)
    d.execute("update item set state='closed', reason=?, words=words+1, rev=rev+1 where id=?",
              (reason, row["id"]))
    add_event(d, row, at.scope, "closed", reason)
    acted_on(d, row)
    return {"id": row["id"], "closed": reason, **(ended(d, row["parent"]) if row["parent"] else {})}


def ended(d: sqlite3.Connection, guide: int) -> dict:
    """A note for the session that took the last open step off a guide: no act of his will tell it."""
    if not guide_finished(d, guide):
        return {}
    how = f"Every step of T{guide} is done now" if steps_of(d, guide) else f"T{guide} has no steps left"
    return {"note": f"{how}, so nothing there waits on him. Deal with what he did, then withdraw T{guide}."}


def edit(d: sqlite3.Connection, at: At, request: dict) -> dict:
    """New words open the item again, since his tick was about the old ones. Without any, his tick
    or answer stands. `again` opens a finished step also with the words it has."""
    row, again = own_item(d, at, request), request.get("again")
    if fixed := [key for key in ("kind", "parent") if request.get(key, row[key]) != row[key]]:
        raise Refused(f"{fixed[0]}: an edit can't change that. Withdraw it and add a new one")
    guide = row["parent"]
    if guide and is_closed(d, guide):
        raise Refused(f"its guide T{guide} is closed: edit that one first, which opens it with its steps")
    if again and not (guide and row["state"] in ("ticked", "answered")):
        raise Refused("again is for a step he has finished. This one is " + (row["state"] if guide else "no step"))
    if "waits" in request:
        d.execute("update follow set need=? where item=? and scope=?",
                  (request["waits"], row["id"], at.scope))
    old = row["title"], json.loads(row["body"])
    name, body = new = request.get("title", old[0]), request.get("body", old[1])
    if new == old and not again:
        if row["state"] == "closed":
            raise Refused(f"T{row['id']} is still closed: only new words, in its title or body, open it again")
        return {"id": row["id"], "rev": row["rev"]}
    check_details(body, row["kind"], bool(guide))
    if guide:
        check_filled(d, row, body.get("fills"))
        keep_parts(d, row, old[1].get("parts", []), body.get("parts", []), again)
    d.execute("update item set title=?, body=?, words=words+1, rev=rev+1, state='open', "
              "answer=null, reason=null where id=?", (name, json.dumps(body), row["id"]))
    if new != old:
        add_event(d, row, at.scope, "edited", json.dumps(old[1]) if guide else None)
    if again:
        add_event(d, row, at.scope, "again", again)
    if guide and row["state"] == "answered":  # so that he can send it again, or change it
        offer_value(d, row["id"])
    if guide:
        step_changed(d, guide)
    elif row["kind"] == "guide" and row["state"] == "closed":
        open_steps(d, row["id"], at.scope)
    acted_on(d, row)
    return {"id": row["id"], "rev": row["rev"] + 1, **(unfilled(d, guide, row["id"]) if guide else {})}


def keep_parts(d: sqlite3.Connection, row: sqlite3.Row, old: list[str], new: list[str], again: str | None) -> None:
    """The parts he ticked stay ticked where the edit left them alone. A step he finished had them all."""
    if row["state"] in ("ticked", "answered"):
        d.executemany("insert or ignore into part values(?,?)", [(row["id"], text) for text in old])
    gone = {*old} if again else {*old} - {*new}
    d.executemany("delete from part where item=? and text=?", [(row["id"], text) for text in gone])


def reply(d: sqlite3.Connection, at: At, request: dict) -> dict:
    """The session's answer under a step. It ends the pause that his "it's wrong" began. Its rev changes,
    so that he does nothing on the step before he has seen it."""
    row, text = own_item(d, at, request), needed(request, "text")
    if not row["parent"]:
        raise Refused("only a step of a guide takes a reply: answer this in the chat")
    if row["state"] == "closed":
        raise Refused(f"T{row['id']} is closed")
    d.execute("update item set rev=rev+1 where id=?", (row["id"],))
    add_event(d, row, at.scope, "reply", text)
    step_changed(d, row["parent"])
    acted_on(d, row)
    return {"id": row["id"], "rev": row["rev"] + 1}


def reads(d: sqlite3.Connection, at: At, session: str) -> None:
    if not take(d, at.scope, session):
        raise Refused("a different session in this folder has the Tray, so nothing he does there "
                      "would reach you. List this in your reply instead")


# ---- the plugin's requests ------------------------------------------------------------------
def turn(d: sqlite3.Connection, at: At, session: str, request: dict) -> dict:
    """What a turn starts with, in one call: what waits, the open items for a session that has
    seen no list yet, and for the lead what lies in lanes with nobody there."""
    if not take(d, at.scope, session):
        return {"reader": False}
    skip = request.get("skip", [])
    pending = bundle(d, waits_for(d, at.scope, skip))
    items = open_items(d, at, own=True) if request.get("list") else None
    if items:
        told = {*skip, *(pending["seqs"] if pending else ())}
        later = {w.item for w in waits_for(d, at.scope) if w.mark not in told}
        for item in items:
            if item["id"] in later:  # not all of its news is told with this: see event_line
                item["rev"] = None
    return {"reader": True, "pending": pending, "items": items,
            "alone": left_alone(d, at) if request.get("lead") and at.is_lead else None}


def mark_as(d: sqlite3.Connection, at: At, session: str, request: dict) -> dict:
    """confirm: Claude has seen these. finished: and ended a turn with an answer. again: that turn
    died, so they wait once more. A mark counts only from where it starts: older news that was put
    back while it was on its way in must not be skipped."""
    if not take(d, at.scope, session):
        return {"reader": False}
    sets = {"confirm": "told=iif(told>=:after, max(told,:last), told), heard=max(heard,:last)",
            "finished": "done=iif(done>=:after, max(done,:last), done)",
            "again": "told=min(told,done,:after)"}[request["action"]]
    for mark in needed(request, "seqs"):
        item, after, last = map(int, mark.split("/"))
        d.execute(f"update follow set {sets} where item=:item and scope=:scope",
                  {"item": item, "after": after, "last": last, "scope": at.scope})
    return {"ok": 1}


def set_stopped(d: sqlite3.Connection, at: At, session: str, request: dict) -> dict:
    """The session's turn broke off, it asks for his yes to a plan, or it goes on: the panes show which."""
    if not take(d, at.scope, session):
        return {"reader": False}
    d.execute("update reader set stopped=? where scope=?", (needed(request, "stopped"), at.scope))
    return {"ok": 1}


def op(d: sqlite3.Connection, at: At, session: str, request) -> dict:
    """One request, Claude's or the plugin's. Refused when it is turned down."""
    request = checked(request)
    action = request.get("action")
    with transaction(d):
        if action == "turn":
            return turn(d, at, session, request)
        if action in ("confirm", "finished", "again"):
            return mark_as(d, at, session, request)
        if action == "state":
            return set_stopped(d, at, session, request)
        if action == "list":
            return {"items": [*open_items(d, at, own=False), *taken_off(d, at, own=False)]}
        if action == "show":
            return show(d, at, request)
        if action in ("add", "edit", "withdraw", "reply"):
            check_fields(action, request)
            reads(d, at, session)
            return {"add": add, "edit": edit, "withdraw": withdraw, "reply": reply}[action](d, at, request)
    raise Refused(f"action must be one of {', '.join(CLAUDES)}")


# ---- Hayden's side --------------------------------------------------------------------------
def hayden(d: sqlite3.Connection, scope_key: str, act: dict) -> dict:
    """Something he did to an item of the repo scope_key: {do, id, rev, text}. rev is the one he was
    shown, so he never acts on words he hasn't seen."""
    do, text = act["do"], act.get("text")
    with transaction(d):
        row = item_row(d, scope_key, act["id"])
        if act["rev"] != row["rev"]:
            raise Refused("changed since it was drawn")
        if do == "answer" and row["parent"]:
            do = "value"
        if do == "value":
            text = (text or "").strip()  # a copied one often ends in a new line
        check_act(d, row, do, text)
        state = {"tick": "ticked", "untick": "open", "answer": "answered", "value": "answered",
                 "remove": "closed"}.get(do, row["state"])
        answer = {"answer": text, "value": text, "tick": None, "untick": None}.get(do, row["answer"])
        reason = NOT_FOR_THE_TRAY if do == "remove" else None
        d.execute("update item set state=?, answer=?, reason=?, rev=rev+1, opened=words where id=?",
                  (state, answer, reason, row["id"]))
        d.execute("update item set opened=words where id=?", (row["parent"],))
        if text is not None:  # he has sent what he was typing
            is_one = row["parent"] and "ask" not in json.loads(row["body"])
            drop_draft(d, row["id"], do if do in ASIDES else "", is_one)
        if row["kind"] == "guide" and do == "remove":
            close_steps(d, row["id"], GUIDE)
        elif row["kind"] == "guide" and do == "untick":
            open_steps(d, row["id"], GUIDE)
        add_event(d, row, "Hayden", do, text)
        if state == "open" and do == "untick":
            offer_value(d, row["id"])
        if row["parent"] and row["state"] == "closed" and flaw_of(d, row["parent"]):
            raise Refused("the session has changed its guide since, and it fits there no more")
    return {"ok": 1}


def check_act(d: sqlite3.Connection, row: sqlite3.Row, do: str, text: str | None) -> None:
    """Refuses what he can't do on an item as it is now, whatever an older screen offers him."""
    if do not in SAID:
        raise Refused("no such act")
    if row["state"] == "closed" and do != "untick":
        raise Refused("closed")
    if row["parent"] and is_closed(d, row["parent"]):
        raise Refused(f"it closed with its guide: take that back on T{row['parent']}")
    if do == "tick" and row["state"] != "open":
        raise Refused("already ticked or answered")  # a tick would wipe his answer
    if do == "untick" and row["state"] == "open" or do == "fine" and not facts_of(d, row["id"])["wrong"]:
        raise Refused("nothing to take back")
    if row["kind"] == "guide" and do in ON_STEPS:
        raise Refused("that goes on one of its steps")
    if do == "value":
        if not text:
            raise Refused("there is no value yet")
    if do in ("value", "answer"):
        check_secret(text or "")
    if row["parent"]:
        if do == "remove":
            raise Refused("a step goes with its guide. Ask on it if it doesn't belong there")
        if do in GIVES:
            check_unpaused(steps_of(d, row["parent"]), row["id"])
        is_asked = "ask" in json.loads(row["body"])
        if do == "tick" and is_asked:
            raise Refused("it asks for a value")
        if do == "value" and not is_asked:
            raise Refused("it asks for no value now")


def check_unpaused(steps: list[dict], item: int) -> None:
    step = next(step for step in steps if step["id"] == item)
    if why := traysteps.why_paused(step, steps):
        raise Refused(why)


def check_secret(value: str) -> None:
    if traysteps.SECRET.search(value):
        raise Refused("that looks like a key or a token, and those never go on the Tray. It wasn't kept")


def tick_part(d: sqlite3.Connection, scope_key: str, item: int, rev: int, text: str, is_on: bool) -> None:
    """He ticks one part of a step, or takes that back. No session is told: it reads them with the step."""
    with transaction(d):
        row = item_row(d, scope_key, item)
        if rev != row["rev"]:
            raise Refused("changed since it was drawn")
        if row["state"] != "open" or text not in json.loads(row["body"]).get("parts", []):
            raise Refused("that part isn't there to tick")
        if is_on:
            check_unpaused(steps_of(d, row["parent"]), item)
            d.execute("insert or ignore into part values(?,?)", (item, text))
        else:
            d.execute("delete from part where item=? and text=?", (item, text))
        d.execute("update item set opened=words where id in (?,?)", (item, row["parent"]))


def keep_draft(d: sqlite3.Connection, item: int, text: str, act: str = "", rev: int | None = None) -> None:
    """What he has typed on an item so far: as one of ASIDES, or for the item itself. It is his alone: no session
    is told. Raises Refused for a key where an item asks for a value, and keeps nothing then.
    rev: the item's as he typed it, or None for the present one. A session may have taken the question away since.
    Then he hasn't seen that his value and his question are one text now, so the one he typed takes the place of
    itself alone."""
    with transaction(d):
        row = d.execute("select kind, parent, body, rev from item where id=?", (item,)).fetchone()
        is_asked = row and (row["kind"] == "waiting" or "ask" in json.loads(row["body"]))
        is_one = bool(row and row["parent"] and not is_asked and rev in (None, row["rev"]))
        if is_one:
            act = act or "question"  # as aside_of has it
        is_secret = not act and row and (is_asked or row["parent"]) and traysteps.SECRET.search(text)
        drop_draft(d, item, act, is_one)
        if text and not is_secret:
            d.execute("insert into aside values(?,?,?)" if act else "insert into draft values(?,?)",
                      (item, act, text) if act else (item, text))
    if is_secret:
        check_secret(text)


def offer_value(d: sqlite3.Connection, item: int) -> None:
    """Puts an answer or value that no longer stands back where he typed it, as words he hasn't sent, unless he
    has begun a new one there. Not on a step that asks for no value any more: he would never see it there."""
    row = d.execute("select parent, body from item where id=?", (item,)).fetchone()
    if row["parent"] and "ask" not in json.loads(row["body"]):
        return
    d.execute("insert or ignore into draft select item, data from event where item=? and what in ('answer','value') "
              "and actor='Hayden' and not exists(select 1 from event later where later.item=event.item "
              "and later.what='tick' and later.seq>event.seq) order by seq desc limit 1", (item,))


def drop_draft(d: sqlite3.Connection, item: int, act: str = "", is_one: bool = False) -> None:
    """is_one: he has seen his value as a part of his question, as aside_of shows it."""
    if act:
        d.execute("delete from aside where item=? and act=?", (item, act))
    if not act or act == "question" and is_one:
        d.execute("delete from draft where item=?", (item,))


def aside_of(item: dict, asides: dict[str, str]) -> dict:
    """An item with his words beside it. On a step that asks for no value now, what he typed as one is shown
    as a question, since nothing else there would show it. `apart`: the two, for a Tray that has words the store
    couldn't take."""
    if item["parent"] and "ask" not in item["body"] and item["draft"]:
        words = asides.get("question", ""), item["draft"]
        item, asides = {**item, "draft": "", "apart": words}, {**asides, "question": " ".join(filter(None, words))}
    return {**item, "asides": asides}


def opened(d: sqlite3.Connection, key: str, item: int, rev: int) -> None:
    """He opened the item, so it is no longer new to him. His sight alone: no event, no new rev."""
    d.execute("update item set opened=words where id=? and rev=? and scope like ?",
              (item, rev, f"{key}/%"))


# Whether there are words on the item that he hasn't sent, of a query with draft joined to it.
UNSENT = "(text is not null or exists(select 1 from aside where aside.item=id))"


def shown_items(d: sqlite3.Connection, where: str, *args) -> list[dict]:
    rows = d.execute("select id, item.scope, parent, kind, title, body, state, answer, author, rev, reason, "
                     "opened<words as new, need as waits, coalesce(text,'') as draft, "
                     "(select max(seq) from event where event.item=id) as seq from item "
                     "join follow on follow.item=id and follow.scope=item.scope "
                     "left join draft on draft.item=id "
                     f"where {where}", args)
    asides: dict[int, dict[str, str]] = {}
    for item, act, text in d.execute("select * from aside"):
        asides.setdefault(item, {})[act] = text
    return [aside_of({**dict(row), "body": json.loads(row["body"]), "new": bool(row["new"]),
                      "waits": bool(row["waits"])}, asides.get(row["id"], {})) for row in rows.fetchall()]


STEP_FACTS = ("parts", "wrong", "asked", "again", "talk", "was", "seq")


def with_steps(d: sqlite3.Connection, items: list[dict]) -> list[dict]:
    """The same with each guide's steps in it, and with what the drawings read of a step."""
    by_id = {item["id"]: item for item in items}
    out = [item for item in items if item["parent"] not in by_id]
    for guide in out:
        if guide["kind"] == "guide":
            guide["steps"] = [
                {**by_id[step["id"]], **{key: step[key] for key in STEP_FACTS},
                 "written": max(0.0, time.time() - step["at"])}
                for step in steps_of(d, guide["id"]) if step["id"] in by_id]
    return out


def board(d: sqlite3.Connection, at: At) -> dict:
    """All that a lane's pane draws, in one reading: its items, what closed lately, whether its
    session listens, and for the lead every lane that has an item. What closed on a lane is the lead's
    too when he did something on it, since he may have done it there. Words he never sent stay."""
    d.execute("begin")
    try:
        items = with_steps(d, shown_items(d, "state<>'closed' and item.scope=? order by id", at.scope))
        whose = "item.scope=?"
        if at.is_lead:
            whose = (f"({whose} or item.scope like '{at.key}/%' and ({UNSENT} or exists("
                     "select 1 from event where event.item=id and actor='Hayden')))")
        # A guide's steps don't show beside it, but for one he typed on: his words must be found.
        closed = shown_items(d, f"state='closed' and {whose} and ({UNSENT} or reason<>? and (select max(t) "
                             f"from event where event.item=id)>?) order by not {UNSENT}, seq desc limit ?",
                             at.scope, WITH_ITS_GUIDE, time.time() - RECENT, CLOSED_SHOWN)
        for item in closed:
            item["steps"] = []
        lanes = {}
        if at.is_lead:
            for item in with_steps(d, shown_items(d, "state<>'closed' and item.scope like ? and item.scope<>? "
                                                  "order by item.scope, id", f"{at.key}/%", at.scope)):
                lanes.setdefault(lane_name(item["scope"]), []).append(item)
        reader = d.execute("select * from reader where scope=?", (at.scope,)).fetchone()
    finally:
        d.execute("commit")
    ago = now() - reader["beat"] if reader else LEASE + 1
    return {"lane": lane_name(at.scope), "items": items, "closed": closed,
            "lanes": [{"lane": lane, "items": its} for lane, its in lanes.items()],
            "attended": 0 <= ago <= LEASE, "stopped": reader["stopped"] if reader else "no"}


def planning(d: sqlite3.Connection, at: At) -> set[str]:
    """The lanes whose session asks for his yes to a plan. One that was killed there still says so."""
    rows = d.execute("select scope from reader where stopped='plan' and scope like ?", (f"{at.key}/%",))
    return {lane_name(row["scope"]) for row in rows}


# ---- the pane's own row -----------------------------------------------------------------------
def pane_here(pane: str | None = None) -> str | None:
    """A tmux pane, this process's by default, named so that no pane of a different server has the
    same name. None outside tmux."""
    server, pane = os.environ.get("TMUX", "").rpartition(",")[0], pane or os.environ.get("TMUX_PANE")
    return f"{server} {pane}" if server and pane else None


def pane_row(d: sqlite3.Connection, scope: str) -> sqlite3.Row | None:
    """The scope's pane, unless it stopped saying that it is there."""
    row = d.execute("select * from pane where scope=?", (scope,)).fetchone()
    return row if row and 0 <= now() - row["beat"] <= PANE_LEASE else None


def pane_beat(d: sqlite3.Connection, scope: str, pane: str, beside: str, shown: str,
              is_first: bool = False) -> bool:
    """The pane says that it is there and what it shows. False: a newer one has taken its place,
    as each does with its first beat, and this one should close."""
    with transaction(d):
        row = pane_row(d, scope)
        if row and row["id"] != pane and not is_first:
            return False
        d.execute("insert or replace into pane values(?,?,?,?,?)",
                  (scope, pane, beside, shown, now()))
    return True


def pane_left(d: sqlite3.Connection, scope: str, pane: str) -> None:
    d.execute("delete from pane where scope=? and id=?", (scope, pane))


def pane_shows(d: sqlite3.Connection, scope: str, beside: str | None) -> str:
    """What he can see of a scope's Tray: one of SHOWN, or gone. beside: the asking session's pane.
    A Tray beside a different one is gone too: the lane's session has moved, so it gets a new one."""
    row = pane_row(d, scope)
    return row["shown"] if row and beside in (None, row["beside"]) else "gone"


def give_to_lead(d: sqlite3.Connection, key: str, lane_id: str) -> int:
    """Move a closing lane's items, and everything it wasn't told yet, to its repo's lead. Closed
    items go too, without a word: he can still take a tick back on one, and somebody has to hear
    that. Returns how many open items moved."""
    lane, lead = f"{key}/{lane_id}", lead_scope(key)
    if lane == lead:
        raise ValueError("the lead's own items have nowhere to go")
    with transaction(d):
        moved = d.execute("select * from item where scope=? and state<>'closed'",
                          (lane,)).fetchall()
        moved = [row for row in moved if not row["parent"]]  # a guide speaks for its steps
        waiting = []  # but not for those on which he waits for an answer
        for row in moved:
            answer = f", answered {row['answer']}" if row["answer"] else ""
            steps = steps_of(d, row["id"])  # none, but on a guide
            waiting += [step["id"] for step in steps if step["wrong"] or step["asked"]]
            how_far = f", {traysteps.progress(steps)}" if steps else ""
            how_far += "".join(f", T{step['id']} answered {step['answer']}" for step in steps if step["answer"])
            add_event(d, row, lane, "handed over", row["state"] + answer + how_far)
        d.execute("update item set scope=? where scope=?", (lead, lane))
        d.execute("update follow set scope=?, told=min(told,done) where scope=?", (lead, lane))
        d.executemany("update follow set told=min(told,answered), done=min(done,answered) from (select item as i, "
                      f"max(iif(what in {traysteps.ANSWERS}, seq, 0)) as answered from event where item=?) "
                      "where item=i", [(item,) for item in waiting])
        d.execute("delete from reader where scope=?", (lane,))
        d.execute("delete from pane where scope=?", (lane,))
    return len(moved)


def hand_over(key: str, lane_id: str) -> int:
    """give_to_lead for `lane done`, whether or not the switch is on: items filed while it was must
    not stay with a lane that is gone. The lane's sessions must have ended first, or one could
    still file. With no store it creates none."""
    if not os.path.exists(store_path()):
        return 0
    with contextlib.closing(connect(store_path())) as d:
        return give_to_lead(d, key, lane_id)


# ---- the bell -------------------------------------------------------------------------------
def say(reply: dict) -> None:
    print(json.dumps(reply), flush=True)


class Bell:
    """Says when something new waits for a lane's session; the session then reads it from the
    store. It also keeps the session's place as the lane's reader."""

    def __init__(self, d: sqlite3.Connection, scope: str, session: str):
        self.d, self.scope, self.session = d, scope, session
        self.holder = None   # None: not said yet, so a session that isn't the reader hears that too
        self.beat = None
        self.seen = None     # the store's version when nothing was left to ring for
        self.due = None      # when to ring for what was found
        self.offered = set()  # (mark, how) rung for already
        self.rung = now()
        self.beside = pane_here()
        self.pane = None     # what the plugin was told of the pane; None: nothing yet
        self.looked = None   # the store's version when the pane was last looked at

    def step(self) -> float:
        """One look at the store. Returns the seconds until the next."""
        due = self.beat is None or now() - self.beat > BEAT
        if due:
            self.keep_place()
        if self.holder:
            self.look()
            self.look_at_pane(due)
        return 0.1 if self.due else 0.25

    def keep_place(self) -> None:
        was = self.holder
        with transaction(self.d):
            self.holder = take(self.d, self.scope, self.session, is_bell=True)
        self.beat = now()
        if self.holder != was:
            self.seen = self.due = self.pane = self.looked = None
            say({"holder": self.holder})

    def look_at_pane(self, due: bool) -> None:
        """due: look though nothing was written, since a pane that was killed writes nothing."""
        stamp = self.d.execute("PRAGMA data_version").fetchone()[0]
        if stamp == self.looked and not due:
            return
        self.looked, was = stamp, self.pane
        self.pane = pane_shows(self.d, self.scope, self.beside)
        if self.pane != was:
            say({"pane": self.pane})

    def look(self) -> None:
        if now() - self.rung > AGAIN:  # a wake that is still waiting got lost on its way
            self.offered = {(mark, how) for mark, how in self.offered if how != "wake"}
            self.seen, self.rung = None, now()
        stamp = self.d.execute("PRAGMA data_version").fetchone()[0]
        if stamp == self.seen:
            return
        new = [w for w in waits_for(self.d, self.scope) if (w.mark, w.how) not in self.offered]
        if new and self.due is None:
            self.due = now() + TOGETHER
        if new and now() < self.due:
            return
        if new:
            self.offered.update((w.mark, w.how) for w in new)
            say({"ring": strongest(new)})
        self.due, self.seen = None, stamp


class Switch:
    """The switch as the bell reads it: parsed only when the config changed, since the bell looks
    four times a second."""

    def __init__(self, config: str):
        self.config, self.stamp, self.last = config, None, False

    def on(self) -> bool:
        try:
            st = os.stat(self.config)
        except OSError:
            return False
        stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
        if stamp != self.stamp:
            self.stamp, self.last = stamp, switched_on(self.config)
        return self.last


def told_to_end() -> int:
    """A descriptor that can be read once this process is told to end (SIGTERM, SIGHUP), so that a
    signal is one more thing to wait for and never cuts into a transaction."""
    out, into = os.pipe()
    os.set_blocking(into, False)
    signal.set_wakeup_fd(into)
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: None)
    return out


def follow(d: sqlite3.Connection, at: At, session: str) -> None:
    """The bell, until the switch goes off or Claude exits. Then stdin closes, however Claude died,
    or Claude Code ends this process first. Either way it gives up its place, or the lane's next
    session would hear nothing for LEASE seconds."""
    ended = told_to_end()
    bell, switch = Bell(d, at.scope, session), Switch(at.config)
    while is_on := switch.on():
        ready = select.select([0, ended], [], [], bell.step())[0]
        if ended in ready or ready and not os.read(0, 65536):
            break
    leave(d, at.scope, session)
    if not is_on:
        say({"off": True})


# ---- the commands ---------------------------------------------------------------------------
def run_op(at: At, session: str, raw: bytes) -> dict:
    """The answer to one request. The switch is read each time, so off stops an open session too."""
    if not switched_on(at.config):
        return {"off": True}
    try:
        try:
            request = json.loads(raw)
        except (ValueError, RecursionError):  # json recurses on nesting
            raise Refused("the request must be JSON")
        with contextlib.closing(connect(store_path())) as d:
            return op(d, at, session, request)
    except Refused as e:
        return {"error": str(e)}  # practices-allow: SEC-08 a refusal written for the caller


def main(argv: list[str]) -> int:
    """tray-store: what the plugin runs. It has no command that ticks or answers."""
    ap = argparse.ArgumentParser(prog="tray-store", allow_abbrev=False)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("who").add_argument("root")
    for name in ("op", "follow"):
        p = sub.add_parser(name)
        p.add_argument("at", type=At.read)
        p.add_argument("session")
    sub.add_parser("hook")
    args = ap.parse_args(argv)
    if args.command == "who":
        found = locate(args.root)
        say({"on": True, "at": found.text()} if isinstance(found, At)
            else {"on": False, "why": found})
    elif args.command == "op":
        try:
            say(run_op(args.at, args.session, sys.stdin.buffer.read()))
        except sqlite3.OperationalError as e:
            if e.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:  # the low byte: any kind of busy
                raise
            print(f"the store is locked: {e}", file=sys.stderr)
            return LOCKED
    elif args.command == "hook":
        import trayhooks  # which imports this module
        if answer := trayhooks.answer(json.load(sys.stdin), os.environ):
            say(answer)
    else:
        with contextlib.closing(connect(store_path())) as d:
            follow(d, args.at, args.session)
    return 0


def connect_to_read(path: str) -> sqlite3.Connection:
    """The store, read-only. In the Bash sandbox its folder can't be written, so SQLite can't make
    the file its readers share, and the normal way fails unless a session has the store open. Then
    immutable mode reads the main file alone.
    limit: that misses what is still in the -wal file, and says so; it needs a copy of both files
    if the list ever has to be exact there."""
    for mode in ("mode=ro", "immutable=1"):
        d = sqlite3.connect(f"file:{quote(path)}?{mode}", uri=True, isolation_level=None,
                            timeout=BUSY)
        d.row_factory = sqlite3.Row
        try:
            found = version(d)
        except sqlite3.OperationalError:
            d.close()
            if mode == "immutable=1":
                raise
            continue
        if mode == "immutable=1" and os.path.exists(wal := path + "-wal") and os.path.getsize(wal):
            print("tray: read without the store's -wal file, so the newest changes may be missing",
                  file=sys.stderr)
        if 0 < found < SCHEMA:  # no session has opened it since dotclaude was updated
            with contextlib.closing(d):
                copy = sqlite3.connect(":memory:", isolation_level=None)
                copy.row_factory = sqlite3.Row
                d.backup(copy)
            upgrade(copy)
            return copy
        return d


def tray(argv: list[str]) -> int:
    """tray: the open items of the lane it runs in, or for the lead all of its repo's."""
    ap = argparse.ArgumentParser(prog="tray", allow_abbrev=False, description=(
        "List the Tray's open items: this lane's, or in the main checkout all of the repo's."))
    ap.add_argument("--json", action="store_true",
                    help='one object: {"on": true, "items": [...]} or {"on": false, "why": ...}')
    args = ap.parse_args(argv)
    at = locate(os.getcwd())
    items = []
    if isinstance(at, At) and os.path.exists(store_path()):
        with contextlib.closing(connect_to_read(store_path())) as d:
            items = open_items(d, at, own=False) if version(d) else []
    if args.json:
        say({"on": True, "items": items} if isinstance(at, At) else {"on": False, "why": at})
    elif not isinstance(at, At):
        print(f"The Tray is off here: {at}.")
    elif not items:
        print("Nothing open on the Tray.")
    for item in [] if args.json else items:
        answer = f", answered {quoted(item['answer'])}" if item["answer"] else ""
        print(f"T{item['id']} {item['state']} {item['kind']} {quoted(item['title'])} "
              f"{item['scope']}{answer}")
    return 0
