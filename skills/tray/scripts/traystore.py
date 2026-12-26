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

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
LANE_SCRIPTS = os.path.join(REPO, "skills", "lanes", "scripts")
HOOKS = os.path.join(REPO, "hooks")

SCHEMA = 2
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
SHOWN = ("open", "strip", "empty")  # what the pane shows: all of it, a count, or nothing to show
STOPPED = ("no", "esc", "error")
CLAUDES = ("add", "edit", "withdraw", "list", "show")
TITLE_MAX = 120
BODY_MAX = 20_000  # characters of an item's details, as JSON
BODY_KEYS = ("text", "copy", "file", "options")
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
        "question": "Hayden asks",
        "value": "Hayden gave the value"}
# Strongest first. soon enters a running turn but starts none; quiet waits for his next message.
HOWS = ("wake", "soon", "quiet")

TABLES = (
    """create table item(id integer primary key, scope text not null, parent int, kind text not null,
         title text not null, body text not null, state text not null default 'open', answer text,
         author text not null, words int not null default 1, rev int not null default 1,
         reason text, opened int not null default 0)""",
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
    "create table draft(item integer primary key, text text not null)")
# From the schema before, by its number.
UPGRADES = {1: (
    "alter table item add column opened int not null default 0",  # the words he last opened
    "alter table reader add column stopped text not null default 'no'",
    *TABLES[-2:])}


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
    while version(d) < SCHEMA:
        with transaction(d):
            was = version(d)  # again: a different process may have made or upgraded it meanwhile
            if was < SCHEMA:
                for statement in UPGRADES[was] if was else TABLES:
                    d.execute(statement)
                d.execute(f"PRAGMA user_version={was + 1 if was else SCHEMA}")
    return d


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


def news_since(d: sqlite3.Connection, item: int, seq: int) -> list[sqlite3.Row]:
    """What a lane has to hear about an item: everything he did after event seq, and a closing
    lane's hand-over."""
    return d.execute("select * from event where item=? and seq>? "
                     "and (actor='Hayden' or what='handed over') order by seq",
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
    return (f"- T{row['id']} ({rev}, {lane_name(row['scope'])}) "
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


def how_to_tell(d: sqlite3.Connection, row: sqlite3.Row, need: int, news: list[sqlite3.Row],
    unheard: bool,
) -> str:
    """wake, soon or quiet. unheard: no session was ever told any of the news."""
    acts = {e["what"] for e in (without_slips(news) if unheard else news)}
    if acts & {"answer", "value", "problem", "question", "untick"}:
        return "wake"
    if row["state"] == "answered" and "handed over" in acts or need and "remove" in acts:
        return "wake"
    guide = d.execute("select id from item where id=? and kind='guide'",
                      (row["parent"],)).fetchone()
    if row["state"] == "ticked" and acts & {"tick", "handed over"}:
        if need or guide and guide_finished(d, guide["id"]):
            return "wake"
    if acts & {"note", "remove", "handed over"} or "tick" in acts and not guide:
        return "soon"
    return "quiet"


def item_of(mark: str) -> int:
    return int(mark.split("/")[0])


def waits_for(d: sqlite3.Connection, scope: str, skip: list[str] | tuple = ()) -> list[Waiting]:
    """What waits for a lane, one entry per item. skip: marks on their way in, whose items wait
    until those land or are dropped, so that nothing arrives out of order."""
    out, busy = [], {item_of(mark) for mark in skip}
    for f in d.execute("select * from follow where scope=? and told < "
                       "(select max(seq) from event where item=follow.item) order by item",
                       (scope,)).fetchall():
        news = news_since(d, f["item"], f["told"])
        if not news or f["item"] in busy:
            continue
        row = d.execute("select * from item where id=?", (f["item"],)).fetchone()
        how = how_to_tell(d, row, f["need"], news, news[0]["seq"] > f["heard"])
        out.append(Waiting(row, f["told"], how, news))
    return out


def strongest(waiting: list[Waiting]) -> str:
    return min((w.how for w in waiting), key=HOWS.index)


def bundle(waiting: list[Waiting]) -> dict | None:
    """What waits, as one message: the lines in the order he did them, also across items. The oldest
    first when it is too long for one, and the rest waits on, as urgent as before."""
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
    return {"seqs": [w.mark for w in parts], "how": strongest(waiting),
            "text": "\n".join(text for _, text in sorted(lines))}


def take(d: sqlite3.Connection, scope: str, session: str, is_bell: bool = False) -> bool:
    """Whether session reads for the lane, taking the place if it is free. One at a time: with
    two, each would hear half. A new one is told again what the last one heard and didn't end its
    turn on, and any item still ticked or answered. Only the bell renews a place that was given up
    or has lapsed, so a call that ends after its session left can't hold up the next one."""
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
                  "where item=follow.item and what in ('tick','answer','handed over'))-1) "
                  "where scope=? and item in "
                  "(select id from item where scope=? and state in ('ticked','answered'))",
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
        handled = d.execute("select coalesce(max(seq),0) from event where item=? "
                            "and actor<>'Hayden'", (row["id"],)).fetchone()[0]
        if row["state"] in ("open", "closed"):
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


def is_details(value) -> bool:
    """Text, or a list of texts, under each of the known names."""
    return isinstance(value, dict) and all(
        key in BODY_KEYS and (isinstance(part, str) or isinstance(part, list)
                              and all(isinstance(line, str) for line in part))
        for key, part in value.items())


def details(value, name: str) -> dict:
    """An item's details. He pastes them into a shell, so nothing in them may be invisible."""
    if not is_details(value):
        raise Refused(f"{name} must be an object with text or lists of text under "
                      f"{', '.join(BODY_KEYS)}")
    for c in "".join(line for part in value.values() for line in part):
        if not c.isprintable() and c not in "\n\t":
            raise Refused(f"{name}: no control or hidden characters, and it has U+{ord(c):04X}")
    if "file" in value:
        path_text(value["file"], f"{name}.file")
    if len(json.dumps(value, ensure_ascii=False)) > BODY_MAX:
        raise Refused(f"{name}: {BODY_MAX} characters at most, as JSON")
    return value


def marks(value, name: str) -> list[str]:
    if not (isinstance(value, list) and all(
            isinstance(mark, str) and re.fullmatch(r"[0-9]{1,18}(/[0-9]{1,18}){2}", mark)
            for mark in value)):
        raise Refused(f"{name} must be a list of marks, as `turn` gave them")
    return value


FIELDS = {"action": string, "id": item_id, "rev": whole_number, "kind": one_of(KINDS),
          "title": one_line, "body": details, "parent": item_id, "waits": yes_or_no,
          "reason": one_of(REASONS), "skip": marks, "seqs": marks, "list": yes_or_no,
          "lead": yes_or_no, "text": string, "stopped": one_of(STOPPED)}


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
                     "and data is not null and (?=0 or what<>'answer') and words>=? order by seq",
                     (item, words, words))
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
    rows = d.execute("select id, item.scope, kind, title, state, rev, answer, words, need as waits "
                     "from item join follow on item=id and follow.scope=item.scope "
                     "where state<>'closed' and (item.scope=? or ? and item.scope like ?) "
                     "order by item.scope<>?, item.scope, id",
                     (at.scope, whole_repo, f"{at.key}/%", at.scope)).fetchall()
    return [{**dict(row), "scope": lane_name(row["scope"]), "waits": bool(row["waits"]),
             "answer": row["answer"] and in_short([row["answer"]])[0],
             "he_said": in_short(his_words(d, row["id"], row["words"]))}
            for row in rows]


def show(d: sqlite3.Connection, at: At, request: dict) -> dict:
    row = item_row(d, at.key, needed(request, "id"))
    if row["scope"] != at.scope and not at.is_lead:
        raise Refused("that item belongs to a different lane")
    return {**dict(row), "scope": lane_name(row["scope"]), "author": lane_name(row["author"]),
            "body": json.loads(row["body"]), "he_said": his_words(d, row["id"], 0)}


def check_parent(d: sqlite3.Connection, at: At, parent: int) -> None:
    row = item_row(d, at.key, parent)
    if row["scope"] != at.scope:
        raise Refused("the parent item belongs to a different lane")
    if (row["kind"], row["state"]) != ("guide", "open"):
        raise Refused(f"the parent must be an open guide, and T{parent} is a {row['kind']}, "
                      f"{row['state']}")


def add(d: sqlite3.Connection, at: At, request: dict) -> dict:
    kind, name, parent = needed(request, "kind"), needed(request, "title"), request.get("parent")
    if parent is not None:
        check_parent(d, at, parent)
    item = d.execute("insert into item(scope,parent,kind,title,body,author) values(?,?,?,?,?,?)",
                     (at.scope, parent, kind, name, json.dumps(request.get("body", {})),
                      at.scope)).lastrowid
    seq = add_event(d, item_row(d, at.key, item), at.scope, "added")
    d.execute("insert into follow(item,scope,need,told,heard,done) values(?,?,?,?,?,?)",
              (item, at.scope, request.get("waits", False), seq, seq, seq))
    return {"id": item, "rev": 1}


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
    d.execute("update item set state='closed', reason=?, words=words+1, rev=rev+1 where id=?",
              (reason, row["id"]))
    add_event(d, row, at.scope, "closed", reason)
    acted_on(d, row)
    return {"id": row["id"], "closed": reason}


def edit(d: sqlite3.Connection, at: At, request: dict) -> dict:
    """New words open the item again, since his tick was about the old ones. Without any, his tick
    or answer stands."""
    row = own_item(d, at, request)
    if "waits" in request:
        d.execute("update follow set need=? where item=? and scope=?",
                  (request["waits"], row["id"], at.scope))
    old = row["title"], json.loads(row["body"])
    name, body = new = request.get("title", old[0]), request.get("body", old[1])
    if new == old:
        return {"id": row["id"], "rev": row["rev"]}
    d.execute("update item set title=?, body=?, words=words+1, rev=rev+1, state='open', "
              "answer=null, reason=null where id=?", (name, json.dumps(body), row["id"]))
    add_event(d, row, at.scope, "edited")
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
    pending = bundle(waits_for(d, at.scope, skip))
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
    """The session's turn broke off, or a new one started: the pane shows which."""
    if not take(d, at.scope, session):
        return {"reader": False}
    d.execute("update reader set stopped=? where scope=?", (needed(request, "stopped"), at.scope))
    return {"ok": 1}


# A question to him, which the reply asks by listing it: what the session should do or he wants, or one
# that opens the entry. "Open the page and tell me: does it load?" is a step.
QUESTION = re.compile(
    r"\b(?:shall|should|can|may) (?:I|we)\b[^?]*\?|\b(?:do|would|did) you (?:want|like|prefer|mean)\b[^?]*\?"
    r"|^[\W_]*(?:(?:answer|here|in this|this window|no rush|not urgent)\b[^.?:]{0,40}:[\W_]*)?"
    r"(?:which|what|where|when|who|how|do|does|did|is|are|was|has|have|will|would|could)\b[^.?]*\?",
    re.IGNORECASE)
# "Try it and tell me if it works. If it does, do you want more?": a step comes first.
STEP_FIRST = re.compile(r"\b(?:tell me|paste)\b[^?]*\.\s[^?]*\?", re.IGNORECASE)
# "neither holds me up", "no rush": the session names the item and doesn't stop for it.
HOLDS_NOTHING_UP = re.compile(
    r"\b(?:neither|none|nothing|not|don't|doesn't|won't)\b[^.;:,]{0,30}\b(?:hold|block|stop|wait)(?:s|ing)?\b"
    r"|\b(?:no (?:rush|hurry)|not urgent)\b", re.IGNORECASE)


def waiting_entries(reply: str) -> list[str]:
    """The entries of a reply's last Waiting on you list that belong on the Tray: not `nothing`,
    no request for an approval, which stays in the chat, and no question, which the reply asks.
    hooks/stop_check.py reads the list, so the two never disagree on what one is.
    limit: it goes by wording, most of it seen in real replies, and lets through what could be either:
    a value asked for as a question is one. An approval worded otherwise goes back to Claude once,
    with a text that says approvals stay in the chat (words.ts, objections)."""
    if HOOKS not in sys.path:
        sys.path.insert(0, HOOKS)
    import stop_check
    act = r"(?:push|merge|deploy|release|publish|delete|drop|remove|spend|buy)"
    drop = re.compile(r"^[\W_]*(?:nothing|none|n/a|neither of (?:these|those|them))\b"
                      r"|\b(?:approv\w*|go-?ahead|your (?:yes|ok|okay|permission|go))\b"
                      r"|\bmay I\b|\bif I may\b|\b(?:(?:can|shall|should) I|want me to) " + act +
                      r"|\bsay[\W_]+(?:yes|go)\b(?! to (?:its|any|each|every)\b)"
                      r"|\byes or no\b(?:[^.:?]*\bto\b|[\W_]*" + act + r"\b)"
                      r"|\bok(?:ay)?[ *_`\"']+(?:if I|and I|to (?!you|me|us|him|her|them))\b"
                      r"|^[\W_]*(?:push|merge|deploy|delete)\b", re.IGNORECASE)
    # One that opens or closes with an id is that item in words, whatever it asks: "T7: approve the
    # app", "Approve the app (T7)".
    return [entry for entry in stop_check.hayden_waits(reply)
            if re.search(r"^[\W_]*T[0-9]+\b|\(T[0-9]+\)[\W_]*$", entry)
            or re.search(r"[^\W_]", entry) and not drop.search(entry)
            and (STEP_FIRST.search(entry) or not QUESTION.search(entry))]


def other_lanes(at: At) -> list[str]:
    """What the sessions beside this one are called: the repo's lanes and the lead."""
    try:
        lib = lanelib()
        names = [lane["id"] for lane in lib.Repo(os.path.dirname(at.common), at.common).lanes()]
    except Exception:  # whatever is wrong with the records, a tab's number still tells one
        names = []
    return [name for name in ("lead", *names) if name != lane_name(at.scope)]


def is_elsewhere(entry: str, lanes: list[str]) -> bool:
    """Whether an entry only points at what a different lane or tab asks him: it opens with that lane or
    with `Tab 9 (name)`, or says that it is in one of those. He sees it there, so this session
    neither files nor repeats it. One that wants him to act or answer in this window is its own.
    limit: by wording. `Tab 1 or 2: run it` names no lane, so it counts as a step of this session's."""
    if re.search(r"\b(?:this window|here|tell me)\b", entry, re.IGNORECASE):
        return False
    name = "|".join(map(re.escape, lanes))
    tab = r"tabs? [0-9]+[\W_]*\([\W_]*[a-z]"
    label = r"[\w.-]+[\W_]*\((?:tab [0-9]+|its own window)\b"
    return bool(re.search(
        rf"^[\W_]*(?:(?:in )?(?:the )?(?:lane )?[`*]*(?:{name})(?:'s?\b|[\W_]*[:(])|{tab}|{label})"
        rf"|\b(?:in|at) (?:{tab}|(?:the )?(?:lane )?[`*]*(?:{name})[`*]*(?:'s)? (?:window|tab)\b)",
        entry, re.IGNORECASE))


def judge(d: sqlite3.Connection, at: At, session: str, entries: list[str]) -> dict:
    """What is wrong with a reply's list. unfiled: entries with no item, and none of a different lane's
    asks. stale: items he has ticked or answered already, with nothing on its way that would wake the
    session. foreign: ones that are no open item of this lane, so it would wait there for nothing; the
    lead may name its lanes'. One he has just taken off the Tray is neither if that is on its way to
    wake it. An item it stops for is marked so here, or a tick wouldn't wake it.
    deaf is always empty: a session from before this marked them itself, and still reads the key."""
    out = {"reader": True, "unfiled": [], "deaf": [], "stale": [], "foreign": []}
    if not entries:  # reader says nothing here: the store wasn't asked
        return out
    if not take(d, at.scope, session):
        return {**out, "reader": False}
    named = {entry: [int(n) for n in re.findall(r"\bT([0-9]{1,18})\b", entry)] for entry in entries}
    if unfiled := [entry for entry in entries if not re.search(r"\bT[0-9]+\b", entry)]:
        lanes = other_lanes(at)
        out["unfiled"] = [entry for entry in unfiled if not is_elsewhere(entry, lanes)]
    d.executemany("update follow set need=1 where item=? and scope=?",
                  [(number, at.scope) for entry, numbers in named.items() for number in numbers
                   if not HOLDS_NOTHING_UP.search(entry)])
    # A closed one of a lane's is no more use to the lead than to the lane.
    known = {item["id"]: item for item in open_items(d, at, own=False)}
    waking = {w.item for w in waits_for(d, at.scope) if w.how == "wake"}
    for number in dict.fromkeys(n for numbers in named.values() for n in numbers):
        item = known.get(number)
        if number in waking or item and item["scope"] != lane_name(at.scope):
            continue
        if item is None:
            out["foreign"].append(number)
        elif item["state"] != "open":
            out["stale"].append(number)
    return out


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
        if action == "reply":
            return judge(d, at, session, waiting_entries(needed(request, "text")))
        if action == "list":
            return {"items": open_items(d, at, own=False)}
        if action == "show":
            return show(d, at, request)
        if action in ("add", "edit", "withdraw"):
            reads(d, at, session)
            return {"add": add, "edit": edit, "withdraw": withdraw}[action](d, at, request)
    raise Refused(f"action must be one of {', '.join(CLAUDES)}")


# ---- Hayden's side --------------------------------------------------------------------------
def hayden(d: sqlite3.Connection, scope_key: str, act: dict) -> dict:
    """Something he did to an item of the repo scope_key: {do, id, rev, text}. rev is the one he was
    shown, so he never acts on words he hasn't seen."""
    do = act["do"]
    with transaction(d):
        row = item_row(d, scope_key, act["id"])
        if act["rev"] != row["rev"]:
            raise Refused("changed since it was drawn")
        if do not in SAID:
            raise Refused("no such act")
        if row["state"] == "closed" and do != "untick":
            raise Refused("closed")
        if do == "tick" and row["state"] != "open":
            raise Refused("already ticked or answered")  # a tick would wipe his answer
        if do == "untick" and row["state"] == "open":
            raise Refused("nothing to take back")
        state = {"tick": "ticked", "untick": "open", "answer": "answered",
                 "remove": "closed"}.get(do, row["state"])
        answer = {"answer": act.get("text"), "tick": None, "untick": None}.get(do, row["answer"])
        reason = NOT_FOR_THE_TRAY if do == "remove" else None
        d.execute("update item set state=?, answer=?, reason=?, rev=rev+1, opened=words where id=?",
                  (state, answer, reason, row["id"]))
        if do in ("answer", "note"):
            d.execute("delete from draft where item=?", (row["id"],))
        add_event(d, row, "Hayden", do, act.get("text"))
    return {"ok": 1}


def keep_draft(d: sqlite3.Connection, item: int, text: str) -> None:
    """What he has typed on an item so far. It is his alone: no session is told."""
    if text:
        d.execute("insert or replace into draft values(?,?)", (item, text))
    else:
        d.execute("delete from draft where item=?", (item,))


def opened(d: sqlite3.Connection, key: str, item: int, rev: int) -> None:
    """He opened the item, so it is no longer new to him. His sight alone: no event, no new rev."""
    d.execute("update item set opened=words where id=? and rev=? and scope like ?",
              (item, rev, f"{key}/%"))


def shown_items(d: sqlite3.Connection, where: str, *args) -> list[dict]:
    rows = d.execute("select id, item.scope, kind, title, body, state, answer, author, rev, reason, "
                     "opened<words as new, need as waits, coalesce(text,'') as draft, "
                     "(select max(seq) from event where event.item=id) as seq from item "
                     "join follow on follow.item=id and follow.scope=item.scope "
                     f"left join draft on draft.item=id where {where}", args)
    return [{**dict(row), "scope": row["scope"], "body": json.loads(row["body"]),
             "new": bool(row["new"]), "waits": bool(row["waits"])} for row in rows.fetchall()]


def board(d: sqlite3.Connection, at: At) -> dict:
    """All that a lane's pane draws, in one reading: its items, what closed lately, whether its
    session listens, and for the lead every lane that has an item. What closed on a lane is the lead's
    too when he did something on it, since he may have done it there. Words he never sent stay."""
    d.execute("begin")
    try:
        items = shown_items(d, "state<>'closed' and item.scope=? order by id", at.scope)
        whose = "item.scope=?"
        if at.is_lead:
            whose = (f"({whose} or item.scope like '{at.key}/%' and (text is not null or exists("
                     "select 1 from event where event.item=id and actor='Hayden')))")
        closed = shown_items(d, f"state='closed' and {whose} and (text is not null or (select max(t) "
                             "from event where event.item=id)>?) order by text is null, seq desc limit ?", at.scope, time.time() - RECENT, CLOSED_SHOWN)
        lanes = {}
        if at.is_lead:
            for item in shown_items(d, "state<>'closed' and item.scope like ? and item.scope<>? "
                                    "order by item.scope, id", f"{at.key}/%", at.scope):
                lanes.setdefault(lane_name(item["scope"]), []).append(item)
        reader = d.execute("select * from reader where scope=?", (at.scope,)).fetchone()
    finally:
        d.execute("commit")
    ago = now() - reader["beat"] if reader else LEASE + 1
    return {"lane": lane_name(at.scope), "items": items, "closed": closed,
            "lanes": [{"lane": lane, "items": its} for lane, its in lanes.items()],
            "attended": 0 <= ago <= LEASE, "stopped": reader["stopped"] if reader else "no"}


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
        for row in moved:
            answer = f", answered {row['answer']}" if row["answer"] else ""
            add_event(d, row, lane, "handed over", row["state"] + answer)
        d.execute("update item set scope=? where scope=?", (lead, lane))
        d.execute("update follow set scope=?, told=min(told,done) where scope=?", (lead, lane))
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
        entries = checked(request)
        if entries.get("action") == "reply" and not waiting_entries(needed(entries, "text")):
            return judge(None, at, session, [])  # most replies: no list, so no store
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
            version(d)
        except sqlite3.OperationalError:
            d.close()
            if mode == "immutable=1":
                raise
            continue
        if mode == "immutable=1" and os.path.exists(wal := path + "-wal") and os.path.getsize(wal):
            print("tray: read without the store's -wal file, so the newest changes may be missing",
                  file=sys.stderr)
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
