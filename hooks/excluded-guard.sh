#!/usr/bin/env bash
# PreToolUse(Bash) hook: a command that runs outside the sandbox (one matching
# sandbox.excludedCommands) must not act on anything a sandboxed session can write. For a match it
# checks the git config the cwd resolves to, the PATH the head resolves through, and that claude
# and codex run from the project root. The rules and why are in hooks/excluded_guard.py;
# tests/setup/test_excluded_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS CLOSED for excluded heads: if Python exits non-zero or prints output that
# isn't JSON, it denies when the command's first word (after leading whitespace and VAR=value
# words) is an excluded head, and allows anything else. Denies are logged by the module to
# $XDG_STATE_HOME/dotclaude/excluded-guard.log.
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
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "excluded-guard got no hook event, so it refuses the call."}}\n'
    exit 0
fi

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
    case $head in
        git|gh|lane|claude|codex|codex-delegate|delegation-ledger|pass-respawn|ed-pull|tmux|powershell.exe|cmd.exe)
            printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "excluded-guard could not run, so it refuses the excluded command `%s` until it can."}}\n' "$head"
            ;;
    esac
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback
out=$(printf '%s' "$input" | python3 -I "${src%/*}/excluded_guard.py" 2>/dev/null) || fallback
[[ -z $out ]] && exit 0
printf '%s' "$out" | python3 -I -c 'import json, sys; json.loads(sys.stdin.read())' \
    >/dev/null 2>&1 || fallback
printf '%s\n' "$out"
exit 0
