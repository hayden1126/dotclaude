#!/usr/bin/env bash
# PreToolUse(Bash) hook: in a repo opted in with `lane init --push-ok`, the standing push OKs (a
# private repo's lead branch from the main checkout, a shared lane's own lane/<id> branch from
# that lane) hold only for a plain `git push origin <branch>` that passes the checks; any other
# push from those places asks, and a private denylist hit in a public repo's pushed range is
# refused. From any checkout of any repo, a push it can read, to a repo that isn't private, is
# refused when a commit's author or committer address is one git made up from a hostname or it
# takes the lead branch's unpushed commits along (that branch under its own name asks), and asks,
# saying where, on a denylist hit. The rules and why are in hooks/push_guard.py;
# tests/setup/test_push_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I, only when the event's text holds both words git and push. It FAILS CLOSED: if
# Python exits non-zero or prints output that isn't JSON, it asks when the command's text has
# the word git followed later by the word push (`cd x && git push` too) or the word git-push,
# and allows the rest. An empty event is refused, as excluded-guard.sh and gh-publish-check.sh
# refuse one.
set -uo pipefail

# A builtin read, not cat: the hook's PATH may hold no cat (a Mac keeps it in /bin only). read
# on fd 0, not $(</dev/stdin): opening /dev/stdin by path fails (ENXIO) when stdin is a socket.
# -d '' reads to the end, since a JSON event holds no raw NUL (JSON writes it \u0000): read's
# 0 means it stopped at one, hiding the rest, so that denies. A failed read leaves the variable
# as it was, hence the reset: it then reads as empty and denies below. LC_ALL=C reads bytes: in
# a UTF-8 locale bash's read takes the byte after a lead byte as part of the character, so a
# NUL there was no delimiter and the rest of the command was dropped unseen.
input=''
if LC_ALL=C IFS= read -r -d '' input; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[push-guard] The hook event holds a NUL byte, which no JSON event has, so the push guard refuses the call."}}\n'
    exit 0
fi
# A PreToolUse(Bash) event is never empty: one that reads empty names no command to judge.
# A regex, not ${input//[[:space:]]/}: bash 3.2's substitution runs for minutes on a long
# whitespace-heavy event.
if ! [[ $input =~ [^[:space:]] ]]; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[push-guard] The push guard got no hook event, so it refuses the call."}}\n'
    exit 0
fi
[[ $input == *git* && $input == *push* ]] || exit 0

fallback() {
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd=""
    local push='(^|[^[:alnum:]_.-])git([^[:alnum:]_-].*[^[:alnum:]_-]|[^[:alnum:]_-]|-)push([^[:alnum:]_-]|$)'
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    # every JSON escape of a control character reads as space, as the module reads the raw
    # character: \n \t \r, and \f \b \u000b, whose last letter would glue git to push
    cmd=${cmd//\\[bfnrt]/ }
    cmd=${cmd//\\u[0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]/ }
    # grep -E, not [[ =~ ]]: bash's matcher backtracks on the `.*`, 6 s at 64 KiB. Only grep's
    # 1 (no match) passes: a missing or failing grep (127, 2) asks, as a match does.
    local rc=0
    printf '%s\n' "$cmd" | LC_ALL=C grep -qE "$push" || rc=$?
    if (( rc != 1 )); then
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "[push-guard] The push guard could not run, so every git push asks until it can."}}\n'
    fi
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/push_guard.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
