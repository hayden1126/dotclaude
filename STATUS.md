# STATUS: dotclaude repo

> Living state: direction, backlog, asks and the lead's next step. Git holds history (`gh pr list
> --state merged`, `git log -p -- STATUS.md`); memory holds durable decisions; each lane's state is
> in its record (`lane ls`). Full text of every backlog line below, as of the trim:
> `git show 580e5e8:STATUS.md` (search the item's title). Soft ceiling: about 120 lines.

Last updated: 2026-12-22
Base: `main`. Branch and PR state: `gh pr list`, `git log main..HEAD`.
Lead branch: `chore/after-pr4` (the lead's STATUS commits; the lane next in merge order carries
them, `skills/lanes/SKILL.md` Lifecycle step 6).

## Notes for next session
- **Next (lead, main checkout): run the 6 open lanes** (Hayden, 2026-12-21). Merged: lanes-fixes #249
  (b922525), guards-closed #251 (ff3423b, the data-loss guards fail closed). Merge order: ask-deny, instr-fixes, gate-runner, improver (#250, parked);
  exam-prep-retro-5 when ready;
  away-research has no PR. The lead's own: the auto-mode draft for Hayden to paste, the old agent
  worktrees. Report: `~/scratch/research/setup-rethink-2026-12-20.md` (private).
  Mac lanes (cap 2) don't carry the lead's notes and are reached by ListAgents rows, not `lane addr`.
  Both devices are opted in to `lane init --status-limit 120`: STATUS may not grow past main's.
- **Working from abroad: done 2026-12-20** (mosh, exit node): hq's `docs/local/remote-access.md`.
- **Merged since the trim** (`gh pr view <n>`, closed records under `.git/lanes/_closed/`): #242
  e657803, #243 954b46f, #244 6ead452, #245 b30eaf0, #247 9652d90 (status-size: the opt-in size
  check, an ask rule on `--status-limit`), #248 3e3321e (mocks-warn: the WARN on self-redrawing and
  in-place renders; Sapphire's lead and Vulcan's lead told), #246 873055b (lane-bg: `lane done`
  and `park` stop a lane's Claude Code background job), each chained. Replay closed without a PR (memory
  decide-by-pillars-ask-less). The Mac's install is at 9652d90; its lead is a `Chat on <the Mac's
  host>` row.
- **Lead rules:** install go only to the lane whose turn it is, one hold at a time, never across a
  wait on Hayden; read every trial log (each suite `OK`, exit 0, or a failure proven another
  lane's), check only STATUS.md changed after the trial's head, scan the range and PR body; no ready
  before install and a smoke that exercises the fix; `--wait 3600`. Don't commit on the lead branch
  between a PC lane's trial and its merge (it carries them). On `merged #<n>`: the post-merge chain (lanes skill, The
  lead step 7). `lane ls` shows window ids (`@10`): give Hayden tab number and name from `tmux
  list-windows`, rechecked before each mention. Send a lane a check's result at once. A push that
  prompts isn't denylist-scanned, so scan a lane's whole range first. Check RAM and swap before
  opening a lane (2026-12-19: 12 GiB available, swap 3 of 6 GiB).
- **After the current lanes** (the lead's suggested order, not yet Hayden's): the setup improver's
  collector (`PLAN.md` design 1); the plan-accept change; the away skill; the repo improver; the
  board. "Ask less" needs a new idea first (the decide-by-priorities rule failed, 2026-12-19).
- Verify: `tests/setup`, `tests/pass`, `tests/lanes`, `tests/delegation`; the overwrite guard,
  deck-production and delegation have their own checks (`git show 580e5e8:STATUS.md`, "Verify").

## Direction
- dotclaude runs in lanes (since 2026-10-12; `docs/lanes.md`, `skills/lanes/SKILL.md`). The lead is
  the main checkout; cap 20 live lanes (Hayden, 2026-12-21; about 330 MB a session); locks `install`, `suite`,
  `quiet`, mapped onto the machine locks every repo shares. Lanes run on both the PC and the Mac.
- Current push (Hayden, 2026-12-17): fewer questions to Hayden, and a system that finds setup
  problems in real sessions (PLAN.md "Next: the setup improver and the repo improver").

## Asks (open with Hayden, none urgent)
- **Before the month away (from 2026-12-23; the PC stays on, he works over mosh or ssh):** section 2 of
  `~/scratch/research/away-skill-2026-12-21.md` (private), C: first (54 GiB free, about 10 GB
  less each day). It stops WSL: every lane hands off first, on the lead's message, once he picks a time.
- The stale-install-hold fix; a compaction with `sudo fstrim -v /` first and the OneDrive archive
  (`~/scratch/research/wsl-onedrive-archive-2026-12-13.md`); the laptop GPU (11 Brave crashes);
  two named limits of the push guard (private FINDINGS HN1).
- Rescan the sandboxed `rm` gap (`python3 -I ~/scratch/sandbox-audit/rm_scan.py`, due since
  2026-11-04); sending the drafted `$CLAUDE_JOB_DIR/tmp` report and two Write-tool bug drafts
  in `/feedback`.
- G8 probes (a) and (b): Hayden runs `~/scratch/sandbox-audit/g8-probe/run.py` sandbox-off.

## Decisions (why the code can't say)
- #115: an ask a reply only announces for later stays a known miss of the tab glyph.
- #145: `ANTHROPIC_MODEL` pins new sessions to Opus; effort stays unpinned.
- #148: sp-gaps' private replay (`~/scratch/sandbox-audit/sp-replay/replay.py`) is the regression
  check for policy-table changes; a later finding gets its own lane.
- #144 exam-prep: rules public, evidence private (2026-10-20). PR #28: client deck data left the
  tree; its history was left as is (Hayden).
- Settled: `idleCompaction: false`, auto-compact kept at 600k behind autopass (2026-12-01);
  `Edit(~/.claude/rm-guard/**)`, `Edit(~/.cache/AMD/**)`, `Edit(~/.cache/yt-dlp/**)` live in
  settings.machine.json; `isolatePeerMachines` removed (2026-12-11).
- Skipped, don't re-raise: handoff-reminder in loop-engineering; cross-platform toasts; a native
  task nudge; scrubbing the device name from pinned docs; a `/pass clear` mode; a bg session
  passing on its own (Hayden keeps it manual).

## Backlog (one line each; full text at 580e5e8)
**Hayden's ideas and features**
- The setup improver, then the repo improver: design approved, nothing built (PLAN.md).
- The setup re-audit's report (path in Next): items 2 to 6 are in lanes. Hayden: a plain push to a
  public repo prompts; superpowers goes off, as a trial; the data-loss guards fail closed.
  Left: REVIEW.md and a CI probe, the friends' kit, strict sandbox.
- Lane plans that start without Hayden's accept: his yes to the idea; first a prompt on every
  direct deploy and database write, then the ExitPlanMode hook test.
- The away trial (one lane: questions go on a held list, never decided): waits on his answers in away-research.
- Reposition the project, and a shared checklist/board: no spec; ask what the board does.
- Click a file path in a tmux pane to show it in Explorer or Finder: not researched.
- exam-prep round 5 retro: lane `exam-prep-retro-5`, K04 and K05 on trial.
- exam-prep hubs on Hayden's own domain: future; subdomain, access and migration are his calls.
- Several Claude accounts on one machine: his fork; first fix the custom `CLAUDE_CONFIG_DIR`
  breaking the hook layer.
- A per-lane data dir or database name in `lane new` (his pick).
- A check for em dashes and typed Claude credits in commits and PR text, only for models below Opus
  (Hayden, 2026-12-22, dropped from instr-fixes): build it only if the tier trial shows slips.
- Try T3 Code as a session UI; Tray (a mod pane of what waits on Hayden); model and effort
  routing (interview paused); a pointer skill for the product-research library.
- Parked: demo-av PR 3 (last); `deck-production` S2 onward; the delegation post to Medium (his read).

**Lane CLI**
- An install hold reaches every repo's sessions (keep holds short, or let the guard accept the holder).
- A hung lock holder keeps the machine locks: no stall detection.
- `lane done` loops on a quick lane (workaround `sleep 6; lane note ...`); refuses on macOS's
  transient `sleep`s; another close-path gap needs Hayden's design call (private rows).
- Nothing stops a lane merging the lead branch (push-guard refusal idea).
- `lane trial`: can't tell a lane's own new failure from main's; can't name a node 26 failure;
  turns baselines red without `--trial-link node_modules`.
- A lane can install out of merge order (a machine-readable merge order).
- `lane park` at a plan-approval dialog may read `waiting` (check on a live lane).
- `lane addr lead` across devices names a row that may not exist.
- A lead's `/pass` successor isn't healed until a bare `lane lead`.
- `lane done`/`park` don't understand Claude Code's background sessions (the Mac, closing
  mac-tests, 2026-12-19: four refusals): the interactive host's ~/.claude/sessions/<pid>.json kept
  `busy` after its session moved to the background (`parkedJobId`), and once the background copy
  idled, `done` refused a daemon-owned session and only named `claude stop <id>` (`status_gate`,
  skills/lanes/scripts/lane). Workaround: exit the host's screen, then `claude stop <id>`.
- `lane new --private-fix` on a private repo: warn or refuse (his yes).
- `lane new --reuse-branch` with no local branch starts from origin/main; graft-file hint noise.
- Structured `Keep open`; a server jail for `lane serve` (closes DS1, H1, N1 to N3).
- handoff-check can't excuse a leftover dir by name.
- Lanes mark ready before the install and smoke from the branch: nothing checks it.
- excluded-guard: refuses from `.lane-next/tree`; `ed-pull` in a nested exam-prep hub; an
  over-matched quoted head in an agent worktree; follow-ups GF1.
- `hooks/session-title.sh` overwrites a `/rename` (sent to two-machine; not picked).
- Timed runs sent to the idle machine (two-machine item 5, design only).
- 198 subagent worktrees (4.2 GB, 2026-12-17) under `.claude/worktrees/agent-*`: remove safely.
- Stop hook 7 (lane-identity.sh, by position) timed out at 5 s about 1,200 times in 30 days (improver): find why.
- Stale worktree admin dirs come back: leave them. Cosmetic: `lane ls` PR column past 200 PRs.

**Guards and security** (detail private: sandbox-audit FINDINGS)
- Design-audit fixes still open: DA12 (rest), DA13, DA1, DA4, DA2, DA14, DA8, DA9, DA6, DA3, DA5.
- Sweep fixes still open: SW10, SW2, SW6, SW9, SW5; Hayden's own SW8, SW13, SW11.
- CJ1 (a read deny names one exact path); AWS gap check A1 to A10 (A1, A8, A9 as one lane).
- MCP reads run only on general-purpose: give a read-only role the listed MCP read tools.
- Secret-name follow-ups from lane env-names; the Codex exemption probe (no subscription).
- overwrite_guard.py reads `>&2026-12-21` (digits and dashes) as an fd copy, so that overwrite passes; the
  three guards' fail-closed paths have not run on a Mac (guards-closed, 2026-12-22).
- bin/chrome-bg:1950 reads the supervisor log with splitlines(), so a U+2028 in a line can
  forge a line its judge reads (chrome-timing's review, 2026-12-19); fix: split on \n only.

**Tests and flakes**
- tests/mocks storage flake under load; `test_chrome_bg` record race; `tests/pass` timing under load.
- setup.sh prints `SessionEnd ... Hook cancelled` after each `claude plugin install` (harmless).
- bwrap can't start in the Bash sandbox: about 6 tests/practices tests skip (known).
- ask-check held one AskUserQuestion twice on the Mac.
- tests/setup on the Mac, 12 failing on main's code too (lane status-size, 2026-12-20). Also
  sandbox-off: test_chrome_time.Driving (2), test_push_guard.DeviceAddress (empty fetch URL),
  test_git_protected_guard.LargeRepo (vscode dir), test_handoff_gate.ChildEnv (macOS adds
  `__CF_USER_TEXT_ENCODING`). Sandbox only: test_push_guard.StaleRecord (2),
  test_install_helpers.TamperRefusal (worktree), test_npx_shim.SetupLinksTheShim (3).
- handoff-check's leftovers() `git status --porcelain` in a partial clone with a staged rename: may
  lazy-fetch sandbox-off (no GIT_NO_LAZY_FETCH, GIT_ALLOW_PROTOCOL=none); unconfirmed (#247 review).
- A number as the lanes config's base crashes `lane` (base_ref) and hooks/ask_check.py:335 (read in
  the code, not run; hand edit only).
- tests/delegation's Inventory test fails on the Mac on Claude Code's `accept-program` (green on the
  PC; Mac lane mac-tests, 2026-12-19): check the Mac's `claude --help` against command_inventory.py.

**Skills and UI**
- Hover gate on a degraded browser: frontend-motion still gates on `(hover: hover)`.
- A tab stays green while an approved command runs.
- Practices: leftovers (closed record's `leftovers.md`), dependency lifecycle,
  cloudflare/security-audit-skill; research-discipline's second-lane bar additions.
- tmux 3.8: test-build, then drop the row-0 menu rule if it fixes the clip.
- gh-asks' CLAUDE.md line: one gh read per Bash call, `gh pr checks --watch` for waits.
- New-device parity: only a `shell/` snippet left, if a second device comes.

## Blocked
- Astra: Codex returns 400 on a ChatGPT account; rerun the probe once Hayden's plan is back.
- Other machines: `git pull` then `./setup.sh` outside the sandbox, settings copied and diffed.
- Watch: `context-watch.err`, `overwrite-guard.log`, `delete-guard.log`; `ls -la
  ~/.claude/CLAUDE.md` after each reinstall; MEMORY.md line length.
