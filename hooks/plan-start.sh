#!/usr/bin/env bash
# The hooks that start a lane's plan without Hayden's click, and ask him before an outside write
# while such a plan runs. The argument is the role: form (PreToolUse, ExitPlanMode), start
# (PermissionRequest, ExitPlanMode), note (PostToolUse, ExitPlanMode) or gate (PreToolUse, Bash,
# Monitor, Agent and the connector and publishing tools). The rules and why are in hooks/plan_start.py;
# tests/setup/test_plan_start.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. When Python exits non-zero or prints output that isn't JSON, gate FAILS CLOSED to an
# ask, and the others print nothing: the plan dialog stays, and no note is shown.
set -uo pipefail

role=${1:-}
case $role in
    form | start | note | gate) ;;
    *) exit 1 ;;  # settings.json's own fallback asks for the gate
esac

# The gate runs on every Bash call, so what it may use has a limit: past 1 GB Python stops with an
# error, which is a failure like any other. macOS knows no such limit.
ulimit -v 1048576 2>/dev/null || true

fail() {
    [[ $role == gate ]] && printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "[plan-start] The outside-write gate could not run, so a call that may write outside this PC asks until it can."}}\n'
    exit 0
}

# As push-guard.sh reads it: a builtin read of fd 0, by bytes, to the end.
input=''
LC_ALL=C IFS= read -r -d '' input || true
[[ $input =~ [^[:space:]] ]] || fail
src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fail
out=$(printf '%s' "$input" | python3 -I "${src%/*}/plan_start.py" "$role" 2>/dev/null) || fail
# The gate answers `{}` for a call that passes, so its silence means that it didn't run.
[[ -z $out ]] && { [[ $role == gate ]] && fail; exit 0; }
[[ $out == '{}' ]] && { printf '{}\n'; exit 0; }
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fail
printf '%s\n' "$out"
exit 0
