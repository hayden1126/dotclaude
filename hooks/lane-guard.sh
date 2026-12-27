#!/usr/bin/env bash
# PreToolUse(Edit|Write|MultiEdit) hook for lanes (skills/lanes): denies a write to another
# lane's .lane/ record or to the CLI's data under <common-dir>/lanes/, and relative identity
# ("another session", "this session") in any lane record or in a lanes repo's root STATUS.md.
# A repo with no lanes is untouched. The rules are in hooks/lane_guard.py; tests/lanes holds the
# cases.
#
# This shim passes the event on stdin to the module beside this script's real path, run by
# python3 -I for at most 4 s (the hook's own timeout is 5 s). It FAILS CLOSED for lane files:
# when the module can't run, fails (git missing or failing included), runs out of time or prints
# no verdict's JSON, it denies a write to one of those three places in a repo with lanes,
# found without git or python, and passes every other edit. An empty event names no call, so it
# passes. Denies and errors go to $XDG_STATE_HOME/dotclaude/lane-guard.log.
set -uo pipefail

# excluded-guard.sh says why stdin is read this way (a socket stdin, a PATH with no cat).
{ input=$(</dev/stdin); } 2>/dev/null
[ -n "$input" ] || { [ -x /bin/cat ] && input=$(/bin/cat); } || IFS= read -r -d '' input || true
[ -n "$input" ] || exit 0

# value KEY: sets v to the raw JSON string of the event's KEY; grep's status.
value() {
    local rc=0
    v=$(printf '%s' "$input" |
        LC_ALL=C grep -oE "\"$1\"[[:space:]]*:[[:space:]]*\"([^\"\\\\]|\\\\.)*\"") || rc=$?
    v=${v%%$'\n'*}
    v=${v#*:}
    v=${v#*\"}
    v=${v%\"}
    return "$rc"
}

# named TEXT: whether it names a lane file, by its text alone.
named() {
    case "$1" in .lane/* | */.lane/* | */lanes/* | STATUS.md* | */STATUS.md*) return 0 ;; esac
    return 1
}

# guarded PATH: whether an absolute path is a lane file of a repo with lanes. The repo is the
# nearest dir above holding .git; a worktree's .git file names <common-dir>/worktrees/<id>. A git
# dir itself (HEAD and objects) counts too: a submodule's or a separate one isn't named .git.
guarded() {
    local p=$1 d=${1%/*} common="" real line=""
    while :; do
        if [ -f "$d/HEAD" ] && [ -d "$d/objects" ]; then
            common=$d
            break
        elif [ -d "$d/.git" ]; then
            common=$d/.git
            break
        elif [ -f "$d/.git" ]; then
            { IFS= read -r line < "$d/.git"; } 2>/dev/null
            case "$line" in
                'gitdir: '*) common=${line#gitdir: } ;;
                *) named "$p"; return ;;   # unreadable: judged by the path's text
            esac
            case "$common" in /*) ;; *) common=$d/$common ;; esac
            common=${common%/worktrees/*}
            break
        fi
        [ -n "$d" ] || return 1
        d=${d%/*}
    done
    [ -d "$common/lanes" ] || return 1
    real=$(cd "$common" 2>/dev/null && pwd -P) || real=$common
    case "$p" in
        */.lane/?* | "$common"/lanes/* | "$real"/lanes/* | "$d"/STATUS.md) return 0 ;;
    esac
    return 1
}

# Whether the write is to a lane file, read without git or python.
lane_file() {
    local v rc=0 path d rest=""
    value file_path || rc=$?
    (( rc == 1 )) && return 1   # no path: the module judges nothing either
    if (( rc != 0 )); then      # no grep: the event's whole text, so a link to one is missed
        case "$input" in */.lane/* | */lanes/* | *STATUS.md*) return 0 ;; esac
        return 1
    fi
    path=$v
    case "$path" in
        *\\*) named "$path"; return ;;   # a JSON escape, not decoded here
        /*) ;;
        *)
            value cwd || v=$PWD
            case "$v" in /*) ;; *) named "$path"; return ;; esac
            case "$v" in *\\*) named "$path"; return ;; esac
            path=$v/$path ;;
    esac
    guarded "$path" && return 0   # as given: a write through `.lane -> ..` has no .lane left
    d=$(readlink -f "$path" 2>/dev/null) || {
        [ -L "$path" ] && return 0   # a link nothing here can follow may name a lane file
        # readlink -f needs the parent dir to exist: resolve the nearest one that does.
        d=${path%/*}
        rest=/${path##*/}
        while [ -n "$d" ] && [ ! -d "$d" ]; do
            rest=/${d##*/}$rest
            d=${d%/*}
        done
        d=$(cd "${d:-/}" 2>/dev/null && pwd -P) || return 1
        d=${d%/}$rest
    }
    guarded "$d"
}

fallback() {  # fallback WHY: the module gave no verdict
    lane_file || exit 0
    local dir=${XDG_STATE_HOME:-${HOME:-}/.local/state}/dotclaude
    { mkdir -p "$dir" && printf '%s deny cannot-run %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" \
        >> "$dir/lane-guard.log"; } 2>/dev/null
    printf '{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "lane-guard could not judge this write (%s), so it refuses edits to lane records, lanes data and the root STATUS.md. `lane note` still writes your own record. To fix the guard: hooks/lane-guard.sh and lane_guard.py in dotclaude, in a lane or worktree that is not installed, log lane-guard.log in the dotclaude state dir."}}\n' "$1"
    exit 0
}

src=$(readlink -f "${BASH_SOURCE[0]}" 2>/dev/null) || fallback "readlink failed"
timeout_bin=$(command -v timeout || command -v gtimeout) || fallback "no timeout command on PATH"
out=$(printf '%s' "$input" | "$timeout_bin" 4 python3 -I "${src%/*}/lane_guard.py" 2>/dev/null)
rc=$?
(( rc == 124 )) && fallback "it ran past 4 s"
(( rc == 0 )) || fallback "its module failed or is missing, exit $rc"
[[ -z $out ]] && exit 0
# The module prints one json.dumps line. Its shape is checked here, not by a second python3 as
# excluded-guard.sh does: that one would run past the 4 s limit.
[[ $out == '{"hookSpecificOutput": {'*'}}' ]] || fallback "its output is not a verdict"
printf '%s\n' "$out"
exit 0
