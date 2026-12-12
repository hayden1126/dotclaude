#!/usr/bin/env bash
# SessionStart hook (startup, resume and fork: once per session, not on clear or compact): on WSL,
# tells the person in a systemMessage when C: has less free space than the warning line, so a
# filling disk is seen before Docker's or WSL's virtual disk fails a write on it. The line is the
# first line of $XDG_CONFIG_HOME/dotclaude/disk-free-min-gb, with spaces, tabs and CRs trimmed
# from its ends, when that is 1 to 6 ASCII digits above 0, else 50 GB: bin/thermal-log's
# disk_min_gb() rule, where the thermal log's WSL half toasts at the same line.
# GB here is 2^30 bytes, what Windows shows. docs/thermal-log.md "Disk" has the whole design;
# tests/setup/test_disk_free.py the cases.
#
# Silent where there is no /mnt/c (macOS, Linux) and over the line. It FAILS OPEN and silent: a
# df that fails, hangs past 2 s or prints anything but one number adds nothing.
set -uo pipefail
export LC_ALL=C  # bytes, and [0-9] is only the ASCII digits

cat >/dev/null 2>&1
[ -d /mnt/c ] || exit 0

# The file's first line (at most 64 bytes), spaces, tabs and CRs trimmed from its ends: a file
# saved by a Windows editor ends its line in CR LF. The trim is spelled out because read's own
# trim drops only IFS whitespace (space, tab, newline), and a CR in IFS splits the line instead.
# -f: a FIFO there would block the read.
min=50 v="" ws=$' \t\r'
f="${XDG_CONFIG_HOME:-$HOME/.config}/dotclaude/disk-free-min-gb"
[ -f "$f" ] && IFS= read -r -n 64 v <"$f" 2>/dev/null
v="${v#"${v%%[!$ws]*}"}"
v="${v%"${v##*[!$ws]}"}"
if [[ $v =~ ^[0-9]{1,6}$ ]] && ((10#$v > 0)); then min=$((10#$v)); fi

avail=$(timeout -k 1 2 df -B1 --output=avail /mnt/c 2>/dev/null | tail -n 1) || exit 0
avail=${avail//[[:space:]]/}
# Up to 18 digits: an exabyte of free space still fits bash's 64-bit arithmetic.
[[ $avail =~ ^[0-9]{1,18}$ ]] || exit 0
gib=1073741824  # 2^30, spelled out: tests/setup's heredoc scan reads a shift as one
((avail < min * gib)) || exit 0

printf '{"systemMessage":"C: has %d GB free, under the %d GB warning line: free space before Docker or WSL fills it (docs/thermal-log.md, Disk)"}\n' \
  "$((avail / gib))" "$min"
exit 0
