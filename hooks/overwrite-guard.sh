#!/usr/bin/env bash
# PreToolUse(Write|Bash) hook: denies a Write over an existing file this session has not read, or
# one that would cut a file of 1 KB or more to under a fifth of its size; denies once a Bash write
# that empties such a file (>, >|, >!, &>, >& file, tee without -a). The Write tool's own
# read-before-write check last fired in Claude Code 2.1.285. The rules and why are in
# hooks/overwrite_guard.py; tests/setup/test_overwrite_guard.py holds the cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I. It FAILS OPEN: a missing python3 or module, or any error, allows the call (errors
# and denies go to $XDG_STATE_HOME/dotclaude/overwrite-guard.log).
set -uo pipefail

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || exit 0
event=$(cat)
# A Bash command with no > and no tee writes no file this guard judges: skip python's startup,
# which runs on every Bash call otherwise. The > forms that never truncate a file (appends, fd
# duplications, /dev/null) are cut first, as overwrite_guard.py's HARMLESS does. A quote inside
# a JSON string is escaped, so only the real tool_name key matches.
# bash's ${var//...} rescans the string at each match (a 465 KB command took 67 s, 64 KB 2.2 s),
# so an event over 16 KB goes straight to python, whose cut is linear (0.02 s at 465 KB).
# bash 3.2 (a Mac's /bin/bash) grows far faster with the number of matches: an event dense with
# `>>` and `>&2` took 0.59 s at 4 KB and 36 s at 16 KB there (bash 5: 0.015 s at 16 KB), so
# below bash 5 (bash 4 is unmeasured) the cuts run only on an event of 2 KB or less.
cap=16384
[ "${BASH_VERSINFO[0]}" -lt 5 ] && cap=2048
case "$event" in
    *'"tool_name":"Bash"'* | *'"tool_name": "Bash"'*)
        [ "${#event}" -gt "$cap" ] && rest='>' || rest=${event//>>/}
        # An fd copy (>&2, >&-) only where the word ends there: `>&1.log` writes a file. In the
        # JSON the command ends at a quote and a newline or tab is \n or \t; any other backslash
        # (`>&1\.log`) is the command's own.
        for end in ' ' ';' '|' '&' ')' '"' '\n' '\t'; do
            rest=${rest//">&"[0-9-]"$end"/"$end"}
        done
        rest=${rest//>\/dev\/null/}
        rest=${rest//> \/dev\/null/}
        case "$rest" in *'>'* | *tee*) ;; *) exit 0 ;; esac ;;
esac
printf '%s' "$event" | python3 -I "${src%/*}/overwrite_guard.py" 2>/dev/null
exit 0
