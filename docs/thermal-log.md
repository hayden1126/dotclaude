# Thermal log

An always-on log of temperatures, clocks, power, board rails and WSL load on a WSL2 PC, one row
every 15 s, flushed to disk before the next. It exists for hard resets: a Windows Kernel-Power
41 with bugcheck code 0 and no dump means the machine stopped below the OS (power supply,
thermal trip, firmware), and without a record of the minutes before, nothing distinguishes
those causes. `thermal-log around --last-41` prints the rows before the newest 41.

## Shape

Two writers and one reader. Neither writer depends on the other, so a WSL hang stops only the
WSL rows, and the Windows rows keep going until the machine stops.

| Part | Runs as | Writes | Every 15 s |
|---|---|---|---|
| `thermal-log-win/sampler.ps1` | SYSTEM, scheduled task `\dotclaude\thermal-log` at startup | `C:\ProgramData\dotclaude-thermal-log\win-YYYYMMDD.jsonl` | CPU package and hottest temperature, other CPU temperatures, highest and average core clock, load, package power; GPU temperature, power, SM and memory clocks, clock event (throttle) reasons, use, P-state, fan; every board voltage, fan and temperature, with +12V, +5V, +3.3V and Vcore picked out by name; C: free and total GB |
| `bin/thermal-log sample` | your WSL user, systemd user unit `thermal-log-wsl.service` | `...\dotclaude-thermal-log\wsl\wsl-YYYYMMDD.jsonl` | 1, 5 and 15 min load, available memory, used swap, and every machine and repo lane lock holder or waiter (`lane locks --json`); a toast when C: runs low (see Disk) |
| `bin/thermal-log status`, `tail`, `around` | anyone, sandboxed | nothing | |

Each row is one JSON object on one line: `v` (format, now 1), `t` (UTC, milliseconds), `src`
(`win` or `wsl`), `kind` (`sample`, `start` or `error`) and the readings. A reading the sampler
can't get is `null`; the row is still written. The Windows `start` row, written each time the
task starts, carries the OS boot time and the newest Kernel-Power 41's EventData, so the reader
never needs the event log. Files are per UTC day; each writer removes its own files older than
60 days (about 1.2 MB a day per half).

Windows rows are written through a `FileStream` opened with `WriteThrough` and flushed with
`Flush($true)`. WSL rows are appended with `O_APPEND` and `fsync`ed, through drvfs to the same
NTFS volume.

## Reading

```
thermal-log status                     # newest row age per half, C: free; exit 1 if either is over 30 s old or the low-disk alert fails
thermal-log tail -n 40                 # newest rows of both halves, merged by time
thermal-log around 2026-12-07T00:05:56Z --before 10 --after 1
thermal-log around --last-41           # the rows before the newest Kernel-Power 41
```

Times are UTC; a bare `2026-12-07 00:05:56` is read as UTC. A row prints as:

```
2026-12-07T00:05:40Z win cpu 78C max 86C 5050MHz 64% | gpu 61C 220W 1980MHz thr 0x0000000000000000 | v12 12.07 v5 5.02 v33 3.31 vcore 1.21 fans 900/1200 | C: 212.4G free
2026-12-07T00:05:45Z wsl load 14.20 mem 3100M swap 5200M | machine/suite=vulcan main
```

`jq` reads the raw files for anything the summary leaves out (the full `board.volts`, the
41's other EventData fields, lock queues).

## Disk

A full C: takes down whatever keeps a growing virtual disk there: Docker Desktop's data vhdx and
WSL's own ext4.vhdx fail their next write with `STATUS_DISK_FULL`, and Docker stops without a
word to anyone. So the log watches C:'s free space and warns well before it runs out.

- **Recorded:** each Windows sample row carries `disk.c_free_gb` and `disk.c_total_gb`
  (`[IO.DriveInfo]`, in GB of 2^30 bytes, what Windows shows). `thermal-log status` prints the
  newest, `tail` and `around` show `C: <n>G free`, so `around` answers "when did it fill".
- **Warning line:** 50 GB, or the number on the first line of
  `~/.config/dotclaude/disk-free-min-gb` (1 to 6 digits, spaces and a Windows line end allowed
  around it; anything else means 50). Sandboxed commands can't write `~/.config`, so no agent can
  quietly turn the warning down.
- **Toast:** the WSL half (`thermal-log sample`) reads C:'s free space with `statvfs` on `/mnt/c`
  every 15 s, before it writes its row (with C: full, that write fails and the unit restarts).
  Under the line it shows a Windows toast through `notify-toast.ps1`: once at the crossing, then
  once more at each further 10 GB (at 40, 30, 20 and 10 GB for a 50 GB line). It re-arms only
  after free space climbs 5 GB over the line. The level last toasted is kept in
  `~/.local/state/dotclaude/disk-alert.json` with the line it counts from, so a restarted unit
  doesn't repeat itself and a changed line starts afresh. The device's sound mute makes the toast
  silent; the toast mute doesn't skip it. The WSL row records the toast (`disk_alert`) or why it
  failed (`disk_alert_error`, in each row until a retry a minute later works; `status` shows it
  and exits 1). The retry waits a minute because a toast can block for half a minute when Windows
  interop hangs, and the rows keep their 15 s. The SYSTEM task can't toast: it runs in session 0,
  which has no desktop.
- **Session start:** `hooks/disk-free.sh` adds a line to each new, resumed or forked Claude
  session while C: is under the line. It needs no thermal-log install (only WSL's `/mnt/c`).

To try it, put a line above today's free space in the file (`echo 1000 >
~/.config/dotclaude/disk-free-min-gb`): one toast within 15 s and the line at the next session
start. Remove the file afterwards.

Where the space usually went, from an ordinary (not elevated) PowerShell:

```
Get-PSDrive C                                                        # free and used
Get-ChildItem $env:LOCALAPPDATA\Docker\wsl -Recurse -Filter *.vhdx |
  Select-Object FullName, @{n='GB'; e={[math]::Round($_.Length / 1GB, 1)}}
Get-ChildItem HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss | ForEach-Object {   # WSL distros
  Get-Item -LiteralPath (($_.GetValue('BasePath') -replace '^\\\\\?\\', '') + '\ext4.vhdx') } |
  Select-Object FullName, @{n='GB'; e={[math]::Round($_.Length / 1GB, 1)}}
"{0:N1} GB" -f ((Get-ChildItem $env:TEMP -Recurse -Force -File -ErrorAction SilentlyContinue |
  Measure-Object Length -Sum).Sum / 1GB)                             # Temp (WSLg traces grow here)
```

A WSL vhdx grows but never shrinks by itself: files deleted inside WSL free space in ext4, not
on C:. Compacting it (`wsl --shutdown`, then `Optimize-VHD` or diskpart's `compact vdisk`) gives
it back.

## Install

Prerequisites, installed by hand on Windows, at the versions this was written against:

- **PawnIO 2.2.0** (`winget install namazso.PawnIO`, or pawnio.eu): the signed driver
  LibreHardwareMonitor reads CPU and board sensors through. Without it those readings are null.
  It is a kernel driver, added to a machine with unexplained resets: worth knowing if the
  resets change after it.
- **LibreHardwareMonitor v0.9.6**, `LibreHardwareMonitor.zip` from its GitHub release
  (sha256 `086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001`). Download only;
  don't unzip. Setup refuses any other bytes.
- The NVIDIA driver's `nvidia-smi.exe` in System32 (without it the GPU readings are null).

Then, from the dotclaude checkout that `~/.local/bin/thermal-log` links to (`./setup.sh` makes
the link), in a normal terminal outside any Claude sandbox:

```
./setup-thermal-log.sh --lhm-zip /mnt/c/Users/<you>/Downloads/LibreHardwareMonitor.zip
```

It asks for one UAC approval, then checks the result and starts the WSL half. Rerun it the same
way after a change to `thermal-log-win/` merges. `./setup-thermal-log.sh --verify` checks the
Windows half without reinstalling it, then reinstalls and restarts the WSL unit.
`./setup-thermal-log.sh --windows-only --lhm-zip PATH` installs or updates the Windows half
alone, with no link check and no unit: for installing a lane's branch before it merges, when
`~/.local/bin/thermal-log` can't lead to it. It refuses to run from a git worktree. A lane's
worktree is writable by its sandboxed sessions, even while setup runs (bash reads a script as it
goes, and `stage` and `verify-install` read their files again after the UAC wait), so what ran
could differ from what was reviewed, and nothing the script prints about itself can prove
otherwise. Instead, push the reviewed commit and run setup from a fresh clone of it, made
outside the sandbox in a new dir under `/tmp` (mode 700). No Claude session may have its working
dir in `/tmp` or `~` while this runs: a sandboxed session can write its own working dir, and a
writable parent dir would let it swap the clone out between the checks and their use.

```
REVIEWED=<full sha of the reviewed commit>
D=$(mktemp -d /tmp/thermal-log-install.XXXXXX)
git -c core.hooksPath=/dev/null clone --branch <branch> https://github.com/<owner>/dotclaude.git "$D/dotclaude"
ok=1
[ "$(git -C "$D/dotclaude" rev-parse HEAD)" = "$REVIEWED" ] || { echo "HEAD is not $REVIEWED"; ok=0; }
# each file byte for byte as in the commit (no hook, filter or autocrlf changed it):
for f in setup-thermal-log.sh bin/thermal-log thermal-log-win/install.ps1 \
         thermal-log-win/sampler.ps1 thermal-log-win/lhm-pins.txt; do
  [ "$(git -C "$D/dotclaude" hash-object --no-filters "$f")" = \
    "$(git -C "$D/dotclaude" rev-parse "$REVIEWED:$f")" ] || { echo "CHANGED: $f"; ok=0; }
done
[ "$ok" = 1 ] && /usr/bin/bash "$D/dotclaude/setup-thermal-log.sh" --windows-only --lhm-zip PATH
```

What runs is then GitHub's copy of that commit.

## Why the install is built this way

The task runs as SYSTEM, so whoever can change the code it runs owns the machine. The rule: the
task runs only code in `C:\Program Files\dotclaude-thermal-log`, which only SYSTEM and
Administrators can write, and nothing is downloaded at run time. Each step keeps that true:

1. `thermal-log stage` reads `install.ps1`, `sampler.ps1` and `lhm-pins.txt` from the checkout
   (`~/dotclaude`, whose `bin/` and `thermal-log-win/` settings.json write-denies to sandboxed
   commands, or under `--windows-only` a fresh clone no sandboxed session can write, see above),
   checks the zip's SHA-256 and each library DLL against `lhm-pins.txt`, and writes those bytes
   to a new dir under the Windows `%TEMP%`.
2. The UAC prompt opens PowerShell elevated on one line that reads `install.ps1` into memory,
   checks its SHA-256 and runs those bytes, passing the hashes of `sampler.ps1` and
   `lhm-pins.txt` that step 1 computed. A file changed in the stage dir after step 1 fails its
   check: nothing read from the stage dir runs or lands unchecked.
3. `install.ps1` reads each file once, checks it, and writes those bytes. It gives the code dir
   and the data dir an ACL of SYSTEM and Administrators full control and Users read, with
   inheritance off, and refuses an existing dir that someone else owns, that anyone else can
   write, or that is a link, checking again after it creates one (Users may create dirs in
   `C:\ProgramData`, so one can appear between the check and the create). It never re-ACLs an
   existing dir, which would spread its ACEs into whatever the dir holds. The sampler itself
   refuses to start on a data dir that fails the same check. The data dir matters as much as the code dir: SYSTEM writing into a
   user-writable dir could be sent through a planted link. Only `wsl\` lets your user write.
4. `thermal-log verify-install` checks from WSL: the installed bytes against the checkout and
   the pins, the ACLs by SID, the task's command line and account when a user may read it, and
   a Windows row under 30 s old. The WSL unit is installed only after that passes.

The WSL unit runs `~/.local/bin/thermal-log`, which leads into the checkout's `bin/`. Its unit
file sits under `~/.config`, which agents' Edit tool is denied and sandboxed shells can't write.

## Removing it

In an elevated Command Prompt started as `cmd /d` (not PowerShell, which runs your profile and
autoloads modules from your Documents folder; `/d` skips cmd's per-user AutoRun command), so
nothing you didn't type runs elevated:

```
C:\Windows\System32\schtasks.exe /end /tn \dotclaude\thermal-log
C:\Windows\System32\schtasks.exe /delete /tn \dotclaude\thermal-log /f
rmdir /s /q "C:\Program Files\dotclaude-thermal-log"
```

`/end` first: `/delete` leaves a running sampler up, and it holds `lib\` open. Keep or delete
`C:\ProgramData\dotclaude-thermal-log` (the rows) the same way, with `rmdir /s /q`: Windows
PowerShell 5.1's `Remove-Item -Recurse` follows a junction, and your user can plant one in its
`wsl\` folder. In WSL: `systemctl --user disable --now thermal-log-wsl.service` and remove
`~/.config/systemd/user/thermal-log-wsl.service`.

## Measured and unmeasured

Measured while building it (2026-12-07):

- LibreHardwareMonitorLib 0.9.6's .NET Framework 4.7.2 build loads in Windows PowerShell 5.1
  with only an `AssemblyResolve` handler pointing at `lib\` (the release's only binding
  redirect, for System.Resources.Extensions, isn't needed by the library).
- Unelevated and without PawnIO it reads CPU load but reports 0 for every temperature, so the
  sampler logs a temperature of 0 or below as null.
- A copy of the sampler, run unelevated against a temp dir, wrote valid rows, read the GPU, and
  found the newest Kernel-Power 41 in its start row.
- `nvidia-smi` accepts both `clocks_event_reasons.active` and the older
  `clocks_throttle_reasons.active`; the sampler asks for the new name and falls back.

Measured on the first install (2026-12-07, PawnIO 2.2.0):

- As SYSTEM with PawnIO, the CPU temperatures read (package and per-die), and so do the board's
  fans and temperatures.
- On a board whose monitoring chip LibreHardwareMonitor doesn't map, its voltages come back as
  `Voltage #1`, `Voltage #2` and so on, unscaled, so `v12`, `v5`, `v33` and `vcore` stay null.
  `board.volts` still logs the raw readings, which show a trend but not volts.
- A normal user can't read the SYSTEM task's definition (`schtasks /query` is denied), so
  `verify-install` relies on the fresh row, which only SYSTEM or an administrator can write.
- One `powershell.exe` started from WSL failed with `UtilAcceptVsock: accept4 failed 110` (a WSL
  interop timeout); `verify-install` now retries a failed Windows call within `--wait`.

Unmeasured: whether drvfs's `fsync` reaches the disk before a hard reset (the Windows rows don't
depend on it). A 15 s row shows a trend, not a millisecond event: a thermal trip or a rail sag
can fall between two rows.
