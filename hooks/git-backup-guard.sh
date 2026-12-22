#!/usr/bin/env bash
# PreToolUse(Bash) hook: refuses a git command that would lose local work held nowhere else (a
# force-deleted branch, a dropped stash, a discarded edit), naming the command that backs it up
# first, and asks when that can't be told. The rules and why are in hooks/git_backup_guard.py;
# tests/setup/test_git_backup_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. When Python exits non-zero or prints output that isn't JSON, it asks for a command
# whose text has one of the lossy forms, and allows the rest.
set -uo pipefail

# As push-guard.sh reads it: a builtin read of fd 0, by bytes, to the end.
input=''
LC_ALL=C IFS= read -r -d '' input || true
if ! [[ $input =~ [^[:space:]] ]]; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[git-backup] The git backup guard got no hook event, so it refuses the call."}}\n'
    exit 0
fi

fallback() {
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd="" rc=0
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    cmd=${cmd//\\[bfnrt]/ }
    # grep, not [[ =~ ]]: bash's matcher backtracks on the `.*`. Only its 1 (no match) passes.
    printf '%s\n' "$cmd" | LC_ALL=C grep -qE \
        -e '(^|[^[:alnum:]_.-])git .*(branch|tag) .*(-[[:alpha:]]*[DfMC]|--delete|--force)' \
        -e '(^|[^[:alnum:]_.-])git .*tag .*-[[:alpha:]]*d' \
        -e '(^|[^[:alnum:]_.-])git .*stash .*(drop|clear)' \
        -e '(^|[^[:alnum:]_.-])git .*update-ref .*(-d|--stdin)' \
        -e '(^|[^[:alnum:]_.-])git .*worktree .*(remove .*-(f|-force)|add .*-B)' \
        -e '(^|[^[:alnum:]_.-])git .*(checkout|switch) .*(-[[:alpha:]]*[fBC]|--force|--discard|-- )' \
        -e '(^|[^[:alnum:]_.-])git .*checkout +(\.|:|[^ -][^ ]*/( |$)|[^ -][^ ]* +[^ -&|;])' \
        -e '(^|[^[:alnum:]_.-])git .*restore ' || rc=$?
    if (( rc != 1 )); then
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "[git-backup] The git backup guard could not run, so a git command that may lose local work asks until it can."}}\n'
    fi
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/git_backup_guard.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
