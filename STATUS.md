# STATUS: dotclaude repo

> Living state: direction, backlog, asks and the lead's next step. Git holds history (`gh pr list
> --state merged`, `git log -p -- STATUS.md`); memory holds durable decisions; each lane's state is
> in its record (`lane ls`). Full text of every backlog line below, as of the trim:
> `git show 580e5e8:STATUS.md` (search the item's title). Soft ceiling: about 120 lines.

Last updated: 2026-12-30
Base: `main`. Branch and PR state: `gh pr list`, `git log main..HEAD`.
Lead branch: `chore/after-pr4` (the lead's STATUS commits; the lane next in merge order carries
them, `skills/lanes/SKILL.md` Lifecycle step 6).

## Notes for next session
- Hayden's own setup work and what is left of it: hq `docs/local/remote-access.md` (private, never here).
- **Next (lead): merge the three built lanes left, one at a time: small-guards, canary-fix, tray-window (#279)** (approved by Hayden 2026-12-30) (the order, picked in the lead's window and a question dialog: his Tray sitting is a few days away, so the Tray goes last; it approves no push, merge or spend). First read the top block of `~/scratch/dotclaude-lead/pending-status.md` (private): what each lane owes and what was checked. At its turn each lane merges main, carries this file, runs the trial, then asks Hayden once for the push; then install on the lead's go, smoke, ready, his merge, the post-merge chain. No lane installs, readies, merges or takes main before the lead says so. The install is main at d74d1077 (#280) since 2026-12-30, so THE TRAY IS OFF until tray-window installs again, and what waits on Hayden goes in chat. Its store stays at schema 3; main's code can't read it, so `lane new` and `lane done` print a warning in every repo: harmless.
- **The lanes:** small-guards (aad8892, flagged `--private-fix`, so every push from this repo asks) and canary-fix (ab10959) are built and read by the lead; canary-fix owes a review of its last commit and README's canary lines. tray-window is pushed at 6d7e988, a green draft: at its turn it merges main, corrects the Tray sentence in skills/admin-work/SKILL.md, runs its checks again, asks for the push, then one sitting with Hayden: install, his own try over ssh (the freeze he saw is unproven until then), ready, merge. It copies the store before the install, and from that install to its merge nothing else installs or merges. The way back's test (`.lane/artifacts/way-back/`; hash in the private notes) runs on the Mac before the Mac installs it. Before the Mac installs small-guards' version, its new deny patterns are tried under macOS's sandbox there. After that: PR 4 of the Tray, proposed to Hayden, not picked.
  A carry is STATUS.md in one commit, never a merge of this branch: read `git log origin/main..<branch>` before each push go.
- **Now:** #249 to #278 and #280 merged (#257 ask-wording, #259 and #261 improver-read, #260 push-lead, #262 mac-paste, #263 guard-fix, #264 tray-plumbing, #265 test-fixes, #266 guard-gaps, #267 find-filters, #268 and #269 tray-pane, #270 mocks-storage, #271 false-alarms, #272 settings-rules, #273 plans-start, #274 command-guards, #275 tray-pilot, #276 guard-code, #277 lane-tools, #278 mac-setup, #280 admin-work; `git log --first-parent origin/main`), their lanes closed. `lane done` refuses a lane whose recorded branch was replaced until the old one is deleted (Hayden's yes). #252 turned superpowers
  off as a trial, due 2027-01-25. `refs/backup/exam-prep-retro-5` is local only: never push it. Report: `~/scratch/research/setup-rethink-2026-12-20.md`.
  Mac lanes (cap 2) don't carry the lead's notes and are reached by ListAgents rows, not `lane addr`.
  Both devices are opted in to `lane init --status-limit 120`: STATUS may not grow past main's.
- The Mac's install is main at fccdbe1c (#278), lane mac-setup is closed and the managed file GI17 names is in (Hayden, 2026-12-27); it installs nothing newer until the lead writes. Owed there with #280: one pasted job under Apple's Python 3.9, tests/admin_work under Homebrew's, Ctrl+Z at the hidden key prompt. On macOS #272's two project-settings rules are ask rules, since a deny breaks sandboxed git there. Its lead is the ListAgents row `dotclaude/lead/mac`.
- **Lead rules:** install go only to the lane whose turn it is, one hold at a time, never across a
  wait on Hayden; read every trial log (each suite `OK`, exit 0, or a failure proven another
  lane's), check only STATUS.md changed after the trial's head, scan the range and PR body; no ready
  before install and a smoke that exercises the fix; `--wait 3600`. Don't commit on the lead branch
  between a PC lane's trial and its merge (it carries them). On `merged #<n>`: the post-merge chain (lanes skill, The
  lead step 7). `lane ls` shows window ids (`@10`): give Hayden tab number and name from `tmux
  list-windows`, rechecked before each mention. Send a lane a check's result at once. `lane lock quiet` can't be `--shared` in this repo. A push that
  prompts isn't denylist-scanned, so scan a lane's whole range first. Check RAM first.
- **After the current lanes** (suggested): the tier trial's reviewer half
  (the parked Sonnet test: gate-runner's `_closed` PLAN.md, step 3; its cost needs Hayden's yes); the
  repo improver. "Ask less" needs a new idea first (the decide-by-priorities rule failed, 2026-12-19).
- Verify: `tests/setup`, `tests/pass`, `tests/lanes`, `tests/delegation` (more: `git show 580e5e8:STATUS.md`).

## Direction
- dotclaude runs in lanes (since 2026-10-12; `docs/lanes.md`, `skills/lanes/SKILL.md`). The lead is
  the main checkout; cap 20 live lanes (Hayden, 2026-12-21; about 330 MB a session); locks `install`, `suite`,
  `quiet`, mapped onto the machine locks every repo shares. Lanes run on both the PC and the Mac.
- Current push (Hayden, 2026-12-17): fewer questions to Hayden, and a system that finds setup
  problems in real sessions (PLAN.md "Next: the setup improver and the repo improver").

## Asks (open with Hayden, none urgent)
- The Tray's pilot: on in dotclaude since 2026-12-26 (Hayden's yes). Ask him how it goes and count what TRAY-PRS.md, "The pilot counts", lists; `lane init --no-tray` turns it off at once.
- The stale-install-hold fix; the laptop GPU (11 Brave crashes); a push guard limit (private FINDINGS PB1).
- Sending the drafted `$CLAUDE_JOB_DIR/tmp` report and two Write-tool bug drafts in `/feedback`.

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
- The setup improver: steps 1 and 2 are in (#250, #259, #261; round 1 done, read to 2026-12-22). `lane ls` counts unread moments; a round is typed (`/improver`). Then the repo improver (PLAN.md).
- Left of the setup re-audit (report in Next): REVIEW.md and a CI probe, the friends' kit, strict sandbox.
- Lane plans that start without Hayden's accept (#273, docs/lanes.md "Plans that start without a click"): on in dotclaude only since 2026-12-26 23:25, after he accepted two lanes' plans; `lane init --no-plan-start` undoes it.
  About 2027-01-02, compare the gate's real prompts with the forecast (262 asks on 82 of 690 plans in 30 days; `hooks/improver_collect.py` counts starts, clicks and gate prompts).
- The Tray (the shared board; away work folded in): `~/scratch/session-panel/TRAY-PRS.md`, private. In: #264 (store, plugin, switch), #268 (the pane) and #269 (the CLAUDE.md rule, skill and hook texts, `lane asks`), #275 (first-day fixes, stopped lanes in the lead's box, minimize on the left edge); PR 3 is lane tray-window (Hayden, 2026-12-26), which moves the store to schema 3. On in dotclaude only (Asks), docs/tray.md. Unproven: a question dialog with a real model, the width fix on a real tmux 3.8, exact colours on his phone and usual tabs. It ran on a Mac on 2026-12-26. On his Mac some icons were boxed question marks (2026-12-26): iTerm2 takes the icon font from the default profile, so mac/profile.js stays as it is (his pick, mac-setup's report); `icons = "plain"` in tray.toml is the way round it.
- Image previews in tmux: deferred (Hayden, 2026-12-26; lane image-preview closed, no commits). A mod's picture draws in iTerm2 inside tmux, but with debris, text leaking between tabs and an iTerm2 prompt per picture, and a mod can't change that. Look again when Claude Code's changelog adds iTerm2 under tmux, or when he tries Ghostty (untested); `artifacts/probe/look.py` in its `_closed` record reruns the test. Also from #262: a paste over mosh is untested.
- Reposition the project: no spec. Click a file path in a tmux pane to show it in Explorer or Finder: not researched. exam-prep hubs on Hayden's own domain: future; subdomain, access and migration are his calls.
- Several Claude accounts on one machine: his fork; first fix the custom `CLAUDE_CONFIG_DIR`
  breaking the hook layer.
- A per-lane data dir or database name in `lane new` (his pick).
- A check for em dashes and typed Claude credits in commits and PR text, only for models below Opus
  (Hayden, 2026-12-22, dropped from instr-fixes): build it only if the tier trial shows slips.
- Try T3 Code as a session UI; model and effort routing (interview paused); a pointer skill for the product-research library.
- Parked: demo-av PR 3 (last); `deck-production` S2 onward; the delegation post to Medium (his read).

**Lane CLI**
- An install hold reaches every repo's sessions (keep holds short, or let the guard accept the holder).
- A hung lock holder keeps the machine locks: no stall detection.
- `lane done` loops on a quick lane (workaround `sleep 6; lane note ...`); refuses on macOS's
  transient `sleep`s; another close-path gap needs Hayden's design call (private rows).
- #260 (the push guard keeps the lead branch's unpushed commits out of public repos): the Mac's `--push-ok` is unchecked, and a `Lead branch:` line without backquotes (Sapphire's) can't be read by the guard or `lane`. Its denylist scan reads git's `index` lines too, so a blob hash can match a short entry (false hit on tray-plumbing's 3b97ba5, 2026-12-25).
- `lane trial`: can't tell a lane's own new failure from main's; can't name a node 26 failure;
  turns baselines red without `--trial-link node_modules`; exits 0 on it, since the baseline holds the lane's branch (twice, 2026-12-30): read `SUITES exit 0` too.
- A lane can install out of merge order (a machine-readable merge order). A lane id that holds `push` as a whole word makes every sandbox-off git command naming its path ask as a push: `lane new` and `adopt` should refuse it (2026-12-28; the guard was run on it).
- `lane park` at a plan-approval dialog may read `waiting` (check on a live lane).
- `lane addr lead` across devices names a row that may not exist; a lead's `/pass` successor isn't healed until a bare `lane lead`. On macOS `pass-respawn --cancel` refuses its own live waiter: after the Homebrew re-exec, is_pass_respawn takes the value of `-X` for the script's name (seen by mac-setup 2026-12-27; cause read in the code, not run).
- `lane new --private-fix` on a private repo: warn or refuse (his yes).
- `lane new --reuse-branch` with no local branch starts from origin/main; graft-file hint noise.
- Structured `Keep open`; a server jail for `lane serve` (closes DS1, H1, N1 to N3).
- handoff-check can't excuse a leftover dir by name. (An empty `.lane-next` counts as gone since #277, Hayden's pick.)
- Lanes mark ready before the install and smoke from the branch: nothing checks it.
- excluded-guard: refuses from `.lane-next/tree`; `ed-pull` in a nested exam-prep hub; an
  over-matched quoted head in an agent worktree; follow-ups GF1. Its wrapper in settings.json prints one text for missing, failed and timed out: name the cause by exit status, then measure the guard under load before touching its 4 s limit (one approved push was refused so, 2026-12-28).
- `hooks/session-title.sh` overwrites a `/rename` (sent to two-machine; not picked).
- Timed runs sent to the idle machine (two-machine item 5, design only).
- 76 agent worktrees left (122 removed 2026-12-21): 67 with commits not matched to main, 8 dirty, 1 with notes. Stale worktree admin dirs come back: leave them.
- #258 (the record mirror copies only what changed): from 2026-12-31 run `improver_collect.py compare --at 2026-12-23`; its case-only rename is untested on a Mac. #257 (installed that day): on 2027-01-22 the same compare for refused:ask-check and refused:handoff-gate; if ask-check hasn't dropped, propose taking its item 6 wording out.

**Guards and security** (detail private: sandbox-audit FINDINGS)
- Design-audit fixes still open: DA12 (rest), DA13, DA4, DA2, DA14, DA8, DA9, DA6, DA3, DA5.
- Sweep fixes still open: SW10, SW2, SW6, SW9, SW5 (narrowed); every open row was rechecked on 2026-12-26 (lane guard-inputs, FINDINGS "Open rows rechecked").
- OG3, and GI3, GI8, GI9, GI12, GI14, GI21 (low, no lane; #274 closed the other guard rows but small rests of GI15, GI16, GI19); CJ1 (a read deny names one exact path); AWS gap check A1 to A10: open are A5, A6, A7, A9, A10, narrowed A1 to A3.
- setup's deny-coverage asks for `Edit(~/.cache/thumbnails/**)` in settings.machine.json (2026-12-30).
- MCP reads run only on general-purpose: give a read-only role the listed MCP read tools.
- Secret-name follow-ups from lane env-names; the Codex exemption probe (no subscription).
- Connector sends (email, chat, tickets) have only auto mode's classifier; `npm dist-tags rm` and wrangler kv or r2
  writes with `--local false` still pass the outward guard (ask-deny, #253).
- The git backup guard, split from ask-deny (2026-12-22) after four reviews with majors: rethink it as a
  snapshot of all uncommitted work before any lossy git command (branch feat/git-backup-guard, findings in ask-deny's `_closed` record); then CLAUDE.md's reset rule can cite it.
- (lane small-guards) overwrite_guard.py reads `>&2026-12-21` (digits and dashes) as an fd copy, so that overwrite passes; the
  three guards' fail-closed paths have not run on a Mac (guards-closed, 2026-12-22).
- bin/chrome-bg:1950 reads the supervisor log with splitlines(), so a U+2028 in a line can
  forge a line its judge reads (chrome-timing's review, 2026-12-19); fix: split on \n only.

**Tests and flakes**
- tests/deck_production fails 26 tests in the sandbox, on main too: full Chrome can't open its socket; set DECKKIT_ENV_CHROME to chrome-headless-shell.
- Mocks built before #270 (lane mocks-storage, 2026-12-26) keep the old shell: on a busy machine a mock opened from disk can lose its picks (11 of 300 opens under load, 0 of 300 since). Untested in Chrome with a window. The template's layout check takes 13.1 s, past Hayden's 12.5 s bound (12.9 s before #270).
- Timing under load: six tests with thin limits fixed by lane false-alarms (#271); its record has the margin of all 58 wall-clock asserts.
- (lane canary-fix) The delegation quick canary has been red on most versions since 2.1.302 through faults of its own, so it warns of nothing until that lane merges; neither text it misses is a real change (one is held as UTF-16, the SessionStart source list is compiled). Seen there, not built: the session-start line names only the first failed check; canary.json keeps no history; a present string proves little. Last full canary: 2.1.296; two due.toml items due since 2026-11-02.
- setup.sh prints `SessionEnd ... Hook cancelled` after each `claude plugin install` (harmless).
- bwrap can't start in the Bash sandbox: about 6 tests/practices tests skip (known).
- ask-check held one AskUserQuestion twice on the Mac.
- tests/setup on the Mac: the failures of 2026-12-26 are fixed in #278. No full run there on its final commit; `bin/chrome-bg` and `chrome-time ab` stay WSL only, so two tests skip.
- (lane small-guards) setup.sh ignores its arguments, so `./setup.sh --help` starts an install (met by mac-setup, 2026-12-27; read in the code). setup-tmux.sh refuses unknown ones: do the same.
- handoff-check's leftovers() `git status --porcelain` in a partial clone with a staged rename: may
  lazy-fetch sandbox-off (no GIT_NO_LAZY_FETCH, GIT_ALLOW_PROTOCOL=none); unconfirmed (#247 review).
- A number as the lanes config's base crashes `lane` (base_ref) and hooks/ask_check.py:335 (read in
  the code, not run; hand edit only).
- tests/delegation's Inventory test fails on the Mac on Claude Code's `accept-program` (green on the
  PC; Mac lane mac-tests, 2026-12-19): check the Mac's `claude --help` against command_inventory.py.

**Skills and UI**
- Hover gate on a degraded browser: frontend-motion still gates on `(hover: hover)`.
- A tab stays green while an approved command runs.
- admin-work (#280): the starter's paste is 12,446 bytes, over the 12,000 a remote terminal copies, so over ssh most jobs go by file: make it smaller. Its key prompt is untried in Hayden's own terminals.
- From instr-fixes' prompt audits (2026-12-22, its archived `audit-*.txt`): frontend-motion and
  frontend-ui-discipline disagree on the hover query; handoff's "high" memory bar against CLAUDE.md's
  "moderate"; ui-bank-authenticity-review names the retired writing-voice; dated text in sourced's agents.
- Practices: the push and ready checks judge every commit, so a later commit clears no finding and a resend passes; the deny texts say so now (lane false-alarms). Clearing fixed findings: decided against (Hayden, 2026-12-26), six reviews each found a major fault. Leftovers (closed record's `leftovers.md`), dependency lifecycle,
  cloudflare/security-audit-skill; research-discipline's second-lane bar additions.
- tmux 3.8: test-build, then drop the row-0 menu rule if it fixes the clip.
- gh-asks' CLAUDE.md line: one gh read per Bash call, `gh pr checks --watch` for waits.
- New-device parity: only a `shell/` snippet left, if a second device comes.

## Blocked
- Codex: a 400 on the ChatGPT login for astra, and since 2026-12-30 seen for sol and terra too, so `codex-delegate` runs nothing; rerun the probe once Hayden's plan is back. It should name that cause.
- Other machines: `git pull` then `./setup.sh` outside the sandbox, settings copied and diffed.
- Watch: `context-watch.err`, `overwrite-guard.log`, `delete-guard.log`; `ls -la
  ~/.claude/CLAUDE.md` after each reinstall; MEMORY.md line length.
