#!/usr/bin/env bash
# setup-thermal-log.sh: install the thermal log on a WSL2 PC (docs/thermal-log.md). Opt-in and
# idempotent; setup.sh never calls it. Run it from a normal terminal, outside any Claude sandbox:
# it runs Windows programs from System32 and asks for one UAC approval.
#
#   ./setup-thermal-log.sh --lhm-zip PATH   install or update both halves
#   ./setup-thermal-log.sh --verify         check the Windows half, then (re)install the WSL half
#   ./setup-thermal-log.sh --windows-only --lhm-zip PATH
#                                           install or update the Windows half alone: no link
#                                           check and no systemd unit (a lane installing before
#                                           its merge, when ~/.local/bin/thermal-log can't lead
#                                           to its checkout yet)
#
# PATH is LibreHardwareMonitor v0.9.6's LibreHardwareMonitor.zip, downloaded by hand from its
# GitHub release; `bin/thermal-log stage` refuses any other bytes. PawnIO 2.2.0 must be installed
# first (the CPU and board sensors read through it).
#
# Steps: `thermal-log stage` checks the zip, PawnIO and nvidia-smi, and writes install.ps1,
# sampler.ps1, lhm-pins.txt and the pinned DLLs to a new dir under the Windows %TEMP%, from the
# bytes it hashed. A UAC prompt then opens PowerShell elevated on a one-line command that reads
# install.ps1 once, checks its SHA-256 and runs those bytes, which check every other file the
# same way before installing it (thermal-log-win/install.ps1's header). Then `thermal-log
# verify-install` checks the result from WSL: the installed bytes against this checkout, that
# only administrators can change the code or the data dir, the task's action, and a fresh row.
# Only then does it install the WSL half, a systemd user unit running ~/.local/bin/thermal-log.

set -euo pipefail
# Every program by the system's own dirs: sed, for one, splits the elevated command from the one
# printed for review, and a directory earlier on PATH may be writable where this script isn't.
export PATH=/usr/bin:/bin

say()  { printf "\033[1;36m==>\033[0m %s\n" "$*"; }
warn() { printf "\033[1;33m!!\033[0m  %s\n" "$*" >&2; }
die()  { printf "\033[1;31mxx\033[0m  %s\n" "$*" >&2; exit 1; }
usage() { sed -n '6,8p' "$0" | sed 's/^#   /usage: /' >&2; exit 2; }

ZIP=""
MODE=""
WINDOWS_ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --lhm-zip) [ $# -ge 2 ] || usage; ZIP="$2"; MODE=install; shift 2 ;;
    --verify) MODE=verify; shift ;;
    --windows-only) WINDOWS_ONLY=1; shift ;;
    *) usage ;;
  esac
done
[ -n "$MODE" ] || usage
[ -z "$WINDOWS_ONLY" ] || [ "$MODE" = install ] || usage

HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
TL="$HERE/bin/thermal-log"
LINK="$HOME/.local/bin/thermal-log"
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
WIN_PS='C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
UNIT=thermal-log-wsl.service

# 0. Guards ------------------------------------------------------------------
grep -qi microsoft /proc/version 2>/dev/null || die "Not WSL: the thermal log is for a WSL2 PC."
[ -x "$PS" ] || die "no Windows PowerShell at $PS"
if [ -n "$WINDOWS_ONLY" ]; then
  # Only from a plain clone, never a lane's worktree (whose .git is a file): a worktree is
  # writable by the lane's sandboxed sessions, even mid-run (bash reads this script as it goes).
  # docs/thermal-log.md: clone the pushed commit into a dir no sandboxed session can write.
  [ -d "$HERE/.git" ] && [ ! -L "$HERE/.git" ] \
    || die "--windows-only runs only from a plain git clone (a .git dir), not a worktree or an export ($HERE): run it from a fresh clone of the pushed commit (docs/thermal-log.md)"
else
  # The unit runs the link, so it must lead to this checkout, whose bin/ settings.json write-denies.
  [ "$(readlink -f "$LINK" 2>/dev/null)" = "$(readlink -f "$TL")" ] \
    || die "$LINK must link to $TL: run ./setup.sh from this checkout first"
  case "${XDG_CONFIG_HOME:-}" in
    ""|"$HOME/.config"|"$HOME/.config/") ;;
    *) die "XDG_CONFIG_HOME is set to $XDG_CONFIG_HOME; the unit belongs under ~/.config, which agents' Edit is denied. Unset it." ;;
  esac
fi

# 1. Windows half --------------------------------------------------------------
if [ "$MODE" = install ]; then
  [ -f "$ZIP" ] || die "no file at $ZIP"
  OUT="$("$TL" stage --lhm-zip "$ZIP")" || die "staging refused (above)"
  STAGE="$(sed -n 1p <<<"$OUT")"
  B64="$(sed -n 2p <<<"$OUT")"
  CMD="$(sed -n '3,$p' <<<"$OUT")"
  case "$STAGE" in
    /mnt/[a-z]/*/dotclaude-thermal-log-stage-[0-9a-f]*) ;;
    *) die "stage gave an unexpected dir: $STAGE" ;;
  esac
  [[ "$B64" =~ ^[A-Za-z0-9+/=]+$ ]] || die "stage gave no encoded command"
  say "staged in $STAGE"
  say "the elevated PowerShell runs:"
  printf '    %s\n' "$CMD"
  say "approve the UAC prompt; its window stays open on the outcome until you press Enter"
  "$PS" -NoProfile -NonInteractive -Command \
    "Start-Process -FilePath '$WIN_PS' -Verb RunAs -Wait -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand','$B64'" \
    || { rm -rf -- "$STAGE"; die "the elevated step did not start (UAC declined?)"; }
  rm -rf -- "$STAGE"
fi

say "verifying the Windows half"
"$TL" verify-install --wait 60 \
  || die "the Windows half failed the checks above; nothing installed in WSL. The sampler refuses to start on a data dir a user can change; to remove the task anyway, in an elevated Command Prompt started as cmd /d: C:\\Windows\\System32\\schtasks.exe /end /tn \\dotclaude\\thermal-log, then the same with /delete /tn \\dotclaude\\thermal-log /f"
if [ -n "$WINDOWS_ONLY" ]; then
  say "done: the Windows half logs every 15 s to /mnt/c/ProgramData/dotclaude-thermal-log; the WSL half waits for a full run of this script"
  exit 0
fi

# 2. WSL half ------------------------------------------------------------------
UNIT_DIR="$HOME/.config/systemd/user"
[ -L "$UNIT_DIR" ] || [ -L "$UNIT_DIR/$UNIT" ] \
  && die "$UNIT_DIR or $UNIT is a symlink; this script writes only a real file. Remove the link and re-run."
mkdir -p "$UNIT_DIR"
TMP="$UNIT_DIR/.$UNIT.$$"
cat >"$TMP" <<'EOF'
# Written by dotclaude's setup-thermal-log.sh: the thermal log's WSL half (docs/thermal-log.md).
[Unit]
Description=thermal log, WSL half: load, memory, swap and lane lock holders every 15 s

[Service]
ExecStart=%h/.local/bin/thermal-log sample
Restart=always
RestartSec=15

[Install]
WantedBy=default.target
EOF
mv -f -- "$TMP" "$UNIT_DIR/$UNIT"
systemctl --user daemon-reload
systemctl --user enable "$UNIT" >/dev/null
systemctl --user restart "$UNIT"
say "started $UNIT"
if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
  warn "linger is off for $USER: the WSL half starts only with a login session (loginctl enable-linger $USER)"
fi

for _ in $(seq 1 12); do
  if "$TL" status >/dev/null 2>&1; then
    "$TL" status
    say "done: both halves log every 15 s; \`thermal-log around --last-41\` after a hard reset"
    exit 0
  fi
  sleep 5
done
"$TL" status || true
die "no fresh row from both halves within 60 s (journalctl --user -u $UNIT)"
