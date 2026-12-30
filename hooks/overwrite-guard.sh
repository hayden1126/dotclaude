#!/usr/bin/env bash
# PreToolUse(Write|Bash) hook: denies a Write over an existing file this session has not read, or
# one that would cut a file of 1 KB or more to under a fifth of its size; denies once a Bash write
# that empties such a file (>, >|, >!, &>, >& file, tee without -a). The Write tool's own
# read-before-write check last fired in Claude Code 2.1.285. The rules and why are in
# hooks/overwrite_guard.py; tests/setup/test_overwrite_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I for at most 4 s (the hook's own timeout is 5 s). It FAILS CLOSED for overwrites:
# when the module can't run, fails, runs out of time or prints no verdict's JSON, it
# denies a Write whose target is an existing, non-empty file (or whose path it can't decode) and
# a Bash command holding a > or a tee outside the harmless forms, and passes anything else. An
# empty event names no call, so it passes. Denies and errors go to
# $XDG_STATE_HOME/dotclaude/overwrite-guard.log.
set -uo pipefail

# excluded-guard.sh says why stdin is read this way (a socket stdin, a PATH with no cat).
{ event=$(</dev/stdin); } 2>/dev/null
[ -n "$event" ] || { [ -x /bin/cat ] && event=$(/bin/cat); } || IFS= read -r -d '' event || true
[ -n "$event" ] || exit 0

# A quote inside a JSON string is escaped, so only the real tool_name key matches.
tool=""
case "$event" in
    *'"tool_name":"Bash"'* | *'"tool_name": "Bash"'*) tool=Bash ;;
    *'"tool_name":"Write"'* | *'"tool_name": "Write"'*) tool=Write ;;
esac

# value KEY: the raw JSON string of the event's KEY, quotes included; grep's status.
value() {
    printf '%s' "$event" | LC_ALL=C grep -oE "\"$1\"[[:space:]]*:[[:space:]]*\"([^\"\\\\]|\\\\.)*\""
}

# Whether the call may overwrite a file, read without python. What can't be read may.
may_overwrite() {
    local v rc=0
    if [ "$tool" = Write ]; then
        v=$(value file_path) || rc=$?
        (( rc == 1 )) && return 1   # no path: the module judges nothing either
        (( rc == 0 )) || return 0   # no grep
        v=${v%%$'\n'*}
        v=${v#*:}
        v=${v#*\"}
        v=${v%\"}
        case "$v" in
            *\\* | [!/]*) return 0 ;;   # an escape, or a relative path: not decoded here
        esac
        [ -f "$v" ] && [ -s "$v" ]
        return
    fi
    [ "$tool" = Bash ] || return 1
    v=$(value command) || rc=$?
    (( rc == 1 )) && return 1
    (( rc == 0 )) || return 0
    # overwrite_guard.py's HARMLESS forms, cut in linear time.
    v=$(printf '%s\n' "$v" | LC_ALL=C sed -E -e 's/>>[|!&]?//g' \
        -e 's/[<>]&([0-9]+|-)([ ;|&)"]|\\[nt])/\2/g' \
        -e 's/>[|!]?[[:space:]]*\/dev\/null//g' -e 's/<>//g') || return 0
    rc=0
    printf '%s\n' "$v" | LC_ALL=C grep -qE '>|([^[:alnum:]_.-]|\\.)tee([^[:alnum:]_-]|$)' || rc=$?
    (( rc != 1 ))
}

fallback() {  # fallback WHY: the module gave no verdict
    may_overwrite || exit 0
    local dir=${XDG_STATE_HOME:-${HOME:-}/.local/state}/dotclaude
    { mkdir -p "$dir" && printf '%s deny cannot-run %s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" \
        "$tool" "$1" >> "$dir/overwrite-guard.log"; } 2>/dev/null
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "overwrite-guard could not judge this call (%s), so it refuses one that may overwrite a file. Change an existing file with Edit, create a new one with Write, or append with >>. To fix the guard: hooks/overwrite-guard.sh and overwrite_guard.py in dotclaude, in a lane or worktree that is not installed, log overwrite-guard.log in the dotclaude state dir."}}\n' "$1"
    exit 0
}

# A Bash command with no > and no tee writes no file this guard judges: skip python's startup,
# which runs on every Bash call otherwise. The > forms that never truncate a file (appends, fd
# duplications, /dev/null) are cut first, as overwrite_guard.py's HARMLESS does.
# bash's ${var//...} rescans the string at each match (a 465 KB command took 67 s, 64 KB 2.2 s),
# so an event over 16 KB goes straight to python, whose cut is linear (0.02 s at 465 KB).
# bash 3.2 (a Mac's /bin/bash) grows far faster with the number of matches: an event dense with
# `>>` and `>&2` took 0.59 s at 4 KB and 36 s at 16 KB there (bash 5: 0.015 s at 16 KB), so
# below bash 5 (bash 4 is unmeasured) the cuts run only on an event of 2 KB or less.
cap=16384
[ "${BASH_VERSINFO[0]}" -lt 5 ] && cap=2048
if [ "$tool" = Bash ]; then
    [ "${#event}" -gt "$cap" ] && rest='>' || rest=${event//>>/}
    # An fd copy (>&2, >&-) only where the word ends there: `>&1.log` writes a file. In the
    # JSON the command ends at a quote and a newline or tab is \n or \t; any other backslash
    # (`>&1\.log`) is the command's own.
    for end in ' ' ';' '|' '&' ')' '"' '\n' '\t'; do
        rest=${rest//">&"[0-9-]"$end"/"$end"}
    done
    rest=${rest//>\/dev\/null/}
    rest=${rest//> \/dev\/null/}
    case "$rest" in *'>'* | *tee*) ;; *) exit 0 ;; esac
fi

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback "readlink failed"
timeout_bin=$(command -v timeout || command -v gtimeout) || fallback "no timeout command on PATH"
out=$(printf '%s' "$event" | "$timeout_bin" 4 python3 -I "${src%/*}/overwrite_guard.py" 2>/dev/null)
rc=$?
(( rc == 124 )) && fallback "it ran past 4 s"
(( rc == 0 )) || fallback "its module failed or is missing, exit $rc"
[[ -z $out ]] && exit 0
# The module prints one json.dumps line. Its shape is checked here, not by a second python3 as
# excluded-guard.sh does: that one would run past the 4 s limit.
[[ $out == '{"hookSpecificOutput": {'*'}}' ]] || fallback "its output is not a verdict"
printf '%s\n' "$out"
exit 0
