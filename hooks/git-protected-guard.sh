#!/usr/bin/env bash
# PreToolUse(Bash) hook: refuses a sandboxed git command (switch, checkout, reset, merge, rebase,
# cherry-pick, revert, am, stash, restore, bisect, pull) that would rewrite a path the sandbox
# keeps read-only, since git would half-apply it. The rules and why are in
# hooks/git_protected_guard.py; tests/setup/test_git_protected_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS CLOSED for those subcommands: if Python exits non-zero or prints output
# that isn't JSON, it denies a command whose text has the word git followed later by one of
# them, and allows anything else. Denies are logged by the module to
# $XDG_STATE_HOME/dotclaude/git-protected-guard.log.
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
# A regex, not ${input//[[:space:]]/}: bash 3.2's substitution runs for minutes on a long
# whitespace-heavy event.
if ! [[ $input =~ [^[:space:]] ]]; then
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[git-protected] The git guard got no hook event, so it refuses the call."}}\n'
    exit 0
fi

fallback() {
    local re='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)' cmd=""
    local subs='switch|checkout|reset|merge|rebase|cherry-pick|revert|am|stash|restore|pull|bisect'
    local git="(^|[^[:alnum:]_.-])git[^[:alnum:]_-](.*[^[:alnum:]_-])?($subs)([^[:alnum:]_-]|\$)"
    # A flagged call may still run sandboxed (sandbox.allowUnsandboxedCommands false), and only
    # the module reads the settings that tell, so a flagged call goes to the user's terminal.
    local flag='"dangerouslyDisableSandbox"[[:space:]]*:[[:space:]]*true'
    local remedy="after the user's OK, rerun with the sandbox off"
    [[ $input =~ $flag ]] && remedy="ask the user to run it in their own terminal"
    [[ $input =~ $re ]] && cmd=${BASH_REMATCH[1]}
    cmd=${cmd//\\n/ }
    cmd=${cmd//\\t/ }
    cmd=${cmd//\\r/ }
    if [[ $cmd =~ $git ]]; then
        printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "[git-protected] The git guard could not run, so it refuses git commands that rewrite the tree until it can; %s."}}\n' "$remedy"
    fi
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/git_protected_guard.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
