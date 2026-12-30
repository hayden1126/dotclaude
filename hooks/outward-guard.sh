#!/usr/bin/env bash
# PreToolUse(Bash) hook: asks before a command whose effect leaves this machine (a deploy, a write
# to a remote database) and refuses one that publishes a package or runs a password manager's
# command line tool. The rules and why are in hooks/outward_guard.py;
# tests/setup/test_outward_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. settings.json starts it only for a command that names one of the tools, so it FAILS
# CLOSED to an ask for each it gets: if Python exits non-zero or prints output that isn't JSON.
set -uo pipefail

ask() {
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "[outward] The outward guard could not run, so a command naming a tool that deploys, publishes, writes to a live database or reads a password manager asks until it can."}}\n'
    exit 0
}

# As push-guard.sh reads it: a builtin read of fd 0, by bytes, to the end.
input=''
LC_ALL=C IFS= read -r -d '' input || true
[[ $input =~ [^[:space:]] ]] || ask
src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || ask
out=$(printf '%s' "$input" | python3 -I "${src%/*}/outward_guard.py" 2>/dev/null) || ask
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || ask
printf '%s\n' "$out"
exit 0
