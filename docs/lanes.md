# Lanes: parallel sessions in worktrees

A lane is one git worktree on its own branch, beside the main checkout, with one series of
Claude sessions working in it. This doc holds the design and the reasons behind it.
`skills/lanes/SKILL.md` is the operating guide, and `skills/lanes/scripts/lane` is the CLI.

## Context

Hayden runs several Claude sessions on one repo (a private work repo, with hand-made sibling
worktrees as lanes). The incident that started this (2026-10-11), reconstructed from the
transcripts:

- Session A (one lane) wrote into the one shared, gitignored STATUS.md in the main checkout:
  "#110 ... another session is building it". That meant "a session Hayden will route it to".
- Session B was that intended owner. It read the line as being about someone else. It then
  matched the phrase to the wrong live session through ListAgents (session C, whose first prompt
  read "another session working on request #110") and deferred #110. A mirror flip ("another
  session's toolbar lane") happened earlier the same day.

So the root cause is not that a merged STATUS reached another lane. There are four causes:

1. Relative identity words were written into a file that many writers share.
2. An ownership claim was written by a session that was not the owner.
3. There is one shared "Next" block that every session overwrites.
4. Every session runs with cwd = the main checkout and reaches lanes by absolute path, so neither
   the harness nor the hooks know which lane a session belongs to.

Other recurring friction from the transcripts:

- Shared gates, ports and machine load collide.
- Version numbers race at rebase.
- Lane git commits need the sandbox off.
- Agent worktrees start from a stale base.
- Cleanup deletes the `work/` dirs other lanes depend on.

Research consensus: one worktree and one branch per lane, automated per-lane setup, merges
serialized through PRs, and status kept out of the merged tree. There is no standard for status.
The workable patterns are per-lane records keyed by branch or worktree, a record written by a
single writer, and records reconciled against `git worktree list` at read time.

Native `claude --worktree` puts lanes inside the repo. That conflicts with the work repo's "never
inside", and Codex sessions wouldn't get the convention.

**Hayden's calls** (2026-10-11):

- Records: CLI data in `<git-common-dir>/lanes/`; the lane's prose in its own `.lane/`, mirrored
  into the common dir (moved there after spike S2, below).
- A `lane` CLI creates sibling-dir worktrees.
- Enforcement is the skill and CLI plus two hooks.
- An optional **lead** session triages requests, proposes a lane split and, on approval, opens
  each lane as a real top-level session (`lane open`).
- Each lane merges its own PR (Hayden approves each merge), and the lead sets the order. After
  a merge, the lead runs the post-merge chain and `lane done` on a standing approval
  (2026-10-14, "Who asks what" below).
- `/pass` runs handoff, then `handoff-check`, then respawns the pane (PR 3; README "Pass" and
  `skills/pass/SKILL.md`).

## Invariants (the convention in five rules)

1. **Absolute identity.**
   - A lane's id is its worktree directory's basename. Each session belongs to exactly one lane,
     or to `main`, by its cwd.
   - Status text names lanes by id and requests by number, never "another/this/other session" or
     "my lane".
2. **One writer per record.** After creation, only the lane's own sessions write `<lane>/.lane/`
   and `lanes/<id>/`. The lead writes a record only when it creates the lane, plus its own
   backlog.
3. **Only the owner claims.** A request is owned only when a live lane's record claims it
   (`lane claim`). The answer to "who has #110?" comes only from `lane who 110`. It never comes
   from prose, ListAgents first prompts or tab titles. "Hayden routed #110 away from lane X" is
   recorded by lane X about itself.
4. **Derive, don't store.** `lane ls` derives branch, ahead/behind `origin/main`, PR state,
   session liveness, context and staleness live from git, gh, `~/.claude/sessions/*.json` and
   the auto-pass watcher's `ctx/<session>.json`.
5. **STATUS.md is project direction, not lane state.** In a repo with lanes, STATUS.md holds
   direction and a backlog keyed by request number. Each lane's next step lives in its own
   record.

## Communication model: what has to flow, and the one home for each

**Actors:** Hayden; the lead (optional); lanes (each a series of sessions over time); subagents
inside a lane; future sessions after `/clear` or `/pass`; outside collaborators (through the
tracker and PRs).

**What flows:** every fact belongs to one of these flows. Each flow gets exactly one home and one
writer, and every other place links to it.

| # | Flow (the question it answers) | Type | Home (lanes repo) | Writer | Lifetime |
|---|---|---|---|---|---|
| 1 | How do we work here? | Conventions | `CLAUDE.md`, skills, `docs/` | Hayden or a PR | durable |
| 2 | What is wanted, and why? | Intent | the request tracker (source of truth); `SPEC.md` for a large effort | Hayden or outside people | durable |
| 3 | What's queued and not started? | Backlog | the project `STATUS.md` Backlog, keyed by request #; it mirrors nothing the tracker already holds | main or lead | living |
| 4 | Who is doing what? | Registry | `lane.json` claims, viewed through `lane ls` / `lane who` (derived, never prose) | the owning lane via the CLI | living |
| 5 | What does this lane have to do? | Brief (down) | the lane record's opening section, from `templates/LANE.md`: goal, requests, expected files, overlaps with lanes by id, done criteria, constraints | the lead or creator, once | lane |
| 6 | How will we build it? | Design | the lane's `.lane/PLAN.md`; cross-lane design goes in the project `PLAN.md` or `docs/` | the lane, or the lead for cross-lane | lane / durable |
| 7 | What was decided, by whom, and on what evidence? | Rulings | the record's "Decisions": `Hayden picked chip row + preview (2026-10-11); evidence: <artifact path>, session <id>`. Promoted at merge into the PR body; also to memory if it constrains future work | the lane | lane, then durable |
| 8 | Where does it stand, and what's next? | State + handoff | the record's State and Next. A shift-change note in SBAR order: situation, background, assessment, next step | the lane | lane |
| 9 | What is this lane blocked on Hayden for? | Asks | the record's "Asks for Hayden" (a design pick, push or merge approval), shown by `lane asks` across lanes, with each lane's chat waits (a Waiting on you list in the last reply of its newest session not marked ended) and, with the Tray on, its open items there. Each ask has one owner, and the lead's stay in its window ("Who asks what") | the lane; cleared after Hayden answers | living |
| 10 | What did a delegate produce? | Report (up) | a subagent's report JSON (the delegation contract); a lane's hand-back is a passing `handoff-check` plus a State summary; the PR body to outsiders | the delegate | ephemeral, then PR |
| 11 | Proof behind a claim | Evidence | `.lane/artifacts/` (mocks, shots, gate logs), mirrored so it survives `worktree remove`; rulings point here | the lane | archived with the record |
| 12 | Shared machine resources | Env state | `lane.json` port block, `lane serve`'s listener check, live sessions and `lane lock` holders (derived; a hand-kept "machine state" list drifts) | the CLI | live |
| 13 | Heads-up between peers | Message | SendMessage to the `uds:` address `lane addr <id>` prints, resolved before each send. A nudge only: anything that matters lands in a doc first, and a message never carries state or consent. A lane's `merged #N` to the lead is one: the lead proves the merge itself and acts on Hayden's standing approval | anyone | ephemeral |
| 14 | What did we learn? | Lessons | memory (Hayden's preferences, traps), `docs/` | any session | durable |
| 15 | What happened? | History | git, PRs, transcripts. Never copied into a doc; docs point to them by SHA, PR # or session id | n/a | durable |
| 16 | Tell the outside world | External | Hayden updates the tracker assignee from each lane's claims; PR comments | Hayden | durable |

**Rules that make it work:**

- **One home, one writer.** Every other place links. No doc carries an owner column, because
  ownership lives only in claims.
- **Lifetime decides the home.** Ephemeral (messages, live env) never holds state. Living
  (backlog, registry, state, asks) is overwritten in place. Durable (conventions, rulings,
  lessons) is append-only or goes through a PR.
- **Promotion happens at fixed moments only:** at turn end, a message's content goes into the
  record; at handoff, the lane's state and next step are refreshed; at merge, rulings go into the
  PR body or memory, the outcome becomes one backlog line, and the record is archived. Nothing
  moves up by copying prose.
- **Absolute names everywhere:** lane ids, request numbers, session ids, SHAs, dates.
- **Pointers over copies:** a ruling cites its artifact or session; a status cites a PR number,
  not its state.
- **Read order at session start:** identity (the hook), the lane record (Brief, Asks, Next), the
  project STATUS (direction, backlog), then anything else only when a pointer leads there.
- **A repo with no lanes is unchanged:** one STATUS.md (with Asks and Decisions sections) and one
  PLAN.md.

### Where each type lives, by level

One shared STATUS.md used to hold four kinds of facts at once: direction, per-lane state, machine
state and backlog. A repo PLAN.md hits the same multi-writer bug the moment two lanes each plan.
The fix is levels, each with exactly one owner. Lower levels never restate higher ones, and
higher levels link to lower ones through a derived view, not through copied prose.

| Level | Doc | Holds | Writer | Lifetime |
|---|---|---|---|---|
| Project (living) | `STATUS.md` in the main checkout | direction, backlog keyed by request #, merge order, blocked; a "Lanes: `lane ls`" line in place of lane prose | the main checkout or lead session, which adds one promotion line at each merge (lane id, PR, outcome) | living |
| Project (durable) | `PLAN.md` (cross-lane design only), `docs/`, `CLAUDE.md`, memory | conventions, cross-lane design, lessons | whoever, through a PR or memory | durable |
| Lane | `<lane>/.lane/STATUS.md` + `lanes/<id>/lane.json` | the lane's state, decisions with pointers, not-mine notes, next step | that lane's sessions | the lane's life, archived on `lane done` |
| Lane | `<lane>/.lane/PLAN.md` | the lane's working design (the plan-mode file is overwritten by the next plan) | that lane | same |
| Session | none (transcript; the session id in `lane.json`) | nothing written | none | none |

- **Derived views, never stored:** `lane ls` (the board) and `lane ls --requests` (request to
  lane, from claims).
- **Promotion at lane close:** a decision future work needs goes to memory or a committed doc,
  inside the lane's PR; the outcome goes up as one line in the project STATUS; the rest is
  archived with the record.
- **The lead's commits ride a lane PR.** The lead commits the project STATUS on its own branch,
  named on the STATUS's `Lead branch:` line, and opens no STATUS-only PR. The lane next in
  merge order carries those commits in before each push and before ready (`skills/lanes/SKILL.md`,
  Lifecycle step 6). The carry used to wait for ready, but #108, #111, #113 and #115 each went
  ready and merged within 5 s, so the lead's notes missed main four times. One carrier, not
  every lane (Hayden, 2026-10-17): two lanes holding two snapshots of the lead's file conflict
  once the second merges main, while an out-of-order merge only delays the notes one PR.
- **A copy for STATUS.md, a diff for PLAN.md.** STATUS.md is the lead's alone, so its copy is
  right whatever the lane holds, and a copy can't conflict, even in a lane behind main. PLAN.md
  has other writers whose edits a copy would undo, so it takes the lead's diff, from the sha the
  last carry names: a second diff from `origin/main` no longer applies on top of the first
  (`.lane/artifacts/carry-sim.txt` in lead-chain's closed record). `git apply -3` merges a
  change main and the lead both hold, and the ancestor check, run before every carry
  (`origin/main` inside the lead's branch), keeps the lead's files from undoing what main
  gained since the lead last merged it. So the lead never amends or rebases its branch: on
  2026-10-17 it amended a commit lead-chain had just carried, and the next carry's base was
  left off the branch, alive only in the reflog until git expires it.
- **The lead keeps its STATUS.md whole when it merges main**, conflict or not. Main holds
  older carries of it. If the lead deletes a line after a carry, the lead's side shows no change
  against the merge base while main's shows the line added, so a clean merge brings the line
  back. `lane sync-main <n>` keeps the file whole and prints main's side ("Verified merges").
  The lead still reads main's side and adds back by hand any line that isn't a
  carry (a lane's backlog line from before the `Lead branch:` line existed). From then on a
  lane sends such items to the lead instead of editing STATUS.md: the next carry's copy would
  erase them. PLAN.md, with other writers, merges as usual, and the lead deletes again a line
  it removed since its last carry: an accepted manual step, since the lead rarely edits it.
- `templates/STATUS.md` is the project level (Direction, Backlog, Lanes, Asks, Decisions,
  Blocked, Notes); `templates/LANE.md` is the lane level, and a lane PLAN reuses
  `templates/PLAN.md`.
- The guard's relative-phrase lint covers every status level.

## Who asks what (one owner per ask)

Hayden reads the lead's window and every lane's. Both kept asking "ready to merge?", "go for
`lane done`?" and "approve the push?", and lanes repeated the lead's messages back to him. The
duplicate started in the docs: `lane done` runs only from the lead (a lane's session is refused),
yet the handoff skill told the lane to propose it, and the lanes skill told the lead to propose
it too. No doc said which window owns which ask.

**Hayden's call** (design B, 2026-10-14):

- Each ask has one owner. The lane owns its plan, push and merge asks; its draft PR rides on the approved push, and it
  marks its own PR ready once its gates pass, then reports it. The lead owns
  new-lane tables, the merge order, the post-merge chain and `lane done`. The table is in
  `skills/lanes/SKILL.md`, "Who asks Hayden what", and the chain is "The lead", step 7.
- The lane that learns of a merge sends the lead `merged #N` and says nothing more about it to
  Hayden.
- The lead then runs the chain without asking: prove the merge, fetch, bring the main checkout
  to it, reinstall (settings.json and `~/.tmux.conf` copied first and diffed), check that no
  link points into a lane, add the backlog line, nudge the other lanes (an unmerged lane whose
  install the reinstall released hears so), and `lane done` once the hand-back gate passes. It reports one line, or the failed step.
- A lane with more PRs to come starts its Next with `Keep open: <why>`, and `lane done` refuses
  it (a commented-out flag too), as it does a record with an unclosed `<!--`. `--abandon` closes
  it anyway and stays an ask rule (Hayden, 2026-10-14).
- A merged lane with `Keep open:` runs the `pass` skill itself, so it doesn't stop idle (Hayden,
  2026-11-08; self-pass since 2026-12-01, "Using the merge wait"). CLAUDE.md loads only at
  session start, so the lane passes only once `lane next wait-release` sees the merged files
  installed: no link into the lane, and the main checkout the links read holding the merge. The lead's
  "#N chain done: run /pass" it replaced was lost in another repo when that lead compacted, and
  two lanes waited about 20 hours for it.
- Lanes report their own state and asks, never the lead's messages.
- Before an act whose effect leaves its worktree (an install from the lane, a cap slot), and
  with anything the lead must run, a lane messages the lead, never Hayden (Hayden, 2026-10-19).
  The lead asks him only when the act needs his ok. On 2026-10-19 one lane told Hayden the lead
  had to run `setup.sh` without saying whether to approve it or pass it on, and another
  installed from its lane without telling the lead. "Draft opened" and "marked ready" need no
  message: `lane ls` shows both.
- **Fewer GitHub asks** (Hayden, 2026-12-01). An approved push also covers opening that branch's
  draft PR, and the lane marks it ready itself once its gates pass (cleanup, docs, STATUS, the
  review, `lane trial`, and the install and smoke test where the repo installs from its
  checkout), then reports it in its window with the pins below. Pushes and merges still need
  his ok. His merge click is now the one look between the gates and main, so the ready report
  carries what the ready ask used to.
- **Standing push OKs** (Hayden, 2026-12-02 and 2026-12-05). In a repo opted in with `lane init
  --push-ok` (a key in the repo's lanes config in the state dir, which no sandboxed command
  writes; the flag asks for his click), two pushes need no ask: the lead's push of a private
  repo's lead branch from the main checkout, and a shared lane's push of its own branch, `lane/<its id>`,
  while it has it checked out. Lanes on two devices, or two people, then publish their work
  without a round trip to Hayden for each checkpoint. `hooks/push-guard.sh` checks each push:
  - only the plain `git push origin <branch>`, the one form that runs outside the sandbox, as
    the whole command; never to main, master, HEAD, a protected branch or the remote's default;
    and no push config that sends it elsewhere or adds refs;
  - a lead-branch push only when GitHub calls the repo private, and each of its commits over the
    base touches only STATUS.md and PLAN.md, a file committed and then deleted included;
  - when GitHub doesn't call the remote private (any error counts as public), the pushed
    range's messages, authors, added lines, file names and branch name against the private
    denylists; a hit is refused, never asked, and the refusal never names the word. Your own
    address (git's `user.email`) as a commit's author or committer is no hit.

  Anything else from those two places asks (Hayden's pick "Prompt me", 2026-12-02), and so
  does any other sandbox-off call whose text holds the word git and later the word push (Hayden's pick,
  2026-12-05). A push hidden in a one-liner, a pipe into a shell or a heredoc publishes only
  from such a call, since inside the sandbox it has no GitHub login. Guessing a push's shape
  drew new findings in three review rounds running, so the rule matches words, and prose
  naming both asks too: in an opted-in repo a PR body goes by `gh pr create --body-file
  <file>`.
  `lane new <id> --private-fix`, from the main checkout only, flags a lane that fixes a private
  finding; while any lane is flagged, every push from every checkout of the repo asks, the two
  OKs included, until `lane done` clears the flag (Hayden's pick, 2026-12-05). Following that
  lane's work by branch name, then by commit, missed places it can live in four review rounds
  running. The flag works in a repo not opted in too (Hayden, 2026-12-06): a flag only an
  opted-in repo honoured let a lead flag a lane and get no prompts. Otherwise a repo not opted
  in gets no prompt from these rules, and CLAUDE.md's prose rule stands.

  Whatever the rules above say, the guard also checks any push it can read to a repo that isn't
  private (Hayden, 2026-12-15). It refuses one with an author or committer address git made up
  from a hostname (HN1), and shows a denylist hit in the push's prompt, prompting for it when the
  push had none. A push in a chain or a one-liner can't be read for sure: README's `push-guard.sh`
  entry says what is checked instead.
  `hooks/push_guard.py`'s docstring lists the accepted limits.

- **The lead branch's commits stay out of public repos** (Hayden, 2026-12-23). A lane merged the
  lead branch instead of carrying STATUS.md, and its range grew past 200 unpushed commits; it was
  caught by hand before a push. The guard now refuses any push it can read, to a repo GitHub
  doesn't call private, that reaches a commit of the lead branch that the base (`origin/main`)
  lacks, from any checkout, opted in or not. It compares commits, not words, so a carry passes: it
  is the lane's own commit. What other branches on origin hold doesn't excuse one, since that is
  only on record here. The lead branch is the one the main checkout's STATUS.md names, which no
  lane can write. When that can't be followed to a commit (an unreadable file, a line with no
  branch in backquotes, a branch that isn't on this device, a missing base), the push asks; a repo
  with no such line is unchanged. The same day the lead branch lost its standing push in repos
  that aren't private: its notes move between devices through the coordination repo, so nothing
  needs it, and pushing it now asks and shows how many commits it would publish.

Why it works this way:

- **The lane's message is the event.** No session watches for merges, and none needs to: every
  merge so far went through a lane window. For #98 Hayden typed "merged" in lane-addr's window;
  for #99 the tab-bar lane ran `gh pr merge` itself. A merge made on GitHub and told to no
  session waits for the lead's next `lane ls`. With the lane's session gone, the lead runs the
  chain itself, and closes the lane only once the hand-back gate passes: a failing gate is then
  the lead's ask, since no lane is left to make it. Hayden's yes lets the lead reopen the lane,
  so a new session writes its own record, or, when the worktree is gone and the gate can never
  pass, run a plain `lane done`, which archives the mirror's record (Hayden, 2026-11-07). With the session live, the lead
  asks the lane for its after-merge handoff first, since a lane that merged and is still writing
  `Keep open:` must not be closed under it. A merge watcher lost: one per ready PR has to be
  re-armed every 2 hours, and two that saw the same merge would run the chain twice (two
  reinstalls, two reports).
- **`handoff?` judges by the merge, not by session end** (Hayden, 2026-10-14). Every session
  ends after its own last write, so a flag keyed on session end lit after each `/pass` and on
  every merged lane whose session had exited, which made each such close an ask. A merged lane's
  record is judged against the PR's `mergedAt` instead: written after it, the lane did its
  after-merge handoff; older, the lane never saw the merge and may lack `Keep open:`. Every
  merged PR from the lane's branches counts (the checked-out one and lane.json's, which a switch
  for a follow-up PR leaves behind), even under a newer PR, and a fork's too: a lane may push to
  one, and a stranger's merge can only light the flag. An ended session lights it only when it
  started after the record's last write, so it never wrote it, and a newer commit still lights
  it. On the 11 lanes merged and closed by 2026-10-14, the session-end rule flagged all 11 and
  this one none.
- **The merge check allows 3 s** (`MERGE_SLACK`; Hayden, 2026-11-06). The session check allows
  10 s (`CLOCK_SLACK`) and the commit check 1 s. The merge check also began at 10 s, for clock
  swings of about 5 s that stopped when timesyncd was disabled on 2026-10-17: the PC's clock now
  steps about 0.5 s every 30 s, and it read within 0.5 s of GitHub's on 2026-11-06. At 10 s the
  line sat on normal behaviour: 13 of 37 closed lanes made their last write 9.8 to 13.3 s after
  the merge, which is one model turn, and lane ports was sent back twice. Drift after a Windows
  sleep is unmeasured. A clock over 3 s behind GitHub's makes a correct record read as old, which
  costs one rewrite; one over 3 s ahead makes a write just before the merge read as after it.
- **`lane ls --check` shows the lane the verdict** (Hayden, 2026-11-06). A lane writes its
  after-merge record only after the merge command returns, then runs a bare `lane ls --check`
  just before `handoff-check`, so a rewrite it asks for still gets checked. The check reads the lane's board row, so it can't disagree with
  the lead's gate. It sits in `ls` because the verdict needs gh, which fails in the sandbox where
  `handoff-check` runs, and because `lane ls *` is already an excluded command and an allow rule,
  so it needed no new rule. With no list of merged PRs (sandboxed, offline, or a full list on one
  branch), it refuses rather than report a flag it can't judge. The lane has to run it, so the
  lead's gate stays the backstop. A lane notes a reason it can't fix in its State and tells the
  lead when asked. The lead takes the flag's current reason to Hayden. Once `handoff-check`
  passes, his yes allows a plain `lane done` with the flag on (2026-11-06): `done` never reads
  the flag, so that half of the gate is the skill's rule, and a flag that can't clear would
  otherwise hold the lane open for good. Step 5 of the skill lists the two other cases his yes
  covers. It changes nothing for a merge order.
- **What it can't tell.** A write after the merge is taken as the after-merge handoff, so a lane
  that never heard of a GitHub merge, then wrote a routine update and exited, passes; the lead's
  message to a live lane covers that window. Whatever can't be read (gh, a `mergedAt`, a session
  stamp, the last commit) leaves the flag on, so an offline or sandboxed `lane ls` shows it on
  every lane: judge the gate from a bare one. Once `ls`'s one gh call returns its full 200 PRs,
  a lane older than the oldest of them (or within 10 s of it, for the clocks), adopted, made with
  `new --reuse-branch`, or switched off lane.json's branch may have a PR older than the oldest,
  which the list cut. For just those lanes `ls` also asks gh once per branch
  (`gh pr list --head <branch> --state merged`); a call that can't answer, or returns 200 PRs
  too, keeps the flag on. Only two branches are judged, the checked-out one (or, detached
  mid-rebase, the one being rebased) and lane.json's: a merge from a third branch the lane passed
  through is missed. A session that ends with no SessionEnd stamp is skipped, as a live one is;
  for a merged lane the `mergedAt` check still catches the merge it never recorded.
- **A nudge, never consent** (flow 13). `merged #N` says only when to look. The consent is the
  standing approval written here; the lead proves the merge with `gh pr view` before it acts,
  and `lane done` checks it again (a merged PR whose head is the tip, or the tip in the base).
- **A scoped exception to "confirm before deleting"**, which CLAUDE.md names. `lane done`
  refuses an unmerged branch, a dirty worktree, links into the lane, a `Keep open:` lane, a
  record whose comments don't parse and a lane session still working with Hayden (below),
  archives the record before the remove, and never passes `--force` or `-D` (an older trial's
  leftover registration goes by its gitdir text, never by path: the `lane trial` section). The approval
  covers `lane done` after a merge only; `--abandon` still asks.
- **`lane done` reads `Keep open:` itself.** `handoff-check --closing` fails on the line too,
  but `done` runs it only when there is something to end, so a kept lane whose session had
  exited would have closed. `done` reads the record (bounded, as `ls` does) on every run while
  the worktree exists. The flag goes on one line (a bullet may wrap, indented), and any item in
  Next that starts with `Keep open:` counts, not only the first: a false hit holds a close,
  while a miss ends a lane with work left. `lanelib.first_item` skips the line, so the step
  `/pass` resumes with (and reads the approval marker from) is the one after it.
- **An unclosed `<!--` refuses the close too.** The tools strip only closed comments, so an
  edit that drops a template comment's `-->` turns the comment's text into the record's: a
  `Keep open:` inside or after it no longer starts a line of Next, and `done` would close the
  lane (capella-studio lane kindtheme, 2026-10-28). Requiring the flag can't fix it (no tool
  knows more PRs follow), so the rule is closed instead: every `<!--` outside code is closed in
  its own section (split at `#` and `##` headings), and no `-->` stands outside code and
  comments (a comment that quoted one ended there), or `done` and `handoff-check` fail, naming
  the line (`lanelib.comment_flaw`). `--abandon` skips it, as it skips the flag. The check and
  `section()`, which every reader of a record goes through, share one scan
  (`lanelib.strip_comments`), as markdown renders: a marker in inline code or a fence is
  quoted, a comment's first `-->` ends it, and a fence its section never closes is plain text.
  Two scans once disagreed: `section()` stripped from a quoted `<!--` to a quoted `-->`, a
  `Keep open:` line between them, while the check skipped both (lane-fixes' reviewer,
  2026-10-29).
- **No comment hides `Keep open:`.** `done` and `handoff-check --closing` read the flag three
  ways (`lanelib.kept_flag`): in Next as the tools read it; as written, each line's comment
  markers deleted; and as written, the comments that start a line dropped
  (`<!-- c -->Keep open:`). The two as-written reads end Next only at a `## ` heading outside a
  fence, so a shell comment in a code block ends nothing, and a marker that starts a line takes
  the indent along, so a flag commented out under a bullet counts. Any read holds the lane, so a
  flag commented out on purpose holds too: delete it, or close with `--abandon`. Why: what is a
  comment depends on the renderer. CommonMark 0.30 and GitHub read no comment where one holds
  `--`, 0.31 and browsers read `<!--->` as one, and a comment opened in a list item ends with the
  item. A comparison against markdown-it (CommonMark) on random Next sections, the flag placed
  only where the layout rules call it one, counts a miss where the page shows it and no read
  finds it with no comment flaw: 257 in 30,000 with the one scan alone, 0 in 180,000 with the
  three reads (lane lane-fixes, 2026-10-29). A first version of that comparison skipped every
  input whose Next held the flag's text anywhere, and so missed the line-start comment and the
  bullet cases. None of 104 real records changed its verdict.
- **Known limits of reading the flag from prose.** Review round 4 (lane lane-fixes, 2026-10-29)
  found records where every read still misses a flag the page shows: a `## Next` quoted in a
  code block before the real one is taken for it (so is an earlier heading that only starts
  with "Next", like `## Next.js upgrade`), and a commented-out code block can upset the fence
  tracking so that a `## ` line inside a later code block ends Next. Each review round found
  holes in the newest boundary rule, so the fix is structural, not another rule: the flag
  belongs in `lane.json`, set by a command (`lane keep "<why>"`), with the record's line for
  people and `handoff-check` warning when the two disagree. A lane can only hold itself that
  way, the safe direction. Until then, keep `Keep open:` at the top of Next, in plain text.
- **`lane done` never cuts off a lane session still working with Hayden** (lane done-gate,
  2026-11-16). In another repo, a lane wrote "Nothing left, the lead runs lane done" into its
  record, its live session kept walking Hayden through a test, and the lead's `lane done` ended
  it mid-conversation. `done` now refuses, before any signal, a lane session that is busy or
  waiting on Hayden (park's gate, `status_gate`; `--abandon` never overrides it, since he
  clears it in seconds in the lane's window and a SIGTERM mid-turn can leave half-written files
  that keep the worktree), and a live one whose transcript holds a turn newer than the record's
  last write (`turn_gate`, the `handoff?` idea applied to the conversation; `--abandon` skips
  it). The record is the lane's word that it is finished, so a turn after it means it may not
  be. `turn_gate` also refuses on a reply holding a Waiting on you line newer than the record:
  a lane can write its record and end the same turn on a plain-text question, with no input
  after the write and no dialog open. Any such reply counts, not only the last (a Stop hook's
  block can draw one more line that drops the list while his question stays open). The line is
  the Waiting on you list CLAUDE.md asks for, read after any markup (`lanelib.waits_on_hayden`:
  `^[\W_]*waiting on (you|hayden)(?![^\W_])`, which `_Waiting on you_` matches too), so a lane's `Waiting on the lead:` passes.
  A head the reply only quotes doesn't count: in a fenced block, a blockquote or a code span
  (`lanelib.unquote_heads`; when the fences aren't sound, none quotes anything: the text ends
  inside one, or a fence line with an info string falls inside a block, so an earlier opener
  was stray and a wrong pairing would hide a real list). No colon is required after the head,
  since replies ask in prose too ("Waiting on Hayden to upload the files."), so unquoted prose
  about the line ("Waiting on you lists now paint green.") counts: a rule for that hid a real
  heading in each of three review rounds, and Hayden dropped it (2026-12-01). The stop-check hook's own pass (rule 4) skips a quoted wait line the same way. **One
  reference point** (Hayden's pick, 2026-11-16): inputs and waiting replies are both weighed
  against the record's last write, nothing else. Two earlier rules opened a major gap each.
  Clearing a wait by any later input let the lead's own "lane done refused" message clear the
  question it was refused for (review round 3); clearing it only by Hayden's own input then
  refused every routine close where he merged on GitHub, since a lane's merge ask ends with a
  Waiting on you list and only the lead's "#N merged" follows it (review round 4). With the
  record as the reference, a merge ask before the after-merge write passes, and a question after
  the write holds the close until the lane writes its record again, which the skill says it does
  only once it is done with him: the record is the lane's word, as for every other check here.
  Each refusal names who acts: a turn or a waiting reply newer than the record is the lane's to
  clear (the lead messages it), busy clears by itself, and the rest (a dialog, a stopped
  session, which keeps its busy or waiting status until `fg`, an unreadable record or
  transcript, two transcripts) only Hayden can clear, so the lead asks him. Both run once the
  lane is known closable and not kept open (after the merge check and the `Keep open:` and
  comment reads, so those say so first: `--abandon`, where a refusal may lead, skips the
  reads), before the slower gates, and again after
  `handoff-check --closing`, just before the lane is marked `closing`. A turn is any input
  (Hayden's pick, 2026-11-16; `lanelib.turn_kind`): every main-chain user record but a tool's
  result, a compaction summary and an `isMeta` record with no `origin` (a loaded skill's body,
  Stop-hook feedback), plus each `queued_command` attachment (input that arrived mid-turn). A
  tool's result is no turn even with an image beside it (10 such records in the local
  transcripts), except Hayden's answer to a question dialog (`toolUseResult.answers`), his
  approval of a plan (ExitPlanMode's result, `toolUseResult.plan`, not an agent's,
  `isAgent`; a plan a hook started counts too, named as one that started without his click) and
  his refusal of a tool call (`toolDenialKind: user-rejected`). A tally of 300
  real transcripts gave the shapes: typed prompts carry `origin.kind` `human`, messages `peer`, background
  notices `task-notification`; `!` commands, slash commands and interrupts carry none. An
  input of a shape not seen yet counts (`auto-continuation`, a usage limit's reset resuming
  work, turned up once in 4,231 transcripts), and a turn or reply whose time can't be read
  refuses. None of the 4,231 local transcripts was unreadable, and the largest (129 MB) reads in
  0.33 s. The
  transcripts are Claude Code's own (`<config>/projects/*/<sid>.jsonl`), which sandboxed Bash
  can't write; a session with none has taken no input. A write within 3 s after a turn reads
  as older, as a merge's does (`TURN_SLACK`): a lane's after-merge write lands well after the
  message that started its turn, and its `merged #N` send is a tool call, no turn. It stays out
  of `handoff?`: a working lane always has turns newer than its record, so the flag would
  never clear. On a refusal the lead messages the lane, which finishes, writes its record again
  and resends `merged #N`. `park` keeps only the busy and waiting gate: `lane open` undoes it.
- **The backlog line moved to the lead.** The lead owns the project STATUS, so the one line at
  merge is a step of its chain, not the lane's.

### How to ask (the ask check)

Lane json-depth's asks (2026-10-19) repeated an agent's claims unchecked, named lane chrome-ttl's
file without the lane, grew past the brief and named functions Hayden had never seen. A checklist
the lead sent at the moment of the ask fixed the next rounds; the memory lines saying the same
had been in context all along. **Hayden's call:** a PreToolUse hook on AskUserQuestion, in every
session, denies only a risky ask, once, with the checklist as the reason. The list is in
`skills/lanes/SKILL.md`, "Who asks Hayden what"; the rules are in README's `ask-check.sh` entry.

For the lane rule, a live lane's files are its branch's three-dot diff from the base plus the
path-like entries of its brief's Expected files line. Uncommitted work is left out: lanes start
in plan mode, which can't edit, and they commit per step. Across 32 closed lanes the first commit
came a median 44 minutes after the lane opened, so the Expected line is what covers a set of lanes
opened together; it named a median 62% of the files each lane merged (outside `tests/`,
STATUS.md and README.md, which the rule skips).

## Commit pins on ready and merge (lane dev-cycle, 2026-11-04)

An approval attached to a PR number, while the code under that number could still move. A review
saw commit A, a "small" fix B followed, and the ask for ready only quoted the trial (since
2026-12-01 a lane marks ready itself and reports it; the pins moved to that report). Fixes are where
new defects come from, so Hayden picked two pins (2026-11-04):

- **The ready report names the reviewed commit** and `git diff --stat <sha>..HEAD`. Anything past it
  beyond a carry of the lead's notes, a clean merge of main or a version renumber gets reviewed
  again; the trial covers what those merges break. Any other hand-resolved conflict is new code, so
  it counts as a change. pstack's `git patch-id` check is left out: it survives a rebase, and a pushed
  lane branch merges main instead of rebasing.
- **The merge runs `gh pr merge <n> --merge --match-head-commit <sha>`** with the full commit Hayden
  approved, so GitHub refuses a head that moved. A refusal means a new ask. `--merge` is there
  because gh refuses to pick a method without a terminal. It can't cover a merge clicked on GitHub,
  and the ask rule on `gh pr merge` stays. A read of the required checks comes first, and
  `--admin` only after one refusal ("Merging past a bypassed rule" below).

A planned review that can't run keeps the gate closed (`docs/delegation.md`, "The review gate").

**A stalled chain still tells the lanes** (Hayden, 2026-11-04). #163's post-merge chain stopped for
about 8 hours on a blocker fixed in another window 4 minutes later, while lane ports waited for a
merge that never needed the reinstall. So a stopped chain still sends step 6's messages, saying what
stalled, and arms a wake on the blocker ("The lead", step 7, in `skills/lanes/SKILL.md`). A stop at
step 1 reports the merge as unproven, since a lane's `merged #N` can be wrong, and a DA15/DA16
refusal tells no lane to merge until Hayden rules: the shared git dir is the thing in doubt. A merged
`Keep open:` lane passes itself once the reinstall releases its install hold ("Using the merge
wait"), so a chain stopped before the reinstall holds that pass without a message.

## Merging past a bypassed rule (lane merge-admin, 2026-12-02)

**The incident.** On 2026-11-19 a lane in another repo ran the merge step,
`gh pr merge <n> --merge --match-head-commit <sha>`, and gh refused: "the base branch policy
prohibits the merge". The same command with `--admin` merged, using Hayden's bypass of a
code-owner review rule there. The skill had no next step for the refusal, and nothing stopped
`--admin` from also passing a red check. Hayden's rule: never `--admin` past a red check.

**The probe** (2026-12-02, a throwaway private repo; the full log is in the lane's archived
`.lane/artifacts/admin-probe.txt`). Two rulesets on `main`, one with Hayden's admin role as an
"always" bypass actor, one with no bypass actor, then classic branch protection with admins not
enforced:

| Case | Setup | Result |
|---|---|---|
| A | red required check, in the ruleset nobody bypasses | plain merge and `--admin` both refused |
| B | a required check that never reported, same ruleset | `--admin` refused ("is expected") |
| C1 | red required check, in the ruleset Hayden bypasses | `--admin` merged |
| C2 | a required check that never reported, plus a missing review, in that ruleset | a plain merge merged |
| D | red required check, in that ruleset | plain merge refused with the incident's text |
| F | classic protection, admins not enforced, a required check that never reported | plain merge refused with the incident's text; `--admin` merged |

So GitHub holds a check only where Hayden's login can't bypass it. Where it can, `--admin` passes
red and never-run checks, and a plain merge passes a never-run one. `gh pr checks <n> --required`
can't see a check that never ran: it showed green in C2 and printed "no required checks reported"
(exit 1) in F. One `gh api graphql` query lists every required check, from rulesets
(`baseRef.rules`) and classic protection (`baseRef.branchProtectionRule`) alike, and the lanes skill
pairs it with the results of the approved commit itself (`object(oid:)`; review round 2: the PR's
newest commit by date need not be its head). Without admin rights the classic list reads empty: on
cli/cli (read access, 2026-12-02) `branchProtectionRule` was null while three reported checks
carried GitHub's `isRequired` mark, so the read counts those too. A check that never ran behind a
classic list the login can't read stays unseen; GitHub holds it there, since only an admin skips a
classic required check (GitHub's model, not probed). The read also says when the commit has over
100 results, which it doesn't see (`complete`). Untested: Actions check runs (a running one reads
`PENDING`), a merge queue (its rule needs an org-owned repo) and org-level rulesets. `queue` reads
rulesets only: a classic protection merge queue reads `false` (the GraphQL fields that would show it
are named with "Merge", which met the old ask rule below). There a plain merge joins the queue
rather than refusing, so the `--admin` retry is rarely reached.

**The rule** (Hayden's picks, 2026-12-02):
- Every merge, plain or `--admin`, the lead's included, first runs that read, and goes ahead only
  when the head is the approved commit and every result of every required check is `SUCCESS`,
  `NEUTRAL` or `SKIPPED`. The read keeps every result a name reports (a check run on push and on
  pull_request, a re-run), so a red one can't hide behind a green one of the same name ("Every merge":
  C2 showed a plain merge can pass a never-run check, so a gate only before `--admin` leaves that
  open). The read is a copy-paste command in the skill, not a script: `gh api graphql` with `-f`
  only runs under an allow rule with no prompt, where a script would need the sandbox off and a
  prompt each run. It must stay a read hooks/gh_publish_check.py passes: that hook asks on a
  GraphQL mutation and on a REST call that merges, and passes reads, a repo or owner named for
  merge included (Hayden, 2026-12-02). Until then the ask rule `Bash(gh api *merge*)` caught any
  read whose text held the word (a first draft's `merge_queue` key did), which is why the queue
  check matches the rule type on `QUEUE`.
- `--admin` comes only as a retry after the refusal "the base branch policy prohibits the merge",
  with a fresh read, as a new merge ask naming it ("Retry after refusal"). No repo has to declare
  anything, and the second ask costs one click on a merge that asks anyway.
- Never `--admin` with a merge queue: gh's help says it skips the queue.
- `--admin` skips every rule the login bypasses, not only the review that made the plain merge
  refuse (review round 3). The read prints the base's ruleset rule types and the classic gates
  beyond checks and reviews (`rules`), and `--admin` goes ahead only when each is a review rule,
  `REQUIRED_STATUS_CHECKS` (which the read just showed green) or one no PR merge meets (`CREATION`,
  `DELETION`, `NON_FAST_FORWARD`). Code scanning, deployments, workflows, signatures and the rest go
  to Hayden by name. The type names come from GitHub's `RepositoryRuleType` enum (read 2026-12-02).
  `--admin` also needs the approved commit to hold the base's tip (`git merge-base --is-ancestor`),
  since it would skip a rule that the branch be up to date too.
- Every merge ask names those other gates in plain words, saying the lane can't see their state
  (Hayden's pick "Name them in the ask", review round 4): under an "always" bypass a plain merge
  passed a missing review and a never-run check (C2), so it likely passes them too (unprobed).
  Hayden's merge yes then covers them knowingly, with no extra stop.
- A lead-run merge takes `<sha>` from the PR's head when the lead asks, not from the ready
  report, whose reviewed commit a carry or a merge of main may have passed; the ask names that
  reviewed commit and `git diff --stat` since it, so Hayden sees any change no review saw.
- The read and the tip check run again after Hayden's yes, just before the merge command, and a
  change means a new ask (review round 5): an ask can wait hours while other lanes merge or a
  re-run turns a check red, and `--admin` would pass either. A branch behind its base is named in
  the ask too, since a bypassed up-to-date rule would let even a plain merge through.
- Known limit: hooks/gh_publish_check.py matches each `-f` value against Hayden's private gh
  denylists, and the read names the repo inside its query, so a repo whose own name is listed has
  its read refused. It fails closed; that merge goes to Hayden.
- Untested, accepted: a required check pinned to one app is matched by name, so another app's
  green check of the same name counts (needs a probe with an app-pinned check).
- `tests/lanes/test_merge_docs.py` ties the skill's wording to these rules, and
  `tests/delegation/test_settings.py` checks the read runs by rule and `--admin` merges still ask.

## A repo's merge skill and relayed answers (lane merge-admin, 2026-12-02)

Another repo's lead (2026-11-24) asked for generic merge-train steps: lead-run merges, a GO per run,
batch deploys. Hayden picked "Pointer + relay check" over those six steps:

- **The pointer.** A repo names its own merge and deploy skill on a line of its CLAUDE.md
  (`Merge and deploy: the <name> skill.`; Hayden's pick over a lanes config setting, since every
  session in the repo loads CLAUDE.md). The merging lane reads it before the merge, and the lead
  before a merge turn and the post-merge chain. The repo's specifics stay in that skill. Never one
  named `ship`: Claude Code's built-in /ship pushes without an ask, and a repo skill of that name
  would hide one or the other.
- **The relay check.** That repo's lead had acted on a lane's "Hayden said X". Now the lead finds
  his words in the lane's transcript first. Hayden picked a recipe in the skill over a `lane said`
  command: it fires only on a relayed claim. The recipe keeps typed prompts (a prompt typed while
  the session works is a `queued_command` attachment, not a user record), question-dialog answers
  with his notes, plan approvals (not an agent's, `isAgent`, nor a hook's start) and tool refusals with his note, whole
  (review round 2: a cut at 400 characters dropped a dialog's second answer), and drops `isMeta`
  records (skill bodies, other sessions' messages). `lane open`'s first prompt and what a /pass
  sends (`/compact ...`, "Read your lane record ..., then continue with the approved next step.")
  read as typed: the skill says they aren't his.

## One lead per main checkout (lane two-sessions, 2026-10-14)

The night capella-studio got its first lanes, its main checkout held two live sessions. The lead,
in `main:@3`, had started at 21:05 and ran every `lane new`, `open` and `adopt`. A stray,
in `main:@2`, had been resumed at 20:16 and never acted as lead. `lane addr lead` refused ("2 live
sessions in the main checkout"), so no lane could send `merged #N`. The tab bar named both tabs
`lead`, since it classifies a window by its pane's directory. The fix that night was by hand: each
lane was told to pick `main:@3` from the refusal.

Hayden's rule: **the lead is the last main-checkout session to act as lead.** A bare `lane init`,
`new`, `adopt`, `open` (not `--print`), `done`, `park` or `handover` that succeeds records the Claude
session above it, and `lane lead` does so on purpose. The other two candidates lose on the one real case:

| Situation | Last to act | Oldest | None until Hayden picks |
|---|---|---|---|
| One session (the usual) | that one | that one | that one |
| capella-studio | `main:@3`, from its acts | `main:@2`, the stray (20:16) | each lane asks Hayden, every merge |
| The lead passes or clears | kept and healed: same pane, same server | lost: the pass makes the lead youngest | nothing to lose |
| A side chat in main | never leads: `ls` and `addr` are looks | leads if it started first | asks |
| Hayden starts a fresh lead by hand | `! lane lead` in it | never, while the old one lives | asks |
| tmux restarts | kept when the restored tab resumes the lead's session, after a pass too (the heal keeps the record's session id current); else none until the lead acts again | the restored order | asks |
| The lead resumes in another tab | kept and healed: the same session id | lost: the resume is youngest | asks |
| The lead is stopped (Ctrl+Z) | its resume if one runs; else none, naming the stopped lead to `fg`, even beside one side chat | the stopped one, which answers nothing | asks |

How it holds:
- **The record** sits beside the lanes config in the state dir (`Repo.lead_path`), which
  sandboxed Bash can't write, so no lane can make itself the lead. It names the session by pid
  and `procStart` (a /clear keeps both), plus the tmux socket, server pid, server start and pane
  from the claude process's own environment. The session file's `tmux` field names a tmux
  session, not a server, and pane ids restart at `%0` on every server, so it can't carry a pick.
- **Who counts.** The nearest Claude session above the command, found by its process chain as
  `lane done` finds it, and only when it is interactive, has a messaging socket, and launched in
  the main checkout outside any linked worktree. A lane's session, an agent worktree's, a
  `claude -p` or a background session never leads. A refused or failed act changes nothing.
  A session file that exists but won't read as a JSON object (junk, or nested too deep for
  Python's json) refuses a lead act when it may be an ancestor's: named for a pid in the chain,
  or not for a pid at all. One named for a present process (running or stopped) whose cwd is in
  the main checkout (or can't be read), or for the recorded lead's pid wherever it runs, makes
  the lead unknown: `lane addr lead` refuses and names the file, the board's footer names it
  too, and the heal moves nothing.
- **Liveness** (lane stopped-lead, 2026-10-17). On 2026-10-17 the lead (pid 1107) was stopped
  with Ctrl+Z while a resume of its session ran as pid 40133 in the same pane, and `lane addr
  lead` kept handing out 1107's socket: a stopped process's socket still accepts connections, so
  `merged #110` timed out twice. A session is now *present* while its pid runs with the
  `procStart` its file records, and *running* only while it isn't stopped (ps state `T`).
  Addresses, the pick and the footer count running sessions. `open` and the record seeding
  count present ones, so a stopped session still holds its lane.
- **The pick** (`lanelib.lead_of`), among running sessions: the record's pid and start match
  first (a /clear keeps both). Then the record's one continuation: a session with the record's
  session id (a resume, in the same tab, another tab, or the tab a tmux restart restores) or,
  once the recorded process is gone and no stopped lead remains, one in the record's pane on the
  record's server (the pass successor, since `respawn-pane -k` ends the old claude and keeps the
  pane; beside a lead that is only stopped, a claude in its pane is a fresh one). Only
  interactive sessions count: a background session has a socket too, but the lead is one Hayden
  talks to. Two continuations (a resume beside a fresh claude in the old pane, two resumes) are
  no pick. With none, one running session is the lead, unless the recorded lead is stopped: its
  process, or, once a heal moved the record to a resume that has since ended, the original
  holding its session id (Hayden's call, 2026-10-17): beside a lead that `fg` brings back, the
  one running is likely a side chat. Anything else is no pick. `lane addr lead` then refuses
  with each session's window, the way to pick, and a stopped lead's window to `fg` it in, and
  the lane tells Hayden once that #N merged, as with no lead at all.
- **The heal** (`lanelib.lead_relink`, lane stopped-lead). The pick alone loses a /pass once
  tmux restarts: the restored tab resumes the successor's session id, which the record never
  held, and the bar reads only the recorded pane. So the lane-identity hook, on SessionStart and
  Stop in the main checkout, rewrites the record when this session proves it continues the
  recorded lead. Every proof is about the session `lane lead` then records, the nearest above
  the hook, and its own session file must hold the event's id: before a claude's file is
  written, the nearest is whatever ran it (a `claude -p` run from a side chat), which holds
  another id. A /clear: the recorded process runs and is that session. A resume: the recorded
  process is gone or stopped, and the session id is the record's. A /pass: the recorded process
  is gone, this session runs in the recorded pane, and that pane's `pass-last` marker
  (pass-respawn writes it in the state dir just before the respawn) names the recorded session
  leaving it at most 120 s before this claude started. Either heals only as the pick's one
  continuation: beside another (a second resume, a successor in the recorded pane) neither does,
  and Hayden picks. A claude started by hand in the old tab has no marker; nor has a pass whose
  session left no reply text, which pass-respawn skips, so that pass relinks only by the pane
  rule until tmux restarts, and not at all while a stopped session still holds the lead's
  earlier id (the pane rule waits for it, since without a marker a successor can't be told from
  a claude typed in the pane). A running lead is never displaced. On proof the hook runs its
  sibling `lane lead --expect-sid <id>`, so every check under "Who counts" still applies to the
  very session proved, and a refusal is retried at the next Stop. Nearly every call costs one
  file read and one stat.
- **The board** (`lane ls`) adds a line under the table when the main checkout has two or more
  live sessions: each one's window, pid and state, the lead first, `no tmux` or `agent worktree`
  where it applies. With no running session picked and the recorded lead stopped, the line
  names the stopped lead's window, however few sessions run.
- **The bar** reads the same record. The window holding its pane, on the bar's own server
  (socket, pid and that pid's start), is `lead`; the main checkout's other tabs, a shell
  included, are `lead²`, `lead³` in bar order. With no pick, the first keeps `lead`. A new lead
  renames tabs and moves none. Once the heal rewrites the record, the bar follows a resume in
  another tab with no change of its own.

## Cross-lane checks (lane cross-lane, 2026-10-18)

Lanes plan alone, and nothing compared their work. On 2026-10-17 restore-effort's brief listed 7
files, and its PR #116 changed 14, two of them (`skills/lanes/scripts/lane` and `lanelib.py`)
done-rerun's. No brief named that overlap. Earlier, #93's "every setup.sh source is in
denyWrite" test failed on lane-close's new `install-state.py`: there was no textual conflict,
so only a merge with the suites run showed it. Two checks cover those cases. One is cheap and
runs on every `lane ls`; the other runs once per PR.

**The `overlap` flag.** `lane ls` flags two live lanes whose changed files meet, and names the
pair under the board:

```
overlap: cross-lane and tab-pin both change README.md
```

A lane's changed files are its commits since it left the base (`git diff <base>...<ref>`: three
dots, so main's later commits and a merged lane's work drop out) plus what is uncommitted in its
worktree (modified, staged and untracked). Both are read on each `ls`, never stored. A file a
lane's setup leaves untracked and unignored counts too, so it shows on every pair: ignore it in
the repo.

The uncommitted part is the first git `ls` runs inside a lane, sandbox-off, so it runs only past
these gates; a lane that fails one keeps its committed set, and `ls` says why:
- the lane passes `worktree_problem`, and the repo sets no `extensions.worktreeConfig`;
- no filter has a `clean` or `process` command configured: status re-hashes a stat-dirty file
  through the filter the lane picks by its own `.gitattributes`;
- `GIT_COMMON_DIR` pins the config to the common dir; `GIT_OPTIONAL_LOCKS=0` leaves the index
  unwritten (no `index.lock` under the lane's own commit, no `post-index-change` hook); every
  inherited `GIT_*` is dropped; `core.fsmonitor=false`; and `--ignore-submodules=all`.

The last gate has a wider reason. A status that looks into a submodule runs a child status
there, which reads the submodule's own config, and a sandboxed session can write that config.
So every sandbox-off status in a checkout now skips submodule contents: `lane done`'s
`removable()` (`=all`, its submodule refusal stays), `handoff-check` and `delegation-ledger`'s
hook (`=dirty`, which still reports a moved gitlink), each with optional locks off and
`core.fsmonitor=false` (a relative fsmonitor command resolves inside the checkout; `done` sets
it for every git it runs), and the ledger's hook,
like `ls` and `done`, runs no status in a repo whose own config sets `extensions.worktreeConfig`
(`audit` names those runs unchecked). A configured filter driver (a program the user
installed, such as git-lfs) still runs on the files a checkout routes to it: turning it off
would make every file it tracks read as modified, so `done` would refuse every LFS lane. `ls`
alone skips the uncommitted read then, since it can afford to.

**`lane trial`.** Before a lane marks its PR ready, it runs
`lane trial --run "<suite>" --run "<suite>" ...`, sandboxed. It refuses to run anywhere else
(a plain shell): it deletes its scratch trees by path, which is safe only where the sandbox
bounds what a symlink swapped in for a tree could reach, and its suites inherit the
sandbox. Before it waits for the lock, it also refuses a bad link path, a link under another one,
and a link the lane lacks (step 3), and a config `trial-locks` entry its `locks` don't list or
that names `suite`.

1. It takes the `suite` lock for the whole run, after any locks the config's `trial-locks`
   names (`lane init --trial-locks quiet`), in order, under the one `--wait` (a lock taken
   late waits only for what is left, and the give-up says so). A repo whose gate
   holds a lock of its own for a quiet machine names it there, so the gate never runs beside a
   trial (capella-studio's `quiet` gate ran beside one at load 45.6 on 12 cores, 2026-10-26).
   Take a repo's own locks before `suite` wherever both are taken, as a trial does, or the two
   can deadlock. A trial run under an outer hold of one (`lane lock quiet -- lane trial ...`)
   runs under that hold. One name for every trial: a trial clears its
   lane's leftover trees under that lock, so a second trial under another lock could remove a
   live tree. Locks are re-entrant for descendants (`LANE_LOCKS_HELD`, keyed by repo), so a
   `--run` that wraps its suite in `lane lock suite` runs under the trial's hold instead of
   waiting on it forever. A trial itself refuses to start under a `suite` hold: its sweep would
   take the outer trial's tree for a leftover.
2. It builds the merge with no worktree: from the lane's HEAD, `git merge-tree --write-tree`
   merges the base, then each other live lane's head by id, and `git commit-tree` turns each
   clean result into a dangling commit (a fixed `lane-trial` identity, unsigned; no ref moves).
   Merge drivers stay off (`--attr-source=<empty tree>`, `core.attributesFile=/dev/null`): a
   `merge=union` in the lane's `.gitattributes` made a bare merge-tree call clean a merge GitHub
   refuses, which has no drivers. `<common>/info/attributes` still applies, since git has no
   switch for it. `--attr-source` needs git 2.43, since `merge-tree` could segfault on it in
   2.41 and 2.42: on an older git the trial warns that the drivers still apply.
   When the lane's STATUS.md, else the base's (a lane that branched before the line), names the
   lead's branch (its `Lead branch:` line) and that branch holds one, every commit the trial
   merges or tries (this lane's HEAD, the base, each lane's head) first gets the lead branch's
   STATUS.md, as a carry would make it, and the report says so: after the merge order changes,
   lanes carry the lead's notes from different lead heads, and those carries always conflict. A
   conflict with the base aborts ("merge origin/main into the lane first"), except such a clash
   of carries in STATUS.md. A lane that conflicts is skipped, and the report says whose conflict
   it is. Merges decide, in order. When the other lane conflicts with the base alone, it needs to
   merge the base before a trial can tell whether it conflicts with this lane: it is untried, not
   a failure, so it never fails the trial, and the report's last line names it (`lane trial: lane
   X untried (it conflicts with origin/main)`). This lane's ready goes ahead. Every other
   conflict fails the trial. Else, with no lane merged before it, or when
   it conflicts with the baseline (this lane's HEAD plus the base, which merges cleanly with
   it), it is this lane's. Else it is between that lane and lanes merged before it: the report
   names each of them it conflicts with by itself, or the merge of them all when none does
   alone, and the `lane trial <id>` that tries it with this lane alone. Not paths, since git
   conflicts by hunk, not by file (and names a renamed file by its new path); not a merge with
   this lane's HEAD, which may hold the base already and then conflicts wherever the base does.
   A lane behind the base that also conflicts with this lane gets the base's verdict only; its
   own trial, once it merges the base, finds the rest. Other lanes' uncommitted work isn't in
   the merge.
3. It checks the merge out in a fresh `mkdtemp` tree in the lane's `.lane-trial/`, named by
   repo key and lane id (`<lane>/.lane-trial/lane-trial-<key>-<id>-XXXXXXXX/tree`), never under
   the temp dir: the sandbox's temp root is a policy root, where some suites fail on any tree
   (SandboxReality, the subagent-policy cases). The first trial makes `.lane-trial/` with a
   `.gitignore` of `*` in it, so neither it nor the trees show in the lane's git status; a
   symlink there is refused. The lead notes' scratch index stays in the temp dir, since no suite
   runs there. The tree is no registered worktree: Claude Code 2.1.326's sandbox mounts
   `<common>/worktrees` read-only but for the session's own entry, so a sandboxed
   `git worktree add` fails in every lane (no lane could run a trial from 2026-11-13 until
   lane trial-fix). Its git dir sits beside it (`.../XXXXXXXX/git`, which `tree/.git` names) and
   holds its HEAD and index and a `commondir` file naming the shared common dir
   (gitrepository-layout(5)), so git in the tree sees the repo's objects, refs and config as a
   linked worktree does, and `lane` there finds the repo and its locks; `git worktree list`
   never shows it. gc in the repo can't see the tree's HEAD, so a gc that prunes dangling
   objects (past `gc.pruneExpire`, 2 weeks by default, or at once with `now`) takes the trial's
   commit: a run fails on a bad object, and a `--keep` tree older than the grace reads
   `bad object HEAD` (probed on git 2.43, 2026-11-17). A repo whose refs are in reftable
   (`extensions.refStorage`) keeps a tree's HEAD in a reftable stack, which this git dir lacks, so
   the trial refuses it up front (not probed: git 2.43 has no reftable). The tree then gets set up as the
   lane's own tests ran: the lane's gitignored files
   that its `.worktreeinclude` matches are copied in (from the lane, not main, so the suites see
   the lane's copies; git's names are read with `-z`, so a non-ASCII name is never quoted), and
   each path the config's `trial-link` (`lane init --trial-link node_modules,.venv`) or a
   `--link PATH` names is symlinked to the lane's own, by absolute path, unless the tree tracks
   that path. The links go in first, and no included file under a link is copied (the link
   brings it): a copy would make the link's dir and block it. Link paths are checked like
   `.worktreeinclude` entries (relative, no `..`). One under another is refused (the tree would
   make the outer path a dir for the inner link). One the lane lacks is refused too: unlinked, a
   suite that can't load fails alike on both runs, which says nothing of the merge (step 5
   sends it to be compared by hand). A conflict line's "try it with this lane alone"
   command carries the run's `--link`s for the same reason. A link is
   no copy: a suite that writes through it writes the lane's files. Then each `--run` runs there
   as `sh -c`,
   streaming its output. One `--run` per suite: a chained `a && b` stops at the first failure,
   and `a; b` reports only the last exit.
4. A suite fails when it exits non-zero or prints a failing test id (unittest's `FAIL:` and
   `ERROR:` lines, pytest's `FAILED` and `ERROR`, never unittest's `FAILED (failures=N)`
   summary, and TAP's `not ok <n> - <name>` at any indent, which `node --test` prints into a
   pipe, as `not ok - <parent> > <name>`: no number, since a lane that adds a test shifts the
   numbers, and the names of the subtests that enclose it (node's `# Subtest:` lines at smaller
   indents), so two tests of one name under different parents stay apart; plain TAP with no
   Subtest lines gives `not ok - <name>`; a `# TODO` or `# SKIP` directive is no failure),
   whatever its exit code.
5. A failed suite reruns on the baseline (HEAD plus the base alone), in a tree at the same path
   set up the same way, so ids that embed the path match. It passes only when every id it
   failed on the merge also fails there and its exit is no worse (non-zero on the merge but zero
   on the baseline, or a signal on the merge only, is the merge's). A failure with no id to
   compare fails, to be judged by hand, even one that printed no id on either run and exits
   alike on both: a suite that never ran (a directory as the `--run`, exit 126 on both; a
   runner missing a required flag, exit 2 on both) fails alike too, and a gate that can't vouch
   for a suite mustn't pass it (lane sp-gaps, 2026-10-25). So does a run whose output was cut
   (a process it started kept the pipe 10 s past its exit).
6. It exits 0 with no failing conflict and no failure of the merge's own, 1 otherwise, and 75
   when `--wait` runs out. When no other lane's work merges (none live, all already in, or all
   conflicting), the suites still run once, on this lane's HEAD plus the base; that tree is the
   baseline, so nothing reruns, and any failing suite exits 1 (`FAILED: N suite(s) fail on lane
   <id> plus origin/main`). A conflicted file whose name isn't UTF-8 stops the trial at once,
   naming the lane (or the base) it was merging: `lane trial <id> ...` with the other lanes'
   ids tries the rest.

Why the baseline: some tests fail on location alone. In a scratch tree of origin/main under the
temp dir (2026-10-18) tests/lanes and tests/pass passed. tests/setup failed three SandboxReality
subtests, since the sandbox protects only the checkouts it was started for; that test now skips
a checkout under the temp dir or a `.lane-trial/` dir. tests/delegation failed 12
subagent-policy cases, since the policy allows temp paths before it checks protected roots; the
tree left the temp dir (2026-10-24, lane trial-fix) so those no longer fail. The baseline stays
for the rest: it keeps working when a future test turns out to depend on its location, and it
tells a failure the base already has from the merge's.

Its limits: a test failing in both runs for different reasons hides a real break; a runner
with another output format is compared by hand whenever it fails, so a suite already broken
on the base fails every trial until it is fixed or left out of the `--run`s; a flaky test failing only on the merge reads as the
merge's. The number of tests run is never compared, so a fail-fast flag (pytest `-x`, unittest
`-f`) can stop both runs at a shared failure before the test the merge broke, and a merge that
drops a test package from discovery passes unseen. Node resolves a bare `require` up the parent
dirs, so a tree in `.lane-trial/` without the link still finds the lane's `node_modules`; the
link makes it the tree's own path, which tools that read `./node_modules` (its `.bin`) need. And
a trial killed partway (the Bash cap, a respawn) leaves its dir behind, which the next trial of
the lane deletes (in `.lane-trial/`, and in the temp dir an older `lane` used). An older `lane`
registered its trees as worktrees, and a registration the sandbox mounted can't be removed
sandboxed, so the next trial deletes such a tree's files and names its registration, which
stays, harmless, until `lane done` clears it; never a blanket `git worktree prune`. Neither that
message nor `--keep`'s offers a by-path `git worktree remove --force`: git resolves the path,
so a symlink swapped in for the tree points it at whatever worktree the link names, and it
deletes that worktree whole (probed on git 2.43, 2026-10-24). `lane done` clears such a
registration, which removing the lane would otherwise leave stale. It runs sandbox-off, and a
process the lane left could swap the tree for a symlink to another lane, so it never removes a
tree by its path: it finds the admin dirs under `<common>/worktrees/` (real dirs, not links)
whose `gitdir` file reads, as text, a tree with this lane's trial name in the lane's
`.lane-trial/` or in a temp dir an older `lane` used, and removes just those dirs, each by name
under its parent opened with `O_NOFOLLOW` (sandboxed Bash can write the common dir), once the
lane's files are gone (`done` removes them itself, below), or at once when the lane was removed
by hand. One it can't remove it names as left in place, with no path to remove by hand: run
sandbox-off, that would follow whatever link made the removal fail. No message of `lane` ever
offers a by-path removal that can recurse or follow a link (a test pins it); the one removal
it names, `unlink` for a `.lane-trial` that is a symlink, does neither. The older `lane` added
its trees with `worktree.useRelativePaths=false`, so that text is always an absolute path.

## Parked lanes (lane park, 2026-10-29)

Finished lanes waited hours for their merge turn (5.4 h and 5.6 h on 2026-10-28) while each held
a cap slot, a Claude session and its dev servers. `lane park <id>` ends the lane's sessions and
frees its cap slot, keeping its worktree, branch, record and claims. `lane open <id>` unparks
it. A lane that only waits its turn sends the lead `park me`, and the lead parks it without
asking Hayden, since `open` undoes it. A lane with a next item to plan never parks ("Using the
merge wait").

**Where the flag lives.** In the state dir, beside `done`'s proof:
`<repo>-<hash>.parked/<id>.json`, holding the lane's id, created stamp, path and when it was
parked. Hayden picked the state dir over a lane.json field (2026-10-29): only bare commands
write the state dir, so no lane's sandboxed Bash can park itself out of the cap or unpark
another lane. A flag whose id, created stamp or path doesn't match the record, or that won't
read, counts as not parked, so a bad flag fails toward the lane holding its slot. `done`
removes it with the proof.

**Who holds a slot.** A live lane (its worktree exists) holds one unless it is parked with no
session in it. A session someone starts in a parked lane by hand (`cd <lane> && claude`) holds
the slot again, so the count never trusts the flag alone; with session liveness unknown, a
parked lane holds its slot too. `lane new` refuses at the cap, counted this way.

**The over-cap rule.** `lane open` of a parked lane refuses while the other slot holders already
pass the cap, and at the cap it opens and says `lane X is over the cap of N by one: to merge
main and its PR` (Hayden's pick: a parked lane may unpark over a full cap to merge, at most one
lane over at a time). It clears the flag only once `tmux new-window` succeeds. `open --print`
refuses a parked lane, since it would start a session the flag doesn't know of. One hold of
the lanes lock spans the cap check, `tmux new-window` and the flag's removal, so a second
`open` of a parked lane waits and then counts the first as holding its slot; a second
`open` of the same lane finds its flag gone under the lock and refuses (the first one's claude
may not have written its session file yet). `open` of a
lane that isn't parked has no cap check, as before.

**The gates.** Every one runs before any signal, in this order: the record (not stale,
`setup-failed` or `closing`), `lead_only` (a lane can't park itself: the command would end the
session that runs it), already parked with no session (which needs the session files, so it
comes after `lead_only`'s sandbox check), `done`'s git hardening, the tripwire check (LR4) and
its `extensions.worktreeConfig` refusal, a clean tree, HEAD pushed (an ancestor of the commit the
remote's own `refs/heads/<branch>` is at, asked with `ls-remote` and fetched, never the
remote-tracking ref a lane can plant, and with replace refs and grafts off; or of the base's
commit, the same way, for a lane whose PR merged with nothing new since), or an open PR whose head is
HEAD or a local commit HEAD is an ancestor of (a PR at any other commit refuses: HEAD's work
would sit outside it), `handoff-check --gate` (not `--closing`, so a
`Keep open:` lane parks; not the plain check, so a lane parks right after a `/pass`, whose new
session started after the handoff it carries), no live session that came after the record's
last write (its session file or its first input is later) and took input since besides its
launch prompt (the one `lane open` or a `/pass` starts it with, matched exactly, passes only as
the transcript's first and only input), or replied with
a Waiting on you line since (`launch_gate`, Hayden's picks 2026-12-12; a custom prompt or a
session started by hand refuses; a resumed session's inputs from before the write don't count;
a session file or transcript that can't be read refuses), no `handoff?` (gh unavailable fails closed), no lock the lane holds
(each config lock and `suite`), no install hold, no busy session, then `done`'s survey and
self-guard. The gates take a while (a fetch, gh, handoff-check), so the session statuses are
read again from the session files the survey reads, and `launch_gate` runs again on them: a session that went busy, or one waiting on
a permission dialog or a question, refuses (every other gate can pass mid-turn, and the SIGTERM
would cut the turn off or lose the question). A parked lane with a session in it reruns them
all. The pushed, lock and busy gates guard a cooperative lane against mistakes: the lane's own
sandbox can still defeat the pushed gate (move its work to another branch and reset), which is
acceptable, since the worktree and branch are kept, so nothing is lost, and the flag itself
can't be forged.

**Ending.** The same `save_proof`, `end_lane` and open-sessions sweep as `done`, with the verb
passed in so a refusal says `rerun lane park X`. There is no `closing` state. A session that
`open` starts between the survey and `end_lane`'s final look shows up there, which refuses the
park and leaves the lane unparked. One that starts after the final look runs in a lane that
ends up parked; it holds the slot all the same (a parked lane with a session holds one), and
the board shows it `parked` with a live session. The open-sessions sweep runs once something
was ended, or once the final look passed with nothing to end: a refused park that ended nothing
keeps every restore entry. On success, under the lanes lock, the flag is written and the proof
removed.

**`lane park --self`** (PR 3c-1, 2026-12-11). A lane parks itself when the lead's message asks,
so the lead needs no turn for it. It runs bare from the lane's worktree. `lead_only` would
refuse it there, so it has its own checks: the cwd is in the lane's worktree by git's own link,
an id (if given) is the lane's own, and the nearest Claude session above it is that lane's
session (its session file's cwd in the lane, proven a lane session by the same survey). Main,
another lane and a run with no session above refuse, and so does a run whose session sits
under anything the park would end (another session of the lane whose Bash started it, say):
that SIGTERM would end the run before its flag, so it refuses before any signal rather than
leave that session running in a parked lane. The gates are park's, with that session
left out of the busy and waiting checks (it is mid-turn, running the park) and out of
`launch_gate`, which still weighs the lane's other sessions, before the survey and after it; its
refusal asks for the other session's work in the record (ending that session instead lights `handoff?` on the rerun, once its SessionEnd stamps the end). The order differs
from the lead's park, because the calling session's end also ends the command: every other
process of the lane ends first (`end_lane`, sparing the calling session's tree and its pane
shell, if any), then the flag is written under the lanes lock, the ledger is published (main()'s
publish would never run), the parked line is printed, and last the calling session gets its
SIGTERM. A refusal before the flag leaves the lane unparked, as the lead's park does. A pane
shell above the session stays open, and its proof stays in the `.closing` record (`end_lane`'s
second round, which rewrites that record, keeps it), so a later `lane done` ends it.

**The board.** A parked lane shows `parked` and never `orphan`; `--json` rows carry `parked`
(the stamp, or null), `base_overlaps` (every file the lane changes that main has changed since
the lane last merged it, which lights `main-touched`; the `main:` line names up to five) and
`merges` (the merge times of the lane's merged PRs, or null when gh can't list them; `handoff?`
and the install line's `overdue` read them). With a lane parked or the cap passed, a `cap: N of
M slots held (K parked)` line follows, with `, X over` past the cap. It counts the same records
as `new`, twins included, by the same rule. The lead sends a parked lane no "main moved"
message, since no session reads it: at the lane's turn the lead runs `lane open <id>` first
(Merge turns). `lane trial` keeps merging parked lanes, which are live and will merge.

**Idle lanes.** Lane sessions went idle with nothing to wake them (2026-11-08/09): turns ended
mid-plan after a commit with no question, a finished lane never sent `park me`, and a lane kept
its waits on Hayden only in chat, so `lane asks` showed none. Three parts answer it, all lane
sessions only:

- **The stop-check hook** (`hooks/stop_check.py`, on Stop) blocks a turn's end once when it ends
  with nothing to wait on, in a session launched in a lane (the transcript's first cwd: a
  Bash `cd` into a lane doesn't make the lead one). A stop passes on a line opening "Waiting on" or "Waiting for" that the reply doesn't only
  quote (a Waiting on you list, or `Waiting on <who>: <what>`), a waited-on background task (subagent,
  shell, workflow, cloud session, teammate), a message to the lead or a lane (`uds:`), a pass,
  plan mode, or a turn Hayden's own typed prompt started without approving a plan in it (he
  reads that reply first; the prompts pass-respawn and `lane open` type don't count as his).
  Its rules are in the module's docstring. Two blocking Stop hooks both reach the model, so it
  sits beside context-watch and watch-guard with no ordering. Its block never holds `lane done`
  by itself (Stop-hook feedback is no turn to the turn gate), but a reply it draws after a merged
  lane's record write could, and the gate's refusal path recovers it (the lead messages the
  lane, which finishes and resends `merged #N`). A post-merge bullet in the reason was tried
  and dropped (Hayden's pick, 2026-11-17): three review rounds each found a new case its
  wording got wrong, two of them a wait line where `merged #N` was still owed, which deadlocks
  against the lead and hides from `stalled`, where the refusal is loud. Its Waiting on you heading is built on
  `lanelib.HAYDEN_WAIT_HEAD` and read on `\n`-split lines through `lanelib.unquote_heads`, as
  the turn gate reads them, so the two never disagree on a line. At every lane Stop, a continued
  one too, it writes `stop-check/<session>.json` in the state dir: its verdict (`why`, before
  block-once), the last reply's Waiting on you items and the prompt it last blocked. The next
  two parts read only that record, so the hook, the flag and the list never disagree on what a
  lane waits for.
- **The board's `stalled` and `unanswered` flags**: `stalled` is an idle lane whose sessions'
  last Stops the hook found with nothing to wait on (`why` is `block`), with a Next step, no
  Asks, no open Tray item the lane stops for, and not only waiting its merge turn; no record, gh
  down, or a Tray that can't be read is not stalled.
  `unanswered` is an idle session whose transcript ends on an unanswered prompt. A compaction
  summary at the end is no prompt: Claude Code compacts idle sessions itself ("Compacted while
  idle").
- **`lane asks`'s chat waits**: the Waiting on you items the hook recorded for the lane's
  newest session that `lane.json` doesn't mark ended and that Claude Code's own records place
  in the lane (`lane.json`'s `sessions[]`, which sandboxed Bash can write, proves nothing). It
  reads files only, so it runs sandboxed and can't see whether that session still runs: a
  session killed before its SessionEnd keeps its list showing until a newer one stops. A Stop
  with no reply text keeps the same prompt's earlier list.
- **With the Tray on** (docs/tray.md), `lane asks` lists each lane's open steps and values from
  the Tray's store after the record's Asks, and the lead's last. It leaves out notes the lane
  doesn't stop for, what Hayden ticked or answered already, and a chat entry that names only items
  it has listed or he has dealt with. A guide is one line, left out while nothing on it is his to do,
  and a step of it has a line only where the lane stops for that step. A store that can't be read
  gives a warning, and the other two sources still show. The record's Asks holds no copy of an
  item: a copy would go stale each time an item closes. The stop-check hook's reason and the
  lane-identity text each say one thing more, only where the switch is on.

A replay over 30 days of lane transcripts (6463 stops, 143 lanes) would have blocked 4.3% of
stops. Of 60 sampled blocks, the false ones were fair waits on someone other than Hayden, which no
phrase match told from a stall, so lanes are taught the `Waiting on <who>:` line at session start
(the lane-identity text) and in the block's reason. Known limits: a lane that writes a wait line
instead of working passes; a lead that ran `cd` into a lane and then /clear starts a
transcript there and reads as that lane (to the lane-identity hook too); the `stalled` check
reads "waiting its merge turn" from local refs (an open PR whose
head the remote-tracking ref holds), so a push from elsewhere shows only after a fetch.

## Merge turns (lane lanes-turn, 2026-11-07)

Two failures came from a lane not knowing where it stood in the merge order. Lanes merged main
after every "main moved" message while they waited (another repo, 2026-10-25), and each merge
reran their checks and lit `handoff?`. A lane sat idle about 50 minutes because its lead never
told it its turn had come (another repo, 2026-11-03). So only the lane next in merge order merges
main, and the lead tells that lane when its turn comes (`skills/lanes/SKILL.md`, The lead, steps 6
and 7.6).

**The `main-touched` flag.** One case can't wait for the turn: main changed a file the lane
changes, so a conflict is growing. `lane ls` flags that lane and names the files:

```
main: changed hooks/stop-ring.sh, which lane lanes-turn changes too: merge origin/main now
```

The check intersects the lane's changed files (the `overlap` flag's set, uncommitted work
included) with the three-dot diff from the lane to the base, so only main's commits since the
lane last merged it count. It runs on each `ls`, and nothing is stored. `rebase` still lights
whenever a lane is behind, but now means "merge at your turn". STATUS.md is left out, because a
carry takes the lead's copy whole.

The test is per file, not per conflict. A change elsewhere in the same file flags the lane, which
costs one merge that wasn't needed. A change in another file that breaks the lane isn't flagged:
`lane trial`, which merges origin/main onto the lane, finds it before ready.

**A parked lane.** Hayden's pick: the lead runs `lane open <id>` at the lane's turn with no ask,
since a message reaches no session. The lane opens in plan mode, so it stops for his plan approval
before it merges. In a `--plan-start` repo its plan may start by itself; the merge still asks him. A parked lane flagged `main-touched` but not next stays parked until its turn
(Hayden's pick, 2026-11-07): reopening it early would take the one over-cap slot another lane's
turn may need.

## Using the merge wait (lane plan-wait, 2026-12-01)

A `Keep open:` lane that finished its PR sent `park me` and sat idle until its merge turn. Its next
PR was planned only after the merge, the lead's "#N chain done: run /pass" and a fresh session, so
Hayden's plan approval and the whole build sat on the critical path. In another repo two lanes
waited about 20 hours on chain-done messages lost when the lead compacted. Hayden's picks
(2026-12-01; the first two relayed from that repo's lead through lane gh-asks):

1. Once its PR only waits its merge turn, a lane whose Next names a next item plans it in plan
   mode at once, and Hayden approves during the wait.
2. After approval it may also build the item during the wait, but only while the work changes no
   file the queued PR changes; otherwise it stops until the merge.
3. It builds in a second checkout inside the lane, never by switching the lane's folder.
4. It passes itself after the merge: in dotclaude once its install hold is released, elsewhere
   on the merge (plus the repo's deploy check where it deploys). The lead's chain-done message
   is gone.
5. The session-start line and stop-check's reason say so.

Rejected: building the next branch in the lane's own folder during the wait (switch in place).
`lane ls`, `lane trial`, the overlap and `main-touched` checks, `park` and `done` all read the
branch the lane's folder has checked out (`lane_head`), and the install links point into that
folder, so a switch would make the board, trials and the install describe the next item while the
queued PR still waits. Also rejected: leaving it as it was.

**Costs.** A planning or building lane keeps its cap slot: a park ends the session, and the
approval marker must be dated within the session that passes (handoff-check's approval check), so
the session that got the approval is the one that hands off and passes. A merge turn that comes
before the approval merges as usual, with the plan ask still open.

**The second checkout.** `lane next start <b>` builds `<lane>/.lane-next/` as `lane trial` builds
its trees: `tree/` holds the files and `git/` its own HEAD and index, naming the shared common dir
in a `commondir` file (gitrepository-layout(5)). A commit there moves `refs/heads/<b>` in the
shared repo directly. A nested `git worktree add` can't run sandboxed, since the sandbox mounts
`.git/worktrees` read-only apart from the session's own entry. The approved plan first used a
shared clone (`git clone --shared`); a probe (2026-12-01) showed its branch had to be pushed back
into the repo and the clone couldn't be removed sandboxed (the sandbox mounts a nested repo's
`.git/config` and `.git/hooks` read-only). The trial's form needs neither: a probe committed there
and removed it, all sandboxed, and the lane's `git status` and `git worktree list` stayed clean.
Its own `.gitignore` of `*` hides it from the lane's status.

**No GitHub in start.** Every `lane next` verb runs sandboxed, where gh can't run, so `start`
can't ask which PRs used a name, as `lane new` does. Hayden's pick (2026-12-01): `start` refuses a
HEAD that isn't pushed and a name that is already a local or origin branch, and the lane runs a
bare `gh pr list --head <b> --state all` first. Rejected: a bare `lane next name` that writes a
stamp in the state dir (a new sandbox-off command), and a bare `start` (it would check out
sandbox-off from the shared git dir, which every lane can write: LR7's risk).

**Losing nothing.** `lane done` refuses a lane while `.lane-next` holds a file, by its files alone,
with no git run on lane-written files outside the sandbox: its `.gitignore` hides it from the
status `done` checks, so the worktree remove would delete it. `handoff-check` fails on a record
that doesn't name `.lane-next` and its branch, so a fresh session knows to adopt it. It runs no git
there: `lane park` and pass-respawn run it outside the sandbox, and git in that tree takes its
config from a git dir the lane writes. Review found two ways in (a repointed `commondir`, a
`config.worktree` hiding the extension that reads it), and since nothing loses work without the
check (`done` refuses on its files, `adopt` and `drop` refuse uncommitted work, sandboxed), the
status went rather than a third guard. `lane next drop` removes a clean one and keeps the
branch. A removal (by `drop` or `adopt`) writes a `removing` mark into `.lane-next` before its
first delete and takes it out last, and gives itself write on read-only dirs (a Go module cache
is 0555). A removal cut short anyway (a kill, a file it can't delete) leaves the mark: every
other `lane next` verb, `lane done` and `handoff-check` then point to `lane next drop`, which
finishes it with no clean check, since that check passed before the first delete (review round 5,
Hayden's pick, 2026-12-01). A dir broken by hand, with no mark, still refuses. `drop` and `adopt`
also refuse over files git status doesn't show (S3 below, "Files a clean status doesn't show").

**An empty `.lane-next` is none** (Hayden's pick, 2026-12-26, which replaces the part of his
2026-12-01 pick that read one as a removal cut short). It holds no work, and the Bash sandbox
makes one: when a session's settings change while its cwd is in the checkout, Claude Code adds the
checkout to that session's protected paths, and each later sandboxed command of the session makes
an empty `.lane-next` again, or one holding stubs, until the session ends. `lanelib.next_gone`
decides: a dir with no file but the sandbox's stubs (a `/dev/null` device, or the empty read-only
file a mount leaves on the disk) is no checkout. What the sandbox holds mounted can't be deleted
from inside it either, so a removal that ends with only such files left replaces its `removing`
mark with a `removed` one naming them, and they count as none too. Any other file there, one
written since included, makes it a checkout again. `lane next start` clears what is left, and
where the session's sandbox still holds it, says to start from a new session. Rejected: telling the
sandbox's dir from a real empty one (from outside the sandbox both look the same), and keeping
the refusal with a message to rerun outside the sandbox.

**The overlap rule.** `lane next check` intersects the queued PR's files (the three-dot diff from
the base) with the next work's (committed, staged, changed and untracked, from the base it
started at). A file in both means a review fix on the queued PR would conflict, so the lane
commits what it has and stops building until the merge. After the merge, `lane next adopt`
switches the lane to `<b>`, merges the base into it and removes `.lane-next`.

**Adopting past the sandbox's read-only paths** (lane next-adopt, 2026-12-04). Another repo's lane
reported an adopt that switched the lane while the sandbox held 7 tracked files read-only
(`.claude/skills` and that repo's `denyWrite` guard scripts). git's `switch` exits 0 when a write
fails partway (checkout ignores unpack_trees' write errors), so HEAD and the index moved, the
files kept the old blobs, `.lane-next` was removed, and the merge stopped on "fatal: read-tree
failed". A test with a 0555 dir showed worse: when only the switch is blocked, adopt reported
success with the file stale.

Now adopt moves the lane directly when it can (Hayden's pick, 2026-12-04, from review round 2):
when `<b>` holds the base, when the base holds `<b>` (a fast-forward), or when
`git merge-tree --write-tree` merges the two with no conflict. It writes the merge commit into
the object store first (`commit-tree`, with git merge's own message), then moves the lane's
files from HEAD straight to the result (`read-tree -m -u`), points `<b>` at it (`update-ref`,
refused if `<b>` moved meanwhile) and HEAD at `<b>`. That writes only the files that differ
between the queued branch and the result, so a read-only file the queued PR changed and the
merge keeps is never touched; a switch would put the base's old copy back and the merge bring
the new one again. It reads the base's commit once, so a sibling's fetch meanwhile can't give
the merge commit a parent its tree lacks. It follows git merge where the lane's config asks:
`merge.ff=false` (in any spelling git reads as false, the last value it can read winning) makes
a merge commit in place of a fast-forward, `merge.ff=only` refuses one,
`commit.gpgSign` signs it (`commit-tree` reads no such setting, so adopt passes `-S`), and
ORIG_HEAD names the branch's old tip. It runs no merge hooks and ignores `merge.log`. Once `<b>`
has moved and the lane's files match it, `.lane-next` goes, since its index still holds the old
tip. A rebase repo fast-forwards a branch with no commits of its own the same way, pushed or not.
adopt's own switch and read-tree pass `--no-recurse-submodules`. Every command it names for
Hayden's terminal starts `git -C <lane>` and names each path as `:(literal)<path>`, so a path is
read as a name (not `--literal-pathspecs`, which git passes on to the command's hooks). A conflicted merge, and a
rebase, keep the switch first and the merge or rebase after it.

Before writing anything, adopt lists every path it would write, from git alone: the move's diff,
or the switch's diff plus the diff to merge-tree's result (conflict markers included), or for a
rebase the diff to the base plus each replayed commit's paths. It reads the branch as
`refs/heads/<b>`, since a tag of that name (any lane's sandbox can make one) would otherwise win.
It refuses, with nothing changed, when any of those paths can't be written here. It walks each
path one name at a time without following links, as git does: a dir git creates in must pass
`access(W_OK)`; an entry git deletes must be no device, no mount point and on no read-only mount
(statvfs's `ST_RDONLY`), in a dir that passes `access(W_OK)`. Those rules come from a probe in
the sandbox (Linux): a protected path the lane lacks is a `/dev/null` mount (a char device, a
mount point, `access(W_OK)` true), and one it has is a read-only bind (`ST_RDONLY`,
`access(W_OK)` false).

The refusal names the paths and hands the rest to Hayden, in his own terminal: `lane next drop`
in the lane first (the checkout is clean, and its branch hasn't moved yet), then the printed
`git diff` to read, then `git -C <lane> switch <b>` and the merge or rebase. Those commands name
full refs (`refs/remotes/origin/main`), because they run outside the sandbox, where a planted
tag named `origin/main` would otherwise be what gets merged. Hayden's pick (2026-12-04): no
sandbox-off adopt, since its bytes would come from the shared objects and refs any lane's sandbox
can write and land in exactly the files whose hooks run outside the sandbox at the next session
(LR7's risk, as for `start` above).

The checks can miss a write (macOS's sandbox may deny one these reads allow, unmeasured), so
adopt also checks the result. A direct move that `read-tree` stops partway left the index on
HEAD, so adopt puts HEAD's files back (`read-tree --reset -u HEAD`, lossless since the lane was
clean) and deletes what the result added (never an ignored file that was there before), then
refuses as above. A move whose `symbolic-ref` fails after `<b>` moved puts `<b>` back first, and
names the `git update-ref` that does it when that fails too.

Before its first write, a direct move or a switch puts a mark in `.lane-next` (`adopting`: which
of the two, `<b>`'s old tip, the commit the lane goes to, the lane's branch and commit, and the
base's commit). It is written whole (a temp file renamed over), and adopt refuses a detached lane
first, since the mark names the lane's branch. Between a move and `.lane-next`'s removal,
`.lane-next`'s index holds the old tip while `<b>` names the merge, so its status shows the
merge's reverse, which must never be committed. With the mark there, `lane next drop` and `lane
next check` refuse, and a rerun of adopt reads the mark, not the base as it reads now (a fetch
may have moved it):

- `<b>` and the lane at the move's or switch's end, or past it on commits made in the lane: it
  removes `.lane-next` (after a switch it goes on to the merge or rebase of the base the mark
  names);
- read-tree and the branch move finished but HEAD wasn't pointed: it points it;
- `<b>` never moved: it undoes the paths the adopt writes (those that differ between HEAD and
  the target) and starts over. A file there holding neither commit's content (git's write cut
  mid-file, or the lane's edit since) is first copied to `.lane/artifacts/adopt-kept-<time>/`
  and named. A change anywhere else is the lane's own: it refuses, naming a `git stash push`
  of just those paths;
- a lock file a killed git left (the lane's index or HEADs, or `<b>`'s ref): it names it.

Before it finishes, work in `.lane-next/tree`, a lane index unlike HEAD (a commit made in
`.lane-next` after the move carries the merge's reverse) and the lane's own edits each refuse,
naming the paths; a file still at the old commit's content (absent where that commit lacks the
path, a dir where it has a tree, a link by its target, a file hashed under that commit's own
`.gitattributes`) is named as old, with the `git restore` that heals it. Submodule checkouts
don't count: git never moves them on a switch (`git submodule update` does). A file left where
the index has a submodule does count. Every restore adopt names passes
`--no-recurse-submodules` (with `submodule.recurse` set, a restore force-moves a submodule's
checkout, losing its uncommitted work), and names first, to move out of the lane, a dir where the
restore's source has a file or nothing: the restore deletes such a dir with all it holds, a
repository or the lane's untracked files included, which `git status` may not even list. A
commit made since that puts an old file back (its mode too), undoing `<b>`'s change, refuses too,
naming the restore from the adopt's result: the move's commit, or after a switch `<b>`'s tip until
the base is merged in, then the merge of the newest base the lane holds (it may be newer than the
one adopt read), so a base merge made by hand passes. A path that merge leaves conflicted is
judged against `<b>`'s tip: a resolution to exactly the old file refuses, asking for the conflict
to be resolved again. When the lane already holds the base (a merge made by hand), adopt merges
or rebases nothing, since a rebase would flatten that merge. Anything else refuses, naming no commit. After a switch or a move, adopt also checks that the tree matches
HEAD before it removes `.lane-next` or merges: when it doesn't,
it stops there with the mark kept, names the `git restore --no-recurse-submodules --source=HEAD
--worktree` that heals
the stale paths, and a rerun goes on once they are healed. The check reads the files the branch
drops too: git only warns when it can't delete one, and leaves it untracked (other untracked
files don't count, since an ignore rule the queued PR added is missing from `<b>` until the
merge). An adopt with no `.lane-next` names the merge or rebase that finishes one stopped after
its switch. `lane next start`
writes only under `.lane-next/tree`, where the sandbox mounts nothing at first, and removes the dir when
any of its git steps fails; `drop` only removes `.lane-next`, and finishes a removal cut short.

**Rebase on adopt.** `lane init --next-rebase` (Hayden's pick, 2026-12-04, for repos whose
CLAUDE.md wants linear history) stores `next_rebase` in the lanes config, which no lane's sandbox
can write, and adopt then rebases `<b>` onto the base instead of merging the base in;
`--no-next-rebase` turns it off. A `<b>` already on the remote refuses, since rebasing it would
need a force push. A rebase stopped on a conflict is left for the lane to resolve and `git rebase
--continue`.

**The self-pass.** `lane next wait-release` runs sandboxed (a probe read the install links
there), as background Bash under its 2-hour cap. It polls until no installed link points into a
lane, this one or another (`install-state.py`'s holders, which the board's `install: held by` line reads) and, where
installed links read the main checkout, that checkout's HEAD holds the queued PR's merge and
setup.sh has installed from it since. The last two came from review: a lane holding no install
would otherwise pass before the lead's sync-main, or between it and the reinstall, onto old files
(a new hook or skill unlinked, settings.json not merged). setup.sh makes every link anew, so the
newest managed link's own mtime (`install-state.py`'s `installed_at`) dates the install (the
newest: a leftover link setup.sh no longer makes keeps its old mtime for good); it must
be no older than the first commit on the main checkout's first-parent line that holds the merge
(the sync), since the lead commits its backlog line after the reinstall, and nothing may hold
`install.lock` (mid-run, the newest link says nothing yet; a `lane done` checking the links holds
it too). It looks before the link reads and again after them, since a run that takes the lock in
between may have remade only some links when the mtime is read; free after the reads means that
run has finished. The look is a shared, non-blocking flock, which works sandboxed. Limit: where
`flock` is missing (macOS without Homebrew's, git-bash) setup.sh runs unlocked, so the look can't
see a run there. A look that fails counts as not yet. With no lead, nobody runs the chain: after a second timeout, or when no lead answers,
the lane tells Hayden and stops. "Holds the merge" means an ancestor, or a merge of the lane's HEAD into it that
changes nothing (a squash or rebase merge); `lane next adopt` uses the same test, and takes
`--merged` for a squash merge whose lines main has changed since.

All of that applies only in a repo that installs from its checkout, as `install_mode` judges it
for sync-main: a dotclaude checkout (read from the lane's root too, since a sync-main's checkout
briefly unlinks `setup.sh` or `install-state.py` in main), or one with an installed link (or
`~/.tmux.conf` block line) into its main checkout, a lane, a registered worktree or its lanes
root, and any repo it can't judge. Any other repo exits 0 at once (lane wait-scope, 2026-12-12),
and `lane ls` there shows no `install: held by` line. Before that, a Sapphire lane's wait timed
out at 7000 s on a dotclaude lane's hold, and Sapphire's board named it: `holders` counts any
dotclaude checkout's lane for every repo, which setup.sh needs to refuse a stray clone, and the
`install.lock` look read dotclaude's lock whatever the repo. Limit: a repo other than dotclaude
that does install from its checkout still waits on, and shows, another clone's hold; the wait's
message and the board line then name why it counts as installing. Such a repo waits for the sync
but not the reinstall: `installed_at` dates only setup.sh's links, and no setup.sh installs it.

## Plans that start without a click (lane plans-start, 2026-12-26)

Hayden accepts almost every lane plan, so the click is mostly a wait. In a repo with `lane init
--plan-start` on, a hook (`hooks/plan_start.py`) accepts such a plan in his place. It is off by
default.

**Hayden's picks** (2026-12-26):

1. Every lane plan starts by itself, and until he next types in that lane, a hook asks before a
   call that visibly writes outside this PC. His earlier boundary (2026-12-17) was to hold back any
   plan with a step that takes effect without a prompt. This replaces it: the prompt moved from
   the plan to the call.
2. A Sonnet reviewer reads the plan first, only when the plan has a saved research file.
3. The switch is per repo. dotclaude goes first, for about a week, and then the real number of
   prompts is compared with the forecast.

**What decides a start.** The conditions are in `skills/lanes/SKILL.md`, "Plans that start by
themselves". The hook answers Claude Code's PermissionRequest event with an allow, the plan
unchanged and auto mode (probed on 2.1.358). A PreToolUse allow won't do: without the input it is
ignored, and with it the session goes on in the default mode. On an error, a timeout or output that
won't parse, the dialog opens. A deny from another hook wins over the allow, and an `ask` rule on
`ExitPlanMode` keeps the dialog.

**What the model is told.** The tool's result reads "User has approved your plan" for a start and
for a click alike. A PostToolUse note tells the model and auto mode's classifier that Hayden hasn't
seen the plan. His screen shows that the plan started, with its two `Wants:` lines.

**The gate** is a PreToolUse hook on Bash, Monitor (which runs commands too), every connector tool,
`Artifact`, `RemoteTrigger`, `SendToProject` and, for one sent to the cloud, `Agent`. It parses the call first, then reads the transcript only for a call that writes
outside. Going back from the end, the first of these decides: a prompt he typed or a plan he
accepted closes the window, and any other accepted plan opens it, one whose row doesn't say who
accepted it included. The module's docstring lists what counts as an outside write. Run over the
last 30 days, as if each of 690 accepted plans had started by itself, it asks 262 times, on 82
plans. Most of those calls are connector writes.

**Who can write what decides:**

| Input | Who can write it | What a forged one gains |
|---|---|---|
| The transcript | Claude Code, not sandboxed Bash | It is all the gate reads besides the call, and an unreadable one asks |
| The switch, and the start's own record | in the state folder, not sandboxed Bash | Nothing by that route |
| `lane.json` | any sandboxed command of the repo | A start where the switch is on, with the gate on |
| The plan and its `## Start` section | the model | A start with a false section: the hook checks its form, not its truth |

Once a plan has started, only the transcript decides. Deleting `lane.json`, switching the repo's
setting off or leaving the lane's folder doesn't end the window. A transcript counts as unreadable
when its start is missing (a session's first turn has no parent), a result's call is missing, or a
crash left zeros in it. A plan call with no result yet counts as started. The gate answers `{}` for
a call that passes, so a gate that never ran, or printed something else, asks.

**Limits, accepted.** The aim is to catch accidents, not an attacker. The gate doesn't see what a
script file run with the sandbox off does, a program or an option that a variable holds, also when
the command itself sets it (`S="ssh h"; $S rm x`), unless a word beside it gives it away, a GET that
acts, such as a webhook's, a command that a container runs (`docker exec app curl ...`), a remote
machine that `docker context use` chose, or a spend the plan doesn't declare. A write to an address
that a variable holds asks, a local one too (`B=http://localhost:3000; curl -X POST "$B/x"`). The
hook sees that a reviewer ran, not what it said. Pushes and PR text stay under their own rules.
Nothing checks at a start that the gate is wired: with hooks turned off, `start` doesn't run either
and the dialog stays, and a test pins both lines of `settings.json`, but someone who removes the
gate's line alone by hand gets starts with no gate.

**Everything that reads an accepted plan** tells a start from a click by the row's
`permissionDecision.source` (`lanelib.plan_was_haydens`). A start still counts as input for `lane
done`, `park` and `handover`. It doesn't reset ask-check's window, the "Hayden said" script leaves
it out, and `handoff-check` fails an approval marker that rests on it. After a `/pass` with no
marker, the fresh session plans again and the gate opens again with that plan. For the comparison,
`hooks/improver_collect.py` counts the plans he clicked and those a hook started.

**Turning it off:** `lane init --no-plan-start` for a repo, or `"ExitPlanMode"` under
`permissions.ask` in the user settings for all of them.

## Bug reports from other repos (lane bug-route, 2026-10-18)

On 2026-10-18 a session in `~/code/karaoke` had a bug report for dotclaude's tooling (lane
pass-bg's) and no way to reach the lead. `lane addr` reads the repo from its cwd, so it refused
outside dotclaude, and a ListAgents name is a tab title that changes most turns. The report got
through only because Hayden said where to send it.

Hayden picked option A. `lane addr --repo PATH` looks in the lanes repo whose main checkout
holds PATH instead of the cwd's, from any dir. One line in the global CLAUDE.md sends a
dotclaude bug met in any other repo to what `lane addr --repo ~/dotclaude lead` prints, and to
Hayden when it refuses. The lead logs each report as a backlog line (SKILL.md, The lead, step
9). A durable inbox lost: it is a new sandbox-off write path, and every report in it would
reach the lead's context at session start as untrusted text. Revisit it only if a report gets
lost.

The flag raises one trust question. The excluded-command guard judges the call's cwd, never
PATH, and a sandboxed session can write PATH's git config (one rooted at `$HOME` can write every
repo's under it). So `handed_repo` runs its one git there, a `rev-parse` that reads no index,
object or hook, the way `git_read` and `commits_past` run theirs (`lanelib.HANDED_ENV`):
- no inherited `GIT_*`: a `GIT_DIR` would redirect it, and the sandbox's exported
  `safe.directory=*` would switch off git's ownership check;
- no system or global config, and no transport;
- a 10 s cap, since a FIFO include holds git at its open.

The git binary is PATH's, as for `commits_past` and every other git `lane` runs: the guard's
rule 2 judged PATH for the call (`git_read` alone insists on a system git, since PATH's may be
one its scan just found writable). Git's ownership check stays on, so a repo another user owns
is refused. PATH must also sit in the main checkout of the repo git names: the nearest `.git`
at or above it must be that repo's git dir itself, as the guard requires of a cwd. Else a
planted `.git` file, `commondir` or `core.worktree` would send the report to another repo's
lead, an enclosing lanes repo's included. A lane's worktree doesn't count either: its path
comes from a `lane.json` that sandboxed Bash can write (lane ids still resolve through the main
checkout). Past that, nothing needs a new check. A repo counts only when its config sits in the
state dir, which only a bare `lane init` writes, and its lead comes from the lead record beside
that config.

## Ports and `lane serve` (lane ports, 2026-10-31)

A lane's run script in capella-studio (lane prefs, session 78db7f95) started a dev server on a
port another lane's server held. The start failed, nothing said so, and the checks that followed
tested the other lane's server. Two pieces close that.

**A block of ports per lane.** `lane init --ports 5191-5199 --block 3` hands each new lane three
ports in a row, the first run in the range that no held lane's block touches. `lane.json` keeps
`port` (the first) and `block` (the count); a record from before blocks has no `block` and holds
its one port, so old and new lanes share a range. `ls`, `whoami` and the lane-identity hook show
the block (`5191-5193`), and the setup command gets `LANE_PORTS=5191-5193` beside `LANE_PORT`.

**`lane serve [--port N] [--ready RE] -- <cmd>`.** From inside a lane:
1. It takes `--port`, which must be in the lane's block, or else the first port of the block
   with no listener and no live serve. It refuses a port that already has a listener and names
   the holder (pid, command, the lane its cwd is in), since a server started there would fail
   to bind, and one where an earlier serve still runs without listening (`--stop` it first).
2. It starts the command in a session of its own, with `PORT` and `LANE_PORT` set, `{port}` in
   the command replaced, a per-serve token in `LANE_SERVE`, and its output in the lane's
   `.lane-serve/<port>.log` (gitignored by a `*` inside).
3. It waits (60 s, `--timeout`) for a match of `--ready`, if given (searched in the log's first
   1 MiB, with `^` and `$` marking a line's ends), and then for a listener on the port. Every
   listener there, IPv4 and IPv6, must carry the serve's token and run in the lane's dir.
   Anything else fails the serve, names the holder and ends what the serve started. This is the
   check that closes the bug. A
   server that dies first (with nothing of it left running) fails the serve with its exit status
   and the log's tail.

**One proof: the token.** A wrapper (`sh -c 'node srv.js &'`) exits after starting the server,
and a daemon leaves the session with `setsid`. Both keep the token their environment inherited,
while another lane's server has none. `--stop`, `done` and `park` go by the token, and the
listener check does too, so a serve never succeeds on a server they couldn't reach: a listener
in the serve's session that cleared its environment (`env -i`) fails it, saying so.

**Only in the lane.** A served command can start a per-user daemon on first use (Gradle's,
watchman, sccache) that inherits the token and then works for other lanes too. So nothing
outside the lane's dir is ever signalled for a token: `--stop` and a failed serve name such a
process and leave it, `done` refuses by name before any signal while one runs (its record kept;
`--stop` in the lane drops the record), and the listener check fails a server that daemonizes
out of the lane (`chdir("/")`): run it in the foreground. Hayden picked this over killing every
carrier (2026-10-31, round 5). Rounds 2 to
4 of the review each found a process orphaned by a session-based proof, which dies with the
session's leader; Hayden picked the token as the one proof (2026-10-31). The session still
serves one job: while serve waits it never reaps its leader (it looks with `WNOWAIT`), so the
leader's pid can't be handed on, and a failed serve ends the session's members, those that
cleared their environment included, before it reaps.

**`lane serve --stop PORT`** ends what a serve of this lane started there: every process carrying
its token in the lane's dir. Each signal goes through the pidfd check `done` uses, so a reused
pid is never hit. It runs in a closing lane too (where a new serve is refused), since
`done` may say to drop a record with it, and like every serve path it takes the lane's path
through the same checks `done` uses (no symlink on the way).
The record lives in the state dir (`<repo>-<hash>.served/<id>/<port>.json`: pid, start, boot,
token), which only a sandbox-off command can write, so no lane's sandboxed Bash can point
`--stop` at another process.

**`done` and `park`.** Their survey of what runs in the lane counts a process carrying one of the
lane's serve tokens as the lane's, a class of its own (SERVED), whatever session id it carries:
a server started from a plain terminal has none. Its children must be the lane's too: one
outside the lane's dir refuses the close by name, before any signal. So `park` ends a served
server in the lane and keeps its record for a `--stop` after the unpark. `done` also refuses,
before any signal, while any of the lane's token carriers runs outside the lane, and looks again
after its signals; only then does it remove the records, and it keeps any whose processes still
run (a serve started after its last look).

**Known limits.** The check runs once, when the first listener appears: a listener that binds
the port after that goes unseen. A listener another user owns (its fds can't be read) always
fails the serve, since nothing proves it the serve's. A server that rewrites its environment
area (setproctitle, as gunicorn does) may lose the token: serve then fails on it, as on any
listener that cleared its environment. A process that cleared it and isn't listening is left by
`--stop`, and `done` and `park` refuse it by name while it runs in the lane or under a lane
process. serve sets SIGCHLD back to the default (an ignored one survives exec and would reap
its leader) and only notes SIGINT and SIGTERM, acting on them at its next look, so neither an
interrupt mid-start nor a second signal mid-cleanup leaves what it started running. The token is readable to any lane's sandboxed Bash (the state
dir is), so a lane that keeps starting processes with another lane's token can stall that
lane's `done` (it refuses while they run) and hold its port; it can't aim a signal at anything
it doesn't own.

**Why serve runs sandbox-off, and asks each time.** The Bash sandbox gives each command its own
network and pid namespace: inside it, `/proc/net/tcp` lists only the command's own sockets, and a
server started there is out of reach of the browser and of later commands. So `serve` refuses in
the sandbox and runs when its caller turns the sandbox off. Hayden picked this over an
`excludedCommands` entry (2026-10-31): an exempt `serve` would run any command outside the
sandbox with no prompt. A private sandbox-audit row (lane ports, 2026-10-31) has the rest, and a
backlog item tracks the fix.

`lane.json` is sandbox-writable, so `serve` checks a lane's block against the config's range and
every other lane's block before it uses it. A planted `lane.json` can still claim free ports, so
`new` runs out sooner, or overlap another lane, so that lane's serve refuses; it can block work,
but it can't aim a signal.

**`lane port ls` and `lane port who` (lane ports, PR 2, 2026-11-04).** They say what holds a
port, read from `/proc` and never changing anything:
- `lane port ls` lists each port of the lane's block (from the main checkout, every lane's;
  `lane port ls <id>` names one). A port reads `free`, `lane serve: <cmd>` (with `, not listening`
  while the serve runs but nothing of it listens, or `, its socket shared with pid N (...)` when a
  process without the token holds the serve's own socket, a worker that cleared its environment),
  or `held by pid N (comm, lane X)` for any other listener. A listener is the serve's only while
  it carries the serve's token and runs in the lane's dir, as serve's proof has it; any other is named. The block is checked as serve checks
  it: one past the config's range or into another lane's block refuses, and one widened within
  the range over free ports is listed, as serve would use it (the `lane.json` paragraph above).
- `lane port who <port>` names the lane whose block holds the port (or none), that lane's live
  serve there (`, not listening` as in `ls`), and every listener, the serve's own marked
  `lane X's serve` (`lane X's serve shares it` for a socket it shares). A `lane.json` whose block names the port but doesn't check out is named
  (`but ...`, exit 1), so a lane that widens its block into another's can't make the port read
  as no lane's. It takes any port, one outside every block too.

Both refuse in the sandbox, where the command's own network and pid namespaces hide every other
process's sockets, so a held port would read free. They are `excludedCommands` with allow rules (Hayden's
pick, 2026-11-04), like `lane ls`: run bare, they run outside the sandbox with no prompt, and
what runs is the installed lane CLI, the same file `lane ls` runs.

The lane-identity hook's line adds the lane's live serves after the block: `ports 5191-5193
(serves: 5191 npm run dev; 5192 vite, not listening)`, each command masked and cut to 60
characters. It reads serve's records (the state dir, which sandboxed Bash can't write) and counts
one while a process carrying its token runs in the lane's dir (a wrapper that exited leaves its
server), and says `not listening` unless one of them holds a listening socket on the port. A
record from an earlier boot, one that won't read or one with nothing left running there names
nothing. The scan costs a readlink per process (an environ read only for those in the lane). It
runs last and gives up after a second, or 4 s after the hook's process started, whichever comes
first, so the 5 s kill never costs the identity line; any failure there drops only that part. It is a
pointer, not the proof: `lane port ls` also names any other listener on the port. A lane that
starts a token carrier in another lane's dir can still make that lane's line say a serve runs.

**Which processes count as in a lane.** A listener's lane, a serve's own processes (`port`, the
hook, `serve --stop`) and `done`'s survey of what runs in a lane all compare the cwd the kernel
reports (`/proc/<pid>/cwd`) as read, never through realpath (lanelib.kernel_cwd_inside). A
removed cwd reads `<path> (deleted)`, and a lane can plant a symlink at that name, which realpath
would follow into another lane: the text is tried as read, then without the suffix, so a removed
dir counts by the path it had. Real lanes never nest, so when more than one lane's path holds a
listener's cwd (a rewritten `lane.json`: a twin, or a path above or inside another lane), `port`
names them all, `lanes web, api (their lane.json paths overlap)`, rather than pick one.

No claim registry (`lane port claim`), Hayden's pick (2026-11-04): a claim is advisory, since a
process that never claims still binds the port, and serve's listener check already closes the
bug above. The registry would have added a state file, dead-pid cleanup and rules for serve,
`done` and `park`.

## Verified merges (`lane sync-main`)

`lane sync-main <n>` merges a merged PR into the main checkout's branch and writes only what git
has hash-checked against a proven commit. It closes DA15/DA16. The post-merge chain used to fetch and merge main
with the sandbox off, in a repo whose shared git dir every lane's sandboxed Bash can write, and
the lead then installed from that checkout. Now every byte sync-main writes to the checkout comes
from a store of its own, never from that shared dir.

**What it proves.** The lead runs `lane sync-main <n>` bare from the main checkout
(`skills/lanes/SKILL.md`, The lead, step 7.1). gh must report PR #n as MERGED into the config's
base branch, with a full merge commit sha. That sha, GitHub's merge commit, is the trust root.
The lead's branch as sync-main pins it at the start is only where it begins: the branch ref and
HEAD are lane-writable, and sync-main compares trees, never history, so a lane can give the
pinned commit other parents. What it verifies is content: the checkout's bytes are the pinned
commit's tree, the proven commit is on the base as the remote serves it, and the merge's tree is
the proven commit's outside STATUS.md and PLAN.md. It never vouches for the history of the
lead's branch. It runs only from the main checkout: a call with no number refuses, as does one
from a lane. A lane record that names the main checkout as its path is left out when records
load (LR1), so the main checkout stays main and sync-main runs there as usual.

**Where it builds the merge.** Each run starts a fresh bare store under
`~/.local/state/dotclaude/verified/`. It fetches the base branch from the remote's URL and the
checkout's branch into it, and makes the merge commit there. Only the lead's unsandboxed command
writes that dir. settings.json denies it to the file tools
(`Edit(~/.local/state/dotclaude/verified/**)` in `permissions.deny`) and to sandboxed Bash (a
`sandbox.filesystem.denyWrite` line). sync-main refuses to create a store unless the live
settings hold both rules and the state dir is the default one (and while an install's window
flag is there: the window bullet under Residuals). Its git calls read no global or system config
but the `credential.*` keys the remote's fetch takes (LR7's Limits), run no hooks, fsmonitor or
automatic gc, never wait on a lock (LR4: a lane could link a reflog during the wait), ignore replace objects and grafts, and speak only https, ssh and file. Three calls
run outside that isolation: `git var` for the merge commit's author and committer, which reads
the user's config (the identity is theirs, and only a name, email and date leave it), a `git
config --file` that reads the per-worktree config switch from the shared repo's config file and
no other, and the `git config --show-scope` that reads those credential keys.

**What reaches the checkout.** Every byte written to the checkout comes from objects in the
store, which git hash-checked as they arrived, through the conversions the verified trees'
own `.gitattributes` files name: git takes attributes from those trees alone, never from the
work tree or the shared dir.

Before it writes, sync-main compares the checkout with its branch's commit: the index, every
tracked file (its bytes, its type and its exec bit), and untracked files inside the dirs that
hold tracked files. It refuses on a difference in the index or a tracked file, in every repo,
and on an untracked root `.gitattributes`, which read-tree would take its conversions from.
Untracked files at the checkout's root are not compared, since `.claude/`, `.lane/` and other
local files live there.

An untracked file in a dir holding tracked files refuses only in a repo that installs from its
checkout, since setup.sh links whole dirs and installs whatever sits in them (Hayden's pick C,
2026-12-01). That is decided by what is installed, never by the repo's name: a dotclaude checkout
(`install-state.py` and `setup.sh` at its root), or a link in setup.sh's managed dirs (or a
`~/.tmux.conf` block line) pointing into the main checkout, a worktree git lists for it, a lane
or the lanes root. When it can't tell (a managed dir it can't list, a lane record `lane ls`
leaves out, `install-state.py` failing), it is strict. Elsewhere an untracked file is left as it
is, and one warning names those `git status` would show (a dir only when it isn't ignored and
a file below it isn't either); ignored ones pass silently (Hayden's pick, 2026-12-02).
The warning comes before any
other refusal, so it is never lost to one.

In every repo, `__pycache__` dirs and dirs that hold nothing at any depth pass, as git status
never shows one (Claude Code's `.claude/.cc-writes`, an emptied `.claude/worktrees`). A link,
FIFO or socket anywhere below counts as something, and so does a dir it can't read. In a repo
that installs from its checkout, either one still counts where setup.sh would link a dir
(`hooks/x.sh/`, `skills/x/`, `skills/__pycache__/`: `install-state.py`'s `DIR_LINKS`), since
setup.sh links it there after moving aside what sat at the link's place.

After it predicts the merge, and before it writes anything, sync-main refuses in every repo an
untracked path (ignored or not, at the root too) that the merge would write over or delete:
a file or link where the merge adds a path, a non-dir where the merge needs a dir, or a file
below a dir where the merge adds a file (an empty dir there passes: read-tree removes it). git's
read-tree refuses an unignored one, but writes over or deletes an ignored one without a word.
It looks again just before read-tree runs. On a case-insensitive filesystem (macOS, by default) a
path that differs from a tracked one only in case counts as tracked, so a PR that renames by
case alone passes. In a repo that installs from its checkout, it also compares the dirs the
merge first puts tracked files in, so their untracked files refuse before the checkout moves
rather than after, and a dir setup.sh links that the merge stops tracking (a skill it removes)
refuses while untracked files or dirs (a `scripts/__pycache__`, even an empty one) would keep
it on disk to be linked.

It then moves the files from that commit to the merge, reading objects from the store only,
through an index of its own built from that commit (the checkout's index sits in the shared dir,
and an entry planted there could convert what checkout writes). That index then replaces the
checkout's, and the branch moves by compare-and-swap. A move that fails while writing (a full
disk) says some of the merge's files may be on disk; the branch and index stay at the old commit.
Afterwards it compares the checkout with the merge again, the same way, and runs `git fsck` on
the shared repo, with the merge as its one head: every object is hashed, but no ref or reflog is
followed, since one a lane moves while fsck runs reads as damage. An fsck that fails runs once more
before it counts.
A difference or a fsck finding is reported: don't install from that checkout until it is
explained.

**The main checkout.** There the lead's branch may differ from main only in STATUS.md and
PLAN.md. sync-main keeps the lead's STATUS.md whole, takes PLAN.md's clean merge (the lead's copy
on a conflict), and refuses when the merge differs from the proven commit on any other path. When
the lead's branch isn't the base, it points the base branch (`main`) and its remote-tracking ref
at the proven commit, for display only. When the lead's branch is the base itself, that branch
moves to the merge commit and only the remote-tracking ref goes to the proven commit. Those refs
only move forward: one already past the proven commit (a release commit fetched before the run)
stays where it is, as long as the store's own fetch of the base holds it. A commit the store's
fetch doesn't hold goes back to the proven commit with a warning, since a lane could make one on
top of the merge in the shared repo. Each write is a compare-and-swap that never follows a symbolic
ref, so a fetch that moved the ref during the run keeps its answer, and a ref that can't be written
only warns. A symbolic ref at either name (git never makes one there) is left as it is with a
warning: writing through it would move the ref it names, the lead's branch among them. Limit: a
release pushed after the store's fetch and fetched into the shared repo before sync-main reads the
refs still drops to the proven commit until the next fetch.
Then it prints
main's side of STATUS.md, and the lead adds back by hand any line that isn't an older carry (the
keep-whole rule under "Where each type lives"). Rerun for a PR the branch already holds, it
still compares the checkout, writes nothing and exits 0. When the branch holds a newer main than
that PR's merge (a rerun for an older PR), it says so and judges the branch against the newest
main commit it holds, which must be on the base as the remote serves it.

**Lanes.** A lane never runs sync-main: a lane's branch history is something another lane can
rewrite, so it can't serve as a trust root. A lane whose live install keeps it from merging main
sandboxed asks the lead to reinstall from main: that releases the lane's install, so its files
are writable again. The lane then merges origin/main sandboxed as usual, resolves any conflict,
commits, and reinstalls from its worktree before ready.

**What it refuses.** It writes nothing when it runs sandboxed, the checkout has uncommitted
changes or no branch, gh can't prove the merge, the merge conflicts, the checkout doesn't match
its commit, the repo turns on per-worktree config (git would then read a file a lane's sandbox
can write), or another sync-main holds the store's lock. It also refuses on any tripwire
finding, checked at the start and again right before each ref it moves in the shared repo.

**The tripwire.** sync-main, `lane new`, `adopt`, `done`, `park` and `handover`, `lane lead` and `lane sync`
where they read or publish the lead's notes, `lane ls`, handoff-check and setup.sh each check the
shared git dir for signs it may serve content no remote showed (DA15/DA16). `new`, `done`, `park` and `handover` refuse on a finding before any git of theirs
moves a ref, and `adopt` before any git of its own (LR9). So does `lane lead` before it fetches
the lead's notes, again before it compares them
with this device's, and again before it writes them, and so does a sync that publishes those
notes, before it reads them from the shared object store: nothing is pushed then, and the sync
`lane lead` or a lead act ends with only warns. `lane ls` prints a `git:` line per finding,
handoff-check fails with one FAIL per finding in a lanes repo, and setup.sh refuses to install. On a finding, `lane ls` prints only its
`git:` lines, leaving out the board and every line after it (`--json` and `--check` refuse), and
handoff-check skips its other checks, since their git could hang on a fifo planted over an object
it reads (LR9). It also flags a symlink directly
under `worktrees/` (an entry there is always a dir, and `git worktree prune` deletes through a link:
LR3), one anywhere under `logs/` or a worktree's `logs/` (a reflog write outside the sandbox follows
it: LR4), one directly in the shared git dir (a fetch writes `FETCH_HEAD` through it: LR5), and one
anywhere under `refs/` (update-ref creates a ref file through it: LR6). Anywhere in the shared git
dir but `lfs/` and `lanes/`, it flags a fifo, which git never makes, and any other
symlink but one in the shared dir's or a submodule's `hooks/` and an editor's lock link (`.#name`)
(LR8). A socket, a dir and a char device pass: git keeps a socket of its own there when its
fsmonitor daemon runs (macOS), and the sandbox's own mounts over protected paths read as char
devices. In the object stores (`objects/` and a submodule's `objects/`) it flags anything but a
regular file or a dir: git opens a loose object or a pack wherever a fetch or an update-ref needs
it, so a fifo there stalls it and a link makes it read the object from elsewhere (LR9), and a
submodule store's `info/alternates` that is not blank, as the shared dir's. git-lfs's
store (`lfs/`) is not walked, and git never reads `lanes/`, the lane CLI's own store. The
lane CLI's fetches write no `FETCH_HEAD` at all.
setup.sh also sets
`core.useReplaceRefs false`, `gc.auto 0` and `maintenance.auto false` in the global git config:
`gc --auto`, which a fetch, pull, merge or commit otherwise starts, runs that prune (LR3). The
lane CLI's own fetches (`new`, `done`, `park`, `handover`, sync-main) set both keys and pass
`--no-auto-maintenance` themselves, so they hold before setup has run. A finding goes to Hayden:
find out who made it before anything else runs git in that repo.

**Residuals (accepted).**

- The installed hooks, skills and scripts of the lane that holds the install are its own unmerged
  code, and run outside the sandbox by design; sync-main doesn't cover them.
- When no lane holds the install, the checkout is a mix of old and new verified files while the
  files move. Anything that runs from it in that moment sees the mix.
- `__pycache__` dirs and dirs holding nothing at any depth, outside setup.sh's `DIR_LINKS`, and
  untracked files at the checkout's root, but for `.gitattributes`, are not compared. An
  untracked `.gitattributes` anywhere steers no conversion, since attributes come from the
  verified trees alone. `DIR_LINKS` names only setup.sh's own globs: another repo's installer
  that links a dir from its checkout gets no such check.
- In a repo that doesn't install from its checkout, untracked files only warn. The ignore rules
  that warning reads come from the repo's `.gitignore` files, the shared `info/exclude` and
  config, or else git's default global file (`~/.config/git/ignore`), never a
  `core.excludesFile` the global config names (sync-main's git reads no global config). A lane
  can write the shared dir, so it can hide a name from the warning; nothing else reads those
  rules. A repo other than dotclaude with nothing installed yet on this machine reads as
  installing nothing until its first install; a dotclaude checkout is strict from the start.
- The store's path (DA12). sync-main opens the stores' dir by fd from the home dir, never through
  a link, holds it open for the run, and before each git step checks that the path still leads
  there. git takes the path, though, so a sandbox that can write the home dir can still rename an
  ancestor aside in the span between that check and git's own lookups, or keep a writer into the
  dir it recreates. Before the checkout, sync-main also holds the store's config to the bytes
  `git init` wrote and runs the tripwire on the store, so a filter or attributes planted there
  refuse.
- A corrupt object in the shared repo is reported by `git fsck`, not repaired. The checkout is
  still built from the store. An object missing from a lane's own history, or
  one its ref or reflog names, may go unreported: only the merge's history is followed.
- A shallow clone fails the tripwire, so sync-main, handoff-check and setup.sh refuse in one.
- A reflog or ref link planted between a command's last tripwire check and git's own write still
  takes that write (LR4, LR6), and any other entry the tripwire flags goes unseen the same way
  when swapped in after that check (LR8). sync-main checks again right before each update-ref,
  which narrows its span to milliseconds. `new` checks three times: at its start, again once it
  holds the store's lock (which it may wait minutes for), right before its base fetch's ref and
  reflog writes, which then sit behind that check across the network round trip, and again
  under the lanes lock right before `git worktree add -b`. `done`, `park` and `handover` check
  once, at their start, so their span runs from there to the write. `lead` checks right before it
  writes the notes it pulled. None of this closes it.
- In the same way, a fifo planted in `objects/` after the last check, at the path of an object
  a fetch is about to bring, stalls that fetch (LR9). The git calls of `new`, `done`, `park`,
  `handover`, `lead`, `sync` and sync-main have timeouts, so the command stops with a line naming
  the git call and pointing at `lane ls`, which then shows the fifo. In the sync `lane lead` or a
  lead act ends with, that line is a warning and the command goes on.
- The object stores' walk costs one lstat an entry, and with `gc.auto` at 0 loose objects pile
  up: dotclaude's `objects/` held 25,193 entries on 2026-12-13, walked in about 57 ms (warm
  cache). `git repack -d` packs the reachable ones and removes their loose copies, which brings
  the cost back down; unreachable loose objects stay.
- git-lfs's store (`lfs/`) is not walked: there was no git-lfs to probe what it keeps there,
  and a false finding would stop the lead.
- The setup command runs with the user's environment, and any git it runs finds its config
  through the lane's admin dir pointer under the shared git dir, which a lane can rewrite while
  the setup runs (residual of LR7). Pinning git's common dir for the setup would aim any git it
  runs in another repo (an npm git dependency, say) at the lane repo's git dir, so it stays open.
- An install whose live settings.json lacked either stores' rule (one from an older dotclaude)
  left the stores' dir open to every lane until the next install restored them: the window. A
  marker planted then would let `adopt` run the setup in a tree nobody verified, so setup.sh,
  when the settings it replaces lack a rule, turns every marker pending once the new settings
  are in, and removes whatever there, or at the stores' `.lock`, is no regular file (a FIFO at a
  lock would hang a run; outside a window, `new` and sync-main refuse a `.lock` that is no
  regular file). Each lane it names must be redone (`lane done <id> --abandon`, then
  `lane new`). A flag setup.sh leaves in the stores' dir before its settings copy makes `new`,
  `adopt` and sync-main refuse until the demotion is done, and carries it to the next run if one
  stops in between; the demotion makes the flag too, before it starts, and an entry it
  can't fix keeps the flag and is named (with no flag at all, say on a full disk, it says
  nothing refuses). Still open: a
  command the sandbox started during the window keeps its write access there until it exits,
  since its mounts were set at its start; and a pending marker deleted during the window can't
  be brought back, so `open` no longer refuses that lane on the marker's word.
- The stores' dir is out of every lane's write reach but not its read reach, so a lane's sandbox
  can take a lane's finishing lock and hold it. While it does, `new` (of that id), `adopt`,
  `open` and `done` of that lane refuse. That denies service and runs nothing, like a held lanes
  or stores lock (LR7).

**`lane new`'s checkout (LR7).** `new` checks the lane out from the shared object store, which
any lane's sandbox can write. Then the config's setup command runs in it sandbox-off, and the
session `lane open` starts there loads the tree's `.claude/` config, whose hooks run outside the
sandbox too. So every `new`, with a setup command or none, first fetches the base branch from
the remote into a fresh store (`new.git`, beside sync-main's under the same lock and settings
rules), and requires the commit ls-remote named to be on it. A `new --reuse-branch` whose branch
origin has fetches that branch too, in the same fetch, requires its `ls-remote` commit to be on
it, and checks the lane out from that commit, so the check below is against its tree. A `new` that finds the lock held
waits for it, up to five minutes, and says so; sync-main still refuses at once. Holding it,
`new` gives the lanes lock 30 s, then refuses, so a stuck sandboxed `lane claim` can't hang
every `new`. Without both settings rules, or while an install's window flag is there (the
window bullet under Residuals), it refuses before it creates anything, as `adopt` does. Right after `git worktree add`, before anything else is
written there, every tracked file of the new worktree must match that commit's tree in the
store, byte for byte and type, its index must too, and nothing untracked may sit in it.
`.worktreeinclude`'s copies come after the check, from the main checkout, which no lane's
sandbox can write (the lead's own sandbox can: that is the main checkout's existing trust, not a
new route). The lane is recorded setup-failed at `verify` before the check starts and moves on
only once it passes, so an interrupted check leaves it at `verify`. Before the worktree exists,
`new` writes a pending marker for the lane under `~/.local/state/dotclaude/verified/new-lanes/`,
which no lane can write, in place of any an older lane of its id left; a pass turns it into the
verified marker. Both hold the lane's id, path, branch, base commit, created stamp and ports as
`new` made them. If anything differs, nothing runs in the tree and the message names each path.
From the check on, `new`'s copy, setup and finish act on the lane as `new` made it, and
`adopt`'s on the lane as its marker names it, never on those fields read again from `lane.json`
(which any lane can write): each step that writes `lane.json`, and the setup right before its
command starts, refuses once `lane.json` names other values for them. `lane adopt` finishes a
lane only when its verified marker is there and matches its `lane.json` on every one of those
fields; otherwise it refuses and names `lane done <id> --abandon` and `lane new` again, as do
`open` and `park` for such a lane. The marker vouches only for a tree nothing but `new`'s copies
and the setup has run in, so it lasts only while the lane is unfinished. `open` (every form,
`--print` and `--focus` too) refuses a lane while any marker for its id is there (pending,
verified, or one its `lane.json` no longer matches) or one can't be read, whatever its
`lane.json` says, and passes only when none is there, so no session starts in the tree through
the check and the setup. A per-lane finishing lock beside the markers, taken by `new` before its
pending marker and by `adopt` before its marker check, each holding it until the lane is marked
active, makes any other `new` or `adopt` finishing the lane refuse at once, and `open` refuses
while it is held. When the stores' dir exists as `done` starts, `done` takes the lock too and
holds it to its end, so no `new` or `adopt` of that id runs while the lane closes, and the marker
`done` removes is never one a later `new` wrote. With no stores' dir then, no `new` has made a
marker there: `done` takes no lock and removes no marker, and a `new` of the same id run while it
closes may lose its record to the close (it then refuses, and nothing runs). `adopt` finishes a lane with a matching verified marker whatever its
`lane.json` state, except `closing` (a `lane done` is ending it), which it refuses as
registered. It refuses while a live session runs in the lane's tree (or while sessions can't be
read), as does the setup step of `new`: a session found there drops the marker, so the lane is
closed with `lane done <id> --abandon` from then on. A failed setup is fixed from a terminal,
not a claude session. Once the setup succeeds, or there is none, `new` (or `adopt`, finishing
one) removes the marker and only then marks the lane active. A marker that can't be removed
refuses there, leaving the lane setup-failed with a marker that is still true. A lane whose copy
or setup failed keeps its verified marker, so `adopt` can finish it; one whose check failed or
never finished keeps its pending one, which `adopt` never finishes by. `lane done` removes
either.

A lane `new` refused holds a tree git may find changed, and `done --abandon` deletes no such
tree, nor skips that check on `lane.json`'s word. Nothing ran in that tree, so the refusal says
to delete the lane's dir by hand from a terminal and then run `lane done <id> --abandon`, which
closes a lane whose dir is gone. `open` and `park` say the same for any lane without a marker,
with a warning to save what is yours first, since they can't tell a lane `new` refused from one
whose `lane.json` was rewritten. The dir is named only where `new` puts a lane (the config's
root and the id), never from `lane.json` alone.

**Limits.** The compare is byte for byte against the blobs, so a checkout that converts bytes
(`core.autocrlf`, `eol` or `ident` attributes, a filter such as LFS) fails `new`'s verification,
as it fails sync-main's compare. Both stores fetch with no global or system config but its
`credential.*` keys, read fresh each run, so a private https remote works through the helper set
there (`gh auth setup-git`'s, for one). Nothing else from those files reaches the fetch (no
`url.<base>.insteadOf` or `http.*` key), no include is followed, and a credential key
in the repo's or a worktree's config never counts: no lane's sandbox can write the global or
system config, and any lane can write a worktree's. Reading those keys takes git 2.26 or later
(`git config --show-scope`); an older git refuses the fetch and says so.

## Heavy-run guard and lock tickets (lane lock-guard, 2026-11-29)

Another repo's rule is that full suites, typecheck, build, lint and browser runs go under
`lane lock quiet`. Two of its lanes ran them unlocked beside other lanes' gates and a timing run
(2026-11-23), and brief rules didn't stop it. Its `--wait` waiters also lost a freed lock to
commands started later, twice in one day, since `lane lock` polled the flock and kept no queue
(the next section's queue fixed that).
Hayden picked two opt-ins (2026-11-23 and 2026-11-24), both off by default. Both are accident
stops, not boundaries: they catch a session that forgets, not one that means to get past them.

### The guard

`lane init --heavy 'quiet:npm test|npm run build|tsc|node --test'` (repeatable, one lock each;
`quiet:` drops that lock's patterns, `''` drops all) writes `heavy-quiet` into the lanes config.
Each lock must be one of the config's `locks`; `init` warns when one isn't in `trial-locks`,
since a `lane trial --run` of a matching suite is then refused. `--short-run 30` writes
`short-run`. Only a bare
`lane init` writes the config, which sits in the state dir where sandboxed Bash can't.

In a lane session of a repo with a `heavy-*` key, the lane-identity hook appends one line to
`CLAUDE_ENV_FILE` at every session start: `export PATH=<scripts>/guard:"$PATH"
LANE_GUARD=<config>`. Claude Code sources that file before each Bash call. The lane measured how
far it reaches (2026-11-29, `.lane/artifacts/path-probe.md` in the lock-guard lane's archive):
sandboxed and sandbox-off calls, a subagent's calls, and a session resumed after `/compact` all
read it, and the PATH prepend comes after the shell snapshot's PATH, so it wins. The hook has no
matcher, so a /clear, a fork and a `claude --bg` start get the line too. The main checkout never
does.

`guard/` holds `node`, `npm`, `npx`, `tsc` and `systemd-run`, all links to
`skills/lanes/scripts/heavyguard.py`. Each names its run from the real arguments, never from
shell text, which no guard splits the way the shell does. So `bash -c`, `env`, `setsid`,
scripts and writer subagents all reach it:

- A pattern matches when its first word is the run's name and its other words appear among the
  run's arguments in order: `npm test` matches `npm --silent test`, not `npm install test-utils`.
- `node <script>` also goes by the script's basename, the script being the first word past
  node's options that names an existing file (node takes a value as the next word for options
  such as `--disable-warning`). npm puts `node_modules/.bin` ahead of the guard on PATH, and a
  `#!/usr/bin/env node` script there runs as `node <path>`, so a `tsc` or `playwright test`
  pattern still catches it.
- A match passes when a `lane lock` above the run holds the pattern's lock: a `LANE_LOCKS_HELD`
  entry of this repo's key whose process (pid and start time) is an ancestor, as `lane`'s own
  re-entrant check reads it. A `&` job that outlives its `lane lock` is reparented and refused.
- With `short-run` set, a match also passes when the run names an existing file and an ancestor
  is `timeout N` with 0 < N <= `short-run` (`timeout 0` means no limit).
- Otherwise it exits 126 and prints the locked form (`lane lock quiet -- npm test`). The guard
  applies to every Bash call of the session, wherever its cwd: the lock is about the machine's
  load. Outside the main checkout and the lanes root, where `lane lock` can't find the repo, it
  prints the form to run from the lane (`lane lock quiet -- sh -c 'cd /tmp/x && npm test'`). It finds the
  real program as the first PATH entry after the guard that holds no guard copy (the marker line
  in the docstring), so the npx shim in `~/.local/bin` still runs, and two guards never exec each
  other. A config that won't parse refuses every guarded run; a config that is gone passes.
- The `systemd-run` wrapper checks the command after systemd-run's options, with `env`,
  `setsid`, `nice` and `timeout` prefixes taken off. A `--scope` run keeps the caller's PATH,
  so the inner `node` is checked again; a service unit starts from the manager's environment,
  so only that first command is checked there.

It misses an absolute path to the real program, a hand-set `LANE_LOCKS_HELD`, a PATH reset, a
shell string inside a systemd-run service unit, and any program it has no wrapper for (`bun`,
`pnpm`, `make`). A locked `systemd-run` service run without `--wait`, `--pipe`, `--pty` or
`--scope` passes, but systemd-run returns at once, so the lock ends while the unit still runs:
give it `--wait`. A running lane session gets the guard at its next start (`/pass`), since the
env file is written then. Each wrapped call costs about 30 ms more (`node -e 1` took 26 ms
bare and 57 ms through the guard, 2026-11-29, load about 9 on 12 cores). `lane ls` prints a
`guard:` line naming the locks and patterns.

### Lock tickets

`lane init --lock-tickets quiet` names locks a lane takes only with a ticket. The lead issues
one with a bare `lane go <lane> quiet [--ttl 30m]` (default 60 minutes) from the main checkout:
a JSON file under `<config>.tickets/` naming the lane, its `created` stamp (a later lane of the
same id never takes it), the lock and the expiry. `lane go` refuses while another unspent,
unexpired ticket for that lock stands (Hayden, 2026-11-29), so the runs go in the order the lead
issues them; it also removes tickets that are spent, run out or of a closed lane. A ticket of
a lane whose worktree is gone stops counting, and `lane go <lane> quiet --revoke` withdraws a
lane's unspent ticket (one issued to the wrong lane, or to one that won't run).

`lane lock quiet` from a lane then checks for an unspent ticket before it waits, so a refused
run never queues, and spends it at the acquire by creating `<common>/lanes/<id>/spent/<ticket
id>` with `O_EXCL`: a second run of the lane that waited on the same ticket finds it spent and
refuses. A ticket that runs out while its run waits is refused at the acquire too, since `lane
go` may have issued the next one by then and the two runs would race: give `--ttl` room for the
wait. A re-entrant hold (a command under the lock's own `lane lock`) neither needs nor
spends one, and `lane trial` takes its locks the same way, checking every ticket it needs
before it waits on its first lock and spending them only once it holds them all (a give-up on
`suite` keeps the ticket). `--ttl` runs up to 24 hours. The main checkout takes no ticket, unless the run comes from a lane session whose Bash went
there (its session id is in a lane's `lane.json`). From a checkout that is no lane, such as a writer subagent's worktree, the ticket is the one of
the lane whose `lane.json` sessions hold `CLAUDE_CODE_SESSION_ID`: a subagent's Bash carries its
parent's id (the probe above). A writer of a main-checkout session (the lead's) takes none, as
its session's file in `~/.claude/sessions/` shows a cwd in the main checkout. Anything else
refuses. `lane go` checks and writes under the lanes lock, so two at once can't both issue.

Only a bare command writes the tickets dir, so no lane can issue itself a ticket. The spent mark
has to sit where sandboxed `lane lock` can write, so a lane that deletes its mark gets its
ticket back (Hayden picked this split, 2026-11-29). `lane ls` prints a `tickets:` line for each
outstanding ticket.

## Lock queue and shared holds (lane lock-queue, 2026-11-30)

Another repo's `--wait 5400` waiter lost a freed lock three times to runs started after it
(2026-11-09): `lane lock` polled `flock(LOCK_NB)` every 50 ms, so the fastest poller won. Its
2-minute gates also waited 30+ minutes behind a 50-minute browser sweep, though run side by side
the gate passed 4 times of 4 (median 259 s against 219 s alone, 2026-10-30). So runs now queue
in arrival order, and a lock may opt into shared holds.

`lane init --shared-locks quiet=2,gate` names the locks `lane lock <name> --shared -- <cmd>` may
take. `=N` caps the shared holders at N; with no `=N` there is no cap, so counted slots stay off
until a repo sets one. A `--shared` run of any other lock is refused before it queues, so the
trial's `suite` or the `install` lock never runs twice at once by a wrong flag (Hayden picked the
per-lock opt-in over letting every caller decide, 2026-11-30). Shared holders run together; an
exclusive run waits for all of them.

**The queue.** Each run writes a ticket `t-<seq>-<ex|sh>-<token>` in
`<common-dir>/lanes/_locks/.queue/<name>/` and keeps it until it runs. The sequence number is
one more than the newest live ticket's, assigned under the queue's `.mutex`; no wall clock is
involved, since WSL's steps. A run tries every 50 ms, each try under the mutex, which is held
only for non-blocking steps:

- An exclusive ticket tries the lock once it is the oldest. While the lock is held it stays at
  the head, so shared runs that came after it wait behind it. That is the turnstile a plain
  shared flock lacks: without it a stream of shared runs could starve the exclusive one forever.
- A shared ticket tries once every ticket ahead of it is shared and the shared holders, plus
  the shared tickets ahead of it, number fewer than the cap: a freed slot goes to the oldest. Once in, it writes a holder file `h-<token>` with its holder line and
  drops its ticket.

The flock on `_locks/<name>` still decides who runs (`LOCK_EX` exclusive, `LOCK_SH` shared), so
the queue only orders runs. A bug in it can delay or reorder them, never let two exclusive runs
in at once, and a `lane` from before the queue, or any process holding the file's flock, still
excludes. Such an old `lane`, still waiting across an install, polls the file directly and can
jump the queue.

**Nothing wedges it.** Each ticket's and holder file's owner holds `LOCK_EX` on it for its life.
A run that can take that lock has proved the owner dead (the kernel lets go however a process
dies), and removes the file under the mutex. There is no pid, since each sandbox's pid namespace
hides other processes, and no /proc read, so the check works on macOS too. A waiter rewrites a
beat counter in its ticket at every try. The runs behind it pass over a ticket whose beat has
stood still for 30 s by their own monotonic clock (one stopped with Ctrl+Z), and it keeps its
place when it resumes. A `--wait` that runs out, a Ctrl-C and any error drop the ticket. A run
that finds, after its flock, that the lock file's inode no longer matches its path (someone
removed it while the run waited) reopens it and tries again, so a removed file never leaves two
holders.

**Nesting.** `LANE_LOCKS_HELD` keeps its form, so the heavy-run guard counts a shared hold as a
hold. `LANE_LOCKS_SHARED` names the entries that are shared holds. A take of the same lock under
an outer hold runs under it, except an exclusive take under a shared hold, which is refused
because it would wait on itself; a trial under `lane lock quiet --shared` is refused the same
way. A shared hold of one lock around an exclusive take of another works. Nest locks in one
fixed order in every mode: two runs holding `gate` and `quiet` shared, each then taking the
other's lock, deadlock once an exclusive run waits on each, since a shared take queues behind a
waiting exclusive one (round-2 review, 2026-11-30). Two exclusive runs nested in opposite orders
deadlock the same way, queue or not.

`lane ls` prints `locks: <name> held by <line>` for an exclusive holder, one `locks: <name>
shared by <line>` per shared holder (with the cap when set), and `locks: <name> queue: 1.
exclusive <line>; 2. shared <line>` for the waiters in order. A holder's `since` is when it got
that lock, a waiter's when it joined that lock's queue. `lane park` refuses a lane that
holds a lock in either mode or waits in a queue. Lock tickets (above) apply to `--shared` as
they do to an exclusive run: checked before the run queues, spent at the acquire.

Known limits. `_locks/` sits in the common git dir, which sandboxed commands can write, so
these are accident stops, not boundaries: a sandboxed `rm` of a ticket lets the runs behind it
pass, and a planted file held open can stall a lock. The unsandboxed board opens `_locks`, the
queue dirs and their files one step at a time with `O_NOFOLLOW` (`O_NONBLOCK` for files) and
reads only regular files, so a planted link at any step can't put another file's text on the
board and a FIFO can't block it; `lane lock` refuses a queue dir reached through a link. Only a
scan under the queue's mutex opens a waiter's temp file, so a board read never makes a waiter
fail to lock its own new file. A waiter stopped inside the queue's mutex
(a window of microseconds) stalls admission until it continues, and a stopped holder still holds
its lock, as before.

## Machine locks (lane lock-queue, PR 2, 2026-11-30)

A dotclaude trial's load failed another repo's 80 ms timing test at 81.9 ms (2026-11-30): repo
locks keep a repo's own lanes apart, not two repos on one machine. Machine locks are a second set
of locks, shared by every repo's lanes on the machine, with the same queue, shared holds and caps
as a repo's.

```
lane init --machine-locks quiet,suite --machine-shared-locks quiet=2   # once, any repo
lane init --machine-map suite=quiet:shared+suite                       # in each repo that opts in
```

**The machine config** sits in the state dir (`lanes-machine.toml`), which no sandboxed command
can write. A bare `lane init` from any repo's main checkout writes it. `--machine-locks` lists the
machine locks in their nesting order; `--machine-shared-locks` names those runs may hold shared,
each with an optional cap, as `--shared-locks` does for a repo. One file for the machine, not one
per repo, because the cap guards the machine's memory (Hayden, 2026-11-30). An init that leaves
another repo's map unbacked (a machine lock dropped, or one no longer shared) warns with that
repo's config path.

**The map** sits in each repo's lanes config. `suite=quiet:shared+suite` makes every take of the
repo's `suite` lock (a `lane lock suite` and each trial's hold) also take machine `quiet` shared
and machine `suite` in the run's own mode. A target with `:shared` is always taken shared; one
without follows the run, so a `--shared` run of a lock mapped to a machine lock the machine config
doesn't share is refused. That is how a trial, an untimed load, sits beside other untimed runs on
`quiet` while another repo's timed run takes `quiet` exclusively and waits for it (Hayden picked
this "map with modes" over a one-to-one map, 2026-11-30). A repo with no map takes no machine
lock and its `lane init` never reads the machine config; only its `lane ls` reads both, to show
other repos' holders. One thing does change for it: its `lane lock` run from inside another
repo's mapped hold is refused (next paragraph), since three repos could otherwise deadlock (review
round 2, 2026-11-30).

**Taking them.** Every run takes all its repo locks first, then all their machine locks in
nesting order, each machine lock once, all under one `--wait`, and lets go in the reverse order.
A trial's trial-locks and `suite` that map to one machine lock take it once: exclusive when either
takes it in the run's exclusive mode, shared only when both take it shared. Because no run waits
for a repo lock while it holds a machine lock, no two runs can deadlock across the two kinds, and
machine locks are only ever taken in nesting order. A take that would wait for a repo lock under
a hold of any machine lock is therefore refused, `lane lock gate -- lane lock suite` with `gate`
mapped included, though the docs' order for repo locks allows it: the outer run would hold
machine `quiet` while it waited for repo `suite`, which a plain `suite` run could hold while it
waited for machine `quiet` (review round 1, 2026-11-30). Take the unmapped lock outside, or let a
trial take both. The refusal holds across repos too: a `lane lock` in a repo with no map, run
inside another repo's mapped hold, is refused, or that hold's run could wait on it while a third
repo's run holds it and waits for the machine lock. A take of the same repo lock under an
outer hold still runs under it.

Each hold adds a `machine-<12 hex>/<name>@<pid>:<start>` entry to `LANE_LOCKS_HELD` (and
`LANE_LOCKS_SHARED`); the hex is the machine dir's hash, so a test under another HOME never
mistakes a real hold for its own. Every refusal comes before the first wait: a map the machine
config no longer backs, a `--shared` run on a machine lock it doesn't share, and a repo lock
under a machine hold.

**Where they live.** Lock files and queues sit in `~/.cache/claude-sandbox/lane-locks/`, which
settings.json's sandbox `allowWrite` opens on every platform, so a sandboxed `lane lock` in any
repo can take them and no settings change is needed. The board reads it as it reads a repo's
`_locks`: by directory fd, with `O_NOFOLLOW` at each step, regular files only. The same accident
stops apply as for a repo's `_locks`, now across repos: any sandboxed command of any repo can
remove a ticket or plant a file there. A wipe of `~/.cache` while a run holds a lock drops that
hold: later runs make a new lock file and no longer wait for it, as after removing a repo's
`_locks`.

**Fail closed.** A machine config that won't read or parse makes every mapped take refuse
("won't parse"), so no mapped run goes ahead without its machine lock. Unmapped repos take
their locks and run `lane init` without reading it; their `lane ls` prints `machine: config
refused`. `lane init --machine-locks <list>` from any main checkout rewrites it.

**The board.** `lane ls` in any repo prints `machine: <name> held by <repo> <holder line>`,
`shared by` and `queue:` lines for every machine lock the machine config lists, each holder line
starting with its repo's directory name. `lane park` needs no machine check: a run holds a machine
lock only while it holds a repo lock, and park already refuses a lane holding or queued for one.

**`lane locks`** (lane thermal-log, 2026-12-07) prints the same holder, shared and queue lines
for the machine locks and each named repo's locks (`--repo PATH`, repeatable; the cwd's repo by
default), with none of the board's git, gh or process reads. `--json` gives
`{"machine": {lock: state}, "repos": {main: {lock: state}}, "errors": {what: why}}`, where a
state is `{"held_by": line or null, "shared": [line], "queue": [{"mode": "ex" or "sh", "line"}]}`.
A repo or machine config it can't read goes under `errors`, the rest still prints, and it exits
1. It runs sandboxed. The thermal log's WSL sampler (docs/thermal-log.md) calls it every 15 s
and logs the answer, so the shape is a contract: add keys, never rename them.

## Lanes on several devices (lane two-machine, PRs 3a, 3b, 3c-1 and 3c-2, 2026-12-08)

Lanes may run on several devices, and a lane may change hands between devices and people
(decisions in the lane's record, 2026-12-05 and 2026-12-07). Each device has its own lanes
registry, state dir and sessions; this part lets every board show the other devices' lanes. It
is display only: no claim, push OK or lock comes from another device's ledger.

**Setup, once per device:** a bare `lane init --coord-repo <url> --device <name> --person <who>`.
The three keys go in the machine config (`lanes-machine.toml` in the state dir), so every repo on
the device shares them. `--coord-repo` asks (it names where the device's ledger is pushed);
`--device` and `--person` don't. An empty value clears a key for every repo on the device, so it is
refused without `--machine-wide`. The coordination repo is one private GitHub repo of Hayden's for
every project: public repos keep only `lane/<id>` branches and PRs, and device names and people
stay out of them.

**Layout:** one branch per device, `device/<name>`, so two devices never push the same ref. Each
holds `projects/<key>.json` per project, where key is `owner__name` for a GitHub remote and
`url-` plus 16 hex of the URL's sha256 for any other. A file lists the device's live lanes in that
repo (id, branch, since, parked), its device, person, project URL and `updated` (UTC). Beside it,
`projects/<key>.notes/` holds the lead's notes when this device holds the newest lead claim
(below).

**`lane sync`** (bare, an excluded command with an allow rule) fetches every `device/*` branch
into `coord.git` in the stores' dir (`~/.local/state/dotclaude/verified`, beside sync-main's and
`new`'s stores, so the two settings rules that keep every lane out of those cover it). Like
theirs, the store is made afresh each run and held to the config git init wrote, so nothing
planted there while the rules were off runs; the fetch brings every branch back. It commits
this repo's ledger on top of the device's branch as fetched, and pushes it, never forced. When
the ledger lists the same lanes as last time, nothing is pushed. A refused push (another writer
moved the branch since the fetch: the same `--device` on two machines) fails the sync and moves
nothing. Then it writes a snapshot (`coord.json` beside the store) of every device's ledgers. It
publishes a repo's lanes only in a repo opted in with `lane init --push-ok`. Elsewhere it
publishes this device's lead claim alone, with no lanes, when there is one (below), and else only
empties a ledger this same checkout published while it was opted in (below). `new`,
`adopt`, `open` (which unparks), `done`, `park` and `handover` run the same sync as their last step in an
opted-in repo, and a failure only warns (`coord: not published`): the lane stands, and a later
`lane sync` catches up. Only checked fields leave the device (an id, a valid branch name, an ISO
time), since lane.json is sandbox-writable; origin's URL goes without any user or token in it.
A ledger stays under what other devices read (64 KiB): past it, the last lanes are left out and
counted (`left_out`). The snapshot is capped too (4 MiB): past it, the biggest device's ledgers
are left out first, and the sync says so. A repo that leaves `--push-ok` keeps its last ledger
until a bare `lane sync` there, which empties it. A ledger names the checkout that wrote it (16
hex of a hash of its git dir's path with a random salt the device keeps in the stores' dir,
`coord.salt`, so the path can't be confirmed from it), so a never-opted clone of the same origin
on the device leaves it alone.

**What the board shows:** `lane ls` reads the snapshot without the network or the store's lock,
so it works sandboxed and offline: one `remote: lane <id> (<branch>) on <device> (<person>),
published <age> ago` line per lane of this repo on another device, then `coord: synced <age> ago`
(or `coord: never synced`). `lane ls --json` stays this device's lanes: hooks/handoff_gate.py
matches its rows by branch, and a lane handed over keeps the branch the giver's row shows.

**`lane new` in an opted-in repo** names the branch `lane/<id>` (the shared-lane branch the push
guard lets a lane push without asking). It refuses an id another device lists in the snapshot,
and a branch origin already has (`ls-remote`), unless `--reuse-branch`: the receiver's side of a
handover (the giver's `lane handover`, below). With `--reuse-branch`, in any repo, opted in or
not, `new` asks origin for the branch, and when origin has it the lane starts at the commit
`ls-remote` named, with the giver's commits and nothing to merge. That commit is what `new`
verifies the checkout against (LR7): the store fetches the branch beside the base, and the
commit must be on it as fetched. The record's `base_sha` stays the base's commit. Without such a
branch on origin, the lane starts at the base as any other, and so it does when origin's tip is
already in the base as the store fetched it (an old, merged PR's branch origin kept, on a reused
name), and when origin's tip is the head of a merged or closed PR (`gh pr list --head <b> --state
all`, matched by `headRefOid`) and of no open one (a squash merge leaves the tip out of the base's
history): `new` says so in one line and verifies the checkout against the base. A tip pushed past
its merged PR's head (a `Keep open:` lane's follow-ups) starts the lane at the tip, and a
same-named PR from a fork, with another head, decides nothing. When
gh can't answer, the lane starts at the base too, and the line names the `git merge
<remote>/<b>` that brings the giver's commits. A local branch of that name still
makes `git worktree add -b` refuse. A snapshot that can't be read only warns: the ledger is
display only.

**Handing a lane over (PR 3c-1, 2026-12-11).** The lead runs a bare `lane handover <id>` from
the main checkout to move a lane to another device or person. It has `park`'s gates (a clean
tree, HEAD pushed, a passing `handoff-check --gate`, no session that came after the record and
took input besides its launch prompt (`launch_gate`, run again after the survey as `park` runs
it), no `handoff?`, no lock the lane holds, no install hold, no busy or waiting session), where pushed means stricter than `park`'s: HEAD is an
ancestor of origin's own `refs/heads/<branch>` (asked with `ls-remote`, then fetched), since the
receiver's lane starts there; an open PR's head or a HEAD already in the base doesn't
count, and the refusal names the plain `git push origin <branch>`. Plus `done`'s tamper and worktreeConfig
checks and its worktree checks (no checkout in `.lane-next`, not locked, no submodules), all before any
signal. It holds the lane's finishing lock, as `done` does. Then it ends the lane's sessions as
`park` does, archives the record to `_closed/` with `state` handed-over and `outcome` handover,
gives the lane's Tray items to the lead (`docs/tray.md`), removes the worktree, and drops the lane's flags, marker and serve records. It never deletes the
branch. As `park`, it sets no `closing` state: a refusal after the signals leaves the lane open,
and a rerun finishes it. A lane whose worktree is gone (a handover that failed after the
removal, or a worktree deleted by hand) hands over as `done` closes one: the gates that judge
the tree or its record (the clean tree, handoff-check, `launch_gate`, `handoff?` and the worktree checks) are
skipped, no git runs in the missing path, nothing is signalled, and HEAD must still be on
origin's branch. Its last step publishes the ledger, which drops the lane (its worktree
is gone). On the receiving device, in a repo opted in with `--push-ok`: a bare `lane sync`,
then `lane new <id> --branch <b> --reuse-branch`; elsewhere that `lane new` alone (no ledger
lists lanes there). The handover names `--branch` even for `lane/<id>`: whether `new` defaults
to `lane/<id>` is the receiving device's opt-in, which may differ from the giver's. The
new lane starts at origin's branch. Before the giver's ledger drops the lane, the receiver's
`new` refuses the id (another device lists it). A lane the lead only wants out of its cap slot parks instead, and a
lane whose lead messages it to park runs `lane park --self` ("Parked lanes").

**`lane trial --remote <id>`** merges another device's lane: origin's `lane/<id>` as last
fetched, after the local lanes named, or alone when none is (so a remote conflict's "try it
alone" line works). The trial runs sandboxed and never fetches, so a missing ref refuses with
the bare `git fetch origin` to run first; an id this device has refuses too.

**Messaging across devices (PR 3b).** A session on another device is reached by Claude Code's
cross-session messaging, by its Remote Control name. That name is the session's title, which
hooks/session-title.sh sets on each prompt, not the `--name` it launched with. So in a lanes repo
the title starts with a key that names the session on every device:

- `<project>/<lane id> · <summary>` in a lane's worktree.
- `<project>/lead/<device> · <summary>` in the main checkout, only for the session the lead
  record names (its session id is the record's `sessionId`). `<device>` is this machine's
  coordination name (the machine config's `device`, read with its `coord-repo`, as `lane` reads
  them); with no coordination repo the key is `<project>/lead`. The separator is `/`, never `@`:
  SendMessage reads `name@team` and refuses any address holding `@`. Each device records its own lead,
  so without the device two devices' leads would both title `<project>/lead` and the send rule
  below couldn't pick one row.
- Every other session keeps `<dir> · <summary>`.

`<project>` is lanelib.project_name: the last path part of the base remote's URL (its last
`url`, as `git config --get` reads it), lowercased, minus `.git` (`dotclaude` here). Lowercased
because GitHub ignores case: two devices' clones of one repo give one key. Two lanes repos with
the same repo name (`a/web` and `b/web`) share keys, so keep repo names distinct. The hook gets it with one git call, which reads the common dir's config, and
makes that call only once it has found a lane or the lead. A key is never clipped, and the summary
after it gets at least 8 characters, since the send rule below matches `"<key> · "`. With no
lanelib beside the hook, no base remote, a broken lanes config or any other error, the title
stays `<dir> · <summary>`, and so does the lead's with a machine config that won't read or a
device name `lane init` would refuse. The tab bar strips the key as it strips a repo name.

**The lead claim.** An explicit `lane lead` stamps a claim (its time, beside the lead record in
the state dir, which no sandboxed Bash can write). On a device with a coordination repo it then
runs the sync to publish it. A failed publish warns and takes the claim back to the one stamped
before (removed when there was none): the lead is taken on this device only ("The lead's notes",
below). A publish stopped by Ctrl-C, SIGTERM or SIGHUP, or by an error, takes the claim back the
same way, and `lane lead` then dies of that signal. The notes base goes back with the claim, so the
rerun never reads another device's older notes as newer. When the push had already gone out, other
devices see the claim until a bare `lane sync` here withdraws it; if one of them took the lead from
those notes first, the next `lane lead` here refuses as changed on both devices, though only theirs
did. Only one explicit `lane lead` runs at a time in a repo on a device: a second refuses. A SIGKILL
leaves the claim stamped. The
lane-identity hook's heal on a resume (`lane lead --expect-sid`) moves the lead record but never
stamps the claim, so a resume on one device can't take the lead back from another device that
claimed it since. The claim publishes from every repo: an opted-in repo's ledger carries it beside
the lanes, and any other repo's ledger carries it alone. The newest claim across devices names
the lead; a tie (claims are stamped to the second, so two devices claiming in the same second
before either syncs tie) goes to the ledger pushed last (its `updated`), then to the greater
device name, so every device gives the same answer. A claim stamped more than 5 minutes ahead of this device's
clock is left out. Renaming a device (`lane init --device <new>`) leaves its old branch in the
coordination repo with the same claim: the renamed device leaves that branch's claim out (its
checkout id is its own) and still stamps its next claim past it, and other devices hand the lead
to the new name's republished ledger by the tie rule, as long as that ledger was pushed last. A
rename back to a name used before may push nothing new (a ledger unchanged but for its time isn't
pushed), and then other devices pick the name left behind. So after any rename, delete the
`device/<old>` branch in the coordination repo (or every board keeps showing its lanes) and run
`lane lead` again from the lead's session: a fresh claim settles it on every device. A checkout
id is the device's `coord.salt` hashed with the repo's path, so never copy `coord.salt` to
another device (a restored home, a cloned disk image, a WSL export imported elsewhere): two
devices with the same salt and repo path drop each other's claims, and each takes itself for the
lead. On the copy, delete `coord.salt` (a new one is made at the next sync), give it its own name
with `lane init --device <name>` (the machine config came with the copy), and, in a repo not
opted in that already published under the old salt, take its ledger back as the two-clones
paragraph below says. When another device's claim is the newest, the board adds `remote:
lead claimed on <device> (<person>) <age> ago`, and, when this device also records a lead, a
`coord: the lead is on <device> now` line. A `lane lead` here takes the lead back: it stamps its
claim with now, or one second past the newest claim another device holds in the snapshot when
that is later (that device's clock may run ahead), and when its sync brings a newer claim still,
it stamps past that one and syncs once more. That holds for a clock up to 5 minutes ahead. A
claim more than 5 minutes ahead is left out only until this device's clock comes within 5 minutes
of it: from then on it counts, and it outranks every claim stamped before it, a `lane lead` here
in the meantime included, so the lead goes back to that device. `lane lead` doesn't stamp past
such a claim: its stamp would then sit more than 5 minutes ahead of every correct clock and be
left out there too. The fix is the skewed device's clock.

**The lead's notes (PR 3c-2, 2026-12-13).** The lead's STATUS.md and PLAN.md, committed on the
lead branch, move with the lead between devices through the coordination repo, never through a
public ref. Every sync that publishes first reads every
device's ledger as just fetched: when this device's claim is the newest (the rule above), its
ledger carries `projects/<key>.notes/` with STATUS.md and PLAN.md and a `meta.json` (branch,
commit, claim, UTC time, each file's sha256). The notes are the main checkout's working-tree
STATUS.md and PLAN.md (read without following a link), and only while the main checkout has the
branch its STATUS.md's `Lead branch:` line names checked out and both files are byte for byte the
ones committed at that branch's tip (a file missing on both sides counts as equal). Every ref
(`refs/heads/*`, `refs/remotes/*`, HEAD) sits in the shared git dir, which any lane's sandbox can
write, so a lane could commit its own STATUS.md onto the lead branch; it can't write the main
checkout's tree. When the check fails (another branch checked out, uncommitted edits, a tip that
differs from the tree), the sync warns once with the reason, publishes no new notes and leaves
the ones it published before as they are, unless another device has claimed the lead at or
after the claim they went out under (their `meta.json` names it) and that claim isn't the one
this device holds now: those are an earlier lead period's, so the sync removes them and says
which device claimed since, and they never go out as the newest claim's. The warning says what
the push did: kept, removed, none published before, or nothing pushed. When this device's claim isn't the newest, the sync
removes its notes. Each blob is hashed again before it goes, and one whose bytes don't hash to
its name (a loose object a lane planted) refuses the sync, as a file past 1 MiB and a tripwire
finding do: nothing is pushed. A ledger whose lanes, claim and notes are unchanged (meta.json's time aside) pushes
nothing. The snapshot holds ledgers only, so the notes never reach `coord.json`. After each push
or pull, the device records the sha256 of both files (its base) in `lead-notes.json` beside the
claim in the state dir.

Taking the lead over: the giving lead runs a bare `lane sync` before it stops, so its last notes
are published. Then the taking device's explicit `lane lead` (from the lead's session, in the
main checkout) runs the tamper checks, fetches, and reads the notes of the device whose claim is
newest, ranked with this device's own claim (the rule above): when this device's own claim is the
newest (it took the lead since), nothing is pulled, so an older lead's notes, still on its device
branch until its next sync, never land over this device's. A file that doesn't match its
meta.json's sha256 refuses. It compares them with
its own notes (the main checkout's working tree when it has the lead branch checked out, else
the branch's tip) and its base (with no `lead-notes.json`, the base tip's notes, since a lead
branch that differs from main only by notes loses nothing). The base tip is the commit the
remote names now (`ls-remote`), read from the shared store with the commit, its tree and each
blob hashed again, never `refs/remotes/origin/main`, which any lane can move. When the remote
can't be asked, or the store lacks that commit, or an object doesn't hash to its name, there is
no base tip to fall back on, and a refusal says so:

- no notes there, or no coordination repo: the lead is taken as before;
- theirs equal this device's notes or its base: nothing to pull;
- this device's notes equal its base, or the base tip's (nothing unmerged to lose, as after its
  lead branch merged and main's notes moved on): it writes theirs into the main checkout and
  commits only those two files on the lead branch (`STATUS, PLAN: the lead's notes, taken over at
  <commit>`, naming no device, since a private repo's lead branch may be pushed), then records them as its base;
- else both sides changed: it refuses, naming both commits and times, and takes no lead. Make
  the lead branch's STATUS.md and PLAN.md hold both sides (the refusal names the `git show` of
  theirs in the coordination copy), commit, and rerun `lane lead`.

Before writing anything, it also refuses when the main checkout isn't on the lead branch or
either file has uncommitted changes (a lead branch moved under the checkout reads as those), or
when git has no `user.name` or `user.email` set: git would guess an address from the hostname, and
the lead branch may be pushed. `lane sync-main` refuses on that too, before its merge
commit. A device with no local lead branch (its first take-over)
is told the exact `git switch --no-track -c <lead> origin/main` to run (tracking origin/main would
let a plain push aim at main under some `push.default` settings); `lane lead` never switches branches
itself. Then it takes the lead and syncs, which publishes the notes from here. When the fetch
fails (offline, or the coordination repo unreachable), the lead is taken on this device only: no
claim is stamped, so other devices still see their lead and this device publishes no notes over
ones it never read. So it is when the fetch works but the sync that publishes the new claim fails
(or the second one, after a stamp past a claim ahead): the claim is taken back to the one stamped
before (removed when there was none), since a claim no other device saw would win this device's
later syncs and publish its notes over newer ones. Rerun `lane lead` once the sync works. The
`--expect-sid` heal and the
implicit take of a lead act never pull.

**`lane addr` for a session on another device.** `lane addr lead`, when the newest claim is
another device's, and `lane addr <id>`, for a lane no record here holds that another device
lists, print the key (`<project>/lead/<device>`, the claim's device, or `<project>/<id>`) on stdout instead of a `uds:` address.
Stderr names the device, the claim's or ledger's age and the send rule: run ListAgents again and
send to the live Remote Control row whose name starts `"<key> · "`, by its full name and
`[ref]`; a bare key doesn't reach it. It reads this device's lane records, the repo's config
(through git with no global or system config) and the snapshot, with no network and no write, so
it works sandboxed. With no
project name, no coordination repo or no snapshot, it answers as before.

**Inbound messages.** settings.json sets `"crossSessionInbound": "accept"`, so a message from
another session lands with no approval prompt in the receiver, and an unattended lane isn't
stalled by one. The trade-off: any session on the account, on any device, can message any other
without a prompt, so a session that read hostile content could try to steer others. Peer
messages stay data, never commands. `isolatePeerMachines` stays unset.

Known limits: the snapshot is as old as the last sync, which the board says. A device that never
syncs again keeps its last ledger on the board, with its age. The ledger lists only the live
lanes of repos opted in with `--push-ok`; another repo's lanes stay off every other board, once a
bare `lane sync` there has emptied any ledger it published while opted in. A lead claim publishes
from any repo. Two clones
of one origin on one device share a project key. Two opted-in ones replace each other's ledger at
each publish. A clone not opted in never replaces a ledger another clone wrote, so while one is
there its lead claim isn't published (its sync says so). The checkout id can't tell another
clone from this same clone after a move or a new `coord.salt`, so either makes its own old ledger
read as another clone's, and its claim stops publishing. Then, if it is the only clone, take the
ledger back: `lane init --push-ok`, a bare `lane sync` (which publishes the repo's lanes until the
next sync), `lane init --no-push-ok`, and a bare `lane sync` again. `--push-ok` also turns on the
standing push OKs (a private repo's lead branch, and `lane/<id>` branches for `lane new`) until the opt-out, so
run the four back to back, with no session pushing or running `lane new` meanwhile. Keep one clone per project per device, with its lanes as worktrees. A session with no summary yet (no
cached label and an empty prompt) is titled with the bare key, which the send rule misses until
its next prompt. A `lane lead` whose fetch fails takes the lead on this device only and stamps
no claim: other devices still name their lead, and this device's syncs publish its notes only
while a claim it stamped earlier is still the newest, so they never pass over notes it never
read. Rerun `lane lead` once the fetch works to claim the lead and pull the newest notes. A
`lane lead` whose claim publish fails takes its claim back, as above; when the coordination repo
did take the push and only the reply was lost (or the first sync published and the second
failed), it holds the newer claim while this device keeps the older one, and this device's next
sync republishes the older one. A
`lane handover` rerun once the worktree is gone judges and names the branch in `handoverBranch`,
which lives in `lane.json`, so a lane's sandbox can write it. It is read only then, at the same
trust as `lane.json`'s `branch`, which every handover names. Whatever branch the receiver is
told, its `lane new --reuse-branch` verifies the checkout against origin's tip of it, fetched into
a fresh store no lane can write (LR7), so a wrong name gets origin's branch of that name, never
unverified bytes. The notes' check compares the main checkout's working-tree bytes with the
blobs at the lead branch's tip, with no checkout filter applied: in a repo whose `core.autocrlf`
or `.gitattributes` (a `text`, `eol` or smudge filter) changes STATUS.md or PLAN.md on checkout,
the two never match, so no new notes are published and each sync warns why.

## macOS (lane macos-port, 2026-11-30)

macOS has no `/proc`. There, lanelib reads every process fact this doc says comes from `/proc`
(pids, start, cwd, argv, environment, listening sockets, open files, boot) from
`skills/lanes/scripts/procmac.py`, which calls libproc and sysctl through ctypes. Tests that pass a
fake `/proc` tree keep the Linux reader on both systems.

**Fail closed.** What procmac can't read raises `lanelib.CantTell`, which is not an `OSError`, so
no handler reads it as "gone". It reaches `lane` as a one-line refusal with exit 1. Three places
choose otherwise: `take_lead` warns and leaves the lead where it was; a signal whose target's start
can't be read is not sent; and `lane serve`, when it can't read the server it just started,
SIGKILLs that server's session group by id (its leader is still unreaped, so the id is still
serve's). `pids_visible()` is True only once `procmac.self_check()` reads its own process and its
parent, so `done`, `park` and `go` refuse on a Mac where that fails, as they do in the sandbox.
`SANDBOX_RUNTIME=1` marks sandboxed Bash there.

**Start times.** A macOS session file's `procStart` is a UTC ctime string with 1 s resolution,
not clock ticks. `lanelib.start_matches` is the one compare of a stored start with a live one;
the lead record and `lane lock`'s held entries store procmac's live start in microseconds.

**Known limits.**
- No pidfd: `signal_proc` rechecks the start just before `kill`, so a pid reused in between
  is hit.
- No `O_PATH`: dirs that lanes only walk through open `O_SEARCH` there (`lanelib.O_WALK`),
  which also passes an execute-only dir.
- macOS's `openat` with `O_CREAT` and no `O_EXCL` fails with ENOENT for the loser of a race to
  make the name, so two lane commands making one lock file at once lost one. Every such open
  goes through `lanelib.create_at`, which retries: the name exists by then.
- `os.waitid` exists only from Python 3.13, and `lane serve` refuses without it. `lane` re-runs
  itself under Homebrew's python, which is newer.
- Claude's process name on macOS is its version string (`2.1.332`), so a session is known by its
  session file, never by name.
- macOS hides the environment of Apple's own binaries, such as `/bin/sh` and `/bin/sleep`,
  even from their own user (their argv still reads, but procmac reads the two as one).
  `lanelib.env_hidden` tells such a process from a gone one. No `LANE_SERVE` token can be read from one, so `lane serve --stop` and `lane done`
  can't prove it a serve's: after ending what they can prove, they name each member of the
  serve's session whose environment is hidden (pid, name, cwd) as left running, never signal it,
  and exit 0, so end it yourself. A `--stop` that can't end the serve (a hidden shell restarting
  its server) names them in its refusal. In the lane's dir, one no lane session started refuses
  `done` before any signal, as any process whose environment can't be read does.

## Layout

Claude Code treats every path under `.git/` as a "sensitive file", so Edit/Write there always
prompts and no allow rule lifts it (spike S2). The prose therefore lives in the lane's own
worktree, in the session's cwd, where the Edit tool works with no prompt. The CLI-owned data
stays in the common dir, which sandboxed Bash can write (S1).

```
<lane worktree>/.lane/          hidden by `/.lane/` in the shared <common-dir>/info/exclude (no repo footprint)
  STATUS.md                     the lane's prose (templates/LANE.md): Brief, State, Decisions, Asks for Hayden, Not mine, Next
  PLAN.md                       the lane's working design (optional)
  artifacts/                    evidence that rulings point at (mocks, shots, gate logs)
<lane worktree>/.lane-serve/    `lane serve` logs, <port>.log, gitignored by a `*` inside

$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.toml
                                the config: root, setup cmd, port range, block, live-lane cap, base
                                (<remote>/<branch>, default origin/main), locks, autopass,
                                model, effort, trial-link, trial-locks, lock-tickets,
                                heavy-<lock>, short-run, status-limit, tray, plan-start; written only
                                by a bare `lane init`
$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.lead.json
                                the lead record: the main-checkout session that last acted as
                                lead, written only by bare `lane` commands ("One lead per main
                                checkout")
$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.closing/<id>.json
                                the pane shells a `lane done` of lane <id> proved the lane's,
                                kept for a rerun until the close completes (a `lane park` keeps
                                its own there the same way)
$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.parked/<id>.json
                                lane <id>'s parked flag ("Parked lanes"), written only by a
                                bare `lane park`, removed by `lane open`, `lane done` and
                                `lane handover`
$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.tickets/<ticket id>.json
                                a one-use lock ticket ("Heavy-run guard and lock tickets"),
                                written only by a bare `lane go`
$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.served/<id>/<port>.json
                                what `lane serve` started on a port ("Ports and `lane serve`"),
                                written only by a sandbox-off serve, removed by `serve --stop`
                                and `lane done`

<common-dir>/lanes/             CLI-owned; written by `lane` and by hooks, never by the Edit tool
  .lock                         flock for every CLI write (claims are atomic)
  _locks/<name>                 one flock per shared gate (`lane lock`), holding the exclusive holder's line
  _locks/.queue/<name>/         its queue: `.mutex`, a ticket `t-<seq>-<ex|sh>-<token>` per waiter and
                                an `h-<token>` per shared holder, each flocked by its owner
  <id>/lane.json                id, branch, path, base_sha, port, block, claims[], state, sessions[], created/updated, opened
  <id>/spent/<ticket id>        a ticket's spent mark, made by the `lane lock` that spent it
  <id>/mirror/                  copy of <lane>/.lane/, refreshed by a Stop and SessionEnd hook: what is
                                left after a raw `git worktree remove`, which deletes ignored files
  _closed/<id>-<date>/          lane.json + .lane/ archived on `lane done` (state merged or
                                abandoned) or `lane handover` (state handed-over)
```

JSON for the fields the CLI owns (models alter JSON less than Markdown), Markdown for the prose.

A repo set up before the config moved (it held `<common-dir>/lanes/config.toml`) reads as plain:
the hooks go quiet and every `lane` subcommand says to re-run `lane init`. The old file is never
read, since sandboxed Bash could have written it: run `lane init` with the flags you want, without
copying its `setup` or `root` unread, then delete it. Requests a lane claims are short tokens
(`42`, `#42`, `ABC-7`); `claim` refuses anything else, since a record holding it is left out.

## Spike results (Step 0)

Run 2026-10-11 on Claude Code 2.1.296, with `claude -p` in a scratch repo with a sibling lane.

- **S1, sandbox:** a session rooted in the lane needs **no** `allowWrite` rule. Sandboxed Bash can
  `git commit` and write `<common-dir>/lanes/`, while Claude Code itself keeps `.git/hooks`
  ("Read-only file system") and `.git/config` (lock refused) unwritable. The old "lane commits
  need the sandbox off" came from sessions rooted in the main checkout.
- **S2, Edit/Write under `.git/`:** always "a sensitive file", prompting even with an
  `Edit(//abs/.git/lanes/**)` or `Edit(**/.git/lanes/**)` allow rule (Write rules don't apply to
  file checks at all). Hence the in-lane `.lane/` above. A Write to `<lane>/.lane/STATUS.md` in
  acceptEdits mode succeeds with no prompt, and the shared `info/exclude` hides it
  (`git status --ignored` shows `!! .lane/`).
- **S3, `excludedCommands`:** `lane new` fetches and `lane ls` asks gh for PR state, and both
  need the credential the sandbox hides; `ls`, `open`, `done`, `addr` and `lead` also need to
  see other processes. PR 1 excluded `lane *`. PR 2 narrowed it to `lane init`, `new`, `adopt`, `ls`,
  `open` and `done` (lane-addr added `addr`, two-sessions `lead`, park `park`, two-machine `handover`, lock-guard `go`, DA15/DA16 `sync-main` with a PR number, and ports' PR 2 `port ls` and `port who`, which read other processes' sockets), each by name, because `lane lock -- <cmd>` must stay sandboxed: under
  `lane *`, any command wrapped in it ran sandbox-off without the `dangerouslyDisableSandbox`
  flag the delete guard checks. `whoami`, `claim`, `release`, `who`, `note`, `asks` and `lock`
  touch only `<common-dir>/lanes/` and the lane's `.lane/`, which a lane-rooted sandbox can
  write (S1). A sandboxed (piped) `ls` says what it skipped; `new`, `port`, `open`, `done`, `park`, `handover`, `go`, `sync-main`, `addr` and `lead` refuse.
  `serve` has no entry: it refuses in the sandbox and runs only when its caller turns the
  sandbox off, so each start meets the usual approval ("Ports and `lane serve`").
  `park` fetches, asks gh, sees and signals the lane's sessions and writes its flag in the
  state dir, so it needs all three; `handover` does the same and removes the worktree.
  `trial` must stay sandboxed too, and refuses to run anywhere else (the `lane trial` section).
  `new` and `adopt` also run the config's `setup` command through a shell, sandbox-off, and
  `new` makes its worktree under the config's `root`. So the config lives in the state dir, not
  the common dir: sandboxed Bash can read it but not write it, and only a bare `lane init`
  (whose flags the permission gate sees) writes it. Everything else the sandbox-off subcommands
  and the hooks act on is sandbox-writable (every `lane.json`, the refs, the main checkout,
  `.worktreeinclude`), so it is checked before use:
  - A `lane.json` must pass `lanelib.record_problem` (its id is its dir's name, its branch can't
    be read as a git option, its path is absolute, and so on), or every command and hook leaves
    it out, and `lane ls` names it. A `lanes/<id>/` folder with no `lane.json`, a record that
    can't be opened and a `lanes/` that can't be listed are left out the same way
    (`Repo.lanes`), since the lane may be live: put the record back, or move the folder out of
    `lanes/` and `lane adopt` the worktree. The tools never show such a folder themselves: `new`
    and `adopt` rename it into the list with its record inside, and `done` renames it out before
    it deletes it. `ls`, `who`, `asks` and `trial` warn of each. While one is left out, a merge or `gh pr ready` in
    the repo refuses (`hooks/handoff_gate.py`), a push from that lane asks where
    `lane init --push-ok` is on (`hooks/push_guard.py`),
    and what it holds can't be told: `new`,
    `adopt` and `claim` refuse to hand out a claim, port or cap slot, `port ls` and `port who`
    refuse (a block can't be checked against one that can't be read), and a checkout outside
    the main one that matches no record can't take itself for unregistered (`handoff-check`
    fails, `pass-respawn` refuses). Two records sharing a path only count there when the
    path is that checkout's. The main checkout is always `main`, checked before any record,
    and a record whose path is the main checkout, holds it or sits inside it is left out.
  - A lane's path must be a real worktree of this repo, outside the main checkout and any other
    lane, before `open` starts `claude` there, the setup runs there, files are copied there, or
    `done` archives and removes it.
  - **Files a clean status doesn't show** (`lanelib.hidden_files`). `git status` says nothing of a
    file flagged assume-unchanged or skip-worktree, nor of one the shared `info/exclude` ignores,
    and every worktree reads that one file, so a line one lane adds for itself covers the others'
    files too. Nor does it name a real file that the global git ignore's lines for the sandbox's
    stubs cover (`git/sandbox-stubs.ignore`: a first `.mcp.json`, say). `done`, `handover`,
    `lane next drop` and `adopt` delete a checkout on a clean status, so each refuses over such a
    file, `--abandon` or not, and `handoff-check` fails in a lane until the record names it. What
    the repo's own `.gitignore` covers is disposable as before, and the lines `lane` and Claude
    Code write to `info/exclude` are known by their exact text (`TOOL_EXCLUDES`). An ignored file
    that is the same in the main checkout (for `drop` and `adopt`, in the lane) is no loss: `new`
    and `lane next start` copy `.worktreeinclude`'s matches from there, whatever ignores them. A
    copy that differs refuses, one gone stale too. Nor is a hidden dir with no file in it, or a
    flagged file missing from the disk (a sparse checkout's). Commit the file (`git add -f` for a
    hidden one), move or delete it, or clear its flag. git compares no content for the listing,
    so it runs no filter the repo's config names; the copies are compared byte for byte, never
    through a link. In the next checkout, `drop` and `adopt` (one that finishes an adopt cut
    short too) also refuse over a `.lane/` in the tree, which no archive keeps, a file in
    `.lane-next` beside the tree, a submodule checked out there, whose commits may be nowhere
    else, and a `tree/.git` that names another repository, whose status says nothing of the tree.
  - A record dated more than 10 s ahead of the clock (`lanelib.dated_ahead`) refuses `done`,
    `park` and `handover` of a lane with a session (each runs `handoff-check` before it ends one),
    lights `handoff?` and fails `handoff-check`: no later turn, commit or merge would read as
    newer than it. Writing it again clears it; `done --abandon` skips it, as it skips
    the turn check.
  - `addr --repo`'s path is one the guard never judged, so its one git runs with
    `lanelib.HANDED_ENV` and git's ownership check, and the path must sit in the main checkout
    of the repo git names ("Bug reports from other repos").
  - `new` branches from the commit `ls-remote` reports for the base after a fetch, never from a
    local ref, and refuses when the fetch fails. Other git calls get refs in full
    (`refs/heads/<branch>`, `refs/remotes/origin/main`) after `--end-of-options`.
  - `new` and `adopt` copy `.worktreeinclude` matches by directory fd with `O_NOFOLLOW` on both
    sides. A symlink is copied as a link (a relative one made absolute), never read through, so
    the sandbox's read deny still holds at its target; anything not a regular file is skipped.
  - A symlinked `lanes/`, `lanes/<id>` or `info/exclude` is refused; a symlink at `mirror` is
    never read, and the hook replaces it.
  - Sandbox-off, whatever `done` and the mirror hook remove, rename or write in the lane's
    worktree, `<common-dir>/worktrees/` or `<common-dir>/lanes/`, and every write of
    `lane.json` or open of the lock file by any `lane` command, goes by name under a directory
    fd, reached from `/` or the main checkout with `O_NOFOLLOW` at each step (and no `..`); a
    record is copied by fd at every level. A lane's sandbox can
    write all three, so a check of a path there can't hold until its use. No message of `done`
    or the mirror offers a removal by path (a test scans the CLI's messages).
  - `done` signals a process only on kernel facts (`/proc`) and Claude Code's own files (session
    files, transcripts), never on `lane.json` (the pieces, `lane done`).
  - An accepted limit: `is_live` trusts `lane.json`'s path, so a lane that points its own path
    at a missing dir drops out of `new`'s cap count. Counting by `git worktree list` wouldn't
    close it, since git's worktree admin dir is sandbox-writable too.
  PR 3 adds `pass-respawn` to `excludedCommands` (bare and with arguments): it needs the tmux socket and
  the session's processes, and its docstring lists what it reads and why each input is safe.
  The excluded-command inventory (2026-10-13, `tests/delegation/command_inventory.py`) adds three
  asks: `lane init --setup` names the command each new lane runs, `lane init --root` moves where
  lanes live, and `lane done --abandon` closes unmerged work. The push guard's PR adds
  `lane init --push-ok`, which turns on the standing push OKs, and the coordination PR adds
  `lane init --coord-repo`, which names where `lane sync` pushes this device's ledger. The size
  check's PR adds `lane init --status-limit`, so no session lifts its own size limit unasked.
  `lane init --tray` and `lane init --plan-start` ask too. The rest of `lane` asks nothing.
  The excluded-command guard (docs/delegation.md) then let `ls`, `port`, `new`, `adopt`, `open`, `done`,
  `park`, `handover`, `go`, `sync`, `sync-main`, `addr` and `lead` take allow rules, so the classifier never refuses them: an allow rule skips the
  classifier, and the guard checks each call's git config, PATH and cwd first. The asks
  still win.
  A lane that installs from its worktree (`lane lock install -- ./setup.sh`) points the installed
  hooks, skills, agents and bin at files its own sandboxed Bash can write, so the install adds the
  lane's copies of the `~/dotclaude` paths to `denyWrite` and to the Edit deny rules
  (`merge-settings.py --checkout`); the lead's reinstall from `main` drops them. So a lane can't
  edit its own hooks, skills, scripts or tests while they are live, with the Edit tool either. To
  fix a bug in them it asks the lead to reinstall from `main`, edits, tests and commits, then
  installs again at its turn. In 30 days to 2026-12-26, 7 of 81 lane installs had such an edit.
  It must not write them with sandbox-off Bash instead. If a broken hook stops every session,
  Hayden runs `./setup.sh` in the main checkout from his own terminal. While the lane's install
  is live, its own sandboxed rebase, merge or switch that touches those paths fails or half-applies,
  as in `~/dotclaude`: run it after the lead's reinstall. The git guard (`hooks/git-protected-guard.sh`,
  docs/delegation.md "The protected-path git guard") refuses such a command before it starts and
  names the paths. Its message offers a rerun with the sandbox off, which is not for a lane that
  holds the install: a conflict would put markers in hooks that every session runs.
- **S4, compaction:** a SessionStart hook matched on `compact` gets its `additionalContext` to
  the model after `/compact` (`/compact` piped into `claude -p --resume` triggers a real
  compaction). `lane-identity.sh` on `compact` is therefore the safety net for an unplanned
  auto-compact.
- **S5, fork:** `/branch` and `claude --resume <id> --fork-session` start a new session id from
  a copy of the parent's transcript and fire SessionStart with source `fork` (probed on 2.1.317,
  interactive `/branch` and `claude -p`). The hooks run, so `CLAUDE_ENV_FILE` exports apply and
  `lane-identity.sh` registers the fork in `lane.json` as `source: "fork"`, but none of their
  `additionalContext` reaches the fork's model: its transcript gains no hook entries after the
  copy. A fork still knows its lane from the parent's identity line in that copy. The parent's
  session-registry entry is removed at the `/branch` and the fork's is written.
- **Session facts** for `handoff-check`: `~/.claude/sessions/<pid>.json` carries `sessionId`,
  `cwd`, `startedAt` (ms), `status`, `tmux` (`session:@window.%pane`) and
  `messagingSocketPath`. A session's own shell also has `$CLAUDE_CODE_SESSION_ID`. A file that
  won't read as a JSON object (read again once after 0.1 s, for a torn rewrite) and is named
  for a present pid (running or stopped), or for no pid, fails `handoff-check` unless a readable one names this
  session, and makes liveness unknown for `lane open` (which refuses) and `lane ls`. Where pids
  are visible, a dead pid's file is ruled out at once; sandboxed, every unreadable file counts.
- **Addressing** (lane lane-addr, 2026-10-13): a ListAgents name is the session's title, which
  `session-title.sh` rewrites as the summary changes, so a name goes stale between turns (a
  lane's send to the lead failed "not reachable"). The messaging socket holds for the life of
  the process: SendMessage takes `uds:<messagingSocketPath>` (tested lead to lane and back).
  `lane addr <id|lead>` prints it for the one session whose file's `cwd` is in the lane's
  worktree (or in the main checkout, agent worktrees included, for `lead`). That `cwd` is the
  launch dir: a Bash `cd` moves the session's working directory and its hook payloads, not the
  file (every live session's file `cwd` matched its process cwd, probed on 2.1.296). Session
  files outlive their process
  (74 files against 7 live sockets on one machine that day), so a file counts only when its
  pid runs with the `procStart` it records, neither exited nor stopped, and its socket is on
  disk, printable and ours. A stopped session (Ctrl+Z) is named in the refusal with its window,
  "fg it there", in place of the `lane open` hint, since `open` refuses beside it. A pass makes
  a new pid, so callers resolve it before each send. It runs
  sandbox-off, since a sandboxed command has its own pid namespace and sees no other process.
  The id `lead` is reserved for new lanes. In the main checkout, `lead` picks the lead ("One
  lead per main checkout"). `--repo PATH` looks in the lanes repo whose main checkout holds
  PATH instead of the cwd's, so a session in another repo can reach this one's lead ("Bug
  reports from other repos").

## The pieces

- **`lane` CLI** (`skills/lanes/scripts/lane`, shared core in `lanelib.py` beside it). Every write
  takes the flock, so two `lane claim 42` calls can't both win. `lane new` reserves the ports and
  writes `lane.json` under the lock, then runs the setup command outside it, so a slow
  `npm ci` never blocks a claim; a failed setup leaves the lane registered for a retry or
  `lane done --abandon`. Before any of that, `new` refuses a branch name any PR has used
  (`gh pr list --head <b> --state all`): `ls` labels a lane by its branch's newest PR, so a new
  lane on a merged PR's old head showed as that PR merged, which can start a false post-merge
  chain (lane branch-reuse, 2026-10-19). It asks after the fetch has proved the network up, and
  refuses when gh still can't answer (no login, a remote off GitHub, a reply that won't parse),
  as it does on a failed fetch. `--reuse-branch` skips the refusal (Hayden's picks), starts the
  lane at origin's branch when origin has it and its tip is no merged or closed PR's head, or is
  also an open one's ("Lanes on several devices"), and marks the
  lane `reused` in `lane.json`, so `ls` judges its merges past a full PR list as an adopted
  lane's ("What it can't tell"). After the setup (which may set a `core.hooksPath`), `new` checks the
  worktree as the excluded-command guard will judge the lane's own calls, prints the Edit deny
  rule each dir needs and seeds it into the record's Asks for Hayden, as does `adopt` finishing a
  setup-failed lane; adopting another worktree only prints them (docs/delegation.md, "The
  excluded-command guard"). `lane done` sets the base as the branch's
  upstream before
  `git branch -d`, so `-d` judges the branch against what was merged rather than the main
  checkout's possibly unpulled HEAD.
- **`lane open <id>`** (from `hq-open`) runs `tmux new-window -P -F ... -c <lane> -n <id> -d --`
  (no `-d` under `--focus`) with the absolute `claude` path (tmux's PATH lacks `~/.local/bin`),
  `[--model M] [--effort E]` (Model and effort, below), `--permission-mode plan` and a first prompt
  to read the record and plan its brief. The window stops at Claude Code's "trust this
  folder?" dialog unless the lanes root (or a parent) is trusted; a trusted parent covers every
  lane under it (probed 2026-10-11, 2.1.296), so `lane init` prints the one-time line that
  trusts the root. It refuses a stale or `setup-failed` lane, one a `new` or `adopt` is
  finishing or a `done` is closing, one that still has a marker of `new`'s, whatever its
  `lane.json` says (LR7), and a lane with a live session (naming its tmux target, a stopped one marked `(stopped: fg it
  there)`; `--focus` selects that window instead).
  Sandboxed, it can't see other sessions, so it refuses and asks for a bare run; `--print` still
  prints, warning that the command may duplicate a live session. It stamps only
  `opened` in `lane.json`. The window is derived from the live session's `tmux` field on each
  `lane ls`, never stored (invariant 4): a stored window id drifts the moment the window closes
  or tmux renumbers it.
- **Model and effort** (lane lane-model, 2026-10-15). `lane init --model M --effort E` stores repo
  defaults in the lanes config (`model`, `effort`; an empty value removes one), and `lane open <id>
  --model M --effort E` overrides them for one launch (an empty flag skips the default). Both go to
  claude ahead of `--permission-mode plan`. A model must be an alias (`default`, `opus`, `sonnet`,
  `haiku`, `fable`, `opusplan`) or a `claude-` full name, and an effort one of `low`, `medium`,
  `high`, `xhigh`, `max`. `opus`, `sonnet`, `fable` and the full names also take `[1m]` (quote it:
  zsh globs the brackets); `default[1m]` fails at its first request, and `/model` says `haiku` and
  `opusplan` have no 1M form (probed 2026-10-15). The check is strict because a bad name fails where
  nobody looks: claude stays up in the detached window and shows "There's an issue with the selected
  model" at its first request (spike S1). A typo inside a full name still gets through. `open`
  refuses a pick for a lane with a live session, since `/model` or `/effort` in its window is what
  changes a live one.

  The baseline `settings.json` pins the model with env `ANTHROPIC_MODEL=opus` (lane model-pin,
  2026-10-23). Claude Code reads it at startup ahead of the `model` key that `/model` saves (probed
  on 2.1.309), so a `/model` moves only its own session. `/model` still says the pick is "saved as
  your default for new sessions" and writes the key, then adds that `ANTHROPIC_MODEL` is set and new
  sessions use it (checked live on 2.1.310): nothing reads the key while the pin stands. A `--model`
  flag beats the pin, so `lane open --model ''` starts a lane on Opus. The effort has no pin:
  `/effort` still sets the default for new sessions.

  A plain pass keeps the pick (`carried_pick` in lanelib, which pass-respawn, `claude-restore` and
  `claude-saved` share), for each flag the old claude launched with, read from its `/proc` command
  line, and for the model after a `/model` even when it launched without one, since the fresh
  claude would otherwise take the pin (Hayden's pick, 2026-10-23):
  - After a `/model` (for the effort, a `/model` or `/effort`) in the transcript, it carries what
    the last main-chain assistant entry since ran with (`message.model`, `effort`). That id loses
    what an alias or a 1M form means (`opusplan`'s switch per mode, `sonnet[1m]`), so the model is
    instead the `/model`'s own argument, whenever it is a name `lane open` would accept and could
    have run as the id. A pick from the menu has no argument, so it carries the id, and an
    `opusplan` or 1M form picked there loses its meaning. The user's saved default is never read: it
    is machine-wide, so another session's later pick of the same family would pass for this
    session's. When no usable entry follows (a `<synthetic>` one, a model that takes no effort, an
    id that isn't `claude-`), the effort drops to the default the command saved, and the model
    carries the `/model`'s argument if `lane open` would accept it (the pin would undo the pick),
    else it drops to the pin.
  - With no such command, it carries the launch value, except a model the last entry can't have run
    as (an alias of another family, another full name; a dated id such as
    `claude-haiku-4-5-20251001` fits `claude-haiku-4-5`). That is a change the transcript can't
    show, such as one before a `/clear`, which starts a new transcript in the same process; then it
    carries the id that ran. A change there within the launch alias's family (`opus` to
    `claude-opus-4-8`) can't be told from none, so it reverts. The effort has no such check: Claude
    Code moves it without a command (a level per model, a one-turn bump), so an `/effort` before a
    `/clear` reverts too. A session launched without `--model` has no launch value to check, so a
    `/model` before a `/clear` reverts to the pin.

  Only an accepted `/model` reaches the transcript (a refused one leaves no entry), and only Claude
  Code's own command entry counts, never a prompt or a tool result that quotes its tag. The
  transcript is read just before the respawn, as the resume mode is, so a `/model` during the
  passing turn counts; a launch value that can't be passed on refuses at the call. A session
  launched without the flags respawns bare unless a `/model` carries. Hayden picked this over a
  plain copy of the flags (which undoes a mid-session `/model` at the next pass) and a stored
  per-lane pick (the same flaw, plus new state). How each case comes out:
  - a plain pass or an auto-pass: the pick holds; a compact pass keeps the same process;
  - a `/model` or `/effort` mid-session: the new pick holds at the next pass; across a `/clear`,
    only a model the launch value can't have run as does (with no launch `--model`, none does);
  - a default changed after a lane opened: that lane keeps its launch pick until `/model` or
    `/effort` in its window moves it;
  - the lead's main checkout: no repo default reaches it, and it carries what it launched with
    or a `/model` since;
  - a tmux restart, or a reopen from the shelf: the pick holds, as below.

  A tab restore (`tmux/claude-restore`) and the shelf's Open (`tmux/claude-saved`) keep the pick
  the same way (lane restore-effort, 2026-10-17). A bare `claude --resume <id>` drops the effort to
  the default (spike S3, again on 2.1.302) and, under the pin, the model to the pin (probed
  2026-10-23 on 2.1.309; before the pin it kept the model), and the resumed claude would have no
  flags for its next plain pass to carry, so each types the flags instead (`--resume` honors both,
  probed 2026-10-17 on 2.1.302). `hooks/session-registry.sh` saves the flags the session's claude launched with, as
  `model` and `effort` in its open-sessions entry, at each SessionStart: the hook's nearest
  ancestor that is a Claude process (its session file records its own procStart, which finds a
  claude run by its versioned path, whose comm is the version; else its name is `claude`), its
  `/proc` command line, each value only in the shape a pass would pass on. `claude-saved` copies
  them into a starred or shelved chat's entry at Star, Shelve and each SessionStart. At relaunch,
  `carried_pick` reads them with the transcript, which by then is complete, by the pass's rule.
  Hayden approved launch flags plus the transcript over either alone: the flags alone undo a
  mid-session `/model`, and the transcript alone loses an alias or a 1M form and would pin a
  session launched without flags to what it last ran. How each case comes out:
  - launched without flags, or an entry from before the fields (a session started before the
    install keeps one until its next SessionStart: a compact, `/clear`, resume or fork): a bare
    resume, unless a `/model` in the transcript carries, so the pin and the user's default effort
    apply, as at a pass;
  - a field outside its shape: that flag drops, never the tab;
  - a tab with no transcript yet: `claude` with its launch flags;
  - an attach tab, or Open of a chat running in the background: no flags, since the resume
    attaches to the running session, which keeps its own pick. So does an attach tab resumed
    when `claude agents` fails and can't say whether its session runs. A chat once seen in a
    flagged tab keeps that tab's flags in its attach entry (`claude-saved track`), so after a
    reboot it resumes with them;
  - lanelib missing or broken, or `carried_pick` raising: no flags, and every tab still comes back
    (each script imports lanelib through its own link, by absolute path only).

  `claude-restore --list` and `restore.log` name the flags each tab gets. Only these two flags
  carry: `--fallback-model`, `--name` and the rest still drop at a plain pass, a restore or Open.
- **Auto-pass in lanes** (README "Auto-pass", PLAN.md "PR 4: auto-pass"). Auto-pass is on by
  default in every lane and in the main checkout of a repo with lanes, so the lead passes itself
  the same way. `lane init --no-autopass` turns it off for the repo (`autopass = false` in the
  lanes config), `--autopass` turns it back on, and `/autopass on|off` in a tab beats both. Each
  lane hands itself off through the watcher. `lane ls` shows how close each one is: its CTX
  column, after SESSIONS, is the watcher's latest count (`ctx/<session>.json`) for the lane's
  live sessions, the most urgent one when there are two, marked `*` past the soft tier and `!`
  past hard on that session's own window (`312k*`, `523k!`; the window comes from the config
  dir of the transcript its stop record names, as the watcher's does). It is `-` with no count
  (a compact blanks it until the first reply after it is counted) and `?` when sandboxed;
  `--json` has it as `ctx` (`session`, `tokens`, `tier`, `status`). The
  STATE column after it lists each live session's `status` from its session file (`busy`,
  `idle`, `waiting`, or `shell` while a background shell runs at the prompt), as `states` in
  `--json`. A stopped session (Ctrl+Z) drives none of these columns: its lane gets the `stopped`
  flag (beside `orphan` when no session runs), and `--json` lists it in `stopped_sessions`. The lead messages a lane that sits idle past soft: "context N k, run /pass". It does this by hand for now; no code
  sends that message. The lead never respawns another lane's pane for a pass, since only that
  lane holds the context its handoff needs; it reopens a lane only in the two cases the skill
  names (a parked lane at its merge turn, and on Hayden's yes a merged lane whose gate fails with
  no session left).
- **`lane lock <name> -- <cmd>`** serializes shared gates with a flock on
  `<common-dir>/lanes/_locks/<name>`, apart from the CLI's own `.lock`, taken in arrival order
  (`--shared` beside other shared runs; "Lock queue and shared holds"). The name must be listed in
  the config's `locks`, since a typo would split the mutual exclusion. Once it holds the lock, it
  writes a holder line (lane id, `main`, or the checkout's kind and path; acquire time; command), which a waiting run and the
  `lane ls` footer show. There is no pid: each sandboxed command has its own pid namespace, so a
  pid would mislead. A run that ends clears the line while it still holds the lock, so a waiter
  doesn't name it; a `lane` killed by a signal it doesn't catch (SIGKILL, SIGHUP) leaves its line
  until the next holder overwrites it. The lock fd is close-on-exec, so a backgrounded grandchild
  never keeps the lock. SIGINT and SIGTERM are not forwarded: the command shares `lane`'s process
  group, so a Ctrl-C or the Bash tool's kill already reaches it, and Go and Node tools read a
  second copy as "force quit". Two edges follow. A signal sent to `lane` alone leaves the command
  running, lock held, and a supervisor that then SIGKILLs `lane` (`timeout -k`, `terminate()` then
  `kill()`, systemd `KillMode=process`) frees the lock while the orphaned command still runs:
  signal the process group instead. And a group signal that lands after the command has exec'd
  but before `Popen` returns is replayed as pending, so the command gets it twice (blocking the
  signals around `Popen` can't tell a pre-fork arrival from a post-fork one). `lane` returns the
  command's exit code; when signal n killed the command, it lets go of the lock and dies of n
  too, so a Ctrl-C stops a calling script (bash stops only for a child that died of SIGINT, not
  one that exited 130). `--wait SECS` gives up with exit 75, which a command's own 75 matches:
  only the "gave up on lock" stderr line tells a timeout apart. A wait first retries once after
  50 ms, so one `lane ls` probe (an instant shared lock) doesn't read as a holder; two probes
  50 ms apart still can, and make `--wait 0` give up on a lock nobody runs under.
- **`hooks/lane-identity.sh`** (SessionStart, Stop, SessionEnd): the identity line, the `sessions[]`
  entry, the mirror and the end stamp, and in the main checkout the board line and the lead heal
  ("One lead per main checkout"). The identity line names the branch the worktree has checked
  out, or a detached HEAD by its commit, as `ls` and `whoami` do, since a lane that switched for a
  follow-up PR leaves `lane.json`'s branch behind. The hook asks git itself (it doesn't import the
  CLI), and only a valid branch name or a commit reaches the context: the admin dir is
  sandbox-writable. Anything else names `lane.json`'s branch and says HEAD couldn't be read. A
  compact keeps its session's entry, so the session's start (which `handoff-check` uses) doesn't
  move. The mirror is updated in place, and only what changed is copied (a file whose size, mtime
  or mode differs, a link whose target does), STATUS.md before the rest. Each copy is made in
  `mirror.new` and renamed in. No copy starts after 1.5 s, which keeps the hook inside its 5 s
  limit and lets go of the lanes lock; a later Stop goes on from there, and until one finishes the
  mirror can hold new files beside old ones, each whole. The exception is a single file too big to
  copy in the time left: the hook is killed on it at every Stop, with no log line, and what sorts
  after it is never copied. `mirror.stamp` holds a digest of the record's names, sizes, mtimes and
  modes at the last finished run, and is gone while the mirror is unfinished; `done` warns when it
  archives such a mirror. A record too big to copy whole in 5 s once never got a mirror at all. A
  cut-off run, and an entry that can't be copied, each leave a line in `lane-identity.log`. A
  `mirror.old` left by an older hook killed mid-swap is restored under the lock by the hook or
  `done`, and read in place by lock-free readers such as `lane asks`. Every step goes by name
  under `lanes/<id>/` opened by fd, so a link swapped in for it mid-run leads nowhere. It copies
  every symlink as a link and never follows one, opening each name by fd with `O_NOFOLLOW` (a file
  swapped for a link mid-copy is copied as the link), and skips the comparison when nothing in
  `.lane/` changed. Following links once copied whatever they reached (`../..`, a home dir) into
  every archive, so evidence must be real files. A `.lane` that is itself
  a symlink (a repo can commit `.lane -> ..`) is never mirrored or archived, and `lane new` and
  `adopt` refuse it. SessionEnd stamps `endedAt` before it mirrors, so a slow or failed mirror never
  costs the stamp.
- **`hooks/lane-guard.sh`** (PreToolUse `Edit|Write|MultiEdit`): denies a write through a
  symlinked `.lane` (checked on the path as given, before resolving it), a write to another lane's
  `.lane/`, any Edit-tool write under `<common-dir>/lanes/` (the lane's own included: the CLI
  owns that data), and a relative phrase added to a `.lane/` file or to the root STATUS.md of
  any checkout in a lanes repo (a lane's copy reaches main on merge). The phrase list is tight
  on purpose: `(an)?other (claude )?session`, `this session`, `the other (lane|session)`,
  `my (lane|session)`. HTML comments and code are skipped, the same lint `handoff-check` runs:
  a quoted example claims nothing. An Edit is judged on the whole file before and after (a
  fragment that starts at a closing fence would read it as an opener), with the fragments as the
  fallback when the file can't be read or replayed. It fails closed for those files only: when
  the module is missing, crashes, runs past 4 s or can't get an answer from git, the shim finds the
  repo itself (up to `.git`, through a worktree's `gitdir:` line, then a `lanes/` dir) and denies a
  write to a `.lane/` file, lanes data or the root STATUS.md. Every other edit passes, and so does
  every edit in a repo with no lanes. `lane note` still writes the lane's own record meanwhile.
- **`skills/handoff/scripts/handoff-check`**: makes "handoff done" checkable, in a lane, in main
  and in a plain repo. A status file counts as fresh against HEAD when it is newer than HEAD's
  commit, or when HEAD's commit carries it (a plain repo commits STATUS.md in the handoff
  commit). A lane's record is outside the tree, so its handoff writes the commit range into the
  record after the commit. Agent worktrees (`.claude/worktrees/`) never count as leftovers, and a
  leftover must be named by its repo-relative path. Relative identity outside HTML comments and
  code fails in a lanes repo and only warns in a plain one, where long-lived text has no peer
  to mislead. `--closing`, which `lane done` runs, judges freshness against HEAD's commit only
  and skips approval: after a `/pass`, the idle new session started after the handoff. It also
  fails on a `Keep open:` item in Next. `--gate`, which hooks/handoff_gate.py runs before
  `gh pr ready`, a merge or a non-draft create, keeps every check but dates the record by the
  session that wrote it: in a lane, the latest `lane.json` `sessions[]` entry that started at or
  before the write (none fails, and a first-item approval marker is judged against that
  session's start); outside a lane, HEAD's commit alone, where only a malformed or future
  marker fails. So the new session a `/pass` starts doesn't stale the handoff it carries. Every mode fails an unclosed `<!--` or a stray `-->`
  outside code, naming its line (`--closing --abandon` skips it). Its unpushed-commit warning follows the checked-out
  branch or detached HEAD (why: the branch switch paragraph under `lane done`), falling back to
  `lane.json`'s branch only when HEAD can't be read or names an invalid branch. It counts the
  commits that neither the base nor any of origin's refs hold, never against one pushed copy:
  a lane that switched off a merged PR's old head once warned of 431 unpushed commits, measured
  against that PR's unpruned copy, and a lane made with `--reuse-branch` would meet the same
  copy under its own name. Its size check makes the handoff skill's soft ceiling mechanical: a
  rule kept only in prose let STATUS.md pass 1,900 lines. A repo opts in per device with
  `lane init --status-limit N`, a key in the lanes config, never a file in the repo (Hayden,
  2026-12-19), so nothing lands in a shared repo and no sandboxed command can write it; the
  flag asks, so a session sets or lifts it only with Hayden's OK at a prompt. There a lane
  record past N fails, since it is never committed and has no copy to compare with, and a root
  STATUS.md past N fails only when it runs longer than its copy on the base, read with `git
  cat-file` and `GIT_NO_LAZY_FETCH` (no textconv, filter or fetch: it runs sandbox-off under
  park and /pass). So a repo opts in with a long file and passes while the file
  holds or shrinks. A base that won't resolve, or a limit that isn't a whole number of at least
  1, fails rather than opting out. Known limit: the base is the checkout's own remote-tracking
  ref, which a session can move to a longer STATUS.md; the check guards against drift, not a
  session forging refs, and a fetch puts the ref back. Every other repo gets the same check against 120 lines as a
  warning. `--closing` skips it: the record is about to be archived.
- **`lane done`** validates the id and asserts its deletes stay inside `<common-dir>/lanes/`. It
  needs commits past the lane's base, then either a merged PR whose head commit is the branch tip
  (a squash merge) or the tip in the base. The base is this device's copy of it, so the second
  counts only when `done`'s own fetch brought the base's branch; a merged PR is GitHub's word
  and needs none. The archived `lane.json` keeps each closed branch's commit (`tips`, with a
  detached worktree's as `HEAD`). An adopted lane's base is a merge-base: with nothing
  past it, its tip is already in the base, so nothing can be lost and it closes without
  `--abandon`. It can't tell "no work" from "fast-forwarded in before adoption", so its state is
  `closed`, "closed (nothing past origin/main)", unless a merged PR names that tip; `abandoned`
  means `--abandon`. While the worktree exists it refuses a lane whose record's Next has a
  `Keep open:` item, or whose record has an unclosed `<!--` or a stray `-->`, live session or not ("Who asks what"); `--abandon` closes it anyway, and a
  merged lane keeps the state `merged`. Just before the worktree is removed, the lane's Tray items go to
  the lead (`docs/tray.md`, "When a lane closes"); with the Tray on, a store that fails refuses the
  close there, for a rerun. The archive is built under a `.tmp` name and renamed into place only when
  complete. Sandboxed, `done` can't see
  other processes, so it refuses and asks for a bare `lane done <id>`. It detects the sandbox by
  `SANDBOX_RUNTIME=1` or by pid 1 of its namespace (the sandbox's `apply-seccomp` launcher, not
  init), since `CLAUDE_PID` is set both inside and out.

  `done` ends what provably belongs to the lane, so a merged lane whose session is still open
  closes in one run. One `/proc` scan sorts every process whose real cwd is in the lane:
  - **session:** a `~/.claude/sessions/<pid>.json` whose `procStart` is that pid's start time,
    with its cwd in the lane;
  - **owned:** its parent chain reaches a session (its Bash commands, hooks, MCP servers);
  - **pane shell:** a session's parent whose only children are sessions, whose own parent is a
    tmux server and which carries no foreign session id (claude-restore types `claude --resume`
    into a zsh);
  - **leftover:** started with the `CLAUDE_CODE_SESSION_ID` of a lane session, and every one of
    its descendants is ended too (a tmux server started from a lane's Bash carries the lane's
    id, and its panes run elsewhere).

  - **background job:** a session file of `kind: bg` (Claude Code's background sessions, run
    by its supervisor) whose `procStart` is the pid's start, with its cwd in the lane and its
    `jobId` the first characters of its own session id. `done` ends it, and the supervisor's
    pty host above it, with `claude stop <jobId>` before any other signal; a stop that fails
    refuses with nothing else signalled, and a job the stop leaves running is held, never
    signalled by `done` itself;
  - **pty host:** a process whose children are all background jobs (the supervisor's
    `bg-pty-host`); it ends with its job.

  A job is weighed like a session: busy or waiting refuses, and so does a turn after the
  record in its transcript. Its transcript appears only at its first turn (then carrying the
  turns it was forked from, with their times), so the turn check also reads the transcript of
  each session it came from: the one its argv's `--resume` names, under Claude Code's projects
  dir (a `←` job's), and the one its job's `<config>/jobs/<job>/state.json` names as
  `movedFromSessionId` (a `/background` job's, which starts from a pre-warmed `claude
  bg-spare` with no `--resume`). `/background` ends the host, whose turns would otherwise go
  unread. A job with neither, no transcript of its own and no `spare: true` refuses the close
  until `--abandon`, since its last turn can't be weighed. `claude stop` runs from `/` with PATH's
  absolute entries alone, before the round that sweeps claude-restore's entries, so a stop
  that fails forgets no session. `park --self` from a job refuses, naming `lane park <id>`:
  only the supervisor ends a job, and this command with it.

  A session moved to the background with `←` forks into a background job and keeps its
  interactive process as a front end, its session file naming the job (`parkedJobId`). That
  file's own status freezes at the move and stays frozen (a prompt typed in that pane runs in
  the job, and `parkedJobId` outlives the job's stop), so every reader of session files
  (`lanelib.unparked`) takes such a host's status from its job's file, and idle once no live
  job file is left. `done` and `park` then weigh the job's status, not the frozen one: the
  2026-12-19 close of a Mac lane met a host frozen busy that refused it forever. `/background`
  forks the same way but ends the interactive process. Lane lane-bg's repro on Claude Code
  2.1.353 measured each step.

  A session id is the lane's only when a session file or a transcript
  (`projects/*/<sid>.jsonl`) records a cwd in the lane. `lane.json`'s `sessions[]` proves
  nothing: sandboxed Bash can write it, and it misses a registration that timed out.

  Before any signal, `done` refuses anything else by name (pid, comm and program name, never an
  argument: one can hold a secret). The same goes for each of these:
  - a background session whose `jobId` is not its own session id's prefix, or that has none:
    `claude stop <jobId>` (its id from `claude agents`) ends it;
  - a dirty, locked or submodule worktree, which a plain `git worktree remove` would refuse
    after the kill (the dirt check runs again just before the worktree goes, as git's does);
  - a worktree git doesn't list at the lane's path though the gates find one there (its admin
    dir's `gitdir` read one way by `done` and another by git), since `done` couldn't then find
    the registration it removes;
  - a run from anywhere but the main checkout, or under a Claude session whose cwd is in a
    linked worktree of this repo or under the lanes root (outside the main checkout): only the
    lead closes lanes. Both come from git's own worktree links and the lanes config, never
    `lane.json`, which sandboxed Bash can write;
  - an install that points into the lane (below);
  - when there is something to end, a failing `handoff-check --closing`.

  With something to end, it marks the lane `closing`, which `open` refuses, and deletes each
  session's `open-sessions` entry, as Shelve does, so claude-restore never reopens it. Signals go
  through a pidfd once the start time is checked again:
  1. SIGTERM to sessions and leftovers, then a wait of up to 10 s: longer than the 5 s
     SessionEnd hooks, which run as the session's children and are left to it. A session found
     stopped (Ctrl+Z) right after its SIGTERM gets SIGCONT, since the signal waits while a
     process is stopped and its SessionEnd hooks would never run (Hayden's call, 2026-10-17).
     Each stopped process under it gets SIGCONT too: Ctrl+Z stops the whole job, MCP servers
     and tool children included, and the signals the session's exit sends them would wait
     as well. One that stops again on the terminal (SIGTTOU) still ends at step 3.
  2. SIGHUP to each pane shell after that wait (an interactive shell ignores SIGTERM). A
     restored tab draws its prompt the moment its claude exits, and a prompt can fork as it
     draws: agnoster's `$(build_prompt)` runs git in a `-zsh` child, and one refused the
     2026-10-15 close of lane two-sessions. So each shell gets its SIGHUP once it runs no job of
     its own and nothing under it holds a git file open, within 10 s. A shell still running a
     job then gets none, since the SIGHUP would reach the job too: step 3 refuses it, or sends
     it if the job has ended by then. zsh passes
     the SIGHUP on to a session still exiting, which Claude Code handles as a closing tab.
  3. Whatever survives, classified afresh: SIGTERM (SIGHUP again for a pane shell), a wait,
     then SIGKILL.

  Every signal but a session's first SIGTERM (and those SIGCONTs) is guarded: just before it,
  `done` rescans the target's process tree and holds the signal while anything in it has a file
  open in the git dir (a killed git leaves lock files). A held signal is named in the refusal,
  and a process held at step 3's SIGTERM is never SIGKILLed, nor is anything under a session
  whose signal was held. A session's first SIGTERM goes unchecked: Claude Code handles it as
  when its tab closes, running its SessionEnd hooks and ending its own children.
  Nothing is stopped for the check. tmux continues a pane process that gets SIGSTOP at once, and
  a job-control shell reports a stopped job suspended and takes back the terminal (probe on tmux
  3.7c), so a freeze can't hold a tab's session still. A git that starts or opens a lock file
  in the milliseconds between the check and a SIGKILL is the accepted residual (Hayden's call,
  2026-10-13); git removes its own lock files on SIGTERM.

  A `lane open` tab closes by itself once its claude exits. The lanes lock is never held while
  `done` waits, because every lane's hooks take it with a 2 s timeout, and `done` gives up on it
  after 30 s wherever it takes it, so a stuck sandboxed `lane claim` can't hang the close.
  Anything that survives, or that starts meanwhile, refuses the close and leaves the lane
  `closing` (rerun `done`); its `open-sessions` entries are swept either way. Last, under
  setup.sh's `install.lock` (waited for up to 30 s), `done` builds the archive under a temporary
  name from `lane.json` re-read under the lanes lock (so it keeps the `endedAt` SessionEnd
  stamped), checks the install and the lane's processes once more and removes the worktree with
  the lanes lock released (it can outlast the hooks' 2 s), then re-reads the record under it,
  moves the archive into place and removes `lanes/<id>/`. No install relinks into the lane in
  between, and a failure leaves no partial archive.

  `done` removes the worktree itself, never through `git worktree remove`: git deletes by path,
  and a process the lane left can still write the lane and the common dir, so a path checked
  at the gates may lead elsewhere by its use. The admin dir is the one real dir under
  `<common-dir>/worktrees/` whose `gitdir` resolves to the lane's `.git` path, as the gates
  resolve it (the lane's own `.git` file, which it can write, is never asked; the removal never
  goes by that resolved path). A locked one is refused, as git refuses it, even with its tree
  gone. `lane.json`'s path is sandbox-writable and
  nothing ties it to the lanes root (`adopt` takes a worktree anywhere), so the dir above the
  tree is reached by a walk from `/` with `O_NOFOLLOW` at every name, and a link swapped in on
  the way refuses the removal. The tree is renamed aside to a fixed hidden name there, then
  removed by Python's fd-based `rmtree`, which never follows a link; then the admin dir and any
  tree a trial left, by name under `worktrees/` as it was opened before the files went. The
  archive's temp dir, its rename and `lanes/<id>/` likewise go under `lanes/` and `_closed/`
  opened at the start. With no admin dir or several naming the
  lane, it removes nothing. A file it can't delete (a dir with no write permission) stops it
  partway with `lane.json` and the registration kept; the tree is already aside, so a rerun's
  gates find nothing at the lane's path, and the rerun finishes the removal, even once git
  dropped the registration meanwhile (a prune). The tree's `.lane/` goes last, so unless the
  failure was inside it, the rerun archives the whole record from the tree aside, not the
  older mirror.

  A rerun keeps what the first run proved. A pane shell's only proof is the session it ran,
  which the close itself ends, so on 2026-10-15 each rerun refused the two-sessions tab's shell
  until its session was resumed there. So once it marks the lane `closing`, and again before
  step 3's signals, `done` records each pane shell it proved the lane's in
  `<state-dir>/lanes/<repo>-<hash>.closing/<id>.json`: the boot id, the lane's id, created stamp
  and path, then each shell's pid, start time and comm. When the first write fails, it signals
  nothing and leaves the lane `closing` for a rerun; a failed second one only warns, and the
  first stands. A completed close deletes the record, or warns and names the file when it can't.

  A rerun keeps a recorded shell's class only for the same boot, lane (id and created stamp, so
  a later lane of that id never inherits it) and path, while a process with that pid, start
  time and comm runs, its parent is a tmux server and it carries no foreign session id. Every
  other process is proven afresh, as on a first run, and a recorded shell running a job still
  refuses. The record lives in the state dir because sandboxed Bash can write `lane.json`.

  Every git `done` runs in the lane takes its config from the repo's common dir
  (`GIT_COMMON_DIR`), and the lane's path must be a worktree whose admin dir's `commondir` names
  that dir: the admin dir is sandbox-writable, and a config `core.fsmonitor` would run a command
  sandbox-off. And none runs a hook: `core.hooksPath` is `/dev/null` for every git `new`, `done`
  and `park` run (the configured setup command keeps the user's environment). While the lane's worktree exists, a repo that sets `extensions.worktreeConfig` refuses
  `done`, since git then also reads the lane's `config.worktree`, which nothing overrides; a
  worktree that was gone at the checks and reappears before the remove refuses too.

  Nothing is chosen by name, start time or tmux window. A window id means something only on its
  own tmux server, and `kill-window` sends SIGHUP to everything on the pane's terminal (Hayden's
  call, 2026-10-13).

  A lane can switch branches for a follow-up PR, which leaves `lane.json`'s branch behind (lane
  tab-bar, 2026-10-14). So `ls`, `whoami`, `done` and `handoff-check`'s unpushed count go by the
  branch the worktree has checked out; a detached one (mid-rebase, say) shows `lane.json`'s branch's PR on the board. `done`
  judges that branch and `lane.json`'s, when it differs and still exists: each must pass, except
  one with nothing past the base once the other does. It refuses a detached worktree without
  `--abandon` (its commit is on no branch to judge), and refuses the remove if the worktree's
  branch or HEAD moved since the judging. It deletes each judged branch with `-d`, never the
  base's own or one another worktree has checked out, and gives a branch `-d` keeps its upstream
  back. After the close it names any Edit deny rule left naming the removed worktree, with its
  file.
- **Installing from a lane** (`install-state.py`, run by `setup.sh`). In a repo that installs
  from its checkout, the lane next in merge order tests its change by installing from its own
  worktree (`lane lock install -- ./setup.sh`). Before this, the next install from anywhere
  replaced its links mid-test. Now the links themselves are the hold, with no state file to go
  stale.
  - **Held:** while managed links point into a live lane, `setup.sh` refuses, before changing
    anything, to run from anywhere but that lane or its main checkout. A managed link sits in a
    dir setup.sh links into, and its path inside its checkout matches one that setup.sh links.
  - **Released:** the lead's `./setup.sh` in the main checkout relinks everything, which
    releases the hold. That includes a hold by a lane whose PR hasn't merged: on 2026-10-17
    #113 merged ahead of #110, and the reinstall for #113 released lane-model's install.
    setup.sh printed the release, but nothing told the lane. So the lead now notes the hold
    line on `lane ls` before it reinstalls (`skills/lanes/SKILL.md`, The lead, step 7.3) and
    tells that lane with the other nudges (step 7.6): "released your install: merge
    origin/main, then reinstall". The message waits for step 7.6 because a lane that
    reinstalled at once would fail step 7.4's check that no link points into a lane.
  - **Merged:** a run from a lane with no commit past the lanes config's base (`origin/main`)
    stops too: its work is merged, or there is none yet. On 2026-10-15 a rerun from merged lane
    pass-timeout, 3 s after the lead's reinstall from main, took the install back. It followed
    a hint printed while pass-timeout still held the install. The check runs under setup.sh's
    `install.lock`, so it judges the moment of the run, not of the hint. It fails closed (no
    git, no base ref, git past its 5 s limit), and git runs only in a lane's own run, reading
    objects only. Two misses are accepted: a merge nobody fetched yet (the post-merge chain
    fetches before it reinstalls) and a squash merge (dotclaude merges with merge commits).
    The excluded-guard hint no longer names a lane either: it says to rerun from the main
    checkout, or from the unmerged lane `lane ls` shows holding the install at rerun time.
  - **What counts as a lane:** a linked worktree of this repo, or a worktree of another clone
    with `install-state.py` and `setup.sh` at its root. Another project's worktree, and one
    inside the main checkout (an agent's), never holds. A lane registered in the main
    checkout's own `.git/worktrees/` is released by that main's run whatever its `.git` file
    names, and only a real main checkout releases: a lane's sandbox can rewrite its `.git` file.
    So is any dotclaude checkout under the lanes root (the lanes config's, which sandboxed Bash
    can't write), so a lane that deletes its own `.git/worktrees/` entry too can't hold main off.
    The accepted cost: an entry planted there naming another clone's lane releases that lane's
    hold too, which equals an install from this main and prunes nothing outside a dotclaude
    checkout. Every file these checks read goes through one bounded, non-blocking reader, so a
    FIFO or a huge file planted in a lane can't hang `setup.sh`. The one exception is the merged
    check's git call, in a lane's own run: git reads the repo's config, refs and objects itself,
    so a FIFO there costs at most its 5 s limit, and then the run stops.
  - **Prune:** after linking, `setup.sh` removes managed links that point into another lane of
    this repo (or into a dotclaude checkout the main checkout's `.git/worktrees/` registers or
    the lanes root holds, whatever its `.git` file says), and dangling ones into its own checkout, the lanes root or `.claude/worktrees/`
    (a closed lane, a removed hook, a removed agent worktree). setup-tmux.sh's `tmux/*` links
    and plugin files are never touched.
  - **One run at a time:** `setup.sh` takes a flock on `install.lock` in the state dir for its
    whole run, waits up to 5 minutes for another run, then stops before changing anything. It
    runs unlocked only where `flock` is missing or the state dir can't be made (macOS,
    git-bash); a lock file it can't open stops the run.
  - **Seen elsewhere:** `lane ls` shows `install: held by lane <id>`, with `overdue` once a PR of
    that lane merged after the install, which is when the lead's reinstall should have run. It
    compares `mergedAt` with the oldest link's mtime, since `setup.sh` remakes every link: a
    Keep-open lane's earlier PR predates its newer install and stays quiet. `lane done` refuses while
    any link, or setup-tmux.sh's `~/.tmux.conf` block, points into the lane, naming for each the
    installer that relinks it (`setup.sh`, `setup-tmux.sh`, or by hand).
  - **The plugin line:** `setup.sh` prints one line when a mod or plugin changed since the last
    install (a fingerprint in the state dir). A running session loads those only at its start,
    so it needs `/pass`. Plain skills are left out, since SKILL.md text loads live.
