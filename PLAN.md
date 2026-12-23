# PLAN: Lanes (parallel sessions in worktrees), handoff-check and /pass

> **Status:** STATUS.md holds where this stands. Approved by Hayden 2026-10-11 (three PRs:
> core `feat/lanes`, lead `feat/lanes-lead`, `/pass` `feat/pass`). On 2026-10-12 Hayden split
> auto-pass out of PR 3 into PR 4. The previous PLAN.md (Star and Shelve) is in git
> (`git show fe56e56:PLAN.md`); README holds its as-built behavior.

## Context

Hayden runs several Claude sessions on one repo (a private work repo, with hand-made sibling worktrees as lanes).
Today's (2026-10-11) incident, reconstructed from the transcripts:

- Session A (one lane) wrote into the one shared, gitignored
  `STATUS.md in the main checkout`: "#110 ... another session is building it". That meant
  "a session Hayden will route it to".
- Session B was that intended owner. It read the line as being about someone else. It
  then matched the phrase to the wrong live session through ListAgents (session C, whose first
  prompt read "another session working on request #110") and deferred #110. A mirror flip
  ("another session's toolbar lane") happened earlier the same day.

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
The workable patterns are:
- per-lane records keyed by branch or worktree;
- a record written by a single writer;
- records reconciled against `git worktree list` at read time.

Native `claude --worktree` puts lanes inside the repo. That conflicts with the work repo's "never
inside", and Codex sessions wouldn't get the convention.

**Hayden's calls** (2026-10-11):
- Records: CLI data in `<git-common-dir>/lanes/`; the lane's prose in its own `.lane/`, mirrored
  into the common dir (moved there after spike S2).
- A `lane` CLI creates sibling-dir worktrees.
- Enforcement is the skill and CLI plus two hooks.
- An optional **lead** session triages requests, proposes a lane split, and on approval opens
  each lane as a real top-level session in a tmux window (an `hq-open` analog).
- Each lane merges its own PR (Hayden approves each merge), and the lead sets the order.
- `/pass` (or a typed "handoff and pass") runs handoff, then `handoff-check`, then respawns the
  pane. It resumes in plan mode unless the next step was already approved.
- Opt-in auto-pass on context fill, on by default in lanes. The lead only nudges and never
  respawns a lane.
- The work ships as four PRs: core, lead, /pass, auto-pass. Then the work repo migrates in its
  own repo.

## Invariants (the convention in five rules)

1. **Absolute identity.**
   - A lane's id is its worktree directory's basename. Each session belongs to exactly one lane,
     or to `main`, by its cwd.
   - Status text names lanes by id and requests by number, never "another/this/other session" or
     "my lane".
2. **One writer per record.** After creation, only the lane's own sessions write
   `<lane>/.lane/` and `lanes/<id>/`. The lead writes a record only when it creates the lane, plus its own
   backlog.
3. **Only the owner claims.** A request is owned only when a live lane's record claims it
   (`lane claim`). The answer to "who has #110?" comes only from `lane who #110`. It never comes
   from prose, ListAgents first prompts or tab titles. "Hayden routed #110 away from lane X"
   is recorded by lane X about itself.
4. **Derive, don't store.** `lane ls` derives branch, ahead/behind `origin/main`, PR state,
   session liveness and staleness live from git, gh and `~/.claude/sessions/*.json`.
5. **STATUS.md is project direction, not lane state.** In a repo with lanes, STATUS.md holds
   direction and a backlog keyed by request number. Each lane's next step lives in its own
   record.

## Communication model: what has to flow, and the one home for each

**Actors:**
- Hayden;
- the lead (optional);
- lanes (each a series of sessions over time);
- subagents inside a lane;
- future sessions after `/clear` or `/pass`;
- outside collaborators (through the tracker and PRs).

**What flows:** every fact belongs to one of these flows. Each flow gets exactly one home and one
writer, and every other place links to it.

| # | Flow (the question it answers) | Type | Home (lanes repo) | Writer | Lifetime |
|---|---|---|---|---|---|
| 1 | How do we work here? | Conventions | `CLAUDE.md`, skills, `docs/` (a repo's own lane guardrails doc folds into the lanes skill and CLAUDE.md) | Hayden or a PR | durable |
| 2 | What is wanted, and why? | Intent | the request tracker (source of truth); `SPEC.md` for a large effort | Hayden or outside people | durable |
| 3 | What's queued and not started? | Backlog | the project `STATUS.md` Backlog, keyed by request #; it mirrors nothing the tracker already holds | main or lead | living |
| 4 | Who is doing what? | Registry | `lane.json` claims, viewed through `lane ls` / `lane who` (derived, never prose) | the owning lane via the CLI | living |
| 5 | What does this lane have to do? | Brief (down) | the lane record's opening section, from `templates/LANE.md`: goal, requests, expected files, overlaps with lanes by id, done criteria, constraints | the lead or creator, once | lane |
| 6 | How will we build it? | Design | the lane's `.lane/PLAN.md`; cross-lane design goes in the project `PLAN.md` or `docs/` | the lane, or the lead for cross-lane | lane / durable |
| 7 | What was decided, by whom, and on what evidence? | Rulings | the record's "Decisions": `Hayden picked chip row + preview (2026-10-11); evidence: <artifact path>, session <id>`. Promoted at merge into the PR body; also to memory if it constrains future work | the lane | lane → durable |
| 8 | Where does it stand, and what's next? | State + handoff | the record's State and Next. A shift-change note in SBAR order: situation, background, assessment, next step | the lane | lane |
| 9 | What is this lane blocked on Hayden for? | Asks | the record's "Asks for Hayden" (a design pick, push or merge approval, a cleanup nod), shown by `lane asks` across lanes; one queue for everything the lead runs under Hayden's permission | the lane; cleared after Hayden answers | living |
| 10 | What did a delegate produce? | Report (up) | a subagent's report JSON (the delegation contract); a lane's hand-back is a passing `handoff-check` plus a State summary; the PR body to outsiders | the delegate | ephemeral → PR |
| 11 | Proof behind a claim | Evidence | `.lane/artifacts/` (mocks, shots, gate logs), mirrored so it survives `worktree remove`, unlike `work/` today; rulings point here | the lane | archived with the record |
| 12 | Shared machine resources | Env state | `lane.json` port, `lane lock` holders, live sessions (derived; the work repo's hand-kept "Machine state" list drifted, so it is retired) | the CLI | live |
| 13 | Heads-up between peers | Message | SendMessage. A nudge only: anything that matters lands in a doc first, and a message never carries state or consent | anyone | ephemeral |
| 14 | What did we learn? | Lessons | memory (Hayden's preferences, traps), `docs/` | any session | durable |
| 15 | What happened? | History | git, PRs, transcripts. Never copied into a doc; docs point to them by SHA, PR # or session id | n/a | durable |
| 16 | Tell the outside world | External | Hayden updates the tracker assignee from each lane's "started" claims (so a collaborator doesn't start the same request); PR comments | Hayden | durable |

**Rules that make it work:**
- **One home, one writer.** Every other place links. No doc carries an owner column, because
  ownership lives only in claims.
- **Lifetime decides the home.**
  - Ephemeral (messages, live env) never holds state.
  - Living (backlog, registry, state, asks) is overwritten in place.
  - Durable (conventions, rulings, lessons) is append-only or goes through a PR.
- **Promotion happens at fixed moments only:**
  - at turn end, a message's content goes into the record;
  - at handoff, the lane's state and next step are refreshed;
  - at merge, rulings go into the PR body or memory, the outcome becomes one backlog line,
    and the record is archived.
  Nothing moves up by copying prose.
- **Absolute names everywhere:** lane ids, request numbers, session ids, SHAs, dates.
- **Pointers over copies:** a ruling cites its artifact or session; a status cites a PR number,
  not its state.
- **Read order at session start:**
  1. identity (hook);
  2. the lane record (Brief, Asks, Next);
  3. the project STATUS (direction, backlog);
  4. anything else only when a pointer leads there.
- **A repo with no lanes is unchanged:** one STATUS.md (with Asks and Decisions sections) and
  one PLAN.md.

### Where each type lives, by level

Today one `STATUS.md` holds four kinds of facts at once: direction, per-lane state, machine state
and backlog. The repo `PLAN.md` would hit the same multi-writer bug the moment two lanes each
plan. The fix is levels, each with exactly one owner. Lower levels never restate higher ones,
and higher levels link to lower ones through a derived view, not through copied prose.

| Level | Doc | Holds | Writer | Lifetime |
|---|---|---|---|---|
| Machine | `~/hq` REGISTRY / STATUS | where projects live | hq | living |
| Project (living) | `STATUS.md` in the main checkout | direction, backlog keyed by request #, merge order, blocked; a "Lanes: `lane ls`" line in place of lane prose | the main checkout or lead session; at merge a lane appends one promotion line (lane id, PR, outcome) | living |
| Project (durable) | `PLAN.md` (cross-lane design only), `docs/`, `CLAUDE.md`, memory | conventions, cross-lane design, lessons | whoever, through a PR or memory | durable |
| Lane | `<lane>/.lane/STATUS.md` + `lanes/<id>/lane.json` | the lane's state, decisions with pointers, not-mine notes, next step | that lane's sessions | the lane's life, archived on `lane done` |
| Lane | `<lane>/.lane/PLAN.md` | the lane's working design (replaces `~/.claude/plans/`, which the next plan overwrites) | that lane | same |
| Session | none (transcript; the session id in `lane.json`) | nothing written | none | none |

- **Derived views, never stored:** `lane ls` (the board) and `lane ls --requests` (request to
  lane, from claims). No doc carries an owner column. Ownership lives once, in `lane.json`
  claims.
- **Promotion at lane close** (part of the lane handoff's after-merge step):
  - a decision future work needs goes to memory or a committed doc, inside the lane's PR (the
    no-STATUS-only-PR rule holds);
  - the outcome goes up as one line in the project STATUS;
  - the rest is archived with the record.
- **A repo with no lanes is unchanged:** one STATUS.md and one PLAN.md, as today.
- `templates/STATUS.md` is restructured as Direction / Backlog / Lanes (derived) / Blocked /
  Notes. `templates/LANE.md` covers the lane level, and the lane PLAN reuses
  `templates/PLAN.md`.
- The guard's relative-phrase lint covers every status level.

## Layout

Changed after spike S2 (Hayden, 2026-10-11): Claude Code treats every path under `.git/` as a
"sensitive file", so Edit/Write there always prompts and no allow rule lifts it. The prose
therefore lives in the lane's own worktree, in the session's cwd, where the Edit tool works with
no prompt. The CLI-owned data stays in the common dir, which sandboxed Bash can write (S1).

The layout (files, fields, `_locks/`, the mirror) lives in `docs/lanes.md` "Layout", the
as-built reference.

JSON for the fields the CLI owns (models alter JSON less than Markdown; Anthropic's long-running
harness post). Markdown for the prose.

## PR 1: lanes core (dotclaude, `feat/lanes`)

**Step 0, spike results** (2026-10-11, Claude Code 2.1.296, `claude -p` in a scratch repo with a
sibling lane; they go into `docs/lanes.md`):
- S1, sandbox: a session rooted in the lane needs **no** `allowWrite` rule. Sandboxed Bash can
  `git commit` and write `<common-dir>/lanes/`, while Claude Code itself keeps `.git/hooks`
  ("Read-only file system") and `.git/config` (lock refused) unwritable. The old "lane commits need
  the sandbox off" came from sessions rooted in the main checkout.
- S2, Edit/Write under `.git/`: always "a sensitive file", prompting even with an
  `Edit(//abs/.git/lanes/**)` or `Edit(**/.git/lanes/**)` allow rule (Write rules don't apply to
  file checks at all). Hence the in-lane `.lane/` above. A Write to `<lane>/.lane/STATUS.md` in
  acceptEdits mode succeeds with no prompt, and the shared `info/exclude` hides it
  (`git status --ignored` shows `!! .lane/`).
- S3, `excludedCommands`: `lane *` goes in, beside `delegation-ledger *` (hq-open is excluded the same way in hq's own settings). `lane new`
  fetches and `lane ls` asks gh for PR state, and both need the credential the sandbox hides. A
  sandboxed (piped) call still works for the local subcommands and says what it skipped.
  (Superseded: PR 2 "As built" narrowed the exclusion, and `new` now refuses sandboxed.)
- S4, compaction: a SessionStart hook matched on `compact` gets its `additionalContext` to the
  model after `/compact` (`/compact` piped into `claude -p --resume` triggers a real compaction).
  `lane-identity.sh` on `compact` is therefore the safety net for an unplanned auto-compact.
- Session facts for `handoff-check` and PR 3: `~/.claude/sessions/<pid>.json` carries `sessionId`,
  `cwd`, `startedAt` (ms), `status` (`idle` and others), `tmux` (`session:@window.%pane`) and
  `messagingSocketPath`.

**As built (2026-10-11), where it differs from the list below:** the guard denies every Edit-tool
write under `<common-dir>/lanes/` outright and lints relative phrases in `.lane/` files and every
checkout's root STATUS.md; `lane adopt` takes `--id` and finishes a `setup-failed` lane; `merged()`
became `closable()` with states `merged`, `closed` (an adopted lane with nothing past
`origin/main`) and `abandoned` (`--abandon` only), and a lane made by `new` needs commits past its
base; `ls` also flags `setup-failed`; `new` takes `--goal`, `--files`, `--overlaps`,
`--done-when` and `--constraints`; the mirror never follows symlinks and refuses a symlinked
`.lane`. `docs/lanes.md` is the as-built reference.

**New files:**
- `skills/lanes/scripts/lane`: Python stdlib (`tomllib`, `fcntl`, `subprocess`), installed to
  `~/.local/bin` by the existing bin-link loop in `setup.sh` (the `codex-delegate,delegation-ledger,gh-public` line). Subcommands:
  - `init --root --setup --ports --cap`
  - `new <id> --branch <b> [--claim #n ...]`: fetch; `worktree add -b` from `origin/main`;
    `--unset-upstream`; copy the main checkout's files matched by `.worktreeinclude` (Claude Code's
    own convention: gitignored files such as `.claude/settings.local.json`, so the lane session
    keeps Hayden's local rules); seed `.lane/STATUS.md` from the template with the brief; port;
    setup; record; print the `cd … && claude` line.
  - `adopt <path>`: registers the work repo's existing lanes.
  - `ls [--json]`: the board, with flags `stale` (worktree gone), `rebase` (behind after a merge),
    `conflict` (a double claim), `orphan` (no live session).
  - `whoami`, `claim`, `release`, `who <req>`, `note` (append a timestamped line to the lane's
    STATUS.md).
  - `done <id>`: refuse unless merged or `--abandon`; refuse if a process has its cwd inside the
    lane (`/proc/*/cwd`); warn about references into `<lane>/work` from other lanes; archive the
    record; `worktree remove` without `--force`; delete the branch.
- `hooks/lane-identity.sh`, SessionStart `startup|resume|clear|compact`:
  - It resolves the lane from the payload's `cwd` via `git rev-parse --path-format=absolute
    --git-common-dir --show-toplevel` and the matching `lane.json`.
  - In a lane, it injects: "You are lane `<id>`: branch, claims, port, your record path. Other
    lanes' records are read-only. Ownership comes from `lane who`."
  - It appends the session id to `sessions[]`.
  - The same script, registered on Stop and SessionEnd, refreshes `lanes/<id>/mirror/` from
    `.lane/` (hooks run outside the sandbox) and stamps the session's end into `lane.json`.
  - In a main checkout that has lanes, it injects a one-line board summary.
  - With no lanes, it stays silent.
- `hooks/lane-guard.sh` + `hooks/lane_guard.py`, PreToolUse `Edit|Write|MultiEdit`:
  - Deny writes to another lane's `.lane/**` (and to anything under `<common-dir>/lanes/`)
    from a session whose lane is not that lane.
  - Deny relative-identity phrases in any write to `lanes/**` or to the STATUS.md of a repo with
    lanes. The deny message says to name the lane id.
  - Keep the phrase list tight: `(an)?other (claude )?session`, `this session`,
    `the other (lane|session)`, `my (lane|session)`.
  - Mirror `overwrite_guard.py`'s structure and logging (`lane-guard.log`).
- `skills/lanes/SKILL.md`: the operating guide (the five invariants, lifecycle, a cheat sheet, and
  what to write where). `docs/lanes.md`: the design, the spike results, and why (copied from this
  plan, which the next plan overwrites; the communication-model table is its core).
- `templates/LANE.md`, with sections Brief, State, Decisions, Asks for Hayden, Not mine, Next.
- `templates/STATUS.md`, restructured as Direction, Backlog, Lanes (one derived line), Asks,
  Decisions, Blocked, Notes. A repo with no lanes uses it as-is.
- `lane asks` (all lanes' open asks, one list) and `lane ls --requests`. Both read records only.
- `tests/lanes/`: unittest with a temporary bare origin plus clone, no network.
  - `new`/`adopt`/`ls`/`done` round trip.
  - Stale detection after a manual `worktree remove`.
  - Claim conflict under concurrent `claim` calls (the lock).
  - `whoami` from nested dirs and from `main`.
  - Guard matrix: own record / other record / main STATUS × relative phrase / clean text.
  - The identity hook's output for a lane, for main with lanes, and for a plain repo.

**Edits:**
- `settings.json`: register both hooks. Add `lane *` to `excludedCommands` (S3). Hayden
  applies any allow-rule line the classifier refuses.
- `CLAUDE.md:23`, session start: "if the SessionStart hook names your lane, read your lane record
  first; STATUS.md is project direction, never your state". Also rename "fast lane / full lane"
  to "fast track / full track" (in CLAUDE.md, `codex/AGENTS.md` and handoff SKILL.md:18) so
  "lane" has one meaning.
- `skills/handoff/SKILL.md` gets a worktree-aware mode. Hayden asked for this mid-plan: the lead
  orchestrates sessions under his permission, so every lane must hand off completely, and that
  has to be checkable rather than trusted.
  - Step 0: detect the context with `lane whoami`: a lane, `main` with lanes, or a plain repo.
  - Step 1: in a lane, the range is `origin/main..HEAD` on the lane's branch.
  - Step 3: in a lane, update the lane's record: the Next block, decisions with pointers
    (artifact paths, session ids), and not-mine notes. Do not update STATUS.md. Touch the global
    STATUS only for backlog or direction items no lane owns, using absolute names.
  - Step 5: commit on the lane branch. The record is outside the tree, so nothing to stage for it.
  - After a merge ("merged, cleanup and handoff"):
    1. Write the final outcome into the record.
    2. Add one line to the global backlog naming the lane id and PR.
    3. Propose `lane done <id>`. Cleanup still needs Hayden's nod.
  - The last step is always `handoff-check`. Handoff is not done until it passes.
  - Add Common Mistakes rows: "wrote 'another session': name the lane id"; "updated STATUS.md
    from a lane"; "said done without running handoff-check".
- `skills/handoff/scripts/handoff-check`, new. It works in a lane, in main with lanes, and in a
  plain repo, so `/pass` can use it anywhere. It checks:
  - the working tree is clean, or every leftover is named in the record;
  - the status file (the lane record, else STATUS.md) was written after HEAD's commit time and
    during this session (the session's start time comes from `~/.claude/sessions/<pid>.json`;
    a spike confirms the field);
  - a non-empty Next block exists;
  - there is no relative-identity phrase (the shared `lanelib.relative_phrases` and `prose_only`, also used by the guard and `lane note`);
  - in a lane, `lane.json` claims match the record, and an unpushed branch is noted in the record
    (a warning, not a failure, since pushes need Hayden).
  - It exits non-zero and lists each gap. Tests cover each check's pass and fail.
- `lane ls` gets a `handoff?` flag: the lane's last commit, or its last session end, is newer
  than its record. `lane-identity.sh` also stamps a session's end into `lane.json` (a SessionEnd
  entry), so the lead sees a lane whose session ended without a handoff.
- README: a "Lanes" section.

**Verify:**
- `python3 -m unittest discover -s tests/lanes -t tests/lanes`, plus the existing `tests/setup`
  and `tests/delegation`.
- Replay the guard's phrase list against the 270 real STATUS edits in the work repo's transcripts:
  report the would-deny lines, and check each is a real relative claim (target: no false denies
  on lane-free text).
- Install from the branch, then smoke test in a scratch repo. `lane init`/`new`; open
  `claude` in the lane. Confirm the identity line appears, a relative phrase is denied, an
  edit to another lane's record is denied, and `git commit` works sandboxed with no extra rule (S1).

## PR 2: the lead (`feat/lanes-lead`)

**As built (2026-10-11), where it differs from the list below** (Hayden's calls in the planning
session):
- `lane open` stores no window. `lane ls` derives a WINDOW column from the live session's
  `tmux` field (invariant 4: a stored window id drifts when the window closes or renumbers);
  lane.json gets only an `opened` time. The session starts in plan mode.
- `lane *` left `excludedCommands` (PR 1 put it there, S3). Only `init`, `new`, `adopt`, `ls`,
  `open` and `done` are excluded, so `lane lock -- <cmd>` runs sandboxed: under `lane *` any
  wrapped command ran sandbox-off without the `dangerouslyDisableSandbox` flag the delete guard
  checks.
- The lanes config left the common dir for `$XDG_STATE_HOME/dotclaude/lanes/<repo>-<hash>.toml`.
  `new` and `adopt` run its `setup` (and `new` makes a worktree at its `root`) sandbox-off, so it
  lives where sandboxed Bash can't write, and only a bare `lane init` writes it. A hash pin of the
  old file was the other option, rejected: a bare `lane init` would re-pin whatever the file held.
- What stays sandbox-writable is checked before sandbox-off code acts on it (docs/lanes.md S3):
  every `lane.json` on load, a lane's path before `open`, the setup, the copy or `done` act in
  it, and the `.worktreeinclude` copy by directory fd. `new` refuses when the fetch fails
  (Hayden's call): a lane branches only from the commit the remote reports, never a local ref.
  It branches from that sha, so PR 1's `--unset-upstream` step is gone (no upstream is set).
- Locks live in `<common-dir>/lanes/_locks/<name>` (the leading `_` can't collide with a lane
  id), and the lanes config's `locks` lists the names `lane lock` accepts (`lane init --locks`). An
  unlisted name is refused, since a typo would split the mutual exclusion. A waiter prints the
  holder (lane id, command, start time); `--wait` gives up with 75.
- The ledger keeps separate `parent_root`/`parent_before`/`parent_after` fields, so the audit
  names the lane (`main_status` became `main_checkout` plus `checkout_status`), and the audit
  checks every activation, not only an agent's latest. Both layers find the parent's checkout through `delegation_common.session_toplevel`
  (no import of the lanes skill: the policy hook fails closed).
- `docs/lanes.md` and `docs/delegation.md` are the as-built references.

- `lane open <id> [--focus]`: an `hq-open` clone. Run `tmux new-window -d -c <lane path> -n <id>
  claude "<prompt>"`, where the prompt is "Read your lane record `<path>`, then plan the brief it
  holds". (As built: no window stored; see above.)
- `lane lock <name> -- <cmd>`: flock under `<common-dir>/lanes/locks/`, for shared gates (a
  browser-driven test gate) and anything else that can't run twice. The lanes config lists the known
  resources, and the skill says to wrap gate runs.
- The lead section of `skills/lanes/SKILL.md`:
  - **Triage:** collect the requests, explore the code to estimate the files each touches, group
    them by overlap, and pick lane ids and branches.
  - **Propose:** show a table (lane, branch, requests, files, overlaps, merge order) and wait for
    Hayden's approval.
  - **Open:** `lane new --claim …` writes the brief into each new record, then `lane open`.
  - **Cap:** keep a backlog beyond the live-lane cap, set in the lanes config (default 4).
  - **Hand-back gate:** the lead treats a lane as handed back only when that lane's
    `handoff-check` passes and `lane ls` shows no `handoff?` flag. Otherwise it messages the lane
    (or tells Hayden, if the session is gone) before it orders a merge or closes the lane.
  - **Watch and order:** watch `lane ls`. Keep the merge order in the lead's backlog. After each
    merge, message the remaining lanes ("main moved to `<sha>`, rebase; renumber the version if
    taken"). The board's `rebase` flag is the truth, and the message is only a nudge.
- **Context management across lanes:** moved to PR 4 ("The lead"), since it needs the watcher.
- **Delegation guardrails reach the parent lane** (found 2026-10-11 by a live probe: a `claude -p`
  session in a lane spawned a `writer`). The writer's worktree lands under the main checkout's
  `.claude/worktrees/`, branched from the lane's HEAD (so the stale-base trap is gone for
  lane-rooted sessions). Two layers still assume the session lives in the main checkout:
  - `subagent-policy` `Analyzer.main_root` (the outermost checkout, from the writer's worktree
    path) is the main checkout, so a writer's literal-path Bash write into the parent lane isn't
    denied (the sandbox allows it: the lane is the session's cwd). File-tool writes outside the
    worktree are still denied everywhere.
  - `delegation-ledger` `main_status` hashes the main checkout's `git status`, so a writer's write
    into the lane goes unflagged by `audit`.
  Fix: both also cover the parent session's toplevel (from `~/.claude/sessions/<pid>.json` `cwd`
  by session id, else the payload's), with tests in `tests/delegation`.
- Lanes still use `writer` subagents for short chunks. The skill notes the stale-base trap
  (`worktree.baseRef` and the work repo's recipe).
- **Verify:** unit tests for `lock` (a second holder blocks or times out) and for `open --print`.
  A live run: the lead triages three fake requests in a scratch repo, proposes, opens two lanes,
  and both sessions start with their identity line.

## PR 3: `/pass` (`feat/pass`)

**As built (2026-10-12), where it differs from the lists below.** The script's docstring and
`skills/pass/SKILL.md` are the as-built reference. Five review rounds (34 findings: 32 fixed
here; one, the process command line, checked live and documented as a limit; one
excludedCommands question left to the private sandbox follow-up's step 1; the last round found
nothing medium or worse) and live runs shaped these:
- **The turn's end comes from Claude Code's per-session file** (`~/.claude/sessions/<pid>.json`),
  not tmux's per-window `@claude_state`. The window state reads `idle` on a hook-blocked Stop,
  during a `/compact`, and for any split pane. At the prompt the file reads `idle`, or `shell`
  while a background shell runs (found live: a compact waiter sat until its timeout). The
  waiter also checks the session id, `procStart` and pane, and runs a final re-check right
  before acting: the same `statusUpdatedAt`, the pane still running that claude (by its name or
  its own argv[0] basename, its process group in front on the pane's tty), not in copy mode, no
  unsent draft in the input box (a dim ghost suggestion isn't one) and, for a plain pass, no
  stopped job in the tab's shell, which the respawn would hang up.
- **Background work comes from the Stop payload, not the process tree.** In-process agents are
  no child process. `hooks/stop-ring.sh` writes a per-session stop record (time, task labels,
  transcript path), and a plain pass drops `busy` on any task but `dream`, a teammate included.
- **A prompt typed after the call drops the pass** (`resumed`): a typed user entry, or a
  mid-turn `queue-operation` enqueue or `queued_command` attachment. The approval and the mode
  are read at act time.
- **Approval is per step:** only the Next block's first item, dated within the session and not
  in the future. `handoff-check` fails a malformed, stale or future marker, and one it can't date
  against a session start.
- **Single flight:** the waiter holds a per-session flock; `pass-respawn -C <dir> --cancel` ends
  a pending pass on a verified pid. Once acting begins it ignores SIGTERM and finishes, and a
  late `--cancel` says `too-late`.
- **Compact re-checks before its second half:** copy mode or a draft after the 1 s gap shows the
  resume prompt instead of typing it (`partial`).
- **Trust:** writable roots cover the launch dir and `additionalDirectories`, with user and
  managed `denyWrite` carved out (otherwise every pass in dotclaude would refuse); the script and
  `handoff-check` refuse when sandbox-writable, and so does a sandbox-writable `--settings` file
  the session was launched with (its `--add-dir` dirs count as writable); children get a pinned
  PATH; both scripts run under `/usr/bin/python3 -I`; prompts carry only computed paths.
- **Outcomes** grew `gone`, `failed`, `error`, `cancelled`, `partial` and `too-late`.
- **A one-word "pass" doesn't trigger** (it is also "no thanks"); the typed trigger needs an
  action word before "pass".
- **An allow rule, `Bash(pass-respawn -C *)`:** the auto-mode classifier refused a bare call as
  "Create Unsafe Agents" after allowing one, so the skill always calls `pass-respawn -C
  <toplevel> [--compact]`. Installing a new allow rule is Hayden's step (the classifier refused
  the `setup.sh` run as "Auto-Mode Bypass").
- **The sandbox's `.claude/hooks` stub** joined `git/sandbox-stubs.ignore`. Untracked, it failed
  `handoff-check`'s clean check in every repo.
- **Live runs** (a scratch window): a plain pass respawned in plan mode with the Star carried; an
  approved first item resumed in the default mode; compact typed `/compact` and the resume
  prompt, which entered plan mode; `--cancel` ended a pending waiter; a `!pass-respawn` typed in
  bash mode works too (its output starts a model turn, which is harmless).

**Changes from the 2026-10-11 design** (Hayden, 2026-10-12):
- Auto-pass (the context watcher, its config, `/autopass`) moved to PR 4.
- **Work after a handoff makes it stale.** The detached respawner re-runs `handoff-check` right
  before it acts, and drops the pass (a `tmux display-message`, a `stale` log line, no respawn)
  if the tree got dirty or a commit landed after the status file. Between the call and idle the
  turn can keep editing, and a queued prompt can restart it.
- **Delta handoff** (from the `/release` pattern in the work repos: a second handoff after a
  release is needed only sometimes).
  - Review fixes, a rebase, a chat decision or a failed deploy make a handoff stale. A clean PR,
    merge and deploy don't, because `gh` can derive them.
  - `handoff-check` is the staleness detector.
  - The handoff skill gets a delta mode: the range is the last status commit to HEAD, plus
    decisions from chat since then. It skips the drift sweep when the range touches no code or
    docs.
  - `/pass` runs the delta mode when a handoff already ran in the session.
  - The release skill in the work repos changes in its own PR there, after this one: its step-5
    handoff writes the post-release Next block, and step 7 ends with `handoff-check` and "did
    anything get decided or found since the handoff?".
- **Both modes wait for idle.** The plain respawn also waits for the turn's Stop (`@claude_state`
  `busy` then `idle`, a 1 s settle and a recheck), not only a fixed settle, so the final reply and
  the Stop hooks finish before `-k`.
- **The Star carries across a pass.** `tmux/claude-saved` re-keys a starred chat only on a
  `clear` start; a respawn is a `startup`, which today drops the ★. `pass-respawn` leaves a
  one-shot carry marker, and the hook honors it the way it handles `clear`.
- **Classifier misfires found by the PR 4 calibration get fixed here**, since the trigger work
  touches `handoff_reminder.py` anyway:
  - a deferred handoff ("do a handoff at the time");
  - a question ("ready to clear context?");
  - long prompts firing on a non-handoff last clause.

- `skills/pass/SKILL.md` (user-invocable):
  1. Refuse if background tasks are in flight or `$TMUX_PANE` is unset (then print the manual
     line instead).
  2. Run the handoff skill to completion (it commits).
  3. Run `handoff-check`. If it fails, fix the named gaps and re-run it. Never respawn on a
     failing check, because the respawn throws away the context that could fix it.
  4. Run `pass-respawn`. It also runs `handoff-check` itself and refuses on a non-zero exit, so
     the gate holds even if the skill's steps are skipped.
- `skills/pass/scripts/pass-respawn`:
  - Build the resume prompt. In a lane: "Read your lane record, plan the next step." Otherwise:
    "Read STATUS.md (and PLAN.md if present), plan the next step."
  - Detach (double fork), wait a short settle, then run
    `tmux respawn-pane -k -t $TMUX_PANE -c <cwd> claude --permission-mode plan "<prompt>"`.
  - Runs as a bare command in `excludedCommands` (it needs the tmux socket).
  - **Resume mode** (Hayden's call, 2026-10-11): plan mode, unless the Next block carries
    `(approved by Hayden <date>)` for that exact step. Then it resumes in the normal mode and
    continues.
    - The handoff skill writes that marker only when Hayden approved the step in this session,
      citing the approval. It never infers one.
    - `handoff-check` fails a marker with no date.
    - Anything new or unapproved stops for Hayden's plan approval, so chained passes always hit
      a human checkpoint at each new step.
- **Two modes; a handoff always comes first in both.** Research (2026-10-11) says decide by
  where the state lives: never rely on a summary for exact facts, and clear at a task boundary or
  after about two failed corrections. Hayden's history: 108 `/compact` against 309 `/clear`,
  usually as "handoff → /compact → continue", and sometimes "merged, cleanup → /compact →
  continue on #110", which carries a finished task's beliefs into the next one.

  | Mode | Mechanism | Use when |
  |---|---|---|
  | `pass` (clear, the default) | handoff → `handoff-check` → `respawn-pane` with a fresh `claude` | task boundary (merged, a new request), context poisoned (corrected twice), a lane at a boundary, an approved plan ready to run fresh |
  | `pass compact` | handoff → `handoff-check` → (detached, after the turn goes idle) `tmux send-keys` types `/compact <focus>`, then the resume prompt | same task mid-flight with tacit state (ruled-out hypotheses, half-built understanding), background tasks in flight (they survive a compact and die on a respawn), waiting on a build |

  - The model can't run `/compact` itself: built-ins aren't reachable through the Skill tool. So
    the script types it.
  - The focus text tells the summary to keep failed approaches, exact identifiers and the repro
    command, and points at the record. The record holds the exact facts; the summary holds the
    feel.
  - **Plan mode for the compact variant:** the resume prompt tells the model to call
    `EnterPlanMode` first, unless the Next step is pre-approved. That avoids flaky Shift+Tab
    presses.
  - **Idle detection:** the script waits for the pane's idle state, which the existing tmux state
    hooks already set ([[dotclaude-tmux-indicator]]); a spike confirms it. Then it sends the
    keys.
  - The skill recommends a mode from the table, and Hayden can name one.
- **Triggers.** `/pass` and a typed "handoff and pass" do the same thing, because pass includes
  handoff. "pass compact" / "handoff and compact" select the compact mode. A bare "handoff" never
  respawns or compacts.
  - "pass" is a risky trigger word. 63 of 5,661 typed prompts use it, almost all as "a pass"
    ("Handoff for a later pass to fix this", "a graphics/image pass").
  - So the natural-language trigger only fires when "pass" is the bare last item of a terse list
    ("handoff and pass", "commit, pass"). As built, a one-word "pass" doesn't fire: it is also
    "no thanks" (round-3 review), so an action word must come before it in the same sentence;
    `/pass` itself always works.
  - The `handoff_reminder.py` classifier gets that end-anchored rule, and the skill's description
    says the same.
  - Gate: replay all of `history.jsonl` with zero hits in the "a pass" sense ([[hayden-prompt-style]],
    [[fix-every-review-finding]]).
- **Spikes first** (in a scratch tmux window running an interactive `claude`):

  | # | Question | Expected |
  |---|---|---|
  | S1 | `respawn-pane -k` on a live claude pane: the old session's SessionEnd reason, the new one's SessionStart source | `other`, then `startup`; `open-sessions/` marks the old entry and writes a new one for the same pane (restore keeps the newest per pane, so a pass is no death); no stray ring in `ring.log` |
  | S2 | tmux 3.7c `respawn-pane -c <cwd> -- <abs claude> --permission-mode plan "<prompt>"` | argv form works; the pane starts in plan mode with the prompt and has `TMUX_PANE` |
  | S3 | `@claude_state` seen from a detached child of a Bash call | `busy`, then `idle` after the turn's Stop; a queued input flips it back inside the settle |
  | S4 | `send-keys` of `/compact <focus>` into an idle pane, then the resume prompt | how to tell the compact finished, and whether typed input queues during it |
  | S5 | a background `python3 -I -c 'import time; time.sleep(120)'` across `/compact` | it survives |
  | S6 | can `pass-respawn` see in-flight background tasks (descendants of the pane's claude, minus MCP servers)? | if cleanly, plain pass refuses mechanically; otherwise the refusal stays in the skill |

- **Spike results** (2026-10-12, Claude Code 2.1.296, tmux 3.7c; a scratch window driven from
  outside, with a `--settings` probe logging hook events):
  - S1: `respawn-pane -k` sends the old session SessionEnd `other`, and the new one starts as
    `startup` in the same pane. `open-sessions/` marks the old entry and writes the new one, so
    restore (newest per pane) sees no death. `ring.log` rang only on real turns' Stops. The ★
    dropped: the saved chat kept `starred` with `tab: None`, which confirms the carry is needed.
  - S2: the argv form `respawn-pane -k -t <pane> -c <cwd> -- <abs claude> --permission-mode plan
    <prompt>` works. The pane came back in plan mode with the prompt submitted, and it has
    `TMUX_PANE`.
  - S3: `@claude_state` goes `busy` at UserPromptSubmit and `idle` within 0.2 s of the Stop, as
    seen from a poller outside the session.
  - S4: `/compact <focus>` typed into an idle pane runs, and a prompt typed 1 s later queues
    ("Press up to edit queued messages") and runs right after SessionStart `compact`. So the
    script types both and needs no wait for the compact. `@claude_state` stays `idle` while
    compacting, so the state can't show a compact in progress.
  - S5: a background `sleep` survived the compact (`background_tasks` still listed it at the next
    Stop).
  - S6: a background Bash task is a `bwrap` child of the pane's `claude`. MCP servers are `npm`
    and `socat` children, and a sandbox-off command is a shell child. So a plain pass refuses
    mechanically: at act time, any `bwrap` or shell child of the claude process means work is in
    flight. `/exit` asks before stopping background work, but `respawn-pane -k` would kill it
    silently, which is why the check matters.

- **Verify:**
  - Unit tests:
    - The resume-mode choice: approved, unapproved, a malformed marker.
    - `pass-respawn --print` in a lane and a plain repo; the waiter against a fake `tmux`
      (`busy` then `idle`, a queued restart, a timeout); the refusals (no `TMUX_PANE`, a failing
      `handoff-check`); staleness (an edit or a commit after the call drops the pass, and no
      respawn reaches the fake `tmux`).
    - The Star carry: match, stale, wrong pane, consumed once.
    - The trigger classifier, the calibration's misfires, plus the full `history.jsonl` replay.
  - A live run in a scratch tmux window: `/pass`, then the handoff commit; the pane comes back in
    plan mode with the prompt. `ring.log` and the restore log stay sane, and a Star survives.
  - A second run with an approved Next resumes in normal mode.
  - `pass compact` with a background `python3 -I -c 'import time; time.sleep(120)'` in flight:
    the handoff commits, `/compact` is typed only after idle, the background task survives, and
    the resumed turn enters plan mode.

## PR 4: auto-pass (`feat/autopass`, after PR 3)

**As built (2026-10-12), where it differs from the design below.** The module docstrings
(`hooks/context_watch.py`, `hooks/autopass_state.py`, `hooks/stop_ring.py`,
`hooks/pass_banner.py`, `hooks/md_render.py`, `tmux/pass-last`, `pass-respawn`) and README
"Auto-pass" are the reference. It shipped as five writer parts, each reviewed until no finding
was medium or worse: part 1 in 3 rounds, 2a in 3, 2b in 2, 2c in 1 and 3 in 5.
- **Tiers scale with the window.** The window is min(the model window the widget writes into
  `ctx/<sid>.json`, `autoCompactWindow`).
  - compact_at = window - 33k; hard = compact_at - min(47k, 8%); wrap = hard - min(40k, 7%);
    soft = window / 2. That gives 300/480/520/567k at 600k and 100/137/151/167k at 200k.
  - The watcher stays quiet when soft >= wrap or wrap < 60k.
  - A tier re-arms below tier - min(50k, tier/4). The hard tier repeats every min(20k, half
    the gap to compact_at).
- **The hard repeat pauses during a pass:** after a pass skill call, a command that starts
  with `pass-respawn`, or a typed `/pass` (a user entry starting with Claude Code's
  `<command-message>` block, spike A6). It resumes 40k later if no pass comes.
- **Work in flight has three states.** Busy (subagent, shell, workflow, cloud session) keeps
  soft and wrap-up quiet. Blocked (any other task but `dream`, from
  `lanelib.plain_pass_blockers`, which `pass-respawn` also uses) and unknown (a tool call with
  no stop record in the last 10 minutes) both get compact-mode texts.
- **Coverage:** `-p` and `--bg` sessions get a count but never a nudge. Locks are per
  session; `decide()` runs outside them and is cached 60 s, keyed by the tab flag's
  `generation`. The lead's main checkout is on by default, like a lane.
- **`/autopass`** was `skills/autopass` (`disable-model-invocation`) plus a UserPromptSubmit hook
  that blocked it. Since `feat/autopass-immediate` (lane autopass-now) it is a mod: see "The
  `/autopass` toggle" below.
- **The ctx file** `ctx/<sid>.json` holds `tokens` and `time` from the watcher, and `window`
  and `window_at` from the widget, merged under `ctx-watch/<sid>.ctx.lock`. An older count never
  replaces a newer one.
- **The last reply is the last turn's replies** (see below). The popup shows the last 5 turns.
- **A refused pass is loud** (held notice plus toast) except `cancelled`, `resumed` and `gone`,
  which Hayden caused. The pass skill stops leftover tasks before a plain pass and never
  promises a restart.
- **Not built:** the lead nudging an idle lane past soft (by hand for now; `lane ls` shows CTX
  and STATE).

Hayden's ask: pass at the end of a session without being told. Designed with Hayden on
2026-10-12, from his own pattern and a calibration over his transcripts.

**Hayden's pattern.** He thinks in absolute tokens, not percentages. Past about 300k with the
task done, he hands off. Past 300k mid-plan with little left, he finishes first, usually by
500k to 550k. He always wants the handoff before auto-compact. A handoff costs 5k to 60k tokens,
depending on how much new work it covers.

**Calibration** (2026-10-12, read-only, transcripts from 2026-09-09 on; 151 sessions passed 200k,
all on 1M-window models). Context at each event, in thousands of tokens:

| Event | n | p25 | p50 | p75 | p90 | max |
|---|---|---|---|---|---|---|
| handoff | 241 | 273 | 354 | 439 | 499 | 565 |
| `/clear` | 112 | 313 | 371 | 458 | 497 | 548 |
| `/compact` | 113 | 354 | 442 | 500 | 543 | 565 |

- A handoff costs p50 22k, p90 47k, max 208k. The number of edits barely predicts it.
- **Auto-compact fires at about 567k, not at `autoCompactWindow` (600k):** 33 of 38 fell between
  566k and 571k, so Claude Code keeps a buffer of about 33k.
  Rechecked 2026-12-01 (lane compact-check): all 25 window compacts since 2026-10-14 fell
  between 567k and 576k. The other 297 auto compacts in that span, at a median 284k, were
  Claude Code's idle compaction (about 55 idle minutes, 2.1.299 and later), which no hook sees;
  `settings.json` now turns it off (`idleCompaction: false`, Hayden's pick).
- Nine handoffs typed at 515k or later overflowed into auto-compact.
- 19 of 38 auto-compacts had no handoff before them, several in long unattended runs that never
  reach a Stop.
- After crossing 300k, the handoff came a median of 2 prompts and 115k tokens later, so a turn
  runs about 45k (derived, not measured).

**Signal.**
- Absolute tokens: the transcript's last main-chain assistant `usage` (input, cache read and
  cache creation), read by the hook through the payload's `transcript_path`.
- This replaces the statusline writer of the 2026-10-11 design. That writer exists only while a
  pane renders the statusline, so `claude -p`, background sessions and unwatched lanes would get
  nothing. The transcript format is internal: a fixture pins it, and a parse miss stays quiet.
- Raw `used_percentage` was rejected: it is a share of the 1M window, so a 60% threshold would
  sit at auto-compact itself.
- The hook writes the count to `$XDG_STATE_HOME/dotclaude/ctx/<session_id>`, for `lane ls`.

**Three tiers**, all derived from `autoCompactWindow`, so they move together if it changes. The
token values below are the design values at a 600k window; "As built" above has the formulas that
scale with the window:

| Tier | Tokens | Fires on | What the model is told |
|---|---|---|---|
| Soft | 300k | Stop, once per crossing | Done end to end: run the pass skill. A small remainder: keep going. Just asked Hayden something: do nothing. The model judges the boundary; the hook can't. |
| Wrap-up | window − 120k (480k) | Stop and PostToolUse, once | Finish the step you're on and don't start a new one. If more than this step is left, hand off now (compact mode if mid-task). |
| Hard | window − 80k (520k) | Stop and PostToolUse, re-armed every +20k | Hand off now: `pass compact` mid-task, `pass` at a boundary. |

- The hard margin is Claude Code's ~33k buffer plus the p90 handoff cost (47k). It is fixed, not
  scaled to the work (Hayden's call). 600k minus 60k, the first idea, would leave only 27k.
- Wrap-up at 480k leaves 40k, about one turn, before the hard tier. 500k was rejected: it leaves
  under half a turn, and it is Hayden's p90 handoff, so it mostly lands after the decision.
- PostToolUse is what reaches long autonomous turns (subagent-driven execution, fix loops),
  which would otherwise cross into auto-compact before any Stop.

**The `/autopass` toggle** (Hayden, 2026-10-12).
- As built after PR 4 (`feat/autopass-immediate`, 2026-10-13): the hook below queued behind a
  running turn and answered in a "blocked by hook" line, so `skills/autopass` became an
  immediate mod command. How it works: README "Auto-pass"; the code: `skills/autopass/hooks/
  register.ts`. What the spikes settled: a skills-dir mod loads only in a trusted workspace; a
  SKILL.md of the same name makes the registration refuse; a command's text draws only once the
  turn ends (hence a notice mid-turn, Hayden's pick); a mod command fires no UserPromptSubmit or
  Stop (so `tmux-state.sh` lost its `/autopass` skip). The rest of this section is the PR 4
  design, superseded where it says "hook".
- (PR 4, superseded by the mod) `/autopass on|off|status` is typed in chat. A UserPromptSubmit hook catches it, writes the flag
  (hooks run outside the sandbox, which can't write the state dir), and blocks the prompt with a
  one-line confirmation. So a toggle costs no model turn and no context.
  - Spike first: does UserPromptSubmit see a defined slash command before it expands? If not,
    use a mod's slash command (the `plugin-authoring` skill), which also runs locally.
- **On:**
  - all three tiers block or inject as above;
  - the model may run the pass skill on its own (it still respawns into plan mode, so Hayden
    approves the next step).
- **Off:**
  - no blocks, no injected context, and no pass the user didn't ask for;
  - one exception, the safety net (Hayden's call): a single non-blocking line at the hard tier,
    "context 520k, auto-compact at about 567k: hand off now", not re-armed.
- **Either way:**
  - the token count is written to `ctx/<sid>`, and the ctx widget changes color at each tier
    (passive);
  - `/pass`, the typed triggers and the handoff reminder work unchanged.
- **Scope: per tab** (Hayden's call).
  - A pass respawn and `/clear` both start a new session id, so a per-session flag would switch
    itself off after the first pass.
  - The flag is keyed by the tab (socket, server start, server pid, pane), the way the Star
    carries, and dies with the tab.
  - Precedence: the tab's toggle, then the repo's lanes config (`autopass = true` by default in
    lanes), then the global default in `~/.config/dotclaude/pass.toml` (off).
- `/autopass status` prints the token count, the next tier, on or off, and which level set it.

**Guards.**
- A subagent's events are ignored.
- The hook stays quiet while background work runs (`stop-ring.sh`'s set, so a lingering monitor
  doesn't mute it; a Monitor arrives as `shell` and is relabeled, A10). The one exception is the hard tier, which then suggests `pass compact`,
  since a compact keeps background tasks alive.
- It keeps crossings in its own record, the way `watch-guard` keeps its blocks, not through
  `stop_hook_active`.
- A compact, or a new session id, drops the count and re-arms it.
- Stop `decision: block` keeps the turn going ([[cc-stop-hook-facts]]).

**The lead** (moved from PR 2).
- Each lane manages itself through the watcher (autopass is on by default in lanes).
- `lane ls` shows each lane's context from `ctx/<sid>`, plus its idle or working state.
- A lane past the soft tier and idle gets a message from the lead: "context N k, run /pass".
- The lead never respawns another lane's pane, because only that lane holds the context its
  handoff needs. A lane whose session died with `handoff?` set goes to Hayden's asks.
- The lead passes itself the same way. Its state lives in the project STATUS and the board.

**The last reply across a pass** (Hayden, 2026-10-12: banner and popup, in this PR).
- The problem: a plain pass respawns the pane, so the old session's final reply leaves the screen.
  Auto-pass makes it worse: a pass he didn't ask for wipes a reply he never read. Compact mode
  doesn't need this, because the conversation survives a compact.
- The source: the Stop payload's `last_assistant_message`. A plain pass acts after that Stop, so
  the field holds exactly the reply.
  - `stop-ring.sh` adds it to `stops/<sid>.json` in `replies` (`hooks/stop_ring.py`
    `merge_replies`, 64 KiB per reply). It was first built as one `last_message`; review round 1
    made it `replies` (below).
  - `pass-respawn` (plain mode) copies them to `pass-last/<pane number>.json` (its fields:
    `write_last`'s docstring; part 3 added `prompts`). The file is per tab and not consumed. It is kept
    apart from the one-shot `pass-carry` marker, so two SessionStart hooks never race over one
    file.
- **Banner:** a SessionStart hook (`startup` only; it skips `-p` and subagents) shows the message
  as a `systemMessage`, which Hayden sees and the model doesn't. It needs the same tab, an entry
  under 120 s old and `shown` false, and then sets `shown`.
- **Popup:** `pass-last` opens the tab's message in `display-popup` with `less` (rendered since
  part 3, below). It is bound to
  Ctrl-b Up and has entries in the Ctrl-b Enter menu and the right-click tab menu.
- **Everything since the last prompt, not only the last reply** (review round 1; Hayden's call,
  2026-10-12). One `last_message` per session loses the unread reply when auto-pass blocks a Stop
  and the continued turn ends on "pass armed". Spike A5: a hook-blocked Stop and the Stop that
  ends the continued turn share the payload's `prompt_id` (`stop_hook_active` false, then true).
  So the stop record keeps `replies` (`{prompt_id, text, time}`, the 5 most recent turns, 128
  KiB in all). The banner shows the newest turn's replies, and the popup shows all five turns,
  which puts the reply before a manual `/pass` one key away. `-p` sessions keep none, and
  `stops/` and `pass-last/` are pruned after 7 days.
  - Review round 2: the Stop payload can't tell a typed prompt from a turn a task notice
    started, so the banner said "Last turn's replies", not "since your last prompt" (part 3
    made it "Last turn (HH:MM)" with the prompt, when the transcript has one). A Stop
    with no `prompt_id` is its own group, and a cut inside the newest turn leaves a note.
- Rejected: putting the reply in the resume prompt. That feeds the old session's beliefs back
  into the fresh context, which is what a clear avoids.

**The popup and banner, rendered, with Hayden's prompts** (Hayden, 2026-10-12, part 3).
- The problem: both showed raw markdown (`**`, backticks, `#`) and `less` broke lines mid-word.
  Hayden also wants his own side of each turn, not only the replies.
- **Renderer: stdlib** (Hayden picked it over `rich` after seeing both live: no dependency, so a
  new device works unchanged). One module, `hooks/md_render.py`, imported by `tmux/pass-last`
  and `hooks/pass_banner.py` through their real paths (no new link). It handles what Claude
  writes: `**bold**`, `*italic*`, code spans, links, `#` headings, `-`/`*`/`1.` lists with a
  hanging indent, fenced code (a dim bar, not wrapped), and pipe tables drawn with box lines
  when they fit the width (else the raw rows, dim). It word-wraps by terminal cells (wide
  characters count 2). Control characters are dropped before any escape is added. With no
  color (not a tty), the markup is stripped and nothing else changes.
- **Popup:** a cyan rule with the time per turn, and a bold yellow heavy rule for the last turn.
  `less -R` shows the colors, and the width comes from the popup's tty. Under each rule, the
  turn's prompt: `▌ You:` in green, then the prompt indented under the bar. A turn with no typed
  prompt (a task notice or an agent message started it) says `▌ (no prompt: a background
  notice)`, dim.
- **Banner (spike A9):** a SessionStart `systemMessage` keeps ANSI color. Claude Code draws it
  in gray (`38;5;246`), and a full reset (`0m`) or `39m` (the terminal's default color) drops
  that gray for the rest of the line, so the banner closes bold, italic and underline with their
  own resets (`22m`, `23m`, `24m`) and a color by going back to the gray (`md_render.BANNER_FG`;
  seen live: the gray holds after a code span). Claude Code starts each line gray again, so a
  miss lasts only to the line's end. It starts "Last turn
  (HH:MM)", then `You:` with the prompt's first line (about 100 characters, `…` past that),
  then the replies, rendered to the pane's width less Claude Code's 5-column indent. The 40
  lines and 4 KiB caps still hold, and they count the escapes too.
- **Where prompts come from:** `pass-respawn` reads them at the pass from the transcript it
  already has (`transcript_path`): each main-chain user entry whose `origin.kind` is "human"
  (its `typed_prompt`), matched to the replies' turns by `promptId`. They go into
  `pass-last/<pane>.json` as `prompts: [{prompt_id, text, time}]`. Only the last WIDE (8 MiB)
  of the transcript is read. A typed slash command shows as typed (`/pass compact`), not as its
  `<command-message>` block, and an image shows as `[image]`. Each prompt is cut to 1 KiB or 12
  lines, whichever comes first, ending "… (N more lines)". With no transcript the file has no
  `prompts`, and every turn says no prompt. Rejected: a UserPromptSubmit hook recording each
  prompt, which costs a write per prompt for a popup.

**A refused pass, and leftover monitors** (found live 2026-10-12; Hayden's calls, part 2c).
- What happened: a capella-studio `/pass` was refused (`pass.log`: `outcome=busy busy: waits:
  monitor, monitor, monitor`). Three Monitor tasks were still listed at its Stop, and
  `respawn-pane -k` would kill them silently.
  - The gate was right, but the only notice was a few-second tmux status-line message. It came
    right after a reply that promised "the pane restarts". The label `waits:` was also wrong:
    those were tasks, and `waits` was empty.
- **The skill judges, the script enforces.** Before `pass-respawn`, the pass skill lists the
  session's running background tasks:
  - It stops leftovers whose job is done (`TaskStop`).
  - If any is still in use, it uses compact mode instead.
  - Its reply never promises a restart. It says the pane restarts unless the gate refuses.
  - `pass-respawn` still refuses a plain pass while any task but `dream` runs, so a model that
    skips the check can't kill a live watcher.
- **A refusal is loud:** a tmux message held until a key (`-d 0`) plus the `notify.sh` toast,
  naming the tasks and the fix ("3 monitors running: /pass compact, or stop them"). The label
  becomes `tasks:`.
- The watcher (part 2a) uses `pass-respawn`'s rule, so with tasks in flight its tiers say
  compact mode, never a plain pass that the gate would refuse.
- **Later (lane pass-busy, 2026-10-13):** an `artifact watch` (the live watch the Artifact tool
  arms on each publish, which `/tasks` lists under System tasks but whose id the model never
  sees) joins `dream` as ignored, after it blocked every plain pass in capella-studio. The refusal and the nudge name each task with its
  id, step 2 reads `pass-respawn --tasks` instead of `ps` and runs in both modes. Behavior:
  `skills/pass/SKILL.md`.

**Spikes first** (a scratch tmux window, driven from outside, with a `--settings` probe hook):

| # | Question | Decides |
|---|---|---|
| A1 | Does UserPromptSubmit see `/autopass on` before it expands? Try it both undefined and defined. Does `decision: block` with a `reason` show the line and cost no model turn? | a hook, or a mod's slash command |
| A2 | Is a SessionStart `systemMessage` shown on a `startup` respawned with a prompt argument, and where? Is a 3-4 KiB message truncated? | the whole reply in the banner, or a head plus "Ctrl-b Up for the rest" |
| A3 | Does the transcript's last main-chain assistant `usage` match the statusline's `current_usage` at a Stop and mid-turn? Is `isSidechain` set on subagent entries? | the parser and its fixture |
| A4 | Does a PostToolUse `additionalContext` reach the model on a main-session tool call? | the wrap-up and hard tiers inside long turns |
| A5 | Does a hook-blocked Stop share the payload's `prompt_id` with the Stop that ends its continuation? | how the banner groups replies into turns |

**Spike results** (2026-10-12, Claude Code 2.1.296, tmux 3.7c; harness in
`~/scratch/autopass-spike/`). The design holds, with one change from A1.
- **A1:** a *defined* command reaches UserPromptSubmit raw (`prompt: "/autopass on"`), and
  `decision: block` with a `reason` shows "UserPromptSubmit operation blocked by hook: <reason>"
  and runs no model turn. An *undefined* `/autopassx` never reaches the hook: Claude Code answers
  "Unknown command". **Change:** `/autopass` ships as a defined command with
  `disable-model-invocation: true`. The hook blocks it. The body runs only if the hook didn't, and
  says the hook isn't installed. (Superseded after PR 4: `/autopass` is a mod, see "The `/autopass` toggle".)
- **A2:** a 3.6 KiB SessionStart `systemMessage` shows in full, untruncated, as "SessionStart:startup
  says: ...". After a `respawn-pane` with a prompt argument it sits above the submitted prompt
  and stays on screen. The model can't see it: a random codeword in the banner came back `NONE`.
  The transcript keeps the text as `hook_success` and `hook_system_message` attachments.
- **A3:** the transcript's last main-chain assistant `usage` sum (input, cache read, cache
  creation) read 41,538 while the statusline showed 41.5k. Subagent entries go to
  `<session>/subagents/agent-<id>.jsonl`, never the main file, and their hook payloads carry
  `agent_id`. A split assistant message repeats its usage on each entry, so the last entry is
  right. Mid-turn, the last entry is the tool_use message, one tool result behind.
- **A4:** a main-session PostToolUse `additionalContext` reached the model (it followed the
  injected instruction in its reply).
- **A5:** yes. The blocked Stop has `stop_hook_active` false and the continuation's Stop has it
  true, with the same `prompt_id`. Recorded in "The last reply across a pass".
- **A6 (a typed skill command):** a typed `/probeskill hello` is one main-chain `user` entry
  (`origin.kind` "human") whose content is the string `<command-message>probeskill
  </command-message>\n<command-name>/probeskill</command-name>\n<command-args>hello
  </command-args>`, followed by an `isMeta` user entry holding the skill's body.
- **A7 (the statusline payload):** `context_window.total_input_tokens` equals the
  `current_usage` sum and the transcript's last usage, after one turn (52,075) and after a
  second (52,252). It is the current context, not a session total. `context_window_size` is
  1,000,000 for Opus 5.5.
- **A8 (the live smoke run, after install): at Stop the turn's last assistant entry is not yet
  readable in the transcript.**
  - What the smoke session (`185d6425`, scratch repo `~/scratch/autopass-smoke`) did:
    - Its first Stop wrote no count: `tokens()` found no assistant entry.
    - Its second Stop wrote 41,501, which is turn 1's count, while turn 2's entry says 41,541.
    - The entries' `timestamp` precedes `stop_hook_summary` by about 90 ms, but the file had
      not caught up when the hook read it.
    - A3 compared counts after the fact, so it missed this.
  - Before the fix: the Stop-time count lagged one turn, so a long final reply could cross a
    tier one Stop late. PostToolUse reads entries already written, so it stayed fresh.
  - **Probe (2026-10-12, `~/scratch/autopass-spike/probe8.py`, 13 Stops in one session):** every
    Stop hook started with the last main-chain user or assistant entry a user's (the prompt, a
    tool result, or a Stop hook's block reason), and the final reply appeared 54 to 112 ms into
    the hook, its text matching `last_assistant_message` each time. Short, tool, ~10k-character
    and blocked-then-continued turns all behaved the same. A child polling past the hook's exit
    saw it at the same moment, so the write isn't gated on the hook.
  - **Fix:** at Stop, while the last main-chain user or assistant entry is a user's (or none
    is in reach, as in an empty file), `context_watch.stop_tokens` re-reads every 25 ms for up to 1.5 s, then logs a line to
    `context-watch.err` and uses the last count. PostToolUse never waits. The probe session's
    `ctx` file then matched each turn's own count.

- **A10 (live smoke, 2026-10-12): a Monitor arrives as a `shell` task.** The Stop payload's
  `background_tasks` gave a Monitor `type: "shell"`, the same as a background `sleep` (fields:
  id, type, status, description, command; no monitor flag), on 2.1.296. The capella refusal
  earlier the same day logged `monitor`, so both labels occur. As `shell` it counted as busy:
  a lingering Monitor kept soft and wrap-up quiet, and the refusal said "1 shell".
  - **Fix (Hayden's call: classify by tool):** `stop_ring.task_types` relabels a `shell` task
    as `monitor` when its id is the `toolUseResult.taskId` of a result answering a Monitor
    call. One backward walk per file, over the transcript and then its subagents'
    transcripts, settles every listed shell id (`"taskId":"<id>"` for a Monitor's result,
    `"backgroundTaskId":"<id>"` for a Bash command's), so a Monitor started early in a long
    session, or by a subagent, still counts. Review round 1 replaced a last-8 MiB scan, which
    missed exactly those; round 2 made it one walk per file with a 2 s budget before the
    subagents' files (0.75 s warm for a 128 MiB transcript that names none of the ids, about
    2.5 s cold). stop-ring's Stop timeout went from 5 to 10 s for that cold read. The stop record, the ring and the
    watcher's Stop check all use it, so `pass-respawn` names the monitor too.

**Verify.**
- `context-watch` on transcript fixtures: below each tier, at each tier once per crossing, the
  hard tier re-arming, off, background work in flight, a subagent event, and a compact re-arming.
- The banner: a match, a stale entry, the wrong tab, shown once. `stop_ring.merge_replies` and its
  caps. `pass-respawn` writes `pass-last`.
- A live run at lowered tiers fires each tier once and ends in a passing `handoff-check`.
- A live `/pass` shows the banner with the old reply, Ctrl-b Up reopens it, and a Star still
  carries.

## After: the work repo's migration (its own PR in that repo, after PR 1 and PR 2 merge)

- `lane init` with the repo's lanes root, its setup command, a port range and its shared gates as locks
  (the concrete values are in the private notes).
- `lane adopt` each live worktree.
- Move each lane's paragraph out of STATUS.md into its record.
- Shrink STATUS.md to direction and backlog.
- Point the repo's lane recipe memory and its guardrails doc at the skill (one
  home per fact).
- Root new lane sessions in the lane (`lane open`), which S1 shows is all the sandbox needs.

## Critical files

New: `skills/lanes/{SKILL.md,scripts/lane}`, `hooks/lane-identity.sh`,
`hooks/{lane-guard.sh,lane_guard.py}`, `templates/LANE.md`, `docs/lanes.md`, `tests/lanes/`,
`skills/pass/{SKILL.md,scripts/pass-respawn}`.
PR 4: the modules "PR 4: auto-pass" lists under "As built" (`hooks/{context_watch.py,
autopass_state.py,stop_ring.py,pass_banner.py,md_render.py}`, `tmux/pass-last`,
`pass-respawn`), with `tests/setup/test_md_render.py`.
After PR 4: `skills/autopass/` (the mod: `.claude-plugin/plugin.json`, `hooks/register.ts`,
`types/index.d.ts`, `tests/autopass.test.ts`) and `hooks/autopass_toggle.py` (its CLI).
Edited: `settings.json`, `CLAUDE.md`, `skills/handoff/SKILL.md`, `templates/STATUS.md`,
`README.md`, `codex/AGENTS.md`, `setup.sh` (only if the bin loop needs the new paths).
Patterns to reuse:
- `hq/bin/hq-open`: the tmux launch and the excludedCommands rationale.
- `hooks/overwrite_guard.py`: guard structure and logging.
- `hooks/session-title.sh:82-128`: resolving a worktree's repo from `.git` files.
- `hooks/session-registry.sh`: the session JSON.
- `setup.sh`'s bin-link loop: installing to bin.

Process: each PR runs as a full-track effort with a `writer` in a worktree and a fresh
`reviewer` per fix round. It opens as a draft and is marked ready after docs, STATUS, install
and the smoke test from the branch. Push and merge only on Hayden's approval.

## Next: two workflow fixes (2026-10-14)

Hayden raised both on 2026-10-14 and picked a design for each the same day. Evidence: the
transcripts of that day and `~/scratch/lanes-ux/snapshot-2026-10-14.txt` (private).

### Lead and lanes say the same things twice (lane `ask-owner`, queued)

Hayden reads the lead's window and every lane's. Both kept asking "ready to merge?", "go for
`lane done`?" and "approve the push?". The root duplicate is in the docs: `lane done` runs only
from the lead (a lane's session is refused), yet the handoff skill tells the lane to propose it
and the lanes skill tells the lead to propose it too. Lanes also narrate the lead's messages
back to Hayden. No doc says which window owns which ask.

No session watches for merges. Hayden's words are the trigger: for #98 he typed "merged" in
lane-addr's window, and the lane told the lead; for #99 he typed "push and PR and merge" in
tab-bar's window, the lane ran `gh pr merge`, and then he ran the lead's reinstall himself with
`!` lines, because waiting on the lead was slower.

**Picked: B, the lane tells the lead and the lead acts on a standing approval.**
- Each ask has one owner. The lane owns its plan, push, draft PR, ready and merge. The lead owns
  new-lane tables, merge order, the post-merge chain and `lane done`.
- The lane that learns of a merge sends the lead "merged #N" and says nothing more about it to
  Hayden.
- The lead then runs, without asking: fetch, merge `main` into its branch, reinstall from the
  main checkout (settings and `~/.tmux.conf` copied first and diffed), the link check, rebase
  nudges to the other lanes, and `lane done`. It reports one line, or a failure.
- A lane with more PRs to come starts its record's Next with `Keep open: <why>`, and the lead
  skips `lane done` for it. `handoff-check --closing` fails on that line, so `lane done`
  refuses a kept lane mechanically. `--abandon` stays an ask rule.
- Lanes report their own state and asks, never the lead's messages.

| Situation | A: one owner per ask, docs only | B: A plus the standing approval | C: B plus a lead merge watcher |
|---|---|---|---|
| Normal merge from the lane | one lead ask per lane | no ask, one line | no ask, one line |
| Merge on GitHub, told to no session | lead asks when next spoken to | waits until Hayden says "merged" anywhere | caught within the poll interval |
| Lane session gone at the merge | same as above | lead catches it on its next turn (`lane ls`) | caught by the waiter |
| A post-merge step fails | lead reports | chain stops, lead reports | same as B |
| Lane stays open for more PRs | Hayden says no | `Keep open:` line, enforced by handoff-check | same as B |
| Safety boundary | unchanged | a scoped exception to "confirm before deleting" for `lane done` after a merge | same as B |
| Machinery | docs | docs, one message per merge | B plus a waiter per ready PR, re-armed every 2 h |

C lost because every merge so far went through a lane window, so the lane's message is the
event. Two watchers would also double the chain: two reinstalls, two reports.

Files: `skills/lanes/SKILL.md` (lifecycle step 6, "The lead" step 6, a one-owner table),
`docs/lanes.md`, `skills/handoff/SKILL.md` (stop proposing `lane done`),
`skills/handoff/scripts/handoff-check` (the `Keep open:` rule under `--closing`), tests in
`tests/lanes`. It overlaps lane excluded-guard on the two lanes docs, so it opens after that lane
closes. Until then the lead follows B by hand.

### The tab glyph misses "input wanted" (lane `turn-glyph`)

Hayden wants green whenever input from him is required or preferred, busy as now, and blank only
when nothing is wanted and no work runs. Two bugs stand in the way:
- Green comes only from the Notification matcher `permission_prompt|elicitation_dialog`. A turn
  that ends asking in plain text (lane excluded-guard's "add this line to settings.json", 01:11)
  leaves the tab blank.
- Every Stop writes idle, even while a subagent or a background shell runs. Only the ring knows
  the task rule (`hooks/stop_ring.py` `WAITS`: subagent, shell, workflow, cloud session).

**Picked: B, Haiku reads the reply.**
- Stop decides the state in one place, with the ring's task rule: counted tasks running means
  busy, otherwise idle. A background dev server therefore keeps the tab busy until the next turn
  (accepted).
- A detached call sends the tail of the Stop payload's `last_assistant_message` to Haiku for a
  yes or no: does the reply want something from Hayden (a question, an approval, a choice, a
  step only he can do, a proposed next step waiting on his go)? Yes paints green, which beats
  busy.
- The call writes only if the window still holds that Stop's turn (its `prompt_id`), so a new
  prompt or a queued restart is never painted over.
- An API error paints green and logs `input=error` in `ring.log`: redundancy over silence.
  Superseded 2026-12-07 (lane unknown-glyph): an error paints its own state, a grey `?`
  (unknown), since the Mac's no-token errors made green mean nothing there.
- `hooks/session-summary.sh` already calls Haiku with the subscription token, but it skips turns
  that grew the transcript less than 2 KiB, which are exactly the short asks. The classifier
  shares its HTTP code, not its gate.

| Situation | A: every finished turn green | B: Haiku reads the reply | C: a marker the model writes |
|---|---|---|---|
| Turn ends with a plain-text ask | green | green after about 1 to 2 s | green if the model wrote it |
| Turn ends with a report | green (the spec says blank) | blank | blank |
| Eight tabs, six idle (the snapshot) | nearly all green: no signal | green only where asked | depends on compliance |
| API or classifier failure | none | green, logged | none |
| Model drift, other repos | none | the model id can retire | silent misses, the bug today |
| Cost | none | one tiny Haiku call per attended Stop | marker noise in every asking reply |

A lost on the common case: most turns end with a report, so green would mean nothing. C fails
silently whenever a session forgets the rule. Routing every ask through AskUserQuestion was
rejected outright: it fits choices, not "add this line".

Probes before building: Haiku latency for a one-word answer; a replay of about 200 real
turn-ending replies from `~/.claude/projects` transcripts (the green rate, and a sample of each
class for Hayden to judge); that UserPromptSubmit fires for queued prompts and task notices, so
busy overwrites a stale green.

Files: `hooks/tmux-state.sh`, `hooks/stop_ring.py`, `hooks/session-summary.sh` (the shared Haiku
call), the Stop wiring in `settings.json`, `tests/setup/test_tmux_hooks.py`,
`tests/delegation/test_settings.py` (it pins Stop as idle), README's indicator section.

## Next: a device-wide mute for the toast and the ring (2026-10-20)

Hayden asked (2026-10-20) for one switch that mutes the Windows toast and the notify ring for
every session on the machine. No toggle exists today. It waits for a free lane slot; this section
settles its design first.

**Picked (Hayden, 2026-10-20), the lead's pick on all four forks:** a flag file in the state dir;
two switches, sound and toast; a mark in the tab bar plus a 1-hour option; the tmux menu plus a
`claude-mute` CLI.

What fires today:
- `hooks/notify.sh`, on a Notification (`permission_prompt|elicitation_dialog`): `play_ring` when
  a person sees the session (line 22), then the toast through `notify-toast.ps1` (line 50).
- `hooks/stop-ring.sh`, on Stop: `play_ring` after the settle second (line 74).
- `play_ring` (`hooks/session-pane.sh:59`) plays `C:\Windows\Media\notify.wav` through
  powershell.exe.
- The toast's XML has no `<audio>` element, so Windows likely adds its default chime to each
  toast (inferred: it depends on Windows' per-app sound setting). A sound mute that skips only
  `play_ring` would leave that chime.
- Windows' own Do not disturb already hides the toast for the whole machine, but not
  `play_ring`, which is a plain sound, not a notification.

### Fork 1: where the switch lives

| Situation | A: a flag file in the state dir | B: an env var in settings.json |
|---|---|---|
| Hayden flips it | every session's next ring or toast reads it | only sessions started after the edit |
| How he flips it | a menu entry or a CLI | a by-hand edit of a protected file, then `./setup.sh` |
| A sandboxed command tries to mute | can't: `~/.local/state` is outside the sandbox's writable paths | can't: settings.json is denyWrite |
| The flag file is unreadable | not muted, and the ring log says why (redundancy over silence) | not applicable |
| A new device | no file means not muted | the baseline decides |
| Cost | one small file read per ring or toast | none at run time |

Lead's pick: A. B fails the "at once, every session" part of the ask.

### Fork 2: one switch or two

| Situation | A: one switch, both (Hayden's words) | B: sound and toast apart | C: one switch for sound; Windows' Do not disturb hides toasts |
|---|---|---|---|
| A meeting, a call, the night | one flip | two flips (or a "both" entry) | two places: the menu and Windows |
| Quiet room: see asks, hear nothing | not possible | sound off, toast on (silent) | the default when muted |
| Toasts piling up, sound wanted | not possible | toast off, sound on | Windows' Do not disturb |
| Menu | one entry | two entries | one entry |

Lead's pick: B. The quiet-room case is the common reason to mute sound, and A can't serve it.
While sound is muted, a toast that still shows passes a new `-Silent` switch to
`notify-toast.ps1`, which adds `<audio silent="true"/>`.

### Fork 3: noticing a forgotten mute

| Situation | A: a mark in the tab bar while muted | B: A plus a timed mute (1 hour, or until off) | C: neither |
|---|---|---|---|
| Forgot to unmute after a meeting | the mark shows on every client | the hour runs out by itself | asks go unheard for hours |
| Muted overnight on purpose | the mark | pick "until off" | fine |
| A session outside tmux | no mark, still muted | the hour still runs out | same |
| Cost | `status-right` (`tmux/claude.conf:49`) reads the flag | plus an expiry in the flag | none |

Lead's pick: B, for redundancy over silence: a forgotten mute is a silent miss.

### Fork 4: where to flip it

| Situation | A: the global tmux menu (Ctrl-b Enter, `tmux/base.conf:40`) plus a CLI | B: A plus a `/mute` slash command (a mod, like `/autopass`) |
|---|---|---|
| In a tmux tab | the menu | the menu or `/mute` |
| Outside tmux | `! claude-mute on` at any prompt | `/mute` |
| Cost | one CLI, one menu block | plus a mod (`skills/autopass` is the pattern) and its tests |

Lead's pick: A. Every session on the PC runs in tmux, and the CLI covers the rest.
As built (lane mute): a `!` line at a Claude prompt may run inside Claude's sandbox, which can't
write the flag, so outside tmux the CLI runs from a shell outside Claude; `claude-mute` says so
when the write is refused.

Shared rules, whatever the picks: the flag is one JSON file in `$XDG_STATE_HOME/dotclaude/`
(read and write it like `hooks/autopass_state.py`'s `load_json`/`write_json`); `ring_log`
records a muted ring as `quiet muted=1`, so `ring.log` still explains a silence; the per-tab
menus in `tmux/claude.conf` stay per tab.

Files: `hooks/session-pane.sh` (a `read_mute` helper beside `play_ring`), `hooks/notify.sh`,
`hooks/stop-ring.sh`, `notify-toast.ps1`, a new `tmux/claude-mute` CLI linked by
`setup-tmux.sh:73-78`, `tmux/base.conf`, `tmux/claude.conf`, `tests/setup/test_tmux_hooks.py`,
and README's indicator section. None of them is a file lanes summary-retire, link-atomic or
practices expect to change.

## Next: the setup improver and the repo improver (2026-12-17)

Status: Design 1's step 1 is built (`hooks/improver_collect.py`, `hooks/improver-due.sh`), with two
changes Hayden approved on 2026-12-21, marked below. Step 2 is built as the typed skill `improver`
(`skills/improver/`, 2026-12-23). The rest is design only.

Hayden asked (2026-12-17) for a robust, cheap system that keeps looking for improvements in the
skills (handoff and pass included) and the rest of the Claude setup, and a separate one for
decisions and code. Approved as a design; building each further step waits for his word.
Evidence and usage numbers are private: `~/scratch/research/setup-improver-2026-12-17.md`.

Why now: the most used skills (handoff, pass) have script tests but no eval found of whether a
handoff helps the next session. A rule kept only in prose drifts: handoff's size limit for STATUS.md
is 100 to 120 lines, and the file is past 1,800. A reminder alone is ignored: two items in
`skills/delegation/due.toml` stayed overdue for six weeks.

The model is exam-prep's retro (`skills/exam-prep/workflows/12-retro.md`): read real sessions,
propose, get Hayden's approval, put a change on trial for a round, then keep it or drop it.

### Design 1: the setup improver (skills, hooks, CLAUDE.md)

Finding a problem is cheap and automatic. Changing anything is gated and needs Hayden.

1. **Collect:** weekly, by script, with no model call. It starts at session start in the background,
   as `hooks/delegation-due.sh` starts the daily audit.
   - It counts hook refusals and resends, Hayden's corrections and refused tool calls, dialog
     answers that differ from the recommendation, skills that never load, files past their own size
     limit, and overdue checks, each with the number of sessions it could have happened in.
   - **Changed:** his corrections are not counted. Read by hand, most hits of a word pattern were
     plain questions, so a hit is only kept as an excerpt for step 2. The counts use what is
     certain: calls he refused, answers that differ from the recommendation, and interrupts.
   - A refused call sent again unchanged counts as `at-once` when no call and no word from him came between,
     and as `same` otherwise (2026-12-23). Counted together they misled: most of the long-runs check's
     unchanged resends came after the skill it asks for was loaded.
   - It skips scripted sessions (transcript `entrypoint` other than `cli`).
   - It takes Hayden's words the way `skills/exam-prep/scripts/condense.py` does, which drops peer
     messages, hook output and other text Claude Code puts in a user turn. Otherwise a peer's
     message could count as his correction.
   - It splits the pieces of work at random into a reading half and a test half before anyone reads
     them. Step 2 sees flagged moments from the reading half only; the test half gives counts.
   - It saves the counts and the flagged excerpts in a private directory outside the repo, since
     transcripts are deleted after a while.
   - It records when it last ran and how many sessions it read, and checks itself against a
     transcript with known problems. A run that reads nothing, or misses those, is a failure and is
     shown as one. **Changed:** the session-start hook names a failed run, or two weeks without a
     good one, and `lane ls` in dotclaude names the same (2026-12-23).
2. **Read:** when Hayden runs it, under a spend cap. Agents read only the flagged moments, with read
   tools only, as data. A problem counts once it has happened twice. One data loss, leaked secret or
   other serious failure counts at once. A round makes at most three proposals, and removing text
   counts as one. Until a round is read, `lane ls` in dotclaude repeats the count of unread moments
   and the time the last round read up to; `improver_collect.py mark-read` ends a round (2026-12-23).
   - `improver_round.py bundle` gives the agents copies of the excerpts with the session ids
     replaced, so nothing in them points to a transcript, and `improver_round.py cost` prices each agent from
     its real token counts. A deny rule in `settings.json` and `policy.toml` closes the test half.
3. **Fix at the strongest level that works:** remove the cause, then a script or hook, then a test,
   and wording last.
4. **Prove it, by kind:**
   - Mechanical (a size check): a test that fails on the real past mistake, rewritten with made-up
     content. No eval.
   - Checkable behavior: an eval under the rules below.
   - Judgment or taste, or too few cases to measure: no score. Hayden compares unlabeled before and
     after pairs, or approves the change as a trial, which ships marked as one and is kept or dropped
     at the next round.
5. **Ship:** one lane PR, with push and merge approvals as they are. Nothing edits an installed
   skill outside that. The retro's privacy steps apply (12-retro steps 6 and 7): the denylist over
   every commit and the PR text, and a reviewer who looks for paraphrased private content.
6. **Check in real use:** compare the problem's rate per session that could have had it, before and
   after, once enough sessions have passed to tell a change from the usual week-to-week spread. Too
   few sessions reads "can't tell yet". If it didn't improve, propose taking the change out; Hayden
   decides. Rejected proposals are logged with the reason, so a later round doesn't repeat them.

Eval rules, one per way a score can mislead:

| Problem | Rule |
|---|---|
| Vague checks | Scripts grade first. A model judge counts only after it agrees with about 30 cases graded by hand |
| Made-up inputs | Cases come from real sessions and stay in the private directory, the eval's plugin included |
| Noise | Run the unchanged version several times first. A gain must be larger than that spread |
| Overfitting | Step 1's split is by piece of work, since one lane spans several sessions. The agent that proposes edits never sees the test half. Each target gets fresh test cases once its old ones have picked a winner |
| Trade-offs | One goal per climb and a floor on everything else. Cases that passed in every baseline run must still pass: one that fails is rerun several times, and the change is rejected if its pass rate fell by more than the spread |
| The score isn't the real thing | Step 6, which looks at real sessions after shipping |

The runner adds no word such as "eval" or "judge" to the paths and prompts the session sees. Whether
it used the skill is read from its transcript, not from what it says.

**First targets.** Each starts with a 20-case pilot that measures cost and nothing else (a pass rate
over 20 cases is good to about 22 points either way). The projected cost goes to Hayden before the
full run.
- **The replay of past questions** for the "ask Hayden less" rule (STATUS.md backlog). It uses the
  answered dialog questions that had exactly one recommended option. The rule is tuned on the reading
  half, and the pass mark is computed once, on the test half:
  - **Must-ask questions** are labeled first, by the rule's own list: money past the agreed limit,
    anything public or destructive, and a choice that would loosen security. They are kept out of
    every count below. The rule must ask about each: deciding even one fails it, whether or not it
    agrees with him. A cheaper or safer choice that the rule may decide is not on this list.
  - **How answers count:** a typed answer is first sorted, by hand or by a checked judge, into agrees,
    differs or asks something back. Agreeing counts as no difference, asking back counts as a
    difference, and none are left out.
  - **The earlier recommendation is hidden** before the rule sees a question: the label is removed, the
    options are shuffled (the recommended one nearly always comes first), and the text before the
    question is stripped of it. Otherwise the replay measures agreement with the earlier session.
  - **Pass:** of the remaining questions, the rule decides at least a quarter, and at most 1 in 10 of
    those differ from what Hayden chose. That share must also be lower than the baseline's: the share
    that differs when the earlier recommendation is taken on every remaining question. The gap's 95%
    interval, resampled by piece of work, must stay above zero.
  - The newest questions are also reported apart, since his answers have shifted over time.
- **Handoff.** First STATUS.md is trimmed (done 2026-12-19). Then `handoff-check` gets a size check
  (built in lane status-size) that a repo opts in to on each device with `lane init --status-limit
  N`, never a file in the repo (Hayden, 2026-12-19), dotclaude first: in a repo that has, it fails a status file over the limit
  that is longer than at the last commit the repo's main branch holds (for a lane's record, which
  is never committed, over the limit alone). In every other repo it only warns, so no merge or pass
  there stops. Then comes an eval of whether
  the next session had what it needed or Hayden had to repeat it.

### Design 2: the repo improver (decisions and code)

The same six steps and eval rules in a skill of its own, with separate state per repo. It is built
only after design 1 has finished one full round.

- **Code:** it reads reverts, fixes to recently changed lines, repeated review findings and flaky
  tests. A mistake seen twice gets a structural fix, or else a lint or test that fails on the real
  past mistake.
- **Decisions:** each logged decision says what is expected and when to check it. At that date it is
  marked held, failed or unknown. The share that held is never a score, since that would reward safe
  predictions.
- One repo's findings never go into another repo, and never into this public one.

### Build or reuse

- **SkillOpt (microsoft/SkillOpt, MIT): ideas only.** With a subscription login its replay leaves out
  the user's hooks and other skills, so it can't judge handoff, pass or lanes. Its authors report
  little gain where a strong model already does well. Taken: no case may get worse, small edits, the
  log of rejected edits. Its stress test shows why a gate matters, though it is one run of a weak
  model on one benchmark and wasn't reproduced here: without a gate the score fell from 0.554 to
  0.026, and with one it stayed at 0.570.
- **`claude plugin eval`: tried first as the runner.** It has repeats, a no-skill comparison and a
  cost ceiling, and can continue a saved transcript. It loads no personal settings, hooks or
  CLAUDE.md, so a case must ship what it needs. The random split is ours to add. Where it doesn't
  fit: `tests/long_runs/run.py`, `tests/practices/run.py`.
- **pstack (cursor/plugins, MIT):** `correct` for the fix order, `reflect` for which findings to
  keep, its eval playbook for hiding the test, `ketchup` and `show-me-your-work` for the away skill,
  `benchmark-checklist` for the automated Chrome timing.

### Open

- What the replay and a handoff eval cost.
- Whether `claude plugin eval` can run a handoff case with our hooks.
- Whether a script can spot corrections. Compare it with 50 sessions read by hand.
- How many sessions step 6 needs before it can tell.
