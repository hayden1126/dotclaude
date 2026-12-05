# handoff-gate writer notes (the parent removes this file)

## Choices where the spec was silent
- Prefilter: the settings grep matches the word `gh` in the raw JSON `"command"` string (either
  separator shape, after a JSON escape such as `\n`), not `gh ... (pr|issue|api)` as gh-publish
  does: an alias call (`gh shipit 5`) names no `pr`. So Python starts for every command that names
  the word gh, and judge returns at once for one with no gated call.
- A missing or timed-out shim blocks every call the prefilter passes (any gh call), as the
  gh-publish entry does for its own prefilter. The shim's own fallback (Python broken or printing
  non-JSON) denies only text with the word gh followed later by ready, merge, create, new or api.
- An unexpected exception inside judge denies only when the command's text names gh plus one of
  ready, merge, create, new or api (the shim's fallback rule); otherwise it allows. A gh failure,
  a timeout, an unreadable file or an unparsable call that names those words always denies.
- Repo resolution is a narrow equivalent of practices' `base_repo_name`, written here (git config
  read through `git config --get-regexp`), not practices loaded by path: practices is 4,000 lines
  and its import has side effects (logging, state). The order matches: a `gh-resolved` remote,
  then upstream, github, origin.
- `GH_REPO` is read from the call's own prefix (`GH_REPO=o/r gh ...`), then from the hook's
  environment.
- `gh pr create --dry-run` and `--help` on any gated form pass. `gh pr create --web` is gated.
- A boolean flag with a value (`--draft=false`, `--undo=0`) is read as pflag's ParseBool reads
  it; a value it can't read counts as false, so the stricter reading wins.
- An unknown flag on a gated form refuses: it might take a value and move the selector.
- A GraphQL `createPullRequest` without `draft: true` always refuses and points to
  `gh pr create`: its head and repo come from node ids, which this gate doesn't resolve.
- GraphQL ready, merge, auto-merge and enqueue resolve the PR from a literal node id
  (`PR_...` or the old base64 `MDExOlB1bGxSZXF1ZXN0...` form) anywhere in the query, fields or
  input, through `gh api graphql` (node lookup). No literal id refuses, pointing to `gh pr`.
- REST create's `draft=true` counts from `-F` or `-f`, and from `--input` JSON.
- For the plain rule, handoff-check gets `CLAUDE_CODE_SESSION_ID` (the event's session id) only
  when the target worktree is the session's own checkout; for another worktree it finds the
  newest session there, as it does when run bare.
- The lane rule checks every `lane ls --json` row whose `branch` or `registered_branch` is the
  head branch.
- The fork rule runs after either rule, for ready and create. For create its local diff is
  `<remote>/<base>...refs/heads/<head>`, where `<remote>` is the remote that points at the base
  repo and `<base>` is `--base` or the repo's default branch; a missing remote-tracking ref
  refuses with "fetch first".
- A missing STATUS.md names `cp ~/.claude/templates/STATUS.md <toplevel>/STATUS.md`, and for a
  fork PR also the `info/exclude` line (in the common git dir).
- `local_denies(event)` covers `gh pr ready|merge|create` with no selector or a branch selector:
  it parses, finds the worktree and the lane from local records (lane.json plus `git worktree
  list`), and runs handoff-check. It also refuses an unreachable `--repo`, a branch no worktree
  holds and a missing STATUS.md. It skips aliases (gh alias list), `gh api`, handoff_why, the HEAD
  check and the fork rule. Any exception returns None (the full gate fails closed on its own).

## Known limits
- An upstream repo that tracks its own STATUS.md can't take a fork PR through this gate: the
  fork rule refuses any PR that changes STATUS.md, and handoff-check needs one in the checkout.
- REST merge detection is a local check (`rest_segments`, `rest_actions`). Swap for
  gh_publish_check's api_method/endpoint_paths/merge_path once gh-merge-ask merges.
- `gh alias list`'s output format was not measured here (the sandbox hides gh's config, and no
  gh may run in this task). The parser reads `name: expansion` lines with YAML single or double
  quoted values; a line it can't read makes that alias refuse when used.
- With no selector, the PR is the cwd's current branch's by name; gh itself also follows the
  branch's push and merge config.
- The fork rule reads `gh pr view --json files`, which may stop short on a very large PR.
- lane.json's `path` (sandbox-writable) names the lane checkout handoff-check runs in.
- Merges outside gh (the web UI, a push to the base) and curl with a token aren't seen.
- A `!` line runs no hook, so `! gh pr ready` bypasses (Hayden's escape, by design).
