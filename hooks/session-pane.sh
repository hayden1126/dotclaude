#!/usr/bin/env bash
# Sourced by tmux-state.sh, stop-ring.sh and notify.sh (not a hook itself): where a Claude
# session is shown, so its tmux state lands on the right window and only sessions a person sees
# ring. tests/setup/test_tmux_hooks.py holds the cases.
#
# What a hook's env says (probed on 2.1.289):
#   a tab                    CLAUDE_CODE_SESSION_ATTENDED=1, its own TMUX_PANE
#   a `claude -p` run        ATTENDED=0, and the TMUX_PANE of whatever started it (the
#                            delegation canary starts one from a tab)
#   a background session     ATTENDED=0, CLAUDE_JOB_DIR set, no TMUX_PANE (`claude daemon` hosts
#                            it; CLAUDE_CODE_SESSION_KIND=bg is in its process env, not the hook's)
# So ATTENDED=0 means no tab and no sound, with one exception. A background session's process
# ancestry can't find its tab (one shared daemon hosts them all, so it reaches whichever client
# started the daemon), so tmux/tmux-claude-status maps it by directory instead: the one client
# pane in the session's cwd. It writes $XDG_STATE_HOME/dotclaude/tabs ("<session id> <pane>
# <window>" lines after a "server <pid>" line), and a background session found there counts as
# that tab. The lookup keys on the event's session_id, not the env: a `claude -p` run from a
# background session's Bash inherits its CLAUDE_JOB_DIR (it's in the process env) and may inherit
# its CLAUDE_CODE_SESSION_ID, but its events carry its own id. A map older than 90 s is ignored:
# the script rewrites it at least every 60 s while tmux is attached and background sessions run,
# so an old one means nobody is looking (tmux exited or detached). The hooks don't check the
# map's server line (that would cost a tmux call per hook), so after a tmux restart inside those
# 90 s an old pane id can name the wrong tab until the script's first run remaps.

# Print the event's session_id. Arg: the hook's event JSON. The top-level key comes first; an
# escaped one inside a string value (\"session_id\") can't match.
event_session_id() {
  local re='"session_id" *: *"([^"]+)"'
  [[ "${1:-}" =~ $re ]] && printf '%s' "${BASH_REMATCH[1]}"
}

# Print the pane id this session is shown in, or nothing. Arg: the hook's event JSON.
session_pane() {
  if [ "${CLAUDE_CODE_SESSION_ATTENDED:-}" != 0 ]; then
    printf '%s' "${TMUX_PANE:-}"
    return
  fi
  [ -n "${CLAUDE_JOB_DIR:-}" ] || return 0
  local tabs="${XDG_STATE_HOME:-$HOME/.local/state}/dotclaude/tabs" event_sid sid pane age
  event_sid=$(event_session_id "${1:-}")
  [ -n "$event_sid" ] || return 0
  age=$(( $(date +%s) - $(stat -c %Y "$tabs" 2>/dev/null || stat -f %m "$tabs" 2>/dev/null ||
                          echo 0) ))  # GNU stat, then BSD's (macOS)
  [ "$age" -lt 90 ] || return 0
  { while read -r sid pane _; do
      if [ "$sid" = "$event_sid" ] && [ -n "$pane" ]; then
        printf '%s' "$pane"
        return
      fi
    done < "$tabs"; } 2>/dev/null
}

# True when a person sees this session: a tab, a plain terminal, or a mapped background session.
# Arg: the pane session_pane printed.
session_in_view() {
  [ "${CLAUDE_CODE_SESSION_ATTENDED:-}" != 0 ] || [ -n "${1:-}" ]
}

# Play the notify sound, detached: afplay's Glass on macOS, else the Windows sound through
# powershell.exe (a no-op where that is missing).
play_ring() {
  if [ "$(uname -s)" = Darwin ]; then
    ( afplay /System/Library/Sounds/Glass.aiff >/dev/null 2>&1 & )
    return
  fi
  ( powershell.exe -NoProfile -c "(New-Object Media.SoundPlayer 'C:\\Windows\\Media\\notify.wav').PlaySync()" \
      >/dev/null 2>&1 & )
}

# Read the device-wide mute, $XDG_STATE_HOME/dotclaude/mute.json (hooks/mute_state.py has its
# shape and reader). Sets mute_sound and mute_toast to 1 while that switch is muted, else 0, and
# mute_note to "" or " mute=<why>" for ring.log: unreadable or malformed (the reader's note), or
# error (no python, or the reader crashed or printed something else). With nothing at the path,
# the common case, no Python starts; a dangling link there still goes to the reader, so the log
# says why. A flag that can't be read means not muted: redundancy over silence.
read_mute() {
  local flag="${XDG_STATE_HOME:-$HOME/.local/state}/dotclaude/mute.json" out
  mute_sound=0 mute_toast=0 mute_note=""
  [ -e "$flag" ] || [ -L "$flag" ] || return 0
  if out=$(python3 -I "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/mute_state.py" check \
             </dev/null 2>/dev/null) &&
     [[ $out =~ ^([01])\ ([01])\ (unreadable|malformed|-)$ ]]; then
    mute_sound=${BASH_REMATCH[1]} mute_toast=${BASH_REMATCH[2]}
    [ "${BASH_REMATCH[3]}" = - ] || mute_note=" mute=${BASH_REMATCH[3]}"
  else
    mute_note=" mute=error"
  fi
}

# Append one ring decision to $XDG_STATE_HOME/dotclaude/ring.log, kept under 2,000 lines, so a
# ring from an unexpected session can be traced. Args: event, status (rang|quiet; stop-ring.sh
# adds `busy=1` or `resumed=1` (a queued input restarted the turn) and `tasks=<labels>`:
# comma-joined, spaces as `_`, `-` for none; `muted=1` exactly when the device-wide mute
# silenced a ring that would otherwise have played; notify.sh adds `toast=muted` (the mute
# skipped the toast) or `toast=silent` (shown without its chime while sound is muted), nothing
# when the mute didn't touch it; read_mute's ` mute=<why>` comes last), pane, event
# JSON. The id is the event's (a nested `claude -p` may inherit its parent's CLAUDE_CODE_SESSION_ID).
# A line records the decision, not the delivery: `rang` doesn't check that powershell.exe exists
# or played the sound, and `toast=muted|silent` goes in before notify.sh looks for wslpath or
# cygpath, so off Windows it names a toast change where no toast could show.
ring_log() {
  local dir="${XDG_STATE_HOME:-$HOME/.local/state}/dotclaude" log sid kind
  sid=$(event_session_id "${4:-}")
  sid="${sid:-${CLAUDE_CODE_SESSION_ID:-}}"
  log="$dir/ring.log"
  if [ -n "${CLAUDE_JOB_DIR:-}" ]; then kind=background
  elif [ "${CLAUDE_CODE_SESSION_ATTENDED:-}" = 0 ]; then kind=print
  else kind=tab; fi
  mkdir -p "$dir" 2>/dev/null || return 0
  printf '%s %s %s session=%s kind=%s attended=%s pane=%s dir=%s\n' \
    "$(date '+%F %T')" "$1" "$2" "${sid:0:8}" "$kind" "${CLAUDE_CODE_SESSION_ATTENDED:--}" \
    "${3:--}" "$(basename "${CLAUDE_PROJECT_DIR:-$PWD}")" >> "$log" 2>/dev/null
  if [ "$(wc -l < "$log" 2>/dev/null || echo 0)" -gt 2000 ]; then
    tail -n 1000 "$log" > "$log.tmp" 2>/dev/null && mv "$log.tmp" "$log" 2>/dev/null
  fi
  return 0
}

# The tab glyph's wait set (PLAN.md "Next: two workflow fixes"). A window's @claude_state is
# wait while its @claude_wait_by holds a token: "!main!" (a dialog of the main session, or the
# reply hooks/wants_input.py read as wanting the person), "!agent-<id>!" (a subagent's
# dialog), or "!note!" (a dialog whose owner no hook names: anyone's next event ends it). Each
# hook adds or removes only its own token, then derives the state from what is left, so two
# dialogs open at once keep the tab waiting until both are answered, and a subagent's tool
# calls never clear the main session's wait. @claude_turn holds the token of
# the last main Stop, whose classifier may still paint. The helpers queue tmux commands in
# glyph_cmds; glyph_flush runs them as one tmux call (and clears the queue). Tokens and ids
# reach tmux formats only as [A-Za-z0-9_/-]: the callers validate them. Never a colon: one
# inside a #{s/...} pattern ends the modifier there, which mangles the set.
glyph_cmds=()
glyph_cmd() { [ ${#glyph_cmds[@]} -eq 0 ] || glyph_cmds+=(';'); glyph_cmds+=("$@"); }
# Args: pane, token. Adding first removes, so a token is never in the set twice.
glyph_add() { glyph_cmd set-option -wF -t "$1" @claude_wait_by "#{s/!$2!//:@claude_wait_by}!$2!"; }
glyph_drop() { glyph_cmd set-option -wF -t "$1" @claude_wait_by "#{s/!$2!//:@claude_wait_by}"; }
# Args: pane, the state to show when the set is empty (busy, idle, or a format choosing among
# them and unknown).
glyph_state() { glyph_cmd set-option -wF -t "$1" @claude_state "#{?#{@claude_wait_by},wait,$2}"; }
glyph_flush() {
  [ ${#glyph_cmds[@]} -eq 0 ] || tmux "${glyph_cmds[@]}" 2>/dev/null
  glyph_cmds=()
}
