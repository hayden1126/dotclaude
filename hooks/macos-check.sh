#!/usr/bin/env bash
# SessionStart hook, macOS only; prints nothing elsewhere. Its stdout goes into the model's
# context:
# - Always, one line on a sandbox limit no setting lifts: Claude Code's macOS sandbox denies
#   writes to any .vscode directory at any depth, so a package install that unpacks one fails
#   with EPERM. An install doesn't belong outside the sandbox (sandboxed Bash can rewrite
#   package.json, so it would run code Claude wrote), so it goes to the user's terminal.
# - A warning when the PATH this session started with lacks Homebrew's tools: python3 3.12 or
#   newer, bash 5 or newer (the bash running this script, since settings.json starts it as
#   `bash ...`), and timeout or gtimeout. A claude started outside a Homebrew shell (from the
#   GUI, say) gets Apple's python 3.9 and bash 3.2: the subagent policy, the Agent spawn guard and
#   the guards that fail closed then block, and other hooks skip without a word. setup.sh checks
#   the same at install.
# FAILS OPEN: always exits 0. Runs under Apple's bash 3.2 too, so it keeps to 3.2 syntax.
# tests/setup/test_macos_check.py holds the cases.

[ "$(uname -s)" = Darwin ] || exit 0

echo "macOS: Claude Code's sandbox denies writes to any .vscode directory at any depth, so a package install (npm, pnpm, yarn, bun) that unpacks one fails with EPERM. Ask the user to run that install in their terminal; never retry it outside the sandbox."

missing=""
found=$(python3 -I -c 'import sys; print("%d.%d.%d" % sys.version_info[:3]); sys.exit(sys.version_info < (3, 12))' 2>/dev/null) ||
  missing="$missing, python3 ${found:-none} (needs 3.12 or newer)"
[ "${BASH_VERSINFO[0]:-0}" -ge 5 ] || missing="$missing, bash ${BASH_VERSION:-unknown} (needs 5 or newer)"
command -v timeout >/dev/null 2>&1 || command -v gtimeout >/dev/null 2>&1 ||
  missing="$missing, no timeout or gtimeout"
if [ -n "$missing" ]; then
  echo "macOS: this session's PATH lacks Homebrew's tools (${missing#, }), so the subagent policy, the Agent spawn guard and the guards on git, gh, deletes, overwrites and lane files block what they cover, and other hooks skip silently. Tell the user to run brew install bash python coreutils if needed and restart claude from a shell whose PATH lists Homebrew's bin first."
fi
exit 0
