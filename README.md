# My Claude Code setup

A portable snapshot of my global [Claude Code](https://docs.claude.com/en/docs/claude-code/overview)
configuration: global instructions, the skills, agents and hooks Hayden and Friends authored, durable-state templates,
settings, and the plugins I install. Run `./setup.sh` on a fresh machine and end up with the
same setup.

This is a deliberately lean, principle-driven config. It vendors only what Hayden and Friends wrote or curated,
plus the third-party parts listed under [License](#license).
Plugin-owned content (plugin skills, agents, hooks) is installed from the plugins' own
marketplaces, not copied here, so it never goes stale.

## Quickstart

```bash
git clone https://github.com/hayden1126/dotclaude.git
cd dotclaude
./setup.sh
claude login        # one-time auth
```

On Linux and WSL2, install `bubblewrap` and `socat` first (`sudo apt install bubblewrap socat`).
The baseline turns Claude Code's Bash sandbox on with `failIfUnavailable`, so without them Claude
Code refuses to start (`setup.sh` warns).

On macOS, install Homebrew's tools first: `brew install bash python coreutils`. Apple ships python
3.9, bash 3.2 and no GNU `timeout`, while the hooks need python3 3.12 or newer, bash 5 or newer and
`timeout` (Homebrew names it `gtimeout`). Run `setup.sh`, and start `claude`, from a shell whose
PATH lists Homebrew's bin first; `setup.sh` stops before changing anything when a tool is missing.
`setup.sh` makes `~/.local/bin` and keeps a marked block at the end of `~/.zprofile` that puts it
first on PATH, ahead of Homebrew's bin, so `claude` (Claude Code's installer puts it there) and the
CLIs (`lane`, `delegation-ledger`, `handoff-check`) resolve by name in every new login shell. A
login shell other than zsh reads no `~/.zprofile`, and setup says so. The sandbox needs nothing
extra there.
Homebrew's dirs belong to the user, not root, so the baseline denies Edit under `/opt/homebrew`.
On an Intel Mac, Homebrew lives in `/usr/local`, which setup's deny-coverage report then lists
among the roots with no Edit deny rule: paste the rules it prints into `settings.machine.json` and
rerun `setup.sh`. The status line's ccstatusline installs through bun (`brew install
oven-sh/bun/bun`), the Codex plugin's session hook and `npx`-started MCP servers need `brew install
node`, and `setup-tmux.sh` also needs `brew install tmux flock`.
One macOS limit: the sandbox denies writes to any `.vscode` directory at any depth and no setting
lifts it, so run a package install that unpacks one (some npm packages) in your own terminal.
Lanes, `/pass` and the tmux scripts read processes through libproc there instead of `/proc`, and
where it can't answer they refuse rather than guess (`lane done` then removes nothing).

`setup.sh` is idempotent. It takes no argument but `--help`, which prints what it does and changes
nothing; any other stops it. Existing real files in `~/.claude/` are backed up to
`~/.claude/backups/pre-dotclaude-<timestamp>/` (read them from your own terminal: Claude Code keeps
copies of `~/.claude.json` there, so sessions can't), then replaced with symlinks back to this repo,
so edits in either place stay in sync. The one exception is `settings.json`: it is **copied**, not
symlinked, because the Claude Code runtime rewrites it (persisting managed keys like
`extraKnownMarketplaces`). A symlink would push that churn back into the repo; the copy keeps the
repo file as a curated baseline while the runtime owns its own copy.

Each link and the `settings.json` copy land with one rename over the old entry, so an installed
path doesn't go missing mid-run, where a sandboxed command could catch it. Three cases still
remove first: a real directory in the way (moved to the backup), a real file `cp` can't read,
and any old link on git-bash, since Windows won't rename over a link to a directory.

A run also prunes installed links that no longer belong: dangling ones into this checkout, and
ones into a lane worktree (Lanes, below). When a mod or plugin changed since the last install,
it says so in one line. A session that started before the install loads those only at its start,
so it needs `/pass`.

It also sets copy mode for uv and pnpm in their user configs (`link-mode = "copy"` in
`~/.config/uv/uv.toml`, `package-import-method=copy` in `~/.config/pnpm/rc`), so a project's
installed packages are its own files, not hardlinks into the shared cache (sandbox gap N3). A
value the file already sets is kept and named on stderr. bun has no such setting. pnpm's file is
`~/Library/Preferences/pnpm/rc` on macOS, and setup then asks pnpm which value it reads. Copy
mode covers new installs only, so the run that first sets it points to `cache-unlink` (unless a
rebuild is pending, below: that replaces those installs). From a terminal, `cache-unlink ~/code`
counts, per project, the files that are still hardlinks into the uv, pnpm or bun cache (`--files`
lists them), and `cache-unlink --apply ~/code` gives each a copy of its own (same bytes, mode and
times; nothing to reinstall). It names every cache it searched. It runs `/usr/bin/python3 -I`;
where that path is missing, run `python3 -I "$(command -v cache-unlink)"`.
A file linked to something outside the dirs you named counts too (`linked outside`: a cache it
didn't find, or harmless links such as the git objects a local `git clone` shares with its
source; un-linking those costs only disk), and so does one linked across two projects (`linked
across projects`: a store kept under them). `--keep DIR` leaves a hardlink you keep on purpose
alone. A dir it couldn't read makes the report incomplete, never clean. Run it with no Claude
session working in those dirs, since one could swap a dir for an empty one while the walk
passes. On Windows (git-bash), which has no Bash sandbox, setup skips copy mode.

**Upgrading from an older install.** Before this, the sandbox could write all of `~/.npm`,
`~/.bun/install/cache`, `~/.cache/uv`, `~/.cache/pip`, `~/.cache/pnpm`, `~/.cache/node-gyp`, `~/.cache/ms-playwright`,
`~/.local/share/uv/python` and pnpm's store directly, and unsandboxed runs still use what they
hold, or what was built from them. Setup says so on every run, once the settings it replaced had
those entries, until you remove the marker it names. An `allowWrite` entry for one of them left in
`settings.machine.json` keeps the gap open: remove it there now. After the rebuild, rerun
`./setup.sh` before the next Claude session (not before the rebuild: setup runs `claude`, bun and
pnpm), then remove the marker. Checking the caches can't clear them: the sandbox could write
their checksum files too, so only a rebuild does. A rebuild stops what runs from them; it can't
undo what a planted file already did elsewhere, so a sign of tampering means treating the machine
as compromised. The rule, from a terminal with no Claude session open (plugin MCP servers run
from `~/.npm/_npx`):
- **Note** what you'll put back (your global packages, uv's Pythons and tools, pipx apps, `--user`
  packages, Playwright's browsers) from the files, not by running the tools: a planted npm or pip
  runs at `npm ls -g` too. Look in the global `node_modules`, `~/.local/share/uv/tools` and
  `python`, pipx's `venvs/*/pipx_metadata.json`, `~/.local/lib/python3*/site-packages` and
  `~/.cache/ms-playwright`. Then **delete those dirs by path** (pnpm's `.tools` holds its own
  copies, linked from its store):

  ```bash
  rm -rf ~/.npm ~/.bun/install/cache ~/.cache/uv ~/.cache/pip ~/.cache/pnpm ~/.cache/node-gyp ~/.cache/ms-playwright ~/.local/share/uv/python ~/.local/share/pnpm/store ~/.local/share/pnpm/.tools
  ```

  Not `uv cache clean`, `pip cache purge` or `rm -rf "$(pnpm store path)"`: they clear only the
  cache now configured, and pnpm's only its current version's folder.
- **Delete by path, never by running it, any installer that came through those dirs**: an npm
  upgraded with `npm install -g npm` (that means the whole Node install it upgraded, such as
  `rm -rf ~/.nvm/versions/node/<v>`), a pip or uv installed with `pip install --user`, a pnpm or
  corepack installed by npm or by itself, a bun installed by npm. A tool built through those dirs
  runs whatever was planted there, its own uninstall included. **Then put the installers back
  from their own sources** (Node with its npm, uv, pnpm, bun, pip, pipx), before the next step.
- **Delete, then rebuild, everything built through them**: uv's tool envs, npm's, pnpm's, bun's
  and pip's global and `--user` packages, pipx's shared pip and its apps (delete its shared dir,
  then run `pipx reinstall-all`, which removes and recreates each app's venv), each project's
  `.venv`, `venv` and `node_modules`, and tool envs such as `.tox`, pre-commit's, poetry's and
  Jupyter kernels'. A reinstall over an old one isn't enough: it keeps files it doesn't track.

This can't list every tool on every machine; the rule covers the rest. Skipping the rebuild for a
project keeps whatever was planted in it: `cache-unlink --apply <dir>` only ends its links into
the caches, and npm and pip projects never had any.

Each run replaces the `settings.json` copy, so a value added to a key the baseline sets is lost. Settings that belong
to one machine, such as hooks for its own scripts or `sandbox.excludedCommands` for its own tools, go
in `~/.claude/settings.machine.json` instead. It isn't in this repo; `setup.sh` installs the baseline
with it merged in. Objects merge key by key, lists append (skipping items already there), and any
other value replaces the baseline's (`merge-settings.py`). Top-level keys only the live copy sets
(what `/config`, `/model` and auto mode write, such as `autoMode` and `model`) are kept. `setup.sh`
names every live value the baseline overrides (such as `theme`) and every live hook command
it drops; put a value in the overlay to keep it. The baseline now owns a `permissions` object, so
`setup.sh` replaces the live one (`merge-settings.py` names it on stderr): personal allow rules go
in `settings.machine.json`, whose lists append. Installed from a checkout other than `~/dotclaude`
(a lane's worktree), the copy's `denyWrite` and Edit deny rules also name that checkout's copies of
the `~/dotclaude` paths, since the installed links point there.

Code that runs outside the sandbox is reviewed before it changes, so those rules keep every Claude
session's Edit and Write tools and sandboxed Bash off the hooks, skills, agents, tests,
`settings.json`, `CLAUDE.md`, `setup.sh`, the `setup-*.sh` scripts and the code they install, in
`~/dotclaude` and in the checkout whose install is live (a lane's, or a clone kept elsewhere). Docs
and status files stay open. Have Claude make such a change in a lane or another git worktree
(`skills/lanes`), then merge it and run `./setup.sh`.

A typical overlay sets a preference and the machine's own tools:

```json
{
  "theme": "light",
  "sandbox": {"excludedCommands": ["mytool *", "mytool"]}
}
```

`theme` replaces the baseline's `dark`. `excludedCommands` appends to the baseline's list:
name your own CLIs that must run outside the sandbox (say, ones that write outside the project),
one pattern per command shape (`mytool *` for calls with arguments, `mytool` for the bare call).
A pattern must match the whole command, so a call through a pipe, `&&` or `cd` still runs
sandboxed. Every PATH dir under your home (`~/hq/bin`, say) gets an Edit deny rule in the
overlay's `permissions.deny` (`"Edit(~/hq/bin/**)"`), or the excluded-command guard refuses every
excluded command. Only user and managed settings count for that, so a project's
`.claude/settings*.json` can't stand in. On a new machine, the first `./setup.sh` ends with the
guard's scan: it lists each dir it would refuse with what the dir holds, then prints the whole
`settings.machine.json` with the rules added. Look at each dir, paste the file, and rerun setup
where the scan's last line says. Rerun the scan (`python3 -I hooks/excluded_guard.py --scan`) after adding a
PATH dir or cloning a repo whose install step sets in-repo git hooks.

Set your git identity on a new machine (`git config --global user.name <name>` and `git config
--global user.email <address>`). Setup warns when either is missing. It also sets
`user.useConfigOnly true` globally on every run, so git refuses a commit with no email set instead
of making an address up from the machine's hostname.

The baseline's `env` pins new sessions to Opus with `ANTHROPIC_MODEL=opus`. Without it, `/model`
saves its pick as the machine-wide default, so a `/model sonnet` in one session moves every later
session to Sonnet; with it, `/model` changes only its own session. To pin another model, set
`env.ANTHROPIC_MODEL` in the overlay. What `/model` prints under the pin, and how a `/pass`, tab
restore or shelf Open keeps a session's pick: docs/lanes.md, "Model and effort".

The baseline sets `"crossSessionInbound": "accept"`, so a message from another session, on this
device or another, lands with no approval prompt, and a lane waiting on one isn't stalled. The
trade-off: any session on the account can message any other without a prompt, so a session that
read hostile content could try to steer others. Peer messages stay data, never commands.

The baseline's `permissions` deny destructive git and ask before anything that can reach `main`,
in auto mode too. Denied: force-push, `reset --hard`, `reset --merge` and `git clean -f`, plain or
through `git -C`, plus a `bash -c` whose text has `git push` then `--force`, or `git reset` then
`--hard`. One force form runs:
`git push origin <b>:refs/heads/<b> --force-with-lease=refs/heads/<b>:<sha>`, the remote ref
spelled out in full so git looks up no short name, and a lease pinned to that ref (not `main`)
and a sha, with the flag after the refspec (Hayden, 2026-12-01; a lane pushes a rebased branch
this way, on his chat approval). The deny rules match `-f`, a plain
`--force` and a bare `--force-with-lease`; `hooks/excluded_guard.py` refuses every other force
spelling: a short refspec (`feat`, `heads/master`, a tag), a lease on another ref, a lease with no commit or a commit
that isn't hex (`--force-with-lease=feat`, `=feat:HEAD~3`), git's prefix spellings such as
`--force-w`, a short bundle after the branch (`-uf`), a branch listed in
`~/.config/dotclaude/protected-branches` (one name per line; the sandbox can't write it), and
the remote's default branch when it isn't `main` or `master` (or when
`refs/remotes/<remote>/HEAD` can't be read: `git remote set-head origin main` once per clone
sets it). A sandboxed command can rewrite that `HEAD` file, so list any default other than
`main` or `master`. With hooks switched off, those spellings pass; the deny rules above still
hold. Asked: a push whose text has `main`, `master`, `HEAD`, `@`, `--all` or `--mirror`, one that names
no branch (`git push`, `git push origin`), one starting with a flag (`git push -u ...`,
`git push origin --no-verify`), a `+` force the deny rules miss, a delete flag after the branch
(`git push origin feat --delete`, any prefix down to `--de`, or `-d`; Hayden, 2026-12-01), any
`git -C <dir> push`, and
merges: `gh pr merge` by rule, and a `gh api` call that merges or queues a merge (a REST call
whose method isn't GET on a merge path, or a GraphQL mutation) through `hooks/gh-publish-check.sh`,
which passes reads that only name merge (Hayden, 2026-12-02; the rule `Bash(gh api *merge*)` asked
on those). With hooks off, a REST merge meets the usual prompt or classifier, since REST has no
allow rule. Allowed without a prompt: `git push origin <branch>`
(the pinned lease form above too)
and the PR lifecycle short of a merge (`gh pr create`, `ready`, `edit`, `comment`, `close`,
`reopen`). CLAUDE.md has Claude ask in words before a push or a merge; an approved push also
covers opening that branch's draft, and Claude marks the PR ready itself once its gates pass
(Hayden, 2026-12-01). `gh api graphql` is allowed for reads; one whose text has `mutation` asks
(a quote-split `"mut"'ation'` still asks, and Claude Code refuses an `$'\x..'` escape as
unreadable, probed on 2.1.333). Other `gh api` calls aren't allowed, so they ask. The classifier once refused the
handoff skill's own `gh pr ready` as an unrequested commit, so `test_settings.py` now checks
that every `gh pr` or `gh run` step CLAUDE.md, a skill or an agent names has a rule. Also
allowed, because the classifier once refused a CI watch with no reason given: the read-only
`gh pr checks`, `view`, `list`, `status` and `diff`, and `gh run list`, `view` and `watch`.
`lane ls`, `port ls`, `port who`, `new`, `adopt`, `open`, `done`, `park`, `handover`, `go`, `sync`, `sync-main`, `addr` and `lead` are allowed too, behind the excluded-command guard
(docs/lanes.md S3).
Read-only git (`status`, `log`, `diff`, `show`, `rev-parse`; the classifier once refused one as an
"unrequested commit") is allowed too, with the pipe filters `head`, `tail`, `wc` and `grep`, since
every part of a pipe needs its own rule. `git ... --output` writes a file, so it asks. A `cd <dir>
&& git ...` still goes to the classifier, even with a `Bash(cd *)` rule: Claude Code sends `cd` plus
`git` there whatever the rules say. `git -C <dir> status` and the other `-C` reads go there too,
since a `git -C * log*` rule would also match a commit. A rule can't see the current branch, which
is why every form that could land on `main` without naming it asks. Not checked (accepted): other flags
after the branch (a short bundle with `d` after another letter, `-ud`, included), remotes other than `origin`, and deleting a branch other than `main` with `origin
:branch` (no rule can match ` :` without a `:*`, which Claude Code reads as its legacy prefix form
or warns about at every start). Everything else goes to auto mode's classifier: other wrappers (any
other `bash -c`, such as one running `push -f`, and `bash -lc`, `sh -c`, `eval`), git global options
other than `-C` (`-c k=v`, `--git-dir`, `--no-pager`), soft, mixed and `--keep` resets, and
`checkout`, `switch`, `restore` and `revert`. Why rules at all: on 2.1.288, auto mode ran a
force-push and a `reset --hard` on a dirty tree when the prompt named them.

`sandbox.excludedCommands` is the allowlist of what runs outside the sandbox.
`tests/delegation/command_inventory.py` lists each entry, why it needs the outside and the calls it
must cover, and `test_settings.py` ties it to `settings.json` in both directions. It holds the
credential barrier (`git push` to `origin`, `fetch`, `pull`, `ls-remote`, and `gh`'s `pr`, `run`,
`issue`, `api` and `search` with its read-only `repo`, `release` and `auth status` forms), our
wrappers (`lane init`, `new`, `adopt`, `ls`, `port ls`, `port who`, `open`, `done`, `park`, `handover`, `go`, `sync`, `sync-main`, `addr`, `lead`, `pass-respawn`, `delegation-ledger`,
`codex-delegate`, `ed-pull`), `claude`, the read-only tmux verbs (`ls`, `list-sessions`, `list-windows`,
`list-panes`, `list-clients`, `list-keys`, `list-commands`, `capture-pane`, `display`, `show`,
`show-options`, `show-environment`, `show-messages`, `show-hooks`), read-only codex (`login status`,
`doctor` and a few lists) and the Windows shells. Each one meets `hooks/excluded-guard.sh` first
(Hooks, below). Any other call runs sandboxed, where tmux reaches
no socket, codex and any other `gh` form no credential, and a push to a local path no other repo's
hooks, so it fails closed.

Every Python this repo starts runs isolated (`-I`): hooks call `python3 -I`, scripts start with
`#!/usr/bin/python3 -I`, and `sys.executable` calls pass `-I`. Much of it runs outside the sandbox
(hooks, excluded commands, tmux, the status line, setup). Without `-I`, Python puts the script's
dir or the cwd first on its import path, honours `PYTHON*` variables and loads the user
site-packages, where a planted `usercustomize.py` or `.pth` file would run unsandboxed.
`settings.json` also denies `Edit(~/.local/**)` and `Edit(~/Library/Python/**)`, so the Edit
and Write tools can't plant one (sandboxed Bash already can't). `tests/setup/test_install_helpers.py`
enforces all of this over hooks/, bin/, tmux/, statusline/, git/, codex/, the skills' scripts and the
top-level scripts. The deck-production scripts are the one exception: they run only in sandboxed Bash and
import their siblings.

The Edit and Write tools aren't sandboxed, so `settings.json` also denies them the home paths that
code outside the sandbox runs, sources or trusts: `~/.local`, `~/.config`, tool and cache dirs, shell
and tool dotfiles, whatever `denyRead` hides, and the parts of `~/.claude` that load as code or
instructions. It denies two kinds of file by name as well: a `.claude/settings.json` or
`settings.local.json` in any project, and the session transcripts (`.jsonl`) under
`~/.claude/projects`. To change a project's settings, take the text the session gives you and paste it
in, or run it as a `!` line, which permission rules don't bind. On a Mac `merge-settings.py` turns
the two settings rules into ask rules, so there an Edit or Write to those files prompts, in auto
mode too: macOS's sandbox would hold git to a deny as well, and a sandboxed clone, merge or
`worktree add` fails in a repo that tracks the file. `tests/delegation/test_settings.py` pins the
list. The rest of `~/.claude/projects` (memory files), `plans` and `jobs` stay writable, and so does
`~/.cache/claude-sandbox`. A deny also binds the permission check on Bash paths, which has two
costs. A session's `rm`, `mv` or `sed -i` on those paths is refused, so you run it. And a skill or
agent can't be written straight into `~/.claude/skills` or `agents`: put it in this repo, from a
lane or another worktree, and let `setup.sh` link it. Editing `settings.machine.json` from a session
prompts each time, since `setup.sh` merges it into the live settings.

Asks cover what an excluded command could still be made to run or read:
- tmux: every other verb, alias and prefix, a bare `tmux`, a global flag, a `;` chain, a `#(`
  job, the `E:` and `T:` format modifiers (they expand a value as a format) and `display -I`;
- `claude`: the flags that turn off a guard, widen the permission mode (`auto` included), load
  config, tools, code or files from elsewhere, or resume another account's session under this
  sign-in (`--allow-account-switch`), hidden flags included; the subcommands that change
  the install, config, auth or sessions; `plugin test` and `eval` (they run code from a chosen
  path) and `sandbox run` (it runs the program it names). `claude ultrareview` and `claude accept-program` (it changes which programs Claude
  Code trusts) are denied;
- git's `--upload-pack`, `--receive-pack` and `--exec`, in every prefix git accepts;
- `gh auth status -t`; `gh run download`, which writes where it's told; and the flags that
  read a local file and send it to GitHub (`--input` and `--field` on any gh call, `-F` on
  `gh api`), since denyRead doesn't
  bind an excluded command. These asks match anywhere in the command, so a `-f` value whose text
  names one of these flags asks too. For `gh pr` and `gh issue`, `hooks/gh-publish-check.sh`
  parses gh's arguments instead (bundles like `-dF` too, which a glob misses) and refuses a file
  it reads (`--body-file`, `--recover`, `--attach`, a `pr create -T` template) unless it is a regular file in
  the project checkout or the sandbox's temp dir and off every denyRead path, so a draft's
  `--body-file` asks nothing (Hayden, 2026-12-01). That check holds only while
  hooks run: a project setting that turns hooks off removes it;
- `lane init --setup`, `--root`, `--push-ok`, `--tray`, `--plan-start`, `--coord-repo` or `--status-limit`, `lane done --abandon`, `codex-delegate --network` and
  `--no-scope` (these wrappers take no abbreviated flag), and the Windows shells.

The wrappers check their own path arguments the same way: `codex-delegate` refuses a `--dir` or
`--out` that is, holds or sits under a denyWrite path (codex's sandbox doesn't know that list), and
a `--brief` or `--prompt` under a denyRead path; `delegation-ledger wait` refuses such a `--log`
or `--file`. Both refuse while a user or managed settings file or `policy.toml` exists but won't
parse, since its lists can't be known. What CLAUDE.md, the skills and the agents tell Claude to run asks nothing, except
the lead's once-per-repo `lane init --root ... --setup` (a test scans them), and a suite fails
when the installed tmux, git or Claude Code has a verb or flag the inventory hasn't classified.
Spellings a glob can't anchor, such as a quoted verb, a global flag before a `claude` subcommand
or a hidden `claude` flag added after the inventory, are left to the classifier.

`rm` never asks. Ask rules for `rm -r` and `rm -f` stopped sessions and stalled delegated writers
mid-task, and a hook can't exempt agents from them: an ask rule prompts even when a PreToolUse
hook returns `allow`. The sandbox bounds where `rm` can write (the project, temp and the cache
dirs), `subagent-policy` keeps a delegated `rm -r` in its root or temp, and git holds committed
work. What's exposed: uncommitted work in the project, and an `rm` run outside the sandbox, which
only auto mode's classifier sees. To bring the asks back on one machine, put this in
`settings.machine.json` and re-run `setup.sh`:

```json
{"permissions": {"ask": ["Bash(rm -*r*)", "Bash(rm -*R*)", "Bash(rm -*f*)",
                         "Bash(rm * -*r*)", "Bash(rm * -*R*)", "Bash(rm * -*f*)"]}}
```

A rule's `*` spans words, so some safe commands are caught too. Denied: a `git -C` command whose
message mentions a guarded phrase (commit with `-F <file>`, or from inside the repo), and a
`git clean -n` dry run on a path containing `f`. Asked: any `git -C` command with `push` as a
later word, such as `git -C <dir> stash push`, and a push to a branch whose name contains `main`,
`HEAD`, `@` or `+`. Permission rules apply to delegated agents as well,
though `subagent-policy` refuses a writer's `git -C` outside its worktree before the push rule
sees it.
`tests/delegation/test_settings.py` pins each rule with a case only it catches.

## What's in here

| Path | What it is | Installs to |
|---|---|---|
| `CLAUDE.md` | Global instructions: working partnership, boundaries, voice, the explore -> spec -> plan -> execute -> verify -> review workflow | symlink `~/.claude/CLAUDE.md` |
| `settings.json` | Hooks, status line, env vars, enabled plugins, permission rules, and the Bash sandbox (curated baseline; see docs/delegation.md for the sandbox) | **copy** to `~/.claude/settings.json` (runtime-managed, not symlinked), merged with `~/.claude/settings.machine.json` when present |
| `merge-settings.py` | Merges the machine overlay into the baseline and keeps the live file's own top-level keys, for `setup.sh` | run by `setup.sh` |
| `marked-block.py` | Keeps one marked block at the end of a text file, written with one rename and backed up first: `setup-tmux.sh`'s `source-file` lines in `~/.tmux.conf`, and on macOS `setup.sh`'s `~/.local/bin` PATH line in `~/.zprofile` | run by `setup.sh` and `setup-tmux.sh` |
| `git/sandbox-stubs.ignore` | Git ignore patterns for the `/dev/null` mounts the Bash sandbox puts over protected dotfiles a repo lacks (they break `git add -A`) | upserted by `git/install-ignore.py` between markers in the global git excludes file (`core.excludesFile`, else `~/.config/git/ignore`); Linux only |
| `skills/` | The skills I authored: `coding-practices`, `research-discipline` (how to research, and the bar a plan's research file meets, which `hooks/plan-check.sh` asks for), `research-sourcing`, `technical-writing`, `formal-voice`, `casual-voice`, `staged-reader-review`, `ebook-extract`, `deck-production`, `vetting-sources`, `handoff`, `frontend-ui-discipline`, `ui-alignment`, `delegation`, `lanes`, `pass`, `server-code`, `auth-secrets`, `dependencies`, `data-layer`, `client-code`, `ai-features`, `user-data` and `launch` (the practices skills: safe defaults for server handlers, for auth, sessions and secrets, for adding a package, for migrations and SQL, for trackers and destructive actions in a UI, for LLM calls and the tools a model can call, for marketing email, subscriptions and forms that collect personal data, and for share pages, staging, sitemaps and debug endpoints, enforced by `hooks/practices-check.sh`), `exam-prep` (study notes, cheat sheets, mock exams and tutoring for a course exam, staged from intake to a retro), `quality-lens` (a maintainability review that runs only on its slash command, with findings capped at medium), `interview` (a long product-vision chat with researched suggestions, kept in `VISION.md`, in any repo; typed, and only the user ends it), `improver` (typed: one reading round of the setup improver, in which read-only agents read flagged moments from past sessions under a spend cap and the user judges at most three proposals), `frontend-motion` (motion and surface polish values, adapted from two MIT skills, see its `NOTICE`), `mocks` (one layout for every clickable design mock in any project: a template page with a corner zoom, optional screens and picks kept in the viewer's browser, a layout check that runs in headless Chromium, and a reference for comparing typefaces in place), `long-runs` (planning a long or multi-part job, what can be skipped and how a skip is written down; `CLAUDE.md` holds its one always-loaded line), `admin-work` (work only a person can do, such as making or replacing a key, a dashboard setting or an invite: its rules, a starter script, and `scripts/admin-kit`, which tries a filled-in script on fake tools and turns it into one paste), `verify-app` (writes an app repo its own `verify` skill: one command that launches the app, health-checks it, drives it like a user, saves evidence and cleans up, with closed exit codes; its `template/` harness is copied with one `cp` into the app repo's `scripts/verify/` or `tools/verify/`, and only a short recipe goes in `.claude/skills/verify/`), the hackathon mode's skills `hackathon`, `demo-first-scope`, `pitch` and `public-ready`, which load when typed, and `demo-video`, which also loads on a plain request, each a plain folder that works copied to another machine; and two mods, not skills (folders with `.claude-plugin/`, which Claude Code loads from `~/.claude/skills` as `<name>@skills-dir`): `autopass`, and `tray` (what waits on Hayden, kept outside the chat; off until `lane init --tray`, see docs/tray.md) | symlink per dir into `~/.claude/skills/`; a skill's `scripts/` CLI also symlinks into `~/.local/bin` when that dir exists (`deck-production` ships `deckkit`; `delegation` ships `codex-delegate`, `delegation-ledger` and `gh-public`; `lanes` ships `lane`; `handoff` ships `handoff-check`; `pass` ships `pass-respawn`; `tray` ships `tray`, which lists the open items; `exam-prep` ships `ed-pull`, which reads Ed Discussion, GET only); the portable ones (`CODEX_SKILLS` in `setup.sh`) also link into `~/.codex/skills/` |
| `agents/` | Delegation roles: `Explore` (overrides the built-in with a no-shell reader), `researcher`, `reviewer`, `writer`; see docs/delegation.md | symlink per file into `~/.claude/agents/` |
| `hooks/agent-spawn-guard.sh` | PreToolUse(Agent) guard: denies a `writer` spawn that doesn't pass `isolation` on the call, and a named spawn without the `team-` prefix; fails closed | symlink `~/.claude/hooks/agent-spawn-guard.sh` |
| `hooks/delegation-ledger.sh` | SubagentStart/SubagentStop hook: appends a pointer row per delegated agent to the delegation ledger; as a PostToolUse hook, sends a delegated agent its deadline nudge; never blocks | symlink `~/.claude/hooks/delegation-ledger.sh` |
| `hooks/delegation-due.sh` | SessionStart hook: runs the cheap delegation checks in the background (the quick canary on a new Claude Code version, a daily audit) and shows a line only when something is due, when a session starts with a source the hooks don't know, or when a watch needs Hayden: one whose waiter's exit reaches nobody, or one that ended while no Claude process listened; fails open | symlink `~/.claude/hooks/delegation-due.sh` |
| `hooks/subagent-policy.sh` | PreToolUse(*) policy for delegated agents only (rules in `skills/delegation/policy.toml`): no leaving the sandbox, no destructive git, no MCP writes, protected paths, the researcher allowlist, writers held to their worktree; fails closed | symlink `~/.claude/hooks/subagent-policy.sh` |
| `hooks/watch-guard.sh` | Stop hook (main thread): blocks a stop once when a `delegation-ledger wait` watch has lapsed or a background command was killed at its time limit, with the re-arm command (`skills/delegation/scripts/watch-guard`); fails open | symlink `~/.claude/hooks/watch-guard.sh` |
| `hooks/stop-check.sh` | Stop hook (lane sessions only): blocks a turn's end once when it ends with nothing to wait on (no Waiting on you or `Waiting on <who>:` line, no background job, no message to the lead or a lane, no pass) and Hayden's own prompt didn't start it; a shim over `hooks/stop_check.py`; fails open, with errors in `stop-check.err` and each block in `stop-check.log` in the state dir | symlink `~/.claude/hooks/stop-check.sh` and `stop_check.py` |
| `hooks/report-check.sh` | PreToolUse(SubagentHandback)/SubagentStop hook: sends a delegated role's malformed report back, at most twice; fails open | symlink `~/.claude/hooks/report-check.sh` |
| `hooks/handoff-reminder.sh` | UserPromptSubmit hook: on a wrap-up / handoff / clear-memory signal, reminds me to invoke the `handoff` skill instead of improvising it, or the `pass` skill on a terse "... and pass"; a shim over `hooks/handoff_reminder.py`, which holds the classifier | symlink `~/.claude/hooks/handoff-reminder.sh` and `handoff_reminder.py` |
| `hooks/session-title.sh` | UserPromptSubmit hook: sets the terminal tab title to `<repo> · <label>` via `sessionTitle`, so tabs are tellable apart (the repo is the one the session launched in, so a Bash `cd` doesn't rename it; in a lanes repo a lane's `<repo>` is `<project>/<lane id>` and the recorded lead's `<project>/lead/<device>`, the key `lane addr` gives for a session on another device); the label comes from the Stop-hook Haiku cache (`.title.txt`), falling back to the current prompt's first line | symlink `~/.claude/hooks/session-title.sh` |
| `hooks/stop-ring.sh` | Stop hook: plays the notify sound (Windows' through `powershell.exe`, macOS's Glass through `afplay`) when a session you see finishes (a tab, a plain terminal or a mapped background session), not a subagent, an unmapped background session, a `claude -p` run, a turn that ends with an agent or shell still running for it, or one a queued notice or prompt restarts within a second, and not while the device-wide mute holds the sound (`hooks/mute_state.py`); logs each decision to `ring.log`, and writes the session's stop record (`stops/<session>.json`: time, tasks in flight, the transcript path, the replies of the last 5 turns; records older than 7 days go) for `pass-respawn`; also sets the tab glyph for a main session's Stop (busy while a counted agent or shell runs, else idle) and runs `wants_input.py` in the background, which paints the tab's ask (a green ✳) when the reply wants you, or a grey `?` when that check fails; a shim over `hooks/stop_ring.py` | symlink `~/.claude/hooks/stop-ring.sh` and `stop_ring.py` |
| `hooks/notify.sh` | Notification(permission_prompt) hook: pops a toast (on Windows, resolving the toast path per platform: WSL via `wslpath`, native Windows git-bash via `cygpath`; on macOS, Notification Center through `osascript`) and rings like `stop-ring.sh`; obeys the device-wide mute: no ring while the sound is muted (the toast then shows without its chime), and no toast while toasts are muted | symlink `~/.claude/hooks/notify.sh` |
| `hooks/tmux-state.sh` | Prompt, tool, SubagentStop, PermissionRequest, Notification and SessionStart hook: sets `@claude_state` (busy, wait, idle; it keeps `stop-ring.sh`'s unknown on a subagent's event) on the tmux window the session is shown in, for the indicator in `tmux/claude.conf`; keeps a set of who holds a dialog open (`@claude_wait_by`), so the tab stays waiting until every open dialog is answered; the Stop's state is `stop-ring.sh`'s; does nothing outside tmux | symlink `~/.claude/hooks/tmux-state.sh` |
| `hooks/session-pane.sh` | Sourced by the three hooks above, not a hook: finds the tmux pane a session is shown in, and whether a person sees it; holds the glyph's wait-set helpers and `read_mute`, which reads the device-wide mute for `notify.sh` and `stop-ring.sh` | symlink `~/.claude/hooks/session-pane.sh` |
| `hooks/wants_input.py` | Not a hook: `stop-ring.sh` runs it, detached, on a main session's Stop; reads the reply's wait lines (a Waiting on you list is `yes`; only `Waiting on the lead:` or lane lines ending the reply is `no`), else asks Haiku whether the reply's last 2,000 characters want the person (a question, an approval, a step only they can do); prints `yes`, `no` or `error` with the path that decided (or the error) and the time taken | symlink `~/.claude/hooks/wants_input.py` |
| `hooks/mute_state.py` | Not a hook: the device-wide mute's flag (`$XDG_STATE_HOME/dotclaude/mute.json`), its reader and its locked writer; `read_mute` runs `mute_state.py check` only when a flag is there, and `tmux/claude-mute` and `pass-respawn` load it; a flag it can't read mutes nothing (see Hooks, "The device-wide mute") | symlink `~/.claude/hooks/mute_state.py` |
| `hooks/haiku.py` | Not a hook: the direct Haiku Messages-API call (Claude subscription OAuth token, stdlib urllib, no API key) that `session-summary.sh` and `wants_input.py` share | symlink `~/.claude/hooks/haiku.py` |
| `hooks/context-watch.sh` | Stop, PostToolUse and SessionStart(`compact`) hook: the auto-pass watcher; writes the context size to `ctx/<session>.json` (blank after a compact until a real count lands) and, at 300k, 480k and 520k (derived from `autoCompactWindow`), tells the session to run the pass skill, or with autopass off shows you one line at 520k; a shim over `hooks/context_watch.py`, which shares `hooks/autopass_state.py` (tiers, the tab flag, on or off); fails open, with errors (and why a checkout under a lanes root fell back to off) in `context-watch.err` in the state dir | symlink `~/.claude/hooks/context-watch.sh`, `context_watch.py` and `autopass_state.py` |
| `hooks/autopass_toggle.py` | Not a hook: the `skills/autopass` mod runs it for `/autopass on\|off\|status` (`autopass_toggle.py SESSION_ID CWD ARGS`), and it prints the one reply | symlink `~/.claude/hooks/autopass_toggle.py` |
| `hooks/pass-banner.sh` | SessionStart (`startup`) hook: after a plain `/pass` respawned the tab, shows what the old session said in its last turn, once, as a banner you see and the model doesn't (its format and caps: the shim's header); a shim over `hooks/pass_banner.py`; fails open | symlink `~/.claude/hooks/pass-banner.sh` and `pass_banner.py` |
| `hooks/pass-notice.sh` | UserPromptSubmit and PostToolUse (main thread) hook: when `pass-respawn`'s waiter dropped a `/pass`, adds its notice (`pass-notice/<session>.json` in the state dir) once as context to the session's next prompt or tool call, so the session stops waiting and says why; exits before Python when no notice is there; a shim over `hooks/pass_notice.py`; fails open, with errors in `pass-notice.err` in the state dir | symlink `~/.claude/hooks/pass-notice.sh` and `pass_notice.py` |
| `hooks/md_render.py` | Not a hook: the stdlib markdown-to-terminal renderer (bold, italic, code, links, headings, lists, code blocks, tables, wrapped by terminal cells) that the banner and `tmux/pass-last` load by path | symlink `~/.claude/hooks/md_render.py` |
| `hooks/session-registry.sh` | SessionStart/SessionEnd hook: records which session is open in which tmux tab (`$XDG_STATE_HOME/dotclaude/open-sessions/`), with the window's tab bar placement (`@tab_place`, as `place`) and the `--model` and `--effort` its claude launched with (as `model` and `effort`), for `claude-restore`; deletes the entry on `/exit` or `/clear`, marks it when the window or claude is killed; then hands each payload to `claude-saved` (Star and Shelve; the star follows `/clear`); does nothing outside tmux | symlink `~/.claude/hooks/session-registry.sh` |
| `hooks/session-summary.sh` | Stop hook: regenerates the session's short (`<=32`-char) tab label via a direct Haiku Messages-API call (`hooks/haiku.py`: Claude subscription OAuth token, stdlib urllib, no API key/jq), detached so it never blocks; caches it to `<config-dir>/session-summaries/<session_id>.title.txt` for `session-title.sh` | symlink `~/.claude/hooks/session-summary.sh` |
| `hooks/overwrite-guard.sh` | PreToolUse(Write\|Bash) hook: denies a Write over a file this session hasn't read, or one that cuts a file of 1 KB or more to under a fifth, and denies once a Bash `>` or `tee` that would empty such an unread file; a shim over `hooks/overwrite_guard.py` (which loads `hooks/excluded_guard.py`'s lexer); fails closed for a call that may overwrite a file | symlink `~/.claude/hooks/overwrite-guard.sh` and `overwrite_guard.py` |
| `hooks/ask-check.sh` | PreToolUse(AskUserQuestion) hook: denies a risky ask once, before the dialog, with a 6-point checklist as the reason, and lets the resend through; a shim over `hooks/ask_check.py`; fails open | symlink `~/.claude/hooks/ask-check.sh` and `ask_check.py` |
| `hooks/plan-check.sh` | PreToolUse(ExitPlanMode) hook, the research gate: refuses a plan with no `## Research` section (a saved research file, or `none needed: <why>`) every time, and refuses once a `none needed` plan that names a scope trigger; a shim over `hooks/plan_check.py`, which reuses `practices_check.py`'s off switch and error log; fails open but loud | symlink `~/.claude/hooks/plan-check.sh` and `plan_check.py` |
| `hooks/plan-start.sh` | PreToolUse, PermissionRequest and PostToolUse(ExitPlanMode) hook, and PreToolUse on Bash, Monitor, Agent, connector and publishing tools: in a repo opted in with `lane init --plan-start`, starts a lane's plan without a click when its `## Start` section allows it, tells the model that this is no approval, and until Hayden types asks before a call that writes outside this PC; a shim over `hooks/plan_start.py`, which reads commands with `bash_words.py` and `outward_guard.py`; the start fails to the dialog, the gate fails closed to an ask | symlink `~/.claude/hooks/plan-start.sh` and `plan_start.py` |
| `hooks/practices-check.sh` | PreToolUse(Edit, Write, MultiEdit, Bash), PostToolUse(Bash) and SessionStart hook: the engine for the practices skills' `events.toml` files. It denies an edit once until its skill is loaded, denies once on a bad pattern, and re-injects the skills' must-hold lines after compaction. At a commit it reports what the new commits add that a rule flags, it denies a `git push` once while unpushed commits hold findings, and it denies `gh pr ready` once until a reviewer ran with the touched skills' lines. It refuses `gh pr ready` and a non-draft `gh pr create` every time until the PR body has a `Skipped:` line (`Skipped: nothing` passes), read with `gh pr view`. It denies a package install once per new package until its install scripts are read or turned off (SEC-64), and it denies once a Bash command whose text a rule flags (L2b). A shim over `hooks/practices_check.py`; the Bash entries sit behind a shell prefilter; fails open but reports errors at session start | symlink `~/.claude/hooks/practices-check.sh`, `practices_check.py` and `bash_words.py` |
| `hooks/long-runs-check.sh` | PreToolUse(Bash) hook: denies a heavy gate once per session and compaction window until the `long-runs` skill is loaded. Heavy gates are `lane trial`, `lane lock suite` or `gate`, a repo's `[long_runs] gates` in `.claude/practices/config.toml`, and a second different whole test suite (`tests/run_suites.py` with `all` or several suites counts at once). A shim over `hooks/long_runs_check.py`, behind a shell prefilter; fails open | symlink `~/.claude/hooks/long-runs-check.sh` and `long_runs_check.py` |
| `hooks/lane-identity.sh` | SessionStart/Stop/SessionEnd hook: tells a lane session its identity and registers it, puts the heavy-run guard on PATH in a lane of a repo that opts in, prints one board line in a lanes repo's main checkout and relinks the lead record on a proven resume, /clear or /pass of the lead, mirrors a lane's record; a shim over `hooks/lane_identity.py`; fails open | symlink `~/.claude/hooks/lane-identity.sh` and `lane_identity.py` |
| `hooks/lane-guard.sh` | PreToolUse(Edit/Write/MultiEdit) hook: denies writes to another lane's record or the lanes CLI's data, and relative identity in status files; a shim over `hooks/lane_guard.py`; fails closed for those files | symlink `~/.claude/hooks/lane-guard.sh` and `lane_guard.py` |
| `hooks/delete-guard.sh` | PreToolUse(Bash) hook, sandbox-off commands only: denies a delete whose path uses a variable the command didn't set, a command substitution that would widen it if empty, the output of a command other than plain `mktemp` (or a line `read` took in) at its start, or a top-level or home tree, inside a `$(...)` too; a shim over `hooks/delete_guard.py`, which reads commands with `hooks/bash_words.py`; fails closed for a command that names a delete | symlink `~/.claude/hooks/delete-guard.sh`, `delete_guard.py` and `bash_words.py` |
| `hooks/excluded-guard.sh` | PreToolUse(Bash) hook, excluded commands only: refuses one whose cwd resolves to another repo or to a broken git dir git would look past, or sits below its repo top, whose git config, legacy remote files, local remote URLs, local repository words (a remote group's members too) or PATH a sandboxed session could write, a default remote (or `lane`'s own `origin`) the config doesn't define, a `url.<base>` rewrite base that isn't a network URL with a host, a fetch, pull or push with submodule recursion on, a `gh` flag before a `pr` or `issue` subcommand, git's dir location variables set, a force push other than the one pinned lease form, or a `claude` or `codex` call outside the project root; a shim over `hooks/excluded_guard.py`; fails closed for excluded heads | symlink `~/.claude/hooks/excluded-guard.sh` and `excluded_guard.py` |
| `hooks/git-protected-guard.sh` | PreToolUse(Bash) hook on sandboxed git that rewrites the tree (switch, checkout, reset, merge, rebase, cherry-pick, revert, am, stash, restore, bisect, pull): refuses one that would write a path the sandbox keeps read-only, since git would half-apply it; a shim over `hooks/git_protected_guard.py`; fails closed for those subcommands | symlink `~/.claude/hooks/git-protected-guard.sh` and `git_protected_guard.py` |
| `hooks/outward-guard.sh` | PreToolUse(Bash) hook on commands whose effect leaves the machine: asks before a deploy or a write to a remote database, refuses publishing a package and every call of `op` or `bw` (1Password's and Bitwarden's command line tools), and passes dry runs and local forms; a shim over `hooks/outward_guard.py`; fails closed to an ask | symlink `~/.claude/hooks/outward-guard.sh` and `outward_guard.py` |
| `hooks/gh-publish-check.sh` | PreToolUse(Bash) hook on publishing `gh pr`/`gh issue` calls and `gh api`: denies a file gh would read that isn't a regular file in the project or the sandbox's temp dir, off denyRead and the project's own `Read(...)` deny rules, and text matching the private denylists the fixed index `~/.config/dotclaude/gh-denylists` names; asks on a GraphQL mutation and on a REST call that merges (`pulls/N/merge`, `merges`, `merge-upstream` with a method other than GET); a shim over `hooks/gh_publish_check.py`; fails closed | symlink `~/.claude/hooks/gh-publish-check.sh` and `gh_publish_check.py` |
| `hooks/push-guard.sh` | PreToolUse(Bash) hook: in a repo opted in with `lane init --push-ok`, lets CLAUDE.md's two standing push OKs run (a private repo's lead branch from the main checkout, a shared lane's own `lane/<id>` branch from that lane) only as a plain `git push origin <branch>` whose checks pass; from those two places asks on any other push and on any other sandbox-off call whose text names git and then push; in any repo, opted in or not, asks on every push from any checkout while a lane carries a private-fix flag, and on each push with no standing OK to a repo GitHub doesn't call private; when GitHub doesn't call the repo private, refuses a standing push that carries a private-denylist hit, turns a hit on any other push it can read into a prompt (or a warning in the one it gets anyway), and refuses a push, written as one plain command, of a commit whose author or committer address git made up from a hostname or of the lead branch's commits that `origin/main` lacks (the lead branch under its own name asks); a shim over `hooks/push_guard.py` (which loads `excluded_guard.py` and `gh_publish_check.py` by path); fails closed (asks) | symlink `~/.claude/hooks/push-guard.sh` and `push_guard.py` |
| `hooks/handoff-gate.sh` | PreToolUse(Bash) hook on every command naming gh: refuses `gh pr ready`, a non-draft `gh pr create` and their `gh api` forms while `handoff-check` fails where the PR's head branch is checked out. On a lane's PR it refuses ready, create and `gh pr merge` while `handoff-check` fails on the lane's record or `lane ls` shows `handoff?` for the lane, from any checkout of the PR's repo. It runs `handoff-check --gate`, which accepts a record any session of the lane wrote after HEAD's commit (outside a lane, HEAD's commit alone dates it), so the new session a `/pass` starts doesn't make the handoff it carries stale. The status file is the root STATUS.md (an untracked one passes). On a PR to a repo the gh login can't push to, it also refuses a diff that changes STATUS.md. Wherever gh could run with the login (any sandbox-off command, or a sandboxed line whose first word is gh), it refuses a command that names gh and that it can't read under a strict alphabet (a `$` or other expansion, except a bare `$NAME` starting a redirect target, a glob, an unquoted brace, a `<`, a backslash, `eval`, a shell `-c`), names the two bare calls that wait for checks or a run, and judges in full each gh call it reads, in a pipe or chain too. A sandboxed line whose first word isn't gh is left alone: gh there has no login. There is no off switch; a `!` line runs no hook. The rules and limits are in the module docstring. A shim over `hooks/handoff_gate.py`; fails closed | symlink `~/.claude/hooks/handoff-gate.sh` and `handoff_gate.py` |
| `hooks/excluded-check.sh` | SessionStart hook: shows what the excluded-command guard would refuse from the session's project and PATH, with the Edit deny rule for each dir, once per change in those findings; runs `excluded_guard.py --session`; fails open | symlink `~/.claude/hooks/excluded-check.sh` |
| `hooks/macos-check.sh` | SessionStart hook, macOS only: puts one line in context (hand a package install that hits the `.vscode` sandbox deny to the user's terminal, never retry it unsandboxed) and warns when the session's PATH lacks python3 3.12 or newer, bash 5 or newer, or `timeout`/`gtimeout`; prints nothing elsewhere; fails open | symlink `~/.claude/hooks/macos-check.sh` |
| `hooks/memory-git.sh` | SessionStart/Stop hook: commits every project's auto-memory to a local-only git repo (`$XDG_STATE_HOME/dotclaude/memory.git`); never blocks | symlink `~/.claude/hooks/memory-git.sh` |
| `hooks/blank-display.sh` | SessionStart hook: in a repo that opts in with `git config dotclaude.blankDisplay true` (every worktree of it), sets `DISPLAY` and `WAYLAND_DISPLAY` empty for Bash through `CLAUDE_ENV_FILE`, so a headed browser can't open in front of you; silent elsewhere; a shim over `hooks/blank_display.py`; fails open; see docs/chrome-devtools-wsl.md "Background Windows Chrome for probes" | symlink `~/.claude/hooks/blank-display.sh` and `blank_display.py` |
| `hooks/improver-due.sh` | SessionStart hook: once a week starts the setup improver's collector in the background (`hooks/improver_collect.py`: counts of refusals, prompts, risky commands, hook timeouts and rule slips in past sessions, no model call), and adds a line when a run failed, never finished or none passed for two weeks; never blocks | symlink `~/.claude/hooks/improver-due.sh` and `improver_collect.py` |
| `hooks/disk-free.sh` | SessionStart hook: on WSL, a line in the session while C: has less free space than the warning line (50 GB, or `~/.config/dotclaude/disk-free-min-gb`); silent otherwise; fails open; see docs/thermal-log.md "Disk" | symlink `~/.claude/hooks/disk-free.sh` |
| `hooks/sandbox-caches.sh` | SessionStart hook: creates `~/.cache/claude-sandbox/<tool>` dirs and, through `CLAUDE_ENV_FILE`, exports the cache vars of npm, bun, uv, pip, pnpm and node-gyp to them for sandboxed Bash only, so the sandbox keeps the default caches (where plugin MCP servers and unsandboxed installs run from) read-only; silent; fails open, and a sandboxed install then gets a write error | symlink `~/.claude/hooks/sandbox-caches.sh` |
| `bin/cache-unlink` | Counts, per project, the files under the dirs you name that are hardlinks into the uv, pnpm or bun cache (installs made before copy mode, sandbox gap N3; `--files` lists them); `--apply` gives each a copy of its own, writing only through dirs it opened without following a link. Links inside a cache never count; an unreadable dir makes the report incomplete. Run it from a terminal: it refuses inside the sandbox | symlink `~/.local/bin/cache-unlink` when that dir exists |
| `bin/practices-gate` | Turns the practices gate off for a dir until a date, or one rule with a reason, and turns it back on. You run it with a `!` line; deny rules stop a session running it under its usual spellings. It writes `~/.local/state/dotclaude/practices-off.json` | symlink `~/.local/bin/practices-gate` when that dir exists |
| `bin/deny-coverage` | Reports what code outside the sandbox runs from home that no Edit deny rule covers: what each PATH entry, hook, status line and MCP server leads to (each link hop, a script's interpreter, a virtualenv's home and `.pth` paths, what a script sources or execs), what the shell startup files source, plus home dot-dirs, `~/go`, `~/nltk_data`, `~/sdk` and `~/.cache` dirs, and a memory file above projects. It prints the rules to paste into `settings.machine.json` and changes nothing. It doesn't follow a path built from a variable other than `$HOME`, `$0` or `$BASH_SOURCE`, or a bare command name, and it doesn't scan home's dot-files, whose code-running ones `settings.json` names | symlink `~/.local/bin/deny-coverage` when that dir exists; `setup.sh` runs it after installing the settings |
| `bin/claude-file-history` | Lists and restores Claude Code's own backups of a file (`~/.claude/file-history`), found through the transcripts | symlink `~/.local/bin/claude-file-history` when that dir exists |
| `bin/npx` | Shim ahead of the real npx: for a launch by Claude Code (an MCP server, which starts in the project dir) or an exact-version spec (`pkg@1.2.3`), it puts `--prefix=/` first, so npx takes no package from the project dir's `node_modules` and reads no `.npmrc` there (sandbox gap N2). A launch by Claude Code also starts at `/` (sandbox gap SW1), so the server's cwd is `/`: a relative path it is given or writes to resolves there. The shim refuses a dot path on such a launch (`.`, `./x`, `--root=../x`, exit 1), which would otherwise name `/` or a dir under it with no error, so give that server an absolute path. A version-manager npx behind the shim (asdf, mise) that takes its version only from the project dir fails there: set a global default. Anything else keeps its cwd, such as your own `npx tool@1.2.3 ./x`, and without an exact version, such as your own `npx tsc`, reaches the real npx untouched. An npx command in a hook can run from `/`, so give it absolute paths and no glob: `npx prettier --write "**/*.js"` would walk the whole disk. `--prefix=/` also makes `/` npm's global prefix for that run (`npm_config_prefix=/` reaches the package). So a project's own MCP server that needs the project's registry or local install should start with `node <path>`, not npx: under the shim, `npx -y @corp/mcp` would resolve on the public registry | symlink `~/.local/bin/npx` when that dir exists (ahead of `/usr/bin` on PATH); an npx already there that isn't dotclaude's (npm's own, with npm's prefix at `~/.local`) is left alone and named |
| `bin/chrome-bg` | WSL2 only, run sandbox-off: runs Windows Chrome behind all your windows for headed puppeteer probes; `run -- CMD` hands CMD the browserURL in `$CHROME_BG_URL` and stops Chrome when CMD ends, `start`, `stop` and `ls` manage detached runs, `check` is the live self-test; see docs/chrome-devtools-wsl.md "Background Windows Chrome for probes" | symlink `~/.local/bin/chrome-bg` when that dir exists |
| `bin/chrome-time` | Times one action in Windows Chrome, the way a person does at the Performance panel: `read` prints the input's task, the animation-frame tasks after it, the window's longest task, long tasks and frame gaps from any saved trace; `ab` (WSL2 only, sandbox-off) runs paired A/B rounds of two builds in a chrome-bg run, throttled, signed in from a mode-600 storage file, and reports medians, ranges and an exact Wilcoxon signed-rank p per metric, warning when the PC was in use during the rounds or a Chrome process stayed power-throttled; see docs/chrome-devtools-wsl.md "Timed runs (chrome-time)" | symlink `~/.local/bin/chrome-time` when that dir exists |
| `bin/thermal-log` | WSL2 only: reads the thermal log (`status`, `tail`, `around <UTC time>`, `around --last-41`, sandboxed) and is its WSL half's sampler (`sample`, run by a systemd user unit, which also toasts when C: runs low); `stage` and `verify-install` are setup-thermal-log.sh's; see docs/thermal-log.md | symlink `~/.local/bin/thermal-log` when that dir exists; the unit by `setup-thermal-log.sh` |
| `templates/` | `SPEC.md`, `PLAN.md`, `STATUS.md` scaffolds for full-track work that survive `/clear`, and `LANE.md`, a lane's record | symlink per file into `~/.claude/templates/` |
| `codex/` | Codex CLI config (config.toml baseline + AGENTS.md + merge-config.py); see docs/codex.md | symlink `AGENTS.md` into `~/.codex/`; merge `config.toml`'s keys into the local `~/.codex/config.toml` (Codex writes to it, so it is never linked; `auth.json` stays local) |
| `notify-toast.ps1` | Windows toast script that `notify.sh` renders for the Notification hook (and `pass-respawn` for a refused `/pass`); `-Silent` turns off Windows' own toast chime, which both pass while the device-wide mute holds the sound | symlink `~/.claude/notify-toast.ps1` |
| `plugins/marketplaces.json` | Marketplaces to register | consumed by `setup.sh` |
| `plugins/enabled.json` | Plugins to install and enable; one set to `false` is neither (must equal the baseline `settings.json`'s `enabledPlugins`; a test pins it) | consumed by `setup.sh` |
| `statusline/ctx-breakdown.py` | ccstatusline widget: colored per-category context chips (system prompt, tools, agents, memory, skills, MCP, messages); the total chip colors by the auto-pass tiers, ends in `A` when auto-pass is on, and the widget writes the model's window for the watcher (imports `hooks/autopass_state.py` through its real path) | symlink `~/.config/ccstatusline/ctx-breakdown.py` |
| `statusline/limit-5h.py` | ccstatusline widget: the 5-hour limit's percent and elapsed time, only when Claude Code reports one (reads stdin only) | symlink `~/.config/ccstatusline/limit-5h.py` |
| `statusline/ccstatusline-settings.json` | ccstatusline layout baseline that wires the ctx-breakdown and limit-5h widgets in | installed by `setup.sh` to `~/.config/ccstatusline/settings.json` (paths patched per machine, and each widget runs as `"<python3>" -I "<script>"`); an existing file that isn't a readable JSON object, has a malformed `lines` list, nests too deep to write back or lacks the ctx widget is backed up to `settings.json.pre-dotclaude-<ts>` first, and one an earlier install gave the retired session-summary rows loses them; the four 5h widgets earlier baselines shipped become the limit-5h widget; the write goes through a copy renamed into place, and a destination that isn't a regular file (a directory, a dangling link) or can't be backed up or written is left alone with a warning |
| `tools.json` | Standalone CLI tools (ccstatusline via bun) | consumed by `setup.sh` |
| `docs/PLUGINS.md` | One-line description of each plugin | reference |
| `docs/delegation.md` | Delegation hardening: design, verified facts, known gaps, install order, next stages | reference |
| `docs/prose-is-not-a-permission.md` | Blog post on the delegation work: why a prompt can't limit an agent's authority, and the layers that can | reference |
| `docs/images/` | The post's diagram: `delegation-layers.svg` (source) and `delegation-layers.png` (2x render) | reference |
| `tests/run_suites.py` | Runs suites one process per test file, 6 at once, and reports exact counts and failing tests (`all` for every suite); exits non-zero when a test fails, or when one that discovery finds neither ran nor was skipped. A failure one file causes in another shows only with `--plain`, one process per suite. `tests/delegation/test_run_suites.py` tests it | `python3 tests/run_suites.py setup lanes` from the repo root |
| `tests/delegation/` | Unit tests for the delegation pieces (no model calls) and `run.py`, a live harness that spends model calls | run from the repo root |
| `tests/practices/` | The practices skills' eval (`server-code`, `auth-secrets`, `dependencies`, `data-layer`, `client-code`, `ai-features`, `user-data` and `launch`; each case names its owner): `run.py` runs live `claude -p` sessions on planted-bug tasks in a small Next-shaped app and grades each with a hidden oracle under bwrap (spends model calls, runs sandbox-off), and `test_oracles.py` proves each oracle offline against good and bad overlays (no model calls). The Supabase cases grade on PGlite, a Postgres in WebAssembly pinned in `oracle_pg/`, and their tests skip until it's installed. The client-code cases render the agent's components in headless Chrome with real React, pinned in `oracle_dom/`; they need a `chrome-headless-shell`, found through `ORACLE_CHROME_DIR` or Playwright's cache, and their tests skip without the install or a Chrome | `npm ci --ignore-scripts` in `tests/practices/oracle_pg/` and `tests/practices/oracle_dom/` once, then `python3 -m unittest discover -s tests/practices -t tests/practices`; `run.py` by hand from the repo root |
| `tests/setup/` | Unit tests for `merge-settings.py`, `git/install-ignore.py`, and the prompt and session hooks (`handoff_reminder.py`, `session-title.sh`, `session-summary.sh`), the tmux and sound hooks (`test_tmux_hooks.py`), the device-wide mute's flag (`test_mute_state.py`), its CLI, bar mark and menu (`test_claude_mute.py`) and the toast's `-Silent` (`test_notify_toast_ps1.py`, reading `notify-toast.ps1` statically), `tmux/tmux-claude-status` (`test_tmux_claude_status.py`), the tmux scripts' macOS paths (`test_tmux_darwin.py`, on a fake procmac, `ps` and `stat`), the restore after tmux dies (`test_session_registry.py`, `test_claude_restore.py`), Star and Shelve (`test_claude_saved.py`), the grouped tab bar (`test_tmux_tab_bar.py`), the replies across a pass (`test_pass_banner.py`, `test_pass_last.py`, `test_md_render.py`), the drop notice (`test_pass_notice.py`), the auto-pass watcher and `/autopass` (`test_context_watch.py`), the ctx widget's tiers, cue and window write (`test_ctx_breakdown.py`), `setup-tmux.sh` (`test_setup_tmux.py`; its one-rename links and `~/.tmux.conf` write in `test_setup_tmux_link.py`), the macOS prerequisite check and `~/.zprofile` PATH block (`test_macos_prereqs.py`, `test_macos_path.py`), the overwrite and delete guards, the ask check (`test_ask_check.py`), the practices check (`test_practices_check.py`, which also runs every `practices_samples/*.toml` sample against its skill's `events.toml`), `memory-git.sh`, `claude-file-history`, Alt+V's inbox and the laptop scripts (`test_paste_inbox.py`; its real tmux and Windows PowerShell cases run only outside the sandbox), the Mac's Ctrl+V and its installer (`test_mac_paste.py`, on stand-ins for `ssh` and `osascript`; needs zsh and node), Ctrl+Z in Claude panes (`test_ctrlz_off.py`; its real tmux cases run only outside the sandbox), the display hook (`test_blank_display.py`), the C: free-space hook (`test_disk_free.py`, on a fake `df`; WSL only), the setup improver's collector and its hook (`test_improver.py`, on the collector's own made-up transcript) and its reading round's script (`test_improver_round.py`), the sandbox caches hook (`test_sandbox_caches.py`), `chrome-bg` with its supervisor (`test_chrome_bg.py` on a fake supervisor and CDP server, `test_chrome_bg_ps1.py` reading `chrome-bg.ps1` statically; nothing launches Chrome; see docs/chrome-devtools-wsl.md), `chrome-time` (`test_chrome_time.py`: `read` on synthetic traces, `ab`'s input, tracing and storage on a fake CDP object, its statistics, spec and report; nothing launches Chrome), the thermal log (`test_thermal_log.py` on fake data, `/proc`, lane state, free space and Windows programs, its low-disk toast included; `test_thermal_log_ps1.py` reading `thermal-log-win/*.ps1` statically), and the clock guard (`test_clock_use.py`: tests time durations with `time.monotonic()`, and a real epoch stamp keeps `time.time()` with `# wall clock` ending its line); `replay_history.py` and `replay_ring.py` are local-only replay tools, not unit tests | `python3 -m unittest discover -s tests/setup -t tests/setup` |
| `tests/deck_production/` | Unit tests for `deck-production`'s `deckkit geometry` gate (rule matrix on canned probe output, plus an end-to-end run over the synthetic `fixtures/geodeck` that skips without a headless Chrome) `deckkit regress`'s geometry facts, and `deckkit doctor`'s exit codes | `python3 -m unittest discover -s tests/deck_production -t tests/deck_production` |
| `tests/lanes/` | Unit tests for the `lane` CLI, the lane hooks and `handoff-check`, on a throwaway bare origin plus clone (no network) | `python3 -m unittest discover -s tests/lanes -t tests/lanes` |
| `tests/hackathon/` | The hackathon mode's skill files: how each triggers, that each folder stands alone, attribution, and no private name (`test_skill_files.py`, with a private denylist when it exists); `secret-scan` against planted secrets in temp repos; the `demo-video` template, its voiceover step on stand-in takes (needs Node and ffmpeg), and real recorded takes only when `HACKATHON_PLAYWRIGHT` names a dir holding `node_modules/playwright` | `python3 -m unittest discover -s tests/hackathon -t tests/hackathon` |
| `tests/mocks/` | Tests for `mocks`: `test_layout_check.py` runs the layout check on the template and on copies with one planted break each, so every assertion is shown to fail, and on the four previous templates (`fixtures/`), which must keep passing; `test_template.py` drives the template's own behaviour in headless Chromium (screen jumps, Shows on, pan, corner controls, Copy choices, kept scroll, picks kept across a reload and a new version, Reset, the detail forms, option tips, pairing, group headings, compare with pasted choices and the config's shipped sets, and an old config in the new shell); `test_skill_files.py` checks the skill's trigger, that its folder stands alone, and no string from a private denylist; the browser cases need a chrome-headless-shell and skip without one | `python3 -m unittest discover -s tests/mocks -t tests/mocks` |
| `tests/admin_work/` | The `admin-work` skill: the starter script and `admin-kit` on invented tools (`test_admin_kit.py`), each promise of the starter broken in a copy, and mistakes in the filled-in part, so the runs must notice (`test_breaks.py`, `test_careless_jobs.py`, `test_careless_proofs.py`), correct jobs it must pass (`test_correct_jobs.py`), the paste in real bash and zsh (`test_paste.py`), and its text (`test_skill_files.py`); `cases.json` is for the live eval, which spends model calls | `python3 -m unittest discover -s tests/admin_work -t tests/admin_work`; `python3 tests/long_runs/run.py --skill admin-work --models opus-5.6 --arms AB --out DIR` for the live eval |
| `tests/long_runs/` | The `long-runs` skill: `test_long_runs.py` pins its text and the eval harness (no model calls); `run.py` is the manual live eval, which spends model calls and needs the sandbox off | `python3 -m unittest discover -s tests/long_runs -t tests/long_runs`; `python3 tests/long_runs/run.py --out DIR` for the live eval |
| `tests/verify_app/` | The `verify-app` skill: `test_harness.py` runs the template's `verify.py` against a stdlib fixture app in a temp repo laid out as the generator leaves one, one planted break per promise (a filled template clearing the marker scan and `click_text` included) (browser cases skip, with the reason on stderr, when no `chrome-headless-shell` is found); `test_skill_files.py` pins the skill's text, the harness layout and run command, `CHECKSUMS` and the tier and exit-code tables | `python3 -m unittest discover -s tests/verify_app -t tests/verify_app` |
| `tests/exam_prep/` | Unit tests for `exam-prep`'s scripts (the notes build, page and print checks, the mock key and leak checks, coverage and extract checks, `ed-pull` on a fake Ed API) on synthetic fixtures, plus checks on the skill's own files (`test_skill_files.py`: no em dashes, cited ids defined, and no string from the private denylist `~/scratch/exam-prep/denylist.txt` when that file exists); no model calls, no network; the headless-browser cases run only with `EXAM_PREP_PLAYWRIGHT` set | `python3 -m unittest discover -s tests/exam_prep -t tests/exam_prep` |
| `tests/pass/` | Unit tests for `pass-respawn` on fakes for tmux, the session file and the transcript (`test_pass_respawn.py`), plus its guards and checks on the pass docs (`test_pass_guards.py`); nothing reaches the live tmux server | `python3 -m unittest discover -s tests/pass -t tests/pass` |
| `skills/autopass/tests/` | The `/autopass` mod's tests: registration, the args reaching the script, the reply as a notice mid-turn (from Enter) and as output when idle, a prompt that starts no turn (dropped, failed or a built-in), a subagent's or an interrupted turn's end, unreadable state, and a failing script (the test stands for the engine; nothing runs on the host) | `claude plugin test skills/autopass` |
| `tests/tray/` | The Tray's store, its two commands and its delivery rules in random orders, with deliberate breakages the checker must catch; its command hooks (`test_hooks.py`) and which lanes have stopped on a dialog (`test_dialogs.py`); what the pane draws and what its keys and clicks do (`test_view.py`), and the pane in a tmux server of the test's own (`test_pane.py`, skipped in the sandbox); `live.py` runs the plugin in real Claude Code sessions with scripted replies (no usage; needs tmux and the sandbox off, so `test_live.py` skips in the sandbox) | `python3 -m unittest discover -s tests/tray -t tests/tray`; `python3 tests/tray/live.py` |
| `skills/tray/tests/` | The Tray plugin alone, on a stand-in for `tray-store`: no tool, text or process while the switch is off, the tool, delivery and its marks, a store that hangs, and the bell (nothing runs on the host; `tests/tray/test_hooks.py` covers the check of each reply) | `claude plugin test skills/tray` |
| `docs/lanes.md` | Lanes: the incident, the five invariants, the communication model, the layout and the spike results | reference |
| `docs/tray.md` | The Tray: its parts, items, the pane and its keys, the delivery rule, the switch, and what runs outside the sandbox | reference |
| `docs/blind-overwrite-brief.md` | Why the overwrite guard and `memory-git.sh` exist: two incidents (a blind overwrite of a memory file, a job's state inferred instead of read), the experiments and the design calls | reference |
| `docs/chrome-devtools-wsl.md` | WSL2-only: how to make `chrome-devtools-mcp` work (Strategy A headless Linux Chrome, plus B to attach to your Windows Chrome), and `chrome-bg` with the display hook for headed probes | reference |
| `docs/thermal-log.md` | WSL2-only: the always-on temperature, power and load log for diagnosing hard resets, its install and why it is built that way | reference |
| `chrome-debug.ps1` | Windows launcher for Strategy B (Chrome with a remote-debugging port) | run on Windows when needed |
| `chrome-bg.ps1` | The Windows half of `bin/chrome-bg`: one supervisor per run that launches Chrome through WMI, turns Windows power throttling off for its processes, keeps its windows at the bottom of the z-order, logs their events, and kills the run's Chrome when its owner goes away; see docs/chrome-devtools-wsl.md "Background Windows Chrome for probes" | not installed: `bin/chrome-bg` runs it from beside its own real path |
| `thermal-log-win/` | The Windows half of the thermal log: `sampler.ps1` (run as SYSTEM by a scheduled task), `install.ps1` (the one elevated step) and `lhm-pins.txt` (the LibreHardwareMonitor DLL hashes) | not linked: `setup-thermal-log.sh` stages it and `install.ps1` copies it to `C:\Program Files\dotclaude-thermal-log` |
| `tmux/` | The tmux side of the indicator: `claude.conf` (titles, status bar, the ◐ busy, ✳ waiting and ? unknown glyphs), the optional `base.conf` (mouse, splits, the Ctrl-b Enter menu), `cheatsheet.txt`, `tmux-claude-status`, the backstop the status bar runs (it also maps background sessions to their tab and has `claude-saved track` record attach tabs for `claude-restore`), `claude-restore`, which reopens `main`'s Claude tabs after the tmux server dies, `claude-saved`, which stars and shelves a tab's chat (the tab's right-click menu, Ctrl-b S, or Ctrl-b Enter), `pass-last`, which shows what Claude said before a `/pass` (Ctrl-b Up, or either menu), `paste-inbox`, which pastes a screenshot or file sent from another device (Alt+V; see Hooks, "Paste a screenshot or file from another device"), `tmux-tab-bar`, which lays out the status bar in up to 5 rows grouped by project and moves tabs you arrange by hand, and `claude-mute`, which mutes the ring and the toasts for every Claude session on the machine (Ctrl-b Enter, Mute…; a mark on the bar; see Hooks, "The device-wide mute"). `claude.conf` also turns Ctrl+Z off in Claude panes (see Hooks, "Ctrl+Z is off in Claude panes") | sourced and linked by `setup-tmux.sh` |
| `setup-tmux.sh` | Opt-in tmux installer: links `tmux-claude-status`, `claude-restore`, `claude-saved`, `pass-last`, `paste-inbox` (WSL only), `tmux-tab-bar` and `claude-mute` into `~/.local/bin` and keeps a marked `source-file` block in `~/.tmux.conf` (`--base` adds `base.conf` and the cheatsheet, `--no-base` drops them, and a run with neither keeps what the block has); each link and the new `~/.tmux.conf` land with one rename, as `setup.sh`'s do (Quickstart), so an installed path doesn't go missing mid-run (a symlinked `~/.tmux.conf` is written through to its target) | run once per machine that uses tmux; not called by `setup.sh` |
| `laptop/` | The Windows laptop side of Alt+V: `remote-paste.ahk` (AutoHotkey v2) turns Ctrl+V of a screenshot, or of one copied file, in a tab showing the PC's tmux into an upload plus Alt+V, `remote-paste.ps1` uploads, `install-remote-paste.ps1` installs both (see Hooks, "Paste a screenshot or file from another device") | run once on the laptop; nothing on the PC installs it |
| `mac/` | The Mac side of Alt+V, for iTerm2: `install-pc-paste` checks the link to the PC, then installs `pc-paste-key`, which Ctrl+V runs, with `clipboard.js`, which reads the clipboard for it, and adds the PC's iTerm2 profile, which `profile.js` builds (see Hooks, "Paste a screenshot or file from another device") | run once on the Mac; nothing on the PC installs it |
| `setup-chrome-wsl.sh` | Opt-in WSL2 installer: installs Chrome for Testing, points the plugin's server at it through `~/.config/cd4a/config.json`, and removes the old user-scoped `chrome-devtools` override | run once on WSL2; not called by `setup.sh` |
| `setup-thermal-log.sh` | Opt-in WSL2 installer for the thermal log: stages the Windows half, asks for one UAC approval, verifies the install, then starts the WSL half's systemd user unit | run once on WSL2 with `--lhm-zip`; not called by `setup.sh` |
| `setup.sh` | The installer | run once per machine |
| `sync.sh` | Regenerates the derived plugin lists from live `~/.claude/` | run after plugin changes |

### The hackathon skills on another machine

The hackathon mode's skills (`hackathon`, `interview`, `demo-first-scope`, `demo-video`, `pitch`, `public-ready`) and `frontend-motion` are plain folders with no installer. To use them on another machine, copy all seven into the same skills folder, either `~/.claude/skills/` (every project) or a project's `.claude/skills/` (that project only), and start a new session. They sit side by side because `public-ready` runs `hackathon`'s scanner by a relative path. In a project, add `.claude/` to the file `git rev-parse --git-path info/exclude` prints, so a commit doesn't publish them. All but `frontend-motion` and `demo-video` load only when typed, as `/hackathon` and so on; `demo-video` also loads on a plain request for a demo video.

- `secret-scan` in `hackathon` needs git and python3 with its standard library.
- `demo-video` needs Node, ffmpeg 5.1 or later with libx264 (ffprobe comes with it), a pinned Playwright installed inside the project's `demo/` folder, and its Chromium build. Its `SKILL.md` gives the install commands. Captions need ffmpeg built with libass (on a Mac, Homebrew's `ffmpeg-full`, not its plain `ffmpeg`) and fonts that fontconfig can find on the machine. A voiceover takes a recording from any app (measured on ffmpeg 6.1 only). The easiest is an editor that records over the playing take, such as Clipchamp on Windows, whose export keeps its timing; recording under WSLg uses `RDPSource`, from the user's own prompt, since a command sandbox can't reach the microphone. Editing the take in invideo needs an invideo account, its claude.ai connector, and the allow rules its `SKILL.md` lists, added on each machine before any install freeze; outside auto mode, its upload and download hosts also go on the project's allowed list. macOS is untested.
- Steps that name a dotclaude piece (the practices gate, lanes, a review skill) fall back to a plain step, or are skipped, when it isn't there.
- `interview` and `frontend-motion` carry the licences of the work they adapt.

## Plugins

`setup.sh` installs seven plugins. Six are from
[anthropics/claude-plugins-official](https://github.com/anthropics/claude-plugins-official):
`code-review`, `commit-commands`, `claude-md-management`, `hookify`, `context7`,
`chrome-devtools-mcp`. The seventh, `codex`, comes from the separate `openai-codex` marketplace
([openai/codex-plugin-cc](https://github.com/openai/codex-plugin-cc)). See `docs/PLUGINS.md` for
what each does.

`superpowers` is listed but off, on trial since December 2026 (`docs/PLUGINS.md` says why, and how to
turn it back on).

`chrome-devtools-mcp` works out of the box on Linux and macOS. On WSL2 it cannot launch Chrome;
run `./setup-chrome-wsl.sh` once to fix it (see `docs/chrome-devtools-wsl.md`). Non-WSL users
need nothing extra.

## Hooks

`settings.json` wires these lifecycle hooks:

- **PreToolUse(`Agent|Task`): `agent-spawn-guard.sh`** (in this repo). Denies a `writer` spawn that
  doesn't pass `isolation` on the Agent call. With agent teams on, a named spawn would otherwise start
  as a teammate in the main checkout, and the writer's frontmatter isolation would be ignored. It also
  denies a named spawn whose name lacks the `team-` prefix (`policy.toml` `[spawn]`), since any
  named spawn silently becomes a teammate.
  **Fails closed**: if the guard script or python3 is missing, it exits 2 and blocks every Agent
  spawn. That is deliberate, but it means `skills/delegation` must be linked before this hook is
  wired (see `docs/delegation.md`, install order). Needs python3 3.11 or newer on PATH (`tomllib`),
  and an unreadable `skills/delegation/policy.toml` denies every spawn too.
- **SubagentStart / SubagentStop: `delegation-ledger.sh`** (in this repo). Appends a pointer row
  (ids, type, paths, whether the final report validated) per delegated agent to
  `${XDG_STATE_HOME:-~/.local/state}/dotclaude/delegations.jsonl`, and keeps a per-agent liveness
  index beside it (`agents/<id>.json`). `delegation-ledger open` lists unfinished delegations
  with the tool each one is in and since when (thresholds in `skills/delegation/liveness.toml`),
  and `delegation-ledger watch` prints one line per live delegation (`--summary` gives a token
  like `2▶ 1⚠` for the tmux bar). The hook never blocks: it always exits 0.
- **PostToolUse(`*`): `delegation-ledger.sh`** (in this repo), for delegated agents only (the
  same `agent_id` prefilter as the policy hook). Once an agent's activation passes its role's
  `nudge_min` (`skills/delegation/policy.toml` `[deadline]`), its next successful call gets one
  reminder to report, as `additionalContext`. Fails open, so a broken install only loses the
  nudge; `subagent-policy` enforces the stop.
- **SessionStart (every source): `delegation-due.sh`** (in this repo). Does nothing on `clear` and
  `compact`. Otherwise runs `delegation-ledger due --hook`: on the first session of a new Claude
  Code version it starts the quick canary in the background (the command inventory against the
  installed `claude`, sandbox posture, strings in the binary, and a check that the installed
  watch-guard shim runs clean; no model calls), and once a day it starts
  `audit`. It prints one line (a `systemMessage`, for you, not the model) only when a check failed
  or can't run, the daily audit warned, the full `delegation-ledger canary` is due (weekly, when
  the version moved), the monthly `delegation-ledger audit --monthly` is due, a dated item in
  `skills/delegation/due.toml` is due, a session started with a source that
  `SESSION_START_SOURCES` lacks (named until it is listed), an unresolved watch's waiter's exit reaches nobody (named
  at every start until it is re-armed or dropped), or a watch ended while no Claude process
  listened (named once). Fails open: always exits 0.
- **PreToolUse(`*`): `subagent-policy.sh`** (in this repo). Runs only for tool calls made inside a
  subagent or teammate (the settings command exits before Python when the input has no
  `agent_id`, so the main thread is never policed). The rules live in
  `skills/delegation/policy.toml`, and `docs/delegation.md` lists them. They include a per-role
  deadline: past `stop_min`, every tool but the handback, SendMessage and ToolSearch is denied.
  **Fails closed** for the tools it polices: a missing link, a crash or a hang blocks the delegated
  call. Needs python3 3.12 or newer.
- **Stop: `watch-guard.sh`** (in this repo), for the main thread. A background Bash command stops
  at its timeout (2 hours at most), and its wake-up note says not to restart it. The guard blocks
  a stop once when a watch from `delegation-ledger wait` (or `codex-delegate`) has lapsed with no
  waiter, or a background command was killed at its time limit, and gives the exact re-arm
  command. After a lapse, the next stop goes through with one warning; a kill or an ended job
  is said once. A plain kill (not a waiter or `codex-delegate`) names no watch: it says how to
  wait with `delegation-ledger wait`. The stop that acknowledges a lapse also starts a detached
  waiter of the guard's own, which watches the whole condition for up to a day; a later stop
  says its end, or its failure. After a `/clear` or a `claude --continue`, the new session's
  first stop adopts the old session's watches: a lapse blocks once more there, and after a
  crash a waiter that still runs blocks once, since its exit reaches nobody. `codex-delegate`
  runs Codex under a detached supervisor, so a killed wrapper leaves Codex running for the
  re-arm, and `codex-delegate cancel` stops a run on purpose. Python's errors go to
  `delegation-ledger.err`, and the quick canary runs the installed shim. `permissions.allow`
  holds `Bash(delegation-ledger wait *)`, so a re-arm never stops at a prompt. Fails open
  (`docs/delegation.md`, "Long waits"). Needs python3 3.11 or newer (it imports `tomllib`
  through `delegation_checks`); with an older one the guard is off, and the error shows in
  `delegation-ledger.err` and the quick canary.
- **Stop: `stop-check.sh`** (in this repo), lane sessions only. A lane turn that ends with
  nothing to wait on (no Waiting on you list or `Waiting on <who>: <what>` line, no waited-on
  background task, no message to the lead or a lane, no pass, not plan mode) is blocked once,
  with its ways out: continue the record's Next, pass, put the decision in Asks for Hayden, or
  send the lead `park me`. A turn Hayden's own typed prompt started passes unless he approved a
  plan in it. `docs/lanes.md` ("Idle lanes") has the why and the replay numbers. Fails open.
- **PreToolUse(`SubagentHandback`) and SubagentStop: `report-check.sh`** (in this repo). It sends a
  report from `Explore`, `researcher`, `reviewer` or `writer` back when it doesn't match
  `report.schema.json`, at most twice. **Fails open**: a broken checker never swallows a report.
- **UserPromptSubmit: `handoff-reminder.sh`** (in this repo). When a prompt is a genuine session
  wrap-up or context-reset command (`hand off`, `wrap up`, `stop here`, `clear context`, `/clear`),
  it injects a one-line reminder
  to invoke the `handoff` skill rather than improvising its steps (which kept dropping the
  curate-memory step). "handoff" fires the way it's typed in practice, as one action in a list
  ("emailed. handoff", "commit, handoff and push", "deploy handoff and push"), but not in a
  question about it, praise, a delegation ("hand off X to Y"), a deferral ("do a handoff at the
  time"), "ready to clear context?" or `/handoff` itself. "pass" as the bare last item of a terse
  list ("commit, handoff and pass", "handoff and compact") gets its own reminder, naming the `pass`
  skill and its mode (Pass, below). Generic phrases
  ("wrap up", "stop here", "clear the context") count only as a whole clause, so "don't wrap up
  yet", "clear the session cache" and "stop here, then explain why" stay silent. It also stays
  silent when "handoff" is just a topic (discussing the skill or this hook), on injected content
  (task notifications, subagent and cross-session messages), and on a subagent's or teammate's
  own prompt. Advisory only: it adds context, it cannot run the skill; silent no-op
  otherwise; always exits 0 so it can never block a prompt. The shim runs
  `hooks/handoff_reminder.py` with python3 and stays silent if that fails. After changing it, replay your own typed prompts through it with
  `python3 tests/setup/replay_history.py` (local only: the history holds private names).
- **UserPromptSubmit: `session-title.sh`** (in this repo). Sets the session title (the terminal tab
  title) to `<repo> · <label>` so tabs are tellable apart. It emits the supported
  `hookSpecificOutput.sessionTitle`, not raw OSC escapes, so the title has display precedence over
  Claude's own AI title and the tab's running/idle status icons stay intact. The repo name comes from
  walking up for `.git` (no git subprocess) from `CLAUDE_PROJECT_DIR`, the directory the session
  launched in: a Bash `cd` moves the payload `cwd` but not that, so a lead that steps into an agent
  worktree keeps its own name, and a lane (launched in its worktree) shows the worktree's name. In a
  lanes repo a lane shows `<project>/<lane id>` instead, and the session the lead record names shows
  `<project>/lead/<device>` (`<project>/lead` with no coordination repo): the key other devices
  message it by, since its Remote Control name is this title, and the device keeps two devices'
  leads apart (docs/lanes.md, "Lanes on several devices"). `<project>` comes from the base remote's URL,
  the hook's one git call; any failure there keeps the dir name. There are no
  brackets, since ListAgents prints a session as `<name> [<ref>]` and a leading `[repo]` read like a
  ref. The label is chosen by a cascade: the Stop-hook Haiku
  label (`session-summaries/<id>.title.txt`), else the first line of the current prompt, else the
  bare `<repo>`. (It used to read Claude Code's own
  `ai-title`, but CC 2.1.237 stops generating that once a custom title is set, so the hook was
  suppressing the very record it read; it now owns the label instead.) A subagent's or teammate's
  prompt, or injected content (a task notification, another agent's message), leaves the title as
  it is. Fail-open (exit 0, no output on any error). Needs python3 on PATH.
- **Stop: `session-summary.sh`** (in this repo). On each substantive turn it asks Haiku for a
  short (`<=32`-char) label naming what the session works on, cached to
  `session-summaries/<id>.title.txt`, which `session-title.sh` uses for the terminal tab title. The
  label is the reply's last `LABEL:` line; a reply without one is dropped, and so is one that
  reads as the model obeying the transcript (a label opening in the first person, or a refusal,
  "as an AI" or a request to paste or share something anywhere in the reply). Generation
  is a direct Haiku Messages-API call authenticated with the Claude subscription OAuth token read
  from `~/.claude/.credentials.json` (stdlib urllib, no API key, no jq), so it burns a little
  subscription quota per turn but skips the system-prompt overhead of a headless `claude -p`.
  Detached so Stop never blocks the turn; fails open (exit 0) on a missing/expired token or a failed
  call, leaving the prior label in place. A cadence gate skips regeneration when the transcript grew
  < 2KB, and the prior label is fed back in. Task notifications, agent messages and skill bodies are
  left out of the dialogue it sends, so they aren't labeled as the user's request. (Until 2026-10 it
  also wrote a 1-2 sentence summary for status lines 2-3; those rows are retired.) Needs python3 on
  PATH.
- **Stop / Notification sounds**: play a sound and (on permission prompts) a toast. Both
  sounds ring only for a session a person sees: a tab, a plain terminal, or a background session
  mapped to its tab (see the tmux indicator). Subagents, unmapped background sessions and
  `claude -p` runs (the delegation canary is one) stay quiet, and so does a Stop while an agent or
  shell it started is still running (`ring.log` marks it `quiet busy=1`). A ring waits a second
  and is dropped if a queued input (a task notice that landed mid-turn, a prompt typed mid-turn)
  starts the next turn at once (`quiet resumed=1`); a permission prompt still pops the
  toast, so a stuck background session shows up. `hooks/session-pane.sh`'s header
  has the rules and the hook env they read. Each decision is a line in
  `$XDG_STATE_HOME/dotclaude/ring.log`. The toast goes through `notify.sh`, which resolves the path
  for both WSL (`wslpath`) and native Windows git-bash (`cygpath`) and renders `notify-toast.ps1`;
  Windows' Do Not Disturb hides it. On macOS the toast goes to Notification Center through
  `osascript` (it shows under Script Editor, which needs notifications allowed once in System
  Settings) and the sound is Glass through `afplay`. Linux has neither: swap in your notifier
  (`notify-send`).
- **The device-wide mute**: one flag silences every Claude session on the machine. It has two
  switches. The sound switch drops the ring from `notify.sh` and `stop-ring.sh`; a toast still
  shows, without its chime (`notify-toast.ps1 -Silent`). The toast switch drops the toasts from
  `notify.sh` and from a refused `/pass`. Flip them from Ctrl-b Enter, **Mute…** (both, sound or
  toasts, for 1 hour or until unmuted; or unmute), or from a shell:
  `claude-mute on [sound|toast|all] [--for 30m|2h | --until-off]` mutes (all for 1 hour by
  default, 24 hours at most), `claude-mute off [sound|toast|all]` unmutes, and `claude-mute`
  alone shows the status. A timed mute runs out by itself. A `!` line typed at a Claude prompt
  may run inside Claude's sandbox, which can't write the flag, so use the menu or a shell outside
  Claude. While anything is muted, row 0's right end shows 🔇 for sound and 🔕 for toasts, each
  with the time left (`🔇42m 🔕2h`; no time when muted until unmuted). A `?` (`🔇?` on its own)
  means the flag can't be read in full: what can't be read mutes nothing, and `claude-mute off`
  clears it. The phone layout shows no mark. The flag is `$XDG_STATE_HOME/dotclaude/mute.json`
  (`hooks/mute_state.py` has its shape). In `ring.log`, a ring the mute silenced reads
  `quiet muted=1`, a toast it skipped `toast=muted` and one shown without its chime
  `toast=silent`; a flag that can't be read adds `mute=<why>` (`unreadable`, `malformed` or
  `error`).
- **tmux indicator**: the session's window shows busy (◐) while Claude works, waiting (a green
  ✳) when it wants you, unknown (a grey `?`) when the check of its last reply
  failed, and nothing once it is done. `tmux-state.sh` marks it busy on a prompt or tool
  call, and waiting while a permission dialog or a question is open (not on `idle_prompt`). A
  subagent's permission dialog keeps it waiting until that dialog is answered, and two dialogs
  open at once keep it waiting until both are. A dialog no hook names an owner for (an MCP
  server's form) keeps it waiting only until the next activity, anyone's. At a Stop, `stop-ring.sh` marks it busy while an agent or shell
  the session started still runs (the rule that keeps the ring quiet), else idle, then asks
  whether the reply wants you. `wants_input.py` reads the reply's wait lines first: a Waiting on
  you list is a yes, and a reply that ends on top-level `Waiting on the lead: <what>` lines (or
  a lane's), each what one sentence, with no `?` or word naming you in them and no `?` in the
  prose before them, is a no, with no model call. Anything
  else goes to Haiku: a question, an approval, a step only you can do. Its prompt names you
  (`USER_NAME` in `wants_input.py`) and says the lead and lanes are other AI sessions, so a
  wait on their GO is a no; after changing it, replay `ring.log`'s Haiku verdicts with
  `python3 -I tests/setup/replay_ring.py` (outside the sandbox: it reads the OAuth token;
  local only: the transcripts hold private text). A yes paints it waiting, usually within a second or two. A failed check (no token, an API
  error, the 12 s timeout, a crash) paints it unknown instead: a broken check shows as itself,
  not as silence and not as an ask (on the Mac, whose login is in the Keychain, half the checks
  failed with `no-token` on 2026-12-07). An open dialog still shows waiting over it, a Stop busy
  with an agent or shell stays busy, and the session's next event ends unknown as it ends idle. The paint lands only if
  the main session did nothing newer since that Stop, and each verdict is a
  `stop input=<yes|no|error> reason=<path> ... painted=<1|0|->` line in `ring.log` (the reason
  is `wait-you`, `wait-other`, `haiku`, `empty` or an error's word; `-` when it painted
  nothing: a no, or a queued prompt that started the next turn, `resumed=1`, which shows busy).
  Each check that reaches Haiku is one small call on your subscription quota. A reply that leaves you a step for later ("run X when
  you're ready") often reads as a report and stays blank, and one that only announces an ask
  for later ("I'll ask when the probes come up") can still paint it waiting. A new, resumed or cleared session
  starts blank, and `claude -p` runs never set it. A
  background session has no pane of its own, so `tmux/tmux-claude-status` maps it by directory to
  the one client pane in its cwd (two background sessions in one directory map nothing, and a new
  mapping also needs a single client pane there) and writes
  `$XDG_STATE_HOME/dotclaude/tabs`, which `session-pane.sh` reads. State is per window, so two
  sessions split into one window share a glyph.
  Run `./setup-tmux.sh` once for the tmux side. A machine whose `settings.machine.json` still wires
  `tmux-state.sh` should drop those entries before `./setup.sh`, or they fire twice (an old
  Stop entry does nothing now: `idle` acts only on SessionStart).
- **The tab bar groups tabs by project**: the status bar has up to 5 rows. A repo with lanes gets
  its own row, headed by its name (`dotclaude▸`): the main checkout's tabs (`lead` plus its title),
  then each lane (its id, cut to 12 cells, plus its title), then its other worktrees. A second tab
  in the main checkout, a stray session or a shell, reads `lead²` (a third `lead³`), and `lead`
  stays on the tab holding the recorded lead's pane (else on the first: no record of a pane on this
  tmux server, or a pane that closed or sits elsewhere); a new
  lead renames tabs and moves none. Every other
  window goes on the shared row(s) at the bottom, as `repo: title`. A window counts as whatever
  its active pane's directory is in. Window numbers never change; only the order on the bar does.
  Every row starts with the same gutter (the delegation token's width, then the widest repo
  header), so the first tab of every row starts in the same column; row 0 shows the token there,
  a repo's rows show its header, and the shared rows leave it blank.
  Each tab has a fixed width (the numbers live in `tmux/tmux-tab-bar`), left-justified, with a dim
  `│` between two tabs; a row with too many tabs for that splits its width evenly, and a row
  spills over only when a tab would get too narrow (the tabs then spread evenly over the rows
  they need). Row 0's right end shows the mute's mark while anything is muted (Hooks, "The
  device-wide mute"), then the host and the clock. Widths depend only on how many
  tabs there are and the terminal's width, so a title or glyph change never moves a tab or
  resizes the panes. A tab drops the prefix of Claude's title (its ✳ or spinner glyph, then
  `repo · ` or the older `[repo] ` a tab keeps until its next prompt), since the row already
  names the project. Past 5 rows the smallest
  groups share the bottom rows behind a `┃repo▸` divider; still past 5, the bar ends in `+N`, which
  opens the window list. The window you are on is always shown. On a narrow terminal (the phone over
  ssh) the bar moves to the bottom with shorter tabs and drops the host and the clock. Tap a
  tab to switch to it; tap the tab you are on for its menu (Star, Shelve, Shelf…, Replies before
  pass, Move…, Name row…, Rename and Windows…). Right-click opens tmux's window menu, with
  **Move ◀** and **Move ▶** in place of its swaps, plus the same Claude items. Shift+Left and Shift+Right
  step through the tabs in the order the bar draws them, not by window number (wrapping from the
  last tab to the first), and Shift+Up and Shift+Down go to the tab above or below; for a window
  hidden in `+N`, left and right step by number and up and down do nothing (the same without
  `tmux-tab-bar` installed). Those four keys never reach the program in a pane.
  Tabs can also be arranged by hand. Drag a tab onto another tab to put it before or after
  that tab (by which half you let go on, unless only the other side keeps it on that line when
  the row redraws), or onto a row's left edge or empty end to make it that
  row's first or last tab; a drag that ends over a pane does nothing (no copy mode). Ctrl-b then
  Shift+arrows carry the tab you are on: left and right within its row, up and down onto the row
  above or below (Shift+arrows go, Ctrl-b Shift+arrows carry, and each Shift+arrow within the
  repeat time carries again). The tap menu's **Move…** opens a menu of the same moves (◀ ▶ ▲ ▼),
  plus **New row**, a custom row of its own below the tab's row (from a shared tab, just above
  the shared rows; nothing for a tab already alone in its row), and **Auto place**, back where
  the bar puts it; it reopens after each step, so the phone can take several without retapping.
  **Name row…** (in the tap menu and the Move menu; dim outside a custom row) names a custom row
  (its header shows `name▸`, or a bare `▸` unnamed, in one colour of its own; an empty name
  clears it). Every row header ends in the same column, its name right-aligned to the `▸`.
  Ctrl-b Enter has **Move…** and **Reset bar**, which puts every tab of the session
  back where the bar places it. A row you moved a tab into keeps the order you gave it; a new
  tab joins its end. A tab placed while its repo had no lanes (a move in the shared row places
  every tab there) returns to its repo's row once the repo has a lane; one placed while the repo
  had lanes stays put. A placement made before this rule can't say how it was made, so it may
  never reset: if one keeps a tab out of its repo's row, **Auto place** clears it. A lane tab
  outside its project's row shows as `repo·lane`. The arrangement is kept in each window's
  `@tab_place` option, so it survives `/clear` and `/pass`, and in the restore record
  (`place`), so `claude-restore` brings it back after tmux dies. A tab reopened from the Shelf
  lands at the end of its project's row.
  `tmux/tmux-tab-bar` runs from tmux hooks; from the keys, a drag's release, both tab menus and
  Ctrl-b Enter; from `claude-restore`, once after it reopens tabs; and from `tmux-claude-status`,
  which catches a directory change, a lane opening or
  closing, or a swapped window within a few seconds. It never puts a title, a directory name or a lane record into a
  tmux format (a `#[...]` in a title draws as text), never prints into a pane, and if it fails
  the bar stays as it was.
- **Tabs come back after tmux dies**: a Windows restart, `wsl --shutdown`, `wsl --terminate` or
  `tmux kill-server` ends the tmux server and every Claude tab in `main`. `session-registry.sh`
  keeps one file per open tab in `$XDG_STATE_HOME/dotclaude/open-sessions/`: the session id, its
  directory, transcript, pane, window index, the tmux server it runs under (socket path,
  start time and pid), the window's tab bar placement (`place`), and the `--model` and `--effort`
  its claude launched with (`model`, `effort`). `/exit` and `/clear` delete the old id's file (a `/clear`d tab is recorded again
  under its new id). Killing the window, claude or the tmux server only marks it, since a
  shutdown that signals claude looks the same to a hook. When `main` is next created, tmux's
  `session-created` hook runs `claude-restore --auto main`. It takes the files from the same
  socket but an earlier server (other sockets, like a `tmux -L` test server, are left alone) and opens one window per tab, in the old order, running `claude --resume <id>` in its
  directory with the session's `--model` and `--effort`, or what a later `/model` or `/effort`
  picked (a bare resume takes the pinned model and the default effort; docs/lanes.md, "Model and
  effort"). It sets each window's tab bar placement before claude starts, then lays out the
  bar once, so the tabs come back where you put them. A marked tab comes back only if it ended within 120 s of its own server's
  last activity (the shutdown itself); one closed earlier stays closed. It skips a session
  already running, a deleted directory, and an older session in the same pane (one claude runs
  in a pane at a time, so only the newest can be a live tab). A directory name with a `#` is
  skipped (tmux would expand it), and so is one with a control character. A tab with no transcript yet (fresh from startup or `/clear`: a
  session writes none until its first input) reopens as `claude` in its directory, with its
  launch flags.
  `claude-restore --list` shows what it would do and why; `claude-restore` with no flag restores
  now. If tmux fails to open a window, the entry stays for the next run. Each decision is a line in `$XDG_STATE_HOME/dotclaude/restore.log`, and
  the last restore's files stay in `open-sessions/restored/`. Known limit: a window killed just
  before tmux dies with nothing else running is in that final 120 s, so it comes back. An
  extra tab is cheap; losing every tab is what this exists to prevent. A tab attached to a
  background session (`claude attach <job>`, or a `claude --resume` of a chat running in the
  background) gets no hook file, so `tmux-claude-status` has `claude-saved track` write one,
  marked `attach`. `tmux kill-server` leaves background sessions running, so such a tab comes back
  attached to its session; after a reboot it resumes the chat. Background sessions with no tab
  are not restored.
- **Star and Shelve keep a chat after its tab closes**: right-click a Claude tab (or tap the tab
  you are on) for **Star** (a
  bookmark: the tab shows ★, and the chat stays saved until unstarred, however the tab closes)
  or **Shelve** (save the chat and close the tab now; it won't come back on a tmux restore).
  **Shelf…** in the same menu, Ctrl-b S, or the Ctrl-b Enter menu (which has all three, no Shift) lists the saved chats newest first and reopens one
  as `claude --resume <id>` in its directory, with its `--model` and `--effort` as a restore
  carries them, or goes to its pane if it is still running.
  Reopening takes a chat off the shelf; a starred one stays starred. On `/clear` in a starred tab
  the star follows the tab to the new session. Star and Shelve work only where Claude is running
  and refuse a chat with no messages yet; Shelve asks first while Claude is busy. The ★ belongs
  to the pane (a split tab shows its active pane's), `tmux-claude-status` clears it where claude
  no longer runs and restores it after Ctrl-Z and `fg`. A shelf too tall or narrow for the
  terminal ends in "+N more" and shortens titles. `tmux/claude-saved` keeps one file per chat in
  `$XDG_STATE_HOME/dotclaude/saved/` and finds a tab's chat from Claude's own
  `~/.claude/sessions/` files, falling back to the registry; `claude-saved list` prints the list.
  A tab attached to a background session (`claude attach <job>`) works the same: `claude-saved`
  reads the attach client's arguments from `/proc` and finds the session that job names. A tab
  opened from agent view, or by `claude attach <part of a name>`, names no session it can trust,
  so it isn't recognized. Shelving an attach tab also stops that session
  (`claude stop`), since closing the tab alone would leave it running unseen; reopening a chat
  that still runs in the background attaches to it. A `/clear` in such a tab doesn't move its
  star: the session's hooks can't see the tab.
- **Paste a screenshot or file from another device**: under WSL, Claude Code's Ctrl+V reads the PC's
  own Windows clipboard. So a screenshot copied on a laptop that SSHes into the PC's tmux never
  arrives (for an image, Windows Terminal sends an empty paste, and Claude Code answers that the
  same way). What Claude Code does attach is an image path that arrives as a bracketed paste, so
  **Alt+V** (`tmux/paste-inbox`, linked by `setup-tmux.sh` on WSL only) pastes the path of the newest image or
  file that reached the PC in the last 10 minutes: from its inbox (`~/.cache/claude-paste`), or an
  image from Windows Downloads, where Taildrop saves (an upload from the last 30 seconds wins;
  otherwise the newest does, so a browser download on the PC can beat an older upload). Any other
  file's path lands as text, and Claude reads it with Read when you ask about it: `settings.json`
  allows that Read for the inbox, which would otherwise ask first. Once installed, Alt+V no longer
  reaches a pane's own program (less, nano, an editor). With nothing installed on the other device,
  Taildrop the screenshot to the PC (Explorer's Send with Tailscale, or a phone's share sheet), then
  press Alt+V; Alt+V takes no other file from Downloads, where browser downloads land too. On a
  Windows laptop, `laptop/` makes it one key: Ctrl+V of a screenshot, or of one file copied in
  Explorer, uploads it and presses Alt+V for you. Without it, Windows Terminal pastes a copied file
  as the laptop's own path (`C:\Users\...`), which on the PC names no file, or a different one where
  both machines share a Windows user name. It needs AutoHotkey v2, and the laptop's WSL `ssh`
  reaching an SSH port on the PC that runs a plain shell (a second Windows OpenSSH port, when port
  22 is forced into tmux), with a key that asks no passphrase and a known host entry. Clone this
  repo where the laptop's Windows can read it, then run
  `powershell -NoProfile -ExecutionPolicy Bypass -File
  laptop\install-remote-paste.ps1 -Target <user>@<pc host>` (`-Port` if not 2222). It installs into
  `%LOCALAPPDATA%\remote-paste` with a Startup shortcut, keeps the host name there and out of the
  repo, and ends with a test upload the PC checks but doesn't keep; `-Uninstall` removes it. Update
  the PC and the laptop together: a laptop ahead of the PC still sends screenshots and image files,
  but a file of another type, and the installer's test, say to update both. The hotkey acts only
  while the Windows Terminal title is a remote tmux view of the PC (`view-<pid> · ...` by default;
  `-TitlePattern` for other session names, and leave the profile's `suppressApplicationTitle` off)
  and the clipboard holds an image or one copied file or folder but no text, so a text Ctrl+V or
  several copied files never reach it; a folder gets Windows Terminal's own paste. `paste-inbox
  receive` keeps a PNG, JPEG, GIF or WebP (judged by its first bytes), or with the file's name any
  file, up to 50 MB and only once all the bytes the laptop sent arrived. A file keeps its name's
  letters, digits and extension (`Q3 report.pdf` lands as `<time>-<device>-<random>-Q3-report.pdf`),
  and a non-image named like an image is refused. Each time it receives one, it deletes its own
  images older than a day (Claude Code reads an image when it is pasted) and other files older than
  7 days; Downloads is never pruned.
  On a **Mac with iTerm2** (3.5 or later), `mac/` does the same. Run `mac/install-pc-paste <ssh Host>
  --open '<command>'` from a clone of this repo on the Mac. The Host must log in to WSL's own sshd
  (no Windows shell between) with a key that asks no passphrase and a known host entry; `--open` is
  what you type to open the PC's tmux, over ssh or mosh (default: `ssh <ssh Host>`). The installer
  sends a test file that the PC checks but doesn't keep, and installs nothing if that fails. Then it
  adds an iTerm2 profile, `PC` (`--name` for another name), that types that command and gives Ctrl+V
  the upload. Open the PC's tab from the menu bar (Profiles > PC): other profiles keep their own Ctrl+V, and so
  does an ssh typed in one of their tabs. A copied file goes first, then text (a plain Ctrl+V, even
  when a picture was copied with it), then an image. Several files, a folder, a file over 50 MB or
  an unreachable PC gives a notification and types nothing. Notifications show under Script Editor,
  which macOS must allow once: the installer sends a test one. The first file from Desktop, Documents
  or Downloads can make macOS ask whether iTerm2 may read that folder. When the connection drops,
  the tab is a shell on the Mac whose Ctrl+V still uploads. The profile copies your default
  profile's keys, so rerun the installer after changing them, or to change the command. Everything else,
  fonts included, iTerm2 takes from the default profile when it loads this one, so after changing
  that (an icon font, say), restart iTerm2 or rerun the installer. The scripts
  and the Host live in `~/.local/share/pc-paste`, and `--uninstall` removes them and the profile.
- **Ctrl+Z is off in Claude panes** (`tmux/claude.conf`). Claude Code reads keys in raw mode, so
  Ctrl+Z reaches it as a key and it suspends itself: a stray press leaves a stopped session that
  still holds its lane, and a `claude --resume` in the same pane starts a second one beside it. In
  a pane running Claude, the key shows "Ctrl+Z is off in Claude panes" instead; in every other
  pane (a shell's job control, vim) it goes through as before. tmux names a Claude pane `claude`,
  or its version (`2.1.303`) where Claude runs from its versioned path, which on macOS is every
  pane: both count. A `claude attach` tab, where Claude's Ctrl+Z exits the client, loses the key
  too, and so does any program named like a bare version. To suspend Claude on purpose: `tmux
  send-keys -t <pane> C-z`.
- **PreToolUse(`Write|Bash`): `overwrite-guard.sh`** (in this repo). The Write tool's own "File has not
  been read yet" check last fired in Claude Code 2.1.285, and on 2.1.289 a Write of `PLACEHOLDER`
  replaced an unread 6 KB memory file (`docs/blind-overwrite-brief.md`). The guard denies a Write
  over an existing, non-empty file in two cases:
  - this session's transcript shows no successful Read, Write, Edit, MultiEdit or NotebookEdit of
    that path, no successful Bash command naming its path, no @-mention of it, and no loaded
    instructions file at that path (*read-proof*);
  - the Write would cut a file of 1 KB or more to under a fifth of its size, even after a Read
    (*shrink*).

  A Bash command counts when it names the file's path (absolute, `~/`, or relative to the cwd it ran
  in), so `cat README.md` in one repo proves nothing about another repo's README.md. A subagent is
  judged by its own transcript. Replayed over 292 real overwrites, the guard would have denied 17
  (16 read-proof, 1 shrink), the incident among them. Each deny costs one Read. A transcript it
  can't find skips read-proof (shrink still applies). A transcript line that doesn't parse, or nests
  too deep for json, is skipped and proves nothing. Fails closed: when the guard is missing, crashes
  or runs past 4 s, a Write over an existing, non-empty file is denied, and so is a Bash command
  with a `>` or `tee` outside the harmless forms, even one that writes a new file. Edit, a Write of
  a new file and every other call pass.
  Errors and denies are logged to `$XDG_STATE_HOME/dotclaude/overwrite-guard.log`.

  On Bash it denies once. On 2026-11-11 a session replaced a tracked file other modules import
  with `cat > <path> <<EOF`, which the Write rules never see. A Bash write that empties a file
  first (`>`, `>|`, `>!`, `&>`, `>& file` with any fd, or `tee` without `-a`) is denied when its
  target is an existing, non-empty file with no read-proof; sending the same command again
  passes, and so does any later write to that file in the session. `>>`, `/dev/null`, `>&2` and
  temp targets (`$TMPDIR`, `$(mktemp)`, `/tmp/claude-*`, which holds the scratchpad) pass, by
  where they lead. `$TMPDIR` is temp only in the sandbox, where the command doesn't set it and
  no `..` climbs out of it; with the sandbox off it is the hook's own, or plain `/tmp`. A
  target it can't work out (a variable whose value the command doesn't show, a glob matching
  an existing file) and a command it can't parse that shows a write are denied once per
  command; a name with an unknown part that matches no existing file passes. Replayed over
  this machine's 289,579 past Bash calls, it would have denied 415 (0.14%) in 201 of 6,155
  sessions, for 172 unread files, 261 unknown targets and 16 unparsed commands (one call can
  hold several). Commands are read with the excluded guard's
  zsh lexer: quotes, heredocs, subshells, substitutions, a literal `cd` and `bash -c '...'` are
  followed. Not seen: Python's `open(p, "w")`, `cp`, `mv`, `sed -i`, `dd`, and a script fed to a
  shell on stdin. A Bash call with no `>` left after appends, fd copies and `/dev/null` costs
  19 ms (the shim skips python); one the lexer reads costs about 150 ms, measured in a sandboxed
  shell.
- **PreToolUse(`AskUserQuestion`): `ask-check.sh`** (in this repo). Asks carried claims straight
  from an agent's report, named another live lane's file without the lane, and leaned on code
  names the user had never seen. A transcript search of 1,472 asks found these in plain sessions
  as often as in lanes, about twice as often in plan mode. A checklist sent at the moment of the
  ask fixed them; a memory line didn't. A later audit of past design decisions (lane
  design-audit) found a fourth miss: forks that offered a sandbox or permission option without
  saying who could write what runs there. So the hook denies a risky ask once with this checklist
  as the reason (the list is also in `skills/lanes/SKILL.md`, "Who asks Hayden what"):
  1. check each claim against the code yourself, and measure a predicted effect or call it
  unmeasured; 2. name every other live lane whose file the ask mentions; 3. restate the scope
  against the brief; 4. say so when the user skipped a question; 5. explain each code name in
  plain words; 6. when an option runs anything outside the sandbox or skips a prompt, name what
  runs there, who can write it, and by which route. A bare `git push`, `git fetch` or `gh` call
  is not such an option: leave the sandbox out of that ask. One run with the sandbox off, from a
  script, or that changes the route still is. An ask is risky when:
  - a subagent report came in since the user's last answer (a typed prompt, an answered ask or
    an approved plan) and at most one Read, Grep, Glob or Bash call followed it;
  - its questions hold 4 or more backticked names;
  - it names a file another live lane of the repo is changing (its branch's diff from the base,
    or its brief's Expected files line) without naming that lane;
  - its questions or options name the sandbox (sandbox-off, unsandboxed), an excluded command,
    an allow, deny, ask or permission rule, a sandbox or permission setting or mode
    (`dangerouslyDisableSandbox`, `allowWrite`, `bypassPermissions` and the like), the
    classifier or auto mode, and don't say who can write what runs there ("who can write it",
    "any lane could edit it", "only the owner can change it"). Only that statement counts, never
    a threat keyword: in this repo each keyword also names the option itself ("the sandbox
    escape") or turns up in a dismissal ("no real threat"), and a match would turn the rule off,
    while a false deny costs one resend. Replayed over 2,516 past asks, the rule held back
    10.0% of them; 6 of the 258 that used this wording (2.3%) had said who could write. Hook and
    install are left out of the list on purpose: with them it held back 19.6%, mostly routine
    asks.

  A deny is the only hook output the model sees before the dialog. It resends in the same turn
  (probed on 2.1.304), and the resend passes: a deny of this hook's already in the window lets
  any ask through. Each ask runs one `git rev-parse` to find its repo; the lane rule runs more
  git only when that repo has another live lane, inside a time budget (`LANE_BUDGET` in
  `hooks/ask_check.py`), and never `git status` in another lane's worktree (about 60 to 70 ms
  per ask on the PC). Replayed over 1,485 past asks, the report and backtick rules would have
  denied 11.2% (17.6% in plan mode). Subagent calls are skipped. Fails open: with no
  transcript, or on any error, the ask goes through. Denies go to
  `$XDG_STATE_HOME/dotclaude/ask-check.log`.
- **PreToolUse(`ExitPlanMode`): `plan-check.sh`** (in this repo). The research gate: every plan
  presented for approval carries a `## Research` section whose first line is the path to a saved
  research file (words may follow it: `<path> (the record)`) or `none needed: <why>`. In plan
  mode the plan file's own path counts. A plan with no section, an empty why, or a path that
  isn't a non-empty file is refused every time, since one line fixes it. A `none needed` plan
  whose text outside the section names a scope trigger (a decision record, a new dependency,
  service, endpoint or table, sign-in, permissions, the data model) is refused once; resending
  it unchanged confirms the skip. The trigger list favours recall: a false hit costs one resend.
  A deny reaches the model before the plan dialog, and the model edits the plan and resends in
  the same turn (probed on 2.1.334); the plan text comes from the call's `tool_input.plan`. The
  bar a research file meets is in `skills/research-discipline/references/bar.md`. Turned off
  only by `bin/practices-gate` (rule `RESEARCH`); errors go to the practices errors.log, which
  the next session start reports. A check that can't run, or runs past 4 s, lets the plan
  through and tells the user so.
- **PreToolUse, PermissionRequest and PostToolUse (`ExitPlanMode`), and PreToolUse
  (`Bash|Monitor|Agent|mcp__.*|Artifact|RemoteTrigger|SendToProject`): `plan-start.sh`** (in this repo). In a repo
  with `lane init --plan-start` on (off by default), it accepts a lane's plan without Hayden's click,
  in auto mode, when the plan's `## Start` section is complete and declares no spend and no open
  choice and, for a plan with a research file, a `reviewer` agent has finished. A lane's plan with
  no complete section is sent back once with the form to fill in. After such a start it tells the
  model and auto mode's classifier that Hayden hasn't approved the plan and, until he types a
  prompt or accepts a plan himself, asks before each call that visibly writes outside this PC (a
  connector's write, a published page, a write by `gh` or `curl`, a sandbox-off `ssh` or `kubectl`).
  The start
  fails to the dialog and the gate fails closed to an ask, so a broken gate asks before every Bash,
  Monitor, Agent and connector call, in every repo. docs/lanes.md, "Plans that start without a click", has the
  design, who can write what decides it, and the limits.
- **PreToolUse(`Edit|Write|MultiEdit|Bash`), PostToolUse(`Bash`) and SessionStart:
  `practices-check.sh`** (in this repo).
  The shared engine for the practices skills (`server-code`, `auth-secrets`, `dependencies`,
  `data-layer`, `client-code`, `ai-features`, `user-data` and `launch`). Each skill ships an
  `events.toml` naming the edits that are its event (a route handler, a server action, a data
  export) and a few high-precision bad patterns. The engine reads every installed skill's file,
  installed skills first and a project's after them, so a project's file can only add rules. It acts at
  six levels, plus two rules of its own, on installs and on PR bodies:
  - **L1:** an edit that is a skill's event is denied once until the skill is loaded in this
    context (a Skill call, or a Read of its SKILL.md since the last compaction). The deny carries
    the event's lines, and the resend passes.
  - **L2:** a new bad pattern (a request body spread into a write, a CSV built with no formula
    guard) is denied once per file and rule. A `practices-allow: <id> <reason>` comment in the file
    suppresses it.
  - **L2b:** a rule can opt in to reading a Bash command's text, so a file written through Bash
    is seen before the commit. A rename or drop in a migration (`data-layer`'s REL-31) is denied
    once per matched line, and the resend passes. The check reads command text only and is blunt
    on purpose: the levels below read what was committed. A rule's words must also be in the
    `settings.json` filter, or its commands never reach the hook.
  - **L3s:** after a Bash call that made a commit, it scans what the new commits add against every
    rule tagged for commits (by default all of them), a set of key shapes and SEC-60 (a lockfile
    changed with no audit run), and tells Claude the findings so it can amend. At `git push` it
    scans every unpushed commit the same way and denies the push once per new finding. A commit and
    a push in one call are denied once, so the commit gets its scan first. Here and at L3r each
    commit is judged by itself, so a fix or a marker in a later commit doesn't clear a finding:
    the resend passes, and another session or agent is told once more.
  - **L3r:** `gh pr ready` (or `gh pr create` without `--draft`) is denied once unless this session
    ran a reviewer agent whose brief carries the head commit's `[practices:review:<sha12>]`
    marker, so a review clears only the commit it judged. The deny holds the marker and the gate
    lines of every skill whose events the branch touched, ready to paste into that brief. A review
    of an ancestor commit carries over: a later head with no change to a watched file keeps the
    clearance, and a watched change asks for a review of that delta alone, which git works out.
  - **SKIPPED-LINE:** the same two calls are refused every time, not once, until the PR body has a
    `Skipped:` line (`Skipped: nothing` passes), the block the `long-runs` skill describes. A
    `ready` reads the body with `gh pr view`, run from `/` with a bare environment; a create reads
    its own `--body` or `--body-file`. A body it can't read (an expansion, `--web`, gh failing or
    taking over 3 s) passes, logged. It shares L3r's one deny, because when two hooks deny one call
    Claude Code shows only the reason of the last to finish, and L3r's fires once.
  - **L4:** after a compaction, it re-injects the loaded skills' must-hold lines and asks Claude
    Code to reload the skill listing (`reloadSkills`).
  - **SEC-64:** a Bash call that adds a named package (`npm`, `pnpm`, `yarn` or `bun` add or
    install, `pip install`, `uv add`, `poetry add`, `cargo add`, `bundle add`, `gem install`,
    `composer require`) is denied once per manager and package, unless the same simple command
    turns scripts off (`--ignore-scripts`, `--only-binary :all:`, `--no-build` for `uv`) or, for
    the npm family, an earlier Bash call showed the scripts of that version (`npm view <pkg>
    scripts`, or `tar` showing its tarball's `package.json`), with its stdout left in the result.
    The deny names the package and the check, and the resend passes. The word after a long
    option it doesn't list is never named or stored: the call gets one deny that names no package. Restores
    (a bare install, `npm ci`, `pip install -r`, a local path) never fire.
    `npm view <pkg> scripts` shows only that package's own scripts; only `--ignore-scripts` covers
    its dependencies. The rule reads the common spellings and is a prompt to check, not a boundary.

  Events match on the path or on the file as it will read after the edit. A `.md` file matches on
  its path only, since its text describes code; an edit to a plan under `~/.claude/plans` still
  matches on its text, and the rules, leaked keys among them, still read docs. L1 and L2 don't judge a
  file written through Bash, which only L2b reads, from the command; L3s sees its content at commit
  and push. The git levels read git
  objects only (no index, no working tree, no program a repo's config names) and never echo a
  matched value; SEC-64 names the package and, when it is plain, the version spec, and no other
  command text. All of them sit behind a shell prefilter, so Python starts only for a command
  that names git
  with commit or push, gh with pr ready or create, a package manager with an add verb, or a
  migration path word beside a rename or drop word. The Bash reader follows the usual shell forms (chains, common wrappers, `cd`, command
  substitutions, a literal `bash -c` script). A call it can't read passes and is logged, with no
  command text, when it names a commit, push, PR or install; the private sandbox audit tracks
  the detail as PG8. Like SEC-64, the git levels are a prompt to check, not a boundary.
  A PR readied in the GitHub web UI never reaches the hook. Turning the gate off moved out of the repo,
  since a session can write its own repo: `! practices-gate off <dir>... --until YYYY-MM-DD`, or
  `--rule <id> --reason <why>` for one rule, covers that dir and everything below it (a repo and its
  lanes root are two dirs). `practices-gate on <dir>` undoes it, and `practices-gate status` lists what
  is off. Deny rules stop a session running it under its usual spellings, and each session start in a
  covered dir names what is off. A repo's own `enabled` and `[[disable]]` in `.claude/practices/config.toml` are ignored
  and logged; its `[auth] helpers` still count. A project's copy of an installed practices skill can
  only add rules: session start names the clash and tells the model to compare the copies and propose
  what to do. A project folder that resolves to an installed skill's folder (a session started
  in `~`, or a linked skill) is that skill, not a copy.
  The engine keeps a 2 s budget under the 5 s kill. A scan the budget cuts short is judged on what it
  read and says so; with no finding there, and nothing else to stop it, the call passes, logged.
  After a deny for a finding or a review, a resend over the same range passes unscanned, unless the
  first try never got to list its commits. When it runs out before a readied PR's changed files are
  all read, the gate asks for a whole review against every skill. Fails open but loud: a crash lets
  the edit through, the next session start names the error, and a deny whose resend couldn't pass
  (its state write failed, with no transcript to fall back on) is dropped and logged rather than
  repeated.
  Errors go to `$XDG_STATE_HOME/dotclaude/practices/errors.log`.
- **PreToolUse(`Bash`): `long-runs-check.sh`** (in this repo). Sessions skip the `long-runs` skill
  before heavy runs, so this denies once per session and compaction window until it is loaded, on
  `lane trial`, `lane lock suite` or `gate`, a repo's own `[long_runs] gates` (argv prefixes, never
  patterns) in `.claude/practices/config.toml`, or a second different whole test suite
  (`tests/run_suites.py` counts as each suite it names, and `all` as a heavy gate). A rerun
  never counts, nor does a narrowed run (one file, `::`, `-k`, a name filter) or a look at the
  runner (`--version`, `--collect-only`). `lane lock install` and subagents never fire it. A
  replay over 45 days of real sessions put it at 36% of sessions that ran a gate or PR command.
  It yields on any call the practices hook could deny, for the same two-denies reason.
  `practices-gate off` covers it (rule id LONG-RUNS), it fails open, and its state sits beside the
  practices engine's.
- **PreToolUse(`Bash`): `delete-guard.sh`** (in this repo), for commands run with
  `dangerouslyDisableSandbox` only (the settings command skips Python for every other call).
  Inside the sandbox a delete reaches only the working directory and `$TMPDIR`; outside it reaches
  everything, and `$TMPDIR` is plain `/tmp`, which once aimed an `rm -rf "$TMPDIR"/...` at shared
  `/tmp`. The guard denies a delete (`rm`, `rmdir`, `shred`, `unlink`, `find -delete` or
  `-exec rm`) when a path:
  - uses a variable the command didn't set before it (other than `HOME` and `USER`), a
    positional parameter nothing set, or a variable built from one (`D="$TMPDIR/x"`);
  - uses an operator expansion (`${X:-/tmp}`), or a command substitution that would widen the
    path if it came back empty (`"$(mktemp -d)"/*` becomes `/*`), a `for` over a quoted one
    (`for e in "$(cmd)"`) included;
  - starts with the output of a command other than plain `mktemp`, directly or through a variable,
    a loop or `set --` (`rm -rf "$(pwd)"`, `d=$(cd "$x" && pwd); rm -rf "$d"`): it can name any
    directory, the checkout included. `d=$(mktemp -d); rm -rf "$d"` is fine, and so is output
    after a literal start (`/tmp/x-$(date +%s)`). An array filled by a command and a variable
    `read` or `mapfile` fills count as output too, for the rest of the command.
    `rm "./${p:?}"` passes: it makes the path relative, though a `..` in it still climbs;
  - is a top-level or home tree, or a glob directly inside one (`/`, `/tmp/*`, `~`, `~/.*`,
    `~/{code,vault}`, `~/.claude`, ...), following the command's own values, `for` loops and
    `set --`. A relative path is read from the folder the shell is in, and a path through a link
    also counts as where it leads (`rm link` takes only the link);
  - is relative, after a `cd` into an untrusted path or a top-level tree (`cd "$TMPDIR" && rm -rf ./*`).
    An untrusted `cd` holds for the rest of the command, or of its `( ... )`, whatever `cd`
    follows it.

  A delete inside a `$(...)` or backticks is judged by the variables and directory in force there,
  and one after a `( ... )` both by what that subshell set and by what held before it.
  Ordinary cleanup passes: a narrower glob (`rm -rf /tmp/pytest-*`), `"${dir:?}"/*`, and a
  `find` that filters before it deletes (`find ~/code -name __pycache__ -exec rm -rf {} +`),
  unless it starts from a relative path after an untrusted `cd`. The filter has to be on the same
  side of an `-o` or `,` as the delete, and not negated (`! -name x` can take nearly everything).

  Replayed over three months of transcripts (42,254 sandbox-off calls, 1,629 with a delete), it
  denies 51, none of them the cleanup of a plain `d=$(mktemp -d)`. Normal `rm` never asks. Not covered:
  `xargs rm`, a delete inside `bash -c`, `eval`, a function or a script, a glob two levels
  down (`~/*/*`), `$_`, a default assigned in place (`${d:=...}`), and a substitution inside
  arithmetic or an unquoted heredoc (the module's docstring has the full list). Fails closed: when
  the guard is missing, crashes, runs past 4 s or can't parse the command, a sandbox-off command naming `rm`, `rmdir`, `shred`, `unlink` or `-delete` (a `git rm`
  too) is denied, and any other passes. Errors and denies go to
  `$XDG_STATE_HOME/dotclaude/delete-guard.log`.
- **PreToolUse(`Bash`): `excluded-guard.sh`** (in this repo), for commands that match
  `sandbox.excludedCommands` and so run outside the sandbox. Rule: such a command must not act on
  anything a sandboxed session can write. It refuses a call whose cwd resolves to a git repo
  other than the project's or sits below its repo top (run it from the top), whose other git config or PATH dirs a sandboxed session could write,
  whose local repository (a path or local remote URL, wherever git's server side looks for it,
  or a fetch group's members) a sandboxed session could write or create, a call naming no
  repository whose default remote the config doesn't surely define, a fetch, pull or push with
  submodule recursion on, a `gh` flag other than `-R`/`--repo` before a `pr` or `issue`
  subcommand (put flags after it), a call while `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY` or
  `GIT_ALTERNATE_OBJECT_DIRECTORIES` is set, a word the shell would rewrite (a git refspec may use git's revision
  spellings zsh leaves alone), a force push other than the one pinned lease form (above, rule
  `push-force`), or a `claude` or `codex` call outside the project root. Fails closed for excluded heads; denies go to `$XDG_STATE_HOME/dotclaude/excluded-guard.log`.
  docs/delegation.md "The excluded-command guard" has the checks and what they don't cover.
- **PreToolUse(`Bash`): `git-protected-guard.sh`** (in this repo), for a sandboxed git switch,
  checkout, reset, merge, rebase, cherry-pick, revert, am, stash, restore or bisect. The
  sandbox keeps some paths read-only (`.claude`, `.mcp.json`, `.gitmodules`, `.vscode` and the
  other names in `policy.toml`'s `root_write_denied` at the project root, every `denyWrite`
  path, every `Edit(...)` deny dir), and a git command that rewrites one writes the rest, fails
  on it and stops half-applied: a sandboxed rebase onto a main that changed `.claude/skills` died
  with "could not detach HEAD" twice. The guard works out from git's objects which paths the call
  would write and refuses it when one is protected, naming the paths; rerun it with the sandbox
  off after the user's OK. A sandboxed `git pull` is always refused: run it as a bare `git pull`.
  A sandbox-off call and a bare excluded call pass untouched, unless a settings scope sets
  `sandbox.allowUnsandboxedCommands` to false: Claude Code then runs a flagged call sandboxed,
  so the guard judges it and a refusal says to run it in the user's own terminal. Fails closed: a missing, failing or
  slow shim, an unresolvable target or an unreadable `policy.toml` refuses the call; denies go to
  `$XDG_STATE_HOME/dotclaude/git-protected-guard.log`. docs/delegation.md "The protected-path git
  guard" has the forms and limits.
- **PreToolUse(`Bash`): `outward-guard.sh`** (in this repo), for a command that deploys, writes to a
  remote database or publishes a package. The first two ask each time, since rolling back doesn't
  undo what users saw; publishing is refused. Each tool's reads and local forms are listed and
  pass, as does `--dry-run`, and any other command of it asks. Of gh's commands it asks on those
  that deploy, publish or show a repo to others, `gh api` calls that do the same included, and on
  `gh run rerun` unless GitHub says a pull request set the run off. `npm publish --dry-run` meets
  the plain deny rule: use `npm pack --dry-run`, and npm keeps `npm run deploy --dry-run` for
  itself and deploys, so that asks: put `--` before the option. It also refuses `op` and `bw`,
  1Password's and Bitwarden's command line tools, whatever the subcommand: run them in your own
  terminal. docs/delegation.md, "Guard by effect" and "Password managers", has the rules it follows.
- **PreToolUse(`Bash`): `gh-publish-check.sh`** (in this repo), for a `gh pr` or `gh issue`
  call that publishes text (create, edit, comment, review, merge, close, reopen) and any `gh api` call.
  A file such a call reads (`--body-file`, `--recover`, `--attach`, `pr create -T`, api
  `--input` or `-F key=@path`) passes only when its resolved path sits in the project checkout or the
  sandbox's temp dir (`/tmp/claude-<uid>/`, which holds `$TMPDIR` and the scratchpad), off every
  denyRead path and the project's own `Read(...)` deny rules, and is a regular file (Hayden, 2026-12-01: a body file elsewhere, such as private
  notes in `~/scratch`, would publish unasked). Write the path out: one built from a variable
  (`"$TMPDIR/b.md"`) is refused, since excluded commands run with another `$TMPDIR`. Stdin (`-`)
  is refused: on 2.1.333 a redirect, heredoc, pipe, chain or substitution runs the whole line in
  the sandbox, where gh has no credential, so only a line that is one plain gh call publishes
  (probed 2026-12-01). It also denies any title,
  body, comment, field or file text that matches a private denylist (a `--match-head-commit` sha,
  7 to 40 hex digits, isn't scanned: GitHub shows it nowhere, and a short hex entry would match
  some shas by chance). The lists come from a fixed
  index file under the passwd entry's home, `~/.config/dotclaude/gh-denylists`, one list path per
  line, so this public repo names no list and no word. No index file: the word check is off and
  the file check still runs. An index naming a list it can't read: every publishing call is
  denied. A deny names the field, the list's line in the index and the entry's line, never the word or the list's path. It holds the merge ask
  (Hayden, 2026-12-02; the settings rule `Bash(gh api *merge*)` asked on any call naming merge,
  reads included). On `gh api graphql` it asks when the query holds a `mutation` or can't be read
  (an `--input` that parses as JSON is read decoded too); the reason names a merge mutation. On a
  REST call it asks when gh's method (the last `-X`, else POST with a field or `--input`, else GET)
  isn't GET and the path, decoded and casefolded, has a segment starting `merge` after
  `repos/<owner>/<repo>/` (anywhere, on another path shape), or when the endpoint can't be read
  (a `{branch}` gh fills in later counts) and the method isn't GET. A flag before gh's command
  word other than `-R` is refused (`gh -X PUT api ...`: gh hands it on to the command). A flag its tables (gh 2.106.0's help) don't
  list is refused, since gh's next flag may name a file it uploads; `--attach`'s `<file>#<alt>`
  is read as the file before the `#` (so a file whose name holds a `#` can't be attached), its alt text is scanned like a body, and a value with two `#` is refused. The practices gate yields to it on a call
  both would deny, so its once-only review message isn't lost. Fails closed: a missing, failing
  or slow shim blocks every call the prefilter passes.
- **PreToolUse(`Bash`): `push-guard.sh`** (in this repo), for a call whose text holds the word
  git and later the word push. A push with no standing OK asks when its repo isn't private on
  GitHub, naming the repo, the branches and the number of commits (a private repo or a local folder
  passes); one it can't read asks when the repository it names isn't private, or any remote where it
  runs when that isn't read, if it is one push alone or runs with the sandbox off. It checks what
  every push would publish (below), and in a repo
  opted in with `lane init --push-ok` (a key
  in the repo's lanes config, in the state dir no sandboxed command writes; `--push-ok` asks for
  Hayden's click) it also holds the standing push OKs. There CLAUDE.md lets two pushes run with no ask (Hayden, 2026-12-02 and
  2026-12-05):
  - the lead branch (STATUS.md's `Lead branch:` line), from the main checkout, when GitHub calls
    the repo private (Hayden, 2026-12-23) and every commit it adds over the base touches only
    STATUS.md and PLAN.md;
  - a shared lane's own branch, `lane/<its id>`, from that lane while it has the branch
    checked out.

  Each must be the plain `git push origin <branch>` as the whole command, never to main,
  master, HEAD, a protected branch or the remote's default, with no push config that would send
  it elsewhere or add refs (a push refmap, `push.default upstream`, `push.followTags`, a second
  push URL). A passing push gets no output, so the `Bash(git push origin *)` allow runs it.
  From those two places, every other push asks, and so does any other sandbox-off call whose
  text names git and then push, since a push hidden in a one-liner, a pipe into a shell or a heredoc
  publishes only from such a call (inside the sandbox it has no GitHub login). Prose naming both
  words asks too, so in an opted-in repo a PR body goes by `gh pr create --body-file <file>`.
  While any lane of the repo carries the private-fix flag (`lane new --private-fix`, run by the
  lead; `lane done` clears it), every push of the repo asks, from every checkout, the two
  standing OKs included, in a repo not opted in too (Hayden, 2026-12-06). When a standing push has passed those checks and GitHub doesn't call
  its remote private (any error counts as public), the pushed range is scanned with the gh publish check's private denylists (commit
  messages, authors, added lines, file names, the branch name), and a hit is refused, naming
  the commit and field but never the word. Your own address (git's `user.email`) doesn't count as a
  commit's author or committer, and does anywhere else.

  Any other push the guard can read, to a repo that isn't private, from any checkout of any repo,
  is checked too (Hayden, 2026-12-15):
  - a commit whose author or committer address git made up from a hostname (a domain with no dot,
    `.local`, `.lan` and the like, or this device's own name, unless it is the `user.email` you
    set) is refused, on a standing push too.
    The refusal says how to set an address and re-author the commits. A commit another remote
    holds already asks instead;
  - a push that reaches commits of the lead branch that `origin/main` (the lanes config's base)
    lacks is refused (Hayden, 2026-12-23): a lane that merged the lead branch would publish its
    whole unpushed history, where a carry copies STATUS.md in one commit. The refusal gives the
    count and how to rebuild the branch. The lead branch is the one the main checkout's STATUS.md
    names; pushed itself, under its own name, it asks and shows the count. A STATUS.md or a
    `Lead branch:` line that can't be read, a branch that isn't here and a missing base ask;
    with no such line no push newly asks, and in a repo with lanes one that asks anyway says the
    check didn't run;
  - a denylist hit, in a pushed branch or tag name too, shows as a warning in the prompt the push gets anyway, or makes a push that
    would get none ask. A scan that can't run says so the same way.

  Commits the remote has already aren't read again. Of git's local record of what it has, only the
  main branch is trusted: a hit that only another branch's record would skip is checked with GitHub,
  and asks unless the repo still has it on a branch. A remote outside GitHub is taken at its record.

  Only a git push alone, with no quote, variable or pattern and at most a `-C <dir>`, is read for
  sure. For any other command that runs a push, the guard checks the cwd's HEAD instead, against
  each remote set there that GitHub doesn't call private, leaving out commits a public one has:
  what it finds shows in a prompt that says so, and is never refused (the lead branch's commits only
  where the push can reach GitHub: with the sandbox off, or one push alone). A commit or a remote the same
  command makes first isn't seen. Text that only names a push is left alone in the sandbox. With nothing found, a cwd outside a repo gets no output, and so does a
  repo not opted in while no lane is flagged (and the flags can be listed: with no passwd home,
  so no known state dir, or a flag dir that won't list, every push asks): CLAUDE.md's prose rule stands there; so does any
  other checkout of an opted-in repo (a lane whose branch isn't `lane/<its id>` included) while no lane is flagged.
  A shared lane that has switched off `lane/<its id>` asks on every push. Fails closed: a missing, failing or slow shim makes the call ask.
  `hooks/push_guard.py`'s docstring lists its accepted limits.
- **SessionStart: `excluded-check.sh`** (in this repo). The same guard's view of the session's
  project and PATH, so a missing Edit deny rule shows when a session starts, not when a push gets
  refused. Shown on screen and in the model's context, once per change in its findings. Fails
  open.
- **SessionStart / Stop: `memory-git.sh`** (in this repo). Commits every project's auto-memory
  (`~/.claude/projects/*/memory/`) to a local-only git repo at
  `$XDG_STATE_HOME/dotclaude/memory.git`, so a memory file broken by any means, a Bash heredoc
  included, can be restored. Transcripts are never tracked, and the repo has no remote. A
  session that finds another one mid-commit skips, and the next trigger commits. Never blocks.
- **SessionStart (`startup`): `pass-banner.sh`** (in this repo). After a plain `/pass` respawned
  the tab, it shows what the old session said in its last turn, once, as a banner the model
  doesn't see (see Pass, below). It acts only in the same tab on the same tmux server, within
  120 s of the pass, and never in a `claude -p` run or a subagent. Fails open.
- **Stop / PostToolUse / SessionStart(`compact`): `context-watch.sh`** (in this repo). The
  auto-pass watcher (see Auto-pass, below); its `/autopass` toggle is the `skills/autopass` mod,
  not a settings hook. The PostToolUse entry skips a subagent's calls before any Python starts.
  The SessionStart entry only blanks the count after a compact. Fails open.
- **UserPromptSubmit / PostToolUse: `pass-notice.sh`** (in this repo).
  - **What it does.** When a `/pass` drops (see Pass, below), the waiter leaves the session
    a notice at `pass-notice/<session>.json` in the state dir. This hook adds it once, as
    context, to the session's next prompt or next main-thread tool call. The prompt can be
    typed or injected (an agent's hand-back, a task notice). So the session stops waiting
    and says why.
  - **Keyed by session id.** A session that restore resumed after tmux died still gets it.
  - It exits before Python starts when no notice exists, skips a subagent's calls, and fails
    open.
- **SessionStart (every source) / Stop / SessionEnd: `lane-identity.sh`** (in this repo). In a lane
  it tells the session its lane id, what its worktree has checked out (a branch, or a detached
  HEAD's commit), claims, ports (with the lane's live `lane serve`s) and record, and registers it in `lane.json`; after a compact it adds
  "re-read your record". In the main checkout of a lanes repo it prints one board line, and on
  SessionStart and Stop it runs `lane lead` when the session proves it continues the recorded lead
  (a resume, a /clear or a /pass successor). On Stop and SessionEnd it mirrors the lane's `.lane/`
  into the common dir. In a lane of a repo that opts into the heavy-run guard (`lane init
  --heavy`), it puts the guard's wrappers first on PATH through `CLAUDE_ENV_FILE`. Silent in a
  repo with no lanes; fails open (see Lanes, below).
- **PreToolUse(`Edit|Write|MultiEdit`): `lane-guard.sh`** (in this repo). In a lanes repo it
  denies a write to another lane's record or to the CLI's data under `<common-dir>/lanes/`, and
  relative identity ("another session", "this session") in a lane record or the root STATUS.md.
  A repo with no lanes is untouched. Fails closed: when the guard is missing, crashes, runs past
  4 s or git fails, a write to one of those files is denied, whatever its text, and any other
  passes (with the shim itself missing, a STATUS.md in any repo is denied too). Errors and denies
  go to `$XDG_STATE_HOME/dotclaude/lane-guard.log`.
- **SessionStart (every source): `blank-display.sh`** (in this repo). In a repo
  that opts in with `git config dotclaude.blankDisplay true`, read with `--local` so every
  worktree of the repo is covered, it sets `DISPLAY` and `WAYLAND_DISPLAY` empty for Bash through
  `CLAUDE_ENV_FILE`. A headed browser started from Bash then can't open a window in front of you,
  and the model is told to use `chrome-bg run` sandbox-off for a visible one. Silent in a repo
  that hasn't opted in; `git config --unset dotclaude.blankDisplay` opts out. Fails open; errors
  go to `$XDG_STATE_HOME/dotclaude/blank-display.log`. docs/chrome-devtools-wsl.md "Background
  Windows Chrome for probes" has why the vars are empty, not unset, and why it is never a
  settings `env` entry.
- **SessionStart (startup, resume, fork): `improver-due.sh`** (in this repo). When the
  last good run is over a week old and the last try over a day old, it starts
  `hooks/improver_collect.py collect` in the background, at low priority with two workers. The
  collector reads the main sessions' transcripts (never a subagent's or a `claude -p` run's) with
  no model call and no network, and keeps counts and flagged excerpts in
  `$XDG_STATE_HOME/dotclaude/improver` (0700, outside any repo; excerpts go after 180 days). Each
  run first has to find every planted problem in a made-up transcript, and one that misses any,
  reads no session, or finds a record kind gone saves nothing and is named at each session start
  until a run passes. Outside a session: `python3 -I ~/.claude/hooks/improver_collect.py report`
  shows the counts, and `compare --at 2026-01-31` the rates before and after a change made that
  day, or "can't tell yet". `lane ls` in dotclaude repeats the failure line and counts the moments no
  round has read, and `mark-read --until TIME` ends a round. The `improver` skill runs a round that
  reads the excerpts; the half held back from it, `test.jsonl`, is closed to the Read tool and to sandboxed commands by a deny rule.
  The script's header lists the files and the known limits; the design is in `PLAN.md`, "Next: the setup improver and the repo improver".
- **SessionStart (startup, resume, fork): `disk-free.sh`** (in this repo). On WSL, while C: has
  less free space than the warning line (50 GB, or the number in
  `~/.config/dotclaude/disk-free-min-gb`), it adds a line to the session saying so, so a filling
  disk is seen before Docker's or WSL's virtual disk fails a write. Silent over the line and
  where there is no `/mnt/c`; fails open. The thermal log's WSL half toasts at the same line;
  docs/thermal-log.md "Disk" has both.
- **SessionStart (every source): `sandbox-caches.sh`** (in this repo). It
  gives sandboxed Bash's package managers caches of their own: it creates a dir per tool under
  `~/.cache/claude-sandbox` (the sandbox skips a missing `allowWrite` path) and appends to
  `CLAUDE_ENV_FILE` a line that exports, only when `SANDBOX_RUNTIME` is set (which the sandbox
  runtime does inside the sandbox), `npm_config_cache`, `BUN_INSTALL_CACHE_DIR`,
  `UV_CACHE_DIR`, `PIP_CACHE_DIR`, `PNPM_HOME` (pnpm's store), `npm_config_devdir` (node-gyp's
  headers), plus `UV_PYTHON_DOWNLOADS=never`. pnpm's metadata
  cache needs no var: it stays read-only and pnpm skips writing it. The default caches feed code
  that runs outside the sandbox.
  Plugin MCP servers start as `npx <pkg>@<version>` and run from `~/.npm/_npx/<hash>/`, which
  npx reuses without rechecking: with `~/.npm` writable, an edit from sandboxed Bash ran at the
  next launch (sandbox gap N1, 2026-10-25). Bun's global installs are hardlinks into
  `~/.bun/install/cache`, so the status line's `ccstatusline` script was the same file as one
  sandboxed Bash could write (N3). uv, pip, pnpm, node-gyp and Playwright are the same class
  (N3): unsandboxed installs and runs reuse what their caches hold. So every default is out of
  `allowWrite`, and `~/.cache/claude-sandbox` is the only entry. Unsandboxed commands keep the
  defaults: an excluded `claude -p` would otherwise pass the vars to its MCP servers, as a
  settings `env` entry would. The first sandboxed install of a package downloads it again;
  `allowedDomains` lists the download hosts (`nodejs.org` for node-gyp's headers). Two things
  stay your own, read-only, and come from a terminal:
  - **Pythons.** Sandboxed uv runs the ones uv installed for you, read-only, and never
    downloads one, so no session can rewrite an interpreter another project's venv points at.
    A version you lack fails with uv's own hint; run `uv python install <version>` in a
    terminal.
  - **Playwright's browsers.** Sandboxed Playwright launches the ones in its default dir
    (`~/.cache/ms-playwright`), read-only: a launch writes nothing there it needs (its
    dependency marker write fails quietly, and it rechecks the host instead). A sandboxed
    `playwright install` fails with a write error; run `(cd / && npx playwright@<the project's
    version> install chromium-headless-shell)` (or `chromium`) in a terminal. The exact version
    picks the revision the project's Playwright wants. Only the headless shell
    runs in the sandbox: full Chromium dies on its single-instance socket, which the sandbox
    refuses.

  The shelf itself is shared: every sandboxed session can write `~/.cache/claude-sandbox`, so a
  session in one project can tamper with a package another project's next sandboxed install
  takes from it. npm checks the hash of what it reads from its cache, but npx reuses a package
  tree it already unpacked there without a check, so an edit to it runs in the next sandboxed
  `npx pkg@<that version>` anywhere. pnpm rehashes a store file only when its mtime moved, which
  the writer can set back; uv, pip and bun don't check. Under copy mode a uv or pnpm install, once
  made, holds files of its own, so a later edit to the shelf can't reach it; bun's installs still
  hardlink. Treat what a sandboxed install built as sandbox-made,
  whichever session built it, before running it from a terminal. Every sandboxed npm or npx run prints one
  `npm warn Unknown env config "devdir"` line: node-gyp reads its dir only from that
  npm-style var. Silent; fails open (errors go to
  `$XDG_STATE_HOME/dotclaude/sandbox-caches.log`), and a sandboxed install then gets a write
  error on the default cache.

**A file got overwritten?** Claude Code backs up a file before each tool write, outside the
working directory too, for as long as the session's transcript is kept (about 30 days). Bash
writes are not covered.
- `claude-file-history <path>` lists every backup across sessions. `--show N` prints one, and
  `--restore N` puts one back after saving the current file beside it.
- For memory, `git --git-dir="${XDG_STATE_HOME:-$HOME/.local/state}/dotclaude/memory.git" log
  --stat` goes back further and covers Bash edits.

## Lanes

Several Claude sessions can work one repo at once, each in its own git worktree beside the main
checkout: a *lane*. One shared STATUS.md broke this. A line like "another session is building
#42" read as someone else to the very session meant to build it. So lanes make identity absolute
and status single-writer:

- `lane new chart-fix --claim 42 --goal "..."` makes the worktree and branch from `origin/main`,
  checks the checkout byte for byte against the base as fetched into a store no lane can write
  (docs/lanes.md, LR7), copies the files `.worktreeinclude` lists, hands out a block of ports,
  runs the repo's setup command and seeds the lane's record (`<lane>/.lane/STATUS.md`, from `templates/LANE.md`).
- `lane open chart-fix` starts the lane's session in a new tmux window, in plan mode, told to
  read its record; `--focus` switches to a session already running there. `--model` and
  `--effort` (repo defaults from `lane init`) pick its model and effort, and a plain pass, a tab
  restore and the shelf's Open keep them (docs/lanes.md, "Model and effort"). Trust the lanes root
  in Claude Code once (`lane init` prints how), or each new window waits at the trust dialog.
- `lane ls` is the board, derived live from git, gh and the session files, down to each lane's
  tmux window, context (CTX: `312k*` past the auto-pass soft tier, `523k!` past hard) and
  state (STATE: busy, idle, waiting or shell). Its `overlap` flag marks two live lanes that
  change the same file, committed or not, and the lines under the board name the files. Its
  `main-touched` flag marks a lane that must merge main before its merge turn.
  `lane who 42` is the only answer to who owns #42.
- `lane addr chart-fix` (or `lane addr lead`) prints `uds:<socket>`, the SendMessage address of
  that lane's live session. A session's ListAgents name is its tab title, which changes most
  turns, and a pass gives it a new socket, so resolve the address just before each send.
  With two live sessions in the main checkout, `lane addr lead` prints the lead's: the last one
  to run a bare `lane init`, `new`, `adopt`, `open` (not `--print`), `done`, `park` or `handover` that succeeds,
  or `lane lead` to take it on
  purpose (`! lane lead` at its prompt). `lane ls` names both, with their windows.
  `--repo PATH` looks in the lanes repo whose main checkout holds PATH instead of the cwd's,
  so a session in any other repo sends a dotclaude bug report to the address
  `lane addr --repo ~/dotclaude lead` prints. For a session on another device it prints a key,
  `<project>/lead/<device>` or `<project>/<id>`, and on stderr how to send to it: to the live Remote
  Control row whose name starts `"<key> · "`.
- `lane lock gate -- npm run e2e` runs a shared gate under a named lock, so a second lane's run
  waits instead of colliding; waiters run in arrival order. `lane init --shared-locks quiet=2`
  lets `lane lock quiet --shared` runs hold it together, up to 2, while an exclusive run waits
  for them and keeps later shared runs behind it.
  `lane init --machine-map suite=quiet:shared+suite` has the repo's `suite` runs (trials
  included) also take machine locks every repo's lanes share, so one repo's load can't fail
  another's timed test; `lane init --machine-locks` sets which exist (docs/lanes.md, "Machine
  locks").
- `lane init --heavy 'quiet:npm test|tsc'` makes every lane session refuse a matching `node`,
  `npm`, `npx`, `tsc` or `systemd-run` run unless `lane lock quiet` holds it, and `lane init
  --lock-tickets quiet` makes a lane's `lane lock quiet` refuse until the lead issues it a
  one-use ticket with `lane go <id> quiet`. Both are off by default and are accident stops, not
  boundaries (docs/lanes.md, "Heavy-run guard and lock tickets").
- `lane serve -- npm run dev -- --port {port}` starts a lane's dev server on a port of its
  block (`lane init --block N` gives each lane N ports) and fails unless the port's listener is
  that server. A server that failed to bind a port another lane holds can't leave checks
  testing the other lane's. It runs only with the sandbox off; `--stop PORT` ends it
  (docs/lanes.md, "Ports and `lane serve`").
- `lane trial --run "<suite>" ...`, before a lane marks its PR ready, merges origin/main and every
  other live lane's commits onto it in a scratch tree and runs each suite there under the
  `suite` lock (after any the config's `trial-locks` names, such as a repo's own quiet-machine
  lock). A failed suite reruns without the other lanes, so only the merge's own failures
  count, and a conflict names the lanes it is between. A lane that conflicts with origin/main
  alone is untried, not a failure. With nothing to merge, the suites still run once on the lane
  plus origin/main (docs/lanes.md, "Cross-lane checks").
- A lane tests its change by installing from its own worktree (`lane lock install --
  ./setup.sh`), and that install holds. setup.sh refuses to run from any other lane or clone
  until the main checkout's own run relinks everything. It also refuses a lane with no commit
  past `origin/main`, so a merged lane can't take the install back.
- `lane done chart-fix` closes a merged lane in one run. It ends the lane's own sessions and
  what runs under them, proven from /proc and Claude Code's session files and never chosen by
  name or tmux window, and it refuses anything else by name. Then it archives the record, gives
  the lane's Tray items to the lead (docs/tray.md; nothing when there is no store) and removes
  the worktree, with the registration of any tree an older `lane trial` left in it.
  While the worktree exists, it refuses a lane whose record's Next has a
  `Keep open:` line (more PRs to come; one inside a comment counts too), or whose record has an
  unclosed `<!--` or a stray `-->`, unless given `--abandon`. It never cuts off a lane session
  still working with Hayden as far as its transcript shows: it refuses one that is busy or has a
  dialog open, and, unless given `--abandon`, an idle one whose transcript holds input newer
  than the record's last write, or a reply holding a Waiting on you list newer than it.
- `lane park chart-fix` frees a finished lane's cap slot while it waits its merge turn. It ends
  the lane's sessions the way `done` does and keeps the worktree, branch, record and claims. It
  refuses unless the work is pushed and handed off, and while a session that came after the
  record took input since besides its launch prompt. `lane open chart-fix` unparks it, at most
  one lane over the cap, to merge main and its PR.
- An optional lead session triages requests into lanes, opens them on Hayden's approval and sets
  the merge order (the skill's "The lead"). After a lane's PR merges, the lane sends it
  `merged #N`, and the lead reinstalls and runs `lane done` on Hayden's standing approval. Each
  ask to Hayden has one owner, lane or lead (the skill's "Who asks Hayden what").
- `lane-identity.sh` and `lane-guard.sh` (Hooks, above) tell each session which lane it is and
  keep it out of other lanes' records.
- The handoff skill's lane mode updates the lane record, not STATUS.md, and ends with
  `handoff-check`, which fails on any gap. A repo opted in on a device with `lane init
  --status-limit N` also fails a lane record past N lines, and a STATUS.md past N that grew past
  its copy on main; elsewhere that is a warning.

A repo with no lanes is unchanged. `skills/lanes/SKILL.md` is the operating guide and
`docs/lanes.md` the design. Run `lane init` once in the main checkout to start.

## Pass

`/pass` hands a session off and restarts it fresh in its tmux pane, so the next session starts
from the status doc instead of a long context. It runs the handoff (or its delta mode, when a
handoff already ran this session), gates on `handoff-check`, and calls
`pass-respawn -C <toplevel>` last. Once the session's own turn ends (below), the script
rechecks the handoff and respawns the pane with a fresh `claude`.

- `pass compact` keeps the session and types `/compact` and the resume prompt instead. Use it
  mid-task with tacit state or with background tasks in flight, which a respawn would kill (a
  plain pass drops while they run, an in-process teammate included).
- Typed triggers: "pass" fires only as the bare last item of a terse list with an action before
  it ("handoff and pass", "commit, pass", "commit, handoff and pass"). A one-word "pass" never
  fires, since it is also a "no thanks" to an offer; `/pass` is the explicit form. "pass
  compact", "handoff and compact" and "handoff and pass compact" pick the compact mode. "a
  later pass" or "the tests pass" never fire, and a bare "handoff" never passes.
- The fresh session starts in plan mode, unless the Next block's first item (the one after any
  `Keep open:` line) carries `(approved by Hayden YYYY-MM-DD)` dated within this session. The handoff skill writes that marker only for an
  approval given in the session, and `handoff-check` fails one with a bad, older or future
  date, or when it can't find the session's start.
- It waits for this session's own turn to end, not the tab's. The session file
  (`~/.claude/sessions/<pid>.json`) shows that by reading `idle`. But Claude Code keeps it `busy`
  at the prompt while a background agent, teammate or workflow runs. Then the transcript decides:
  the turn's `turn_duration` entry or an Esc interrupt after the call, with no new turn since. The
  pass drops, with nothing changed, when work landed after the handoff (`stale`), a prompt or a
  new turn came after the call, or the status changed after the turn (`resumed`), the stop listed
  any background task but memory upkeep or an artifact watch, the pane was in copy mode, held a
  draft in the input box, showed no input box or tmux didn't answer, or, for a plain pass, the
  tab's shell had a stopped job the respawn would hang up (`busy`), the session or pane went away
  or changed (`gone`), or the turn never ended (`timeout`). A refusal (`stale`, `busy`, `timeout`,
  `failed`, an `error` in the waiter, and `partial` below) shows its cause and fix on every
  terminal attached to the pane's tmux session until a key press, plus a Windows toast (which
  obeys the device-wide mute, Hooks above: skipped while toasts are muted, and without its chime
  while only the sound is; the status-line message shows either way); `resumed`
  (but for an unreadable transcript, which is loud), `gone` and `cancelled` show one brief line in
  the status line. Fix the cause and run `/pass` again. In compact mode, copy mode, a draft or
  no input box between `/compact` and the resume prompt leaves the prompt for you to type
  (`partial`): it stays in the status line until a key press, and `pass.log` has it whole. A
  `failed` after `/compact` went out hands over the prompt too (or says to press Enter when it may
  already sit in the box), since a second `/pass`
  would compact twice. Every drop and `partial` also leave the session a `[pass]` notice
  (`pass-notice.sh`, Hooks above). It arrives as context at the session's next turn or tool call,
  and says:
  - that no pass is pending, always;
  - the cause, for a loud drop; a quiet one says less (`resumed` its reason, `gone` what
    changed, `cancelled` nothing more);
  - the fix, for a loud drop (for `partial`, and a `failed` after `/compact` went out, the
    resume prompt).

  So the session stops saying a pass is queued, even after tmux died and restore resumed it.
- A `busy` refusal names the first two tasks with their description and id (`monitor "deploy
  events" (b0fzd27l4) running`), and `pass.log` names every one. Stop a leftover from `/tasks`,
  or ask Claude to `TaskStop` it. `/pass` checks first: `pass-respawn -C <dir> --tasks` lists
  the session's tasks from its last Stop, and Claude stops the finished ones (asking you about
  any it can't place) before the handoff, in either mode.
- An *artifact watch* never blocks. The Artifact tool arms one each time it publishes a page, to
  pass your comments to Claude. `/tasks` lists it under System tasks, but Claude never sees its
  id, so it can't stop one. The respawn ends it, and `pass.log` names the page, so the fresh
  session can watch it again.
- What Claude said before a pass: a plain pass clears the pane, so the old session's replies
  would leave the screen. The fresh session shows what was said in the last turn once as a
  banner (at most 40 lines of reply and 4 KiB in all), which you see and the model doesn't. A
  turn is a run of replies to one prompt_id: a turn a background-task notice started counts as
  its own, so the last turn isn't always your last prompt. Ctrl-b Up shows the last 5 turns in a
  popup at any time, opened at the last one, as does "Replies before pass" in the Ctrl-b Enter
  menu and the tab's right-click menu (`pass-last`, linked by `setup-tmux.sh`). Without
  `setup-tmux.sh`, a cut banner names the file instead. A compact keeps the conversation, so it
  needs neither.
- Both show your side too. Each turn starts with its time and the prompt you typed (the banner
  shows its first line; the popup shows it under a green bar). A turn a task notice or an
  agent's message started says "(no prompt: a background notice)", and one whose start
  `pass-respawn` couldn't read says "(prompt not saved)". `pass-respawn` reads the prompts from the
  transcript's last 8 MiB at the pass; a slash command shows as typed and an image as `[image]`,
  and each prompt is cut at 12 lines or 1 KiB. The replies are rendered from markdown by
  `hooks/md_render.py` (stdlib, no dependency): bold, code, lists, tables and code blocks in
  color, wrapped at the width without breaking words. The popup uses `less -R`; piped
  elsewhere, `pass-last` prints plain text.
- One pass may be pending per session. `pass-respawn -C <toplevel> --cancel` ends it, until the
  waiter has begun acting; then it finishes, and `--cancel` says `too-late` (also, naming the
  outcome, when the waiter dropped or acted on its own while still holding its lock). Once the
  waiter is gone, `--cancel` says nothing is pending (`outcome=none`) and `pass.log` has what it
  did.
- `pass-respawn` is in `excludedCommands` (it needs the tmux socket), so it runs bare, and the
  allow rule `Bash(pass-respawn -C *)` keeps the auto-mode classifier from refusing it. Each
  decision appends a line to `~/.local/state/dotclaude/pass.log`.

`skills/pass/SKILL.md` is the procedure and PLAN.md ("PR 3: `/pass`") the design.

### Auto-pass

A session can hand off on its own before auto-compact (about 567k tokens with
`autoCompactWindow` at 600k). `hooks/context-watch.sh` runs on Stop, on every main-thread
tool call and when a compact ends. It reads the context size from the transcript's last assistant `usage` (none when a
compact boundary comes first: the first reply after a compact can land after its tool call's
hook, and a compact blanks the count until then), writes it to
`~/.local/state/dotclaude/ctx/<session>.json` (for every session, `claude -p` and `--bg` ones
included), and acts at three tiers. They come from `autoCompactWindow`, or from the model's
window when the ctx file says it is smaller: compact at window - 33k, hard 8% of the window
before that (at most 47k), wrap-up 7% before hard (at most 40k), soft at half the window. A
200k window gives 100k, 137k and 151k; under about 110k it stays quiet.

| Tier | Tokens | With autopass on |
|---|---|---|
| Soft | 300k | a Stop is blocked once: pass if the task is done, finish a small remainder first, do nothing if the last reply asked something |
| Wrap-up | 480k | once, on a Stop or a tool call: finish this step, then pass |
| Hard | 520k | on a Stop or a tool call, again every 20k until a pass starts: pass now |

- Only the highest tier crossed speaks, once per crossing. A drop of more than a quarter of a
  tier (at most 50k) under it, as a compact makes, re-arms it, so a count hovering at a tier
  never repeats it. The hard tier's 20k re-arm (less on a small window) pauses once the session
  calls the `pass` skill, runs `pass-respawn` or you type `/pass`, and resumes if no pass came
  40k later.
- Background work: while a subagent, shell, workflow or cloud session runs, soft and wrap-up
  wait and hard says `pass compact`. With any other task but `dream` or an artifact watch (a
  monitor, a teammate), every tier says compact mode, since `pass-respawn` would refuse a plain
  pass, and names each task with its id, so Claude stops the finished ones first. A Monitor
  counts as a monitor, though Claude Code reports it as a shell (PLAN.md A10). A tool call
  can't see the task list, so it reads the last Stop's record; with none from the last 10
  minutes, it says compact mode too, as safe whether or not anything runs.
- With autopass off, you alone see one line at the hard tier, once: "Context 521k, auto-compact
  near 567k: hand off now (/pass)."
- `/autopass on|off|status` sets it for this tmux tab, or shows the count ("unknown yet" before
  the first one, and after a compact until the next), the next tier, on or off and what set it. The `skills/autopass` mod answers it with no model turn, at once even
  when typed mid-turn: while a turn runs the reply is a dim notice, otherwise the command's
  output. Without a tab's setting,
  a lane and the lanes repo's main checkout (the lead) are on (`autopass` in the repo's lanes
  config), and elsewhere `autopass = true` in
  `~/.config/dotclaude/pass.toml` turns it on (off by default). `tiers = [soft, wrap, hard]` in
  that file overrides the tiers for live tests; start the test session with its own
  `XDG_CONFIG_HOME` so the override reaches only that session.
- Nothing fires for a subagent, a `claude -p` or `--bg` session (no pane to respawn), or while
  a pass is already pending.
- `settings.json` sets `"idleCompaction": false`. Claude Code (2.1.299 and later) otherwise
  compacts a conversation of 200k or more after about 55 idle minutes, under every tier, and an
  idle session runs no hook for the watcher to speak from: 297 of 322 auto compacts from
  2026-10-14 to 2026-12-01 were these. The cost is a full uncached re-read when a session
  resumes after the prompt cache (about an hour) expires.
- When a checkout under a lanes root (a lanes config's `root`) doesn't resolve to a lane, the
  watcher writes why to `context-watch.err` and falls back to `pass.toml`, else off, as before.
  The line comes only when a tier is due, no tab flag is set and the 60 s cache of the on or off
  answer has run out, so at most one a minute per session.
- `skills/autopass` is dotclaude's first mod, on Claude Code 2.1.296's early-access mod API: it
  registers `/autopass` with `immediate`, answers `command.run`, tracks the turn from
  `prompt.submit` (Enter) through `turn.start` to `turn.complete`, and runs `hooks/autopass_toggle.py` through
  `$.process.run`, which hands the child the session's `TMUX_PANE`. If that API changes,
  `/autopass` turns into an unknown command or prints "the toggle failed"; `claude plugin
  validate skills/autopass` and `claude plugin test skills/autopass` show what broke.

PLAN.md ("PR 4: auto-pass") is the design.

## Status line

`settings.json` runs [ccstatusline](https://github.com/sirmalloc/ccstatusline) at
`$HOME/.bun/bin/ccstatusline`. `setup.sh` installs it from `tools.json` with
`bun install -g ccstatusline`. If bun is not on PATH the status line is blank but Claude Code
works fine.

`statusline/ctx-breakdown.py` adds a custom widget that splits context usage into colored
chips by category: system prompt, system tools, custom agents, memory, skills, MCP, and
messages. Claude Code only exposes lump token totals to statusline scripts, so the widget
parses the fixed-overhead categories from the most recent `/context` output stored in the
session transcript, and computes the messages figure live (total minus overhead) from the
totals piped on stdin. Run `/context` once per session to seed the split; until then the
widget shows the total with a hint. The total chip shows the token count and its percent
of the window, set off from the per-category chips by a thin divider. Its color follows the
auto-pass tiers (see Auto-pass) on the smaller of the model window and `autoCompactWindow`:
green below soft, yellow from soft, dark red from wrap-up, and bold bright red "Ctx!" from
hard (300k, 480k and 520k of a 600k window). An `A` at the end of the chip means auto-pass is
on for this tab. The widget also writes the model's window into the session's ctx file, since
no hook payload carries it, so the watcher's tiers follow a smaller window. Without
`hooks/autopass_state.py` (a copied widget) it falls back to 50%, 66% and 83% of the window,
with no `A`.

`statusline/limit-5h.py` shows the 5-hour limit (`5h: 42.0% 1h30m`, the percent used and the time
gone by in the window) only when Claude Code's statusline JSON carries `rate_limits.five_hour`. An
account with no 5-hour limit, such as a verified Ultra one, never shows it. On any other account
it is missing until a session's first response, and after a window resets until the next one.
ccstatusline's own 5-hour widgets ask the usage API when the field is missing, so they showed
`0.0%` and a timer on an account with no limit. `setup.sh` swaps the widget into an existing layout
that still has the four widgets earlier baselines shipped, side by side and unchanged. A 5h part
you changed stays as it is.

The widgets live in ccstatusline's config dir, so reinstalling or upgrading ccstatusline
never touches them. The status line is one row: the session summary that once filled lines 2 and
3 is retired, and `setup.sh` takes its two widgets out of an existing layout.

## What's deliberately not here

- **Secrets**: `~/.claude/.credentials.json`, MCP auth tokens. Re-auth per machine.
- **Plugin content**: plugin-shipped skills, commands, and hooks. Installed from their
  marketplaces.
- **Local state**: `history.jsonl`, `projects/`, memory entries, `sessions/`, caches, logs.
  Runtime artifacts, not configuration (see `.gitignore`).

## License

dotclaude is MIT licensed: see [LICENSE](LICENSE). Plugins are installed from their marketplaces
and keep their upstream licenses.

These parts come from other projects, and their license texts stay beside them:

| Part | Source | License | Text |
|---|---|---|---|
| Parable bash parser, vendored verbatim | [ldayton/Parable](https://github.com/ldayton/Parable) | MIT | `skills/delegation/scripts/vendor/LICENSE-parable` |
| Subagent policy intents, footers and rule table | [kenryu42/cc-safety-net](https://github.com/kenryu42/cc-safety-net) | MIT | `skills/delegation/LICENSE-cc-safety-net` |
| `technical-writing` literal-prose rules | [michael-denyer/pstack-claude](https://github.com/michael-denyer/pstack-claude) | MIT | `skills/technical-writing/LICENSE-pstack-claude` |
| `verify-app` skill, adapted from pstack's verification skills | [cursor/plugins](https://github.com/cursor/plugins) via [michael-denyer/pstack-claude](https://github.com/michael-denyer/pstack-claude) | MIT | `skills/verify-app/template/LICENSE-pstack-claude` |
| `quality-lens` skill | [cursor/plugins](https://github.com/cursor/plugins) | MIT | `skills/quality-lens/LICENSE-cursor` |
| `frontend-motion` skill | [emilkowalski/skills](https://github.com/emilkowalski/skills), [jakubkrehel/skills](https://github.com/jakubkrehel/skills) | MIT | `skills/frontend-motion/NOTICE`, `skills/frontend-motion/LICENSE-animate`, `skills/frontend-motion/LICENSE-better-ui` |
| `interview` skill | [23jmo/jmo-skills](https://github.com/23jmo/jmo-skills) | MIT | `skills/interview/LICENSE` |
| reveal.js, in a test fixture | [hakimel/reveal.js](https://github.com/hakimel/reveal.js) | MIT | `tests/deck_production/fixtures/geodeck/vendor/reveal/LICENSE` |
| TeX Gyre fonts, used by a deck theme (no font file ships here) | [GUST](https://www.gust.org.pl/projects/e-foundry/tex-gyre) | GUST Font License | `skills/deck-production/themes/_licences/GUST-FONT-LICENSE.txt` |
| Noto Sans CJK fonts, used by a deck theme (no font file ships here) | [notofonts/noto-cjk](https://github.com/notofonts/noto-cjk) | SIL OFL 1.1 | `skills/deck-production/themes/_licences/OFL-1.1.txt` |

Some code reimplements ideas from other projects without their text. `docs/delegation.md` lists the
sources of the delegation tooling.
