#!/usr/bin/env bash
# PreToolUse(Bash) hook: a gh call that publishes text (gh pr create|edit|comment|review|merge|
# close|reopen, gh issue create|edit|comment|close|reopen, gh api) must not read a file the sandbox hides,
# must not post text that matches a private denylist, and asks before a GraphQL mutation or a
# REST call that merges (the merge ask that was settings.json's `Bash(gh api *merge*)`). The
# rules and why are in hooks/gh_publish_check.py; tests/setup/test_gh_publish_check.py holds the
# cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS CLOSED for gh: if Python exits non-zero or prints output that isn't JSON,
# it denies when the command's text has the word gh followed later by the word pr, issue or api
# (anywhere: `cd x && gh pr edit 5` too), and allows anything else.
set -uo pipefail

# Bash reads `$(</dev/stdin)` in large blocks, but it reopens /proc/self/fd/0 on Linux, which
# fails (ENXIO) when stdin is a socket; then /bin/cat reads fd 0 itself, in blocks too. It is
# named by its absolute path, root-owned on Linux and macOS, so the hook's PATH (which may hold
# no cat) doesn't matter. With no /bin/cat a builtin read is the last resort: it goes one byte
# per syscall (about 1 s per MB). The redirect sits on the group: inside `$( )` it would turn
# off bash's fast `$(<file)` form. The event is JSON, so it holds no NUL, and read stops only
# at EOF; its non-zero status there is expected.
{ input=$(</dev/stdin); } 2>/dev/null
[ -n "$input" ] || { [ -x /bin/cat ] && input=$(/bin/cat); } || IFS= read -r -d '' input || true
# A PreToolUse(Bash) event is never empty: one that reads empty names no command to judge.
# A regex, not ${input//[[:space:]]/}: bash 3.2's substitution runs for minutes on a long
# whitespace-heavy event.
if ! [[ $input =~ [^[:space:]] ]]; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[gh-publish] The gh publish check got no hook event, so it refuses the call."}}\n'
    exit 0
fi

fallback() {
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd=""
    local gh='(^|[^[:alnum:]_.-])gh[^[:alnum:]_-](.*[^[:alnum:]_-])?(pr|issue|api)([^[:alnum:]_-]|$)'
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    cmd=${cmd//\\n/ }
    cmd=${cmd//\\t/ }
    cmd=${cmd//\\r/ }
    if [[ $cmd =~ $gh ]]; then
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[gh-publish] The gh publish check could not run, so it refuses gh calls until it can."}}\n'
    fi
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/gh_publish_check.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
