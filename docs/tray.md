# The Tray

A session often ends a reply with something only Hayden can do: run a migration, check a page, pick
a value. The reply scrolls away, and the request with it. The Tray keeps those requests as items
that outlive the reply, the session and a restart, and tells the session when he has dealt with one.

**It is off in every repo until `lane init --tray` turns it on.**

A tick, an answer or a note is information. None of it approves a push, merge, deploy, delete or
spend: those are asked for in the chat, as before, and every message that brings a session his
ticks says so.

## The parts

| Part | What it does |
|---|---|
| `skills/tray/scripts/traystore.py` | The store and all its rules. One SQLite file, `~/.local/state/dotclaude/tray/tray.db`, for every repo on the machine |
| `skills/tray/scripts/tray-store` | The one program that writes the store for a session. The plugin runs it: `who` (is the Tray on here, and which lane is this), `op` (one request) and `follow` (the bell) |
| `skills/tray/scripts/tray` | Lists the open items, read-only: this lane's, or in the main checkout the whole repo's. `--json` for scripts. Works in the Bash sandbox |
| `skills/tray/scripts/tray-pane` | The pane and the big window. `open` puts the pane beside Claude in tmux, `draw` runs in it, and `window` runs in the popup. `traypane.py` and `traypopup.py` are their lives, and `traylife.py` is what both share. `trayview.py` is what the pane looks like and what a key or click means, `traywindow.py` the same for the window, `trayguide.py` a guide in either, `trayback.py` the dimmed tab behind the window, `traydraw.py` the rows and colours, `trayterm.py` the terminal, `trayfile.py` the files it may show |
| `skills/tray/scripts/traysteps.py` | The rules of a guide's steps, for the store and the drawings: which one is next, which are paused, and what a command reads with his values in it |
| `skills/tray/hooks/` | The plugin (a Claude Code mod). It gives the session the `tray` tool, brings it what Hayden did, and opens the pane. `hooks.json` also names two command hooks |
| `skills/tray/scripts/tray-hook` | Those command hooks. `trayhooks.py` checks the "Waiting on you" list as a reply ends, and gives the session its open items again after a compaction |
| `skills/tray/scripts/traydialogs.py` | Which lanes have stopped on a dialog, for the lead's pane |

## Items

An item has a kind (`step`, `waiting`, `note` or `guide`; the store also takes `question`, which the
tool offers once the pane can show it), a title of one line, optional details (text, text to paste,
the absolute path of a file), and a flag `waits`: the session has stopped for it. It belongs to one lane, or to the lead (the
main checkout). Only that lane can change it, and only that lane hears what he did with it. The lead
can read every item of its repo. Nothing crosses repos.

Hayden can tick an item, take the tick back, answer it, write a note on it, or take it off the Tray
because it doesn't belong there. The last closes the item with that reason, and the session hears it.
A tick can be taken back after the item was closed too, which opens it again. Each of these names the
version of the item he was shown (`rev`), so he never acts on words that changed after he saw them. A
session that changes the words opens the item again, because his tick was about the old ones.

## Guides

A guide is for four or more things he does in order, such as setting up a service across its website and a
terminal. He sees one step at a time. Each step is an item with an id and a `rev` of its own, so an edit of
step 4 leaves his ticks on the others. A guide has 60 steps at most.

**What a step can hold,** besides its text, a file, and one or more commands to paste:

| Field | What it is |
|---|---|
| `parts` | Things to set or check, which he ticks one by one. An edit keeps the ticks on the parts whose text it left alone |
| `stop` | When not to go on |
| `see` | What it looks like when it worked |
| `ask`, `fills` | The value he pastes there, and the placeholder it replaces in the guide's commands, such as `<domain>` |
| `needs` | The steps it builds on |

The guide itself can say what the session does after the last step (`then`).

**What he can do on a step:** tick it or paste its value, say that it didn't work, say that it looks
wrong, and ask about it. He can take a tick, a value or "looks wrong" back. A value he took back goes
back into his field, to change and send again. What he begins to write as a question, as "didn't work",
as "looks wrong" and as the value are four texts, each kept until he sends or clears it. No edit
turns one into another: when a step asks for no value any more, the one he had begun stays on it as "not
sent", to copy or clear.

**What a step looks like,** the same in the pane and the window, from the top:

- Whose turn it is: "Your turn", the lane's while it checks a step he called wrong, or the step that this one
  waits on, each with a sentence where there is more to say, such as "lane-a answered".
- Its number and title, and how long ago a session last wrote it once that is more than a day.
- His last words on it and the answer, with "2 earlier" to unfold the rest.
- When to stop, what to do, how to check that it worked, and the value it asks for, each with its name in a
  column at the left, or above it where a guide has fewer than 30 columns. A changed command shows twice, as "Was"
  and "Now".
- One button, "done", and beside it what to press when it isn't right: "didn't work", "looks wrong" and "ask".

While a step is paused, what to do on it is folded behind "show the step". A text he hasn't sent never folds with it.
One that he left on a different step shows as "not sent", on that step's row in the list or as a line of its own where
the list isn't there. In a low window the title comes first, so that it is on the screen with the buttons.

**"Looks wrong" pauses the step,** and every step that needs it, at any depth. A withdrawn step no
longer counts there. The store refuses a tick or value on a paused step. The pause ends when the session
answers under the step (`reply`), edits it, or when he takes it back. "Didn't work" and a question pause
nothing.

**A session** can add a step in the middle (`parent` with `after`), edit one, or answer under it. After
an edit he sees the old commands above the new ones until he does something on the step. The details of
an edit replace the old ones whole, and a value he had given goes back into his field if the step still
asks for one. It brings a finished step back with `again` and the reason, and the steps that need it
wait until he has done it once more. When it has dealt with everything, it withdraws the guide. That
closes the steps too, and an undo opens them as they were.

The store refuses to withdraw:

- a finished step, which stays on its guide
- a step whose placeholder a command of a different step holds
- a guide while something he did on it is still on its way to the session, other than a tick with more steps
  to go

A guide whose steps are all done, or whose open steps are all paused, isn't counted as waiting on him.

**His value goes into a command only when it is plain:** letters, digits and `._:/@+=-`, 200 characters at
most, starting with a letter or digit. He runs that command in a shell, so any other value goes to the
session alone, and he is told to ask for the command. A command whose placeholder isn't filled can't be
copied, since a shell would take `<domain>` for a file. A name that no step fills is no placeholder to the
store, since `<div>` in something to paste looks the same: it copies as it stands, and the session that wrote
it is told so.

A value that looks like a key or token is refused and not kept, not even as a draft. That goes for an answer
on a `waiting` item outside a guide too. When he pastes one, what he had typed before it stays. When he types one by
hand, the whole text goes, since its beginning is a part of the key. The check knows the marks that common services
put in their keys, so it misses a password, or a key with no such mark.

## When a session files one

Two texts tell it: the rule in `CLAUDE.md` (Voice), which every session loads and which applies where the
`tray` tool exists, and the tool's own description, which is in each request. By both, a step only Hayden
can do, and what he will need again, go on the Tray before the reply is written, while progress, results,
explanations and requests for an approval stay in the chat. A session files only what is for itself or
outside any lane. What another lane asks of him stays on that lane's Tray, which the lead's shows, so nobody
files or lists it a second time. The rule adds that a question goes in the question dialog, and how a reply
ends.

A session that stops for an item marks it `waits` and ends its reply with `Waiting on you: T7`, ids only.
An approval it needs too is an entry of its own on that same list, since only a reply's last list is read.
While he can't see the Tray, the plugin asks for what each item says beside its id.
The stop check and the tab's "needs you" mark read that line as they read a list.

`lane asks` lists what waits on him in every lane, items on the Tray included (`docs/lanes.md`, "Idle
lanes"). A lane's record keeps no copy of an item.

## The pane

The plugin opens the pane beside Claude when a session starts in tmux, and again when it dies, after 0
s, 5 s, 30 s and then every 5 minutes. It belongs to that one Claude pane: it copies its title, star and
folder, so the tab bar, Star, Shelve and Alt+V work the same with the focus on either. It closes when
Claude's pane closes or moves to a different window, when a newer Tray takes over the lane, when the
Tray is switched off, and when no session has read for the lane for 30 seconds. A `/pass` is shorter.

**What it shows,** from the top:

- A line under the title when the session has stopped. After an Esc nothing here reaches the session until
  he sends it a message. After an API error, an item it waits for still wakes it.
- **For you:** the steps and questions that are open, those a session waits for first. One he hasn't
  opened says "new". What he ticked or answered folds into one row until the session closes it, with an arrow that
  takes back the latest. A guide is one row with how far he is, and opens to the step he is at. A click on
  "step 6 of 12" there shows them all, with an arrow on each finished one that takes it back, and what the session
  does after the last. Another click folds them again.
- **Keep at hand:** notes, with nothing to tick.
- **Lanes,** on the lead's Tray only: each lane that needs him, with its first item and a count. A lane that
  has stopped on a question, a plan or a permission prompt says which, with the number of its tab, and counts
  too. It shows once the dialog has been open for 5 seconds and goes within 2 of his answer. He answers it in
  that tab, never here, and none of its text is shown. It doesn't open a strip, only raises its count.
- What was closed in the last 3 days, 10 at most, each with its reason and an arrow. The lead's Tray also has
  the closed items of its lanes that he did something on.

**Its size.** 52 columns, or 60 or 44 with `w`. With nothing on it, and where the Tray and the pane
directly to its left have fewer than 100 columns together, it is a strip of 3 columns with the count. `m`
opens and shrinks it, and so does the mouse: a click on the strip opens it, and a click anywhere on its left
edge (the first 2 columns, with a `›` halfway down) shrinks it. In those two cases it stays open until their columns cross
100 or the last item goes. Its columns come from that pane, which is Claude's unless he split it, and go
back there. A pane to the right of the Tray, or beyond Claude, keeps its own. When the
Tray closes, tmux decides who gets its columns: up to 3.7 the pane to its left, from 3.8 the one to its
right when there is one.

**Keys.** Most have a click too:

| Key | What it does |
|---|---|
| Up, Down, Tab | The next row, the next box |
| Enter, Right, Left | Open and close |
| Space | Tick |
| `a` | Write: an answer on an item that asks for one, a note on any other. Enter sends, Esc keeps it |
| `c` | Copy |
| `x` | Take it off the Tray |
| `d`, `p`, `l`, `a` | On a step of a guide: done, didn't work, looks wrong (or it's fine after all), ask |
| `u` | Take back the last tick, answer or removal, then the one before, of what he did in this pane or window. Once he has gone to an item or a step since, that one, or else the last of its guide |
| `h`, `w`, `m` | Recently closed, width, size |
| Ctrl-F | The big window, also from Claude's pane |
| Esc | Stops writing, then gives up the selected row, then goes back to Claude |

Ctrl-C and Ctrl-D never close it, and Alt with a key does nothing. A click that finishes something gives
the focus back to Claude, and so does Enter on a text he began with a click. The letters that change an
item do nothing until a row is selected with the arrows, so words meant for Claude don't tick or remove
anything. For the same reason a letter counts for nothing within 0.4 seconds of a different one, unless
an arrow or Tab came between them (`w` and `m` may follow each other, and `a` a Space or `x`). After a
letter that is no key, or a paste, he is taken to be typing to Claude: the selected row is given up, no
letter counts at any pace, and the last row says so, until an arrow, Tab, Enter, Esc or a click, or
until he leaves the Tray. An arrow goes back to that row, and Esc to Claude. Nor does a letter count
within 0.4 seconds after a session's change brought a guide to a different step, or after what the letter was for went
away or lost its selection. A guide stays at the
step he has begun to write on. Only what is on the screen can be selected. A click counts for nothing
where the rows moved less than 0.4 seconds ago, and a click or key does on an item that came or changed
that recently. A key held down or pressed twice ticks, removes or takes back one item, not the next one
too, unless the keyboard starts repeating later than those 0.4 seconds. `a` on a row with no open item
says that there is nothing to write on, and what follows counts as words for Claude as well. The
selection moves on once the store has taken a tick or removal, so when that fails, a second try is for
the same item.

**What he types** is stored with each key, so it outlives the pane. When the item changes meanwhile, Enter
first shows him that, and sends only when pressed again after 0.4 seconds. The same goes for the Enter
that opened the field. When he goes on with the text in a different Tray, such as the lead's, the later
words count. When the item is closed meanwhile, his words stay under "recently closed", marked as not
sent, however long ago that was. What he goes on typing is added to them, until Enter, Esc or a click.

**Copying** goes through the terminal (OSC 52), so it reaches the computer he sits at. It needs tmux's
`set-clipboard on`, which `tmux/base.conf` sets, and the pane says so when it isn't. 12,000 bytes get
through at most, since mosh cuts a longer copy without a word. For a longer file the pane says so and, when
`host` is set (below), shows an `ssh <host> cat <path> | pbcopy` line for a terminal on that computer. That
line copies the file as it is at that moment.

**A file** is read only when it is a regular text file of at most 200,000 bytes inside the checkout of the
item's lane or the main one. A longer one there counts as too long to copy. Any other shows and copies as
a path. A file that changed since it was drawn, or less than 0.4 seconds ago, isn't copied until he has
seen the new text.

**When he can't see it,** the plugin tells the session to name items in the chat as well: the Tray is
minimized, was dragged too small or has too little room, Claude's pane is zoomed, there is no pane, or his
last message came from his phone.

## The big window

It shows the whole Tray, or one guide, in the middle of the tab. A guide has the list of its steps beside the
one he is at, where the window has 90 columns for both.
Ctrl-F opens the whole Tray, from Claude's pane or the Tray's, and so does the icon at the top left of the
Tray. "window" on a guide's row opens that guide (the same icon where the word has no room). In a tab with no Tray, and in a pane that is
neither, Ctrl-F reaches the program there as before (`tmux/claude.conf`). In Claude's pane it no longer
moves the cursor one character right, which the arrow does too.

It is a tmux popup as big as the tab, and draws the dimmed tab behind itself, so that a click beside it
can close it. It reads and writes the store as the pane does, so closing it loses nothing, a text he hasn't
sent included.

**Keys** are those of the pane, but `m` and `w` do nothing. On a guide the letters are for the step that shows, with
nothing to select first, and Space ticks a step only when it has no parts. In the whole Tray, `d`, `p`, `l`, `a` and
`c` are for the step that shows too while nothing is selected, as after a click, and `u` takes back what he did last.
The step is that of the one guide that is unfolded, or of several the one he last used. The last row lists them. There
the letters do nothing while something else is lit under the pointer, a different step in the list included, since
that looks selected. A letter that does something puts that light out until the pointer moves, and so does a row that
moves from under it. In a guide's own window they are for the step that shows wherever the pointer is, and `u` takes
back nothing outside the guide. After a letter that is no key, or a paste, letters are keys again once he has pressed
nothing for a second, and Enter and Backspace count as words until then. These differ too:

| Key | What it does |
|---|---|
| Up, Down | On a guide, the step before or after |
| Tab | On a guide, the next part, command or field of the step. Space ticks the part he is on |
| Page Up, Page Down | Scroll |
| Esc, Ctrl-C | Close what is on top: the guide first when he opened it from the whole Tray. While he types, both only stop that |
| Ctrl-F | Close all of it |

A click on "close" or beside the window closes what is on top, also while he types: the text is kept.
The window also closes when its Tray is gone or the switch goes off.

**The focus is on the Tray's pane while the window is open,** from the moment Ctrl-F is pressed. A key pressed too
early or too late then reaches the Tray, which ignores it, and not Claude, where three quick Ctrl-C quit
the session. Closing it gives the focus to Claude, except with Ctrl-C, which leaves it on the Tray and ends a
zoom.

**When the terminal grows,** the window opens again by itself at the same step and place in the text he
is writing, since a tmux popup can't get bigger than it was when it opened.

**With two terminals on one tmux session,** the window is on the one where he pressed Ctrl-F. The other shows
the Tray, which takes keys and clicks as ever, and Ctrl-F there moves the window over.

**When the store doesn't answer,** closing the window says that his last words aren't saved. Closing it again
loses them, but not within a second of when that came on the screen, so a double click or three quick Ctrl-C only
say it once more. In the pane, Ctrl-F then says the same and opens no window until they are saved.

## Settings of a device

They are in `~/.config/dotclaude/tray.toml`, which only he writes. Both are optional:

```toml
host = "pc"        # what ssh on his other computer calls this one
icons = "plain"    # for a terminal font without the Nerd Font icons
```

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
| At once, starting a turn if the session is idle | An answer, a tick on an item with `waits` or taking one off the Tray, either taken back after the lane heard of it. On a guide: a value, "didn't work", "looks wrong", a question, and the last tick |
| At the next tool call of a running turn, or with the next prompt | A note, a tick on any other item or taking one off the Tray. A tick or removal he took back again before the lane heard of it doesn't hurry the note |
| With the next prompt | A tick, or taking one off the Tray, taken back before the lane heard of it, a tick on a step while others of its guide are open, and "looks wrong" taken back before the lane heard of it |

Ticked parts bring no news of their own. The session reads them with the step (`show`). A new session of the
lane is told of a guide's finished steps again only once all of them are done.

The bell is the `follow` process the plugin keeps open: it prints a line when something new waits. It
carries no news itself, so if it dies he waits longer and nothing is lost. The plugin starts it again.

When a lane is parked, or has had no session for 10 minutes, the lead is shown what he did there that
nobody finished, items he took off the Tray included. After a restart of the machine the 10 minutes
start again. The lead can read those items and message the lane, but can't change them.

## The end of a reply

When a reply ends with a "Waiting on you" list, a Stop hook compares the list with the Tray, once a turn.
It goes by wording, so where it is unsure it lets the reply through:

| An entry of the list | What happens |
|---|---|
| Points at another lane or tab, or, in the lead's reply, names a lane's item | Nothing. It is never filed here |
| A question, or a request for an approval | Nothing. Those belong in the dialog and the chat |
| Names an open item that isn't marked `waits` | The hook marks it, with no second reply, unless the entry says that it holds nothing up |
| A step or a value that is on no item | The reply goes back, to drop the entry or else file it |
| Names an item that is ticked, answered or closed, or, in a lane, one of a different lane | The reply goes back, unless what he did is on its way to wake the session |
| Names a step he asked about or called wrong, or a guide on which he can do nothing now | The reply goes back: that waits on the session |

`hooks/stop_check.py` reads the list, so this check and the stop check agree on what a list is.

## After a compaction

A summary can drop the open items, and what the session heard of him but hadn't dealt with. A SessionStart
hook (`compact`) gives it both again, for `/compact` and for the automatic ones: what he acted on first, and
what he took off the Tray until a turn has ended on that. It keeps under 9,500 characters, since Claude Code
shows Claude only the start of a longer text, and names `list` for the rest, which has what he took off too.
When the store can't be read, it says so and asks for `list`.

This and the check of a reply are command hooks because a computer with a managed settings file makes Claude
Code skip a personal plugin's own handlers for `classic.*`, `session.compact` and a few more events. None of
the plugin's handlers is on that list (`OutOfReach` in `tests/tray/test_hooks.py`).

## On and off

`lane init --tray` turns the Tray on for the lead and every lane of the repo, and `--no-tray` turns it
off. `--tray` asks for permission first. The switch is the key `tray` in the repo's lanes config, in the
state dir, which sandboxed Bash can't write.

- **Off:** the plugin runs one check as a session starts, and then adds no tool, text or process. The two
  command hooks end at once where there is no store, for a reply with no such list, or in a repo with it off.
- **On** takes effect when a session starts. **Off** takes effect at once: the store reads the switch on
  every call, and the bell stops within a second. A session that is running may still list the tool, and
  a call to it is refused.
- Headless and background sessions have nobody watching, so they get no Tray and skip the check.
- **An install** loads the plugin again in every running session. The bell starts anew, the pane stays, and a
  call of the tool at that moment waits until the plugin is ready. A start that fails is tried once more.
- When the store fails, the tool says the Tray isn't working and the session lists what waits in its
  reply, as it would without the Tray. A store that hangs or stays locked holds a session up for 3
  seconds at most (6 as it starts), and then no call is made for 30.

## When a lane closes

`lane done` and `lane handover` give the lane's items to the lead, with whatever he did there that no
session finished. This happens after the lane's sessions ended and every other check passed, just before its
worktree is removed, so a lane whose close is refused keeps its items. If the store fails while the
Tray is on, the close is refused and can be rerun; `lane done --abandon` closes anyway. With the Tray
off, a failure only warns. What a failure leaves behind goes to the lead when a lane of the same id is
made. With no store file, nothing happens.

`lane park` changes nothing here: the store reads the flag that `lane park` already writes.

## What runs outside the sandbox

The plugin, `tray-store`, `tray-pane`, `tray-hook` and the modules beside them, and the `lanelib.py` and
`stop_check.py` they import run outside the Bash sandbox, as the hooks do. Sandboxed Bash can write neither those files, nor the store, nor the
switch: the skills link and the state dir are under Edit deny rules and the sandbox's `denyWrite`
(`tests/delegation/test_settings.py`, `test_the_tray_needs_no_deny_rule_of_its_own`). An install from a
lane adds the same rules for that lane's copies while it is live (`docs/lanes.md`, S3).

`tray-store` has no command that ticks or answers. The function that does is `hayden()` in
`traystore.py`, for the pane. A command that runs outside the sandbox could call it, or send keys to the
pane, and so forge a tick. That is one reason why a tick approves nothing.

The lead's pane also reads the session files of Claude Code (`~/.claude/sessions/`) for the lanes that wait.
Sandboxed Bash can't write those. A session says itself, in the store, that what it waits for is a plan.

The big window is the same program from the same folder, started by the pane. For the picture behind it, it
reads the text of the tab's panes from tmux, and draws only their characters and colours.

The pane and the window run nothing they find in an item or a file. They draw the text without the characters a
terminal acts on. An item names any path it likes, and sandboxed Bash can write a lane's record, so the pane checks
that a folder is a real worktree of the repo before it reads a file there.

Titles, answers and notes reach a session as quoted text on one line, with
characters that don't print written as escapes, so text inside an item can't pass for a line of the
Tray's own.

## Tests

On a Mac, run them with the sandbox off: in it, Apple's `/usr/bin/python3` prints a line about a cache it
can't write before Homebrew's Python takes over, and the tests that expect no such output fail.

| Command | What it covers |
|---|---|
| `python3 -m unittest discover -s tests/tray -t tests/tray` | The store and its commands; the check of a reply and the compaction hook (`test_hooks.py`); which lanes have stopped on a dialog (`test_dialogs.py`); what the pane and the window draw and what each key and click means; both in a tmux server of the test's own (`test_pane.py` and `test_window.py`, the tmux cases skipped inside the sandbox), with a guide of 12 steps from start to end at each width; the delivery rules in random orders, checked against separate books (`orders.py`); random keys, clicks and session edits on the pane and the window (`presses.py`, `test_presses.py`); and deliberate breakages of the store and of the keys that these checkers must catch |
| `python3 tests/tray/orders.py SECONDS [FIRST_SEED]` | The random-order check for longer |
| `python3 tests/tray/presses.py SECONDS [FIRST_SEED]` | The random keys for longer |
| `claude plugin test skills/tray` | The plugin alone, with a stand-in for `tray-store` |
| `python3 tests/tray/live.py [CASE ...]` | The plugin in real Claude Code sessions with scripted replies, so no usage. Needs tmux and the sandbox off |
