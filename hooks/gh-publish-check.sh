#!/usr/bin/env bash
# PreToolUse(Bash) hook: a gh call that publishes text (gh pr create|edit|comment|review|merge|
# close, gh issue create|edit|comment|close, gh api) must not read a file the sandbox hides,
# must not post text that matches a private denylist, and asks before a GraphQL mutation. The
# rules and why are in hooks/gh_publish_check.py; tests/setup/test_gh_publish_check.py holds the
# cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS CLOSED for gh: if Python exits non-zero or prints output that isn't JSON,
# it denies when the command's first word (after leading whitespace and VAR=value words) is gh,
# and allows anything else.
set -uo pipefail

input=$(cat)

fallback() {
    local -a words
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd="" head="" w
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    cmd=${cmd//\\n/ }
    cmd=${cmd//\\t/ }
    cmd=${cmd//\\r/ }
    read -r -a words <<< "$cmd"
    for w in ${words[@]+"${words[@]}"}; do  # bash 3.2 (macOS) calls an empty array unbound
        [[ $w =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] && continue
        head=${w%%[;\&|()<>]*}
        break
    done
    if [[ $head == gh ]]; then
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
