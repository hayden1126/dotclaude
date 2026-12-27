#!/usr/bin/env bash
# PreToolUse(ExitPlanMode) hook: the research gate. A plan must carry a `## Research` section
# whose first line is a path to the saved research file or `none needed: <why>`; a missing or
# malformed one is denied every time, and a skip beside a scope trigger (a new dependency,
# endpoint, table, sign-in or permission change) is denied once. The rules and why are in
# hooks/plan_check.py; tests/setup/test_plan_check.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I for at most 4 s (the hook's own timeout is 5 s; without a timeout command, no
# limit). It FAILS OPEN but loud: any error allows the plan and is logged to
# $XDG_STATE_HOME/dotclaude/practices/errors.log, which the next session start reports. When
# python3 itself can't run the module (missing, or a syntax error), or it runs past 4 s, the shim
# tells the user so on every call.
set -uo pipefail

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || exit 0
if timeout_bin=$(command -v timeout || command -v gtimeout); then
  "$timeout_bin" 4 python3 -I "${src%/*}/plan_check.py" 2>/dev/null
else
  python3 -I "${src%/*}/plan_check.py" 2>/dev/null
fi
rc=$?
if [ "$rc" -eq 124 ]; then
  printf '{"systemMessage":"the research gate is down: its check ran past 4 s; this plan was not checked for a Research section"}\n'
elif [ "$rc" -ne 0 ]; then
  printf '{"systemMessage":"the research gate is down: python3 exited %s running plan_check.py; plans are not checked for a Research section"}\n' "$rc"
fi
exit 0
