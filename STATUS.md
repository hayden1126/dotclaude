# STATUS: dotclaude repo

> Living state. Update at the end of every working block so a fresh session can resume after `/clear`.
> Forward-looking only: current state and next steps. Git holds the history; memory holds durable
> decisions ([[dotclaude-handoff-skill]], [[dotclaude-research-sourcing-skill]],
> [[dotclaude-chrome-devtools-wsl]]). Per-effort design lives in the repo's `PLAN.md` or its doc,
> not only under `~/.claude/plans/`, which the next plan overwrites ([[plan-file-not-durable]]).

Last updated: 2026-12-17
Base: `main`. For branch / PR / push state, run `gh pr list` and `git log main..HEAD` (derive it; not
stored here).
Lead branch: `chore/after-pr4` (the lead's STATUS commits; the lane next in merge order carries
them, `skills/lanes/SKILL.md` Lifecycle step 6).

## Done (recent; git, the linked plans and memory hold the detail)
- **tmux indicator and sounds** (live on the PC; [[dotclaude-tmux-indicator]]):
  `hooks/session-pane.sh` decides tab vs off-tab (its header holds the rules), `tmux-claude-status`
  maps a background session to its tab. Ring decisions: `ring.log`.
- **Sandbox gap fixes** (installed on the PC): code that runs outside the sandbox is `denyWrite`, tool
  tokens and shell history are `denyRead`. Findings: `~/scratch/sandbox-audit/FINDINGS.md` (private).
- **Merged and live:** PRs #62 to #73 (watch guard, hook payload sweep, git permission
  rules, `rm` never asks, tmux and sandbox fixes, the chrome-devtools 1.9.0 pin, the deck geometry
  gate, the Stop ring's quiet-while-busy (#72) and 1 s settle for a queued restart (#73), push and
  merge permissions (#71: `git push origin <branch>` and `gh pr create` run, anything that can
  reach `main` asks)), read-only `gh` allow rules (#79), the dead `git push * :*` rule dropped
  (#80), delegation hardening Stage 3 (PRs #42 to #55). README and `docs/delegation.md` hold the
  detail; lessons in [[cc-stop-hook-facts]], [[cc-auto-mode-config-facts]],
  [[dotclaude-danger-guard-retired]].
- Older: `git log` and the PRs back to #10. One stays here because git can't show it: client deck
  data left the tree in PR #28, and its history was deliberately left as-is (Hayden's call).
- **Codex setup shared with a friend** (2026-09-29): a private page; its link is in
  `~/scratch/lanes/PRIVATE.md`.
- **tmux tabs come back after their server dies** (PR #70, installed 2026-10-05; design in
  `PLAN.md`, behavior in README "Tabs come back after a reboot", decisions in
  [[dotclaude-tmux-restore]]). Ran for real on 2026-10-13 (`restore.log`, 13:58
  local).
- **Green only for a real ask** (PR #74, live on the PC): the wait hook matches
  `permission_prompt|elicitation_dialog`. The cause is inferred, not proven; if a window goes green
  again with no ask, log `notification_type` in `tmux-state.sh`.
- **Overwrite guard and memory under git** (PR #75; installed and smoke-tested on the PC
  2026-10-06: a fresh session's blind Write was denied, and `memory.git` took its first commit).
  The brief's "Results" holds the experiments and Hayden's calls. **Watch:** `overwrite-guard.log`
  for denies that were really reads (the replay predicts about 6% of overwrites). The Write tool's
  own check is gone since 2.1.286; if Anthropic restores it, read-proof becomes redundant but
  harmless.
- **Delete guard for sandbox-off commands** (PR #78; installed from its branch and smoke-tested on
  the PC 2026-10-06: a fresh session's sandbox-off `rm -rf "$TMPDIR"/...` was
  denied before it ran). Rules and accepted limits: `hooks/delete_guard.py`'s docstring.
  Its replay numbers are in that docstring. **Watch:** `delete-guard.log` for a
  deny of a safe command. Same PR: the finish-before-merge rule (CLAUDE.md Boundaries, handoff
  step 5).
- **Read-only git and pipe filters skip the classifier** (PR #81; installed from its
  branch, and a fresh auto-mode session ran the once-denied `git status -sb | head -1` by rule on
  2026-10-07, while `git log --output=` asked). The rules and their `cd`/`-C` limits: README.
  The classifier refuses edits that add allow rules ("Self-Modification"): Hayden applies those.
- **A plain `setup-tmux.sh` re-run keeps `base.conf`** (`fix/tmux-base-sticky`; installed from its
  branch 2026-10-07, and a plain re-run on the PC left `~/.tmux.conf` unchanged). The PR #70 install
  ran it without `--base`, which then meant "drop base.conf"; the live server kept `mouse on` until
  a reboot brought up a server with no mouse, click-to-tab or Ctrl-b Enter menu. `--no-base` now
  drops it.
- **The PR lifecycle short of a merge skips the classifier** (`fix/gh-pr-ready-allow`, Hayden's
  call 2026-10-09; installed from its branch, and a fresh auto-mode `claude -p` ran
  `gh pr ready 999999` straight to GitHub). The verbs and the test that ties rules to the
  workflow docs: README's permissions paragraph; why: [[policy-to-complete-rules]].
- **Star and Shelve Claude tabs** (PR #83, `feat/tmux-shelf`; installed from its branch and
  smoke-tested by Hayden on the PC 2026-10-08: right-click Star and Shelve, the Shelf, reopen).
  Right-click a tab, Ctrl-b S or Ctrl-b Enter: Star (★, a bookmark that follows the tab across
  `/clear`) or Shelve (save and close; restore skips it; reopening takes it off). Design,
  situations, limits: `PLAN.md`; behavior: README "Star and Shelve keep a chat after its tab
  closes"; decisions and traps: [[dotclaude-tmux-shelf]]. Pane to session comes from
  `~/.claude/sessions/<pid>.json` (undocumented; the registry is the fallback).

## In flight
- **dotclaude runs in lanes (since 2026-10-12).** The lead is the main checkout. Lanes live in
  `~/dotclaude-lanes/`, and each lane's state is in its record (`lane ls`, `lane asks`), not
  here. The config caps live lanes at 4 (Hayden kept 4 on 2026-10-25, for RAM), with locks
  `install` and `suite`.
  - **Merged through lanes or lead PRs, installed from main and closed:** #90 to #150
    (2026-10-12 to 2026-10-29). `gh pr list --state merged --limit 60` names each; the closed
    records under `.git/lanes/_closed/<id>-<date>/` hold the detail, and older STATUS text is in
    `git log -p -- STATUS.md`. Kept from them, since code alone doesn't say why:
    - #115 left the tab glyph's prompt at v4: an ask a reply only announces for later stays a
      documented known miss (`hooks/wants_input.py`'s docstring).
    - #145 (model-pin): `ANTHROPIC_MODEL` pins new sessions to Opus, so `/model` switches only
      the current session; effort stays unpinned (`CLAUDE_CODE_EFFORT_LEVEL` would lock
      `/effort` everywhere).
    - #148 (SP1 to SP13): sp-gaps' private replay (`~/scratch/sandbox-audit/sp-replay/replay.py`)
      is the regression check for the next policy-table change. Each review round found new
      bypasses in the option tables, so a later finding gets its own lane, not a reopened PR.
    - #144 (exam-prep): rules public, evidence private (Hayden, 2026-10-20).
    - Design notes: [[dotclaude-tab-bar]], [[dotclaude-remote-paste]], `PLAN.md` ("Next: a
      device-wide mute").
  - **Live lanes** (briefs in each record). Merge order (Hayden's picks,
    2026-11-07, 2026-11-08 and 2026-11-10): lane exam-prep #184 (round 2's retro) merged
    2026-11-13 (c060d9f) and is installed from main, lane closed, under Hayden's freeze lift
    ("ignore freeze, finish exam-prep"; #183, round 1, merged 2026-11-10). Round 3's retro starts
    in a new lane from `~/scratch/exam-prep/rounds/2/retro.md`, trials K02, K67, K68 carried in.
    Stop-check merged 2026-11-29 as #182 (merge 52aef6e: a Stop hook so a lane session stops
    only on something it waits for, `Waiting on <who>:` passes, and `lane ls` marks stalled
    lanes), installed from main; the lane keeps open a week for live `stop-check.log` data into
    `replay_stops.py`, parked 2026-11-29 on its "park me": on 2026-12-06 the lead runs `lane open
    stop-check` for that replay. Lock-guard merged 2026-11-30 as #193 (merge 8a16acb: opt-in
    PATH wrappers refuse an unlocked heavy run in a lane session, and one-use lock tickets, opt-in
    per repo with `lane init --lock-tickets`), installed from main; its scoped `systemd-run` test
    skips on the PC, which has no systemd user manager. Macos-port's PR 1 merged 2026-11-30 as #192
    (merge b6c1fd3: setup.sh and the hooks run on macOS, smoke-tested on Hayden's Mac), installed
    from main; the lane stays open for PR 2 (the /proc readers, lane, /pass, tmux), which follows
    lock-queue. Lock-queue's PR 1 merged 2026-11-30 as #194 (merge 7d26b37: `lane lock` queues
    first come, first served, `--shared` for untimed runs with an exclusive waiter blocking later
    shared ones, counted slots built but off, `lane ls` names shared holders), installed from
    main; the lane stays open for PR 2, the machine-wide lock. Until that ships, dotclaude trials
    and full suites run under another repo's heavy-run lock line, fail-fast, on that repo's
    lead's ask (2026-11-30). **Slot queue (2026-12-01):** the other two repos switched to the
    machine locks at 22:39Z (smoke passed), so dotclaude heavy runs use plain bare `lane lock suite`
    / `lane trial`, no flock wrapper. Still one at a time, in merge order, each on the lead's
    "slot: go" (gh-asks got it 22:45Z): gh-asks (tests/setup and
    tests/practices, then its trial), plan-wait (base trial at its then-HEAD, driver by absolute
    path), wait-glyph (`lane trial plan-wait`, which also covers plan-wait plus wait-glyph). Three
    lanes ran heavies outside the line 21:02-21:52Z: their briefs lacked this rule. Glyph-wait merged 2026-12-01 as #195 (merge 981cb85:
    `hooks/wants_input.py` reads a reply's wait lines before Haiku, so a Waiting on you list is
    yes and a reply waiting only on the lead or a lane is no; the tab had turned green on
    `Waiting on the lead:` endings), installed from main; trial 602 s green. Lock-queue's PR 2
    merged 2026-12-01 as #196 (merge 3bb8fe0: machine locks every repo's lanes share, a repo
    lock mapped onto them with modes), installed from main, lane closed. Macos-port's PR 2 merged
    2026-12-02 as #200 (merge 8cd93ec: `lane`, /pass, the delete guard, the session registry and
    the tmux scripts on macOS; trial at 25e3000 1028 s green, Mac round passed), installed from
    main, lane closed; the eight test dirs never run on the Mac are a later request. Gh-asks
    merged 2026-12-02 as #197 (merge 693fb65: an approved push covers its draft PR, ready
    without an ask once the gates pass, `gh api graphql` reads allowed with mutations asking,
    and a fail-closed hook denying gh PR or issue text that matches the private denylists;
    trial at 9caaecf green, smoke 4/4), installed from main, lane closed. Next in merge order:
    wait-glyph (plan-wait merged 2026-12-02 as #201, merge 07087b4: a Keep-open lane plans its
    next item in `.lane-next/` while its PR waits on the merge; trial at ea0c3a8 green over 11
    dirs, the two later message-only fixes covered by test_next; installed from main, lane
    closed). Wait-glyph merged 2026-12-02 as #198 (merge cef9def: false green tab glyphs on
    replies waiting on the lead or a reviewer; trial at 3ce35f0 green, live check passed),
    installed from main, lane closed. Compact-check merged 2026-12-02 as #199 (merge e50a33d:
    `idleCompaction: false`, a context-watch.err line when a lane falls back to autopass off;
    trial at da2e17c green), installed from main, lane closed. Next: mocks-picks, then mac-tests
    (Mac), then practices' next turn, then
    new lanes for the `--admin` merge step and the Bash overwrite check (Hayden, 2026-11-19); demo-av PR 3 goes
    last (Hayden, 2026-11-17: "park demo-av because not important"). Inventory merged 2026-11-19
    as #191 (merge d09bc4c: `claude plugin restore-set-aside` asks, and the inventory test passes
    on main again), installed from main, lane closed; it went ahead of stop-check on Hayden's
    swap, 2026-11-19, after it installed out of turn. Trial-fix merged 2026-11-17
    as #190 (merge adde9d2: `lane trial` builds its tree as an unregistered checkout, so it runs
    sandboxed again; the CLAUDE.md line on recommended options), installed from main, lane
    closed. Guards merged 2026-11-17 as
    #181 (merge 1c82f18: a long-runs check on test and trial commands, `gh pr ready` refused
    without a `Skipped:` line, a kept-open lane passes on the lead's "#N chain done: run /pass"),
    installed from main, lane closed. Done-gate merged 2026-11-17 as #189 (merge b593801:
    `lane done` refuses a live session with a turn newer than its record), installed from
    main, lane closed. Policy-local merged 2026-11-17 as #188
    (merge 288acdc: a root-owned `/etc/dotclaude/policy.local.toml` can add MCP read tools;
    live check passed through another repo's lane), installed from main, lane closed. Lane mocks went first (Hayden, 2026-11-16: "Mocks first"),
    then demo-av PR 4 merged 2026-11-16 as #180 (merge d0a9cbd: demo content planning in
    `demo-first-scope`, captions on by default, `demo-video` no longer manual-only; no layered
    invideo test, the connector still 404s), installed from main; lane demo-av stays open for PR 3.
    Then: 1 practices (Hayden's scope, 2026-11-16: its data-layer PR, merged 2026-11-16 as #186
    (merge c2df114) and installed from main, then client-code, merged 2026-11-16 as #187
    (merge 689ea9a) and installed from main; it keeps open for batch #172 and the research gate),
    2 verify-app (merged 2026-11-16 as #179, merge a1f288e, installed from main, lane closed) (`feat/verify-app`, the
    launch-and-check skill template, proved on shodo), 3 demo-av's music, transitions and
    footage PR (its PR 3), 4 guards (`fix/lane-guards`, opened 2026-11-08, Hayden's three picks; it
    changes `hooks/practices_check.py` as lane practices does), 5 stop-check (`fix/idle-stops`,
    opened 2026-11-09 on Hayden's "open lane now": a Stop hook so lane sessions stop only on
    something they wait for, and `lane ls` marking stalled lanes; it changes settings.json and
    the lanes skill, as guards does; draft #182). Guards, practices and stop-check parked 2026-11-09
    (pushed, waiting their turn). All change README.md or may. On opening, stop-check merges
    main and resolves #189's and #181's overlap (skills/lanes/SKILL.md, docs/lanes.md,
    README.md; stop-check also `lane` and lanelib.py). Stop-check also checks its hook against
    #189: a post-merge turn ending `Waiting on you:` after the record write holds `lane done`,
    while `Waiting on the lead:` passes. Lane daily-report (opened
    2026-11-15) closed unmerged the same day, no commits: Hayden moved the skill into the client
    repo as a project skill (his pick in that lane's dialog, session 9a2a47a7), so it leaves
    dotclaude. Its design went to that repo's lead.
    The backlog items these lanes took keep their full text in `git show 617d244:STATUS.md`.
    **The install freeze is over and the hackathon is off** (Hayden, 2026-11-15: "no more freeze,
    not doing hackathon"): merges and installs resume in the order above.
    Merged and installed from main, all closed: mocks (#185, 2026-11-16: the mocks skill upgrade), chrome-dup (#151, 2026-10-29: one chrome-devtools
    server, the plugin's; sandbox gap fixes N1 and N3's bun part, `hooks/sandbox-caches.sh`; its
    install changed running sessions' sandbox live, [[cc-sandbox-config-reloads-live]]),
    lane-fixes (#152, 2026-10-30: an unclosed `<!--` fails handoff-check and `lane done`, trial
    no-ids fail, `trial_locks`; docs/lanes.md "Known limits of reading the flag from prose") and
    pass-fixes (#154, 2026-10-31: compact-pass fixes; excluded-guard rule 1 judges path arguments
    where git finds the repo, with a zsh-like lexer and refusals that say what to run instead;
    handoff-check refuses a repo whose own config sets a filter command or an lfs.extension key),
    cache-gaps (#157, 2026-11-01: sandbox gaps N2 and N3; sandboxed Bash writes only
    `~/.cache/claude-sandbox` among the caches, an npx shim in `bin/npx`, uv and pnpm in copy
    mode, `bin/cache-unlink`; a session started before its install needs a `/pass` for the new
    cache env, and its plugin MCP servers pick up the shim only on restart),
    park (#153, 2026-10-31: `lane park`, a parked state outside the cap; the smoke ran in a
    throwaway lanes repo, nothing public), guard-gaps (#156, 2026-11-01: the excluded-guard
    design gaps G-A to G-E; setup sets the global `fetch.recurseSubmodules=false`; a lone
    excluded call from below its repo top, or from no repo under a writable dir, is refused with
    "run it from the top"; its replay counted 87 new refusals in about 4,360 past calls),
    subagent-wait (#158, 2026-11-03: report-check refuses a subagent's handback while its own
    background command runs, for the 180 s move to the background; `test_hook_payloads` hands
    hooks an attended env; merged ahead of design-audit on Hayden's swap),
    fork-start (#160, 2026-11-03: SessionStart hooks run on forked sessions, source `fork`;
    capella-studio lane artexport's report; a fork's hook output never reaches its model, so it
    knows its lane only from the parent's copied line, docs/lanes.md S5; the delegation canary
    checks the source enum; untried against lane practices' settings.json change),
    demo-av PR 2 (#178, 2026-11-08, merge 6d79a4b: an "Edit in invideo" section in
    `demo-video`; the invideo allow rules live only in the machine overlay, added by Hayden
    before the freeze; installed from main; the lane stays open for PR 3),
    lanes-turn (#177, 2026-11-08, merge ad66361: merge turns, so only the lane next in merge
    order merges main, the lead tells a lane its turn, and a waiting lane merges early only on
    the `main-touched` board flag; `lane trial` ignores merge drivers on git 2.43+; the close
    gate's two missing cases; `install: held by` adds `overdue`; three test flakes fixed
    (`fg_pane` setpgid, the tmux hooks teardown race, approval-marker dates read at import);
    installed from main; closed),
    demo-av PR 1 (#176, 2026-11-08, merge cf9edc9: a voiceover step in `demo-video`,
    `voice.mjs` builds `demo-voice.mp4` from one read or per-beat clips at the take's exact
    length, with `cues`, `add` and `check`; `record.mjs` moves a stale voice aside on a new
    take; installed from main; the lane stays open for PR 2),
    speed (#174, 2026-11-07, merge 400fe32: the `long-runs` skill, for planning long or
    multi-part jobs and writing down each skip, plus one CLAUDE.md line to load it and quote
    only measured times; running sessions get the line at their next start or `/pass`;
    installed from main),
    mocks (#175, 2026-11-07, merge dfb7219: the `mocks` skill for one-screen clickable design
    mocks, its template and a stdlib layout check, plus a pointer in `frontend-ui-discipline`;
    installed from main),
    license (#173, 2026-11-07, merge 54bf289: the MIT LICENSE, the licences of three adapted
    sources carried beside them, README's third-party list and a test that keeps it complete;
    installed from main),
    env-names (#171, 2026-11-07, merge 87ab19f: `secret-scan` and the hackathon gitignore
    template catch `.env~`, `.envrc-local` and other backup and copy names; installed from main),
    merge-record (#170, 2026-11-07, merge 20d8bcd: a lane writes its after-merge record only
    after the merge command returns, and `lane ls --check` shows the gate's reason; installed
    from main),
    practices (#169, 2026-11-07, merge 459bda9: the `dependencies` skill and SEC-64, the install
    check, live on the PC; hackathon mode turns SEC-64 off through Hayden's own `practices-gate`
    line at kickoff; installed from main; the lane stays open for later PRs),
    hackathon (#168, 2026-11-06, merge 18869e2: the hackathon mode skills, `interview`,
    `frontend-motion`, `secret-scan`, the SEC-64 kickoff step; installed from main),
    deny-rules (#167, 2026-11-06: SW3, SW7, SW12, SW14, SW4, DA12 (a) and PG1; installed before
    lane hackathon's dry run on Hayden's pick; Hayden's leftover asks are in its closed record's
    Asks for Hayden, `.git/lanes/_closed/deny-rules-2026-11-06/`),
    dev-cycle (#166, 2026-11-05: the external-skills ports, `quality-lens`, stalled-chain rules in
    the lanes skill, and `writing-voice` split into `technical-writing`, `formal-voice` and
    `casual-voice`; a running session keeps the old CLAUDE.md until its next start),
    npx-cwd (#165, 2026-11-05: SW1; a launch by Claude Code starts at `/`),
    hook-isolate (#163, 2026-11-04: DA17 parts (a) and (b); hook shims and Python shebangs run
    `python3 -I`; the widened Edit denies, so a `~/.local/lib` install needs the sandbox off),
    design-audit (#159, 2026-11-03: the ask-check `threat` rule and the CLAUDE.md line on naming what
    runs outside the sandbox; its findings, DA1 to DA17, are private and backlogged by id).
    Merged and installed: ports (#155, 2026-11-01: `lane serve`
    with the listener check, a block of ports per lane in `lane ls`, the midnight test flake;
    #161, 2026-11-04: DA15/DA16 and private rows LR1 to LR7, so `lane new` verifies its checkout
    against a fetched store and refuses in the sandbox, the store fetches take only the global
    and system `credential.*` keys, and open, adopt and done respect a finishing lock; residuals
    in the private rows; #162, 2026-11-05: `lane port ls`, `lane port who` and the lane's serves
    in the session-start line, no `claim` on Hayden's pick; its last PR).
    #154's install made new refusals live in every session: arithmetic like `$((SECONDS+12))` and
    `git -C <dir> fetch` in a command that would leave the sandbox.
  - Once pushed, a lane merges `origin/main` into its branch, since force pushes are denied.

  Backlog:
  - **Try T3 Code as a session UI (backlog, Hayden 2026-12-05).** T3 Code (pingdotgg/t3code, MIT,
    v0.1.14 on 2026-12-05, pre-1.0) drives the installed `claude` through the Claude Agent SDK
    with the subscription login; desktop, web and phone apps, per-thread worktrees, a diff view,
    push notices on "needs approval". Read from its source, not run: new threads default to
    Full access (`bypassPermissions`), so `ask` rules stop prompting; settings, hooks and skills
    should load by the SDK's default; whether deny rules, PreToolUse hooks and the sandbox hold
    under it is unverified; its SECURITY.md says it is not a sandbox and a paired device is a
    shell as the user; telemetry on by default (`DO_NOT_TRACK=1`). It doesn't see lanes or the
    tmux bar. If picked up: a disposable repo, Supervised mode, LAN, T3 Connect and activity
    publishing off, then probe a deny rule, a PreToolUse hook and the sandbox before any real use.
  - **Guards for general skills that sessions skip, and a kept-open lane idling after its merge:**
    fixed in #181 (2026-11-17; the kept-open pass gets its first live run at the next Keep open merge). Evidence for the guards, capella-studio session af16c38c's audit:
    `long-runs` triggered in 12 sessions and loaded in 5, `coding-practices` 9 and 2, while
    step-bound `release` loaded 8 of 9 (regex triggers, a rough count).
  - **Shipped in #199 (2026-12-02), checked 2026-12-03 ~05:15Z:** the lead reran
    `~/scratch/compact-check/compacts.py` (333 rows, 187 sessions): 19 idle compacts on
    2026-12-01 and 9 on 2026-12-02 up to 04:18Z, none since the install (2026-12-02 ~07:00Z),
    and the two window compacts that day hit 566k and 570k. This rides in the next lane PR via
    the lead's notes.
    **Auto-compact analysis: lane compact-check, opened 2026-12-01** when gh-asks parked (draft
    #197, waiting its merge turn after macos-port). **Answered the same day:** 297 of 322 auto
    compacts since 2026-10-14 were Claude Code's idle compaction (about 55 idle minutes, 2.1.299
    and later), not the window; window compacts all still hit 567-576k, so the tiers hold.
    Hayden's pick: `"idleCompaction": false` in settings.json, plus a context-watch.err line when
    a checkout under a lanes root falls back to autopass off (20 silent lane segments seen). This
    also closes the 2026-11-05 item "check idle compaction against lanes and autopass". The lane
    waits a heavy-run slot (third, after plan-wait and wait-glyph). Since autopass shipped (2026-10-14) this PC's transcripts hold 306
    auto-compactions in 166 sessions (102 since 2026-11-15) and 519 manual ones. 242 of the auto
    ones are Opus 5.5 below 400k (`preTokens` p10/p50/p90 217k/288k/472k), though
    `autoCompactWindow` is 600000 everywhere checked (user, project, lane, env; no override) and
    the 2026-10-12 calibration put the real trigger near 567k. Questions: does `preTokens` count
    the same as context_watch's count, or does Claude Code compact some sessions early; how many
    of the 306 had an autopass soft or hard notice first; then fix the tiers or the threshold.
    Hayden keeps auto-compact on at 600k as the net behind autopass (2026-12-01: he declined
    Claude Code's new 400k default; on the Mac too, 2026-12-02, per a Mac session).
  - **Two failures every trial now shows (seen 2026-12-04, next-adopt's trial on 7b39014):**
    (1) `tests/delegation` fails on main's baseline too: claude 2.1.337 added the subcommand
    `accept-program [path]` ("Let Claude Code run a moved or newly installed program, such as
    git or bwrap"), unclassified in `CLAUDE_COMMANDS` (`tests/delegation/command_inventory.py`).
    It changes which program binaries Claude Code trusts. **Hayden picked deny (2026-12-04):**
    a `Bash(claude accept-program*)` deny rule and `"accept-program": "deny"` in the table, so
    no session runs it, the list form included; Hayden runs it from a plain terminal. It rides
    in the next PC lane PR to merge (bash-overwrite #206, which already changes settings.json
    and tests/delegation/test_settings.py): tell it when it unparks for its turn. Interim: Hayden
    added the same deny to the PC's `~/.claude/settings.machine.json` (2026-12-04, live after
    setup); he drops it there once #206 is installed. (2) The tab bar timing flake: fixed by #236.
  - **A dotclaude lane's install hold reaches every repo's sessions** (another repo's lead,
    2026-12-07 ~23:25Z): while a lane holds the install (from its `lane lock install -- ./setup.sh`
    before ready until the lead's reinstall from main after the merge), `~/.local/bin/lane` and the
    hooks resolve into that lane's worktree for every session on the machine, and the excluded
    guard refuses a bare `lane` call that resolves into a lane-writable tree, so other repos' leads
    and lanes lose `lane addr` and the rest for that window. By design so far (install and smoke
    from the branch before ready), but the cross-repo cost wasn't written down. Options, not picked:
    keep the window short (install just before ready, reinstall at once after the merge), or have
    the excluded guard accept a lane worktree that holds the install.
  - **A hung lock holder keeps the machine locks** (2026-12-07, two repos' leads): another repo's
    lane gate held machine `suite` and `quiet` from 20:06 to ~21:45Z at load 0.7, its browser step
    hung on a dead page; three of another repo's suite waits and one dotclaude trial (`--wait
    3600`) timed out behind it, and only that repo's lead could end it. `lane lock` has no idle or
    stall detection. Options to weigh, not picked: a per-lock max hold with a loud notice to the
    holder's lead, a CPU/log-progress stall notice on `lane ls`, or a hold timeout the holder sets
    up front. Not picked by Hayden.
    Second data point (another repo's lead, same evening): two back-to-back dotclaude trials of
    handoff-gate held `suite` 21:44Z to past 23:02Z; tests/lanes ran ~18 min at ~1.8% CPU, and three
    of that repo's suite waits timed out. Low CPU is by design (tests/lanes is mostly real-time
    waits that flake under load, so it needs the machine quiet, not busy), but whether it could
    hold less (split its timing-sensitive tests from the rest, or cap back-to-back trials when
    another repo waits) is part of the same pick.
  - **bwrap can't start inside the Bash sandbox** (2026-12-07; corrected by lane practices,
    2026-12-17): about 5 tests/practices tests skip there. The 129 extra skips first blamed on it came
    from a trial run without its two `--link` node_modules flags; with them 6 tests skip.
  - **`lane done` loops on a quick lane** (seen 2026-12-06, closing bash-overwrite): when the lead
    messages a lane to rewrite its record, the message starts the lane's turn and the lane's
    `lane note` lands within the 3 s slack, so `done` reads the turn as after the write and
    refuses again; three rounds, closed only when the lane slept 6 s before its note. Fix idea:
    don't count a turn started by a peer message whose own reply ends with `merged #N`, or
    order the turn and the write by the transcript instead of wall times.
    Recurs (another repo's lead, 2026-12-07 13:24, three refusals in a row): the same loop, then
    a "busy" refusal once the lane delayed its write. That lead suggests not counting a turn
    started by the closing lead's own message. Workaround until fixed: the lead's message asks the
    lane to run `sleep 6; lane note "closed out"`.
  - **Nothing stops a lane merging the lead branch** (seen 2026-12-06, bash-overwrite at its
    turn, caught unpushed): the lanes skill carries the lead's notes by `git show` of STATUS.md
    alone, because the lead branch's history holds commits that must not reach public main (one
    named a denylisted repo before a later commit reworded it). A lane that runs `git merge
    <lead branch>` instead pulls that history into its PR. Fix idea: the push guard refuses a
    pushed range that contains a lead-branch commit not on origin/main.
  - **tests/mocks storage flake under load** (mocks-sidebar, 2026-12-06): under heavy CPU load,
    cross-tab localStorage in headless Chromium lags, so the reload and two-tab cases fail now
    and then on main too (4 failures in 3 loaded runs, 0 in 9 at normal load; evidence in that
    lane's .lane/artifacts/storage-flake/). A trial on a busy machine can hit it. The repro ran a
    full-CPU stressor outside the machine locks (07:25-07:45Z); both other leads were warned.
  - **`lane trial` can't tell a lane's own new failure from main's** (seen 2026-12-06, handoff-gate's
    trial 2): its baseline is the lane's HEAD plus main, so a failure the lane itself added
    (`test_clock_use` on its new test) reads "also fails on the baseline, so none is the
    merge's", the same words as the accept-program gap that fails on main too. The lane caught
    it by reading; a careless one would quote it as harmless. Fix idea: for each baseline
    failure, say whether it also fails on origin/main alone (one more run of only the failing
    ids). Same trial: `test_chrome_bg.Live.test_holder_ends_after_three_failed_page_reads` errored
    once on the baseline (FileNotFoundError, a record read racing its delete); a flake to watch.
  - **A sandboxed git rebase, merge or switch over protected paths** (reported 2026-12-05 from
    the Mac by another repo's lane, session dad93d91; not checked here): when the target
    changes `.claude/skills`, `.claude/hooks` or `.claude/settings.json`, a sandboxed rebase
    fails with "could not detach HEAD" after writing the target's other files over the lane's
    commits (79 modified, 3 deleted, 11 new; recovery took two of Hayden's OKs), and a switch
    succeeds leaving the protected files stale. Fix: a PreToolUse check that refuses such a
    sandboxed git call before it starts, naming the files. Lane `git-protected` opened
    2026-12-05 once mocks-sidebar parked (draft #209); order after handoff-gate.
    The lead grew its scope (2026-12-05): private finding XG1 (sandbox-audit FINDINGS), one
    shared list of git's main-level options in hooks/bash_words.py for every guard; and the
    hook shims' event read (`$(</dev/stdin)` fails on a socket stdin and denies, fail-closed,
    masked by settings' `printf | timeout` pipe) in excluded-guard.sh and gh-publish-check.sh.
    Parked 2026-12-05 with draft #210 at cc61d24 (trial accepted: setup 2913 OK, only the
    accept-program baseline failure; conflicts with gh-merge-ask on README and handoff-gate on
    settings.json and test_settings.py, both earlier in order, resolved keeping both sides at
    its turn).
  - **`lane next adopt` switches the lane inside the sandbox** (reported 2026-12-04 ~06:41Z by
    another repo's lane relguard, session a018b668; not reproduced here). `next` runs sandboxed by
    design, so adopt's switch to the .lane-next branch could not rewrite the files the sandbox
    keeps read-only (`.claude/skills`, and that repo's `denyWrite` guard scripts): git switched
    anyway and left 7 files at the old branch's blobs, then adopt's merge of the base stopped on
    "fatal: read-tree failed", after .lane-next was already removed. The same stale-switch trap
    is long known for a plain sandboxed `git switch` in lanes. Fix directions: before touching
    anything, refuse inside the sandbox when the switch or the base merge changes a path the
    sandbox won't write (or run adopt sandbox-off, which needs the S3 review of what it reads);
    and verify the tree matches HEAD before the merge. The reporter also asks for a rebase in
    place of the merge in repos whose CLAUDE.md wants linear history. Not picked yet.
  - **`lane sync-main` refuses on paths `git status` doesn't report** (capella-studio session
    af16c38c, 2026-11-08; not reproduced here). `lane sync-main 428` listed gitignored paths and
    empty dirs as untracked and stopped, so that lead used `git merge --ff-only origin/main`,
    after proving the merge with `gh pr view`. Not picked yet; lower priority (`skills/lanes/scripts/lane`).
    **Reproduced and cause found 2026-12-01** (another repo's lead, session 665e9db8,
    `lane sync-main 275`): `compare()` (`skills/lanes/scripts/lane`, "def compare(") lists every
    untracked name in any dir that holds a tracked file and applies no ignore rules. The repo's
    first tracked `.claude/settings.json` made Claude Code's own `.claude/settings.local.json` and
    `.claude/.cc-writes` (real files, ignored through `~/.config/git/ignore`) read as checkout
    damage; the merge commit had landed, the chain stopped. A design fork, since this check
    guards installs from the checkout: honour only the user's global ignore, skip a fixed list
    of Claude Code's per-machine files, or refuse only in repos that install from their
    checkout. Same report: while a lane holds the install, `~/.local/bin/lane` resolves into
    that lane and the excluded-command guard refuses `lane` in every other repo until the
    lead's reinstall (expected; one more reason to keep install holds short).
    **Picked 2026-12-01 (Hayden, in another repo's lead's window): C**, the strict check only in
    repos that install from their checkout, exactly as strict there; elsewhere skip it after a
    merge or warn. Rejected: A (an ignored file in a linked skill dir would pass), B (a name list
    goes stale). New path from that repo's #284: an empty, unignored `.claude/worktrees` left by
    Claude Code's agent-worktree cleanup. The lead's condition: decide "installs from its
    checkout" by detection, not by repo name, and fail strict when unsure. Today only dotclaude
    among lane repos does, but two non-lane repos link skills into `~/.claude/skills` from their
    checkouts and could adopt lanes.
  - **`lane lock --wait` is not first come, first served** (capella-studio session af16c38c,
    2026-11-09; confirmed in the code): `take_lock` polls `flock(LOCK_NB)` every 50 ms, and a new
    `lane lock` tries at once, so a fresh caller can beat a waiter that queued an hour earlier. Seen:
    a `--wait 5400` waiter from 23:46 UTC lost the `quiet` lock three times to commands started
    later (one in the second the previous holder released). A long wait can starve to its
    timeout. Fix shape: a ticket queue (a waiter writes a ticket, and only the oldest live ticket
    may take the lock; a fresh caller queues behind it). Not picked yet; a lane after Nov 16.
  - **A research gate before architectural decisions** (Hayden, 2026-11-13, via a lane in
    another repo: "perhaps include as a skill (w/ hook?) in practices skill suite"). That lane
    answered a security question from its own docs and researched only when asked. Its model
    run (two parallel Explore agents, about 2.7 min and 50k/86k tokens each, then six checks of
    its own against code and primary sources) sets the bar: at least two researchers on separate
    questions, briefed with facts not conclusions; primary sources with URL, date and the latest
    version; every decision-changing claim checked; a gap table; a saved file marking what was
    checked versus only reported. Scope: anything with a decision record, or a new dependency,
    service, endpoint or table across a trust boundary, or a sign-in, permission or data-model
    change; everything else writes "not needed: <why>". Lead's shape (sent to that lane):
    - The bar and a two-researcher brief template go into `skills/research-discipline`.
    - A PreToolUse(ExitPlanMode) check in `practices_check.py` refuses a plan with no
      `## Research` section: an artifact path that exists, or `none needed: <why>`. The check
      is hard, not deny-once, since one line satisfies it. A `none needed` plan that names a
      scope trigger is denied once to confirm the skip. **Decided (Hayden, 2026-11-13, "Every plan, one line"):**
      every plan carries a Research section, a research file or `none needed: <why>`, and a
      skip naming a trigger is refused once. Hayden picked the plan check (A) and the bar and
      template (C); the other repo's decision-record check (B) was not picked. Worked example
      for the skill: the security research run copied to the private
      `~/scratch/product-research/mcp-security-2026-11-13/`. Write a generic example from it,
      never naming its source.
    - No hook runs before ExitPlanMode today. Unmeasured: whether a deny lands before Hayden's
      plan dialog, as it does for AskUserQuestion. Test that first.
    - The other repo's own decision-record check is theirs to file.
    - From a second lane's research practice (Hayden asked; the lead checked each line against
      that lane's files on 2026-11-13). It cites no outside source on research methods. The
      bar should add:
      - a reviewer pass over the synthesis, not only the sources: its researchers' quotes all
        spot-checked verbatim, yet a review of the lead-written fold found 10 findings, 3
        medium (claims stretched past their source, dropped inference markers, stale cites,
        arithmetic);
      - every failed fetch logged with its reason (bot walls returned HTTP 403);
      - the page's own date checked, not only the read date (a URL served 2020 text);
      - a source log with stable ids (852 entries from 388 sources, merged from nine shards,
        with id renames at merge);
      - for a bot-walled source, an openly served official copy or Hayden pasting the text:
        since 2026-11-04 auto mode denies headless Chrome as a way past a wall.
      Also confirmed (that lane's corrected path): a browser user agent got a sign-in redirect
      or an empty JavaScript shell from some vendor docs, and a refetch without it got the
      text. So the bar includes trying a plain fetch before calling a page unreachable.
    Lands in its own practices PR on a later turn, not this one (Hayden, 2026-11-16, in that
    lane's dialog); the lane has it.
  - **`lane trial` can't run sandboxed any more** (fixed in #190, 2026-11-17; lane exam-prep, 2026-11-13, session
    f55ae58c): its scratch `git worktree add` fails with "could not create directory of
    '.git/worktrees/tree12': Read-only file system". Claude Code's sandbox now write-allows only
    the session's own entry under `.git/worktrees`, and the skill says a trial runs only
    sandboxed, so no lane can run one. Last trial that worked: demo-av at fafbe34 (2026-11-10).
    Hits every repo with lanes: capella-studio's lane roles met it too (that repo's lead, session
    68d09c2f, 2026-11-14), and skipped its trial with CI as the gate.
    Fix to design: a scratch tree that isn't a worktree of the shared git dir (a `--shared` clone
    under `.lane-trial/`, say), or a narrow sandbox-off step for the add alone. Lanes skill and
    docs/lanes.md say how a lane asks for ready meanwhile.
  - **handoff-check can't excuse a leftover dir by name** (lane practices, session 5dc17b9b,
    2026-11-16; the lead read the code): `leftovers()` runs `git status --untracked-files=all`,
    which lists each file, and `named()` matches only a whole path, so naming an untracked dir in
    the status doc never clears its files, contrary to `named()`'s own docstring. Fix: treat a file
    under a named dir as named, with a test. Not picked yet; a small lane.
  - **setup.sh printed eight `SessionEnd hook [bash "$HOME/.claude/hooks/lane-identity.sh"]
    failed: Hook cancelled` lines** (lane practices' install of #187, 2026-11-16) and exited 0.
    setup.sh itself starts no `claude`, so something it runs does. Not reproduced: the lead's
    reinstall after #187 (full output kept) printed none. **Reproduced 2026-12-02** (lane
    practices' install from its branch, its `.lane/artifacts/batch-install.log` lines 129-146):
    one line after each of setup's 8 `claude plugin install` calls, so each plugin CLI run fires
    the user SessionEnd hooks as it exits and cancels lane-identity.sh. Why the lead's
    reinstalls from main show none is unverified (lane practices' guess: from a lane checkout the
    hook has work to do and loses the exit race). Harmless so far (setup exits 0). Fix shape:
    run those plugin calls with the hooks off for that process, or make the hook exit at once
    for a `claude plugin` parent. Not picked yet.
  - **The claude flag inventory test fails on main** (lane verify-app, 2026-11-16; the lead
    confirmed the subcommand in `claude plugin --help`): Claude Code 2.1.325 added
    `claude plugin restore-set-aside`, which gives a plugin back options and secrets set aside
    by a marketplace change, and `tests/delegation/test_settings.py`'s inventory test doesn't
    classify it. Fixed in #191 (2026-11-19): the subcommand asks in the main thread.
  - **A lane can install out of merge-order turn** (lane inventory, 2026-11-19): `lane lock
    install` and setup.sh check only that no other lane holds the install, and the merge order
    lives in STATUS prose, so lane inventory installed ahead of stop-check without telling the
    lead, and stop-check's install was refused. Fix to design: a machine-readable merge order
    (a `lane` command the lead sets) that the install lock checks. Not picked yet.
  - **A macOS port of setup** (Hayden, 2026-11-19: "Remote now, port later"; a new MacBook
    reaches the PC over ssh meanwhile): setup has never run on macOS. Known gaps from the code:
    lanes, /pass, the delete guard, the session registry and the tmux scripts read /proc; the
    excluded-command hook in settings.json calls GNU `timeout`, and its fallback blocks git push,
    gh and lane when that fails; hooks need python 3.11 or 3.12 (macOS ships 3.9); notifications
    are Windows-only. The macOS sandbox also denies writes to `.vscode` at any depth, so an
    npm install from Claude fails there (found on another Mac, 2026-11-13). Also the CLAUDE_CONFIG_DIR item below.
    Picked 2026-11-29 (Hayden): the Mac becomes a second workstation (lanes and deploys too, over
    the lead's objection that it adds clutter and secrets to a travelling device), so the full
    port, as lane macos-port in two PRs opened now: PR 1 makes setup.sh and the hooks run on macOS
    (the `timeout` fallback, a Python 3.11+ check, notifications) and leaves the lane tool alone,
    so it overlaps lock-guard only on README.md; PR 2 ports the /proc readers (lanes, /pass, the
    delete guard, the session registry, the tmux scripts) after lock-guard merges. Smoke test:
    Hayden runs `./setup.sh` on the Mac from the lane's branch. Code syncs between the PC and the
    Mac by git only; per-machine files (the overlay, `.env.local`, hq's gitignored files, Claude
    memory) never sync.
    Next after PR 2 (Hayden, 2026-12-01): move other repos' leads and lanes to the Mac (48 GB), to
    take load off this PC's locks, RAM and CPU. The lead proposed one machine per repo's lanes;
    Hayden's pick instead (2026-12-01, relayed by the Mac session): "mac should run lanes, some way
    for both sides to communicate, sometimes only one side will be on". So both machines run lanes,
    dotclaude's included. Hayden's decisions (2026-12-01, relayed by the Mac session; goal: more
    compute and RAM, less lock contention, not both machines always on, a lane's work sometimes
    moves between them):
    1. No lane record leaves its machine (the repo is public; `.lane/` is ignored). Lanes were to be
       named `mac-*` / `pc-*` (replaced 2026-12-05: branches `lane/<id>`, ids free, and per-device
       ledgers in a private repo via `lane sync`) and push their branch at start and at checkpoints. `lane ls` and overlap
       read the other machine's pushed lane branches and PRs; `lane trial` can opt in to merge them.
    2. The PC leads when both are on, by choice, not detection: a pushed "lead machine" line in the
       lead branch's STATUS (default pc); `lane lead` pulls the lead branch, takes the role, pushes.
    3. Standing OK to push the lead branch only, guarded: refused if its commits touch anything but
       STATUS.md and the lead's docs.
    4. Standing OK to push a lane's own branch only, guarded (never main or another branch); keyed
       on `mac-*`/`pc-*` names at first, on branch `lane/<its id>` since Hayden's 2026-12-05 re-approval
       (two-machine 70213f1). 3 and 4 need CLAUDE.md's push rule amended and the guards built; until they merge,
       pushes still ask. Other repos (Hayden, 2026-12-01, in the lead's dialog): the mechanism is
       `lane`'s, so every repo gets it; 3 and 4 are a per-repo opt-in, and dotclaude and two other
       repos' lanes opt in. In a public repo (Hayden's pick B, 2026-12-02, relayed by the Mac
       session, then confirmed with one change in the lead's dialog): lane branches push to the
       public origin under that OK, and the lane-branch push guard runs the private denylists
       over the pushed range's diff and commit messages, refusing on a hit. The change: a lane
       opened to fix a private sandbox or design-audit finding still asks before each push (a
       word list can't catch an unfixed gap in new words), flagged at creation by the lead's
       `lane new` only. Weighed and not picked: A, a private second repo for lane pushes; C, no
       unasked pushes. Private repos need no scan. Goes into the build lane's brief when it opens.
    Pilot first (Hayden, 2026-12-02): one light-only `mac-` lane of another repo on the Mac,
    run by that repo's lead and tracked by hand, after #200 installs there; its first item makes
    that repo's bundle-compare script portable to macOS.
    5. Timed runs go to the idle machine (Hayden, 2026-12-01), so the busy one never waits on an
       exclusive `quiet`; a later step of the same build. Needs: an idle test (plugged in, no
       lanes or user load there), one baseline machine type per timed suite (macOS and WSL timings
       and screenshots differ), and results copied back over ssh or pushed, not only messaged.
    Proposed, not decided: `lane move <id> <machine>` (commit, push, copy the record over ssh, adopt
    on the target, park or close the source). Per-machine lock pools stay; merges stay serialized
    by the lead's merge order. Build: one lane, opened once macos-port PR 2 merges and installs on
    the Mac (a slot frees then), after gh-asks (its push guard is the same hook) and plan-wait
    (both change `lane`). Per
    repo, a cutover: its lanes merged or pushed, its lead branch pushed, its memory copied once to
    the Mac's project dir, its toolchain installed (node and npm are not on the Mac yet). Then the
    cross-repo slot brokering through this lead ends for that repo. Open: the Mac's dotclaude
    install isn't in the post-merge chain (each merge needs a pull and `./setup.sh` there), and
    KC1 (private findings) means a sandboxed command there reaches Keychain items. Hayden's pick
    (2026-12-01): probe which CLI tokens sandboxed Bash reaches on the Mac, then decide, before any
    repo moves (probe list private, beside the findings). Probe done 2026-12-01 by a Mac session;
    results, fixes and the one item still open are in the private findings under KC1.
  - **tests/setup on the Mac: 569 failures, 141 errors of 2617** (a Mac session, 2026-12-02, at
    25e3000, sandboxed, python 3.15; split saved on the Mac at
    `~/scratch/mac-tests-2026-12-02/README.md`). Nearly all are on main already (same counts at
    3bb8fe0): excluded_guard tamper denies on `/private/tmp` test git dirs (~320), no bash 5 in
    test envs (~122, with claude_restore's new refusal), install_state `preexec_fn` (57),
    chrome-bg `sigtimedwait` (41, WSL-only), paste-inbox under the system python 3.9 (~25).
    #200's own: `macos_path` 2 of 7 (an expected PATH missing the Mac's entries; a stripped PATH
    loses mkdir). Per module (failures plus errors, same at 3bb8fe0 unless noted):
    excluded_guard 320, paste_inbox 90, chrome_bg 71, claude_restore 60 (53 before #200),
    install_state 57, session_registry 53, tmux_hooks 28, npx_shim 10, install_helpers 8 (10
    before), practices_check 5, setup_link 2, macos_path 2 (new), claude_mute 1 (2 before),
    pass_last, copy_mode and cache_unlink 1 each. test_procmac needs a 127.0.0.1 bind the Mac's sandbox refuses (35 OK
    sandbox-off). Not run there yet: tests/lanes, tests/delegation, tests/pass. This is the "eight
    test dirs never run on the Mac" request. **Picked 2026-12-02 (Hayden, in the Mac window,
    then the route in the lead's dialog):** lane `mac-tests` opens now on the Mac as the one
    exception to "no dotclaude lanes on the Mac before the two-machine build", tracked by hand
    like vulcan's Mac pilot; the Mac session opens it from the lead's brief. Goal: a usable Mac
    gate before the two-machine lanes land. Merge order: after compact-check. At its merge turn
    a PC lane takes its pushed branch (`--reuse-branch`) for the Linux trial and the merge.
    Made 2026-12-02 on the Mac from origin/main 07087b4 (Mac init: root ~/dotclaude-lanes,
    cap 1, locks install,suite, map `suite=quiet:shared` onto the Mac's quiet,light machine
    locks); opened by Hayden there. Its stray detached worktree `~/dotclaude-macos-port`
    (ece6541, in main) was removed by Hayden 2026-12-02. Scope grown by the lead (2026-12-02):
    mac-tests also fixes two private findings its runs surfaced, MT1 and MT2 (sandbox-audit
    FINDINGS), in the gh and excluded-command hook shims; its PR text stays neutral, and
    PinnedToGh stays strict. The Mac carries an interim deny in its machine overlay (Hayden,
    2026-12-02): drop it once mac-tests' fix is installed there.
    Also from that session, for the two-machine build lane: (a) from the Mac, SendMessage to
    the PC's Remote Control sessions fails "not reachable" under refs and labels alike; only a
    reply to the PC lead's `bridge:` address gets through, and `lane addr --repo ~/dotclaude
    lead` there returns the Mac's own local session, so cross-machine lead messaging needs its
    own route. (b) The Mac's sandbox refuses local port binds, so test_procmac (and likely
    tests/lanes) need the sandbox off or `sandbox.network.allowLocalBinding: true` (Hayden's
    call, unweighed) before Mac lanes run suites.
  - **`Bash(gh api *merge*)` asks on read-only GraphQL** (Hayden, 2026-12-02, in another repo's
    lead): a chain `gh pr view ...; gh api graphql -f query='{repository{mergeQueue(...)...}}';
    gh run list ...` asked, since the query text holds `merge`. The rule is meant for REST merge
    endpoints (`repos/<o>/<r>/pulls/<n>/merge`, `repos/<o>/<r>/merges`); a GraphQL merge needs the
    `mutation` keyword, which `gh api graphql *mutation*` already asks on. Fix to design: narrow
    it to the REST paths, checking quote-split spellings ([[permission-glob-spelling-traps]])
    and that every REST merge spelling still asks, since this ask guards the route to main.
    Recurs: another repo's lead watching its merge queue hit it three times in four minutes
    (16:23-16:27Z). **Picked (Hayden, 2026-12-02): move it into the gh hook.** A PC lane opens
    after mac-tests merges (it changes `hooks/gh_publish_check.py` too): the gh publish check
    asks on REST merge endpoints (`.../pulls/<n>/merge`, `.../merges`) in every spelling,
    GraphQL keeps asking only on mutations, and the `Bash(gh api *merge*)` rule drops. Merge
    order: right after mac-tests. Meanwhile `gh pr view --json mergeable,mergeStateStatus`
    reads merge state without asking; a merge-queue read still asks.
  - **A tab stays green while an approved command runs** (Hayden, 2026-12-02, another repo's tab;
    the lead read ring.log and the transcript): a Bash loop of about 100 `gh api` calls started
    16:13:38Z, its permission dialog fired (`permission rang` 16:13:44Z), it was approved, and
    the command ran until 16:16:10Z with the tab green the whole time. Cause, by design in
    `hooks/tmux-state.sh`'s header: approving a dialog fires no hook (PreToolUse already ran),
    so the main token clears only at the tool's PostToolUse, after the command finishes. Fix
    to design: a backstop that drops the main wait token once the pane no longer shows a
    permission dialog (`tmux/tmux-claude-status` already polls), or a Claude Code event on
    approval if one exists. Not picked yet.
  - **`lane trial` without `--trial-link node_modules` turns baselines red** (another repo's
    lead, session aeabffe2, 2026-12-02): checks that read node_modules files by relative path
    get ENOENT in the scratch tree (imports pass, resolving up to the lane's), so 5 baseline
    checks read red and could hide a real red. That repo's config had no `trial-link`; the lead
    pointed it at `lane init --trial-link node_modules`. Asked for: link node_modules by default
    when the lane has one, or warn or refuse when the scratch tree lacks a dir the lane has. Not
    picked yet (`skills/lanes/scripts/lane`, two-machine's file).
  - **ask-check held one AskUserQuestion twice on the Mac** (a Mac session, 2026-12-01): its first
    refusal says the check won't stop that ask again before the user's next answer, yet the resend
    was held again. Not seen on this PC; check where and how the once-marker is kept on macOS.
  - **`lane trial` can't name a failing `node --test` test on node 26** (lane macos-port, seen on
    the Mac with node v26.13.1, 2026-12-01; this PC's v22 prints TAP): trial reads failing ids
    only from TAP (`TAP_FAIL` in `skills/lanes/scripts/lane`), and node 26 prints its spec
    reporter into a pipe. It fails closed: "no test id on either run", compare by hand. Macos-port
    skips the two TAP tests in `tests/lanes/test_cross_lane.py` when a probe finds no TAP (Hayden's
    pick). Fix options: run the trial's commands with `NODE_OPTIONS=--test-reporter=tap` (whether
    node accepts that flag there is unverified), or parse the spec reporter's failure lines too.
    Do it before a repo whose suites use `node --test` moves to the Mac.
  - **The merge step fails where main has a ruleset the merging login bypasses** (another repo's
    lane, 2026-11-19, sent at Hayden's ask): there `gh pr merge <n> --merge --match-head-commit
    <sha>` exits 1 ("the base branch policy prohibits the merge"), and the same command with
    `--admin` merged, using Hayden's bypass of a code-owner approval rule. Fix shape: the merge
    step in `skills/lanes/SKILL.md` adds `--admin` only for such a repo, only once `gh pr checks
    <n> --required` shows every required check green (`--admin` skips any check the login can
    bypass; that it still refuses a red one where it can't is untested), and the merge ask names
    `--admin`. Hayden's rule: never `--admin` past a red check. `Bash(gh pr merge*)` already
    asks. stop-check also changes SKILL.md, so a lane after it. Picked: a small lane after
    stop-check (Hayden, 2026-11-19). The same lane also moves `git push --force-with-lease` (and
    `--force-if-includes`) from deny to ask, so it prompts in auto mode rather than going to
    Hayden's terminal (ask rules hold in auto mode, [[dotclaude-danger-guard-retired]]). Bare
    `--force` and `-f` stay denied, with the deny globs narrowed so `--force*` no longer catches
    the lease form (Hayden, 2026-11-24: "Lease only", folded here). A machine overlay can't do it:
    overlay lists only add. Also folded here (another repo's lead, 2026-11-24; Hayden picked
    "Pointer + relay check" over six generic merge-train steps): the lead section says a repo may
    name a skill of its own for its merge and deploy specifics, read before the merge step (never
    one named `ship`, which would hide Claude Code's built-in /ship that pushes without an ask), and
    that before acting on a lane's "Hayden said X" the lead finds his answer in that lane's
    transcript. Lead-run merges, a GO per run and batch deploys stay in that repo's own skill.
  - **`lane done` closes a lane whose session is still working with Hayden** (fixed: #189, merged 2026-11-17; another repo's
    lead, 2026-11-16, Hayden's screenshot): that lane's record said "Nothing left... the lead runs
    `lane done`", yet its live session kept walking Hayden through a test after that write, and
    the close cut it off. `done` has no busy or waiting gate (`lane park` has one: busy, or a
    permission or question dialog), and an idle session waiting on a chat reply passes even
    park's. Fix to design: `done` shares park's gate, and also refuses a live session whose
    transcript has a turn newer than its record (the `handoff?` idea applied to the session),
    with the refusal telling the lead to message the lane first. The archive kept the record and
    artifacts, so nothing was lost but the worktree. Lane done-gate (opened 2026-11-16 on
    Hayden's "yes lane done fix").
  - **No private place to list an MCP server's read tools** (fixed: #188, merged 2026-11-17;
    Hayden picked a private local list over public policy.toml for five lesson reads
    another repo's lane asked for, then the root-owned /etc path) (capella-studio's lane roles,
    session c35239ad, 2026-11-14): subagent-policy refused a delegated agent's calls to a client
    MCP server's read tools as `mcp-write`, since policy.toml `[mcp] read_tools` doesn't list
    them. That list is the only one, and dotclaude is public, so a client server's names can't
    go in it. Fix to design: a machine-local overlay outside the repo that can only add
    `read_tools` globs (as `settings.machine.json` does for settings), failing closed when
    malformed, and covered by the Edit deny as enforcement config. Name each read tool, never
    the server's wildcard. Meanwhile that lane's main thread makes the calls. Hayden's call;
    after Nov 16.
  - **A CLAUDE.md line on recommended options** (fixed in #190, Hayden's pick
    2026-11-17): a recommended option states its expected outcome and any risk the session
    already wrote down. Evidence (private): `~/scratch/rec-asks/FINDINGS.md`.
  - **`lane park` refuses a lane just reopened in plan mode** (demo-av, 2026-11-17; partly fixed
    in #225): launch_gate now lets a session through whose only input is `lane open`'s default
    prompt, and `handoff-check --gate` accepts a record an earlier lane session wrote (smoke:
    pass-gate's .lane/artifacts/smoke-*.log). Still open, unverified (pass-gate, 2026-12-13): a
    plan-mode session sitting at its plan-approval dialog may read `waiting` in its session file,
    and status_gate refuses that, so such a lane parks only once its first turn ends idle. Check
    on a live lane at its dialog (`lane ls` STATE) before closing this line.
  - **Hover gates that drop hover on a degraded browser** (practices, 2026-12-13; checked by the
    lead): skills/frontend-motion (SKILL.md:129,164, references/recipes.md:454,708,788) and
    skills/exam-prep/templates/CHASSIS.md:169 gate hover on `(hover: hover) and (pointer: fine)`,
    which turns hover off in Brave-on-Windows' GPU-lost state (hover none with a mouse).
    frontend-ui-discipline moves to `not all and (pointer: coarse)` in practices' PR, with
    headless evidence (practices lane, .lane/artifacts/hover-gate/RESULT.md). Not picked yet for
    frontend-motion. exam-prep's part is fixed by #234; built hubs keep their own copies.
  - **exam-prep: publish hubs on Hayden's domain, not Claude artifacts** (Hayden, 2026-12-14; future,
    not scheduled). Today 06-site Step 6 publishes `_build/notes.html` (and sheets, practice pages)
    as private artifacts. Lead's sketch: a separate static-assets Worker on a subdomain (e.g.
    notes.hayden1126.dev), not a route in mysite (hayden1126-dev: own build, tests, deploy, git
    history); Cloudflare Access on the whole subdomain to keep the artifacts' private-by-default
    (FB-110/118); a `deploy_hub` script replaces the Artifact publish and writes the URL to STATUS
    (FB-126's link rewrite mostly goes, URLs stop changing); K33 (offline MathJax and fonts) first;
    then migrate past hubs from each STATUS's artifact URLs, deleting artifacts only on Hayden's
    word. Open for Hayden: subdomain vs path, who gets access, migrate old hubs or new only.
  - **`lane addr lead` across devices names a Remote Control row that may not exist (seen
    2026-12-15, mac-tests and two-machine):** it says to send to the live row starting
    `"<key> · "`, but a session can be listed on the other machine under an auto name
    (`Chat on <host>`), both ways, so the advice finds nobody. The known 2026-12-11 limit, now
    on the lead's own row. Not from #228 (those lines are unchanged since 823df53). Cause of the
    stale names unknown; smallest fix is a fallback line in `lane addr` (no such row: look for an
    auto name and ask that session which checkout it's in). Needs its own review and trial.
  - **Left open by two-machine (closed 2026-12-15):** its brief's item 5 (timed runs sent to the
    idle machine: design only, not started), and whether a user's `/rename` should survive
    hooks/session-title.sh (Hayden's fork).
  - **Software speed: measured, nothing ships (lane practices, 2026-12-16).** No speed skill or rule:
    stating a project's real sizes in its CLAUDE.md is what made the code fast
    ([[state-sizes-in-claude-md]]). The eval cases stay on origin's feat/practices-speed (8246ce2),
    with no PR, on Hayden's pick; its README row never reaches main.
  - **Reposition the project, and a shared checklist/board** (Hayden's idea for later, 2026-12-17; nothing
    picked): the README opens with "My Claude Code setup", which undersells the lanes, locks and policy
    hooks. Candidate: "a multi-agent orchestration layer for Claude Code"; "agent workspace" fits only
    once there is something visual, such as the board. The board has no spec yet: ask Hayden what it
    should do. Keep the repo name until then, since a rename breaks installed paths and links. Notes:
    [[dotclaude-positioning]].
    - **Where it shows (Hayden, 2026-12-17; a note, plan it later):** the first plan was Claude Code's
      built-in side window. `/btw` chats now use that window too (his report, not checked), and he likes
      that interface. Open: how the checklist and `/btw` share it, or where else the checklist goes.
  - **exam-prep round 5 retro, two hub-exams** (Hayden, 2026-12-17): the databases final (done
    2026-12-17) and the security final (Mon 2026-12-21). The retro waits for the second, since
    `12-retro` runs only once every exam of the round is over. Then a new lane, `exam-prep-retro-5`,
    with K04 and K05 on trial from round 4. The databases hub left notes in
    `~/scratch/exam-prep/rounds/5/notes-for-retro.md` (private): how they study, which is the theme they
    wants explored.
  - **`lane new --private-fix` on a private repo** (Hayden's yes, 2026-12-18; nothing built): warn or
    refuse when the repo's GitHub visibility is private, where the flag guards nothing a push publishes.
    Seen in vulcan: lane hardening's flag made every branch push ask; Hayden removed it by hand
    (2026-12-18 00:23 ET) after its lead found no public angle. One gh call at `lane new`; when the
    call fails, keep the flag.
  - **Click a file path in a tmux pane to show it in File Explorer (Windows) or Finder (Mac)** (Hayden,
    2026-12-17; nothing built or researched): the follow-up to web links, which #236 fixed
    ([[tmux-osc8-hyperlinks-wt]]). Lean: show the file selected in its folder rather than open it, since
    opening can run a script or program. Check first: whether Claude Code prints paths as links at all
    and in what form, what Windows Terminal does with a `file://` link to a WSL path, and the Mac over
    ssh, where the file is on the PC and Finder can't see it.
  - **Ask Hayden less, decide by his priorities** (Hayden, 2026-12-17: for many questions he doesn't know
    enough to judge, answers by instinct or priorities, and has often said to use the pillars). Where one
    option was recommended he took it about 4 times in 5 (counts are private). CLAUDE.md's
    "present the options clearly and ask before implementing" is the likely cause (unmeasured). Proposed rule, for
    his yes on the wording: when his order ([[hayden-design-priorities]]) and the evidence settle a
    reversible choice, decide, and list it in the report with the pillar that decided and how to undo
    it. Ask only on product direction or taste, money past an agreed limit, anything public,
    destructive or looser on security, or a real tie; ask in terms of what he'd see, not mechanisms.
    Push and merge approvals stay. **Homes (the lead's pick):** the order and the rule go in CLAUDE.md
    only, replacing that line, with no new skill, since a skill that loads by its description rarely
    loads. Skills point to it or say how they differ: hackathon (bars 1 and 4 drop to "survives the
    demo", secrets and the sandbox don't), the delegation brief, lanes ("Who asks Hayden what"),
    coding-practices ("clean, not just simple" means no quick hacks), and hooks/ask_check.py. The away skill needs the same rule, so this goes first.
    - **Look first (Hayden's worry: Claude decides without knowing a tool exists):** before deciding,
      check the repo, the installed skills and tools (manual ones too) and current docs, and name what
      was checked. A large choice also gets a fresh reviewer asked what option or tool was missed.
    - **Test it before shipping (from the eval video Hayden sent, youtube rjI-Xieb9v8):** "fewer
      questions" is a proxy that rewards deciding silently. Replay his real answered questions from the
      transcripts, split in two, writing the rule on one half only. Goal: questions saved. Pass
      mark (the lead's pick, 2026-12-17; Hayden said "dont know") and how answers count: `PLAN.md`,
      "First targets".
  - **Lane plans that start without Hayden's accept** (**his yes, 2026-12-17**, to the idea; nothing built; he
    wants plan mode for thinking and questions, with fewer stops). The boundary (the lead's answer to
    his question): not the plan's topic, but what can take effect before the next prompt he must click.
    - **A step with its own prompt doesn't hold a plan up:** a merge, a push to main. Neither does a risky
      file edit (permissions, hooks, security, a migration), since it takes effect only after the merge:
      the push ask names it first, from the real diff.
    - **These still stop the plan:** spend past the limit, a step that takes effect with no prompt, and
      any plan outside a lane. An open product choice is a question, asked before planning.
    - **First, a prompt on every direct deploy and database write** (list: the private research file). In
      place of the stop: two lines on what he wants, a plan reviewer, a note of picks and their undo.
    - **Then** test whether a PreToolUse hook's `allow` with `updatedInput` accepts ExitPlanMode and which
      mode follows, and mark such a start apart from his approval in all that read one: handoff's marker
      and "plan checkpoint", an unattended /pass, plan_check's second try, ask_check's window,
      `lanelib.turn_kind`, stop_check, the lanes skill. Build it with the rule above.
  - **The setup improver and, separately, the repo improver** (Hayden, 2026-12-17; design approved, nothing
    built): `PLAN.md`, "Next: the setup improver and the repo improver". A weekly script finds problems
    in real sessions, and a change ships only once approved, and proven or marked as a trial. It covers
    the skill evals' gaps (cases we wrote ourselves, none held out). First targets: the replay above and handoff.
  - **An "away" skill (Hayden's idea, 2026-12-17; not started):** he says he'll be away, from 1 hour to
    24 or more (asleep or off the keyboard), and the session does everything it can without him first,
    then comes back with questions, a dashboard or both, sized to how much got done.
    - **First step, his ask:** research existing plugins and skills for the same purpose, and Claude
      Code's own parts (`/loop`, scheduled tasks, push notifications), before any design.
    - **To settle in the design:** what it asks before he leaves (time away, spend limit, which lanes);
      that pushes, merges and spend past a limit still wait for him; work ordered so a blocked item
      never stops the rest; a stop rule for each length of absence; questions batched in one place
      (`lane asks` already collects the lanes'); when a few lines are enough and when a page is.
    - **Why it's needed, seen 2026-12-16:** lane mac-tests' rebase ask was held by a hook before its
      dialog showed, the turn ended, and the lane sat idle about 8 hours. An away run must notice an
      ask that never reached him, and a permission prompt that stops a lane.
    - **Softer mode (Hayden, same day):** for about 2 hours, or one PR's worth of work, it asks nothing
      on the way out. It takes the approved work, picks at a fork by his order of priorities
      ([[hayden-design-priorities]]) and logs the pick.
    - **Both modes must know what stops a session (Hayden):** a permission prompt, plan mode's approval,
      a question dialog, a fresh lane or /pass session opening in plan mode, a new folder's trust
      dialog, or a hook that denies an ask and ends the turn. Before such a step, finish everything that
      doesn't need him, then leave that step for last. Build the list from settings.json's ask rules
      and the hooks, not from memory, and test that it stays current. Open question for the design:
      whether a script can say "this command would prompt" before it runs.
    - **Reuse:** exam-prep's "plan, then run unattended" and hackathon's "before an unattended block".
  - **Automate the timed Chrome runs Hayden does by hand (Hayden, 2026-12-15 and again 2026-12-17, in
    Sapphire lane lowend's window: "can it not be automated by you?", "when are we automating
    this").** Unowned, nothing built. It was step 3 of practices' speed plan, tied to a review skill
    that didn't ship, so it fell out when that item closed on 2026-12-16. It stands on its own:
    `bin/chrome-bg` already runs a real Windows Chrome on a throwaway profile. Missing: a shared
    script that throttles the CPU, runs one action, records a trace and prints long tasks and frame
    gaps in paired A/B rounds; a test account to sign in with (never his own profile); and a check
    that it gives his hand-run numbers. References: Sapphire lane lowend's
    `.lane/artifacts/sitting/` (six traces at 6x, two builds, 2026-12-17; in Sapphire's closed-lane
    archive once that lane closes). Design notes (private):
    ~/scratch/research/practices-performance-2026-12-15.md. A lane after
    limit-widget merges (Hayden, 2026-12-17). Vet its numbers with pstack's `benchmark-checklist`.
  - **Practices leftovers** (lane practices closed 2026-12-17, none started or picked): its archived
    record's `.lane/artifacts/leftovers.md` (`.git/lanes/_closed/practices-2026-12-16/`). Most are
    grader fixes for a test case's next real change. With numbers: REL-31's Bash check (column renames
    and drops) denied 37 commands in 30 days of real repos, 17 of them read-only; Hayden passed on it
    twice (2026-12-16).
  - **MCP reads run only on general-purpose** (lane policy-local's live check through another
    repo's lane, 2026-11-17): Explore and researcher list no MCP tools, so a delegated MCP read
    needs general-purpose, which also has every write tool. The policy hook still holds its MCP
    calls to the read list, but nothing else keeps that agent read-only. #188 documents it as a
    fourth general-purpose use. Fix to design: give researcher (or Explore) the MCP read tools
    the policy lists, so read-only MCP work runs on a read-only role. Not picked yet; a small lane.
  - **CJ1** (medium, 2026-11-13; private: sandbox-audit FINDINGS, row CJ1): a read deny names one
    exact path where copies of that file sit beside it. Fix and probe in the row. Not picked yet;
    `settings.json` and its test, a lane after Nov 16 (lane practices changes both).
  - **Mocks skill upgrades** (2026-11-13, a lane in another repo, session 4b3a30d1, from Hayden's
    asks on a type mock): a magnifier (1x/2x/3x, CSS `zoom`) in the render's corner, off by
    default, named as a third home for a setting besides the top row and QUESTIONS; drag to pan
    the zoomed render; screenshots in a mock go lossless (lossy WebP smeared small UI text);
    an "in place" type comparison that ships rendered pictures, never font files; the test
    harness anchors on `/* ==== MOCK CONFIG`, and layout_check's WARN names per-screen controls;
    a question may declare the screens it shows on, so the shell jumps to one when it changes and
    draws a "Shows on:" row of screen buttons in its box.
    Detail and source paths: `~/scratch/mocks-upgrade/ideas-2026-11-13.md` (private). Lane mocks
    (`feat/mocks-upgrade`, opened 2026-11-13 on Hayden's "start lane now"): built on the structure
    Hayden picked. Merged as #185 on 2026-11-16 (merge df4fb9c), installed from main, lane closed.
  - **A reusable product-research library** (Hayden, 2026-11-13): a lane's research for an app
    plan, reusable for new apps, websites and products. Hayden owns it. Built 2026-11-13 in
    `~/scratch/product-research/` (private): a snapshot of about 30 topic files and a source log
    of 852 entries from 388 sources, with a README that indexes the topics and sets the rules
    (re-verify before deciding, checked versus reported). Left: a pointer skill telling a
    new-product session to read the index first and re-verify what decides something. Any
    skill made from it never names the source client, product or people (Hayden). Not picked
    yet.
  - **A shell redirect overwrites a file with no guard** (seen 2026-11-11, a lane session in
    another repo): the plan said a helper didn't exist (a research subagent's "found no existing
    ... helper", never checked by path), and the session then created that path with
    `cat > <path> <<'EOF'` inside a Bash call, replacing a tracked file other modules import. The
    overwrite guard and Claude Code's read-before-write check cover the Write tool only, and auto
    mode's own instructions push small file changes to heredocs. Caught by `git diff --stat` 30 s
    later; restored from HEAD on Hayden's OK. Fix shape (lead's pick): extend the overwrite guard
    to Bash, a deny-once on a `>` redirect onto an existing file the session never read (not
    `>>`, `/dev/null` or temp dirs), with tests; a Python `open(p, 'w')` stays uncovered.
    Alternatives: zsh `noclobber` in Claude's shell (unverified that the shell snapshot carries
    options; breaks legit overwrites), or a planning rule to check a new file's path is free. Not
    picked yet; a lane after Nov 16, Hayden's call. Picked 2026-11-19 (Hayden): a lane after
    stop-check, the guard as above.
  - **`lane lock` has no queue and no shared mode** (another repo's lead, 2026-11-30, on Hayden's
    "ask dotclaude now"): one exclusive quiet lock serves 13 lanes in two repos there, and every
    run, timed or not, waits on a lead go-ahead (about 15 since 17:00Z that day). #193's tickets
    don't help, since the lead issues each one. Fix to design: a first-come-first-served queue in
    `lane lock` (flock waiters wake in any order), `--shared` for untimed runs, with an exclusive
    taker queued ahead blocking later shared ones so it can't starve, and counted slots (`suite`
    with N) built but off. `lane ls` must show shared holders: its brief LOCK_SH probe reads a
    lock held only shared as free. Lane lock-queue, opened 2026-11-30, after macos-port PR 1.
    Grown the same day (Hayden: "Add to lock-queue"): a machine-wide lock every repo's lanes
    share, since a dotclaude trial's load failed another repo's 80 ms timing test at 81.9 ms;
    repos opt in through the lanes config, `lane trial`'s suite hold takes it too, `lane ls`
    shows holders from every repo. Until it merges, that repo's lead checks dotclaude's locks
    before its timed runs.
  - **Lane sessions run heavy work without the lock their repo requires** (another repo's lead,
    2026-11-23, approved there by Hayden): that repo's rule is that full suites, typecheck, build,
    lint and browser runs go under `lane lock quiet`, and two lanes ran them unlocked beside other
    lanes' gates and a timing run; brief rules didn't stop it. Picked (Hayden, 2026-11-23, over a
    Bash-text hook, since shell-text guards leak: [[guard-shell-split-facts]]): wrappers for
    `node`, `npm`, `npx` and `tsc` first on PATH in lane sessions of repos that opt in, which check
    the real arguments at start and refuse a heavy run unless `LANE_LOCKS_HELD` (set by `lane
    lock`) names its lock, printing the locked form. `systemd-run --user --scope` keeps the
    caller's environment and PATH (the lead measured it, 2026-11-23: a marker variable and a PATH
    entry both reached the scoped command), so the node wrapper catches a scoped run; that gets a
    test. A `systemd-run` wrapper also checks the command after its options, for the service-unit
    form, which starts from the manager's environment (that repo's capped suite is a scoped
    `systemd-run ... node --test`). The heavy patterns, the lock each needs and a
    short-run allowance (a named-file test under `timeout 30`) live in the lanes config, which only
    `lane init` writes. Covers `bash -c`, `env`, `setsid`, scripts and writer subagents; misses
    absolute paths and a hand-set variable (an accident stop,
    not a boundary). To verify first: how the PATH reaches every lane session's Bash calls, not
    only `lane open`'s. A lane right after stop-check, which also changes the lane tool.
    Picked for the same lane (another repo's lead, 2026-11-24, at Hayden's ask there; confirmed
    by Hayden in the lead's window the same day: in this lane): lead-issued one-use lock tickets. `lane go <lane> <lock>
    [--ttl]` from the main checkout writes a ticket; in a repo that turns it on (`lane init
    --lock-tickets ...`), `lane lock <name>` from a lane refuses without an unspent ticket, the
    first acquire spends it, a re-entrant inner hold doesn't, and `lane ls` shows outstanding
    tickets. It fixes a `--wait` waiter grabbing a freed lock ahead of the run the lead queued (the
    "not first come, first served" item above, seen twice on 2026-11-23).
  - **`lane sync-main` refuses on empty untracked dirs** (seen 2026-11-10, #183's chain): it
    listed 18 dirs that hold no file (`.claude/.cc-writes` pairs Claude Code leaves in any dir a
    session ran from, old empty skill subdirs, a `.tmp`), which `git status` never shows. The lead
    removed them with `rmdir` (refuses a non-empty dir) and reran. They come back, so every chain
    can hit it. Fix shape: skip dirs with no file, as git does. Not picked yet; a lane after Nov 16.
  - **excluded-guard rule 1 blocks `ed-pull` in a nested exam-prep hub** (reported 2026-11-09 by a
    session outside dotclaude, d0396fce): the exam-prep convention keeps a hub as its own git repo
    inside the course repo, and the skill runs `ed-pull` from the hub root, so rule 1 refuses it
    ("not the project's" repository) from a session launched in the course repo. A bare `lane addr`
    from that cwd is refused the same way. `ed-pull` runs no git and writes only under
    `./sources/ed` (`python3 -I`), so rule 1 guards nothing for it. Fix shape (lead's pick): a
    carve-out like `lane addr --repo`'s for heads that run no git, with a test that `git` and bare
    `lane` from a nested repo stay refused. Workaround: `! ed-pull ...`, or a session opened in the
    hub. Not picked yet; a lane after Nov 16.
  - **Model and effort routing** (Hayden's interview, 2026-11-08, paused on his word, not ended):
    private VISION.md at `~/scratch/model-router/` with the research, his usage counts and the
    lead's proposals (gates by script with a model only on red, high as the everyday effort,
    effort set per subagent by the workflow). `/interview` resumes it. Possible next work he
    named: a Shodo revamp, launching it on mysite, a mysite revamp.
  - **Tray** (Hayden, 2026-11-08): a Claude Code mod pane beside each session holding what
    waits on Hayden and the info to act on it (copy a file's contents or a note, a check Claude
    runs at its next wake), sorted by step, kept by Claude, surviving `/pass`, so replies stop
    reprinting the "Waiting on you" list. Interview ended 2026-11-08; its VISION.md (v1 and v2
    scope, open problems) is private, in Hayden's scratch (`session-panel`). Next: a lane after
    Nov 16, opening with a spike of the mod pane. Hayden, 2026-11-09: v1 also shows lanes' items
    in the lead's tray (one record per item, under the lane, shown in both views), so v1 runs in
    the lead and its lanes from the start.
  - **demo-video upgrade:** in lane demo-av (2026-11-07).
  - **Secret-name follow-ups from lane env-names** (low, 2026-11-07): five notes on names the
    secret checks and ignore rules miss or wrongly flag, outside that lane's brief. Not picked
    yet. Evidence: lane env-names's closed record, Not mine
    (`.git/lanes/_closed/env-names-2026-11-06/`).
  - **Fix lanes from lane design-audit** (Hayden's picks, 2026-11-01). Private: sandbox-audit
    FINDINGS, "Design-decision audit, 2026-11", one row per id with the detail. Most severe first:
    1. DA15 with DA16 (high): done in #161 (lane ports, 2026-11-04), with LR1 to LR7. The lead
       keeps running DA15's pre-check before each post-merge chain until the private rows'
       residuals are settled.
    2. DA17 (high, cheap): done in #163 (lane hook-isolate, 2026-11-04); Hayden's own step in
       the row is done (2026-11-02).
    3. DA12 (high), then DA13 (medium): `settings.json`, `tests/delegation/test_settings.py`
       (lane practices changes both), a session-start warning.
    4. DA1 (high): needs its own design review rounds first. Files: `setup.sh`,
       `setup-tmux.sh`, `install-state.py`, `merge-settings.py`, `hooks/excluded_guard.py`, the
       lane CLI, README, `docs/lanes.md` and the lanes skill.
    5. DA4 (medium): `hooks/delete_guard.py` (lane practices changes it) and a global CLAUDE.md
       line.
    6. DA2 (medium): the lead's incoming-message path.
    7. DA14 (medium): a probe, then ask rules as a labelled tripwire.
    8. Low: DA8 (probe, then trim), DA9 (pin from a repo file, with a test), DA6 (a setup.sh
       warning).
    9. Prose only: DA3 (a memory line plus the delegation skill; lane practices to be told when
       it next runs) and DA5 (a global CLAUDE.md line).
    Accepted by Hayden: DA7, DA10, DA11.
  - **A systematic sweep of what code outside the sandbox reads or runs that a session can
    write** (Hayden, 2026-11-01, via lane design-audit). Done by lane sweep (2026-11-04); its
    review stopped on Hayden's word after round 6, and each fix lane's own review continues the
    hunt.
  - **Fix lanes from lane sweep** (2026-11-04; private: sandbox-audit FINDINGS, "Sandbox reach
    sweep, 2026-11", rows SW1 to SW14, each naming its fix and files). Most severe first:
    1. SW1 (high): done in #165 (lane npx-cwd, 2026-11-05).
    2. SW3, SW7, SW12, SW14, SW4 (high): done in #167 (lane deny-rules, 2026-11-06), with DA12
       (a), SW1's leftover rule and PG1. SW3's row closes after Hayden's own step there.
    3. SW10 (medium-high): codex-delegate and the excluded-command guard, with tests.
    4. SW2, SW6, SW9 (medium): the Windows side; part is Hayden's call.
    5. SW5 (Hayden's pick): a tripwire, lane-able, beside lane ports' tamper checks.
    Hayden's own, not lanes: SW8 (overlay lines, live at #163's reinstall), SW13 (see its
    row), SW11 (recheck after a uv upgrade). By hand when convenient, details in the rows and
    lane sweep's closed record: SW10, SW9, SW3, and the elevated scheduled-task listing the
    sweep could not inventory.
  - **A verify-app skill template for app repos:** in lane verify-app (2026-11-07).
  - **A per-lane data dir or database name beside the port block in `lane new`** (Hayden's pick,
    2026-11-04, same review): ports isolate servers but not data. Lane-able after ports merges
    (`skills/lanes/scripts/lane`).
  - **From the Claude Code changelog, 2.1.221 to 2.1.318** (lead's review, 2026-11-05;
    `~/scratch/external-skills/cc-updates-2026-11-05.md`). `onFailure: "block"` on the hooks with no
    fail-closed wrapper; `notify_when_idle` for lane waits. Idle compaction (2.1.299) against lanes
    and autopass: answered 2026-12-01 by lane compact-check (see "Auto-compact analysis"). Lanes stay: Projects has no install hold, merge order or handoff gate.
  - **dotclaude on a Mac** (Hayden, 2026-11-05: he may get a MacBook Pro and may share his setup
    with people on Macs). `setup.sh` has some Darwin branches but has never been run there, and
    hooks and notifiers lean on WSL. Pairs with [[hayden-new-device-goal]]. After lane hackathon.
  - **Next lane when a slot frees (Hayden's pick):** the serve jail (it closes live private
    rows), shared lane locks or structured `Keep open`, all on the lane CLI files, free now
    that lane ports has merged.
  - G8 open probes (a) and (b) (Hayden's pick, 2026-10-14): Hayden runs
    `~/scratch/sandbox-audit/g8-probe/run.py` by hand with the sandbox off, because the auto-mode
    classifier refused the run. Results go into the private findings file's G8 section.
  - tmux 3.8 (Hayden's call 2026-10-14, "backlog it, close the lane"): test-build 3.8 in temp,
    rerun the menu-clip repro and the tmux suites. If it fixes the clip, install at a quiet
    moment (a server restart; claude-restore reopens the tabs) and drop the row-0 menu rule.
    Until then, 3.7c's default menus that dotclaude doesn't own still clip under a top bar.
  - **A development-practices skill suite (security, ux, then others)** (Hayden, 2026-10-19;
    context handed over by capella-studio's lead, session 5788b9fb). In lane practices; the
    first PR merged as #142 (the `server-code` skill, its `practices-check` gate hook and a
    planted-bug eval), auth-secrets as #164 (2026-11-05), more to follow. Repo rules sit in a per-repo layer the skill reads if
    present (`.claude/practices/<skill>.md`); checks stay in each repo's tests. Hayden's scope:
    security covers everything (OWASP ASVS as the backbone, the reels' concrete failures as
    planted-bug evals), ux is the whole user experience and links `frontend-ui-discipline` for
    the UI part. Open for Hayden: the list and names. Lead's flags: `security-review` collides
    with a built-in skill; no capella code or unfixed gaps go in ([[dotclaude-public-repo]]); a
    skill says what enforces it (a hook at the event). Pairs with the AWS gap check below.
  - **Fixes from the AWS agentic-security gap check** (backlog, Hayden 2026-10-20: "not
    today"). Ten gaps (A1 to A10) with a proposed fix each, in the private findings file's "Gap
    check 2026-10-20" section. The lead suggests one lane for A1, A8 and A9 (rules, a test and
    docs; no design fork); the rest need Hayden's pick first.
  - **Stale worktree admin dirs** (lane mute's report, 2026-10-20). Closed lanes'
    `.git/worktrees/<id>/` come back holding only an empty `config.worktree`: sandbox mount
    points planted by long-running sessions whose sandbox path list predates the close. A
    prune is only temporary, and a sandboxed `prune` half-deletes live entries
    ([[sandbox-recreates-closed-worktree-dirs]], [[git-worktree-prune-shared]]). Leave them.
    Related: a read-only 0-byte `.git/config.lock` while a lane's sandboxed command runs (Notes).
    Seen too (lane practices, 2026-11-04): one sandboxed Bash in a running session failed at start,
    `bwrap: Can't get type of source .../.git/worktrees/sweep/config.worktree`, within minutes of
    `lane done sweep` (timing only, not proven); a retry worked.
  - **Another `lane done` close-path gap** (lane done-safe's reviewer round 1, 2026-10-24).
    Details and the proposed fix are in the same private file, rows "cmd_done path trust" and
    "same, widened". The fix is a design change to `new`/`adopt`/`done` with a migration for
    existing lanes, so it needs Hayden's design call. Two low gaps ride with it (rows
    "seed_record from cmd_adopt" and "add_exclude"); their fix reuses #150's fd helpers.
    A third rides with it from lane pass-fixes (2026-10-29): sandbox-audit FINDINGS, G5b section,
    "NEW 3". Lane-able (`skills/lanes/scripts/lane`, `lanelib.py`, `tests/lanes`).
  - **A probe of one command lane pass-fixes leaves exempt** (2026-10-29; private: sandbox-audit
    FINDINGS, G5b section, "Fix 4 scope", exemption (b)). It is a paid Codex run. Deferred by
    Hayden (2026-10-29): no Codex subscription now. Reopen when he has one.
  - **Excluded-guard follow-ups from #156** (low; lane guard-gaps, 2026-11-01; private:
    sandbox-audit FINDINGS, row GF1). Lane-able (`hooks/excluded_guard.py`, `tests/setup/test_excluded_guard.py`).
  - **`lane lock <name> --shared -- <cmd>`** (feature; capella-studio lead, session 6bceec36,
    on Hayden's pick in capella lane checkfix's window, 2026-10-30). Shared holders coexist; an
    exclusive holder waits for all of them, and a queued exclusive waiter blocks new shared ones
    (no starvation). A per-lock cap on shared holders in the lanes config (capella starts at 2;
    its 17 GB machine hit low memory on 2026-10-30). Nesting must hold: a shared outer lock around
    exclusive inner ones. `lane ls` shows each holder and its mode. Why: capella's 2-minute gates
    waited 30+ minutes behind a 50-minute browser sweep; measured side by side, the gate passed
    4/4 (median 259 s vs 219 s alone). Note for the lane: `flock`'s shared mode alone doesn't
    stop writer starvation, so the queued-exclusive rule needs a turnstile; and `lane ls` probes a
    lock by taking `LOCK_SH` for an instant (`lock_holder`), which would succeed beside a shared
    holder and read the lock as free. Lane-able (`lane`,
    `lanelib.py`, `tests/lanes`, `docs/lanes.md`), after ports. Tell the
    capella-studio lead when it lands.
  - **Store `Keep open` as structured state** (Hayden's pick, 2026-10-29, via lane lane-fixes).
    `lane keep "<why>"` / `lane keep --off` write it to lane.json, `lane done` reads the field,
    the record's `Keep open:` line is for people, and handoff-check warns when the two disagree.
    Why: four review rounds on reading the flag from markdown kept finding misses (comments, code
    spans, fences, a quoted `## Next`); docs/lanes.md "Known limits of reading the flag from
    prose" (branch `fix/lane-small-bugs`) lists what stays open. Lane-able
    (`skills/lanes/scripts/lane`, `lanelib.py`, handoff-check, `tests/lanes`), the same files as
    lane ports, so it opens after ports merges.
  - **A server jail for `lane serve`** (Hayden, 2026-10-31, via lane ports, session 57b5b44c).
    `serve` binds the host port itself and forwards into the dev server, which runs in a
    bubblewrap jail with the sandbox's file rules and no network of its own. Closes a private
    sandbox-audit FINDINGS row (lane ports, 2026-10-31). Open design question: a server that calls
    out needs a proxy with an allowlist. Lane-able after ports PR 1 (`lane`, `lanelib.py`,
    `tests/lanes`). Scope widened (Hayden, 2026-10-31, via lane cache-gaps): the jail also wraps
    project hooks, and the lane closes the whole family of private rows that share one root
    (DS1, H1, N1 to N3) in one mechanism rather than per-tool fixes.
  - **Practices suite input: dependency lifecycle** (capella-studio's lead, 2026-10-25; for
    lane practices at resume). SEC-60 covers only adding a dependency. Proposed: a
    per-dependency ledger kept in step by a test, an admission checklist, a production audit in
    PR checks with a triage file, and an update bot with a cooldown. capella's lane `deps` is the
    pilot. Scope is Hayden's call at resume. Also: ponytail's reuse ladder (codebase, then
    stdlib or platform, then an installed dependency, then new code; never a dependency for a
    few lines), from the 2026-11-04 external-skills review below.
  - **Practices suite input: cloudflare/security-audit-skill** (Hayden, 2026-10-27; for lane
    practices at resume). https://github.com/cloudflare/security-audit-skill (MIT): a six-phase
    audit skill (recon, coverage-led hunting, a fresh verifier per candidate, schema-checked
    findings). Compare with the suite's audit path: what to adopt, and whether to install it
    beside the suite or take its ideas only. Scope is Hayden's call at resume.
  - **excluded-guard refuses an over-matched command in an agent worktree** (lane mute's report,
    2026-10-20; not reproduced). Candidacy splits on `|`, `;` and `&&` without quotes, so a
    quoted excluded head in a `grep` pattern becomes a candidate, and in an agent worktree rule
    1 finds its `config.worktree` writable and refuses. Fix if it recurs: a quote-aware split.
  - **A custom CLAUDE_CONFIG_DIR breaks the hook layer** (lane config-dir, 2026-10-19): hook
    commands run `$HOME/.claude/hooks/...` and 16 hook files hard-code `~/.claude`, while
    `setup.sh` installs to `${CLAUDE_CONFIG_DIR:-$HOME/.claude}`. Matters for a new device
    ([[hayden-new-device-goal]]) and is the first step of the multi-account item below.
  - **Several Claude accounts on one machine** (Hayden, 2026-11-11): work account 1 for company
    A, work account 2 for company B, a personal account for the rest. Each project gets a default
    account at first, which can be overridden later. Open fork, Hayden's to think through: keep
    every setting, skill and hook shared, or split some per account. Known so far:
    - The likely mechanism is one `CLAUDE_CONFIG_DIR` per account: the login, `.claude.json`,
      memory and history all live there. A project can't pick it from its own settings
      ([[cc-project-env-reaches-hooks]]: a project's `env` never sets `CLAUDE_CONFIG_DIR`), so
      the per-project default needs a launcher: a `claude` wrapper reading a per-project map,
      plus `lane open`, `pass-respawn` and tab restore passing it on.
    - It needs the item above fixed first.
    - Lead's lean (opinion, unresearched): share CLAUDE.md, skills, agents and hooks (one
      install, symlinked into each config dir); keep per account the login, `.claude.json`
      (MCP servers, trust), memory, history and plugins; settings as the shared base plus a
      small per-account overlay (`merge-settings.py` already merges layers), so a company's
      MCP servers and allowed hosts never reach another account's sessions.
    - Unchecked: whether Claude Code's own account switch (`/login`) can stand in for separate
      dirs, and how each dir's sandbox and Edit denies protect the others.
    Not picked yet; an `/interview` or a lane after Nov 16.
  - Cosmetic: `lane ls`'s PR column reads `none` for a lane whose newest PR sits past the
    200-PR horizon (a per-branch `--state all` call fixes it); an untitled versioned claude's
    tab reads `2.1.303` (`tmux/claude.conf` and `tmux/tmux-tab-bar` fall back to
    `pane_current_command`).
  - Log only: a background session passing on its own (Hayden kept the bg pass manual,
    2026-10-18; don't build it without his ask); chrome-bg's gc judges `expires` by wall clock
    (a run can stop up to 0.6 s early; the holder's loop is monotonic since #126).
  - **Watch:** if the memory-index size hook asks again, shorten MEMORY.md's lines and ask
    before dropping an entry.
  - **Watch:** `~/.claude/CLAUDE.md` vanished once after a lane install (2026-10-20, before
    #140 made `setup.sh`'s links atomic); check `ls -la ~/.claude/CLAUDE.md` after each
    reinstall. Also asks the ask-check hook (#131) denies wrongly, and replies that skip the
    Waiting-on-you label (then a Stop-hook check is the follow-up).

  **The post-merge chain** (Hayden's design B, standing approval 2026-10-14): `skills/lanes/SKILL.md`,
  The lead, step 7. Lead commits on the lead branch ride the PR of the lane next in merge order,
  carried before each push and before ready (Lifecycle, step 6). A lane installs (`lane
  lock install -- ./setup.sh` from its worktree, sandbox off) only when next in merge order, and
  its install holds until the lead's reinstall from main.
- **Lanes, handoff-check and `/pass`** (Hayden's design, approved 2026-10-11; `PLAN.md`, behavior in
  `docs/lanes.md` and `skills/lanes/SKILL.md`). Four PRs:
  - All four PRs merged and installed: #86 (lanes core), #87 (the lead), #88 (`/pass`), #89
    (auto-pass, the banner and popup); smoke tests and as-built notes in PLAN.md,
    `git show cc6b3df:STATUS.md` (#86) and `git show e6040de:STATUS.md` (#87). The security follow-up's steps 0 and 1 shipped in #87 and
    #93/#100; its detail is private (`~/scratch/sandbox-audit/FINDINGS.md`, "Follow-up
    2026-10-11").
  - The release skill in the work repos gets its post-release Next block and a closing
    `handoff-check` (PLAN.md PR 3 "Delta handoff"). Hayden's call (2026-10-12): it becomes the
    first lane of the work repo migration, after `narrow-excluded` merges, led from that repo's
    main checkout. A dotclaude lead can't open lanes there, because `lane` acts on the cwd repo.
  - Migrate the work repo (its own PR there). The concrete values and the
    incident ids are in `~/scratch/lanes/PRIVATE.md` (private).
- **`deck-production`: deferred (Hayden, 2026-10-05: workflow improvements first).** The geometry
  gate is merged (#68): behavior in SKILL.md "The geometry gate", design in git history (`PLAN.md`
  before the tmux-restore design). Its golden is on the private repo's unmerged
  `chore/geometry-golden` (its `decks/_parity/README.md` lists the deck's findings, fixed there);
  until it merges, regress needs `--config`/`--goldens` from that branch. Deferred gaps: gradient
  text is never judged, an unserializable color reads as black, isolated glyph shots drop
  `filter`; a reading near the contrast bar could flip golden counts (revisit only if regress
  flaps). Next block when resumed: S2 (fonts + PDF; decide whether `fingerprint` joins it), then
  S4 (references + Workflow scripts), S5 (ingest + theme), S6 (pptx); S1-S4 is the usable
  product. The S2-S6 plan is lost: write S2's into `PLAN.md`. Owners: SKILL.md (phases, gates),
  `deckkit` `COMMANDS`, `deckcfg.derive_rigor`, the private goldens; no "S<n>" in shipped
  artifacts. `deck.forward_targets` is declared, not detected.
- **New-device parity audit: done except a `shell/` snippet** (only if a second device is coming).
  Inventory: `~/scratch/parity-audit/INVENTORY.md` (private; [[hayden-new-device-goal]]). The WSL
  override pins `chrome-devtools-mcp@1.9.0` (`setup-chrome-wsl.sh`'s header has why it also clears
  the profile's restored tabs). A drift check would fit the `setup.sh` doctor idea in
  [[deepseek-harness-eval]].
  - **Duplicate chrome-devtools servers (confirmed 2026-10-23):** every session runs both the
    user-scoped override (`chrome-devtools-mcp@1.9.0`, headless WSL flags) and the plugin's own
    (`@1.11.0`), about 150 MB per server with its npm wrapper, so about 1.7 GB across 11 sessions.
    `docs/chrome-devtools-wsl.md` still says user scope wins. Fix: keep one (drop the user-scoped
    entry or disable the plugin, whose skills use its namespace), then fix the doc. In lane
    chrome-dup since 2026-10-25: it first checks whether the plugin's 1.11.0 works on WSL, then
    asks Hayden which server to keep.
- **The delegation post: on `main`, revised in PR #60, not yet on Medium.** Files:
  `docs/prose-is-not-a-permission.md`, `docs/images/delegation-layers.*` (code links pin `7ed72e9`).
  Before Medium: Hayden reads it and decides whether to cut toward 2,500 words (it's about 3,750);
  rerun SHAPE.md §6's grep after any edit; make the hero image; decide on the Codex model names.
  Sources and privacy: `~/scratch/delegation-writeup/SHAPE.md` (private, never in git; diagram spec
  §8, [[svg-to-png-headless-render]]). Never publish raw transcripts or the eval data; the backups
  beside SHAPE.md stay unread.
- **Other machines:** `git pull` in `~/dotclaude`, then `./setup.sh`, both outside the sandbox. Copy
  `~/.claude/settings.json` first and diff it after: the baseline's `permissions` replaces the live
  one (personal rules go in `settings.machine.json`). Without an overlay, install by hand per the
  docs' install order: the policy hook fails closed. Remove a dangling
  `~/.claude/hooks/danger-guard.sh` link (ask first). The PC is done. `./setup-tmux.sh` where tmux is
  used; a fresh WSL clone needs `./setup-chrome-wsl.sh` once.
- **Delegation hardening: live on the PC** (`docs/delegation.md`; `skills/delegation/SKILL.md` is the
  operating guide). Retune `[deadline]` and `liveness.toml` only when `due` asks for `audit
  --monthly`, and only for groups not marked `too few to retune`. After a probe run by hand,
  `delegation-ledger exclude --id <id> --why probe`.

## Blocked / decisions needed
- **Rescan the `rm` gap around 2026-11-04** (Hayden's call; the delete guard covers only
  sandbox-off deletes, so the sandboxed gap stands):
  `python3 -I ~/scratch/sandbox-audit/rm_scan.py 2026-11-04`. Sending the drafted
  `$CLAUDE_JOB_DIR/tmp` bug report is Hayden's call; `CLAUDE.md` carries the workaround.
- **Two Write-tool bug drafts wait in `/feedback`** (Hayden's call to send): the overwrite-guard session's has the
  `claude -p` repro and the 2.1.285 boundary; the karaoke session's has the incident.

## Notes for next session
- **Next (lead, main checkout): mac-tests PR 2, waiting on the Mac** (the lanes resumed 2026-12-17
  17:51 ET; #237 merged 2026-12-18). The Mac's lead was sent the three resume steps at 17:53 ET; no reply
  yet. Each push and merge stays Hayden's, in the lane's window.
  - **Lead resume point (2026-12-16 evening, session range 4378dee..HEAD):** first act: a bare
    `lane ls`, then `ls ~/scratch/mac-tests-pr2/`. #228, #229, #231 to #236 and #238 to #240 are merged
    and installed; main is at a219c6c. No install hold stands and no lane session is open. Merge
    order: limit-widget, then mac-tests PR 2, or the Mac first if it is scanned and pushed before
    limit-widget starts.
    - **limit-widget** merged as #237 (2026-12-18); the log line below. Lanes opened 2026-12-18 on
      Hayden's yes: chrome-timing (the Chrome timing backlog item) and mocks-pointer (one sentence in
      skills/mocks/SKILL.md: read a repo's own `.claude/skills/mocks/` too; his "Same name + pointer"
      pick in Vulcan lane appplan, whose repo copies track 3559737 and are copied over by hand). Merge
      order: whichever of mocks-pointer and mac-tests PR 2 is ready first, then chrome-timing.
    - **mac-tests PR 2** (the Mac, fix/mac-tests, unpushed): paused and handed off there (its report,
      2026-12-17 04:48 ET; its claims below are unchecked here). Head 5182c79e, 8 commits on 2b218d8, last
      review clean. tests/lanes at 7956edce: sandbox-off 1614 OK; sandboxed 7 failures, all in main's
      test_lead_claim. Six were InterruptedPublish's `finally` masking a skip, fixed in 5182c79e. The
      seventh is a timing assert (`Board.test_a_newer_claim_on_another_device_shows` wants "1m ago" for a
      60 s old claim and saw "5m ago" under load; read here, the assert is that strict).
      **On resume, message it, in this order:** loosen that assert to any minute count in its PR, so the
      full run isn't spent on a known flake, and get that reviewed; then the full sandboxed tests/lanes
      run at the new head (the last took 2355 s, after about 12.5 h waiting on the suite lock: ask what held
      it); then copy mac-tests.bundle and pr-body.md to ~/scratch/mac-tests-pr2/ (made; the ssh route is
      in hq's private remote-access doc, port 2222) and send their sha256. Hayden confirmed the copy host
      in its window (its report).
      **On its files:** compare the sha256, fetch the bundle into a scratch clone (never this repo's
      refs), check every author and committer, scan origin/main..head and the body, then let it ask
      Hayden for the push. Then a PC lane takes the branch (`lane new mac-tests --branch
      fix/mac-tests --reuse-branch`): merge main, carry, review, Linux trial, install, merge.
    - **The Mac's install:** its lead was asked to move from 32ae2e0 to 2b218d8 and run setup on
      Hayden's OK there; no reply seen. Main has moved since: ask for a219c6c. In ListAgents on the
      PC, the row ending `scalable-dongarra` is lane mac-tests and the one starting `Chat on` the
      Mac's lead; re-list before each send. The Mac's local chore/after-pr4 is never pushed.
    - **On each message with a trial log:** read it (every suite's `OK`, exit 0, or a failure proven
      another lane's), check that only STATUS.md changed after the trial's head, scan
      origin/main..head and the PR body (`python3 -I ~/dotclaude/.git/lanes/_closed/practices-2026-12-16/.lane/artifacts/private-scan.py
      <range> <body>` from this checkout; read the script first), then give the install go, valid
      once his push has landed. Then smoke, ready, the merge ask, and a 45-minute timer from the
      install that ends in a reinstall from main. Don't commit on chore/after-pr4 between a lane's
      trial and its merge. **On `merged #<n>`:** the post-merge chain (the lanes skill, The lead
      step 7).
    - **Rules:** install go only to the lane whose turn it is, one hold at a time; never leave a
      hold across a wait on Hayden; read every trial log; no ready before install and a smoke that
      exercises the fix; `--wait 3600`. `lane ls` shows
      tmux window ids (`@10`), not tab numbers: give Hayden the tab number (`tmux list-windows`).
      A push that prompts isn't denylist-scanned, so the lead scans a lane's whole range first.
    - **Memory:** 16 GiB available at 2026-12-16 00:10Z, swap 3.7 of 6 GiB, no page allocation
      failure since 2026-12-15 20:57Z. Check both before opening another lane.
    - **Settled:** Hayden's "you do it" (2026-12-16): `Edit(~/.claude/rm-guard/**)` and
      `Edit(~/.cache/AMD/**)` are in settings.machine.json and live after a setup rerun.
      `isolatePeerMachines` was removed on his word 2026-12-11 and isn't in the PC's files.
    - **After limit-widget merges:** the Chrome timing lane (his pick), then the lead's suggested order, not
      yet his: the setup improver, question replay first (cost shown before any full run); the
      decide-by-priorities rule with the plan-accept change (his yes on the wording in
      [[decide-by-pillars-ask-less]]); the away skill; the repo improver; the board (ask what it should do).
    - `lane ls`'s "coord: synced 1d ago" is by design: lane acts sync only in a `--push-ok` repo.
    - **Open with Hayden (none urgent):** (a) settled 2026-12-17: one repo's deploys
      now ask first, on his word (which: the private research file, "Which outside steps prompt today"); (b) the stale-install-hold fix; (c) a compaction with `sudo fstrim -v /` first (about 116 GB of slack;
      C: had 117 GB free on 2026-12-14), the OneDrive archive of cold karaoke research and ~/shadows
      on its own VHDX (~/scratch/research/wsl-onedrive-archive-2026-12-13.md); (d) the laptop GPU
      (11 Brave GPU-process crashes); (e) a STATUS.md trim;
      (f) two named limits of the push guard that need his word (private FINDINGS HN1).
  - **2026-12-18: #237 (limit-widget: the status line's 5h part shows only when Claude Code reports a
    5-hour limit) merged as 58537ae.** Trial at 3d5a34e: setup 3425 OK. Smoked from the lane's install
    (the 5h part with a five_hour payload, none without). Chain: `lane sync-main 237` (5f98b30, no
    difference from main), setup.sh and setup-tmux.sh rerun from main (settings and tmux unchanged; the
    widget's command gained `-I`, since main now ships limit-5h.py), widget smoked from main, lane closed.
    A reinstall from main before a merge leaves the lane's new widget in ccstatusline's settings,
    pointing at a script main lacks, until the merge: harmless here, the 5h part was blank meanwhile.
  - **2026-12-17: #240 (practices: the commit and push scans read big files and long branches in rounds,
    and a .md file's text asks for no skill or review) merged as a219c6c.** Trial at 528beb8, with #237
    merged in: setup 3425, practices 355, long_runs 54 OK. Smoked from the install, 5 of 5. Chain:
    `lane sync-main 240` (484e2a2, no difference from main), setup.sh and setup-tmux.sh rerun from main
    (settings lost only the lane's paths), lane closed on Hayden's pick.
  - **2026-12-16: #239 (practices' data-layer round 2: rename cases on a large table, and the measured
    results in SPEC.md; the skill's text is unchanged) merged as 490cbce.** With the skill 1 of 30 runs
    missed, against 18 of 18 without; after a compaction 2 of 10, past the bar of 1. Trial at 2669e91:
    setup 3393, practices 354 OK. Chain: `lane sync-main 239` (1c6381c, no difference from main),
    setup.sh and setup-tmux.sh rerun from main (settings lost only the lane's paths).
  - **2026-12-16: #236 (small-fixes: pinned merges pass the publish hook, a lock's "since" is when it
    was got, tmux passes links through, three flaky tests fixed) merged as dcf3f9c.** Trial at cdc8e51:
    setup 3393, lanes 1615, pass 300 OK. Smoked from the branch: hook, lock and live tmux. Chain:
    `lane sync-main 236` (7dc1b02, no difference from main), setup.sh and setup-tmux.sh rerun from main
    (settings lost only the lane's paths, ~/.tmux.conf back to main's files), lane closed.
  - **2026-12-16: #238 (practices: the review gate at `gh pr ready` finishes inside its 2 s budget)
    merged as 16f6e4a.** Trial at 56a73ac, with #236 and #237 merged in: setup 3391, practices 343 OK.
    Smoked from the branch: seven past PRs that each ran out at 2 s now take 0.38 to 1.18 s. Chain:
    `lane sync-main 238` (26d3544, no difference from main), reinstalled from main (settings lost only
    the lane's paths, tmux unchanged). The lane stays open.
  - **2026-12-16: #235 (commit-identity: setup makes git refuse a commit with no email, the push
    guard checks who each commit says wrote it and scans more pushes, `lane adopt` checks the git
    dir first, a stopped `lane lead` takes its claim back, `--allow-account-switch` and `claude
    sandbox run` ask) merged as 2b218d8.** Trial at 434f89c: seven suites, one failure, limit-widget's
    (since fixed); setup alone with main 3360 OK. Smoked from the branch. Chain: `lane sync-main
    235` (493546e, no difference from main), reinstalled from main (settings lost only the lane's
    paths, tmux and global git config unchanged), lane closed, its two backup branches deleted on
    Hayden's yes.
  - **2026-12-16: #233 (practices: a predicted effect in an option is measured first, or called
    unmeasured, in CLAUDE.md and the ask-check's checklist) merged as c4ec9e5.** Trial at 08bc432:
    setup 3359 and the doc tests OK. Smoked from the branch, 5 of 5. Chain: `lane sync-main 233`
    (eea1ebc, no difference from main), reinstalled from main (settings lost only the lane's paths,
    tmux unchanged). The lane stays open.
  - **2026-12-16: #232 (practices tooling: a Research path may carry trailing words, where research
    goes in plan mode, L3r reads the head's review marker first) merged as 66124ec.** Trial at
    61b45c3: setup 3350, practices 343 OK. Smoked from the branch: `<path> (words)` reaches the plan
    dialog, a missing file is refused. Chain: `lane sync-main 232` (de7a629, no difference from
    main), reinstalled from main (settings lost only the lane's paths, tmux unchanged). The lane
    stays open.
  - **2026-12-16: #231 (practices' launch skill: share pages, sitemaps, preview deploys and debug
    endpoints) merged as 32ae2e0.** Trial at 14ba05f1: setup 3298, practices 343 OK. Smoked from
    the branch: one LAU-10 deny, its resend passing, none on a signed-in page. Chain: `lane
    sync-main 231` (0b8e2c0, no difference from main), reinstalled from main (settings lost only
    the lane's paths, tmux unchanged). The lane stays open.
  - **2026-12-16: #234 (exam-prep-retro-4: round 4's retro, with study modes, a page per exam, the
    lecture-plan checker and trace answers as tables) merged as 85533e4.** Suite and trial 921 OK,
    browser runs 257 OK. Smoked from the branch, the new checker refusing three broken plans.
    Chain: `lane sync-main 234` (e8364a5, no difference from main), reinstalled from main (settings
    lost only the lane's paths, tmux unchanged), lane closed. Round 5 starts in a new lane from
    ~/scratch/exam-prep/rounds/4/retro.md, with K04 and K05 on trial.
  - **2026-12-15: #229 (lr9: the tripwire walks the object stores, and a git timeout ends `lane`
    with one line instead of a traceback) merged as 6391537.** Trial at c1c09ce: lanes 1598, setup
    3254, pass 300 OK. Smoked at 8aff78b, with a live `lane sync`. Chain: `lane sync-main 229`
    (9b2287a, no difference from main), reinstalled with no settings or tmux change, lane closed.
  - **2026-12-15: #228 (two-machine PR 3c-2: the lead's notes travel with the lead claim, and a
    handed-over lane starts on origin's branch) merged as 4ffd981.** Trial at e50f4d1: lanes 1583,
    setup 3254 OK. Smoked live on both machines. Chain: `lane sync-main 228` (f1280bd, no
    difference from main), reinstalled from main with no settings or tmux change, lane closed. The
    Mac got it with its update to 32ae2e0 (2026-12-16).
  - **2026-12-14: #226 (wait-scope: wait-release skips install holds in repos that don't install
    from their checkout; `lane ls`'s `install: held by` line only where it applies) merged as
    2666b32.** Trial at bc07164: lanes 1529 OK; setup 1 timing flake (backlog line), accepted.
    Smoke: a Sapphire lane's wait-release exits 0, Sapphire's board shows no install line,
    dotclaude's wait still holds. Chain: `lane sync-main 226` (a3390f9), reinstalled from main
    (settings and tmux unchanged), lane closed. The hold sat idle for hours after the smoke
    (00:22 local) until the lead reinstalled from main: third lane today to leave its hold after
    the smoke.
  - **2026-12-14: #230 (practices: SEC-07 without a CDN header, a GET-safe unsubscribe grader that
    presses the page's real button, a pointer-based hover gate) merged as 588e500.** Eval: 0
    security fails in 48 runs, $13.10 of $25; the grader fixes regraded all 64 stored rows at each
    of 7 grader commits with no verdict change. Trial at 86c7c14: setup 3254, practices 338 OK with
    lr9 merged. Smoke from 54ba2de: installed text 6/6, live Haiku skill load, user-data hook. The
    lead reinstalled from main after 30 minutes with the merge ask open, then again after the
    merge (`lane sync-main 230`, af85748; settings unchanged). practices stays open.
  - **2026-12-13: #225 (pass-gate: the merge/ready gate stops refusing after a lane's /pass,
    `handoff-check --gate`, `lane park`'s launch gate) merged as 9171965.** Trial at c6dd7ff: lanes
    1534, pass 300, setup 3254 OK with lr9 and practices merged. Smoke from its branch: a
    default-prompt-only session parks (main refused), a typed line still refuses, `--gate` passes
    an earlier session's record. Chain: `lane sync-main 225` (7bbd98b), reinstalled from main
    (pass-gate's hold released; settings diff only drops the lane's paths, tmux.conf unchanged),
    `./setup-tmux.sh` rc 0, lane closed. main's STATUS carries #225's older "fixed in #225"
    wording for the plan-mode park line; practices' carry brings the "partly fixed" correction.
  - **2026-12-13: #224 (ctrlz-off: Ctrl+Z in a Claude pane shows a message instead of stopping
    Claude) merged as fd8745f.** The Mac test fix: macOS kills a copied Apple platform binary
    (rc 137, Mac lead's diagnostic), so the test's fake reader is a C cat compiled with cc;
    Mac run 6 OK at 3fdbaf2, trial at 3fdbaf2 3254 OK. Smoke from its branch passed. Chain:
    `lane sync-main 224` (99d0b99), reinstalled from main (ctrlz-off's hold released; settings
    and tmux.conf diffs only drop the lane's paths), `./setup-tmux.sh` rc 0, lane closed.
  - **2026-12-13: #223 (lr8: the shared-git-dir tripwire flags FIFOs and other non-git files)
    merged as ebe42dc.** Trial at 50f6722: baseline both suites OK; the one merge-only failure
    (test_clock_use) is two-machine's line. Smoke from its branch: real shared dir clean, planted
    FIFO flagged. Chain: `lane sync-main 223` (bad0a50), reinstalled from main (lr8's hold
    released; settings diff only drops the lane's paths, tmux.conf unchanged), `./setup-tmux.sh`
    rc 0. lr8-presquash-backup deleted by the lane; lane lr8 closed. Merge order now: ctrlz-off
    #224 (opened for its turn, window main:10), pass-gate #225, wait-scope #226, two-machine 3c-2,
    lr9.
  - **2026-12-13: #227 (practices: the user-data skill, eval 0 security fails in 117 runs vs 27/27
    without) merged as d597c30.** Chain: `lane sync-main 227` (854119a), reinstalled from main
    (practices' hold released), `./setup-tmux.sh` rc 0. practices stays open (Keep open: SEC-07
    reword, unsubscribe on POST, the hover gate). Merge order now: lr8 #223, ctrlz-off #224,
    pass-gate #225, wait-scope #226, two-machine 3c-2; then LR9's lane.
  - **2026-12-13: #222 (two-machine 3c-1: `lane park --self`, `lane handover`) merged as 823df53.**
    Smoke: part A (park --self) and part B (PC-to-Mac handover of throwaway lane smoke-move, its
    branch deleted after) passed. Chain: `lane sync-main 222` (dbb7559), reinstalled from main
    (two-machine's hold released), `./setup-tmux.sh` rc 0. two-machine stays open (Keep open: 3c-2).
    Merge order now: practices, lr8 #223, ctrlz-off #224 (Mac test fix first), pass-gate #225
    (resolves #222's handover against its gates), wait-scope #226; then LR9's lane.
    Tell each at its unpark: two-machine 3c-2 (branch lead-notes from 823df53: lead notes via
    lanes-coord, `lane new --reuse-branch` from origin/<b>, the receiver message) changes the lane
    script, docs/lanes.md, SKILL.md and tests/lanes test_lead_claim/test_coord/test_handover, which
    lr8, pass-gate and wait-scope also change. 3c-2 merges after them.
  - **2026-12-12: #221 (exam-prep round 3 retro) merged as 572fb87.** Chain: `lane sync-main 221`
    (303956d), reinstalled from main (the retro's hold released; settings differ only by the lane's
    paths once compared as JSON: a lane install orders keys differently, so a plain `diff` looks
    bigger), `./setup-tmux.sh` rc 0. Full browser suite at 2185e95: 823 tests, 4837 s, OK.
    Merge order now: two-machine 3c-1 (#222: ready; the lead reinstalled from main 2026-12-13 to
    release its hold, which had blocked Sapphire's wait-release twice; it reinstalls from its branch
    before part B; smoke part A
    park --self passed, part B PC-to-Mac handover waits on Hayden at both machines), practices
    (trial next, install at its turn), lr8 (#223 draft at b849447, parked; trial accepted; at its
    turn install and smoke from the branch, then ready). lr8's local `lr8-presquash-backup` holds
    private text: never push, delete after #223 merges.
    Then ctrlz-off (#224 draft at 7737cdc, parked; trial accepted; at its turn merge main
    keeping both README rows, fresh review of that, rerun test_ctrlz_off sandbox-off, install
    and live smoke, ready).
    For its turn (Mac lead, 2026-12-13): live Mac panes read `2.1.340`/`2.1.334`/`2.1.337`, so the
    version regex is right; but test_ctrlz_off fails on the Mac at 7737cdc (7 failures, "the reader
    never started" in reader_pane): it copies /bin/cat, and an Apple platform binary copied out of
    the system paths likely won't exec (unverified). Build the reader from a non-Apple binary
    (python, or Homebrew's cat) and get the Mac run green before ready.
    Then pass-gate (opened 2026-12-12, Hayden's pick: the merge/ready gate stops refusing after a
    lane's /pass when the previous session wrote the record after the PR head; overlaps #223 in
    handoff-check). Second report (Vulcan lane docs, session 72e1672e): a Keep-open lane's fresh
    session starts in plan mode in its merge wait and can't write the record at all.
    Hayden grew it (2026-12-12): handoff-check --gate outside lanes, and `lane park`'s launch gate;
    it fixes the demo-av backlog line "`lane park` refuses a lane just reopened in plan mode"
    (partly fixed in #225; the dialog case is still open, see the backlog line). #225 draft at 2cc3b8e, trial accepted, parked; at its turn it resolves
    #222's handover against its gates (handover runs launch_gate), fresh review, reruns. Then wait-scope (opened 2026-12-13, Hayden's pick: wait-release skips
    install holds in repos that don't install from their checkout; the lead folded in `lane ls`'s
    `install: held by` line, which showed dotclaude's hold on Sapphire's board for the same reason).
    #226 draft, trials accepted (with all lanes, and with two-machine alone), parked; at its turn
    merge main, install from the branch, smoke, then ready.
  - **2026-12-12: #220 (sync-main-forward: LR8's sibling hardening, ref-lock timeouts, carry fix)
    merged as b14164e.** Chain: `lane sync-main 220` (931b5dc), reinstalled from main (no settings
    or tmux diff). Merge order now: retro #221, two-machine 3c-1 (merge main, resolve the lane
    script by hand, fresh review, trial), then practices, then lr8. Lane sync-main-forward closed.
    Lane lr8 opened 2026-12-12 with `--private-fix` (Hayden's pick): every push from dotclaude
    asks until it closes, the lead branch's too.
  - **2026-12-12: #219 (disk-watch: C: free space in the thermal log, toast, session-start line)
    merged as 237ed51.** Chain: `lane sync-main 219` (b831051), reinstalled from main (settings
    diff only adds the `disk-free.sh` SessionStart hook), `./setup-tmux.sh` rc 0. Hayden runs the
    elevated `./setup-thermal-log.sh` from main (done; status rc 0, one toast at C: 22.2 GB free);
    lane disk-watch closed. C: fell from 79 GB to 22 GB free in about a day: Hayden's to look into.
  - **2026-12-12: #218 (two-machine 3b, cross-device lane messaging) merged as 35a74f7** on
    Hayden's ok in the lead's window; Mac smoke 5/5. Chain: `lane sync-main 218` (a01d875),
    reinstalled from main (two-machine's hold released; settings/tmux diffs only drop the lane's
    paths), `./setup-tmux.sh` rc 0. two-machine stays open (Keep open: 3c). Hayden drops
    `crossSessionInbound` from both machines' own settings files.
  - **2026-12-08: #214 (thermal log) merged as 2d2a831**, chain done: DA15 clean, `lane sync-main
    214` (0ef346d), reinstalled from main (hold released; `~/.local/bin/thermal-log` now links
    into main), `./setup-tmux.sh` rc 0, CLAUDE.md link checked, lane closed. `thermal-log status`
    from main: win and wsl rows fresh. The WSL unit (Restart=always) still runs the code it loaded
    from the closed worktree until its next restart, which picks up main's link. unknown-glyph is
    next (#? draft not yet); then practices #215 (README tests-table row: keep both), two-machine
    #217, demo-av; mac-tests PR 2 after the PC lanes.
  - **2026-12-08: two-machine PR 3a (`feat/lane-coord`, `lane sync` over the private coordination
    repo) built and reviewed (4 rounds)**; pre-ready trial given. Order: thermal-log #214,
    unknown-glyph, practices #215, two-machine PR 3a, demo-av; mac-tests PR 2 after the PC lanes.
  - **2026-12-08: thermal-log #214 trial accepted** (setup 3190, lanes 1343, delegation 885 OK; the
    policy.toml fix landed). For practices #215 at its turn: README.md's tests table conflicts with
    thermal-log's `tests/setup/` row beside practices' `tests/practices/` row; keep both.
    practices parked at a7079c2 (#215 draft).
  - **2026-12-08: #213 (two-machine PR 2, push guards) merged as 71e872d**, chain done: DA15 clean,
    `lane sync-main 213` (f365946), reinstalled from main (hold released), `./setup-tmux.sh` rc 0,
    CLAUDE.md link checked. two-machine Keep open (told "run /pass"; PR 3a next from main). The
    Mac needs a pull and `./setup.sh` for #213 (and #205-#212). thermal-log unparked (main:16) for
    #214: merge main, add its two denyWrite paths to `skills/delegation/policy.toml`, rerun setup
    with the WSL half, and the Windows task's sampler must match. Order: thermal-log #214,
    unknown-glyph, practices ai-features, demo-av; mac-tests PR 2 after the PC lanes.
  - **2026-12-08: practices' next PR (ai-features skill, `feat/practices-ai-features` at 337445c,
    rule SEC-53)** asked to install; held, it isn't next. Order: two-machine #213 (trial running),
    thermal-log #214, unknown-glyph, practices ai-features, demo-av last; mac-tests PR 2 after
    the PC lanes. Its pre-ready trial queued without a slot; allowed this once.
  - **2026-12-08: #210 (git-protected: the git guard on sandboxed git over protected paths, the
    gh hooks' stdin reads) merged as dfdd004**, chain done: DA15 clean, `lane sync-main 210`
    (ae1e6e2), reinstalled from main (hold released), `./setup-tmux.sh` rc 0, CLAUDE.md link
    checked, lane closed. XG1 is fixed by it (the lead reran the repro on main: both options now
    yield the push args; private findings updated). Trial green except thermal-log untried; the
    pair run was skipped (thermal-log trials after). demo-av has no PR built and goes last
    (Hayden 2026-11-17), so two-machine is next: unparked (main:15) for #213, merge main now
    (next-adopt's `lane init` flag conflict is its to resolve). Order: two-machine #213,
    thermal-log #214, unknown-glyph, demo-av; mac-tests PR 2 after the PC lanes.
  - **2026-12-07: two-machine's PR 3b messaging spike done** (record in its lane folder, private):
    Mac to PC and PC to Mac work by name over Remote Control (both ends need it; both machines
    start with it on, same version), idle receivers get a new turn. Open: `lane addr --repo
    ~/dotclaude lead` on the Mac still prints a Mac session; names and refs differ by machine (a
    tab title never reaches the other machine's listing; fixed names must be the session's own
    name set at launch, addresses carry no ref); the listing doesn't name a row's machine.
    `isolatePeerMachines: true` is in both machine files and per the docs asks before each
    cross-machine send from a prompting-mode session (superseded: removed on Hayden's word
    2026-12-11, below).
    **For two-machine when it reopens (mac-tests relayed after the park):** the Mac lead's two
    "spike-5" sends (bare name, then name [ref] after re-listing) both delivered, which is why
    the PC lead got it twice; refs to other PC sessions failed "not reachable" earlier the same
    day. One PC session reached the Mac under three from-names (three generated
    Remote Control names) from one bridge id, while its Mac listing row kept
    one name; the bridge id was the only stable address. Two sends with isolatePeerMachines true
    returned at once with no ask in the sender's session.
  - **2026-12-07, from the Mac's report (Hayden's picks in the Mac window):** (1) two-machine
    reopened (main:16) to run PR 3b's Mac-to-PC messaging spike now, ahead of its merge turn;
    `crossSessionInbound: "accept"` is live on both machines, test that first. (2) Lane
    unknown-glyph opened (main:15): on the Mac every Haiku wants-input call errors `no-token`
    (login in the Keychain, no `.credentials.json`), and an error paints the ask color; Hayden
    picked (b): a distinct unknown state, and a more evident ask color; (a), Keychain reads in
    `haiku.py`, not picked (KC1). (3) Mac local ports: Hayden confirmed here
    `sandbox.network.allowLocalBinding: true` in the Mac's machine file only (his edit); the
    Mac TMPDIR failures are another repo's no-template BSD `mktemp`, its own fix.
    Live 2026-12-07: the Mac's settings.json:931 has it (machine file :29, setup rc 0, mac-tests
    on Hayden's word there); a sandboxed 127.0.0.1 bind works; AF_UNIX binds stay denied.
  - **2026-12-07: #212 (handoff gate) merged as 283f692**, chain done: DA15 clean, `lane sync-main
    212` (b44177f), reinstalled from main (hold released; the handoff-gate gh hook is live),
    `./setup-tmux.sh` rc 0, CLAUDE.md link checked, lane closed. Trial 3 green; its thermal-log
    pair run showed only thermal-log's known policy.toml failure. git-protected unparked (main:14)
    for #210: merge main now. Order: git-protected #210, demo-av, two-machine #213, thermal-log
    #214; mac-tests PR 2 after the PC lanes.
  - **2026-12-11: Hayden's picks** in the lead's window: lane sync-main-forward opened (main:17) for
    the sync-main backwards-ref fix; `isolatePeerMachines` removed on both machines (PC machine file
    done; it also sits in the live settings.json, which setup keeps as the copy's own key and the
    Edit tool may not touch: Hayden deletes that line; the Mac half sent to mac-tests). The Windows
    no-auto-restart policy (NoAutoRebootWithLoggedOnUsers) is not applied: Microsoft documents it
    as legacy, not a Windows 11 control, and "doesn't work exactly as per description".
  - **2026-12-11: Vulcan tracker tools ask first on the PC** (Sapphire lead's relay, then Hayden's
    own pick in the lead's dialog): triage_request and suggest_resolve, both name forms, added to the
    PC machine file's `ask` beside file_request, reply_to_request and post_request_update; setup
    rerun, live in settings.json. The Mac has none of these asks.
  - **2026-12-11: lane exam-prep-retro-3 opened** (main:15) for the exam-prep skill's round 3 retro,
    at Hayden's ask in the hq session; he picked the scope there (two hub-exams, named in the lane's
    record only). Carries in trials K02, K67, K68. The retro's gates go to Hayden in its window; hq
    holds an archive of one hub until the lane releases it. disk-watch is parked with #219. Order:
    two-machine #218, disk-watch #219, then practices or the retro, whichever is ready first.
  - **2026-12-08: disk-watch trial accepted** at e6fb264 with two-machine 3a56040 merged in
    (tests/setup 3247 OK, tests/delegation 886 OK, exit 0). First run failed on its own
    hooks/disk-free.sh (a `$((1 << 30))` the sandbox-off scan reads as a heredoc; fixed) and a
    README conflict with practices (adjacent rows: keep both at practices' turn). Order:
    two-machine #218, disk-watch, practices.
  - **2026-12-08 ~19:00Z: WSL restarted and compacted** (Hayden ran the runbook artifact): WSL
    3.0.5 (kernel 6.18.58.1), `--compact` present; Ubuntu ext4.vhdx 574 to 516 GB holding 446 GB
    (~70 GB slack left: a second compact at the next planned restart); C: 6.6 to 79.3 GB free.
    `vm.compaction_proactiveness` reads 20 after this boot. Docker not started yet. disk-watch
    opened (main:16) with the run rules.
  - **2026-12-08: Docker Desktop died at 08:30Z because C: filled** (vulcan lead's report, Hayden's
    ask; the lead's private memory holds the evidence). The offlined data disk
    stays busy until `wsl --shutdown`. Hayden's picks: reclaim Ubuntu's ~107 GB vhdx slack with
    `sudo fstrim -a`, `wsl --update` (2.5.10 to 3.0.5), `wsl --shutdown`, `wsl --manage Ubuntu
    --compact` (he runs them; no backup fits); and lane disk-watch (created from 473069f, not opened
    yet: open it after the WSL restart) for C: free space in the thermal log, a toast under 50 GB
    and a session-start line. Order: two-machine 3b, disk-watch, practices' next PR.
  - **Backlog: hooks/session-title.sh overwrites a `/rename`** (Mac lead report, 2026-12-11): the
    UserPromptSubmit hook retitles every prompt (first line of the prompt when no Haiku label is
    cached, as on the Mac) and DEDUP skips only an identical title, so a user-set name lasts one
    turn. Fix shape: record the title the hook last set; if the transcript's last custom-title
    differs, the user renamed, so stop retitling that session. Sent to two-machine (#218 rewrites
    the hook). Not picked.
  - **Backlog: `lane done` on macOS refuses on transient `sleep` processes** (Mac Vulcan lead,
    2026-12-11): two `sleep`s in the lane cwd "can't be proven" (macOS hides their environment),
    new pids on each try; the third try closed. Likely the lane session's own short wait loops.
    Fix shape: re-scan briefly before refusing on short-lived processes, or name them as
    transient. Not picked.
  - **Backlog: a lead's /pass successor isn't healed** (lead, 2026-12-12): after the plain pass,
    the lead record kept c4bc6489 and the fresh session e37cb013 got no `dotclaude/lead/pc` title
    key until a bare `lane lead`. `lanelib.continuations`/`lead_of` (main since cde213a) mean to
    count a same-pane successor once the old process is gone, so this is a bug with an unknown
    cause. Candidates: the old claude still alive when the hook ran, `proc_tmux` mismatching after
    `respawn-pane -k`, or the PASS_TTL/marker check in `lead_relink`. Repro against
    `hooks/lane_identity.py` first. Until fixed: a passed lead runs bare `lane lead`. Not picked.
  - **Queued lane: LR8** (private FINDINGS id; found by sync-main-forward's review round 5,
    2026-12-11; Hayden picked its own lane). Fix in lanelib.py, which two-machine #218 changes, so
    open it after #218 merges. sync-main-forward also carries two hardening extras in the lane
    script (ref-lock timeouts pinned to 0, a carry fix in predict()). #218 merged 2026-12-12; it
    waits on a free cap slot (4 of 4 held).
  - **Backlog: frontend-ui-discipline's hover gate misfires** (ui-bank, session 9e1b5320,
    2026-12-12): SKILL.md lines 29 and 41 gate hover styles on `@media (hover:hover)`, but
    Hayden's Windows Chrome laptop (mouse, no touch) reports `(hover: none)` true, `(pointer:
    coarse)` false, maxTouchPoints 0, so every such style is dead for him (15 effects in ui-bank).
    Fix shape from ui-bank: gate on the primary pointer, `@media (pointer: coarse)` for the touch
    fallback and `@media not (pointer: coarse)` for desktop hover; JS `matchMedia('(pointer:
    coarse)')`. Repro: headless Chromium `--blink-settings=primaryHoverType=1,...`.
    Hayden routed it to practices' next PR (beside the SEC-07 client-IP fix), 2026-12-12.
    Correction (ui-bank, same day): the laptop ran Brave after its GPU-process crash limit (11
    D3D11 device-hung crashes) had disabled GPU; after a restart `(hover:hover)` works. The fix
    stays as low-priority robustness, its PR stating that trigger.
  - **Backlog: Ctrl+Z off in Claude panes** (Vulcan lead, 2026-12-12): an accidental Ctrl+Z in a
    lane window stopped the session, and `lane open` then started a second one. Ask: a root
    binding in tmux/claude.conf that swallows C-z when `#{pane_current_command}` is `claude`
    (with a message) and sends it elsewhere; a tmux test; check the Mac's process name.
    Claude Code's keybindings.json can't (suspend isn't an action). docs/lanes.md and the lanes
    skill describe Ctrl+Z-stopped sessions; they stay valid for other terminals.
  - **Backlog: `lane next wait-release` waits on another repo's install hold** (Sapphire lead,
    session 3bcf35f2, 2026-12-13): lane relpractice (Keep open, #445 merged) timed out at 7000 s
    on "dotclaude-lanes/two-machine holds the install". install_wait (skills/lanes/scripts/lane)
    asks install-state.py's holders(), which counts any dotclaude checkout's lane as a holder for
    every repo. Fix shape: in a repo with no managed links into its own main or lanes, skip the
    holder and reinstall checks (deploy check only). Overlaps #222 and #223 in the lane script.
  - **Backlog: lanes mark ready before the install and smoke from the branch** (lead, 2026-12-13;
    #222 and #226 both did): CLAUDE.md requires them before ready in a repo that installs from its
    checkout, but nothing checks it. Fix shape: the handoff gate refuses `gh pr ready` there
    unless install-state shows an install from that branch's head (and the PR body has a smoke
    line), or the lanes skill's ready step says it outright. Not picked.
  - **Backlog from #222's handover smoke (2026-12-13, Mac lead):** (1) `lane new --reuse-branch`
    with no local branch makes a fresh branch from origin/main instead of taking origin/<b>, so the
    receiver must merge by hand (the handover's printed steps say so; for 3c-2 to tidy). (2) Lane's
    git calls set GIT_GRAFT_FILE=/dev/null (lane:6770, :7403, a guard), and git then prints "<GIT_DIR>/
    info/grafts is deprecated" hints that `done` passes through, which looks like a planted grafts
    file. Cosmetic: add `-c advice.graftFileDeprecated=false` or strip the hint lines.
  - **Queued lane: LR9** (private FINDINGS id; found by lane lr8, 2026-12-12; Hayden picked its own
    lane after lr8). Open with `--private-fix` once lr8 merges; brief from FINDINGS.
  - **Overlap to tell sync-main-forward at its unpark:** two-machine 3c-1 (branch
    `lane-lifecycle` from 35a74f7: `lane park --self`, `lane handover`) edits
    `skills/lanes/scripts/lane`, `docs/lanes.md` and `tests/lanes/test_cli.py`, which #220
    changes too. #220 merges first; 3c-1 resolves by keeping both. 3c-2 (lead take-over with
    notes via the private coord repo) follows.
  - **Backlog: `lane sync-main` can move origin/main backwards** (Sapphire lead, 2026-12-11, seen
    twice): `publish()` in skills/lanes/scripts/lane points `refs/remotes/<remote>/<base>` (and a
    local base branch) at the proven PR merge unconditionally; a release commit fetched after the
    merge is dropped until the next bare fetch, so a lane saw origin/main go 9787a26f to 2a3b3ada.
    Fix: move a ref only forward (skip when it already contains the proven merge). Same report, two
    ideas for the lead's step 6 (Sapphire gave its turn to the wrong lane after a merge): a `lane
    ls` flag for an idle lane whose PR is open and green with nothing ahead (`turn?`), and
    sync-main ending by naming the lanes with open PRs, oldest first. Not picked.
  - **Backlog: excluded-guard refuses from `.lane-next/tree`** (2nd report 2026-12-09, vulcan lane
    suggest session 78bbebac; first 2026-12-02 two-machine; [[lane-next-tree-excluded-guard]]).
    From a cwd in `<lane>/.lane-next/tree`, any Bash call whose text holds an excluded-looking
    call (here `handoff-check`/`lane ls --check` after a heredoc) is refused "rule1: the git dir
    .../.lane-next/git has an unexpected layout". Cause: `gitdir_info` (hooks/excluded_guard.py)
    accepts a `commondir` only under `<common>/worktrees/<name>`, and lane next's clone keeps one
    elsewhere; it fails closed on purpose (a planted `commondir` must not pick the trusted common
    dir). The lanes skill tells lanes to build there, so the fix is structural: teach the guard
    lane next's layout with a proof `lane` controls (not a pointer alone). Workaround: run such
    calls from the lane root with absolute paths. Not picked.
  - **Backlog: research file vs plan mode** (reported 2026-12-08 by rfsentry session d717cc5c):
    a plan with a decision record needs a saved research file, but plan mode writes only the plan
    file, so a `docs/research/...` path to be written later fails `[practices:RESEARCH:missing]`
    (hooks/plan_check.py). Workaround that passes: the Research line names the plan file, whose
    Research section holds the research, and the first commit copies it into the repo (the plan
    file is overwritten by the next plan: [[plan-file-not-durable]]). Fix: say so in
    research-discipline's "Every plan has a Research section", and name it in the hook's refusal
    text. For practices' next PR (it owns the RESEARCH rule). Not picked.
  - **Backlog: 137 subagent worktrees (198 and 4.2 GB on 2026-12-17) under `.claude/worktrees/agent-*`** in the main checkout
    (two from session a48ef73a checked: clean, heads in main). Cleanup must not remove by path
    from sandbox-off code (the path is sandbox-writable; [[git-worktree-remove-follows-symlink]]):
    check each is clean and merged, then remove by admin dir, or extend `lane`'s O_NOFOLLOW
    removal. Not picked.
  - **2026-12-07: `crossSessionInbound: "accept"` pulled forward from two-machine PR 3b** (Hayden's
    pick, trade-off named in the dialog): in the PC's `~/.claude/settings.machine.json` (lead edit
    at Hayden's ask), setup rerun, live in settings.json; the Mac too (its settings.json:1077, from
    its machine file, confirmed by mac-tests).
    PR 3b moves it into the repo; drop the machine-file lines then.
  - **2026-12-07: stop-check closed.** Live week (2026-11-29 to 12-07): 1 block in 3,798 lane stops
    (0.03%), 0 false; log, transcripts and a replay of main 802871e agree; Hayden accepted the rate.
    One miss left unfixed by Hayden: a wait line naming the lane itself. The 12-06 19:05 reset cut
    one lane mid-turn, so that stop never reached the hook.
  - **2026-12-07: stop-check reopened (main:15)** on Hayden's word, for its live-data replay (a week
    of `stop-check.log` since 2026-11-29 against the 4.3% / 9-of-60 baseline). Hayden reapplied
    the compaction sysctl by hand (20); it still resets at boot.
  - **2026-12-07: #209 (mocks sidebar, `SETS` field) merged as 802871e**, chain done: DA15
    clean, `lane sync-main 209` (cadd5ae), reinstalled from main (hold released), `./setup-tmux.sh`
    rc 0, CLAUDE.md link checked, lane closed. Another repo's lead told the field shipped (its mock
    lane can drop its preload). handoff-gate unparked (main:14) for #212: merge main now. Order:
    handoff-gate #212, git-protected #210, demo-av, two-machine #213, thermal-log #214; mac-tests
    PR 2 after the PC lanes.
  - **2026-12-07: #207 (next-adopt: `lane next adopt` switches outside the sandbox) merged as
    dce0e5a**, chain done: DA15 clean, `lane sync-main 207` (1bc535a), reinstalled from main (hold
    released; no settings change in #207), `./setup-tmux.sh` rc 0, CLAUDE.md link checked, lane
    closed. The backlog row "`lane next adopt` switches inside the sandbox" is fixed by it.
    mocks-sidebar unparked (main:15) for #209: merge main now (README.md). Order: mocks-sidebar
    #209, handoff-gate #212, git-protected #210, demo-av, two-machine #213, thermal-log #214;
    mac-tests PR 2 after the PC lanes.
  - **2026-12-07: next-adopt #207 trial accepted** (lanes 1333, setup 2910 OK; delegation's one
    merge-only failure is thermal-log's). **For thermal-log when it reopens:** its settings.json
    adds `~/dotclaude/setup-thermal-log.sh` and `~/dotclaude/thermal-log-win` to sandbox denyWrite
    but not to `skills/delegation/policy.toml` protect.write_denied, so
    `test_settings.Baseline.test_policy_file_lists_cover_the_sandbox_lists` fails on it; add both.
    thermal-log parked (draft #214 at a703fbf). next-adopt installing.
  - **2026-12-07 19:31Z: the thermal log's Windows half is live** (thermal-log, draft #214,
    installed from a clean clone of pushed 1bf2d2f; branch now e5ab8d4 with sampler.ps1 and
    lhm-pins.txt unchanged; the merge must match those bytes or rerun setup). Check: `tail -n 1
    /mnt/c/ProgramData/dotclaude-thermal-log/win-$(date -u +%Y%m%d).jsonl`, a row every 15 s. First
    rows (lead read them): CPU package 84-91 C at 15-23% load and 73-78 W, during next-adopt's
    trial. The machine's memory compaction setting reads 0 again after boot (a WSL interop vsock
    timeout recurred at install); its persistent fix is still open.
  - **2026-12-07: thermal-log installs its Windows half before merge** (Hayden's pick): a
    reviewed `--windows-only` mode installs the sampler into the admin-only Program Files dir and
    the SYSTEM task, without the dotclaude install hold (next-adopt is next and installs first);
    the WSL half (load, memory, lock holders) waits for its merge turn, which must match what the
    task already runs. next-adopt #207 trial running.
  - **2026-12-07: #205 (practices research gate) merged as eed2f8f**, chain done: DA15 clean,
    `lane sync-main 205` (602a360), reinstalled from main (hold released; the ExitPlanMode
    plan-check hook is live), `./setup-tmux.sh` rc 0, CLAUDE.md link checked. The before-copy of
    settings.json for the diff was refused twice, so the check was the repo diff (settings.json +10,
    the hook; CLAUDE.md +1) and the hook's presence live. Trial 3 green with two-machine; the 129
    bwrap oracle tests skipped with evidence (nested-bwrap backlog row). practices Keep open (told
    "run /pass"). next-adopt unparked (main:16) for #207: merge main now, and it conflicts with
    two-machine in `skills/lanes/scripts/lane` (both add a `lane init` flag; two-machine resolves).
    Order: next-adopt #207, mocks-sidebar #209, handoff-gate #212, git-protected #210, demo-av,
    two-machine #213, thermal-log; mac-tests PR 2 after the PC lanes.
  - **2026-12-07: lane thermal-log opened (main:14)** on Hayden's picks (asked by another repo's
    lead after the hard resets): an always-on 15 s machine temperature log, LibreHardwareMonitor +
    PawnIO read by a SYSTEM task from an admin-only dir, nvidia-smi for the GPU, the WSL half adds
    load, memory and lane lock holders; opt-in `setup-thermal-log.sh`, a `thermal-log` reader.
    Merges after the current order. practices #205 given its trial slot (carry fb88151 first).
  - **2026-12-07 ~11:50:** two-machine parked (draft #213 at 4a83c36, pushed; PR 3a's plan
    approved in its record, after #213; reopen at #213's turn). The PC's 05:59 restart was a
    planned Windows Update, not a crash. practices #205: review 3 rerunning after the restart,
    then its slot ask.
  - **2026-12-07: the Mac's dotclaude is current at b226f4e** (#211, #206, #204 on top of #208;
    mac-tests ran pull, `./setup.sh`, `./setup-tmux.sh`, rc 0, Hayden approving there). Hayden
    deleted the interim `--attach` deny first; settings.json has no `attach`, and its diff is
    #211's and #206's only. No keychain popup in mac-tests' run (Hayden). Mac items closed.
    mac-tests PR 2 expects a conflict in tests/lanes/test_sync_main.py at its turn.
  - **2026-12-06 evening:** two-machine PR 2 (push guards, 4a83c36, unpushed) pre-ready trial
    accepted: lanes 1249, setup 2944, delegation 882 OK; trial exit 1 only for a textual conflict
    with next-adopt in `skills/lanes/scripts/lane` (both add a `lane init` flag at the same two
    spots; keep both). next-adopt merges first: tell it when it opens; two-machine resolves at its
    turn and retrials. The PC reset at ~19:05 EST (details in memory, not here); practices #205 waits
    on Hayden in its window.
  - **2026-12-06: #204 (two-machine PR 1, sync-main fix) merged as b226f4e**, chain done: DA15
    clean, `lane sync-main 204`, reinstalled from main (hold released), CLAUDE.md link checked.
    two-machine is Keep open (told "run /pass"; PR 2 push guards next via `lane next adopt`).
    practices unparked for #205's turn (main touched five of its files). Order now: practices
    #205, next-adopt #207, mocks-sidebar #209, handoff-gate #212, git-protected #210, demo-av;
    then two-machine PR 2 and mac-tests PR 2. Lead at 480k: passing (compact) after this.
  - **2026-12-06: #206 (bash-overwrite) merged as 329fc18**, chain done: DA15 pre-check clean,
    `lane sync-main 206`, reinstalled from main (the wide `Bash(claude *accept-program*)` deny is
    live, so the accept-program inventory failure is gone from every trial; Hayden's interim
    machine deny can go), CLAUDE.md link checked. Mac gate passed first: on bash 3.2 the shim's
    `${var//}` passes cost 36 s on a dense 16 KB event at 8dc3ee8; 8152811 caps the bash cut at
    2 KB below bash 5 (0.12-0.14 s), larger events go to python (0.05-0.07 s). `lane done`
    refused three times (a Waiting line, then the 3 s slack loop in the backlog); closed
    2026-12-06.
    two-machine told its turn (#204).
  - **2026-12-06: #211 (gh-merge-ask) merged as f40af44**, chain done: DA15 pre-check clean,
    `lane sync-main 211`, reinstalled from main (install hold released; `Bash(gh api *merge*)` is
    gone, the gh hook asks only on real merges), CLAUDE.md link checked, lane closed.
    bash-overwrite unparked for its turn (#206), carrying the accept-program deny; two-machine
    and mocks-sidebar told to merge main now (docs/lanes.md, README.md). Order: bash-overwrite,
    two-machine #204, practices #205, next-adopt #207, mocks-sidebar #209 (adds a `SETS` config
    field, Hayden's ask via another repo 2026-12-06; that repo's mock runs on #209's shell at
    3559737 with SETS, LAYOUT_OK, both sets 10 of 10 lines, nothing stored: real-use evidence for
    #209's ready report), handoff-gate #212, git-protected #210,
    demo-av; mac-tests PR 2 after the PC lanes.
  - **2026-12-05: #208 (mac-tests PR 1) merged as 2553a1e**, chain done: DA15 pre-check clean,
    `lane sync-main 208`, reinstalled from main (install hold released, settings diff only
    dropped the lane's paths), CLAUDE.md link checked, PC lane mac-tests closed. Mac told to
    pull, `./setup.sh` and `./setup-tmux.sh`, then Hayden drops the interim `--attach` deny;
    PR 2 (tests/lanes) waits the lead's call, after the PC lanes. two-machine told to merge
    main now (test_install_state.py); bash-overwrite and practices merge it at their turns.
    Lane gh-merge-ask opened (main:17), next in order: the merge ask moves from
    `Bash(gh api *merge*)` into the gh hook. Order now: gh-merge-ask, bash-overwrite #206,
    two-machine #204, practices #205, next-adopt #207, mocks-sidebar, demo-av; mac-tests
    PR 2 after the PC lanes.
    Lane handoff-gate opened (main:18, 2026-12-05, Hayden's pick): ready and merge refuse
    on a failing handoff in lane repos; ready and non-draft create refuse in every other repo,
    one with no status file too (Hayden: every repo should have one, it is a norm); a
    per-repo setting may name the file; forks to others' repos are its own fork. Order: after
    mocks-sidebar, before demo-av. Parked 2026-12-06 with draft #212 at 0ae6900 (trial 2
    accepted: lanes 1330 OK, delegation only accept-program; its own clock-marker failure fixed
    after the trial, to be named in its ready report).
    two-machine's brief grew (Hayden's PR 3 picks, 2026-12-05): 3-4 devices on one Tailscale
    network, lanes handed between devices and people; per-device ledgers and each project's
    lead-device line in one private repo of Hayden's (not public origin), read and written by a
    new bare `lane sync`; branches `lane/<id>`; fixed session names
    `dotclaude/lead` and `dotclaude/<lane id>` messaged by name (after a Mac-to-PC spike);
    settings.json sets `crossSessionInbound` accept. PR 2's no-prompt push keys on branch
    `lane/<id>` (CLAUDE.md sentence re-approved), and while any lane carries a private-fix flag
    every push from that repo asks until `lane done`. PR 2 head 2c09d6d, review clean, waits
    #204. PR 3 splits: 3a coordination (`lane sync`), 3b messaging (fixed names, spike first),
    3c lifecycle (`lane park --self`, `lane handover`, `lane lead` take-over). Its record has the
    rest.
  - **2026-12-03 ~05:05Z, the lead passed at 483k.** Merged and installed from main since
    the last pass: #197, #201, #198, #199, #202, #172 (practices, kept open; its research-gate
    PR #205 is draft and parked), #203 (merge-admin, closed). Live: bash-overwrite and
    two-machine (#204 draft), both told main moved to 63b697b and touched their files (merge
    now). Merge order: mac-tests (Mac), the gh merge-ask lane (opens after mac-tests merges),
    bash-overwrite (#206, parked), two-machine, practices' research gate #205, next-adopt
    (opened 2026-12-04 on Hayden's pick: `lane next adopt`'s sandboxed switch, the backlog row;
    draft #207 at 7b39014, parked; trial accepted 2026-12-04 with the two baseline failures),
    mocks-sidebar (opened 2026-12-05: seven mocks shell and pattern features Hayden asked for
    while reviewing a mock in another repo; brief in its record; Hayden moved it before
    demo-av the same day), then demo-av; stop-check reopens
    2026-12-06. mac-tests: reached over Remote Control 2026-12-04 (row `mac-tests · You are lane ...`,
    re-list before each send) and told its merge turn: merge main 63b697b, push fix/mac-tests
    on Hayden's approval (not on GitHub yet), send END; then a PC lane takes the branch with
    `--reuse-branch` for the Linux trial, install and merge. Hayden kept mac-tests first
    (2026-12-04) over letting the PC lanes go ahead. It wasn't ready (tests/lanes and
    tests/delegation left on the Mac), so **Hayden picked a split (2026-12-04):** PR 1 = MT1,
    MT2, paste-inbox, setup.sh and claude-mute fixes plus tests/setup, first in order; PR 2
    (tests/lanes, tests/delegation) after the PC lanes. The gh merge-ask lane opens after PR 1.
    mac-tests replies from `bridge:session_01WdHsGfEYXBUHZLYSQEZX46` (send there, or re-list).
    PR 1 is draft #208 at 065dff5e (2026-12-05; Mac: tests/setup 2737 OK, delegation's one
    failure the accept-program gap, two review rounds, Mac install and smoke done). PC lane
    `mac-tests` (same id, branch fix/mac-tests via `--reuse-branch`, opened 2026-12-05 in
    main:14) fast-forwards to it for the Linux trial, PC install, ready and merge. After the
    merge: Mac reinstall from main plus setup-tmux (paste-inbox link), Hayden drops the Mac's
    interim `--attach` deny, the real `--attach` smoke rides in PR 2. compact-check's rerun passed 2026-12-03 (the #199 backlog row).
    bash-overwrite parked 2026-12-03 with draft #206 pushed (its trial exit 0 at 81043e7; later
    commits only touch overwrite_guard.py's unseen() and its tests): at its turn it merges
    main, reruns the trial on the lead's slot, and asks before its install.
    #203's first live use (sapphire lead, 2026-12-03 05:15Z, its #302): the plain
    `gh pr merge --merge --match-head-commit` exited 1 on "the base branch policy prohibits
    the merge"; after both required checks read SUCCESS on that head, the same command with
    `--admin` exited 0 and the PR merged; its release run then pushed through the live rulesets.
    `--admin` over a red or missing check was not tried, by design. Evidence in that repo's
    hardening lane artifacts (merge-302-plain/admin-20261203.txt). Its `lane sync-main 302`
    refused again on untracked `.claude/.cc-writes`, `.claude/settings.local.json` and
    `.claude/worktrees` (a repo that doesn't install from its checkout): #204's case.
    Slots: trial only, never the suites first; check
    `lane ls` for another repo's timing run under machine quiet before each go; verify each
    trial log yourself. Commit STATUS gated: `! grep ... && git commit`.
  - **2026-12-02:** #197 (gh-asks), #201 (plan-wait), #198 (wait-glyph) and #199
    (compact-check) merged, all four chains done (DA15 pre-check clean, `lane sync-main`,
    reinstalled from main, lanes closed). Mocks-picks has its merge turn (told 2026-12-02): it
    merges origin/main e50a33d, carries the lead's notes, then asks for the trial slot
    (tests/setup plus tests/mocks); its storage probe waits on Hayden reloading the published
    probe page. Then #202 (mocks-picks) merged too, chain done, lane closed; next is mac-tests
    on the Mac (told main moved to f987007), then practices. Before giving a slot, check `lane ls` for another repo's timing run under
    machine `quiet` shared: a trial beside it skews its numbers (seen 04:50Z). A session whose
    cwd moves into a subdir leaves an untracked `.claude/.cc-writes` there that stops
    `lane sync-main` (seen at #198: `rmdir` it).
    **Merge order (Hayden's pick 2026-12-02, lanes opened that day; practices moved first by
    Hayden the same day; #172 merged 2026-12-02 as 3d7850b, installed from main, lane kept
    open for the research gate):** mac-tests (on the Mac; not yet told main moved to 3d7850b,
    its session's bridge id 404'd and lead session c4bc6489's Remote Control is off), the gh merge-ask lane (opens after mac-tests
    merges, same file), merge-admin (#203 draft, parked; a second repo's main got rulesets on 2026-12-03 and needs it too, sapphire lead session 2d598c78; its first live `--admin` merge worked 2026-12-03, see the 12-03 block above); Hayden moved it next, 2026-12-02, so the order is now merge-admin, mac-tests, the gh merge-ask lane (`feat/merge-admin`),
    bash-overwrite (`feat/bash-overwrite`), two-machine (`feat/two-machine-lanes`, items 1-5,
    pick B with the security-lane exception, Mac-to-PC lead route, and the sync-main fix pick
    C; several PRs, Keep open), practices' research gate (#205 draft: a `## Research` section
    in every plan, a PreToolUse(ExitPlanMode) check; trial green at 3c37b7e), then demo-av. stop-check reopens 2026-12-06. All four PC lanes
    opened in plan mode, so Hayden approves each plan in its window; briefs in their records.
  - **Heavy runs:** all three repos share the machine locks since 22:39Z 2026-12-01. dotclaude
    heavies still go one at a time on the lead's "slot: go", and the lead checks `lane ls` for
    other repos' waiting heavies first. Another repo's lead plans a quiet-last reorder of the
    machine locks at an empty moment (Hayden's click there).
  - **Mac:** Hayden pulled main and ran `./setup.sh` on the Mac after #200 and again after
    #197 (2026-12-02; gtimeout present, which #197's gh check needs there), and
    the lead sent the pilot repo's lead "go" for its one-lane Mac pilot (a machine `lane init
    --machine-locks quiet,light --machine-shared-locks quiet,light=2` on the Mac first, then
    its own init and `lane new mac-bundlecompare`; the Mac session, memory
    mac-session-messaging, writes the brief). That lead runs and tracks it; nothing for this
    lead until it reports.
  - **gh-asks' own open ask** (in its tab, not relayed): a CLAUDE.md line "one gh read per Bash
    call, `gh pr checks --watch` for waits".
  0. Live lanes: `lane ls`; state in their records (2026-11-08: practices and demo-av kept open,
     verify-app parked until practices merges; unpark it then to merge main and rerun its trial; at that merge, after demo-av PR 4, resolve the `skills/` row in README and add `captions.mjs: "// "` to the RECORDERS dict in `tests/setup/test_license_notices.py`, per demo-av 2026-11-08). #178 merged and is installed from main; lanes hackathon,
     merge-record, env-names, license, mocks and speed closed 2026-11-07. Hayden's leftover asks from lane deny-rules
     (an overlay paste plus a setup rerun, probe leftovers, local tool cleanups): its closed
     record. Demo-av PR 4 merges and installs by Nov 11, else after Nov 15; nothing else before Nov 16 except exam-prep (Hayden's exception, 2026-11-10). Install freeze Nov 12 through Nov 15. A chain that
     stops before its "main moved" step still tells the lanes, and arms a wake on the blocker
     (`skills/lanes/SKILL.md`). Demo-av PR 4 (demo content planning, captions, `demo-video` no longer manual-only):
     captions drop out if not reviewed clean by midday Nov 10; Hayden let captions change
     `record.mjs` (lead's disagreement logged: riskiest change before the event); the Shodo
     demo now runs before #180's merge, and its fixes ride in #180 (Hayden's pick, 2026-11-08: voice
     recording goes through an editor such as Clipchamp, no recorder code); the midday Nov 10 cutoff
     applies to every code change in #180: the per-beat subtitle position and voice.mjs's `timed`
     part (2026-11-09); a miss drops the change, and the Clipchamp path goes with `timed`. Layered
     invideo editing (Hayden's pick) is in #180 if done by Nov 11, otherwise shipped without it. The empty read-only `.git/config.lock`
     seen 2026-11-08 00:35 is the known sandbox placeholder (see the note below on config
     rewrites); verify-app's `--set-upstream-to` failed on it, nothing else needs a config write
     before Nov 16. Open
     with Hayden (repeat them in each reply's Waiting list until answered; `/interview` in the prep
     repo tried 2026-11-10, Hayden: "interview skill is good"): rehearse reaching this machine from another
     network by Nov 12; the event's local-lead email (not sent as of 2026-11-06); who presents is
     settled later, possibly Hayden (his word, 2026-11-08; no longer a dated ask). Before each post-merge chain, run DA15's
     pre-check from the private FINDINGS rows, and its added checks before any sandbox-off fetch
     in this repo. Since #161, `lane new` runs only with the sandbox off. Since #156's install, a lone
     excluded call (gh, git push or fetch, lane) runs only from a repo's top.
     Before each lead STATUS commit, grep it against the exam-prep denylist
     ([[lead-status-denylist-check]]). After each reinstall,
     check `ls -la ~/.claude/CLAUDE.md` (the Watch item). Watch that push asks open with the
     briefing (#137); if they skip it, the Stop-hook check is the follow-up (Hayden's pick).
  1. Hayden picks any further work from the backlog. On a bug report from another repo's session (CLAUDE.md, #125): check it
     against the code and log it in the backlog. When lanes run again, follow The lead in
     `skills/lanes/SKILL.md` (step 7 is the post-merge chain; never amend or rebase the lead
     branch). `lane new` refuses a branch name any PR used, and refuses when gh can't answer
     (lane branch-reuse); `--reuse-branch` overrides.
  - The lead's commits: `git log --first-parent main..chore/after-pr4` (STATUS only, plus merges
    of main). Session ab816898 (2026-10-20 to 25) ran `26b58ac..HEAD`: the #141, #143, #144,
    #145, #146 and #147 chains, lanes opened and closed, SP3 to SP7. Session 45664d28 (2026-10-20) ran `2c28e7e..26b58ac` on the lead branch: the #135
    chain (pr-horizon closed), the #133 chain (config-dir closed), lead PRs #136 and #137
    (merged, installed), lanes practices, summary-retire and link-atomic,
    and the CLAUDE.md watch item.
  - Open with Hayden, nothing for the lead to do: the capella-studio lead asked how a new lane
    should clear the excluded-command guard, and the lead recommended (2026-10-17) pointing
    capella's `core.hooksPath` at the main checkout's protected `.githooks` (absolute path)
    instead of one Edit deny rule per lane. If capella adopts it, the per-lane lines (polish,
    mcp, blockfix, keys) can leave `settings.machine.json` (Hayden's edit, then `./setup.sh`).
  - A config rewrite with the sandbox off (`git config`, `branch -d`, so `lane done` too) while a
    lane's suite runs can fail its SandboxReality test once: the rewrite swaps `.git/config`
    under the running sandbox's mount. Wait for `lane ls` to drop the `suite` lock. The other
    way round: while any lane's sandboxed command runs, an empty read-only `.git/config.lock`
    sits in the main checkout and every config write fails ("could not lock config file").
    It can also outlive its command: one from 2026-11-30 11:18 EST stayed about 8 h and blocked
    every lane's `git push -u` until the lead removed it on Hayden's OK (19:13 EST). To tell
    a leftover from a live one, `stat` it with the sandbox off (a real host file) and grep every
    `/proc/*/mountinfo` for it: no match means no live sandbox holds it, and `rm` with the
    sandbox off, after asking, clears it. A
    lead PR's branch then takes `git branch --no-track <b> origin/main` plus `git worktree add
    <dir> <b>`, neither of which writes config (2026-10-19, #132).
  - A detached job started from a lane's held install keeps running in the lane after the
    lead's reinstall, and `lane done` refuses it by name ("nothing proves these processes ...
    are lane X's"). Seen 2026-10-18: Vulcan lane blockfix's session (fa4e8df1) began the
    post-upgrade quick canary (`delegation-ledger due --background quick audit`, 2.1.303) from
    cross-lane's `delegation-ledger` about when #123's reinstall ran. Wait for it to exit
    (about 5 min), then rerun `lane done`; the job is blockfix's, so never kill it.
  - **Watch (PR 4, live on the PC):** `context-watch.err` in the state dir (a Stop that timed out
    waiting for its reply, and the watcher's Python errors; once compact-check merges, also a line
    when a checkout under a lanes root resolves to no lane, so autopass falls back to off). Not yet
    seen live: a refused pass's
    toast, and Hayden's verdict on the rendered popup.
  - Verify from the main checkout (`test_subagent_policy` refuses to load under
    `.claude/worktrees/`): `tests/setup`, `tests/pass`, `tests/lanes`, `tests/delegation`. The
    last full run (lane guard-b at 210c7e2, 2026-10-14, under `lane lock suite`) was green:
    setup 992, lanes 260, delegation 671.
  - **Root cause of the timing flakes (lane lane-addr, 2026-10-14):** the PC's wall clock steps
    -2.7 s then +5.4 s about every 33 s (`time.time()` minus `time.monotonic()`; evidence:
    `.git/lanes/_closed/lane-addr-2026-10-14/.lane/artifacts/clock-steps.txt`). It matches the setup, ctx, handoff-reminder and
    ledger flakes. `systemd-timesyncd` is active inside WSL2 beside WSL's own host time sync,
    which likely meant two sources fighting. Hayden disabled it on 2026-10-17 (`inactive`,
    `disabled`). The swings stopped, but the clock still steps forward 0.3 to 0.6 s every 30 s
    with no time daemon running (a 120 s sample: +0.47, +0.59, +0.44, +0.29 at 1, 31, 61, 91 s).
    The likely source is Hyper-V's host time sync correcting a guest clock about 1.5% slow
    (inferred; clocksource `tsc`, `ptp0` present). Since #120, tests measure durations
    with `time.monotonic()`, and `tests/setup/test_clock_use.py` fails any `time.time()` in
    tests/ without a `# wall clock` marker. Shipped code has no guard; chrome-bg's TTL loop is
    its one duration site left (Backlog). Whether the flakes are gone takes repeated runs.
  - **Test race, backlog (cheap; lane deny-rules' trial, 2026-11-05):** `tests/setup/test_chrome_bg.py`
    Live `records()` lists a dir, then opens each record, so
    `test_holder_ends_after_three_failed_polls` can raise FileNotFoundError when the holder removes
    one in between. Seen once; a trial of any lane can print FAILED for it. Fix: skip a record gone
    at open.
  - **Flakes:** `tests/pass` fails timing asserts under a load spike, so judge it on a run of
    about 46 s. `test_tmux_hooks` flaked on `main` too; its ring-decision wait is now 15 s.
    Watch `seen()`'s 3 s wait, which also serves negative checks.
- **Astra waits on Hayden's plan** (`feat/codex-astra` merged as #85): two 2026-10-10 probes passed the audit (astra admitted,
  nothing disallowed), but even after a fresh `codex login` the turn gets a 400, "gpt-6-astra
  is not supported when using Codex with a ChatGPT account". Astra ran fine on 2026-09-29 and
  2026-10-08, so the plan lapsing is the likely cause (Hayden's read). Once the plan is back,
  rerun a one-line `--model astra` probe and `delegation-ledger exclude` it. The full canary
  is green on 2.1.296 (live 65/65, 2026-10-10); the hand-run watch-guard re-arm and Codex kill
  probe (`due.toml`) are still due for it. The delegation post still
  names only Sol and Terra (decide before Medium). Kaggle hosts for the RSNA repo
  (`api.kaggle.com`, `www.kaggleusercontent.com`) are not added: its `.claude/` has only
  `settings.local.json`, Hayden's call. Flaky, not from these branches: `test_tmux_hooks`
  `test_each_ring_decision_is_logged` failed once, then passed, and so did
  `test_a_mapped_background_session_rings_on_stop` (once in about seven full runs, never alone); `test_ledger`
  `test_open_warns_first_and_calls_the_session_unknown` read 4 min for a 5-min call once
  (a backward clock step, inferred). Then Hayden picks the next workflow improvement; deck-production S2 is deferred. First real
  check of #70: the next reboot (see Done). Recent work: `gh pr list --state merged --limit 10`.
- **Verify the overwrite guard before touching it:** `python3 -m unittest discover -s tests/setup
  -t tests/setup` (`test_overwrite_guard.py`, `test_memory_git.py`, `test_claude_file_history.py`),
  then replay real history the way the brief's Results describes (a would-be deny rate near 17 in
  292 overwrites; a big jump means the proof rules broke).
- **Verify `deck-production` before touching it:** `deckkit regress` green (the config and goldens
  are in the private repo's `decks/_parity/`, README there has the command; the deck-production
  item says which branch) and
  `python3 -m unittest discover -s tests/deck_production -t tests/deck_production` (needs the
  Puppeteer headless shell; full Chrome aborts inside the sandbox).
- **Verify delegation before touching it:** `tests/delegation` and `tests/setup` pass sandboxed;
  after changing a role, a hook or `codex-delegate`, run `delegation-ledger canary` outside the
  sandbox in the background (`docs/delegation.md` "The canary and the due checks").
- **A wrong tmux glyph or an unexpected ring:** read the last lines of
  `$XDG_STATE_HOME/dotclaude/ring.log` (stop lines carry `tasks=<labels>` in flight; `quiet resumed=1` means a queued input restarted
  the turn within the settle second), and compare `~/.local/state/dotclaude/tabs` with `claude
  agents --json` and `tmux list-panes -a -F '#{pane_id} #{pane_current_command}
  #{pane_current_path}'`. Unprobed: whether `/clear` in a background session changes its sessionId.
- research-sourcing (optional): the thorough-tier planted-fabrication spot-check was never run end
  to end, and only Agent-tool subagents were tested, not a real Workflow run.
- Deferred handoff work (the PreCompact/Stop safety net, the loop-engineering handoff) is in
  [[dotclaude-handoff-skill]].
- Evaluated and SKIPPED, do not re-raise: (a) wiring `handoff-reminder.sh` into the
  loop-engineering inner loop; (b) cross-platform notifiers for the toast (YAGNI on WSL-only);
  (c) a CLAUDE.md nudge to create more native tasks (revisit only if a 4-6 step job with no tasks
  shows up); (d) scrubbing the PC's device name, `hq` and `~/vault` from STATUS.md, `skills/delegation/SKILL.md`
  and `BRIEF.md` (the post's code links pin `7ed72e9`, which already shows them); (e) a `/pass
  clear` mode that types `/clear` and lets the model call `EnterPlanMode` instead of respawning
  (Hayden dropped it 2026-11-08): plan mode would rest on the model's choice instead of the
  launch flag `--permission-mode plan`, the model can't run `/clear` itself so `pass-respawn`
  would still type it, and only a new process picks up a Claude Code upgrade, the model and
  effort flags, sandbox env changes and MCP servers on the npx shim.
