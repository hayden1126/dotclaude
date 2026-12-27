#!/usr/bin/env bash
# SessionStart hook: say which delegation checks are due, and start the cheap ones in the
# background (the quick canary on a new Claude Code version, the daily audit). The logic lives
# in skills/delegation/scripts/delegation_checks.py. Fails open: it always exits 0, and it
# prints nothing unless something needs Hayden. Wired on every source: it does nothing on a clear
# or a compact, and records a source the other hooks' matchers may not list.
python3 -I "$HOME/.claude/skills/delegation/scripts/delegation-ledger" due --hook 2>/dev/null
exit 0
