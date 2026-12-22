#!/usr/bin/env bash
# SessionStart hook (startup, resume and fork: once per session): starts the setup improver's
# weekly collector in the background, and tells the person, in a systemMessage, when a run failed,
# never finished, or none has passed for two weeks. The rules are in hooks/improver_collect.py
# (`due`), beside this script's real path; tests/setup/test_improver.py holds the cases.
#
# Silent in a scripted session (`claude -p`), which nobody watches. It never blocks a session: it
# always exits 0. But it isn't silent when it can't run, since a collector that stopped looks just
# like one that found nothing.
set -uo pipefail

cat >/dev/null 2>&1
[ "${CLAUDE_CODE_SESSION_ATTENDED:-}" = 0 ] && exit 0

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null)
if out=$(python3 -I "${src%/*}/improver_collect.py" due --hook 2>/dev/null); then
    [ -z "$out" ] || printf '%s\n' "$out"
else
    printf '{"systemMessage":"Setup improver: its session-start check cannot run, so nothing is being counted. `python3 -I ~/.claude/hooks/improver_collect.py due --hook`, outside the sandbox, shows why."}\n'
fi
exit 0
