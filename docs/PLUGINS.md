# Plugins

The seven plugins this setup installs, and `superpowers`, which it keeps off. All but `codex` are
from the official marketplace (`anthropics/claude-plugins-official`); `codex` is from the separate
`openai-codex` marketplace (`openai/codex-plugin-cc`). Authoritative source: each plugin's
own repo. `setup.sh` reads `plugins/marketplaces.json` and `plugins/enabled.json` to register
and install them.

## `superpowers`

**Off, on trial since December 2026; recheck 2027-01-25** (`skills/delegation/due.toml` prints
the reminder). Its session-start text puts a fixed process, partly in all-caps, ahead of every task in
every session, while 42 of 1,568 session transcripts in the 30 days before loaded one of its skills, most
often systematic debugging. `coding-practices` covers reproducing a bug first and root-cause fixes.

To turn it back on, on one machine: set `"superpowers@claude-plugins-official": true` under
`enabledPlugins` in `~/.claude/settings.machine.json`, run `./setup.sh`, and, if it was never
installed there, `claude plugin install superpowers@claude-plugins-official`. For every machine,
set it to `true` in both `settings.json` and `plugins/enabled.json`.

What it is: a skills framework of rigid process skills (TDD, systematic
debugging, brainstorming, plan writing and execution, subagent dispatch, verification
before completion) plus meta-skills for authoring new skills.

## `code-review`

Adds the `/code-review` slash command. Reviews the current diff for correctness bugs and
cleanup opportunities at a chosen effort level, with an `ultra` mode for deep multi-agent
review in the cloud.

## `commit-commands`

Slash commands for git: `/commit` (stage and write one commit), `/commit-push-pr` (commit,
push, open a PR), and `/clean_gone` (prune local branches whose upstream is gone).

## `claude-md-management`

Tools for keeping CLAUDE.md files healthy: initialize, audit, and prune project and global
instruction files so they stay lean.

## `hookify`

Helps author and manage Claude Code hooks (settings.json lifecycle hooks) without
hand-editing JSON. Useful when extending the guardrail surface.

## `context7`

Version-accurate library documentation over MCP. Use it whenever a question touches a
library or framework version, even a well-known one, to avoid stale training data. The
research-discipline skill points here for docs lookups.

## `chrome-devtools-mcp`

Drives a real Chrome instance over the DevTools Protocol: click, type, screenshot, inspect
network and console, run traces and audits. Works out of the box on Linux and macOS. On WSL2
the stock server cannot launch Chrome; a machine-local, opt-in config file for it fixes that
(not applied by `setup.sh`). WSL2 users: see [chrome-devtools-wsl.md](chrome-devtools-wsl.md). Everyone
else needs nothing.

## `codex`

Use OpenAI's Codex CLI from inside Claude Code: `/codex:review` for an independent second
opinion on the current diff, `/codex:rescue` to delegate a well-specified task. From the
non-official `openai-codex` marketplace (`openai/codex-plugin-cc`), not the official one.
Full setup and usage in [codex.md](codex.md).
