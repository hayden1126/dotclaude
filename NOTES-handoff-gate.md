# handoff-gate writer notes (the parent removes this file)

## Choices where the spec was silent
- Prefilter: the settings grep matches the word gh in the raw JSON `"command"` string (either
  separator shape, after a JSON escape such as `\n`), with quotes and backslashes allowed between
  its letters (`g''h`, `g""h`, `g\h`). It doesn't use `gh ... (pr|issue|api)` as gh-publish does:
  an alias call (`gh shipit 5`) names no `pr`. So Python starts for every command that names the
  word gh, and judge returns at once for one with no gated call.
- A missing or timed-out shim blocks every call the prefilter passes (any gh call), as the
  gh-publish entry does for its own prefilter. The shim's own fallback (Python broken or printing
  non-JSON) denies only text that, with quotes and backslashes taken out, has the word gh followed
  later by ready, merge, create, new or api.
- An unexpected exception inside judge denies only when the command's text names gh plus one of
  ready, merge, create, new or api (the shim's fallback rule); otherwise it allows. A gh failure,
  a timeout, an unreadable file or an unparsable call that names those words always denies.
- Repo resolution is a narrow equivalent of practices' `base_repo_name`, written here (git config
  read through `git config --get-regexp`), not practices loaded by path: practices is 4,000 lines
  and its import has side effects (logging, state). The order matches: a `gh-resolved` remote,
  then upstream, github, origin.
- GH_REPO comes from the call's own prefix (`GH_REPO=o/r gh ...`), else from an assignment or
  `export`/`declare`/`typeset`/`local`/`readonly` anywhere in the command or its literal
  `bash -c` scripts (two different values refuse), else from the hook's environment. Position
  isn't tracked: an assignment after the call counts too.
- Lanes-ness is by the PR's repo, not the cwd: every lanes config in the state dir
  (`<state>/lanes/*.toml`) is read for its `# repo: <common dir>` line, which must hash to the
  config's own name (lanelib.Repo.key). A repo whose `<common>/config` has a remote pointing at
  the PR's repo is a lanes home; its `lane ls --json` runs from its main checkout. A config that
  can't be read or names no repo refuses every gated call ("can't tell"); one whose common dir is
  gone is skipped.
- lanelib runs no git here: the homes come from the config scan, and lanelib.Repo is built from
  the common dir. Every git the gate runs uses child_env (the hook's GIT_* never reach it).
- A lane record `lane ls` leaves out (lanelib's `rejected`, twins included) refuses ready, merge
  and create in that repo, naming up to three records.
- Indirect spellings refuse when the command's text, quotes and backslashes out, names gh plus a
  gated verb: a launcher (eval, xargs, parallel, watch, find, su, script, flock, setsid,
  unbuffer, ssh, busybox, nsenter, chroot, systemd-run), or a bash/sh/zsh whose script
  bash_words can't read (one with an expansion, or one on stdin). A command word built by an
  expansion (`$GH`) refuses when its own arguments hold `pr ready|merge|create|new` or `api`.
- A flag before gh's command word (other than -R/--repo) refuses when the call names a gated
  verb: gh hands it on to the command (`gh -X PUT api ...`).
- `gh pr create --dry-run` and `--help` on any gated form pass. `gh pr create --web` is gated.
- A boolean flag with a value (`--draft=false`, `--undo=0`) is read as pflag's ParseBool reads
  it; a value it can't read counts as false, so the stricter reading wins.
- An unknown flag on a gated form refuses: it might take a value and move the selector.
- A GraphQL `createPullRequest` always refuses, pointing to `gh pr create --draft`.
- Any endpoint whose path (host, query and fragment dropped, percent-decoded, casefolded, a
  leading api/v3 dropped) is or ends in `graphql` is GraphQL, whatever the method.
- GraphQL ready, merge, auto-merge and enqueue: once one is found, the call refuses if any part
  can't be read (a file read refused, stdin, any shell expansion or backtick in the command
  outside single quotes, a substitution in the call). Each `pullRequestId:` must be a literal or a
  `$var` bound to a literal by a -f/-F field or `--input`'s `variables`; fewer pullRequestId
  arguments than mutations refuses. Every literal PR node id anywhere in the call is looked up
  and judged under each mutation kind the call holds; any failing one refuses.
- A non-GET call on an endpoint this doesn't classify refuses when its fields or input hold a
  gated mutation name.
- REST: a non-GET whose segments (after `repos/<o>/<r>` or `repositories/<id>`) hold `pulls`, a
  number, then a segment starting `merge` is a merge; a non-GET ending in `pulls` is a create.
  `repositories/<id>` is named through `gh api repositories/<id>`. Create's draft counts only
  from a field named exactly `draft` with the value `true` (-f or -F) or `--input`'s top-level
  `"draft": true`; its head only from a `head` field or `--input`'s top-level `head`. A non-GET
  endpoint holding a placeholder gh fills itself other than `{owner}`/`{repo}` (also
  `:owner`/`:repo`) refuses; an endpoint built by an expansion refuses unless the method is GET.
- Plain rule: a tracked STATUS.md with uncommitted changes (`git diff HEAD`, index included)
  refuses ready and create: "commit STATUS.md, then push".
- For the plain rule, handoff-check gets `CLAUDE_CODE_SESSION_ID` (the event's session id) only
  when the target worktree is the session's own checkout; for another worktree it finds the
  newest session there, as it does when run bare.
- The lane rule checks every `lane ls --json` row whose `branch` or `registered_branch` is the
  head branch. With the PR's repo a lanes home but no lane's branch, the plain rule runs in the
  cwd's checkout.
- The fork rule runs after either rule, for ready and create. For create its local diff is
  `<remote>/<base>...refs/heads/<head>`, where `<remote>` is the remote that points at the base
  repo and `<base>` is `--base` or the repo's default branch; a missing remote-tracking ref
  refuses with "fetch first".
- A missing STATUS.md names `cp ~/.claude/templates/STATUS.md <toplevel>/STATUS.md`, and for a
  fork PR also the `info/exclude` line (in the common git dir).
- `local_denies(event)` covers `gh pr ready|merge|create` with no selector or a branch selector:
  it parses, finds the lanes homes and lanes from local records (the configs, lane.json, `git
  worktree list`), and runs handoff-check. It also refuses an unreachable `--repo`, left-out lane
  records, a branch no worktree holds, a missing STATUS.md and uncommitted STATUS.md edits. It
  skips aliases (gh alias list), `gh api`, handoff_why, the HEAD check and the fork rule. Any
  exception (a Refuse included) returns None: the full gate fails closed on its own.

## Known limits
- An upstream repo that tracks its own STATUS.md can't take a fork PR through this gate: the
  fork rule refuses any PR that changes STATUS.md, and handoff-check needs one in the checkout.
- REST merge detection is a local check (`endpoint_segments`, `api_actions`). Swap for
  gh_publish_check's api_method/endpoint_paths/merge_path once gh-merge-ask merges.
- `gh alias list`'s output format was not measured here (the sandbox hides gh's config, and no
  gh may run in this task). The parser reads `name: expansion` lines with YAML single or double
  quoted values; a line it can't read makes that alias refuse when used.
- A command whose text never names the word gh (a `$GH` set in the environment, not in the
  command) passes both prefilters unseen.
- The GraphQL unreadable-part test is command-wide: any `$` expansion anywhere in the command
  refuses a GraphQL PR mutation in it, even one unrelated to the call.
- With no selector, the PR is the cwd's current branch's by name; gh itself also follows the
  branch's push and merge config.
- The fork rule reads `gh pr view --json files`, which may stop short on a very large PR.
- lane.json's `path` (sandbox-writable) names the lane checkout handoff-check runs in.
- Lanes homes read only `<common>/config` for remotes (no includes, no config.worktree).
- Merges outside gh (the web UI, a push to the base) and curl with a token aren't seen.
- A `!` line runs no hook, so `! gh pr ready` bypasses (Hayden's escape, by design).
