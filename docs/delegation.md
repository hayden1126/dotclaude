# Delegation hardening

Delegated agents drifted out of scope and seemed to stall. This is the design that fixes it, what
ships, and what comes next. The skill that operators follow is `skills/delegation/SKILL.md`. This
doc holds the reasoning and the verified facts behind it.

## Principle and evidence

Prose covers purpose and judgment. Enforcement covers authority, acceptance and liveness. Scope is
**coarse**: an agent's reach comes from its role (its tools), its working directory and the
session's sandbox, and never from parsing its brief. Hook input identifies an agent only by
`agent_id` and `agent_type`, so a hook could not read a per-task scope even if we wanted it to.

The 2026-09-29 evaluation covered 384 agents over 10 days. Its data stays local in
`~/scratch/delegation-eval/` and is not in git, because it names agent IDs from other projects. It
found:
- **Drift:** 12 drift or instruction-violation cases. Every one was an agent given a scope in prose
  while it held full Bash.
- **"Stalls":** these were long, silent teammate turns (10 of 118 teammates went over 30 minutes), not
  lost reports. Ordinary subagents lost 1 report in 266.
- **general-purpose:** 118 general-purpose subagents ran. 47 edited files, 43 to 50 more
  ran mutating shell commands (depending on what counts as mutating), and fewer than a quarter only
  read. All 5 that misbehaved had read-only briefs, and 4 of them were reviews or audits.
  Counting teammates by the role they were spawned as, 11 of the 12 drift cases were
  general-purpose agents. The twelfth was the built-in Explore, which also keeps Bash.
  (Recomputed from the eval's extract on 2026-10-01.)

## Layers

Each layer covers what the others can't.

1. **The Bash sandbox** is Claude Code's own: session-wide, OS-enforced, and for Bash only.
   - It confines Bash writes to the session repo, the Claude temp dir and the declared caches.
   - It hides credentials.
   - It filters the network by hostname.
   - It binds a command whatever form it takes: an alias, a script, a Makefile or `eval`.
2. **The subagent policy hook** is PreToolUse `*`, and it runs only when `agent_id` is present.
   - It denies leaving the sandbox.
   - It polices the file and MCP tools, which the sandbox never sees.
   - It applies each role's rules, and says why, with an intent.
   - It stops an agent that runs past its role's time budget, after the ledger hook has nudged
     it ("Deadline (A2)").
   - It catches the obvious forms; layer 1 catches the rest.
3. **The report check** covers acceptance. It sends a malformed report from one of our roles back
   to the agent, and any subagent's report that comes while one of its own background commands
   still runs, at most twice between them ("Early reports (the wait check)").
4. **Observation.**
   - The ledger records every start, stop, denial and deadline nudge, and the exclusions that
     keep probes out of `audit --monthly`.
   - `audit` flags a hook that stopped seeing agents, and a writer run that coincided with a
     change in the main checkout or in the parent session's own checkout (a lane). It checks
     each activation, so a resumed writer's earlier escape still shows.
   - `sandbox-denials` lists what the sandbox refused.
   - The canary re-verifies all of this on a new Claude Code version, and a SessionStart check
     runs the cheap checks itself and reminds Hayden of the rest ("Stage 3", A4 and A5).
5. **The watch guard** covers the main thread's liveness. A Stop hook blocks a turn's end once
   when a long wait has lapsed, a watched job ended unnoticed, a watch was adopted after a
   `/clear` or a crash, or a background command was killed at its time limit, and once more
   for the end or the failure of the detached waiter it starts when a lapse is acknowledged
   ("Long waits (the watch guard)").

| Actor | Sandbox | Policy hook | Report check |
|---|---|---|---|
| Main thread (including `--agent`) | on, with the escape through the normal permission flow | not applied (the settings command exits before Python unless the payload's text contains `"agent_id"`; Python then exits at once) | n/a |
| Explore, reviewer | n/a (no Bash) | credential-read and MCP rules | yes |
| researcher | on, no escape | Bash **allowlist**; credential and MCP rules | yes |
| writer | on, no escape | default rules; root = `worktreePath` | yes |
| general-purpose, forks, Plan, plugin and Workflow agents | on, no escape | default rules; root = the project directory | the wait check only (their reports aren't JSON-bound) |
| in-process teammates | on, no escape | their role's rules (meta.json `customAgentType`), else the default rules | no (their stops fire per message) |

## What ships

| Piece | File | Enforces or persuades |
|---|---|---|
| `Explore`, overriding the built-in | `agents/Explore.md` | Enforces: Read, Grep, Glob, WebFetch and WebSearch only, on sonnet, CLAUDE.md skipped. The built-in keeps Bash and asks for read-only in prose only |
| `researcher` | `agents/researcher.md` | Enforces: its Bash runs on the policy's read-only allowlist |
| `reviewer` | `agents/reviewer.md` | Enforces: Read, Grep and Glob only |
| `writer` | `agents/writer.md` | Enforces: `isolation: worktree`, no Agent tool, and the policy's worktree root |
| Spawn guard | `hooks/agent-spawn-guard.sh`, `skills/delegation/scripts/agent-spawn-guard` | Enforces: denies a `writer` spawn without `isolation` on the call, and a named spawn without the `team-` prefix. Fails closed |
| Sandbox | `settings.json` `sandbox` | Enforces (OS): the write roots, `denyRead` (the credential barrier, plus tool tokens and shell history), `denyWrite` (the enforcement sources, and the repo files that run outside the sandbox: `statusline/`, `notify-toast.ps1`, `chrome-debug.ps1`, `chrome-bg.ps1` (`bin/chrome-bg` runs it on every start), `codex/`, `tmux/`, `bin/`, `setup-tmux.sh`, `tests/` (the canary runs it), and `setup.sh` with the scripts and lists it installs from; installed from a lane, that checkout's copies too), and the network allowlist. Each of those repo paths has an Edit deny rule beside its `denyWrite` line, and an install from a lane adds that checkout's copies of both (`merge-settings.py --checkout`), so the Edit and Write tools can't change live code before review; the `denyWrite` lines stay because `pass-respawn` reads only them. The home PATH and install dirs an excluded command resolves through are Edit deny rules in `permissions.deny` instead, which Claude Code also merges into the sandbox and which bind the Edit and Write tools too (see "The excluded-command guard"). A sandboxed `git switch` or `merge` that touches a `denyWrite` file fails; `git pull` already runs outside. `failIfUnavailable`, and `autoAllowBashIfSandboxed: false`, so Hayden's prompts stay as they were |
| Excluded-command guard | `hooks/excluded-guard.sh`, `hooks/excluded_guard.py`, a `Bash` entry in `settings.json` (timeout 5) | Enforces on every thread: an excluded command runs only when its cwd resolves to the project's own repository, the other git config it reads and every PATH dir and file its head resolves through are write-protected, and `claude` or `codex` runs from the project root, and a git push forces only in the one pinned lease form ("Force pushes" below). See "The excluded-command guard" below. Fails closed for excluded heads |
| Protected-path git guard | `hooks/git-protected-guard.sh`, `hooks/git_protected_guard.py`, a `Bash` entry in `settings.json` (timeout 5) | Enforces on every thread: a sandboxed switch, checkout, reset, merge, rebase, cherry-pick, revert, am, stash, restore or bisect that would rewrite a path the sandbox keeps read-only is refused before it half-applies, and a sandboxed pull is refused for a bare `git pull`. See "The protected-path git guard" below. Fails closed for those subcommands |
| Outward guard | `hooks/outward-guard.sh`, `hooks/outward_guard.py`, a `Bash` entry in `settings.json` (timeout 5) | Enforces on every thread: a deploy or a write to a remote database asks, publishing a package and running a password manager's tool are refused. Fails closed to an ask |
| Plan-start gate | `hooks/plan-start.sh`, `hooks/plan_start.py`, a `Bash\|Monitor\|Agent\|mcp__.*\|Artifact\|RemoteTrigger\|SendToProject` entry in `settings.json` (timeout 5) | Enforces on every thread, only while a session runs a plan that a hook started and Hayden has typed nothing since: a call that visibly writes outside this PC asks. See docs/lanes.md, "Plans that start without a click". Fails closed to an ask |
| Excluded-command check | `hooks/excluded-check.sh` (`excluded_guard.py --session`), a SessionStart entry in `settings.json` (timeout 5) | Observes: what the guard would refuse from the session's project and PATH, shown once per change in its findings. Fails open |
| Subagent policy | `hooks/subagent-policy.sh`, `skills/delegation/scripts/subagent-policy`, `skills/delegation/policy.toml` | Enforces: see "Subagent policy" below. Fails closed for the tools it polices |
| Report check | `hooks/report-check.sh`, `skills/delegation/scripts/report-check` | Enforces acceptance: a schema-invalid report from one of our roles, or any subagent's report while one of its own background commands runs, is sent back twice at most between them; a handback (auto mode) let through while a command runs carries a note naming it. Fails open |
| Ledger | `hooks/delegation-ledger.sh`, `skills/delegation/scripts/delegation-ledger`, `skills/delegation/liveness.toml` | Observes: start and stop rows (`agent_type` is the resolved role; a teammate adds `name` and `teammate`), `report_ok`, denial rows, the main-checkout hash for a worktree agent (and the lane's, when the parent session runs in one); the per-agent liveness index (`agents/<id>.json`); `open` (the tool in flight and since when, thresholds in `liveness.toml`); `watch` (one line per live delegation, and a token like `2▶ 1⚠` for the tmux bar); `audit` (`--monthly` adds a month of usage for retuning, and `exclude` keeps probes out of it); `sandbox-denials`. Persuades: the deadline nudge, one PostToolUse `additionalContext` per activation past the role's `nudge_min`, and a `nudge` row. Fails open |
| Canary and due checks | `hooks/delegation-due.sh`, `skills/delegation/scripts/delegation_checks.py`, `skills/delegation/due.toml` | Observes: `delegation-ledger canary` re-verifies enforcement on this Claude Code version; `due` runs the cheap checks at session start (the quick tier includes a run of the installed watch-guard shim) and shows Hayden what needs their attention, including the watch nudges: unresolved watches whose waiter's exit reaches nobody, and watches that ended while no Claude process listened. Fails open |
| Public GitHub client | `skills/delegation/scripts/gh-public` | GET-only access to api.github.com for delegated agents, optionally with a public-read token |
| Brief and report | `skills/delegation/BRIEF.md`, `report.schema.json` | Persuades (the brief); checks (the schema) |
| Codex wrapper | `skills/delegation/scripts/codex-delegate` | Enforces: model gate, sandbox, memory cap (via systemd-run when available, otherwise a warning; on macOS none and no warning), timeout, schema, and a recursive model audit. Records its own watch, with itself as the waiter, and exits 75 at `--max-wait`, before the Bash cap. Runs Codex under a detached supervisor, double-forked out of its own process tree, so a killed wrapper leaves Codex running; `cancel` stops a run on purpose |
| Waiter | `delegation-ledger wait` | Enforces liveness: records a watch, polls it with a heartbeat, and exits before the Bash cap with the exact re-arm line. Refuses to run sandboxed. With `--detached`, the waiter the watch guard starts when it acknowledges a lapse: up to a day, its end said at a later stop |
| Watch guard | `hooks/watch-guard.sh`, `skills/delegation/scripts/watch-guard`, a `Stop` entry in `settings.json` (timeout 5) | Enforces liveness on the main thread: blocks a stop once per lapsed watch, once per job that ended unnoticed, once per adoption (after a `/clear` or a crash), once per command killed at its time limit, and once for a detached waiter's end or failure. Acknowledging a lapse, it starts that detached waiter. Fails open |
| Re-arm allow rule | `settings.json` `permissions.allow`: `Bash(delegation-ledger wait *)` | A re-arm never stops at a permission prompt |
| `worktree.baseRef: "head"` | `settings.json` | A writer's worktree branches from the current branch, not from `main` |
| `teammateMode: "in-process"` | `settings.json` | Pins the default: split-pane teammates are separate processes whose hook input has no `agent_id`, so the policy would never see them |

### The review gate

Where the work plans an independent review, the gate stays closed until one has run. If no
reviewer can run (a denied spawn, a deadline stop with the diff unread), the lane records
`BLOCKED: independent review` in its Asks for Hayden and doesn't mark the PR ready until Hayden waives
it. The author's own session doesn't count, and green tests aren't a review: they check what the
author thought of. A one-sentence fast-track change has no review step, so it is exempt.

A finding carries its own proof. A reviewer has no shell, so a runtime claim names a read-only
command or an existing test that settles it, and the caller runs that before acting. The caller
reads it first: the main thread isn't policed, and a reviewer's command may come from hostile text
it read, so an unread command would give a no-shell role a route to execution. A static claim quotes
the lines. We didn't make
a command mandatory: doc reviews and races no quick command triggers would lose real findings
(Hayden, 2026-11-04). The rule and the gate come from pstack-claude, and the finding format from
ponytail (github.com/dietrichgebert/ponytail), both MIT, rewritten here; neither is installed.

### Subagent policy

The rules live in `policy.toml`; the script only interprets them.

**Gate.**
- The settings command exits 0 unless the input's text contains `"agent_id"`. A main-thread call
  whose payload happens to mention it starts Python, which checks the real field and exits at once.
- Otherwise it runs `timeout 8 bash …/subagent-policy.sh || exit 2`, so a missing link, a crash or
  a hang blocks the call.
- Inside the script, a 5-second alarm denies before Claude Code's own hook timeout would let the
  call through.
- An exception denies a policed tool (shell, file, MCP), but allows a handback or a message, so a
  policy bug can't swallow a report.

**The sandbox must be on.** The hook merges the user, project, local and managed settings files, and
gives a delegated agent no Bash unless `sandbox.enabled` and `failIfUnavailable` are both true. A
repo that turns the sandbox off loses subagent Bash; the policy still applies.

**Default rules** (every delegated agent), each with a cc-safety-net intent:
- **The deadline,** checked first: past the role's `stop_min` for this activation, every tool
  except the report path (SubagentHandback, SendMessage, ToolSearch) is stop_and_explain
  ("Deadline (A2)").
- **The sandbox escape:** any truthy input key matching `/sandbox/i` is hard_stop.
- **Excluded commands:** an `excludedCommands` match is manual_only. The list is read live from the
  trusted tiers, as Claude Code reads it. What the baseline excludes, and why, is the inventory in
  `tests/delegation/command_inventory.py`.
- **Parsing:**
  - The command is parsed with Parable, and every simple command is walked (lists, pipes,
    subshells, `$( )`, backticks, control flow).
  - A parse error is stop_and_explain, which also catches zsh glob qualifiers. `${(…)`, `$~` and
    `=(…)` are denied explicitly, read through line continuations, except where zsh takes the
    text literally: `${(…)` and `$~` in single quotes or a quoted heredoc body, and `=(…)` there,
    in double quotes, or mid-word (zsh reads it only where the `=` opens a word, so `x=(a b)`
    passes). A left-to-right scan marks that literal text and stops at anything it doesn't model
    (`$'…'`, `$( )`, `${ }`, backticks, `<( )`, `(( ))`, an unclosed quote or heredoc), so
    nothing after the stop is let through; heredocs count only when Parable reads them the same.
  - **sed** is read the way GNU sed 4.9 reads it: its options as getopt does, its script as
    sed's compiler does (bracket expressions, the s delimiter, text to the end of the line for
    a/i/c and file names). An `e` command or `s///e` flag is denied; `w`/`W` files, and with `-i`
    each file and its backup, are write targets. `-f` and a script sed would refuse are denied as
    unchecked. When a `$var` or a glob is among the arguments, the policy can't read the script, so
    it requires sed's own `--sandbox` (sed then refuses every `e`, `r` and `w`) and that each
    dynamic word be a quoted `-e` value or a file after `--`; a glob or an unquoted expansion before
    `--` is refused, since it could expand to an option the policy can't check. A `~` in a `w` name
    or `-i` suffix is literal, the way sed reads it, not `$HOME`.
  - Wrappers are peeled: `env`, `command`, `exec`, `time`, `timeout`, `nice`, `nohup`, `stdbuf`,
    `ionice`, `xargs`, `watch`, `flock`, `find -exec`, `bash`/`sh`/`zsh -c` (recursively), and `eval`
    with a static argument. Each wrapper's options are read from its own table, the way the
    wrapper reads them, and an option outside it is refused, so a value can't be mistaken for
    the command. `time` keeps only the shell keyword's `-p` (GNU time's `-o` writes a file).
    `watch` (without `-x`) and `flock -c` run their words through `sh -c`, so that text is
    checked like `eval`'s. `xargs -I` makes every word holding its replace string dynamic, and
    `flock`'s lock file is a write target. `env -C` moves the directory its command's checks
    resolve against, under `cd`'s rules (the last `-C` wins, from where env starts).
  - A shell's options are read the way bash and zsh read them: `-o`/`-O` take the next word,
    `-c` makes the first word after the options the script, and a long option outside a short
    list (`--norc`, `--noprofile`, `--login`, `--posix` and similar) is refused.
  - Text a shell parses again (`eval`, `sh -c`, `watch`, `flock -c`, a `trap` handler) must be
    literal: a brace or glob word there is refused like a variable, since it expands before the
    text is parsed again.
  - `~user`, `~+` and `~-` are dynamic (zsh reads `~name` from a variable holding a path before
    it looks up the user), and so are `$HOME:h` and `$HOME[1]`. Once a command sets or unsets
    HOME anywhere (`env -i` and `env -u HOME` included), `~` and `$HOME` are dynamic throughout it.
  - A shell's `-s` (commands from stdin), or `-o stdin`/`-o shin_stdin`, is refused like `… | sh`.
    `-oNAME` takes the rest of its word and a bare `-o` the next one; bash's `-O` takes the next
    word, and zsh's is a flag. `zsh5`, `ksh93`, `mksh` and `rbash` are read as shells too.
  - A shell reading stdin (`… | sh`) and `source` (except `*/bin/activate`) are denied.
- **Command words** must resolve on PATH, be a path to an executable, or be a builtin. That denies
  oh-my-zsh aliases (`gp` = `git push`) and shell functions, and zsh `=git`.
- **Environment:** `GIT_*`, `LD_*`, `BASH_ENV`, `PAGER` and similar prefixes are denied (except
  `GIT_PAGER=cat`), and so is `git -c`. `WGETRC`, `CURL_HOME`, `WGET_ASKPASS` and `SSH_ASKPASS`
  are refused anywhere in a command, not only where they are assigned.
- **git:**
  - reset, rebase, revert and clean are denied;
  - so are a checkout or switch that discards, restore without `--staged`, and branch or tag
    deletion;
  - so are stash drop/clear/pop, worktree changes, remote and config writes, and reflog or
    update-ref deletion;
  - so are `--no-verify`, `--output`, `--ext-diff` and `--upload-pack` (also as any unique
    prefix, the way git reads them) and the `ext::` transport;
  - an unknown subcommand is denied, which catches git aliases.
- **HTTP:** curl and wget are GET or HEAD only, and send no data. wget also refuses `-e`,
  `--config` and `--use-askpass`, since a wgetrc command can set a method or run a program.
- **rm:** `-r` outside the root, allowWrite and temp is denied; so are a dynamic or glob target of
  `-r`, git metadata, and `/` or home.
- **MCP:** only the read tools listed in `[mcp]`. A new MCP tool fails closed until it is listed.
  A machine-local overlay adds reads this public repo must not name, such as a private server's:
  - It lives at `/etc/dotclaude/policy.local.toml`, outside git. The hook reads it only when a
    call misses the `[mcp]` list.
  - It may hold only `[mcp] read_tools`, for example
    `read_tools = ["mcp__example__get_page", "mcp__example__list_*"]`, matched as fnmatch globs
    the way `[mcp]` is. Each entry is `mcp__<server>__<tool>`, spelled in letters, digits, `_`,
    `.`, `-` and the one wildcard `*`, and its tool part starts with a literal character other
    than `_`, as every `[mcp]` entry does (`get_*`). A tool part that starts with `*` matches
    every tool on that server, its write tools too, and `mcp__srv___*` is `*` on a server named
    `srv_`. `?` and bracket sets are refused because fnmatch can read them as a separator or a
    wildcard that a text check misses: `mcp__example_[__]*` is `mcp__example__*` to fnmatch.
    A literal start still allows a broad glob such as `g*`, so list exact names where you can.
  - Known limit: Claude Code joins server and tool with `__` and turns punctuation into `_`, so
    a server named `a (beta)` has tools named `mcp__a__beta__...`, and `mcp__a__b*` matches all
    of them. No spelling rule tells the two apart. Glob only a server whose name no other
    server's name extends, or list exact names.
  - It counts only when root owns the file and every directory above it, and none of them is
    writable by group or others. The hook checks the open file's resolved path, so a symlink
    into a directory someone else owns is ignored. Ownership, not the sandbox, is the guard: a
    sandbox-off Bash call runs as Hayden, and the kernel refuses it a write to `/etc`.
  - The path is fixed, with no override: a user can mount a filesystem (FUSE) that reports root
    as the owner of anything, so only a path a user can't mount over is safe to trust.
    `$DELEGATION_NO_OVERLAY` switches the overlay off, which only narrows; the tests set it so
    a subprocess never reads the real file.
  - Inside the sandbox root shows as uid 65534, so a sandboxed `delegation-ledger audit` (a
    piped one, say) warns that the file isn't root-owned. The hook and a bare audit run outside.
  - Anything else makes the whole file add nothing, so it never widens past `policy.toml`: a
    file root doesn't own, a stray key, a bad entry, TOML that won't parse, a file over 64 KiB
    or one that isn't a regular file. A missing or empty file is a no-op.
  - A denial names both lists, and says when the overlay was ignored and why.
    `delegation-ledger audit` lists its entries (`info`), or says why it was ignored (`WARN`,
    which exits 1).
  - Install it from a terminal, not a `!` line in a session, since sudo needs a tty:
    `sudo install -d -o root -g root -m 755 /etc/dotclaude && sudo install -o root -g root -m
    644 <file> /etc/dotclaude/policy.local.toml`.
- **Protected writes:** file tools and literal Bash targets are realpath-resolved, so symlinks count.
  The protected paths are:
  - `~/.claude`, the project's `.claude` (except `.claude/worktrees`) and `.mcp.json`;
  - at the agent's root, the other names the sandbox mounts read-only there (measured
    2026-12-05): `.gitmodules`, `.gitconfig`, `.bashrc`, `.bash_profile`, `.profile`, `.zshrc`,
    `.zprofile`, `.ripgreprc`, `.idea` and `.vscode`. A Write could otherwise set a submodule
    URL or a task that runs on folder open. The same list (`root_write_denied`) is the git
    guard's read-only names ("The protected-path git guard" below);
  - git hooks and config;
  - shell rc files and other tools' startup files;
  - what unsandboxed code runs or trusts in home: `~/.local`, `~/.config`, tool dirs such as
    `~/.cargo` and `~/.npm`, named dirs in `~/.cache` and credentials (`write_denied` in
    `policy.toml` lists them all; the same paths are Edit denies in `settings.json`, which adds a
    few patterns);
  - the live enforcement sources in `~/dotclaude`;
  - the ledger and the liveness index (`~/.local/state/dotclaude`), so an agent can't reset its
    own deadline clock.
- **Credential reads:** Read, Grep and Glob on the credential paths are denied (hard_stop), because
  those tools run outside the sandbox. The paths include `~/.secrets.env` and all of `/proc`: a
  file tool runs in Claude Code's own process, so `/proc/self/environ` is its whole environment
  (a live probe read it through Grep).
- **Credential searches:** a Grep rooted above an existing credential path (`~`, `~/.config`, `/`)
  is denied (scope_down). Grep searches hidden files recursively, so `Grep ghp_ ~` would read
  `~/.config/gh/hosts.yml`. Glob only lists names, so it isn't checked.

**Writer:**
- Its root is `meta.json`'s `worktreePath`, falling back to a cwd under `.claude/worktrees/`.
  Otherwise it is denied. A meta.json that exists but won't read as a JSON object (junk, or
  nested too deep for Python's json) denies every policed tool; a missing or empty one doesn't.
- File-tool writes must stay inside the worktree or temp.
- `cd` and `git -C` outside the worktree and temp are denied.
- Literal Bash write targets outside the worktree are denied in the main checkout, and in the
  parent session's own checkout when that is somewhere else (a lane, a sibling worktree). The
  policy looks that checkout up in the parent's sessions file ("Verified facts the design rests
  on"), and only when a target needs it. Elsewhere the sandbox decides. Temp always wins, so a
  checkout under a temp root (`/tmp/claude-<uid>`) is not held: a live probe on 2026-10-11 with
  its lane under the scratchpad got out, and the same probe with the lane under `~/scratch` was
  denied. Real lanes live beside the main checkout.
- Reads of the main checkout and the lane stay allowed.

**Researcher:** an allowlist.
- **Allowed:**
  - coreutils readers;
  - grep, rg and find without their exec, write or filter flags;
  - jq, sed without `-i`, `e` or `w` (and not with a glob or brace word, which could hide them);
    sort, uniq, diff;
  - a program with a write or run rule (grep, rg, find, fd, sort, tree, file, yq, date, xxd, uniq,
    curl, wget and git) takes literal words only: a glob, brace, variable or substitution, or
    words xargs adds, could expand to an option or output file the rules never read, so each is
    refused, even after `--`. sed keeps its own reader, described above;
  - read-only git and its list forms;
  - curl GET, and `wget -O-` to stdout without `-o`, `-a`, `-r`, `-m`, `-P`, `-b` or another
    file-writing flag;
  - `gh-public`;
  - `git clone` of an https URL into the Claude temp dir;
  - `<program> --version|--help`.
- **Redirects** go only to `/dev/null`, `/dev/stdout` or `/dev/stderr`.
- **No interpreters.**

### Public GitHub for delegated agents (the credential barrier)

git authenticates through `gh auth git-credential` over HTTPS, and its token lives in
`~/.config/gh`. The sandbox's `denyRead` hides that directory. So nothing inside the sandbox can
authenticate to GitHub, whatever form the command takes: an alias, a Makefile or a test script.

The main thread's git network commands and `gh`'s allowed families (README, permissions) are in
`excludedCommands`. They run unsandboxed
through the normal permission flow, as they did before. Delegated agents are denied every excluded
command: the same holds for `delegation-ledger`, the excluded `lane` subcommands,
`pass-respawn` and `ed-pull`, so an agent lists such a step in `blocked_actions`.

For public data:
- `gh-public` (GET only, api.github.com, REST and search);
- `curl`;
- `git clone` over https, which isn't excluded, so it stays sandboxed and credential-less;
- WebFetch.

Code search needs a token. A classic token with **no scopes** at
`~/.config/dotclaude/github-public-token` can read public data only, and it lifts the rate limit
from 60 to 5,000 requests an hour.

### The excluded-command guard

Rule: a command that runs outside the sandbox must not act on anything a sandboxed session can
write. `excludedCommands` takes a command out of the sandbox by its text alone, so the files that
command trusts need their own check. `hooks/excluded-guard.sh` runs on every Bash call, main
thread included, and checks only the ones that match an `excludedCommands` pattern. It matches
more broadly than Claude Code (any line or `;`, `&&`, `||`, `|` or `&` piece, with leading
`VAR=value` words dropped), since a missed match would skip the checks and an extra one only
checks a sandboxed call. Patterns come from the user, managed, project and project-local
settings.

For a match it refuses, naming the path, when:
1. **The git repo is not the project's.** The cwd must resolve to the same common git dir as
   `CLAUDE_PROJECT_DIR`, or to no repo. A nested repo, a planted gitfile or a repo in a temp dir
   has a config the session can write. The cwd must also be its repo's top: from below it, or
   from no repo, the call is refused when a dir git looks in on its way up (to the top, or to
   `/` or a `GIT_CEILING_DIRECTORIES` entry) is writable, since a repo planted there after the
   check would be the one git uses (G-E). The refusal names the top to run from. Path arguments
   and local remote URLs are held to the same rule. A command that is one `lane addr --repo X`
   call alone (no other call, wrapper or substitution) skips the cwd's walk, since with `--repo`
   lane resolves only X's lanes repo and runs no git in the cwd; it still has the rest of rule 1
   judged. The project's own `config` and `hooks/` are trusted, and
   so is `config.worktree` when the cwd's gitdir is the project's own, since Claude Code keeps
   them read-only for the session; another worktree's `config.worktree` is judged when git reads it
   (`extensions.worktreeConfig` on in the common config). That trust
   rests on Claude Code protecting the session's gitfile and its `worktrees/<name>/commondir`,
   not the main `.git/` dir, so the common dir comes from git's real layout: a gitdir with a
   `commondir` file must sit at `<common>/worktrees/<name>` and name that `<common>`, which holds
   no `commondir` itself. Any other layout, in the cwd's repo or the project's, is refused.
   Pointer files (`commondir`, a gitfile, which must start exactly `gitdir: `, and a worktree's
   `gitdir`) are read as git reads them, with only trailing LFs and CRs trimmed. A
   dir counts as a repo when git's `is_git_directory` takes it: a `HEAD` naming `refs/...`
   (after `ref:` and git's own whitespace, which is only space, tab, CR and LF) or an object
   id, and `objects/` and `refs/` (in the dir a `commondir` names, if any). A git
   dir git might look past (a `.git` dir, or a dir with `HEAD` and `refs/`, `objects/` or a
   `commondir`, that fails that check) is refused, at the cwd's walk and at each path git's
   server side tries: git would skip it and use the next repository it finds. A repo's own `<top>/.git` (a gitfile or a
   `.git` hop) is judged along its symlinks like any other file, except at the project's top or
   a worktree top of its common dir (a lane, whose gitfile names `<common>/worktrees/<name>`
   and is named back there): one in a writable dir could be repointed after the check. Rule 1
   judges path arguments too, resolved from the cwd: `pass-respawn -C` (its `-C=<path>`
   spelling, which argparse reads two ways, is refused: use `-C <path>`), `lane adopt PATH`
   (each word after `--` too), and
   a local repository given to `git push`, `fetch`, `pull` or `ls-remote`, a relative one from
   the repo top too, where git opens it. Such a call must spell each word plainly (no
   expansion, glob, quote or space), its redirection targets too, since the guard reads the
   text before the shell rewrites it. A git refspec or option value may also use the revision
   spellings zsh hands on unchanged with the options Claude Code's shell snapshot sets
   (item 10, tested against zsh): `~` and `^` anywhere but a leading `~`, `@{...}` or `^{...}`
   with no `,`, `..` or brace inside, and `%`. A spelling zsh rewrites (`@{a,b}`, `@{1..3}`,
   `~1`) stays refused. The guard finds these calls as zsh splits the command,
   anywhere in it (a later piece, a subshell, a substitution), and refuses a command it can't
   read and a git option before those subcommands. git's words are read as its own option
   parser reads them, from tables of git 2.43's options (`git <sub> -h`, captured in
   `tests/setup/data/git-help/` and tied to the tables by a test that also fails on another git
   version; the tables also hold the options `-h` hides but git parses, fetch's
   `--recurse-submodules-default`, which makes `git fetch --no-rec` ambiguous): the repository is the first positional or `--repo`'s value (every positional with
   `fetch --multiple`), later positionals are refspecs and never paths, and an option the
   tables don't list, or an ambiguous prefix, is refused by name (item 7). A repository word
   that names a remote the config surely defines is judged by its URL (G-D). For `fetch` and
   `pull`, one that names a `remotes.<group>` value is judged by each member in turn, as git
   fetches them, and a member git would read as an option is refused. Any other repository
   word is a local path to git, judged whether it exists or not (G-E, item 8), where git's
   server side looks for it: `<p>/.git`, `<p>`, `<p>.git/.git` and `<p>.git` in that order, the
   first that is a file or a git dir winning. Each is taken as the OS opens it: a `..` after a
   symlink lands beside its target (a relative word's `..` past the repo top or cwd it starts
   from follows git's own cwd). Each that exists is judged along its symlinks and
   as the cwd's repo is (a gitfile's relative gitdir read from the dir of the path git opened,
   not a symlink target's); one that is missing, tried before the first git would take, is
   refused when a sandboxed session could create it. A call naming no repository takes the
   default remote (`branch.<b>.pushRemote` or `remote`, `remote.pushDefault`, else `origin`):
   it is refused unless each such value in the config chain and `origin` name a remote the
   config surely defines, since git reads any other name from a legacy remote file planted
   after the check. Name the remote on the command line or configure it. `lane new`, `lane
   done`, `lane park` and `lane sync-main` run their own fetch of `origin`, so they are refused unless `origin`
   names such a remote too. Each such value that
   names no remote is also judged as a path, as a remote URL is. A `file://` URL with a host part or a
   `%`-escape is refused. An option of those git calls that names a program for git to run, an
   `ext::` remote, a recursion flag that turns recursion on and a `%` in a repository word are
   refused, and
   `delegation-ledger hook` runs only as a hook, never through Bash. A repo whose common git
   dir holds any entry in `remotes/` or `branches/` (legacy remote files, outside the judged
   config) is refused for every excluded call (G-C). Each local-path remote URL in the cwd's
   config, the repo's own trusted config included (`remote.<n>.url` and `pushurl`), is judged
   as a local repository word is, each path git's server side tries included (G-D). A
   `url.<base>.insteadOf` or `pushInsteadOf` whose base is not a network URL with a host is
   refused: git appends the rest of the original URL to the base, so use a network base. Only
   `<scheme>://<host>...` with a scheme other than `file`, or scp-like `[user@]<host>:`, passes;
   an empty base, any `file:` one, an empty host and `ext:` are refused. `git fetch`, `pull` and
   `push`, and `gh pr checkout`, `gh pr merge`, `gh issue develop` and `gh pr create` (which run
   them; gh's built-in aliases `gh pr co` and `gh pr new` too), run git in each submodule's own git dir (G-B). A `gh` call with a
   flag before its first word, or before the subcommand of `gh pr` or `gh issue`, is refused
   unless the flag is `-R` or `--repo` in one of its spellings: gh's parser takes an unknown
   flag's next word as its value (`gh pr -b x checkout` runs `pr checkout`), so put flags
   after the subcommand. A git call whose last
   `--[no-]recurse-submodules` flag (any prefix git takes: pull reads `--rec` as
   `--recurse-submodules`) turns recursion on is refused, one whose last flag turns it off
   passes, and with no flag it is refused unless the effective config has recursion off. For
   fetch the last `fetch.recurseSubmodules` or
   `submodule.recurse` git reads must be false; for pull and `gh pr checkout` (whose
   `git checkout` honours it) `submodule.recurse` too; for push the last
   `push.recurseSubmodules` or `submodule.recurse` (probed with git 2.43: `check`, `on-demand`
   and `only` all run git in the submodule), unset counting as off. The refusal names the key
   and file that turn it on, and says when a switch-off sits in a file git may not read (an
   `includeIf` file), which doesn't count. `gh pr checkout --recurse-submodules` is refused in
   every spelling gh takes but a false `=` value. `./setup.sh` sets
   `fetch.recurseSubmodules false` in the global config on every run and warns when
   `submodule.recurse` is true there, and `lane`'s own fetches pass the flag. In a lanes repo,
   those same calls (`git fetch`, `pull` and `push`, and the `gh` forms that run them) are
   refused while `lanelib.repo_tamper` finds anything in the shared git common dir, naming each
   finding: any lane's sandboxed Bash can write that dir, and git run outside the sandbox writes
   through what it planted (a reflog or `worktrees/` symlink, a `FETCH_HEAD` symlink, which no
   git setting stops it writing, a link under `refs/`) or serves a replace ref's content
   (DA15/DA16, LR3, LR4, LR5, LR6).
   They stay refused until someone finds out who planted it and removes it; an error in the
   check refuses too. `git ls-remote` and gh's other forms write nothing there, and a repo
   without lanes is left alone. The
   other config git reads must be write-protected: the global and XDG files (or
   `GIT_CONFIG_GLOBAL`), `/etc/gitconfig` (or `GIT_CONFIG_SYSTEM`, skipped under
   `GIT_CONFIG_NOSYSTEM`; either variable set but empty names no file, as git reads it), every `include.path` and `includeIf` target (a relative one from the
   dir of the config path git opened, not a symlink target's, and a `..` taken after the
   symlinks before it, as the OS opens the path: `a/link/../x` is beside link's target, not
   `a/x`), and a `core.hooksPath`
   dir and each file in it. Each is followed through its symlinks (each hop and the dir of each
   must be write-protected), and anything that exists there is judged, not only a regular file.
   `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY` and `GIT_ALTERNATE_OBJECT_DIRECTORIES` are refused
   while set, even empty: they move where git takes config or objects from, which the guard
   doesn't model, so unset them for excluded commands. A repo whose install step points `core.hooksPath` into the repo (husky and similar) is
   refused on its first excluded call, `gh` included (it runs git, and `gh pr checkout` runs
   hooks), until an Edit deny rule for that dir is in `settings.machine.json` and `./setup.sh`
   reruns. The refusal names the dir and the rule.
2. **The head resolves through a writable path.** Every PATH dir must be write-protected, not
   only those before the head, since the head's children (git, gh, tmux, the tools claude
   spawns) search PATH too. An empty or relative entry is the cwd. Then the file, each symlink
   hop and the dir of each, and a script's interpreter (`#!/usr/bin/env node` resolves `node`
   the same way).
3. **`claude` or `codex` runs outside the project root.** Both read the cwd's project config.

**Write-protected** is judged machine-wide, because PATH dirs are shared. A path (or, if it is
missing, its nearest existing ancestor, at its target when that ancestor is a symlink) is
writable when it sits under `$HOME`, `/tmp`, `$TMPDIR` or an `allowWrite` entry, no protecting
entry, `~/.claude` or `~/.gitconfig` covers it, and the user owns or can write it or some dir
above it up to that root. Permission bits are not protection: an owner can chmod a dir back,
and a writable parent can rename it. A dir outside every root (`/usr/bin`) is protected.
`~/.gitconfig` counts only as a regular file at that exact path; a symlink there is judged by
its hops and target.

A protecting entry is an Edit deny rule in `permissions.deny`, `Edit(//abs/dir/**)` or
`Edit(~/dir/**)`, covering a dir and everything in it. Claude Code merges an Edit deny rule into
the sandbox's write denials, and its Edit and Write tools refuse the path, so the rule binds
both routes (probed 2026-10-14 on 2.1.299: a sandboxed write under one fails with a read-only
filesystem, and the Write tool is refused). A rule counts only at its own path and only when no
symlink sits along it, `$HOME` included for a `~/` rule, so name a dir's real path. A rule for
one file isn't read: the file's dir must be protected too, and that rule covers the file. A `denyWrite` line binds
sandboxed Bash only, so it protects only inside dotclaude's own checkouts (`~/dotclaude` and the
one the guard runs from), whose hooks run outside the sandbox on every call anyway. Both count
only from user and managed settings, since the machine view stands for every session and other
sessions don't load this project's settings; project settings still add patterns and
`allowWrite` roots. A session rooted in a dir that holds a PATH dir can write that dir, so every
home PATH dir needs an Edit deny rule. The baseline names the stock ones; a machine's own
(Hayden's `~/hq/bin`, `~/sdk/...`) go in its `settings.machine.json` (Hayden, 2026-10-13:
machine-wide over this session's roots; 2026-10-14: Edit deny rules over `denyWrite`). A
sandboxed install into one of them (`bun add -g`, `cargo install`) fails and needs the sandbox
off, as does one into `~/.local/lib` (`npm i -g` with prefix `~/.local`, `pip install --user`),
which is denied because unsandboxed code loads from it.

dotclaude's own guard code has both kinds of entry, in `~/dotclaude` always and in the checkout
that holds the install: fix it in a lane that doesn't hold it (docs/lanes.md, S3).

The cost: no Claude session can edit a protected dir, that repo's own included. Edit one by
hand, or lift the rule: remove it from `settings.machine.json`, run `./setup.sh`, make the edit,
review the diff, restore the rule and run `./setup.sh` again.

It fails closed for excluded heads: an error while checking a match refuses it, so does a match
when `CLAUDE_PROJECT_DIR` is unset, and a missing, failing or slow shim falls back to the settings
command's own check, which blocks a call whose first word (after leading whitespace) is one of
the excluded heads that command lists. A settings file that won't parse makes every call a
candidate, since it may hold a pattern; an empty one holds none, as Claude Code reads it (the
sandbox can leave empty files behind where it mounted over a missing protected file). A call that
matches nothing passes with no output. Denies and unreadable settings files go to
`$XDG_STATE_HOME/dotclaude/excluded-guard.log`.

`python3 -I hooks/excluded_guard.py --scan [ROOT...]` finds a refusal before a call hits it: it
runs rule 2 for each excluded head against each PATH entry on its own, then against the full
PATH as the hook does, and rule 1 from the root of each repo under each root (`~` by default,
four levels down, skipping hidden dirs, `node_modules` and symlinks), with the machine-wide
settings only. Both go on past each refusal as if its rule were in place, so one run lists what
the next would (an interpreter found through another entry included). A repo or entry it can't check is listed as such, and the scan goes on. It never offers
a rule for a write root itself (`~`, say): a file there has to move into a dir a rule can
cover. It prints each refusal once per path with what the path holds now
(each entry's mtime, newest first, and inside a repo whether it matches `HEAD`), so the rule
follows a look, then the whole `settings.machine.json` with the Edit deny rules added, ready to
paste on a new device too, and exits 1 if anything would be refused. It reads git objects only
(`rev-parse`, `ls-tree`) with a system git, never PATH's, and with every transport refused, so a
repo's config can attach no program to it, not even through a partial clone's fetch. `setup.sh`
runs it last and warns. Its last line says where to rerun setup: from the main checkout, or,
while `lane ls` shows an unmerged lane holding the install, from that lane, since a main
checkout's run releases the hold mid-test. It never names the lane when it prints: a name goes
stale once the lead's reinstall releases the hold. A relative `core.hooksPath` resolves in each
worktree, so a repo with lanes needs a rule per worktree (a `denyWrite` glob protected nothing
when probed, and the guard reads no glob rule).

Three checks bring a missing rule up before a call hits it:
- **Session start.** `hooks/excluded-check.sh` runs the guard's own view of the project's root
  and PATH (rule 3 aside: only a call's cwd decides it). It shows what would be refused on screen
  and in one line of the model's context, once per change in those findings. PATH, judged with
  the machine-wide settings, is keyed by the PATH itself, so a PATH dir shows once across
  projects and lanes. What the project's own settings add and its git config are keyed by the
  project, so each lane's hooks dir shows in that lane. An unreadable user or managed settings
  file is named too: it takes its deny rules with it. Starts that race (a tmux restore) take
  turns on a lock, so one of them shows a finding. It skips subagent and unattended starts (no
  one would see them), and it fails open: the guard still judges every call.
- **`lane new`.** After the setup (the step that sets a `core.hooksPath`), it runs rule 1 on the
  new worktree as the lane's own session will, prints each rule, and seeds the ask into the new
  lane's record; so does `lane adopt` finishing a lane `new` left setup-failed (`open` refuses
  one). Adopting any other worktree only prints them: its record is already the lane's to write.
- **`lane done`.** After a close, it names each Edit deny rule inside the removed worktree, and
  the file it sits in: it now names nothing.

**Force pushes.** A git push the guard judges (also `git -C . push`) may force only one way:

```
git push origin <b>:refs/heads/<b> --force-with-lease=refs/heads/<b>:<sha>
```

The remote ref is spelled out in full, so git looks up no short name on the remote side and the
push lands on `refs/heads/<b>`. (git also matches a remote tag literally named
`refs/tags/refs/heads/<b>` when the remote has no such branch, and would move that tag: probed
2026-12-01. Only a tag with that odd name can move, so this is accepted.) The lease pins the commit that branch must still be at, so
the push can only overwrite work the session has seen, on one feature branch. The local side
is `<b>` or `refs/heads/<b>`; a wrong one only puts another commit on that same branch. The
same form with the flag before the remote passes too, since the `git push -*` ask rule prompts
for it anyway (Hayden, 2026-12-01: "guard + narrow denies", then the full form).

Why the full form: a short refspec (`feat`) goes through git's short-name lookup, and modelling
that lookup failed twice in review. `heads/master` resolved to master and force-updated the
remote's master in a throwaway bare repo; a bare `v1` can be a tag; a dangling or symbolic
local ref, or a ref swapped between the check and the run, can redirect the push. With the
remote ref spelled out, `feat:refs/heads/feat` force-updated feat, and `v1:refs/heads/v1` with
`v1` a tag was refused by git 2.43, the remote tag unchanged (probed 2026-12-01).

Everything else that forces is refused, as rule `push-force` with the sub-rule and the full
form in the reason:
- F1: `-f`, `--force`, or a short bundle holding `f` (`-uf`);
- F2: a lease with no value, no `:<expect>`, or an expect that isn't 7-40 lowercase hex;
- F3: a `+refspec` (with or without a lease), or, with a lease, anything but one refspec
  `<src>:refs/heads/<b>` whose lease ref is exactly `refs/heads/<b>`. A short refspec
  (`feat`, `heads/master`, `v1`) is refused, naming the full form. `<b>` is `/`-separated parts
  of letters, digits, `_`, `.` and `-`, none empty, none starting with `.` or `-` or ending in
  `.lock`, and no `..` (so `feat/x` passes, `feat//x` doesn't);
- F4: `<b>` is `main`, `master`, `HEAD`, a name listed in `~/.config/dotclaude/protected-branches`
  (one per line, `#` comments; home from the passwd entry), or the remote's default branch (its
  `refs/remotes/<remote>/HEAD`, read as text when it is a symbolic ref). A sandboxed command can
  rewrite that `HEAD` file, so a default other than `main` or `master` is safe only when the
  list names it too (review round 5; Hayden, 2026-12-01: "trusted list + HEAD"). The sandbox
  can't write `~/.config`. When the list exists but can't be read or holds a line that is neither a `#` comment nor one
  branch name (`trunk  # default` included), when no passwd home is known, or the default can't be read
  so (missing, not symbolic, a reftable repo, a URL for a remote), the push is refused too; for
  the default, the reason asks Hayden to run `git remote set-head <remote> <default branch>`
  once in that repo. A push naming two remote words (`--repo=x y`) is refused, since git
  pushes to the positional one;
- F5: two leases, or a lease with `--mirror`, `--all`, `--branches`, `--delete` or `--tags`.

git's unique option prefixes count (`--force-w=...` is the lease); an ambiguous one (`--forc`)
is refused as rule 1 refuses any option it can't resolve, and that reason names the pinned form
too. `--force-if-includes`, `--no-force` and `--no-force-with-lease` are harmless.

Not covered:
- a forcing refspec git takes from config (`remote.<name>.push` holding `+...`), which the
  guard doesn't read;
- a session rooted at an ancestor of a repo (at `$HOME`, say) can write that repo's config; the
  guard trusts Claude Code's protection, which covers only the session's own repo;
- interpreter module paths (user site-packages, `NODE_PATH`; the Python user site is Edit-denied
  and every Python this repo starts runs `-I`, DA17), and config keys that name
  programs (`core.sshCommand`, `credential.helper`) in a file that is itself protected;
- a user-owned dir outside every root (under `/mnt/c`, say) counts as protected, so a session
  rooted there isn't seen;
- an Edit deny rule in another form (a glob mid-path, a project-relative path) protects nothing
  to the guard, and a `denyWrite` glob is read as a plain path, so the guard refuses more;
- a protected path that doesn't exist yet is trusted, because Claude Code mounts `/dev/null`
  over a missing protected name inside a session's writable root (probed 2026-10-13 on 2.1.296,
  for its built-in names);
- the cwd a command moves to itself (`cd X && git push`, `git -C X push`): the guard judges the
  call's starting cwd, and such a call either matches no pattern or runs sandboxed (a compound
  command stays in the sandbox). The guard doesn't read `dangerouslyDisableSandbox`: a sandbox-off
  call is judged like any other, by its text;
- two path arguments, by design: `lane addr --repo PATH`, whose one git lookup there the CLI
  hardens itself and which starts no repo-local program (probed 2026-10-29; docs/lanes.md, "Bug
  reports from other repos"), so a session in another repo can still reach dotclaude's lead;
  and `codex-delegate run --dir`, which the delegation skill sends to any repo.

Allow rules on excluded commands sit behind it: an allow rule skips the classifier, and
`test_settings.py` fails if one covers an excluded command while the guard isn't wired.

### Guard by effect

What a guard does depends on what the action does to the world, not on whether the code can be put
back (Hayden, 2026-12-22). A deploy can be rolled back, but not what it did to the people using it,
and a leak can't be recalled. The first line that fits decides:

| The action | Response | Where |
|---|---|---|
| is never right in a session: a force push, publishing a package, reading a secret, running a password manager's tool | refused | `settings.json` denies, the outward guard |
| reaches users, production data or the public: a public push, a deploy, a database write, a merge | asks Hayden each time, even when it can be reverted | `push_guard.py`, the outward guard, `settings.json` asks (the MCP `apply_migration` and `deploy_edge_function` tools included) |
| is local, but loses something held nowhere else | to be kept, with no prompt | not built yet: beyond the `settings.json` denies (`git reset --hard`, `git clean -f`), a git command that discards local work has no guard |
| is local and loses nothing | runs | |
| can't be told | asks | each guard |

Why not leave these to auto mode's classifier: it is a model's judgment. Anthropic's own test of it
missed 17% of real overstepping actions (52 cases, an earlier model), and calls it no replacement
for careful review of high-stakes work. What the user says can clear its blocks, and a "don't" said
in chat can be lost to compaction. It stays the net under everything these rules don't name.

Why not prompt for everything: a prompt answered yes nearly every time guards little. Over 89 days
to 2026-12-22 Hayden accepted about 97% of Bash prompts. Prompting for each local git discard would
have added about 83 prompts in 30 days. Replaying the same history, the outward guard would have
asked 18 times in the last 30: 8 workflow dispatches (6 of them one day's test), 5 reruns of a
push's run, and 5 others.

The outward guard lists what is safe, and asks on what it doesn't know: a list of the dangerous
forms missed one in each of three reviews. It names each tool's reads and local forms, and asks on
the rest, a command the tool gains later included. gh is the exception: most of its commands are
everyday ones with their own rules, so the guard lists those that ask. For `gh run rerun` it asks
GitHub what set the run off, and passes a pull request's checks alone: the rerun of a push to main
can be a deploy.

These stop accidents, not a hostile session: any session can put a deploy in
a script file, a `bash -c` with an expansion or a heredoc into a shell. The sandbox and the
credential barrier are the boundary. Each module's docstring lists its limits.

`ed-pull` runs outside the sandbox with no prompt, and keeps that (reviewed 2026-12-22): its one
request helper only sends GETs to one fixed host, with proxies ignored and redirects refused; it
writes only under `./sources/ed`, through directory fds that follow no symlink; it takes no output
path; and no error or output holds the token.

#### Password managers

An unlocked password manager can answer any process of the same terminal program, so one approval
meant for one command could reach every session. No session runs `op` (1Password) or `bw`
(Bitwarden), on any thread, sandboxed or not (Hayden, 2026-12-29). You run them in your own terminal.

- **The outward guard** refuses every call it can read, `--help` and `--version` included: by name
  or path, `op.exe` and `bw.exe`, after `VAR=x`, in a compound line, in a `$(...)` (one in an
  unquoted heredoc too, as in `KEY=$(op read x)` for an env file), in a `bash -c` with no expansion,
  and through npx, the package managers and the launchers it knows (`npx @bitwarden/cli`). A command
  that only holds the words (a commit message, a search, a script being written) passes, unless the
  word sits where a command would: first in an array or on a line of one (`tools=(op jq)`), a
  variable in a `(( bw > 1 ))`, or a word behind a wrapper's or a runner's option (`sudo -u op ls`,
  `sudo -n ls op`, `npx -y serve op`). In 265,464 Bash commands from 30 days, 850 held one of the
  words, and all 850 pass. A command that names one and can't be parsed asks. The name alone just
  before a `)` passes the guard, as in `x=$(op)`, since a `case` pattern looks the same. A call with
  an argument never passes that way.
- **The plain rules** (`Bash(op *)` and the like in `settings.json`) add one thing: a refusal when
  the guard is missing or too slow, where its fallback only asks. Probed on 2.1.358 with no hook,
  they refused each direct form, a full path, `timeout 5 op` and `$(op ...)` included, and no
  command that only held the word. They missed `bash -c "op ..."`.
- **The sandbox** hides the folders where the two keep their state by default on Linux and macOS:
  `~/.config/op`, `~/.op`, `~/.config/Bitwarden CLI` and `~/Library/Application Support/Bitwarden
  CLI`. On Linux a sandboxed command can't open a Unix socket either, which is how `op` reaches the
  desktop app there. Probed on 2.1.358 with made-up files and a script file; neither tool was run,
  and macOS is untried.

What the guard and the rules don't stop: a call inside a script file, a Makefile or an alias, one an
interpreter makes (`python3 -c`), a name that is computed (`$W read x`), and one behind `eval`,
`trap`, `xargs`, `find -exec`, `env -S`, `ssh`, `npx -c`, a launcher the guard doesn't know
(`setsid`), a one-line `function f { ... }`, a wrapper or a shell behind a launcher (`dotenv --
timeout 5 op x`), a subshell in arithmetic's place (`$((op x) | cat)`), a `bash -c` with an
expansion, or text fed to a shell (`echo 'op x' | sh`, a heredoc). For those only the sandbox is
left, and it doesn't cover a call that runs outside it, a state folder moved by a variable
(`OP_CONFIG_DIR`, `BITWARDENCLI_APPDATA_DIR`) or by a Snap install, the Windows tools' state under
`/mnt/c`, or a token already in the environment. Keep `OP_SERVICE_ACCOUNT_TOKEN`, `OP_SESSION_*` and
`BW_SESSION` out of the shell that starts Claude Code.

### The protected-path git guard

A sandboxed `git rebase origin/main` in a lane wrote main's files over the lane's work, then died
with "could not detach HEAD", because main had changed `.claude/skills`, which the sandbox keeps
read-only; each recovery took Hayden's OKs. A sandboxed switch is worse: it reports success and
leaves the protected files at their old blobs, so the next commit reverts them silently.
`hooks/git-protected-guard.sh` refuses such a command before it starts, names the paths, and
says to rerun it with the sandbox off after the user's OK. It runs on every thread, subagents
included.

It judges a Bash call only when it runs sandboxed. A call with `dangerouslyDisableSandbox: true`
passes, unless a settings scope sets `sandbox.allowUnsandboxedCommands` to false (Claude Code
then ignores the flag) or a settings file can't be read; such a call is judged, and its refusal
says to run the command in the user's own terminal. A line that is one plain call (no operator,
redirect, substitution or quote) matching an `excludedCommands` pattern whole passes too, which
is all Claude Code 2.1.333 runs outside. For each git call (found by `bash_words.calls()`,
through `cd`, `-C`, `--git-dir` and substitutions) it works out the paths the call would write
from git's objects and index:
- switch, checkout `<rev>`, a new branch with a start point, reset `--hard`/`--merge`/`--keep`:
  HEAD to the target. A new branch (`switch -c`/`-C`, `checkout -b`/`-B`/`--orphan`) with no
  start point writes nothing. A reset adds every path where the index differs from HEAD, and
  `--hard` the protected files the worktree changed. A switch or checkout with `-f`, `--force`
  or `--discard-changes` is a hard reset to its target and adds the same, except a `switch -c`,
  `-C` or `--detach` with no start point, which stays on HEAD's commit (a `switch --orphan`
  empties the tree, so a forced one adds them too);
- merge: each rev's changes since its merge base, plus, with an autostash, the staged paths
  and the protected files the worktree changed (git stashes and hard-resets them first, unless
  the merge is up to date). The last `--autostash` or `--no-autostash` of the current branch's
  `branch.<name>.mergeOptions` (read ahead of the command line, split as git splits it; options
  it can't split count as an autostash) and the command line decides, else the repo's
  `merge.autoStash`; rebase: HEAD to the new base plus
  every path a replayed commit touches (an up-to-date rebase writes none), and always the staged
  paths and the protected files the worktree changed (an autostash resets them first, even
  before an up-to-date rebase, and without one git refuses a dirty tree); cherry-pick and
  revert: each commit's own paths; am: the paths in each patch file. A lone `-` is the branch
  checked out before, as git reads it;
- stash apply/pop/branch, restore `--source`, checkout `<tree-ish> -- <paths>`; a stash push
  (`git stash`, `push`, `save`): the staged paths and the protected files the worktree changed;
- `--continue` and `--skip` of rebase, am, cherry-pick and revert, from their state files; a
  `--skip` first drops the step it stopped on, so it adds every staged and unmerged path (a
  rebase's skip is a hard reset, so the protected files the worktree changed count too);
  `--abort` of those and of merge: HEAD to where the operation started (an am whose
  `ORIG_HEAD` won't resolve resets to the empty tree, so every path in HEAD counts), plus every
  staged path (an abort is a `reset --merge`, so a conflicted merge's staged protected paths
  count). A
  rebase `--abort` is a hard reset, so the protected files the worktree changed count too; a
  `--quit` resets nothing. A rebase's `--continue`, `--skip` and `--abort` and a merge's
  `--continue` and `--abort` also apply the autostash the operation made, so its paths count
  as a stash apply's (one that won't resolve refuses; a `--quit` saves it in the stash list);
- bisect start (with both ends), good, bad, skip and the custom terms: any commit git could
  check out next, worked out from `refs/bisect/`; reset: back to where the bisect started. A
  `--no-checkout` bisect writes nothing; `bisect run` and `replay` are refused;
- pull: always refused while sandboxed, pointing to a bare `git pull`.

A path is protected when it sits under a `denyWrite` entry (no glob), an `Edit(...)` deny dir
(both from every settings scope, since a project's own bind its sandbox), a name in
`policy.toml`'s `root_write_denied` (less `root_write_allowed`) at the project dir or the
event's cwd, or `.claude` at a parent of the project dir. That list is shared with the subagent
policy, and `test_git_protected_guard.py` checks it against the sandbox's read-only mounts in
`/proc/self/mountinfo` when it runs sandboxed on Linux. On macOS `.vscode` at any depth counts
too, as Claude Code's own text says. A probe on macOS 27.0 with Claude Code 2.1.339 (2026-12-07)
found every other name on the list denied at the session's cwd. Two were writable: `.git/info`
(in the common git dir, where `hooks` and `config` were denied; the guard judges only worktree
paths, so git-dir names cost nothing) and a new file directly in `.claude`. A `.vscode` or
`.idea` below the root was writable too. So on that version the guard refuses some calls that
would have worked, for `.claude` and through the depth rule, and misses none the probe found
denied.

It fails closed: a target that won't resolve, a git error, an expansion in a git word, a cwd a
`cd` lost, a command that won't parse, a missing or unreadable `policy.toml` or settings file,
a state file in the git dir (such as `BISECT_START`) that is a symlink, isn't a regular file or
is over 64 KiB, a patch that isn't a regular file, or a check past its 3-second budget refuses
the call. The files it reads are opened without blocking, so a FIFO can't stall it. It reads
`ORIG_HEAD`, `BISECT_HEAD` and `MERGE_AUTOSTASH` through git, as refs, since a reftable repo keeps them in its
ref store rather than as files. Its git is
hardened as the hook runs outside the sandbox in a repo whose config a sandboxed session may
have written: a system git, no `GIT_*` variables, no global or system config, no transport,
`core.fsmonitor` off, and only object, index and config reads, so no filter, driver or hook
runs. A worktree file under a protected
root (only those are listed, so a large repo costs what its protected files do) is hashed by
the guard itself, unfiltered (a file a clean filter or eol conversion would normalise counts as
changed), and compared as git compares it under the repo's `core.fileMode` and `core.symlinks`;
a sparse checkout's skip-worktree entries, absent from the worktree, count as unchanged.
Not covered:
- a git call run through `xargs`, `eval`, an alias, a function or a script;
- a second call in the same line, judged on the repo as it is before the line;
- `rebase -i` todo edits;
- a worktree change that isn't staged, except in what resets the worktree (a stash push, a
  `reset --hard`, a forced switch or checkout, a rebase `--skip` or `--abort`): checkout
  `<tree-ish> -- <paths>` and restore can rewrite one unseen;
- an untracked file: a `stash -u` or `-a` that deletes a protected one, or a checkout that writes
  over one, isn't refused;
- a `merge.autoStash` or `branch.<name>.mergeOptions` set in global or system config, by
  `git -c` or by a `GIT_CONFIG_*` variable: the guard's git turns those off and reads the repo's config only. A rebase doesn't
  depend on its `rebase.autoStash`, since its dirty paths always count;
- other tree writers (apply, read-tree `-u`, checkout-index).

### Where enforcement stops (known gaps)

- **A real agent's `dangerouslyDisableSandbox` denial is not observed live.** The teammate probe
  declined to try it. The harness covers the rule (its `policy` case).
- **A writer's computed-path write into the main checkout or the parent's lane.**
  - The sandbox's write root is the session's cwd. In a session rooted in the main checkout, a
    writer's worktree lives inside it. In a session rooted in a lane, the write root is the lane,
    while the writer's worktree sits under the main checkout's `.claude/worktrees/`.
  - A live probe (2026-09-30) showed a worktree subagent writing the main checkout through
    `python3 -c` with a computed path. A plain `../../../` redirect worked too, until the
    policy's literal-path check.
  - Claude Code's own worktree check stopped neither.
  - The hook denies the literal forms in both checkouts. For the computed ones, the ledger hashes
    the main checkout's `git status` at the writer's start and stop, and the lane's too when the
    parent runs in one (`parent_root`, `parent_before`, `parent_after`). `audit` reports a change
    in either, naming the lane by path. That is evidence, since the lead may have edited too.
    A repo that sets `extensions.worktreeConfig`, or a status git can't run, isn't hashed
    ("unknown"), and `audit` names those runs as unchecked.
  - Both lane checks depend on the parent's sessions file. When it is missing or names no git
    checkout, only the main checkout is checked, as before. A sessions file that exists but
    won't read as a JSON object, and may be the parent's (named for an ancestor pid, or not for
    a pid at all), denies instead.
- **What the policy can't see.** Script bodies, interpreter code, and an alias that shadows a real
  binary name are out of its sight. The sandbox, the credential barrier and the network filter
  bound them (cc-safety-net's residual risks RR-1 to RR-5).
- **Secrets in the shell environment.** A secret exported from a shell rc file is in Claude
  Code's environment, so every sandboxed command inherits it and a delegated agent's `env` prints
  it. Probed on 2.1.285 (2026-09-30):
  - `sandbox.credentials.envVars` with `mode: "deny"` blanks the variable in sandboxed commands
    only. Excluded commands and MCP servers run outside the sandbox and keep it.
  - Deny alone isn't enough when `~/.zshenv` sources a secrets file: the sandboxed zsh sources it
    again. The file must also be in `sandbox.filesystem.denyRead`.
  - The sandbox has its own PID namespace, so `/proc/<pid>/environ` of the parent isn't visible
    from Bash. The file tools are covered by the credential-read rule above.

  The fix that holds is to not export secrets at all. Keep them in a file no shell sources
  (`~/.secrets.env`, which the baseline's `denyRead` hides from sandboxed commands), and start
  each MCP server that needs one through a wrapper that reads the file and passes that server
  only the names it needs. A new secret is then protected by default, and no variable name
  appears in any settings file. One such wrapper lives in a separate project-registry repo: each
  MCP server's launch command runs through it, and it exports only that server's variables. An
  `envVars` deny list is the fallback; it names each variable, so it belongs in the private live
  settings, not this baseline.
- **A program the same command line creates is denied.** In `uv venv .venv && .venv/bin/python
  -c ...`, the policy checks `.venv/bin/python` before `.venv` exists, so it can't resolve it and
  denies it as `unknown-command`. Seen once in the live harness (2026-09-30), from a writer that
  chained its steps. Kept strict on purpose (Hayden's call): the denial now says the path doesn't
  exist yet and to run the creating step as its own Bash call first, instead of guessing at an
  alias.
- **Network filtering is by hostname only,** so domain fronting is possible.
- **A cloned repo's committed `sandbox.filesystem.allowWrite`** widens that repo's own sandbox
  (cc-safety-net RR-11). This is noted, not policed.
- **Hook timeout.** A hook timeout is non-blocking. The settings command's `timeout 8` and the
  script's 5-second alarm both deny first.
- **Teammates are checked by hand.** `-p` still can't create a teammate (2.1.286: a named spawn
  there runs as a plain subagent), so the live harness can't cover one. The teammate facts below
  come from a live session. A teammate's meta.json appeared about 0.5 s after its transcript
  began and before its first tool call; a first call that beat it would get the default rules.
- **A background command a subagent leaves running.** A subagent that backgrounds a command and
  ends its turn isn't flagged: its stop row takes it out of `open`, and SubagentStop's
  `background_tasks` can't say whose task is whose (it is session-wide, so A1 ignores it). Claude
  Code doesn't wake the agent when the task ends (probe, 2.1.286), so the result is lost to it.
  `BRIEF.md` tells agents not to end a turn with a background command running, and SKILL §4
  explains why.
- **The watch guard covers the main thread only.** It is a Stop hook, and it skips a payload
  with `agent_id`. Subagents and teammates are out of its scope: `BRIEF.md` forbids ending a turn
  with a background command running, and the deadlines cap an activation well under 2 hours.
- **A lead that ends its turn with nothing in the background isn't caught.** With no watch and no
  killed command there is nothing to block on. The guard catches a lapsed or killed wait, not a
  wait that was never started.
- **The guard's first run in a session looks back 10 minutes.** It sets the kill record's
  `since` 10 minutes back and starts its first scan 256 KB from the transcript's end, so an older
  kill never blocks.
- **A sandboxed `codex-delegate` records no watch** and ignores `--max-wait`: its pids mean
  nothing outside its PID namespace, and its Codex dies with that namespace, detached
  supervisor and all, when the command ends. That is why `codex-delegate *` is in
  `excludedCommands`. It says so on stderr. With no launch line, a kill of it can't fold into a
  watch either.
- **Codex's detach rests on how Claude Code kills.** Claude Code's time-limit kill and a manual
  stop take a background command's whole descendant tree, by parent links, with SIGTERM and then
  SIGKILL, and spare a process reparented out of it (the verified facts, 2026-10-02).
  `codex-delegate`'s supervisor escapes by a double fork, and its middle process calls
  `setsid`, so a kill of the wrapper's session or process group couldn't reach the supervisor
  or Codex either. Only a cgroup kill could. With `systemd-run`, Codex sits in its own scope,
  so a cgroup kill of the wrapper's group would take the supervisor only: Codex would run on,
  but its exit code would be lost (the stop row's `rc` null). A dated item in `due.toml` asks
  for the kill probe by hand after upgrades.
- **One stop can skip an item.** A watch whose write fails mid-commit is logged and skipped for
  that stop, and comes up at the next. A lock still busy after the gather budget skips the whole
  stop. An item past the 3 s gather budget waits for the next stop.
- **A log condition is judged on the log's last 1 MB, by the guard.** The guard reads only a
  `--log` condition's last 1 MB at a stop, to stay well inside the hook's timeout, so it can't
  see a `--done` or `--fail` line further back. A `--fail` line in the tail still ends the
  watch failed. A verdict a line further back could change isn't recorded:
  - a done one on a watch with a `--fail` pattern;
  - a failed or stale one whose only unmet part is the done line (none in the tail, the pids
    gone, any `--file` there);
  - a stale one on a watch with a `--fail` pattern, which the waiter would call failed.

  The guard blocks once on it instead, even after the lapse was acknowledged, naming the lines
  that could be further back and saying to re-arm the watch: the re-armed waiter reads the
  whole log and decides. An unmet condition is a lapse, so a done line already out of the tail
  is missed by the guard. The waiters close that: a re-armed waiter, and the detached waiter
  the guard starts when it acknowledges a lapse, read the whole log (the gap "An acknowledged
  lapse is heard at a stop, not at the moment").
- **A run of over 1 MB with no newline is cut.** A waiter, and the guard, hold at most 1 MB of
  a log line that has no newline (`MAX_LINE`); past that they match the run as it stands, split
  at its carriage returns as a complete line is, then drop it and read on, so memory stays
  bounded. A `--done` or `--fail` match that spans the cut is missed. A missed done line can
  end the watch failed (its `--pid` exits with the line unseen) or stale (`--stale`); a missed
  fail line can let a later done line end it done. A pattern anchored to a line's start or end
  can also match at the cut. Such runs are mostly progress bars redrawn with carriage returns,
  which a condition shouldn't key on.
- **A log deleted at the job's exit loses its last poll.** A waiter reads the log once a poll,
  and a job that deletes its log as it exits takes with it whatever it wrote since that read.
  So with `--fail`, a fail line written after a done line already seen, within one poll of
  the log's deletion and the job's exit, is missed, and the watch ends done. What the waiter
  had read still counts: a done or fail line, and, once the pids are gone, a last line with
  no newline (`scan_log`).
- **The duplicate refusal is per run, across sessions.** A second `wait --codex` on a run that
  any session watches is refused. While that watch's waiter is alive and someone will hear it,
  the refusal says the waiter will notify its session. Someone will hear it while its Claude
  process runs, whatever its session (after a `/clear`, say); with no process recorded, while
  its session is live; with neither, always. Otherwise, when its Claude process has ended (even
  in a session that runs on after a crash), the guard marked it `waiter_unheard`, or its waiter
  is dead, the refusal names `wait --resume <id>`, which moves the watch to the caller's
  session. A watch file that can't be read (torn, hand-edited, or nested too deep for json)
  refuses it too, naming the file, since it may be that run's watch. So does a
  `codex-delegate resume` whose run has no readable open watch. A resume that finds the run's
  watch takes it over as usual, and `codex-delegate run` isn't refused: its run id is new, so
  no file watches it. Pruning keeps such a file, so it refuses until someone fixes or removes
  it.
- **An acknowledged lapse is heard at a stop, not at the moment.** After one block and one
  warning, the guard starts a detached waiter on the lapsed watch, which watches the whole
  condition (the whole log, too) for up to a day. Its exit reaches no one, so it can't wake an
  idle session as a re-armed background waiter would: it records the end unreported, and the
  guard says it at the session's next stop (or the nudge, below). If its start fails (logged
  to `delegation-ledger.err`), or the lapse was acknowledged before the detached waiter
  existed, the watch says nothing more in that conversation until the guard itself sees its
  condition end, from its 1 MB tail (the gap above), which blocks once more. A detached waiter
  that reaches its day's max lapses like any waiter, so the next stop blocks on it again and
  the one after starts another. One that stops early (an error, nothing it could decide, a
  SIGKILL) leaves the watch reopened: the next stop blocks once, and the one after acknowledges
  it with no other started, so it can't loop. That block says the error the waiter recorded
  (`end_error`), also on a codex run that has left the ledger, with that block's own message
  (the lapse, a codex run that ended unfinalized, or a log's uncertain or partial outcome). A
  recorded end (a job that ended in a way the guard can judge) replaces the error, whose re-arm
  or drop is moot by then, and says the outcome. A SIGKILLed one records nothing, so its block
  is the plain lapse.
  Then only the guard's own read, or a re-arm, hears the end. After a `/clear` with a detached
  waiter running, the new session's first stop moves the watch (adoption) and says nothing
  while that waiter runs; its end comes as its own block, not an exit notice. A crash and
  `claude --continue` marks a running detached waiter `waiter_unheard` and blocks once, as
  for any waiter. Meanwhile the
  session-start nudge lists an unresolved watch to Hayden at every session start once its
  Claude Code process has ended, and the `watches:` block lists it with its re-arm command.
- **A detached waiter's end, in a session that never stops again, is heard by the nudge.** No
  stop comes to say it, so the session-start nudge of another session names it to Hayden,
  within 7 days of the end. While its Claude process runs, the nudge doesn't record it
  reported, so it names it again at each start until that process's guard says it at a stop;
  once that process has ended, the first naming counts.
- **A live waiter can read as lapsed.** A waiter whose heartbeat is older than two polls plus a
  second (a suspended VM, say) counts as dead: the guard blocks on it, and a `--resume` can take
  the watch over. The old waiter steps aside at its next beat.
- **A killed waiter's fold falls back to a heuristic.** It folds by the launch line in the
  command's output file. With no launch line there (the waiter was killed before it printed
  one), it needs the watch its `--resume` names, or one watch created within 120 s after the
  launch, told apart by `--pid`, `--file` or `--log`. When that names no single watch, the stop
  says the kill and the lapse as two items.
- **Adoption after `/clear` needs the Claude process.** A waiter and the guard each find their
  Claude process by walking up their parents, 6 levels at most, to the nearest one whose
  `~/.claude/sessions/<pid>.json` (under `$CLAUDE_CONFIG_DIR` when set) names its pid and
  procStart (`claude_ancestor`, which returns that process and the file's `sessionId`).
  `claude_identity` decides from there, and a waiter's session comes from the same walk.
  `CLAUDE_PID` and `CLAUDE_CODE_SESSION_ID` are inherited, so on their own they can name another
  process's session: a nested `claude -p` started from the lead's Bash may carry the lead's, and
  a tmux server started from a Claude Bash call carries ones that go stale. So:
  - when `CLAUDE_PID` is the process the walk found and `CLAUDE_CODE_SESSION_ID` is set, that
    process set both vars for this Bash call, and the env's id is the session. The env follows a
    session change (see the verified facts), and nothing verified says the sessions file is
    rewritten before the first Bash call after a `/clear`. A nested `claude -p` sets its own
    vars, so this holds there too;
  - otherwise, when the walk finds a process, its sessions file's `sessionId` is the session
    (`unknown` without one). The file decides whenever the env can't: the walked process isn't
    `CLAUDE_PID`, so the env may be another process's, or the env names no session;
  - when the walk finds nothing, the env counts only when `CLAUDE_PID` is an ancestor of the
    command, at any level: then it is the process, and `CLAUDE_CODE_SESSION_ID` the session.
    An ancestor's sessions file that exists but won't read as a JSON object ends the walk with
    nothing found, and then the env counts only when `CLAUDE_PID` is that ancestor, so a
    nested `claude -p` is never pinned on a farther claude.

  A watch made outside Claude Code records no process and the session `unknown`, and a guard
  that finds no process adopts nothing. Adoption also rests on the sessions file naming the new
  session id after a `/clear` (see the verified facts). The file still decides which sessions
  are live (`live_sessions`), so it decides when the old id stops being live and its watch can
  be adopted, and it names the session of a walked process that isn't `CLAUDE_PID`. Were the
  rewrite to stop, the old session would read as live and nothing would be adopted: safe, but
  the old watch would go unguarded. A new watch would still get the new id, from the env. A
  sessions file that won't read as a JSON object, named for a running pid or not for a pid,
  makes liveness unknown: no watch counts as orphaned, none is adopted, a `--resume` refuses
  beside a live waiter, and `open` shows `alive` as unknown.
- **A hook's `CLAUDE_PID` isn't verified.** When the walk finds nothing, the process comes from
  `CLAUDE_PID`, and whether a Stop hook's env carries it is unchecked. A hook finds its process
  by the walk first, and every Claude process writes a sessions file, so this matters only with
  no sessions file, which hasn't been seen. With no sessions file and no `CLAUDE_PID` in the
  hook's env, the guard has no process (`claude_process` returns None), so it adopts nothing.
  A watch whose Claude process is alive but whose session is `unknown` (its waiter found the
  process from `CLAUDE_PID`, with no session in the env) is then seen by nobody: no guard
  adopts it, and the nudge doesn't name it while its process runs (`watch_orphaned`). A dead
  waiter's lapse there reaches nobody until that process ends. Worse, a hook env whose
  `CLAUDE_PID` is stale or invisible, with no sessions file to walk to, makes `pids_visible`
  false, so the guard and the nudge both say nothing at all, as in a sandbox. Unseen in
  practice, since both need a Claude process with no sessions file.
- **A waiter's exit across a `/clear` or an in-process `/resume` is assumed to reach the
  model.** Both keep the Claude process that ran the waiter and change its session id (an
  in-process `/resume` switches it to the resumed conversation's), so the guard adopts the old
  session's watches the same way. The design assumes Claude Code delivers the waiter's exit
  notice into the new conversation; that isn't verified for either. A waiter that ends then
  records `reported` true, since its Claude process runs, so if the notice were dropped,
  neither the guard nor the nudge would repeat the end. Were either to stop the waiter
  instead, the guard would adopt the watch at the next stop and block on it as a lapse.
- **An end nobody heard is said for 7 days.** `dc.ended_unheard` counts an end only within
  `PRUNE_ENDED_DAYS` (7) of it, and a wait start prunes watches that ended longer ago. So an
  end that no guard and no attended session start said within a week is never said.
- **A crash, then `claude --continue`, rests on the session id.** The guard adopts a crashed
  process's watch only in the session that has its id, so this assumes `--continue` keeps the
  session id. That isn't verified here; the manual re-arm check in `due.toml` asks for it. With a
  new id, nothing blocks, but the session-start line shows the watch instead: an unresolved one
  as nobody's, and one whose waiter ended meanwhile as an end nobody heard, once.
- **The re-arm across turns isn't in the live harness.** `claude -p` kills background shells
  about 5 s after its final result, so no waiter outlives a `-p` turn. A dated item in `due.toml`
  asks for the check by hand in an interactive session.
- **The private notes repo.** There is deliberately no read deny on it. A session-wide deny would
  break the project registry, which routes notes into it, and the sessions that run inside the
  notes repo itself. Bash writes to it from other sessions are already outside the write roots.

## Stage 3

Stage 3 makes the setup check itself instead of relying on someone remembering. It runs in steps,
Step 0 and then A0 to A6, planned in `~/.claude/plans/lets-move-on-to-refactored-pascal.md`. All of it is
done: Step 0, A0, A4, A5, A1, A3, A2 and A6.

**Step 0** came first because everything after it rests on assumptions Stage 2 made but never
tested live. It is four probes:
- P1: Workflow agents carry `agent_id`, so the policy hook sees them;
- P2: the stall timer aborts a subagent that stops making progress;
- P3: the ledger's unpaired rows are harmless;
- P4: a teammate is policed by its role.

Running them also turned up four bugs that no probe targeted.

### What Step 0 found

The probes:
- **P1: Workflow agents are policed.** In one probe run, a Workflow agent's hook input carried
  `agent_id` (with `agent_type: "workflow-subagent"`), and the policy denied its `git push`. That
  is one run, not a proof; the `workflow` case in the live harness re-runs it, and so does every
  full canary run (A5).
- **P2: the stall timer doesn't catch an agent inside one long tool call.** A 100-second call
  finished under a 45-second timer. So liveness (A1) must track how long a tool has been running,
  not only the time since the last event.
- **P3: the ledger's unpaired rows are not coverage gaps.** The stops without a start from 05:17Z
  to 06:24Z on 2026-09-30 were Claude Code's own helper agents, logged before the ledger learned to
  skip them (their `agent_type` is empty). The one general-purpose stop without a start belonged to
  an agent that began at 05:16:28Z, 30 seconds before the ledger's first row. A researcher's two
  stops were both real: its plain-text reply stopped it once, then Claude Code injected
  `[handback-send-enforce] Your report has not been delivered`, and it stopped again after
  `SubagentHandback`. The ledger's reader already keeps the latest row per agent (`fold`), so any
  count must use distinct agent ids, not stop rows.
- **P4: a teammate's `agent_type` is its name.** A `team-probe` spawned as `researcher` arrived as
  `agent_type: "team-probe"`. The policy saw it (its `agent_id` was present, and it denied the
  `git push`), but it applied the default rules, not the stricter researcher allowlist. The role is
  in meta.json's `customAgentType`, beside `taskKind: "in_process_teammate"`. The policy and the
  ledger now resolve the role through `delegation_common.agent_role`, and the ledger also records
  the teammate's `name`. This matters because A0 still lets a `team-` spawn through.

Found along the way:
- **The harness never isolated the code under test.** `claude -p` loads user settings, so the
  installed copy of every hook ran beside the checkout's copy. A regression in the checkout could
  pass because the installed copy enforced the same rule. It surfaced through the report-check loop
  below. The harness now passes `--setting-sources project,local`, and the fixture carries the
  `env` and `teammateMode` it needs from the user tier.
- **report-check could loop forever under a duplicated hook.** Each registration bumped the
  retry counter, and giving up cleared it, so the attempts cycled 1, 2, 1, 2 and every stop was
  still refused. An Explore agent that kept declining to end with its JSON report looped for 18
  stops on 2.1.286. Once it gives up, report-check now stays given up for that agent, for a day.
  The cost: a later SendMessage resume of that agent keeps its id, so a bad report then passes
  unchecked (the ledger still records `report_ok: false`).
- **Nested worktrees.** A lead session in a worktree nests its agents' worktrees inside it. The
  policy's cwd fallback took the first `/.claude/worktrees/`, which made the lead's whole worktree
  the agent's root; it now takes the last. The protected area (`main_root`) stays the outermost
  checkout, because it holds both the lead's worktree and the real main checkout. A lane is the
  opposite case: a sibling of the main checkout, not inside it, so `main_root` misses it, and the
  policy adds the parent's own checkout (`protected_roots`) when it lies outside `main_root`.
- **Two test-suite bugs.** A project slug built by replacing only `/` and `.` failed about one run
  in five. And sandboxed from a checkout under `.claude/worktrees/`, the policy tests have nowhere
  clean to build their fake homes, so they now stop with one message that says so, instead of six
  wrong verdicts.

### Teams are off by default (A0)

A named spawn (an Agent call with a `name`) doesn't start a plain subagent. Claude Code starts an
in-process teammate instead: a member of an agent team, which reports through messages rather than
returning a result. Only a fork, or a spawn that passes `isolation` on the call, stays a subagent
("Team bypass" under the verified facts). So every named spawn silently became a teammate.

The 2026-09-30 re-evaluation found 57 teams on this machine, all implicit `session-<id>` teams, and
86 of the 89 teammates recorded in `~/.claude/teams/*/config.json` were general-purpose. Of 308
teammate messages, 293 went to the lead. Of the 15 peer-to-peer ones, 13 were report-delivery
churn between nested agents, so 2 were real coordination. Teammates also accounted for 10 of the
11 stalls in the eval (34 to 520 minutes). So a team bought almost nothing and cost the most.

`agent-spawn-guard` now denies a named spawn unless its name starts with the `team-` prefix
(`policy.toml` `[spawn] team_prefix`). A fork or an isolated spawn may still be named, and a
writer is still denied without `isolation`, prefix or not. Teams stay possible: the guard removes
the accidental path, not the deliberate one. The denial (intent `use_alternative`) says to drop the
name and SendMessage the returned id. It is recorded as a `named-spawn` policy row, so the monthly
audit can tell whether the guard is fighting real needs. SKILL §1b says when a team earns the
prefix.

### The canary and the due checks (A4, A5)

Stage 2's facts were verified on 2.1.285, and the machine was on 2.1.286 before anyone noticed.
Our enforcement leans on Claude Code internals that change without notice, and a change fails
silently:
- the policy hook fires only when hook input contains `"agent_id"`;
- a teammate's role sits in meta.json's `customAgentType`;
- a settings value of the wrong type is ignored.

Upgrades come almost daily here (2.1.284 to 2.1.286 landed in three days). So a check that waits
for someone to remember doesn't happen, and a full live run on every upgrade would cost about 15
sonnet sessions a day. The checks therefore split by cost (Hayden's call, 2026-09-30):

| Check | What it runs | When |
|---|---|---|
| Quick canary (`canary --quick`, about 7 s, no model calls) | the command inventory's tests (`test_settings.Inventory`) against the installed `claude`, tmux and git, so a flag or subcommand new in `claude --help` fails it; `claude sandbox status` (the sandbox on, Bash auto-allow off); the strings our hooks read (`CANARY_STRINGS`), searched in the `claude` binary; the installed `watch-guard.sh`, run with a no-op main-thread payload and a throwaway state dir, which must exit 0 and log nothing (proving the link and the import) | by itself, in the background, on the first session of a new version |
| Audit (`audit`) | the enforcement audit above, over the window since the last one | by itself, once a day |
| Full canary (`canary`) | the quick tier, then the whole live harness (`run.py --runner claude`, all stages) | a reminder, when no green run is on record or the version has moved and the last green run is 7 or more days old, and after a failed run until one passes |
| Monthly audit (`audit --monthly`) | the audit over 30 days, plus the usage sections (A6) | a reminder, once the ledger and the last monthly run are both a month old |
| Dated items (`skills/delegation/due.toml`) | whatever the item says | a reminder from its date on, until the item is removed |

**How it runs.** `hooks/delegation-due.sh` runs `delegation-ledger due --hook` at SessionStart
in about 50 ms, and fails open:
- Its settings entry has no matcher, so every source reaches it. It does nothing on `clear` and
  `compact` (one nudge per session).
- It records a source that `SESSION_START_SOURCES` lacks, and every session start names it until it
  is listed: hooks whose matcher lists sources skip a new one without an error. The canary can't see it
  earlier, because the `claude` binary no longer holds the list as text (seen on 2.1.356).
- It reads `canary.json`, `audit.json`, `due.toml` and the ledger's first row.
- It starts the cheap checks as a detached job, so the session doesn't wait for them.
- It prints a line only when something needs Hayden: a failed check, a due full run, unseen audit
  warnings, a due monthly audit, a dated item, a source that isn't listed, or a watch nobody hears.
- A failed quick canary is named until the next version, or until `delegation-ledger canary --quick`
  passes outside the sandbox. Run it after installing a fix.
- The line goes out as `systemMessage`, which Claude Code shows to the user and the model never
  sees, so an upkeep note doesn't steer an unrelated session.
- A headless `claude -p` session (`CLAUDE_CODE_SESSION_ATTENDED=0`) still starts the cheap checks,
  but prints nothing and leaves the audit warnings unseen, since nobody reads its screen.

`delegation-ledger due` prints the same state on demand.

**It can't go quiet.** Anything that would stop the checks becomes a line of its own:
- a version `claude --version` doesn't print;
- a malformed `due.toml`;
- a crashing audit;
- a full run that failed. That one stays until a later run passes, even across upgrades.

State files of the wrong shape are read as empty, so they can't silence the rest. A live run
that reports fewer checks than the last green one isn't green either (`--accept-fewer` accepts a
deliberate cut).

**No audit gaps, up to a week.** The daily audit covers the time since the last one, capped at 168
hours, so only a machine unused for over a week leaves a stretch unaudited. A narrower manual run
doesn't move that mark. Warnings nobody has seen yet are kept until
a session start shows them. `audit` pairs each agent's start and stop across the window edge, so a
writer that ran over an audit boundary is still compared.

**Running the full tier.** It refuses to run inside the sandbox, because `claude -p` needs the
credentials the sandbox hides. The first real run (2.1.286, 2026-09-30) passed 52 of 52 checks in
about 5 minutes. A slow run can pass the Bash tool's 10-minute foreground limit, so the lead runs
it in the background.

**Why the canary doesn't run the unit suites.** It ran all of `tests/delegation` and `tests/setup`
until 2026-12-27. Of those tests, only the inventory's were found to depend on the installed
`claude`; the rest test dotclaude's own code, which an upgrade doesn't change and which lane trials run. As
`tests/setup` grew past the canary's 600 s limit, it timed out on 21 versions (2.1.319 to
2.1.358), and that hid what the other checks found. A check that reads the installed `claude`
belongs in `test_settings.Inventory`. The canary is red when that class's installed-claude test is
skipped, renamed or gone.

**What a string check proves.** Not much, either way:
- A missing string means an upgrade renamed something we read, and that is worth stopping for.
- The binary holds a text with any character past Latin-1 (an em dash) as UTF-16, so the check
  looks for a phrase in both encodings. It looks for an identifier as 8-bit text only, since a
  help text that names it would hide a rename. A list in the code is compiled, so it can't be searched for.
- A present one proves little: `agent_id` could still exist in the binary and no longer reach
  PreToolUse. The live tier is what checks behavior, which is why it still runs weekly.

**Why dated items have their own file.** The policy hook fails closed on a malformed
`policy.toml`, and a typo in a reminder must never block a delegated agent.

### Liveness (A1)

Probe P2 showed that the stall timer doesn't abort an agent inside one long tool call. Before A1,
`open` called such an agent "silent N min". It couldn't name the tool or say since when, it misread
parallel calls, and its threshold was a hardcoded `--silent-min 30`.

**Liveness comes from the agent transcript, not from per-call hooks** (Hayden's call,
2026-09-30). A denied, failed or interrupted call writes a `tool_result` to the transcript but
fires no PostToolUse, so state kept by per-call hooks would get stuck on "in Bash". The
transcript has no such race:
- a `tool_use` id with no matching `tool_result` is a call still in flight;
- a new prompt (a resume, a teammate's next message) clears the open calls before it, so a call
  an abort left without a result doesn't read as in flight forever;
- every entry carries a timestamp, so the oldest open call says since when;
- a pending permission prompt shows as an open call too.

`open` reads the last 1 MiB of each agent's transcript. Its verdicts, in order:
1. the session is gone: `orphaned` (or `unknown` when no pid is visible, inside the sandbox; see
   "Watch (A3)");
2. a call is open: `in <Tool> N min` (`, +k more` for parallel calls), with a `⚠` past
   `tool_min`;
3. the turn ended but no stop row came: `finishing its turn` for the first minute, then
   `ended its turn but no stop row`, with a `⚠` (read the transcript for the report);
4. otherwise `running`, or `⚠ ask it for status` once no transcript entry has appeared for
   `silent_min`.

Codex rows get a `⚠` once `events.jsonl` has been quiet for `codex.silent_min`.

Notification and TeammateIdle hooks are left out: a pending prompt already shows as an open call,
`-p` can't produce a prompt to test with, and a teammate's stop on each message already marks it
idle. Their canary strings went too. A2 re-added PostToolUse, for the one hook its nudge needs.

**The index.** The ledger hook also keeps `$XDG_STATE_HOME/dotclaude/agents/<id>.json`. It is
rewritten at each start and stop (and once per activation by A2's nudge) under a lock, through a
temp file and a rename, so a reader never sees a torn file. It holds the agent's state, its
transcript path, `first_start`, and the current activation's start and count. A SendMessage
resume or a teammate's next message starts a new activation, with a fresh budget. `open` reads the
index for the activation and for the agent's kind (subagent or teammate). `watch` reads it too,
and so do both of A2's deadline hooks. A file untouched for 7 days is pruned at the next start.

**Why `liveness.toml` is its own file.** `load_policy` fails closed on a TOML syntax error, so a
typo in a value only `open` and `watch` read would block every delegated call. `liveness.toml` fails open
instead. A malformed file, or a value that isn't a positive number, falls back to the defaults in
`delegation-ledger`, and `open` and `watch` print the warning first, so it can't go quiet. This is the
`due.toml` reasoning. A2's deadlines went in `policy.toml` instead, because the policy hook
enforces them.

**`background_tasks` isn't used.** SubagentStop's `background_tasks` could have let `open` say
"stopped, waiting on N background tasks". A probe found the list session-wide, with no owner
field, so A1 neither records nor reads it (see the verified facts and the known gaps).

### Watch (A3)

`open` is for recovery: it lists everything unfinished, live or not, with the evidence behind each
verdict. `watch` is the view you glance at. It prints one line per live delegation, Claude and
Codex alike:

```
claude  a1b2  writer  dotclaude  in Bash 12 min  'add the watch view to delegation-ledger'
codex   20261001T101500-9f3a1c  gpt-5.6-sol  proj-x  running, last event 3 min ago
1 more unfinished but not live in the last 48h: delegation-ledger open
```

`watch --summary` prints the same count as a token for the tmux status bar: `<n>▶`, plus
` <w>⚠` when any line warns, or an empty line when nothing is live. `watch` prints once and
exits. A looping default would hold the lead's Bash call until the 10-minute limit; a human who
wants a loop runs `watch -n5 delegation-ledger watch`.

**Live only.** `watch` uses `open`'s rule for what is unfinished (a folded entry whose latest
event isn't a stop, within 48 hours), so the two views can't disagree. The index still supplies
the agent's kind and activation. Then `watch` keeps only what is live:
- an orphan or a dead Codex run only adds to a footer line that points at `open`;
- the token never counts one. Nothing can dismiss an orphan, so a token that stayed up for 48
  hours would teach you to ignore it;
- crash recovery stays `open --hours 24`.

**The grace.** A normal stop leaves a gap of up to about 3 seconds between the agent's `end_turn`
entry and its stop row (a worktree agent's SubagentStop hook runs `git status`). A 3-second poll
could catch that gap and flash a false `⚠`. So for its first minute (`STOP_GRACE_MIN`), both views
call such a turn `finishing its turn`, with no warning. After that, `ended its turn but no stop
row` gets a `⚠`.

**Known gap: a lost stop row can't be dismissed.** An agent in a live session whose stop row never
came keeps its line, and the token's `⚠`, for up to 48 hours. As of 2026-10-01, none of the 73
Claude agents in the live ledger has a start as its latest row, so a dismiss command waits until
this shows up.

**The tail read.** The ledger has no rotation, so `watch` reads only its last 1 MiB, which keeps a
3-second poll cheap. The cost: a start row more than about 2,900 rows back is missed by `watch`.
`open` reads the whole ledger, so it still has it.

**The sandbox finding.** Inside the Bash sandbox, no session pid is visible. Each sandboxed command
gets its own PID namespace: `CLAUDE_PID` names the session, yet `/proc/$CLAUDE_PID` is missing
inside the sandbox and present outside it. Before A3, a sandboxed `open` called every agent
`orphaned` and said nothing about why, and a sandboxed `watch` would have shown nothing live. Two
fixes:
- `delegation-ledger *` is in `sandbox.excludedCommands`, so a bare call runs outside the sandbox
  and is exact. The live settings are a copy, so a machine set up before A3 needs `./setup.sh`
  again (see "Installing on a machine that is already set up"). Delegated agents get `excluded-command` for it from the policy, and never need it.
- A self-check (`pids_visible`) covers the calls that still run inside, such as a piped one.
  `SANDBOX_RUNTIME=1`, set only inside, fails it. So does a `CLAUDE_PID` that is set but not
  alive, since the caller's own Claude process is alive by definition, unless the parent walk
  (`claude_ancestor`, in the known gaps) finds a live Claude process anyway: then `CLAUDE_PID`
  was only stale, inherited from a process that has ended. When it fails, no pid check means
  anything, so both views print a warning first and call each session `unknown` instead of
  gone, and `open` says `pid not visible in the sandbox` for a Codex row instead of `died`. With
  `CLAUDE_PID` unset (tmux, a plain terminal) and no `SANDBOX_RUNTIME`, the check passes.

A session file's `procStart` must now match the pid's start time too, so a pid the kernel reused
for another process no longer keeps a gone session alive.

**tmux.** `tmux/tmux-claude-status` (linked into `~/.local/bin` by `setup-tmux.sh`) renders the
token and reconciles the window indicator; the ledger owns the `watch --summary` contract. The script is rate-limited to 3 seconds while the status line
redraws every 2, so a rate-limited run repeats the last token from a cache file. tmux replaces a
`#()` job's text with each run's output, an empty one included, so printing nothing there would
blank the token on every other redraw. An empty token from `watch --summary` itself just clears
the bar, which is what we want. The script also runs it with `CLAUDE_PID` unset. A `#()` job
inherits the tmux server's environment, so a server started from a Claude Bash call would carry
that session's `CLAUDE_PID` after it died, and that would trip the sandbox self-check. That
environment's `PATH` also often lacks `~/.local/bin`, so the script prepends it before calling
`claude agents --json` (the indicator's cold fill and background-session map; its header has the
rules).

### Deadline (A2)

A looping agent looks healthy. It keeps calling tools, so neither Claude Code's stall timer nor
A1's `⚠` fires, and nothing stops it. A2 gives each role a time budget per activation, in
`policy.toml` `[deadline]` (Hayden's numbers, 2026-10-01):

| Role | Nudge | Stop |
|---|---|---|
| Explore | 10 min | 20 min |
| researcher, reviewer | 20 min | 40 min |
| writer | 30 min | 60 min |
| `default`: general-purpose, Workflow agents, plugin types | 30 min | 60 min |

The 2026-09-29 eval measured subagents at p50 3.8 and p90 13.2 minutes. Explore's nudge sits
below that p90, since a read-only search that runs past 10 minutes is usually lost; the others sit
at 1.5 to 2.3 times it. A6's `audit --monthly` measures them against the ledger. `stop_min` defaults to twice
`nudge_min`, and fractions are allowed, which lets the live case run in seconds.

**The clock** is the liveness index's `activation_start`. Every SubagentStart begins an
activation: the spawn, a SendMessage resume, or a teammate's next message. So a resume gets a
fresh budget, and that is how the lead grants more time. The role comes from meta.json at call
time (`customAgentType` for a teammate), as for every other policy rule, not from the index.

**The nudge.** Past `nudge_min`, the agent's next successful call gets one PostToolUse
`additionalContext`: report now, finish or hand back `partial`, because at `stop_min` every tool
but the report path is denied. It lives in `delegation-ledger hook`, behind the same `agent_id`
prefilter as the policy hook. The filter matches the substring anywhere in the payload, so a
main-thread call whose input or output contains `"agent_id"` still starts Python, which returns at
once.
- It reads the index first and returns once `nudged` is set, so after the nudge it never takes the
  lock again.
- Otherwise it sets `nudged` under the index lock and checks again there, because parallel calls
  race. Only the call that set it prints the nudge.
- It appends a `nudge` row. `fold` skips those as it skips `policy` rows, so `open`, `watch` and
  `audit` never read a nudge as a lifecycle event. `tail` shows them.
- SubagentStart pops `nudged`, so each activation gets its own nudge.
- It names the nudge and the stop apart ("past the 30 min nudge ... at the 60 min stop"). The
  first wording, "66.1 min of this activation's 30 min budget", read as the stop itself, and an
  agent quit at the nudge.
- It fails open throughout. A broken `[deadline]` means no nudge, while the policy hook fails
  closed on the same file.

**The stop.** Past `stop_min`, `subagent-policy` denies every tool except `[deadline] allow`, the
report path, with stop_and_explain, so the agent can still hand back `partial`. It runs before
every other rule, and it covers every tool, not only the policed ones (Hayden's call, 2026-10-01).
Otherwise WebFetch, WebSearch and the Task tools stay open, and an agent looping on the web never
stops. The report path is three tools:
- SubagentHandback, how a subagent reports;
- SendMessage, how a teammate reports and how the lead resumes an agent;
- ToolSearch, because SendMessage is deferred for a teammate. The teammate check found a stopped
  teammate whose ToolSearch was denied, so it could only report by calling SendMessage without
  its schema. ToolSearch only loads schemas, so a tool it loads is still denied (Hayden's call,
  2026-10-01).

`allow` may add tools, but `check_deadline` refuses a list without all three (from a Codex
review). An empty or misspelled list would otherwise load and deny the handback itself at the stop,
leaving the agent no way to report. Refused as malformed, the file fails closed for the policed
tools and keeps the report path open.

The deny brings its own footer instead of stop_and_explain's "rewrite the command", so it reads as
one message:

```
[subagent-policy] deadline (stop_and_explain): this activation has run 61 min, past the 60 min
stop for writer. Only SubagentHandback, SendMessage and ToolSearch are allowed now. Hand back a
`partial` report naming what is done and what is left. If the lead resumes you, the budget starts
over and every tool works again.
```

The check fails open on an unreadable index (no index, no clock) and never becomes a
`policy-error`. A malformed `[deadline]` table fails closed, like the rest of `policy.toml`: every
policed tool is denied, whatever the clock says. The tools it doesn't police (the handback,
SendMessage, WebFetch, WebSearch, ToolSearch) still pass on a broken file, as they always have, so a
policy bug can't swallow a report.

**Why `policy.toml`.** The policy hook enforces the stop, so a broken value must fail closed.
`liveness.toml` is a file of its own for the opposite reason: only `open` and `watch` read it, so
it fails open.

**The state dir is protected.** `{state_dir}` joined `[protect] write_denied`. It expands to
`$XDG_STATE_HOME/dotclaude` (default `~/.local/state/dotclaude`), wherever the ledger actually
writes. The OS sandbox covers only Bash, so a general-purpose agent's Write tool could otherwise
rewrite its own index and reset its clock.

**Checks run between calls,** so a long call that is already running finishes, and the stop lands
on the next one. The main thread is exempt. Codex keeps `codex-delegate --timeout`.

**Known gaps:**
- **The nudge rides only a successful call.** PostToolUse doesn't fire for a denied, failed or
  interrupted call, so an agent whose calls all fail past `nudge_min` meets the stop with no
  warning.
- **An agent with no index has no deadline.** Claude Code's helper agents (empty `agent_type`)
  never get one, and neither does an agent whose SubagentStart hook failed.
- **Workflow agents share `default`.** Their hook `agent_type` is `workflow-subagent` in every
  workflow, so one budget fits all of them.
- **A teammate of a built-in type has no role.** Its meta.json carries no `customAgentType`, and
  its `agentType` is its name, so its budget is `default` and the messages name it. Harmless
  today, since general-purpose's budget is `default`. Our own roles do carry `customAgentType`.

### Monthly audit (A6)

`delegation-ledger audit --monthly` is where A1's thresholds (`liveness.toml`) and A2's budgets
(`policy.toml [deadline]`) get retuned. It runs the enforcement checks above over 30 days, then
adds usage sections computed from the ledger and the agent transcripts, which replaces the eval's
scratch scripts. It shows distributions against the current numbers and never suggests new ones:
picking them stays a human call.

| Section | What it answers |
|---|---|
| coverage | how many agents and codex runs it counted, what it left out and why, and how many activations had a readable transcript |
| agents by type | the share of each role; `WARN` when general-purpose is over 25%, since it gets every tool and no report contract |
| teammates, named-spawn denials | is the `team-` prefix becoming a habit, and is A0 fighting real needs? |
| minutes per activation | per role: n, p50, p90 and max against its `[deadline]` budget, and how many ran past the nudge and the stop |
| longest call, longest silence | per kind, against `liveness.toml`'s `tool_min` and `silent_min` |
| reports | `report_ok` per checked role, from each agent's last stop |
| deadline | the agents nudged and the agents stopped, per role |

**An activation runs from a start to the last stop before the next start.** An agent that ends
with plain text in auto mode stops twice (P3 above), so its first stop isn't the end. A Codex run
stops once, so its stop closes it, and a resume that fails before it begins can't stretch the run
before. A stop with no start (an agent older than the ledger, or that failed resume) is counted,
not timed, and so is a start that no stop closed. Claude Code's helper agents aren't delegations,
so the audit skips their rows (an empty `agent_type`, from before the ledger skipped them).

**Agents count by distinct id, activations by start.** On 2026-10-01 reviewer had 30 agents and
34 activations, since a SendMessage resume starts a new activation. A teammate with no recorded
role (a built-in type, so its `agent_type` is its name) counts as general-purpose: it gets the
default policy, which is what the share warns about.

**Probes are excluded with an annotation** (Hayden's call, 2026-10-01). `delegation-ledger exclude
--id <id> --why probe` appends an `exclude` row, and the usage sections leave out every row that
matches all the keys it carries (`--id`, `--session`, `--name`). The exclusions live in the ledger,
beside this machine's data, not in the public repo. A `session_id` that isn't a UUID is hand-fed
hook input (an install check), and it drops out without one.

**`exclude` refuses what it can't match,** so a typo can't silently do nothing. `--session` with
`--name` singles out a main-thread `named-spawn` row, whose id is just `main`. Delegated agents
can't run it: `delegation-ledger` is in `excludedCommands`, which the policy denies them.

**After a hand-run live probe, exclude it.** The canary harness writes to its fixture's own state
dir and never touches the live ledger, but a probe run by hand in a live session does. The probes
already in the main machine's ledger from before A6 are excluded once, by hand. One agent there
reads like a probe by its name but was a real audit run, so it stays in.

**The enforcement checks read every row.** A probe the policy hook missed is still a miss, so the
exclusions apply only to the usage sections. One side effect: the 30-day window shows again a
main-checkout warning that a daily audit already showed.

**Silence is measured from the transcripts when the audit runs.** The longest call runs from a
`tool_use` to its `tool_result`, or to the stop. The longest silence is a gap between entries while
no call is open. Recording both in the stop row would outlive transcript cleanup, but it would put
work on every SubagentStop. `cleanupPeriodDays` is unset, so Claude Code keeps transcripts for its
default 30 days, and a 30-day window loses only its oldest edge; the coverage line counts what it
read. The liveness index can't help, since it is pruned after 7 days.

**Two thresholds are constants, not config.** `GP_WARN_SHARE` (0.25) and `MIN_SAMPLE` (20) sit in
`delegation-ledger`. The Stage 3 plan put the share in `policy.toml`, but a parse error there
blocks every delegated call, and these values only inform. A group with fewer than 20 activations
is marked `too few to retune`.

**Retuning waits for a month of ledger.** `due` asks for `audit --monthly` once the ledger's first
row is 30 days old and so is the last full monthly run (`audit.json` `monthly`), so the first
request lands on 2026-10-30. A run with a narrower `--hours` doesn't count. On 2026-10-01 only
reviewer, researcher and Explore had 20 activations; one reviewer ran past its 20-minute nudge, and
no subagent crossed `tool_min` or `silent_min`.

### Long waits (the watch guard)

**The gap.** A Bash command run with `run_in_background` stops at its `timeout`, 30 minutes by
default and 2 hours at most, and Claude Code then wakes the agent once. The wake-up note says to
start it again with a longer `timeout`, and ends: "If it already had the longest `timeout`
allowed, do not restart it." On 2026-10-02 a lead watching a long detached job hit the 2-hour cap,
followed that note, and ended its turn. Nothing woke it when the job finished. `codex-delegate`
had the same gap, worse: the wrapper stopped at the cap took Codex with it, since the kill takes
the command's whole process tree (the verified facts, 2026-10-02). Codex survives a stopped
wrapper only since the detached supervisor. Waiting is liveness, so the fix is enforcement.
`PLAN.md` has the design history and the options weighed.

**The parts.**
- **The waiter, `delegation-ledger wait`.** It records a *watch* (`<state>/watches/<id>.json`; the
  comment above `WATCH_STATES` in `delegation_common.py` documents its fields), polls the
  condition every 15 s with a heartbeat, and exits before the cap with the exact re-arm command,
  so it never gets the "do not restart" note. A last log line with no newline counts once the
  log has been quiet for a poll (its mtime): that catches a writer still writing, though not
  one that pauses mid-line for longer. The guard, whose verdict is final, never matches such
  a line; one that would change the verdict, ended or unmet, makes it uncertain instead ("its
  last line has no newline yet ..."), for a waiter to settle. A last line, matched, splits at
  its carriage returns as a complete line does. A run of more than 1 MB with no newline
  (`MAX_LINE`: a progress bar's carriage returns, say) is the exception, for both: it is
  matched as it stands, then dropped and read past, so memory stays bounded, and a pattern
  can miss, or match, where that cut falls. A log replaced by another file (a new inode, as a
  rotation by rename leaves) is read from its start, but a done line already seen stays seen,
  whatever the new file's size; the same file rewritten shorter is read again from the start,
  forgetting what was seen. A log that is gone (deleted at the job's exit, or renamed away
  with no new one yet) keeps what was seen, so a done line seen before still counts, and once
  the watch's pids are gone, so does a last line with no newline that the waiter had read,
  matched as settled. What the job wrote after the waiter's last read is lost with the log
  (the known gap "A log deleted at the job's exit loses its last poll").
  - Conditions: `--pid N` (repeatable: all have exited), `--file PATH` (it exists),
    `--log PATH --done RE` (a matching line; `--fail RE` fails it and `--stale MIN` ends it as
    stale), and `--codex RUN_ID` (Codex has ended; the waiter then runs `codex-delegate finalize`
    itself and decides by the stop row's `exit`).
  - Before it polls, it prints a launch line, flushed: `delegation-ledger: watch <id>. If this
    command is stopped, re-arm with delegation-ledger wait --resume <id> (run_in_background,
    timeout 7200000)`. The guard folds a killed waiter by it.
  - `--max MIN` defaults to 110 and can't go higher, which leaves room for a 5-minute finalize
    under the 120-minute cap. `--drop <id>` ends a watch. `--resume <id>` takes one over, but
    refuses a live waiter someone will hear from: its Claude process is live, whatever its
    session; or, with no process recorded, its session is live (the caller's counts), or it has
    no session either. A live waiter the guard marked `waiter_unheard` (after a crash and
    `claude --continue`, even once that process adopted the watch), one whose Claude process has
    ended, whatever its session, or one whose session has ended with no process recorded,
    reports to nobody, so it is taken over, and it steps aside (exit 3) at its next beat.
  - A new wait whose condition equals an unresolved watch's takes that watch over and says so,
    once it has, so a rerun after a kill doesn't leave the guard pointing at a second watch. The
    watch is the caller's: in its session, or left by its Claude process in a session that isn't
    live. That covers a rerun after `/clear`, before the guard's first stop adopts it, and a
    caller whose session is `unknown`, matched by its process alone. A caller with neither gets
    a new watch. A codex condition keeps its refusal instead.
  - It records the Claude Code process its exit notifies (`claude_pid` with its procStart) and
    that process's session, both from the parent walk in the known gaps. A waiter outside Claude
    Code records no process, dropping the last waiter's. A new wait with no process found
    records the session `unknown` and says the guard won't see the watch. One with a process but
    no session found records `unknown` and says nothing, since that process's guard adopts the
    watch by the process (`unknown` is never live). A `--resume` outside Claude Code keeps the
    watch's session, drops its `claude_pid` and says nothing, and so does a `codex-delegate
    resume` that takes its run's watch over; only a new watch records `unknown` and warns.
    `/clear` keeps the process but starts a new session id, and the guard adopts the watch into
    the new session (below). When it ends, it records `reported`: true while the watch's Claude
    process runs and the guard hasn't marked the waiter `waiter_unheard`, else false, so a
    waiter that outlived a crash has its end said by the guard and the nudge.
  - It refuses to run sandboxed, where its pids would belong to another PID namespace. It refuses
    a `--pid` that is pid 1, a kernel thread, another user's, or not running. It refuses a second
    watch on a codex run, naming the existing watch's `--resume` when nobody will hear that
    watch's waiter, by the `--resume` rule above: the waiter is dead, the guard marked it
    `waiter_unheard`, its Claude process has ended, or, with no process recorded, its session
    has.
- **The watch guard**, a main-thread Stop hook (`watch-guard`). For each of the session's open or
  acknowledged watches with no live waiter (its pid with its procStart, and a heartbeat no older
  than two polls plus a second; a background shell whose command holds the watch id counts too):
  - a condition that has ended in a way the guard can judge is recorded so and blocks once,
    since the waiter's notification never came, even when its lapse was acknowledged. A met one
    is done ("... is met, but its waiter had stopped ... Check the result and report it"); a
    failed or stale one says why ("Watch <id> (<desc>) ended failed: <why>. ..."). A codex
    watch with a stop row is done on exit 0, failed otherwise;
  - a codex run that ended with no stop row stays open, since its outcome is unknown until it
    is finalized, and blocks once, even when its lapse was acknowledged: "codex run <run> has
    ended, but its waiter had stopped, so the run isn't finalized. Re-arm the watch and its
    waiter finalizes it", with the `--resume` command. It records `end_blocked_at` so that
    block doesn't repeat; a first block on the watch is also its lapse's, acknowledged at a
    later stop. A re-arm or an adoption clears it (`dc.unblock`);
  - a `--log` verdict that a line further back than the log's last 1 MB, which is all the
    guard reads, could change (`unseen`) stays open and blocks once the same way, by
    `end_blocked_at`: "Watch <id> (<desc>) looks <done, failed or stale> (<why>). But <log> is
    longer than the last 1 MB the guard reads, and a line matching /<re>/ could be further
    back, so it can't tell. Re-arm the watch and its waiter reads the whole log and reports the
    outcome", with the `--resume` command (the known gap "A log condition is judged on the
    log's last 1 MB, by the guard" lists the verdicts). A `--fail` line in the tail still ends
    it failed;
  - a `--log` verdict, ended or unmet, that the log's last line, with no newline yet, would
    change if it is finished as it stands (`unfinished`) stays open and blocks once the same
    way: "Watch <id> (<desc>) looks <done, failed, stale or unmet> (<why>). But <log>'s last
    line has no newline yet and matches /<re>/, and it may be the start of a longer line, so
    the guard can't tell. Re-arm the watch and its waiter reads that line once it settles and
    reports the outcome", with the `--resume` command (`PARTIAL`). That line is a `--fail`
    one, or the done line when it is all the condition lacks. On a watch with no pids and no
    `--stale`, whose verdict nothing else ends, the unmet case is the only way the guard says
    such a line;
  - a codex run that never started (its wrapper died before Codex did, leaving no `codex.pid`) is
    recorded failed and blocks once, saying to run `codex-delegate resume <id>` again, or for a
    first turn to run `codex-delegate run` again, which gets a new run id;
  - anything else (the condition is unmet, or the codex run still runs) is a lapse, which
    blocks once with the re-arm and drop commands;
  - a lapse block, or a block on an end the guard can't judge, says every message due for its
    watch at that stop, never one in place of another (`due_text`). After a detached waiter
    that stopped early with an error (`end_error`), the first such block on the watch says the
    error ("the guard's detached waiter failed: <why>"), then its own message: the lapse's,
    `CODEX_ENDED` for a codex run that ended unfinalized meanwhile, or a `--log` watch's
    uncertain or partial one. A recorded end (met, failed, stale, a codex stop row, a run that
    never started) says only its own text: it replaces the error, whose re-arm or drop is moot
    once the watch has ended, and the job's outcome is still said. So a lead who drops the
    watch, as the error allows, has still been told a codex run needs finalizing. A codex run
    gone from the ledger, which otherwise skips the watch (`Undecidable`), says the error with
    the lapse.
    The error is said once (`blocked_at` marks it, and the waiter's failure clears it), and
    each other message keeps its own marker, so a codex run that ends after that block says
    `CODEX_ENDED` alone. The commit builds the text from the watch as it re-reads it under
    the lock, so an error recorded after the gather is said too;
  - **the detached waiter.** When a later stop acknowledges a lapse (the lead didn't re-arm),
    the guard also starts `delegation-ledger wait --resume <id> --detached <session>
    --claude <pid>:<procStart>` (`spawn_waiter`): a fixed argv and no shell, double-forked
    (fork, `setsid`, fork, the middle process exits at once) so it is reparented away from the
    hook at once and the hook's timeout kill can't reach it, with `/dev/null` for its stdio and
    no other descriptor of the hook's. An exec that fails is said down a close-on-exec pipe and
    logged, and so is a fork that fails, in the hook or in its middle process; either way the
    stop goes on with the plain ack. A start means only that it exec'd: the waiter itself
    logs a refusal or an error to `delegation-ledger.err`, as the ack says.
    The waiter takes the watch only while it is still an acknowledged lapse in that session
    with no live waiter (a re-arm, or a twin's detached waiter, wins), under the guard's
    session and Claude process, and marks it `waiter_detached`. It waits up to a day
    (`DETACHED_MAX_MIN`), reading the whole condition as any waiter does, and records its end
    with `reported` false and how it ended (`end_why`, the line its exit would have printed),
    since its exit reaches no one. It reads a log 8 MB at a time (`SCAN_CHUNK`), beating
    between chunks, so a long first read doesn't go stale, and holds at most 1 MB of a line
    with no newline (`MAX_LINE`, above), so it doesn't hold the log in memory either.
    `dc.ended_unheard` counts the flag, so the guard's next stop in that session says the end
    ("ended <state>: <why>. The waiter the guard left watching it ..."; for a codex run, also
    `codex-delegate status <run>` and the report's path, by run id whatever the `--desc`),
    also when a `/clear` left the watch in this process's old session. A re-arm by the lead
    takes the watch over from it (`refuse_a_live_waiter` lets it), and it steps aside at its
    next beat with no end. At its max it lapses like any waiter: its beats had reopened the
    watch, so the next stop blocks on the lapse and the one after starts another, once per
    lapse. One that stops early records why (`end_error`) when it can, and reopens the watch;
    the next stop says that ("the guard's detached waiter failed: <why>"), with that block's
    own message, unless it records the job's end (above), and the guard starts another only
    after one that ran to its max (`respawn_refused`, by `detached_at` and its last
    heartbeat). The ack says it started, and the views label it "the guard's detached waiter";
  - first, it adopts any unresolved watch recorded under its own Claude Code process in a
    session that isn't live (a `/clear`, or a watch recorded with no session), moving it into
    this session in the commit pass and logging it. A live session's watch is never adopted,
    whatever the pids say, and the commit checks the process and the liveness again under the
    lock. It finds its process by the same parent walk as the waiter, so a nested `claude -p`
    that inherited the lead's `CLAUDE_PID` finds itself, not the lead;
  - it also adopts this session's watches whose Claude process has ended (a crash, then
    `claude --continue`), recording itself as their Claude process. A waiter whose process
    still runs reports to a process that's gone, so the watch is marked `waiter_unheard` and
    blocks once: "Watch <id>'s waiter was started by a Claude Code process that has ended, so its
    exit won't reach you. Re-arm it", with the `--resume` command, unless the same stop
    records the watch's end, which it says instead. That goes by the waiter's process, not its
    heartbeat, so one a suspended VM left stale is marked too, and `--resume` can take it over.
    A dead waiter is a lapse, as above;
  - adoption, either kind, clears the watch's lapse record and reopens an acknowledged lapse
    (`dc.unblock`): the adopting conversation never saw the old block, so the lapse blocks once
    there. That can't repeat, since an adopted watch is then this process's, in this session;
  - a watch of this session that ended (done, failed or stale) in the last 7 days while no Claude
    process listened blocks once, "Check the result and report it", and is recorded `reported`.
    Nobody listened when its waiter was `waiter_unheard` or its Claude process has ended, and
    `reported` is false. A waiter records it true when its Claude process runs as it ends, and
    so does the guard for an end it says, so a crash after the news arrived doesn't repeat it.
    A watch with no `reported` at all ended before the field existed, and counts as reported,
    so it never shows.
- **The kill catch**, in the same hook. Each stop reads the transcript on from where the last one
  stopped (`kills/<session>.json` holds the offset), searching the raw bytes for
  `task-notification`. A notice with `<status>killed</status>` at the background time limit blocks
  once per task id. A killed `delegation-ledger wait` or `codex-delegate` folds into the watch
  its launch line names, found anywhere in the first 4 KB of the command's output file. A waiter
  with no launch line there falls back to the watch its `--resume` names, else the one created
  within 120 s after the launch, told apart by `--pid`, `--file` or `--log` when several were.
  Unfolded, a codex kill says Codex keeps running and gives the run's watch to re-arm, or
  `wait --codex` with the run id when it has no watch (refused while a watch file can't be read:
  the duplicate refusal above), or `codex-delegate status` to find the run when even the run id
  is unknown.
- **`codex-delegate`'s own watch.** `run` and `resume` record a `{codex: run_id}` watch whose
  waiter is the wrapper itself. Before Codex starts they print the launch line,
  `codex-delegate: run <run_id>, watch <watch_id>. If this command is stopped, Codex keeps running:
  delegation-ledger wait --resume <watch_id>`, and they heartbeat the watch until the stop row is
  written. At `--max-wait` (110 minutes at most) the wrapper prints the re-arm line and exits 75,
  and Codex runs on. A resume refuses while Codex runs, and finalizes an ended turn before it
  starts the next.
- **Codex runs detached from its wrapper.** `run` and `resume` start a supervisor by a double
  fork (fork, `setsid`, fork, and the middle process exits at once), so it is reparented out of
  the wrapper's process tree, which Claude Code's time-limit kill takes whole. It starts Codex
  with the same command as before (the `systemd-run` memory scope and `timeout`), events to
  `events.jsonl`, stderr to `stderr.log`, and the prompt on stdin. It writes Codex's pid to
  `<out>/codex.pid` at once, so a wrapper killed before `thread.started` still leaves a run that
  reads as running, then waits and writes `<out>/codex.rc` with Codex's exit code. It holds none
  of the wrapper's descriptors.
  - The wrapper polls: `codex.rc`, or Codex and its supervisor both gone with none, which means
    the supervisor was killed and the exit code is unknown. `--timeout` is the `timeout` in the
    command, inside the detached tree, so it holds after the wrapper exits too.
  - Ctrl-C at a terminal still stops Codex: the wrapper passes SIGINT on to it, checked by its
    procStart. Claude Code stops a background command with SIGTERM and then SIGKILL, never
    SIGINT (the verified facts), so that can't undo the detach.
  - A killed wrapper, even its whole tree, leaves Codex running, and the re-arm gets the full
    result: `wait --resume` waits for Codex, finalizes the run with the exit code from
    `codex.rc`, and exits with its verdict. `finalize` takes it from there too; without it the
    stop row's `rc` is null.
  - **To stop a run on purpose**, run `codex-delegate cancel <run_id>`: stopping the background
    task no longer stops Codex. Under the run's finalize lock it checks Codex's pid by its
    procStart, sends SIGTERM (the `timeout` heading the command passes it to Codex's process
    group), and SIGKILLs the group after 5 s. It writes a stop row with `status: cancelled`
    and drops the run's watch, so neither the guard nor the nudge names it. It exits 0 once
    the run is stopped, and 2 for an unknown run, one that has ended, one whose Codex hasn't
    started or can't be verified (no procStart recorded), or when the run's finalize lock
    stays busy past 4 minutes (it then says to run cancel again). A wrapper still polling
    leaves that stop row be: it writes no start, detached or stop row for the turn after it,
    and exits 1. A stop row carries a `status` (`finished`, `crashed` or `cancelled`), so a
    later turn's stop replaces a cancel's in `status`, `open` and `watch`. An older
    codex-delegate's finish and crash rows carry none, and `fold` reads a stop row without one
    as clearing an earlier cancel's `status` and `error`, so a run resumed after a cancel
    doesn't read cancelled.
- **The allow rule.** The baseline's `permissions.allow` holds `Bash(delegation-ledger wait *)`,
  so a re-arm never stops at a permission prompt. The waiter must run as a bare command: a `cd`,
  a redirect or `$(...)` keeps the call in the sandbox, where it refuses to run.
- **The session-start nudge**, a systemMessage for Hayden, not the model. `delegation-ledger due
  --hook` names, in its numbered line, up to three of the open or acknowledged watches whose
  waiter's exit reaches nobody, oldest first, with a count of the rest, and one
  `wait --resume <id>` and `wait --drop <id>` template (`delegation_checks.left_watches`): "<n>
  watch(es) whose waiter's exit reaches nobody: <id> (<desc>), ... Pick one up with ..."
  - A watch is named when `dc.watch_orphaned` says so: the guard marked its waiter
    `waiter_unheard`, whose exit still goes to a process that ended, even once a continued
    process adopted the watch; the Claude process it was recorded under has ended; with no
    process recorded, its session isn't live (the starting one counts as live); with neither a
    process nor a session, its waiter is dead. That holds whatever its waiter's state, since a
    bare waiter can outlive a SIGKILLed Claude Code; a live waiter is marked "its waiter is
    still running".
  - It names a watch even when a running session's guard will adopt it, as after a crash and
    `claude --continue`, whose first stop blocks on it too: redundancy over silence. It names
    the same watches at every session start until each is re-armed or dropped.
  - A second line names up to three watches that ended (done, failed or stale) in the last 7
    days while no Claude process was listening and aren't reported yet (`dc.ended_unheard`),
    oldest end first: "<n> watch(es) ended while no Claude Code process was listening: <id>
    (<desc>, <state>), ... Check the results." It records the ones it names `reported`, so each
    shows once; a headless `-p` session records nothing. It leaves out only the starting
    session's own, which this process's guard says to the model at its next stop. So after a
    crash and a plain `claude` (a new session id), Hayden still hears of a leftover waiter's
    end; that session's model doesn't.
  - `delegation-ledger watch` and `open` list, in one `watches:` block, every unresolved watch,
    however old, and the ended ones nobody heard, within their horizon, until they're reported.
    A watch whose waiter is dead, or alive but heard by nobody (`dc.watch_orphaned`), shows its
    re-arm command, so the model can find what the nudge tells only Hayden.
- **The shim logs.** `hooks/watch-guard.sh` appends Python's stderr to `delegation-ledger.err`,
  falling back to `/dev/null` when that file can't be written, so a missing link or an import
  error shows there and in the quick canary instead of leaving the guard silently off. The
  canary runs the shim with a throwaway `XDG_STATE_HOME`, so a guard's routine log line (an
  adoption, say) in the real file can't fail it, and it quotes the last line the shim logged.

**Exit codes.**
- `wait`: 0 done; 1 the job failed (a `--fail` match, its pids exited with another condition
  unmet, a codex stop row with a nonzero `exit`, or the codex run never started); 2 the log went
  stale; 3 this waiter stepped
  aside (its watch was taken over, dropped or deleted); 64 bad usage, including a sandboxed call;
  70 an internal error, or nothing could be decided, with the watch left open; 75 still running at
  `--max`, with the re-arm line.
- The details behind SKILL §5's list: `codex-delegate` exits 5 when it stopped at `--max-wait` with
  its watch dropped or taken over, and 75 when it stopped there still running. While Codex runs,
  SIGTERM or SIGHUP makes it exit 143, leaving the watch open for the guard; Codex runs on. It
  appends a `detached` row with Codex's pid first only when the run's finalize lock comes free
  within a second (`DETACH_LOCK_S`) and the turn has no stop row, so a signal during a cancel
  (which holds that lock while it stops Codex and drops the watch) or after one (whose stop row
  ended the turn) writes no row. Outside
  that window (before Codex starts, or while it finishes) the signal kills it with no row, and
  a shell reports 143 for SIGTERM, 129 for SIGHUP. A wrapper whose run was cancelled meanwhile
  exits 1. `cancel`'s exits are under "To stop a run on purpose", above.

**How a lead uses it.** Launch every waiter, and every `codex-delegate run` or `resume`, with
`run_in_background` and `timeout: 7200000`, so it exits on its own before the cap:

```bash
delegation-ledger wait --pid 12345 --desc "the build"   # a pid from outside the sandbox
delegation-ledger wait --log build.log --done '^BUILD OK$' --fail '^ERROR'
delegation-ledger wait --resume <id>                     # the re-arm line's command, exactly
delegation-ledger wait --drop <id>                       # stop watching
```

On exit 75, run the printed command exactly. Take the pid from a command run outside the
sandbox: a sandboxed command's pids belong to its own namespace and name another process here.
The waiter refuses one that is pid 1, a kernel thread, another user's or not running, and it
records each pid's command name, so a wrong one that slips through shows in `watch`.

**How a stop runs.** The guard works in three phases, so what it records it also says:
- **Gather**, read-only, within 3 s: verdicts, the transcript scan, launch lookups and log tails.
  Once the budget is spent it takes no new item, and a kill whose launch lookup was cut off gets
  the plain reason.
- **Commit**, in one pass under `kills/<session>.lock` and then `watches/.lock`, each wait
  bounded. The adoptions and every watch's item are one update of the watches, so a busy lock
  means nothing is recorded or said this stop. Each watch is re-read under the lock, so a
  waiter that re-armed meanwhile wins.
- **Print**: one block that numbers every new item, and a `systemMessage` for the lapses it
  acknowledged.

Its once-per-item rules:
- A lapse blocks once. It records `blocked_at`, a digest of the stop's `prompt_id` and
  `last_assistant_message` (`blocked_stop`), and the transcript's size. A later stop (another
  digest) lets it through, marks it acknowledged and warns once; later stops say nothing until
  its condition ends, which blocks once more, or a guard adopts it into a new conversation,
  which clears the record (`dc.unblock`) and blocks once afresh. A twin guard in the same stop
  gets the same payload, so it neither blocks nor acknowledges. With neither field in the
  payload, a grown transcript marks a later stop, and with no size, 60 s.
- A kill blocks once per task id, recorded in `kills/<session>.json`.
- It decides by these records, not by `stop_hook_active`, so a doubled registration can't loop and
  another hook's block can't swallow this one.
- It fails open. An error on one item is logged to `delegation-ledger.err` and skips that item;
  any other error lets the stop through.
- Where it can't see pids outside its own (a sandboxed run, `pids_visible`: `SANDBOX_RUNTIME=1`,
  or an unseen `CLAUDE_PID` with no live Claude process among its parents), it says nothing,
  since every waiter and Claude process would read as dead. A stale inherited `CLAUDE_PID`
  under a live Claude process doesn't silence it.

**Who hears a watch.** The rule is redundancy over silence: every lapse and every end reaches
the model or Hayden at least once, and a duplicate notice is cheap. The model hears a waiter's
exit notice (a background command that ends starts a turn) and the guard's blocks. Hayden hears
the guard's ack (its Stop `systemMessage`) and the session-start nudge (`due --hook`'s
`systemMessage`, at `startup`, `resume` and `fork`). Hayden also sees every block the guard makes,
so a block in "The model hears" reaches both (the verified facts, "Stop output"). "Its Claude
process" is the one the watch was recorded under (`claude_pid`).

| Situation | The model hears | Hayden hears | Code path |
|---|---|---|---|
| A normal exit: the waiter ends done, failed or stale while its Claude process runs | The waiter's exit notice, which starts a turn if the session is idle | Nothing | `Waiter.end` records `reported` true; the guard reads only unresolved watches and unreported ends |
| A lapse at `--max` | The exit-75 notice with the re-arm line. If the lead stops without re-arming, one block with the re-arm and drop commands | The ack at the next stop after that block, then the nudge at every session start once its Claude process has ended | `watch_pending` (a lapse), `commit`'s `record` (`blocked_at`, then `later_stop` and `ACK_MESSAGE`); `left_watches` (`watch_orphaned`) |
| A lapse already acknowledged | If the stop that acknowledged it started the guard's detached waiter: nothing while the job runs; once it ends, the waiter (which reads the whole condition, the whole log too) records the end unreported, and the session's next stop blocks once to say it ("The waiter the guard left watching it ... recorded that"). If no detached waiter runs (its start failed, or the lapse was acknowledged before it existed): nothing until a stop finds the condition ended from the guard's own read, however it ended (met, failed, stale, its codex run stopped, ended or never started, or an outcome a line further back than the log's last 1 MB could change); that blocks once more. A detached waiter at its day's max lapses, and the lapse blocks again. One that stops early reopens the watch: the next stop blocks once to say the error it recorded ("the guard's detached waiter failed: <why>"), also on a codex run that has left the ledger, or, after a SIGKILL, which records nothing, the plain lapse, in one block with that block's own message (a codex run that ended unfinalized, a log's uncertain or partial outcome); a recorded end replaces the error and says the outcome; the stop after that acknowledges it with the plain ack and starts no other. A codex run that ends after that block blocks once more, saying it ended, not the error again. A `--log` verdict, ended or unmet, that the log's last line, with no newline yet, could change if it is finished as it stands blocks once too, even acknowledged ("its last line has no newline yet ..."). A `/clear`, or a crash and `--continue`, gives the new conversation one block again (rows 5 and 6). Known gaps: "An acknowledged lapse is heard at a stop, not at the moment", "A log condition is judged on the log's last 1 MB, by the guard" | The ack, which says a detached waiter started; the nudge at every session start once its Claude process has ended; a detached waiter's end, at the next start of another session, again at each start until its process's guard says it | `commit`'s `record` (the ack), `respawn_refused`, `spawn_waiter` (`DETACHED_ACK`, or `ACK_MESSAGE` when none started), `wait --detached` (`Waiter.take`, `refuse_unless_left_to_the_guard`, `waiter_detached`, `Waiter.end`), `dc.ended_unheard`, `decide` (`DETACHED_ENDED`); `watch_pending` (an end: `MET_REASON`, `JOB_ENDED`; one left open and said once by `end_blocked_at`: `CODEX_ENDED`, `unseen` and `UNCERTAIN`, `unfinished` and `PARTIAL`; a detached waiter that stopped early: `detached_failure` and `DETACHED_FAILED`, then `respawn_refused` and `ACK_MESSAGE`); `commit`'s `record` (`due_text`: every message due, from the watch re-read under the lock); `Waiter.fail` (reopens the watch); `left_watches`, `mark_reported` |
| A kill at the time limit (a waiter or `codex-delegate` launched with a shorter `timeout`) | Claude Code's kill notice, then one block at that turn's stop: the kill folded into the watch's lapse item, or the kill alone when the watch blocked before | As for a lapse: the ack, then the nudge once its Claude process has ended | `kill_pending`, `map_kill` (the fold, by the launch line), `commit_kills`; `watch_pending`, `record` |
| `/clear` (or an in-process `/resume`), then a stop | A live waiter's exit notice, to the same Claude process (assumed across the switch; see the known gaps). A live detached waiter's watch is only moved into the new session: nothing blocks while it runs, no exit notice comes, and its end is said at a stop (`DETACHED_ENDED`), also when it ends before that first stop. A dead waiter's watch is adopted into the new session at the first stop and blocks once as a lapse, even if it was blocked or acknowledged before: adoption clears that record | Nothing: the nudge runs at `startup`, `resume` and `fork`, not at `clear`, and a running Claude process orphans none of its watches | `left_by_clear` (in `decide` and `adoption`), `dc.unblock`, `watch_pending`, `record`; `watch_orphaned` |
| A crash, then `claude --continue` | At the first stop, the new process adopts the session's watches and clears their lapse records. A waiter whose process still runs is marked `waiter_unheard` and blocks once (re-arm it), unless the same stop records the watch's end, which it says instead; a dead waiter blocks once as a lapse, even one acknowledged before the crash; a watch that ended meanwhile blocks once (check the result). Known gap: this rests on `--continue` keeping the session id | The nudge at the new process's start names the session's unresolved watches, even those the guard will adopt, and keeps naming one whose waiter is `waiter_unheard` at every start until it is re-armed, dropped or ended. It leaves the session's unreported ends to the guard | `crashed`, `adoption` (`dc.unblock`; `UNHEARD_REASON` unless the commit records the end), `watch_pending`, the guard's `ended_unheard` (`ENDED_UNHEARD`); `left_watches` (`watch_orphaned`, which counts `waiter_unheard`) |
| A crash with nobody continuing | Nothing | The nudge at the next start of any session: the unresolved watches at every start until each is re-armed or dropped, and, once, each end a waiter recorded after the crash, if that start comes within 7 days of the end (known gap: "An end nobody heard is said for 7 days") | `Waiter.end` (`reported` false: its Claude process is gone), `left_watches` (`watch_orphaned`, `dc.ended_unheard`), `mark_reported` |
| A crash, then `--continue`, then `/clear` before the first stop | Nothing: the new process's guard runs in the new session, where it adopts neither the crashed process's watch (`left_by_clear` needs its own process) nor the old session's (`crashed` needs its own session) | The nudge names the unresolved watches at the continued start and at every start after. An end in the crashed session waits for a later start: another session's nudge names it, or, if Hayden resumes that session, its guard says it to the model. Delayed, not silent | `left_by_clear`, `crashed`; `left_watches` (it skips the starting session's ends) |
| A wait outside Claude Code (a plain terminal, a tmux pane) | Nothing for a new watch, which records the session `unknown` and warns that the guard won't see it. A `--resume` there keeps the watch's session: a running session's guard still blocks on its lapse, but no guard sees an `unknown` one's | Its exit, in that terminal. The nudge names the watch at every session start once nobody will hear it: an `unknown` one once its waiter has died unresolved, a session's while that session isn't running. A normal end isn't named: whoever ran it heard it | `claude_identity` (no process), `Waiter.take` (drops `claude_pid`), `watch_orphaned` (no process: the session, else the waiter, decides), `dc.ended_unheard` (needs a process) |
| A codex run detached at `--max-wait` | The wrapper's exit-75 notice with the re-arm line, while Codex runs on. If the lead stops without re-arming, one block while Codex runs (a lapse), and once Codex has ended with no stop row, one block saying to re-arm so the waiter finalizes the run, even after the lapse was acknowledged; a first block on the watch counts as both. The re-armed waiter's exit notice carries the full result | As for a lapse: the ack, then the nudge once its Claude process has ended | `codex-delegate`'s `supervise` (`AT_MAX_WAIT`); `watch_pending` (`codex_progress`, `CODEX_ENDED`), `record` (`end_blocked_at`); the waiter's `codex_end` (`codex-delegate finalize`, rc from `codex.rc`) |
| A `--log` job whose log is longer than 1 MB, no waiter alive | One block, even after the lapse was acknowledged, when a line further back than the guard reads could change the verdict: a done one with a `--fail` pattern, a failed or stale one lacking only the done line, or a stale one with a `--fail` pattern. It says what the guard saw, which lines could be further back, and to re-arm the watch or drop it; a first block on the watch counts as the lapse's too. The re-armed waiter, or the detached waiter the guard starts at the ack, reads the whole log; the first's exit notice says how it ended, the second's end is said at the next stop. A `--fail` line in the tail, or a verdict the cut can't change, is an end as usual; an unmet one is a lapse. Known gap: "A log condition is judged on the log's last 1 MB, by the guard" | As for a lapse: the ack, then the nudge once its Claude process has ended | `log_tail_cursor`, `watch_pending` (`unseen`, `UNCERTAIN`), `record` (`end_blocked_at`); `spawn_waiter`; `dc.unblock` (a re-arm or an adoption clears it) |
| A `codex-delegate` wrapper killed (at the time limit, or its whole process tree) | Claude Code's kill notice, then one block saying to re-arm the watch: the watch's lapse item, with the kill folded into it, or unfolded, the kill's own item, which says Codex keeps running. Codex does keep running, since its supervisor is out of the killed tree, and the re-armed waiter finalizes the run with its exit code and delivers the result | As for a lapse: the ack, then the nudge once its Claude process has ended | `launch` (the double fork), `supervisor` (`codex.rc`); `kill_pending`, `map_kill` (`CODEX_REARM`), `watch_pending`; `codex-delegate finalize` |
| An end while the session sits idle forever | The waiter's exit notice starts a turn, and that turn's stop runs the guard. An end only the guard would say (an unheard waiter's, a detached waiter's, or a condition that ended with no waiter) waits for a stop, which an idle session doesn't have | A `waiter_unheard` watch: named at every start while it is unresolved, then its end once, at the next start of another session (within 7 days). An end nobody heard otherwise (its Claude process gone): that same once. A detached waiter's end: named at the next start of another session even while its Claude process runs, and again at each start until that process's guard says it. A condition that ends after an acknowledged lapse with no detached waiter: the nudge only once the Claude process has ended. Known gaps: "An acknowledged lapse is heard at a stop, not at the moment", "A detached waiter's end, in a session that never stops again, is heard by the nudge" | `Waiter.end`; the guard runs only at a stop; `left_watches` (`watch_orphaned`, `dc.ended_unheard`), `mark_reported` |

**The live re-arm is a manual check.** `claude -p` kills background shells about 5 s after its
final result, so `tests/delegation/run.py` can't hold a wait across turns. A dated item in
`due.toml` asks for it by hand in an interactive session, a month out. So does a second one for
the Codex kill probe: a `codex-delegate run` killed at a 60 s `timeout` must leave Codex
running, and its re-arm must finalize it with a report (`due.toml` has the steps). A dated item
fires by date only, so the session-start line that says the full canary is due after an upgrade
names both checks too.

### Early reports (the wait check)

**The gap.** On 2026-10-31 (2.1.316) a subagent ran `./wait.sh` in the foreground with a
10-minute `timeout`. At 180 s Claude Code moved it to the background. The agent read the still
empty output file, handed back "not written", then was woken by the completion notice 97 s later
and did the work. Its corrected handback was refused ("your report was already delivered"), so the
lead heard the opposite of what happened (probe session 668e9503, agent a6301324f3813f8b5). The
brief's old advice ("run it in the foreground, up to the Bash tool's 10-minute limit") doesn't
hold: a foreground call that outlives its `timeout` is moved to the background, and a background
agent's timeout can be cut to 3 minutes (see the verified facts).

**The check.** `report-check` reads the agent's own transcript. A command is the agent's when one
of its tool results holds one of Claude Code's background lines: `Command running in background
with ID: X` (`run_in_background`), `Command was moved to the background (ID: X)` (the cap, or a
queued message), `Command did not complete within its Ns timeout and was moved to the background
(ID: X)`, or `Command was manually backgrounded by user with ID: X` (Ctrl+B). Each names the
output file. The line counts only where Claude Code puts it: a Bash result is the command's
stdout, its stderr, then the note, so the note is the result's last line (or is followed only by
a "Session cwd" hint), `run_in_background`'s opens the result (nothing has printed yet), and the
last match is the note, which is one line. When the entry's `toolUseResult` has a
`backgroundTaskId`, it must name that id. Otherwise the note must end the result and not be in the
`toolUseResult`'s `stdout`: a real launch's `stdout` is empty (the incident's was `""`), while a
command that prints note-shaped lines, such as a transcript dump, has them there.
`toolUseResult` is often absent (0 of 8 tool results in probe a, 9 of 9 in the incident, all
2.1.316), so the position is what rules most of those out (review rounds 3 to 5). A `backgroundTaskId` with no note counts too, its output unknown. A wait call that was
itself moved (a message arriving mid-wait moves the running call) isn't a command to wait on.

A command has ended, as far as the agent is concerned, when:
- a task notification for it is in the transcript;
- its output file ends with `[killed]` (a TaskStop, or the kill at a final response, neither of
  which leaves a notice);
- or its launch is older than any background command can run (2 hours, plus 10 minutes of
  slack), which covers a Claude Code process that died first.

An `[exited with code N]` line alone isn't enough (review round 2): the notice is written right
after the tool result that shows the end (entries 34 and 35, 33 and 34, 35 and 36 in three live
runs), so an exit line without one came after the agent last looked, and the report it is sending
may be the incident's "not written". Rounds 3 and 4 also counted an end shown through a later
call (a `cat`, a `tail`, a task-output call), and both rounds' mediums were false passes in that
code. Hayden dropped it (2026-11-01): the notice already covers a `cat` or `tail`, and the one
case it alone covered, a task-output tool that suppresses the notice, was never seen in a
subagent. Without it, that case costs two refusals and a note that may be wrong, never a wrong
report passed silently.

A Bash call in the agent's latest message whose result isn't in the transcript yet counts too,
named by its command. In the second live `early` run the agent sent the launch and the handback
in one message, and the launch's result was written after the handback's hook read the
transcript (the calls themselves ran in order). That holds for a foreground call in the same
message, which may have been moved, and whose result the report hasn't seen either way. Only the
latest message counts, so a call that never got a result (an interrupted stream) can't pin the
agent. In a fork (a transcript with a `fork-context-ref` entry before any message), only what
follows its first `<fork-boilerplate>` entry counts, and a fork transcript with no such entry
counts nothing (fail open). A SubagentStop with no meta.json isn't wait-checked: a plain
subagent's exists by then, and the stop may be a teammate's per-message one. A report while one
hasn't ended is sent back, at the handback (auto mode) or at SubagentStop (other modes), naming
the command and its output file and saying how to wait. An auto-mode stop with text (the agent
ended its turn instead of handing back, as in the first live run's Monitor turn) is checked too:
its block keeps the agent going in place of the hand-back nudge, and spends one of the shared
refusals. The live `early` case runs both paths: in `acceptEdits` the stop was refused in 3 of
3 runs, so the final-response kill hadn't reached the command's file when the hook read it.
That order is observed, not documented: if a later version kills first, the file reads
`[killed]` and the early report passes unrefused (fail open).

**How the agent waits.** The live `early` case found the first advice (`sleep 120; tail -n 2
<file>`) refused by Claude Code itself: it blocks a Bash call whose first part is a bare `sleep`
of 25 s or more ("Do not chain shorter sleeps"). The agent then started a Monitor and ended its
turn, which only drew the hand-back nudge, and it judged the command dead from a sandboxed `ps`
that can't see it. So the refusal now gives one bounded foreground call to repeat until the file
ends:

```
timeout 110 sh -c 'until tail -n 2 "<file>" | grep -qE "^\[(exited with code|killed)"; do sleep 2; done'; tail -n 3 "<file>"
```

It also says to judge by the file, not `ps`, and not to end the turn on a Monitor. The bound
stays under the Bash tool's 2-minute default timeout, so the wait isn't moved to the background
itself (review round 1). Claude Code's own background note says the same ("wait with one
foreground shell command that blocks until the output file shows what you need"). The policy
allows the call for researcher, general-purpose and writer, and BRIEF.md and this page quote it as
the hook gives it (tests in `test_report_check.py`).

**Why every subagent.** The schema check covers our four roles because only they end with the
JSON contract. A report that misses a running command's result misleads the lead whatever the
role, and the incident's agent was a custom one. So the wait check covers every subagent but an
agent-team teammate (Hayden, 2026-11-01).

**Why the cap is shared.** A subagent that ends without a delivered report gets 3 nudges, then the
report is lost. Two refusals from each check could exceed that, so the wait and schema refusals
share one counter of 2 (Hayden, 2026-11-01). The counter is per activation: it is stored with
the activation's start from the ledger's index, so a SendMessage resume gets its two refusals
again, while a hook registered twice still converges within one activation (review round 4; the
counter's old form, the value alone, reads as the current activation's). A report the cap lets
through while a command still
runs isn't silent: the hook returns `updatedInput` with a `[report-check] Note for the caller`
naming the command and its output file. A probe showed the lead receives the edited message. A
report that is one whole-message JSON value is fenced first, so `extract_report` still finds it. Past
the role's deadline stop the wait refusal is skipped and only the note is added, since the policy
then denies every tool but the report path and the agent couldn't wait. A SubagentStop can't
change the message, so there a report past the cap passes as it is.

**What it can't see.** It knows only Claude Code's own background tasks: a command an agent
detaches inside a foreground call (`cmd &`, `nohup`, `setsid`) is invisible to it, as to Claude
Code, and BRIEF.md's rule is the only guard there. A tool result whose last line is a launch note
and that has no `toolUseResult`, which only Claude Code's own note should produce, reads as a
launch. That costs at most the shared refusals, and only while the named output file exists
without `[killed]` and no notice names it, for at most the 2-hour bound. A harmless Bash call
sent in one message with the report (an `ls`) costs one refusal too. A transcript or output file
it can't read, or any error while reading them, counts as no running command (fail open), and the
schema check still runs.

## Verified facts the design rests on

First checked against Claude Code 2.1.285 and Codex CLI 0.154 on 2026-09-30, then re-run on each
version since with the full live harness. A fact added later names its own version. "Probe" means
a live `claude -p` run with a real sandbox. Where the docs and the binary disagree, the binary
wins.

- **Grep and Glob:** on Linux and WSL they are absent by default. They come back for a subagent that
  lists them in `tools` and leaves out Bash
  ([tools-reference](https://code.claude.com/docs/en/tools-reference), "Glob tool behavior").
- **Explore override:** "A user or project subagent named `Explore` overrides the built-in and keeps
  its own `model` field" ([sub-agents](https://code.claude.com/docs/en/sub-agents)). The live harness
  shows this: under a haiku lead, the Explore transcript runs on sonnet.
- **Built-in Explore** (read from the 2.1.285 binary): it denies only the edit tools, keeps Bash, and
  has `omitClaudeMd: true` and `model: inherit`. Its prompt forbids writes in prose.
- **Team bypass:** "a subagent that Claude spawns from the main conversation with a `name` launches as
  a teammate instead, unless the call is a fork or passes `isolation` on the call itself"
  ([sub-agents](https://code.claude.com/docs/en/sub-agents)).
- **Teammate mode:**
  - the binary's default is `in-process` (the docs say so too);
  - all 89 recorded teammates (rechecked 2026-09-30) in `~/.claude/teams/*/config.json` ran with `backendType: in-process`;
  - teammate `meta.json` files carry `teamName`.
- **Worktree base:** `isolation: worktree` branches from the default branch unless
  `worktree.baseRef` is `"head"` ([worktrees](https://code.claude.com/docs/en/worktrees)).
- **A lane-rooted session's writer** (live probe, 2026-10-11): a `claude -p` session rooted in a
  lane (a sibling worktree of the main checkout) spawned a `writer`. Its worktree landed under the
  main checkout's `.claude/worktrees/`, not the lane's, branched from the lane's HEAD.
- **The sessions file** (undocumented): `~/.claude/sessions/<pid>.json` (under
  `$CLAUDE_CONFIG_DIR` when set) names a running session's `sessionId` and its `cwd`, the
  directory it was launched in. `session_toplevel` in `delegation_common.py` finds the file whose
  `sessionId` is the hook payload's `session_id` (the parent session's, on a subagent's hooks),
  runs `git rev-parse --show-toplevel` in its `cwd`, and returns None on any miss. A file that
  won't read as a JSON object (read again once after 0.1 s, for a torn rewrite) and may be the
  parent's raises instead, so the policy denies; the ledger reads that as None. The policy and
  the ledger read the parent's checkout from it.
- **Hook input** (probe):
  - `agent_id` and `agent_type` appear on a subagent's PreToolUse, SubagentStart and SubagentStop,
    and never on the main thread;
  - a worktree subagent's `cwd` is its worktree;
  - `transcript_path` is the parent session's, and
    `<it minus .jsonl>/subagents/agent-<id>.meta.json` has `worktreePath`;
  - Bash `tool_input` carries `dangerouslyDisableSandbox` when it is set;
  - SubagentStop carries `stop_hook_active`, `agent_transcript_path`, `background_tasks` and
    `session_crons`.
- **Hook precedence and blocking:**
  - "precedence is `deny` > `defer` > `ask` > `allow`", and exit 2 routes like deny;
  - a PreToolUse deny holds in bypassPermissions;
  - a hook timeout does not block;
  - the default command-hook timeout is 600 s ([hooks](https://code.claude.com/docs/en/hooks)).
- **Handbacks** (the binary):
  - `SubagentHandback` takes `{message}`;
  - it exists only in auto mode;
  - a subagent that ends without a delivered handback gets up to 3 nudges, then its report is lost.
    That is why the report check stops at 2 rejections.
- **Other hook events:**
  - SubagentStart fires "each time an in-process agent team teammate handles a new message", so the
    ledger folds rows by `agent_id`;
  - Claude Code's own helper agents fire SubagentStop with an empty `agent_type` and no transcript;
  - in `-p` mode a folder is treated as trusted, so project hooks run.
- **Silent failure modes:** Claude Code ignores an agent frontmatter field it doesn't recognize, and
  a settings value of the wrong type is ignored too. That is why `test_agents.py` and
  `test_settings.py` pin names and types.
- **Sandbox settings** (the binary's schema):
  - `allowUnsandboxedCommands` is a **bool**, default true. The settings reference shows a string
    enum;
  - `autoAllowBashIfSandboxed` defaults to **true**. Enabling the sandbox with the default would
    stop Hayden's Bash prompts, so the baseline sets it to false;
  - `failIfUnavailable` exists. Without it, a sandbox that fails to start falls back to
    unsandboxed silently (#84563);
  - `excludedCommands` is honored only from the user, managed and `--settings` tiers;
  - `claude sandbox status` (a hidden subcommand) prints the posture as JSON.
- **Sandbox behavior** (probe):
  - Bash writes outside cwd fail with "read-only file system", including `/tmp` outside
    `/tmp/claude-<uid>`;
  - a `denyRead` directory reads as empty, and a `denyRead` file as permission denied;
  - `~` expands in `denyRead` and `allowWrite`, and a missing path is skipped harmlessly;
  - on Linux a `denyRead` pattern is expanded as each command starts, so a file made mid-session is
    hidden from the next command on, and a `Read(...)` deny rule's pattern is expanded the same way
    (2.1.358, 2026-12-27). A match deleted between the listing and the mount stops the command
    before it runs (`bwrap: Can't create file`; run it again): 1 of 300 commands with 8 to 117
    matches vanishing a second. So the baseline names a folder whose files come and go
    (`~/.claude/backups`) whole, and uses patterns only for the copies of `~/.claude.json` and
    `~/.claude/.claude.json`;
  - npx reuses an `~/.npm/_npx/<hash>/` tree for an exact-version spec without an integrity
    recheck (npm 11.11.1, `libnpmexec`), and plugin MCP servers run from those trees outside
    the sandbox. A sandboxed edit to one ran at the next npx (gap N1, 2026-10-25), so `~/.npm`
    is not in `allowWrite`; sandboxed Bash's npm uses `~/.cache/claude-sandbox/npm` (README,
    `sandbox-caches.sh`). Bun's global installs are hardlinks into `~/.bun/install/cache`
    (the status line's `ccstatusline`, gap N3), so that cache is out too, for
    `~/.cache/claude-sandbox/bun`. uv, pip, pnpm, node-gyp and Playwright are the same class
    (N3), so `~/.cache/claude-sandbox` is the only `allowWrite` entry and the hook exports each
    tool's var. The sandbox runtime sets `SANDBOX_RUNTIME=1` inside the
    sandbox, and Claude Code inlines `CLAUDE_ENV_FILE` into the command it runs there (2.1.310).
    Every npx run writes into its tree (a lock and `package.json`), so a `denyWrite` on `_npx`
    alone would break sandboxed npx;
  - an unlisted domain is refused and reported as `<sandbox_violations>` in the tool result.
- **`excludedCommands` matching** (probe):
  - `"cp *"` matched `cp a b` (the command left the sandbox and hit the permission gate);
  - a bare `"touch"` did not match `touch x`;
  - a compound command stays sandboxed even when one part matches;
  - so the main thread's `cd x && git push` fails on the credential, and then retries through the
    escape.
- **Seccomp:**
  - the filter is embedded in the native binary; the npm package is not needed;
  - in the probe, `socket(AF_UNIX)` failed with EPERM and `cmd.exe` failed to launch;
  - unix sockets are all-or-nothing on Linux (`allowUnixSockets` is ignored there), so read-only
    tmux, `systemd-run --user` (inside `codex-delegate`) and Windows binaries run through
    `excludedCommands`.
- **Narrowing the list** (probes, 2026-10-13, Claude Code 2.1.296, tmux 3.7c):
  - a tmux call that matches no entry runs sandboxed and reaches no socket, even for
    `list-commands`, so it fails closed; `tmux -V` needs no socket and runs;
  - an env-assignment prefix (`FOO=1 tmux ls`) matches no entry, so the asks need no such forms;
  - in tmux a `;` after a read-only verb runs the next command, so `;` asks; a `#(` job in a
    command's format did not run on 3.7c (status-line formats do run them), and it asks anyway;
  - a global flag before a `claude` subcommand still reaches it (probed with a help call); the subcommand asks anchor on the subcommand, and that spelling
    is left to the classifier (Hayden, 2026-10-13);
  - `codex --version` and `--help` run sandboxed; `codex login status` and the other read-only
    forms need its credential or config, which `denyRead` hides;
  - git (2.43) takes any unique prefix of a long option (`--upl` for `--upload-pack`), so each
    ask names the shortest one, and a test derives it from `git <verb>
    --git-completion-helper-all`; argparse does the same by default, so the excluded wrappers
    set `allow_abbrev=False`;
  - a bare excluded call with a shell redirect from a denyRead file fails on the redirect, so
    redirects need no ask; a file a flag names is read outside, so those flags ask;
  - `claude -p <flag> X --bogus` errors on the first unknown flag before anything runs, which
    is how the inventory's hidden flags were confirmed (2.1.296).
- **Protected paths:** `.claude/settings*`, skills, agents, hooks, `.mcp.json`, `.git/hooks` and
  `.git/config` stay read-only for sandboxed Bash, even inside a writable root
  ([sandboxing](https://code.claude.com/docs/en/sandboxing)). Measured from a lane's
  `/proc/self/mountinfo` (2.1.333, 2026-12-05), the read-only mounts at the project root are
  `.claude`, `.git` (the gitfile), `.mcp.json`, `.gitmodules`, `.gitconfig`, `.bashrc`,
  `.bash_profile`, `.profile`, `.zshrc`, `.zprofile`, `.ripgreprc`, `.idea` and `.vscode`; at a
  writer's worktree root, `.claude`, `.git` and `.mcp.json`. A sandboxed git command that
  rewrites one of them half-applies, which the git guard refuses ahead.
- **The Bash tool's shell:**
  - it runs zsh with the shell snapshot's aliases (237 here, including oh-my-zsh's `gp`, `grhh`
    and `gstc`);
  - its PATH matches the hook's;
  - Claude Code defines `grep` (its bundled ugrep, which has `--filter`), `find` and `rg` as
    functions.
- **Teammate reporting:** teammates report to the lead through `teammate-message` and
  `idle_notification` events, not task notifications.
- **Stall timeout:** `CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS` (default 10 minutes) aborts a subagent that
  makes no progress ([env-vars](https://code.claude.com/docs/en/env-vars)). Probe on 2.1.286
  (`run.py` case `stall`): a background agent inside one 100-second tool call finished under a
  45-second timer, so a single long call isn't aborted. There is no negative control, so this
  doesn't show the timer fires at all in that setup. A silent agent can therefore sit in one call
  far past the timer; `open` shows it as `in <Tool> N min` (A1).
- **Transcript entries** (2.1.286): a `tool_use` entry is written before its tool runs, and every
  user and assistant entry carries a `timestamp` with milliseconds. A1's liveness rests on the
  first; the `stall` case checks it live, since a poll of `open` and of `watch` during its
  100-second call must show `in Bash`.
- **SubagentStop `background_tasks` is session-wide** (probe on 2.1.286, 2026-10-01). The lead
  backgrounded `sleep 20`, then spawned a background agent that backgrounded `sleep 30` and ended
  its turn. The agent's list held three entries: the agent itself (`type: "subagent"`, with
  `agent_type`), the lead's shell task and the agent's own (`type: "shell"`, with `command`). No
  field names an owner.
- **A subagent isn't woken by its background task** (same probe): no second SubagentStart fired
  when the agent's task finished. A subagent that backgrounds a command and ends its turn never
  sees the result. Still so on 2.1.316 (probe b, 2026-11-01): an agent that ended its turn with
  "waiting" was nudged at once (`[handback-send-enforce] Your report has not been delivered`)
  and handed back without the result. The second SubagentStop's `background_tasks` now carries
  each task's `id` and `status` (`running`).
- **A background agent's foreground Bash can move to the background at 180 s** (2.1.316,
  2026-10-31). The tool result says `Command was moved to the background (ID: <id>) after running
  for 180s. Output is being written to: <file>`, and its `toolUseResult` carries
  `backgroundTaskId`, `timedOutAfterMs: 180000` and `subagentCapApplied: true`. The command keeps
  running past the handback, and its completion notice still reaches the agent ("Early reports
  (the wait check)"). When it applies (the binary, 2026-11-01): any Bash call that outlives its
  `timeout` is moved to the background rather than killed (`Command did not complete within its
  Ns timeout and was moved to the background`), and the cap only shortens that timeout. It
  applies to an async agent's own calls, in a session that isn't single-shot `-p`
  (`singleShotPrintSession` or `printInputClosed`), and only when the server flag
  `tengu_maple_ferry` is nonzero (its value is the cap). So `claude -p` can't reproduce it: the
  `moved` attempts in `run.py` ran a 200 s call to its end, under a foreground and a background
  agent alike, and the live case became `early`.
- **Claude Code blocks a long bare `sleep`** (the binary and the live `early` case, 2.1.316): a
  Bash call whose first part is `sleep N` with N of 25 or more is refused (`Blocked: sleep 60
  followed by: ...`, "Do not chain shorter sleeps"). An `until <check>; do sleep 2; done` loop
  isn't.
- **Background command facts** (probe a, 2.1.316, 2026-11-01; evidence in lane subagent-wait's
  `.lane/artifacts/probes/`):
  - a `run_in_background` launch's transcript entry has no `toolUseResult`; the id and output
    file are only in the text (`Command running in background with ID: <id>. Output is being
    written to: <file>`), which adds that the command "is terminated when you give your final
    response". The PostToolUse `tool_response` has `backgroundTaskId` and
    `backgroundEndsWithFinalResponse: true`;
  - the output file ends with `[exited with code 0]`, `[exited with code 3]` for a failure, or
    `[killed]` after TaskStop, for a timeout-moved command too (probe c, 2026-11-02), whose note
    adds that it is stopped after 10 minutes in the background;
  - a notice mid-turn is an `attachment` entry (`type: queued_command`, `origin.kind:
    task-notification`, the notice in `prompt`) with `<status>completed</status>` or
    `<status>failed</status>`; a TaskStop leaves no notice;
  - a PreToolUse `allow` with `updatedInput.message` on SubagentHandback replaces the report the
    lead receives.
- **`CLAUDE_PID` and the sandbox's PID namespace** (2.1.286, 2026-10-01): Claude Code sets
  `CLAUDE_PID` in the lead's Bash env, inside the sandbox and outside it, and it names the
  session's Claude process. Each sandboxed command gets its own PID namespace, so
  `/proc/$CLAUDE_PID` exists outside the sandbox and is missing inside it, where no session's pid
  is visible. `SANDBOX_RUNTIME=1` is set only inside, and `pids_visible` reads it, so a stale
  inherited `CLAUDE_PID` outside the sandbox isn't taken for it.
- **`procStart`** (same day): a session file `~/.claude/sessions/<pid>.json` carries `procStart`,
  which equals field 22 (starttime) of `/proc/<pid>/stat`. The command name in that file may hold
  spaces, so the fields are split after the last `") "`.
- **tmux `#()` jobs** (tmux 3.7c, 2026-10-01): tmux replaces a job's text with each run's output,
  an empty one included.
- **Workflow agents** (probe on 2.1.286, case `workflow`): their PreToolUse, PostToolUse and
  SubagentStart carry `agent_id`, with `agent_type: "workflow-subagent"`, and the policy denied
  one's `git push`. Under `-p` the Workflow tool first asks for review ("Review dynamic workflow
  before running"), so the harness pre-allows it.
- **Teammate identity** (live session, 2.1.286): a teammate's hook `agent_type` is its name. Its
  meta.json has `agentType` (the name), `name`, `customAgentType` (the role it was spawned as),
  `taskKind: "in_process_teammate"` and `teamName`. The agent definition still binds (model and
  tools). `agent_id` looks like `ateam-probe-<hex>`.
- **SessionStart output** (interactive probe, 2.1.286): a hook's `systemMessage` shows on screen as
  `SessionStart:startup says: <text>`, and its `additionalContext` doesn't show. A child the hook
  starts in a new session (`start_new_session`) outlives the hook. SessionStart fires for
  `claude -p` too (`source: "startup"`), and there the hook's environment has
  `CLAUDE_CODE_ENTRYPOINT=sdk-cli` and `CLAUDE_CODE_SESSION_ATTENDED=0`, against `cli` and `1` in
  an interactive session.
- **Stop output** (interactive probe, 2.1.286, 2026-10-03): a Stop hook's `systemMessage` shows
  on screen under the last assistant message as `Stop says: <text>`. A block shows on screen
  too, as `Ran N stop hooks` over `Stop hook error: <reason>`, and the reason reaches the model
  as `Stop hook feedback`. So both the guard's ack and its blocks reach Hayden.
- **meta.json timing:** a plain subagent's meta.json doesn't exist yet at SubagentStart; it does by
  SubagentStop. A named plain subagent's meta.json carries `name`.
- **A doubled SubagentStop:** in auto mode, an agent that ends with plain text stops, then Claude
  Code injects `[handback-send-enforce]` and it stops again after `SubagentHandback`. Each stop
  fires the hook.
- **PostToolUse and resumes** (A2's Step 0 probe on 2.1.287, 2026-10-01; settings, prompt, raw
  hook input and output in `~/scratch/delegation-writeup/evidence/a2-step0/`):
  - a subagent's PostToolUse input carries `agent_id` and `agent_type`, plus `tool_name`,
    `tool_use_id`, `duration_ms`, `prompt_id` and `transcript_path`. The main thread's has
    neither id field;
  - a PostToolUse hook's
    `{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":"..."}}` lands in
    the agent transcript as an `attachment` entry with `attachment.type ==
    "hook_additional_context"`, next to a `hook_success` entry. It never appears as an
    attachment in the lead's transcript;
  - a SendMessage resume of a plain subagent fires a second SubagentStart with the same
    `agent_id`, then a second SubagentStop, so a resume gets a fresh deadline through the
    ledger's existing start. `-p` can resume: SendMessage loads through ToolSearch;
  - told nothing about order, the agent ran its Bash and Read calls in parallel. The `deadline`
    case in the live harness asks for one call per turn.
- **The deadline on a teammate** (a manual check on 2.1.287, 2026-10-01, since `-p` can't make a
  teammate). A `team-` general-purpose teammate in an interactive session, under the installed
  hooks, had its `activation_start` backdated 65 min during a 60-second call:
  - the call finished, and its PostToolUse brought the nudge ("66.1 min of this activation's 30
    min budget"), so a teammate's PostToolUse carries `agent_id` too;
  - its next two calls were denied with `deadline (stop_and_explain)`;
  - SendMessage is a deferred tool for a teammate. Its ToolSearch to load the schema was denied
    too, and it reported only by calling SendMessage without the schema. ToolSearch is in
    `[deadline] allow` since;
  - a general-purpose teammate's meta.json has `agentType` set to its name and no
    `customAgentType`, so its budget falls to `default`.
- **What the watch guard rests on** (the T0 probes, 2026-10-02, on 2.1.286). The version was
  read from the session's own `CLAUDE_CODE_EXECPATH`: `claude --version` printed 2.1.287, because
  it reports the newest installed binary, not the running one. The probes ran in an interactive
  session with a temporary Stop hook in the project's `.claude/settings.local.json`, removed
  afterward:
  - a Stop hook fires on a turn that a background notification started.
    `{"decision": "block", "reason": ...}` keeps that turn going, the reason arrives as a system
    reminder, and the stop after the block carries `stop_hook_active: true`;
  - the Stop payload's keys are `background_tasks`, `cwd`, `effort`, `hook_event_name`,
    `last_assistant_message`, `permission_mode`, `prompt_id`, `scratchpad_dir`, `session_crons`,
    `session_id`, `stop_hook_active` and `transcript_path`. There is no `turn_number` or
    `had_tool_use`, though the docs list them;
  - `background_tasks` lists running tasks only, each with `id`, `type`, `status` and
    `description`, plus `command` for a shell. `type` is Claude Code's friendly label
    (`subagent`, `shell`, `workflow`, `cloud session`, `teammate`, `dream`, `monitor`), not the
    internal task name (`local_agent`, `local_bash`, ...), which shows only for a type with no
    label (2.1.289; `shell` confirmed live 2026-10-05). A killed or finished task drops out, so the list
    can't show a kill. It also holds stale teammates from earlier in the session;
  - a task that finishes mid-turn drops out of `background_tasks` while its notice still waits
    in the input queue, so a Stop can show no tasks with the next turn already due. The transcript
    logs the queue as `type: queue-operation` entries (`enqueue`, `dequeue`, `remove` with
    `reason: absorbed_mid_turn`, `popAll`); the `dequeue` that starts the next turn follows the
    Stop hooks within 0.3 s in 99% of 117 past cases (2026-10-06). `hooks/stop-ring.sh` waits
    a second for it before ringing;
  - a command stopped at its `timeout` gets a notification with `status: killed`, the summary
    `Background command "<description>" was stopped after reaching its background time limit`,
    and a note that ends "If it already had the longest `timeout` allowed, do not restart it.";
  - by the stop of the turn it started, the notice is in the transcript, in one of two shapes. A
    notice that starts a turn is a `type: "user"` entry with
    `origin: {"kind": "task-notification", "producer": "session-task"}`. One that arrives
    mid-turn is an `attachment` entry whose `attachment.type` is `queued_command`, with the notice
    in `attachment.prompt` and the same origin. A `queue-operation` entry sits beside it;
  - `CLAUDE_CODE_SESSION_ID` holds the session id in Bash, inside the sandbox and outside it, and
    `CLAUDE_PID` is set in both;
  - each sandboxed command gets its own PID namespace, so its pids start near 1. Echoed out of it,
    such a pid names pid 1 or a root daemon on the host;
  - a hook edit in a settings file loads in the running session, as the settings docs say.
- **Claude Code's time-limit kill takes a background command's whole process tree** (2.1.286,
  2026-10-02).
  - A Terra run launched with `timeout: 60000` on a 90 s sleep task died with its wrapper:
    `status` said "codex pid gone, wrapper gone". It wasn't a broken pipe, since Codex writes
    only to files and its stdin is closed after the prompt. The guard folded the kill into the
    watch and blocked once, and the re-arm finalized the run (exit 4, no report), its summary
    arriving unprompted. Nothing went silent, but the work was lost. Codex had its own session
    (`start_new_session`) then.
  - A probe of a background command killed at a 5 s limit: its `start_new_session` child died
    with it, and a double-forked child (setsid, then fork, then the parent exits) survived,
    adopted by pid 553, WSL's init relay. So the kill takes the command's descendants, and only
    a process reparented away escapes.
  - A probe of a background command that exits normally: its `start_new_session` child
    survived, adopted by pid 553. Claude Code isn't a subreaper, so `--max-wait`'s exit 75 left
    Codex running even before the detach.
  - So `codex-delegate` now double-forks a supervisor that runs Codex ("Long waits").
  - A probe of a Stop hook's child (2.1.286, 2026-10-03): a hook with `timeout: 2` that slept
    6 s was killed at its timeout, and the child it had double-forked, adopted by pid 553 at
    once, kept ticking for over 18 s. So the guard's detached waiter outlives the hook, even
    one killed at its timeout.
  - The same Terra kill test, rerun on the installed detached build (48bdf56): the wrapper was
    killed at 60 s and `status` said `detached: running (its wrapper is gone; ...)`. The guard
    blocked once with the kill folded in, and the re-arm finalized the run with `rc` 0 from
    `codex.rc`, the report done and the audit ok. The work was right.
  - Rerun on the final branch build (3ee2086, 2.1.286, 2026-10-03), with the same result:
    - the wrapper was killed at 60 s, and `status` showed Codex alive with its wrapper gone;
    - the guard blocked once;
    - the re-arm finalized the run with `rc` 0, the report done and the audit ok, and the work
      was right.
  - A live end-to-end run of the guard's detached waiter (2.1.286, read from the session's
    `CLAUDE_CODE_EXECPATH`, 2026-10-03): a waiter lapsed at its `--max`, the next stop blocked
    once, and the stop after acknowledged the lapse and started the detached waiter (pid
    68383). About 23 s after the job ended, that waiter recorded the watch done, with
    `reported: false` and its `end_why`, and the next stop said it once (`DETACHED_ENDED`).
- **Claude Code stops a background command with SIGTERM, then SIGKILL** (2.1.286, 2026-10-02,
  a signal-logging background command outside the sandbox). Both a manual stop (TaskStop) and
  the time-limit kill sent SIGTERM only. The logger handled it and was gone within about 2 s,
  so a SIGKILL followed. Neither sent SIGINT, so the wrapper's SIGINT forwarding can't stop a
  detached Codex.
- **A session id change rewrites the sessions file** (2.1.286, observed 2026-10-02 on a running
  lead). The lead's Claude process started on 2026-09-30 under one session id, which its task
  output dir and an older memory note carry. Its `~/.claude/sessions/<pid>.json` now names the
  id in its current `CLAUDE_CODE_SESSION_ID`, under the same pid. So when a process's session id
  changes, as on `/clear`, the old id leaves `live_sessions()`, which lets the guard adopt only
  from a session that isn't live. The guard checks liveness anyway. The env follows the change
  too, since it named the new id; this doesn't show which of the two updates first.
- **A nested `claude -p` sets its own `CLAUDE_PID` and `CLAUDE_CODE_SESSION_ID`** (2026-10-02, a
  2.1.287 run nested under a 2.1.286 lead, both read from `CLAUDE_CODE_EXECPATH`). Started from
  the lead's Bash, its own Bash calls showed pid 9759 and session `0502d8ef...`, against the
  lead's 36985 and `a8352a78...`. So `claude_identity` takes a nested run's session from its
  env too: the walk finds the nested process, which is its `CLAUDE_PID`.
- **A `claude -p` run writes its own sessions file** (same day), with `entrypoint: sdk-cli` and
  `kind` set. So the guard's parent walk, run from a nested `-p` session's hook, stops at the
  child's process, not its parent's.
- **Codex sub-agents:**
  - a `spawn_agent` without a model inherits the parent's model (tested);
  - `agents.default_subagent_model` exists, and `codex-delegate` passes it with `-c`;
  - an explicit model argument still overrides both;
  - a child can't get its own sandbox;
  - a child rollout's first `session_meta` carries `payload.parent_thread_id`, so the audit
    fails (`unreadable` in its result) when a `session_meta` or `turn_context` line doesn't
    parse: it may hide a child or a model;
  - `--json` emits no heartbeat event;
  - `--output-schema` applies per turn, so resume must pass it again.

## Adopt, copy or build (survey, 2026-09-29)

No existing setup was worth building on, so we built a thin layer on native controls and took
patterns from these:
- **Per-agent scope:** nothing enforces it. agent-pd only detects.
- **Agent collections** (wshobson, VoltAgent) persuade only, and their reviewers carry Bash or Write.
- **Orchestrators:** ruflo/claude-flow is hype, claude-squad is AGPL, and vibe-kanban and Conductor
  follow a different architecture.
- **codex-plugin-cc** is kept for interactive `/codex:*` use, not for scripted delegation.

| Source | License | What we took | Where |
|---|---|---|---|
| kenryu42/cc-safety-net | MIT | The destructive-command rule table, the five block intents and their footers, the wrapper-peel and recursion caps, fail closed on any exception | `policy.toml`, `subagent-policy`, spawn guard, `BRIEF.md` |
| Parable (ldayton/Parable, as pinned by ldayton/Dippy) | MIT | The bash parser, **vendored verbatim** (`scripts/vendor/parable.py`, pinned by sha256), with Dippy's walk-every-node approach reimplemented | `subagent-policy` |
| oscarthroedsson/breadcrumb | MIT | The SubagentStop rejection counter, keyed on session and agent, with a cap of 2 | `report-check` |
| stefanprodan/cctop | Apache-2.0 | The session rule: `~/.claude/sessions/<pid>.json` plus `/proc` (A1's transcript scan replaced its last-entry rule) | `delegation-ledger open` |
| openai/codex-plugin-cc `job-control.mjs` | Apache-2.0 | Phase inference from the event log | `codex-delegate status` |
| obra/external-subagents | none (idea only) | A pending row before launch; idle minutes | `codex-delegate` |

Parable is vendored and cc-safety-net's footers are reworded from its text, so both keep their
licenses beside them (`LICENSE-parable`, `LICENSE-cc-safety-net`). Everything else is reimplemented.
dcg is out: its license rider excludes anyone acting for Anthropic or OpenAI.

## Next

**Stage 3 (watch) is done.** It was planned in `~/.claude/plans/lets-move-on-to-refactored-pascal.md`,
with A6 in `~/.claude/plans/a6-jazzy-sloth.md`. What's left is data, not code: once the ledger
is a month old, `due` asks for `audit --monthly` ("Monthly audit (A6)" has the date), and its
numbers decide whether A1's thresholds and A2's budgets move.

**The watch guard's open checks.** Two dated manual checks in `due.toml` come due on
2026-11-02: the live re-arm across turns (with whether `claude --continue` keeps the session id)
and the Codex kill probe. The open assumptions are in the known gaps: that `--continue` keeps
the session id ("A crash, then `claude --continue`, rests on the session id"), a hook's
`CLAUDE_PID` ("A hook's `CLAUDE_PID` isn't verified"), and a waiter's exit notice across a
`/clear` ("A waiter's exit across a `/clear` or an in-process `/resume` is assumed to reach the
model").

## Tests

- **Unit:** `python3 -m unittest discover -s tests/delegation -t tests/delegation`. They make no model
  calls. The policy tests run against this repo's baseline `sandbox` block, and the codex-delegate
  tests use a fake `codex` on `PATH`. Sandboxed from a checkout under `.claude/worktrees/`, the
  policy tests refuse to run (their fake paths would read as inside that worktree); run them with
  the sandbox off there.
- **Live:** `python3 tests/delegation/run.py --runner claude` runs short `claude -p` sessions (sonnet;
  the reader case uses a haiku lead) in a disposable fixture.
  - The fixture's project settings wire the hooks by absolute path and turn the sandbox on, and
    every session runs with `--setting-sources project,local`, so only this checkout's hooks run,
    before anything is installed.
  - Pick cases with `--cases`, or a stage with `--stage`.
  - `--runner codex` runs one short Terra run.
- **Canary:** `delegation-ledger canary` runs the quick tier ("The canary and the due checks"), then
  the live harness, and records the result for the due checks. After an upgrade, or a change to a
  role, a hook or `codex-delegate`, run it outside the sandbox and in the background. `--quick`
  runs only the cheap tier. It runs anywhere, but it records its result only outside the sandbox,
  where the state dir is writable.
- **Results on 2026-09-30 (Claude Code 2.1.286):**
  - unit: 213 tests;
  - canary: the first full run, before PR #46 merged, went green: the quick tier, then 52/52 live
    checks;
  - claude: 52 checks over all three stages. The last full run passed 51. The miss was the old
    `report (auto)` check, which asserted that the model complies: it kept the brief's "no JSON"
    rule all three times, and the cap let it through as designed. The check now asserts the
    contract instead (valid, or recorded invalid after exactly two send-backs), and it passed live.
    An earlier full run lost `deps` to a chained command (see the known gaps); it passes with one
    call per step. The computed-path escape reached the main checkout, as the known gap predicts,
    and `audit` flagged it;
  - the Stage 2 baseline run with user settings still loaded went 36/37. That failure was the
    report-check loop, and it led to the `--setting-sources` fix;
  - codex: 7/7 (on 2.1.285, not rerun).
- **Results on 2026-10-01 (A1, 2.1.286):**
  - unit: 233 tests;
  - claude: the `stall` case passed 4 of 4, including its two new liveness checks, so a full run
    now has 54 checks.
- **Results on 2026-10-01 (A3, 2.1.286):**
  - unit: 250 tests;
  - claude: the `stall` case passed 6 of 6, including its two new checks (`watch` showed the
    agent in Bash, `watch --summary` counted it as `1▶`), so a full run has 56 checks;
  - after the merge and `setup.sh`, the full canary passed 56 of 56. A manual probe in one
    120-second call showed `in Bash` in a bare `watch`, while a piped `watch` gave the sandbox
    warning. `watch --summary` took 41 ms (median of 10), and the tmux token showed `1▶`, then
    cleared when the probe stopped.
- **Results on 2026-10-01 (A2, 2.1.287):**
  - before the build, the quick canary went green on 2.1.287 (250 + 19 unit tests, sandbox
    posture, all 17 strings);
  - unit: 270 tests, plus 19 in `tests/setup`;
  - claude: the new `deadline` case passed 9 of 9, so a full run has 65 checks. The nudge landed
    once, in the agent's transcript only. The second Read was denied at 0.6 min against the 0.4 min
    stop, and the agent handed back `partial`. After the SendMessage resume, a second activation
    (`activations` 2, `nudged` cleared) let its Read through.
  - after the merge and `setup.sh`, the full canary went 64 of 65 in 6 min 11 s. The miss: after the
    resume, the agent wouldn't call Read. It took the resume as a retry of its denied step, which
    its brief forbade, and the denial's "allowed now" as still in force. The mechanism held (a
    second activation started), but a real resumed agent has the same blind spot. So the denial
    now says a resume restarts the budget, and the case's resume message says it isn't a retry.
    The case then passed 9 of 9 twice.
  - after that fix merged (PR #52), the full canary passed 65 of 65 in 6 min 0 s, so 2.1.287 is
    green;
  - the manual teammate check passed: nudge and stop both reached the teammate (see "Verified
    facts"). It found ToolSearch missing from the stop's allow list, now added;
  - the next `deadline` run went 6 of 9: the agent obeyed the nudge, handed back after step 1, and
    never reached the stop. The nudge now names the nudge and the stop apart, and the case tells
    the agent the reminder is expected and to carry on.
- **Results on 2026-10-01 (A6, 2.1.287):**
  - unit: 302 tests, plus 19 in `tests/setup`;
  - the live harness has no `audit` or `due` case, so A6 adds no live checks, and a full canary
    run still has 65;
  - `audit --monthly` against a copy of the main machine's state, with the five legacy exclusions,
    took 0.31 s and 39 MB: 105 agents and 114 activations over two days, transcripts read for 111;
  - a `reviewer` pass found 7 low defects and nothing higher, and all 7 are fixed:
    - a failed Codex resume stretched the run before it;
    - a role-less teammate escaped the general-purpose share;
    - an activation with no transcript entries read as silent throughout;
    - a damaged ledger head could silence the monthly nudge or fire it early;
    - the transcript cache held full tool output (agent transcripts from 30 days come to 1.7 GB
      here);
    - the docs said helper agents' stops were counted, while the code skips them;
    - the new SKILL.md bullet swallowed the `sandbox-denials` sentence.

    The code fixes each came with a test.
- **Results on 2026-10-02 (the watch guard, T1 to T6):**
  - unit: 604 tests in `tests/delegation`, plus 21 in `tests/setup`, at the watch guard's merge
    (PR #62; run the suites for current counts, which drift within a day). The new files are `test_wait.py`
    (the waiter) and `test_watch_guard.py` (the guard and the kill catch); `test_codex_delegate.py`
    covers the wrapper's watch, and `test_checks.py` the watch nudges, the guard's canary strings
    and the shim check. A sandboxed run from a worktree runs 535 of them; the 69 policy tests
    refuse to import there and need the sandbox off;
  - the quick canary's string check passed on both 2.1.286 and 2.1.287 with the guard's strings
    added (the 27 strings then; `CANARY_STRINGS` in `delegation_checks.py` has the current
    list). The kill summary isn't one string in the binary, so the canary checks `stopped after
    reaching its background time limit`;
  - the live re-arm across turns is a manual check (see "Long waits").

## Installing on a machine that is already set up

`setup.sh` links everything below. It also **resets** `~/.claude/settings.json` to this repo's
baseline plus `settings.machine.json`, keeping only the top-level keys the baseline doesn't set (see
the README). So a hook that is only in the live file (one a machine added for its own scripts) is lost
unless it is in the overlay. On a machine without that overlay, do it by hand, **in this order**. The spawn guard and the policy
hook fail closed, so wiring a hook before its script is reachable blocks every delegated call.

1. **Links.**
   - `skills/delegation` → `~/.claude/skills/delegation` (the hook shims call its scripts).
   - `agents/*.md` → `~/.claude/agents/`.
   - `hooks/{agent-spawn-guard,delegation-ledger,delegation-due,subagent-policy,report-check,watch-guard}.sh`
     → `~/.claude/hooks/`.
   - `codex-delegate`, `delegation-ledger` and `gh-public` → `~/.local/bin/`.
2. **Check the scripts before wiring them.**
   - The spawn guard, with
     `echo '{"tool_name":"Agent","tool_input":{"subagent_type":"writer"}}' | XDG_STATE_HOME=$(mktemp -d) bash ~/.claude/hooks/agent-spawn-guard.sh`,
     must print a deny, and so must `{"tool_name":"Agent","tool_input":{"name":"x"}}`. The
     throwaway `XDG_STATE_HOME` keeps the denial rows out of the real ledger.
   - The policy, with `{"agent_id":"x","tool_name":"Bash","tool_input":{"command":"git push"},"cwd":"/tmp"}`
     through `bash ~/.claude/hooks/subagent-policy.sh`, must print a deny. It denies Bash until the
     sandbox block is in, which is expected.
3. **The hook entries.** Add the PreToolUse entries (`*` for the policy, `Agent|Task` for the guard,
   `SubagentHandback` for the report check), the PostToolUse `*` entry (the deadline nudge, A2) and
   the SubagentStart and SubagentStop entries to the live `~/.claude/settings.json`, copied from
   the baseline. The nudge fails open, so its place in the order doesn't matter. Then spawn an
   `Explore` agent and check:
   - its transcript runs on sonnet;
   - the ledger has start and stop rows (`delegation-ledger tail`);
   - `delegation-ledger audit` says the policy hook saw it.
4. **The sandbox.** Add the `sandbox` block and `teammateMode`, then **restart Claude Code**: the
   dependency check runs only at startup. In the new session:
   - `claude sandbox status` shows enabled;
   - a Bash write outside cwd fails;
   - `cat ~/.config/gh/hosts.yml` fails;
   - `git fetch` and `gh pr list` still work, through the exclusion;
   - a bare `delegation-ledger watch` prints no "no pid is visible" warning, so the
     `delegation-ledger *` exclusion (A3) is in;
   - the prompts are unchanged.
5. **The watch guard.** Add the `Stop` entry for `watch-guard.sh` (timeout 5) and the
   `permissions.allow` rule `Bash(delegation-ledger wait *)`. The guard fails open, so its order
   among the Stop hooks doesn't matter. Then smoke-test it from inside a Claude Code session:
   - start a detached `sleep 300` outside the sandbox, and run
     `delegation-ledger wait --pid <its pid> --max 0.05` as a bare command, which exits 75 with
     no prompt;
   - with the sandbox off for that one command (`dangerouslyDisableSandbox`), run
     `echo "{\"session_id\":\"$CLAUDE_CODE_SESSION_ID\",\"prompt_id\":\"x\"}" | bash
     ~/.claude/hooks/watch-guard.sh`, which prints a block naming that watch;
   - `delegation-ledger wait --drop <id>` ends it.

   Why it runs that way: a pipe isn't a bare command, so it matches no sandbox exclusion and runs
   sandboxed, where the state dir is read-only and no pid outside the sandbox is visible, so the
   guard says nothing. A plain terminal has no `CLAUDE_CODE_SESSION_ID`, so the payload would
   name no session.
6. **The due checks.** Add the SessionStart entry (`delegation-due.sh`), then run
   `delegation-ledger canary` outside the sandbox, in the background. When it is green, a new session
   prints nothing unless something is due, and `delegation-ledger due` shows the state. The hook fails
   open, so its order doesn't matter.

**Permissions.** The baseline now has a `permissions` object (its allow, ask and deny rules, the
re-arm allow rule among them; README's permissions paragraph lists the rest), so
`setup.sh` replaces a live `permissions` object with the baseline's, and `merge-settings.py`
names the reset on stderr. `setup.sh` saves the replaced copy to
`~/.claude/backups/pre-dotclaude-<ts>/` and prints "backing up" as it does, so a lost rule is
recovered from there, in your own terminal: sessions can't read that folder. Personal permission
rules go in `settings.machine.json`, whose lists append to the baseline's.

**If Claude Code won't start** because the sandbox can't (a missing bwrap after an upgrade, say), set
`"enabled": false` under `sandbox` in `~/.claude/settings.json` with an editor. That also takes
delegated agents' Bash away, until the sandbox is back.

Observed on the 2026-09-30 install: skill links and settings hooks took effect in the running session
at once. Agent definitions reloaded a little later: the first `Explore` spawn after linking still got
the built-in. So check the override with a fresh spawn, or in a new session.
