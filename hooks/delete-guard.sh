#!/usr/bin/env bash
# PreToolUse(Bash) hook: for a command run with dangerouslyDisableSandbox only, denies a delete
# (rm, rmdir, shred, unlink, find -delete) whose path uses a variable the command didn't set, a
# command substitution that would widen it if empty, the output of a command other than plain
# mktemp or a line `read` took in at its start, or a top-level or home tree, or that is relative
# after a cd into one of those. A delete inside a $(...) is judged too. Outside the sandbox
# $TMPDIR is plain /tmp, which once aimed an `rm -rf "$TMPDIR"/...` at shared /tmp. The rules
# and why are in hooks/delete_guard.py; tests/setup/test_delete_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I for at most 4 s (the hook's own timeout is 5 s). It FAILS CLOSED for deletes: when
# the module can't run, fails, runs out of time or prints no verdict's JSON, a
# sandbox-off command naming rm, rmdir, shred, unlink or -delete is denied, and anything else
# passes. An empty event names no call, so it passes. Denies and errors go to
# $XDG_STATE_HOME/dotclaude/delete-guard.log.
set -uo pipefail

# excluded-guard.sh says why stdin is read this way (a socket stdin, a PATH with no cat).
{ input=$(</dev/stdin); } 2>/dev/null
[ -n "$input" ] || { [ -x /bin/cat ] && input=$(/bin/cat); } || IFS= read -r -d '' input || true
[ -n "$input" ] || exit 0

# has RE: whether the event's text matches. Only grep's 1 says no: a missing or failing grep
# can't rule the call out, so it counts as a match.
has() {
    local rc=0
    printf '%s' "$input" | LC_ALL=C grep -qE "$1" || rc=$?
    (( rc != 1 ))
}

fallback() {  # fallback WHY: the module gave no verdict
    # The word, after the string's start, a character no longer name holds, or a JSON escape.
    local word='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*([^[:alnum:]_."\\-]|\\.|\\u[0-9a-fA-F]{4}))?(rm|rmdir|shred|unlink|-delete)([^[:alnum:]_-]|$)'
    has '"dangerouslyDisableSandbox"[[:space:]]*:[[:space:]]*true' && has "$word" || exit 0
    local dir=${XDG_STATE_HOME:-${HOME:-}/.local/state}/dotclaude
    { mkdir -p "$dir" && printf '%s deny cannot-run %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" \
        >> "$dir/delete-guard.log"; } 2>/dev/null
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "delete-guard could not judge this command (%s), so it refuses a sandbox-off command that names a delete. Run the delete sandboxed, or fix the guard: hooks/delete-guard.sh and delete_guard.py in dotclaude, in a lane or worktree that is not installed, log delete-guard.log in the dotclaude state dir."}}\n' "$1"
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback "readlink failed"
timeout_bin=$(command -v timeout || command -v gtimeout) || fallback "no timeout command on PATH"
out=$(printf '%s' "$input" | "$timeout_bin" 4 python3 -I "${src%/*}/delete_guard.py" 2>/dev/null)
rc=$?
(( rc == 124 )) && fallback "it ran past 4 s"
(( rc == 0 )) || fallback "its module failed or is missing, exit $rc"
[[ -z $out ]] && exit 0
# The module prints one json.dumps line. Its shape is checked here, not by a second python3 as
# excluded-guard.sh does: that one would run past the 4 s limit.
[[ $out == '{"hookSpecificOutput": {'*'}}' ]] || fallback "its output is not a verdict"
printf '%s\n' "$out"
exit 0
