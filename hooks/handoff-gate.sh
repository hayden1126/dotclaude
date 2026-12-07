#!/usr/bin/env bash
# PreToolUse(Bash) hook: a PR goes ready (gh pr ready), merges (gh pr merge, in a lanes repo on a
# lane's branch) or opens without --draft (gh pr create|new) only after a current handoff, in
# every spelling gh api and gh aliases give them. The rules and why are in hooks/handoff_gate.py;
# tests/setup/test_handoff_gate.py and tests/lanes/test_lane_handoff_gate.py hold the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS CLOSED: if Python exits non-zero or prints output that isn't JSON, it
# denies when the command's text (backslash-newlines, then quotes and backslashes taken out)
# has the word gh followed later by the word ready, merge, create, new or api, and allows
# anything else.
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
if ! [[ $input =~ [^[:space:]] ]]; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[handoff-gate] The handoff gate got no hook event, so it refuses the call."}}\n'
    exit 0
fi

fallback() {
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd=""
    local gh='(^|[^[:alnum:]_.-])gh[^[:alnum:]_-](.*[^[:alnum:]_-])?(ready|merge|create|new|api)([^[:alnum:]_-]|$)'
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    cmd=${cmd//'\\\n'/}  # a backslash-newline (JSON \\\n) first: zsh joins g\<newline>h into gh
    cmd=${cmd//\\n/ }
    cmd=${cmd//\\t/ }
    cmd=${cmd//\\r/ }
    cmd=${cmd//[\'\"\\]/}  # quotes and backslashes out: g''h and \gh read as gh
    if [[ $cmd =~ $gh ]]; then
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[handoff-gate] The handoff gate could not run, so it refuses PR ready, merge and create calls until it can."}}\n'
    fi
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/handoff_gate.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
