# The Tray

A session often ends a reply with something only Hayden can do: run a migration, check a page, pick
a value. The reply scrolls away, and the request with it. The Tray keeps those requests as items
that outlive the reply, the session and a restart, and tells the session when he has dealt with one.

This is the first part: the store, the `tray` tool, and delivery. **It is off in every repo until
`lane init --tray` turns it on.** The pane that shows the items and lets him tick them comes next. Until
then leave it off: only `tray` would show the items, and nothing could tick them.

A tick, an answer or a note is information. None of it approves a push, merge, deploy, delete or
spend: those are asked for in the chat, as before, and every message that brings a session his
ticks says so.

## The parts

| Part | What it does |
|---|---|
| `skills/tray/scripts/traystore.py` | The store and all its rules. One SQLite file, `~/.local/state/dotclaude/tray/tray.db`, for every repo on the machine |
| `skills/tray/scripts/tray-store` | The one program that writes the store for a session. The plugin runs it: `who` (is the Tray on here, and which lane is this), `op` (one request) and `follow` (the bell) |
| `skills/tray/scripts/tray` | Lists the open items, read-only: this lane's, or in the main checkout the whole repo's. `--json` for scripts. Works in the Bash sandbox |
| `skills/tray/hooks/` | The plugin (a Claude Code mod). It gives the session the `tray` tool, brings it what Hayden did, and checks the "Waiting on you" list of each reply |

## Items

An item has a kind (`step`, `waiting` or `note`; the store also takes `guide` and `question`, which the
tool offers once the pane can show them), a title of one line, optional details with text to paste,
and a flag `waits`: the session has stopped for it. It belongs to one lane, or to the lead (the
main checkout). Only that lane can change it, and only that lane hears what he did with it. The lead
can read every item of its repo. Nothing crosses repos.

Hayden can tick an item, take the tick back, answer it, or write a note on it. Each of these names the
version of the item he was shown (`rev`), so he never acts on words that changed after he saw them. A
session that changes the words opens the item again, because his tick was about the old ones.

## Delivery

The rule: **a session may be told something twice, but nothing he did is ever left out.**

- Every act is an event, kept in order. Per item the store holds two numbers: the last event its
  lane was told, and the last one a session had heard when it ended a turn with an answer. What waits
  is everything after the first.
- The plugin sends what waits into the session with a mark at the end, such as `(tray k3x9ab.4)`. It
  confirms the events only when it finds that mark in a request to the model. A text that was queued,
  taken back or dropped was never confirmed, so it waits again.
- A session that ends before it finished its turn leaves the second number behind, and the lane's next
  session is told those events again.
- After an Esc, an API error, `/clear` or a rewind, the plugin looks whether the texts are still in the
  conversation before it counts anything as finished. Claude Code takes a prompt back out of the
  conversation when he presses Esc before the reply starts, and what went along with it waits again.
  After an Esc nothing comes by itself until the next turn or prompt.
- One session per lane reads at a time. It renews its place every 5 seconds, and another session can
  take over 15 seconds after the last renewal, or at once when it exits.

How soon it arrives depends on the act:

| It arrives | When |
|---|---|
| At once, starting a turn if the session is idle | An answer, a tick on an item with `waits`, a tick taken back after the lane heard of it |
| At the next tool call of a running turn, or with the next prompt | A note, a tick on any other item |
| With the next prompt | A tick taken back before the lane heard of it, a tick on one of several steps of a guide |

The bell is the `follow` process the plugin keeps open: it prints a line when something new waits. It
carries no news itself, so if it dies he waits longer and nothing is lost. The plugin starts it again.

When a lane is parked, or has had no session for 10 minutes, the lead is shown what he did there that
nobody finished. After a restart of the machine the 10 minutes start again. The lead can read those
items and message the lane, but can't change them.

## The end of a reply

When a reply ends with a "Waiting on you" list, the plugin compares the list with the Tray and may send
the reply back, at most once per reason in a turn: an entry is on no item, an item it waits for
isn't marked `waits`, an item is already ticked or answered, or an item belongs to a different lane. A
request for an approval belongs in the chat and is never sent back. `hooks/stop_check.py` reads the
list, so this check and the stop check agree on what a list is.

## On and off

`lane init --tray` turns the Tray on for the lead and every lane of the repo, and `--no-tray` turns it
off. `--tray` asks for permission first. The switch is the key `tray` in the repo's lanes config, in the
state dir, which sandboxed Bash can't write.

- **Off:** the plugin runs one check as a session starts, and then adds no tool, hook, text or process.
- **On** takes effect when a session starts. **Off** takes effect at once: the store reads the switch on
  every call, and the bell stops within a second. A session that is running may still list the tool, and
  a call to it is refused.
- Headless and background sessions have nobody watching, so they get no Tray and skip the check.
- When the store fails, the tool says the Tray isn't working and the session lists what waits in its
  reply, as it would without the Tray. A store that hangs or stays locked holds a session up for 3
  seconds at most, and then no call is made for 30.

## When a lane closes

`lane done` and `lane handover` give the lane's items to the lead, with whatever he did there that no
session finished. This happens after the lane's sessions ended and every other check passed, just before its
worktree is removed, so a lane whose close is refused keeps its items. If the store fails while the
Tray is on, the close is refused and can be rerun; `lane done --abandon` closes anyway. With the Tray
off, a failure only warns. What a failure leaves behind goes to the lead when a lane of the same id is
made. With no store file, nothing happens.

`lane park` changes nothing here: the store reads the flag that `lane park` already writes.

## What runs outside the sandbox

The plugin, `tray-store`, `traystore.py`, and the `lanelib.py` and `stop_check.py` they import run outside
the Bash sandbox, as the hooks do. Sandboxed Bash can write neither those files, nor the store, nor the
switch: the skills link and the state dir are under Edit deny rules and the sandbox's `denyWrite`
(`tests/delegation/test_settings.py`, `test_the_tray_needs_no_deny_rule_of_its_own`). An install from a
lane is protected by the install hold (`docs/lanes.md`, S3).

`tray-store` has no command that ticks or answers. The function that does is `hayden()` in
`traystore.py`, for the pane. Titles, answers and notes reach a session as quoted text on one line, with
characters that don't print written as escapes, so text inside an item can't pass for a line of the
Tray's own.

## Tests

| Command | What it covers |
|---|---|
| `python3 -m unittest discover -s tests/tray -t tests/tray` | The store and its commands; the delivery rules in random orders, checked against separate books (`orders.py`); and deliberate breakages of the store that the checker must catch |
| `python3 tests/tray/orders.py SECONDS [FIRST_SEED]` | The random-order check for longer |
| `claude plugin test skills/tray` | The plugin alone, with a stand-in for `tray-store` |
| `python3 tests/tray/live.py [CASE ...]` | The plugin in real Claude Code sessions with scripted replies, so no usage. Needs tmux and the sandbox off |
