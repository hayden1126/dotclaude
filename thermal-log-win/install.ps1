# install.ps1: the thermal log's one elevated step (docs/thermal-log.md). setup-thermal-log.sh
# stages this file, sampler.ps1, lhm-pins.txt and the pinned LibreHardwareMonitor DLLs in a
# per-user temp dir and opens an elevated PowerShell on a one-line command that reads this file
# into memory, checks its SHA-256 and runs those same bytes, passing the hashes of sampler.ps1 and
# lhm-pins.txt as setup computed them from the checkout. This script does the same for every
# file it installs: read once, hash, write those bytes. A file changed in the stage dir after
# setup hashed it fails the check, and nothing read from there runs or lands unchecked.
#
# It installs:
#   C:\Program Files\dotclaude-thermal-log\sampler.ps1 and lib\*.dll, the only code the task runs.
#     Owner Administrators; SYSTEM and Administrators full control, Users read and execute;
#     inheritance off. An existing dir with any other owner, a writable ACE for anyone else, or
#     a reparse point is refused, not repaired: something else made it. A dir that passes keeps
#     its ACL (an update never re-ACLs a dir, which would spread ACEs into what it holds).
#   C:\ProgramData\dotclaude-thermal-log, the same ACL, so no user can plant a link SYSTEM would
#     write through, with one subdir wsl\ the WSL user (-UserSid) may modify for the WSL half.
#   Scheduled task \dotclaude\thermal-log: SYSTEM, at startup, no time limit, restarted each
#     minute on failure, one instance; started at once.

param(
    [Parameter(Mandatory = $true)][string]$Stage,
    [Parameter(Mandatory = $true)][string]$SamplerSha256,
    [Parameter(Mandatory = $true)][string]$PinsSha256,
    [Parameter(Mandatory = $true)][string]$UserSid
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$Root = 'C:\Program Files\dotclaude-thermal-log'
$Data = 'C:\ProgramData\dotclaude-thermal-log'
$TaskPath = '\dotclaude\'
$TaskName = 'thermal-log'
$PowerShell = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$SidSystem = 'S-1-5-18'
$SidAdmins = 'S-1-5-32-544'
$SidUsers = 'S-1-5-32-545'
$SidTrustedInstaller = 'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464'
$Trusted = @($SidSystem, $SidAdmins, $SidTrustedInstaller)
# Rights that change a file or dir, its ACL or its owner (FileSystemRights bits and the generic
# write and all bits an ACE can carry).
$WriteMask = 0x2 -bor 0x4 -bor 0x10 -bor 0x40 -bor 0x100 -bor 0x10000 -bor 0x40000 -bor 0x80000 `
    -bor 0x10000000 -bor 0x40000000

function Say([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }

function Sid([string]$s) { New-Object Security.Principal.SecurityIdentifier $s }

function Sha256([byte[]]$b) {
    -join ([Security.Cryptography.SHA256]::Create().ComputeHash($b) | ForEach-Object { $_.ToString('x2') })
}

function Read-Checked([string]$path, [string]$want) {
    $b = [IO.File]::ReadAllBytes($path)
    $got = Sha256 $b
    if ($got -ne $want.ToLowerInvariant()) {
        throw "$path changed after setup hashed it (sha256 $got, want $want)"
    }
    , $b
}

function New-Acl([bool]$dir, [string]$extraSid) {
    $acl = if ($dir) { New-Object Security.AccessControl.DirectorySecurity }
           else { New-Object Security.AccessControl.FileSecurity }
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner((Sid $SidAdmins))
    $inherit = if ($dir) { 'ContainerInherit,ObjectInherit' } else { 'None' }
    $rules = @(@($SidSystem, 'FullControl'), @($SidAdmins, 'FullControl'), @($SidUsers, 'ReadAndExecute'))
    if ($extraSid) { $rules += , @($extraSid, 'Modify') }
    foreach ($r in $rules) {
        $acl.AddAccessRule((New-Object Security.AccessControl.FileSystemAccessRule(
            (Sid $r[0]), $r[1], $inherit, 'None', 'Allow')))
    }
    $acl
}

function Assert-Trusted([string]$path, [string[]]$alsoMayWrite) {
    # An existing dir: refuse unless an admin principal owns it and only admin principals (and
    # alsoMayWrite) can write it. It is never a link or junction.
    $item = Get-Item -LiteralPath $path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw "$path is a link or junction: move it aside (a data dir holds the rows) or remove it with rmdir /s /q from cmd.exe (Remove-Item -Recurse follows junctions), then run setup again"
    }
    # SIDs throughout: a name lookup fails on an orphaned account and differs by language.
    $sidType = [Security.Principal.SecurityIdentifier]
    $acl = Get-Acl -LiteralPath $path
    $owner = $acl.GetOwner($sidType).Value
    if ($owner -notin $Trusted) {
        throw "$path is owned by $owner, not an administrator: move it aside (a data dir holds the rows) or remove it with rmdir /s /q from cmd.exe (Remove-Item -Recurse follows junctions), then run setup again"
    }
    foreach ($ace in $acl.GetAccessRules($true, $true, $sidType)) {
        if ("$($ace.AccessControlType)" -ne 'Allow') { continue }
        $sid = $ace.IdentityReference.Value
        if ($sid -in $Trusted -or $sid -in $alsoMayWrite) { continue }
        if ([int64]$ace.FileSystemRights -band $WriteMask) {
            throw "$path lets $sid write ($($ace.FileSystemRights)): move it aside (a data dir holds the rows) or remove it with rmdir /s /q from cmd.exe (Remove-Item -Recurse follows junctions), then run setup again"
        }
    }
}

function Ensure-Dir([string]$path, [string]$extraSid, [string[]]$alsoMayWrite) {
    # An existing dir is checked, never re-ACL'd: Set-Acl spreads inheritable ACEs into what the
    # dir holds, and the user-writable wsl\ may hold hard links or junctions to files elsewhere.
    if (-not (Test-Path -LiteralPath $path)) {
        [void][IO.Directory]::CreateDirectory($path, (New-Acl $true $extraSid))
    }
    # Checked after a create too: CreateDirectory hands back, unchanged, a dir someone else made
    # between the Test-Path and the create (Users may create dirs in C:\ProgramData).
    Assert-Trusted $path $alsoMayWrite
}

# ---- checks ----------------------------------------------------------------------------------

$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'run this elevated (setup-thermal-log.sh opens it through UAC)'
}
if ($UserSid -notmatch '^S-1-5-21-\d+-\d+-\d+-\d+$') { throw "-UserSid $UserSid is no local or domain user SID" }
if ($Stage -notmatch '^[A-Za-z]:\\' -or -not [IO.Directory]::Exists($Stage)) { throw "-Stage $Stage is no directory" }

$sampler = Read-Checked (Join-Path $Stage 'sampler.ps1') $SamplerSha256
$pinsBytes = Read-Checked (Join-Path $Stage 'lhm-pins.txt') $PinsSha256
$dlls = [ordered]@{}
foreach ($line in ([Text.Encoding]::ASCII.GetString($pinsBytes) -split "`r?`n")) {
    if ($line -match '^\s*(#|$)') { continue }
    if ($line -notmatch '^([0-9a-f]{64})  ([A-Za-z0-9._-]+\.dll)$') { throw "lhm-pins.txt: bad line $line" }
    $dlls[$Matches[2]] = Read-Checked (Join-Path (Join-Path $Stage 'lib') $Matches[2]) $Matches[1]
}
if ($dlls.Count -eq 0 -or -not $dlls.Contains('LibreHardwareMonitorLib.dll')) {
    throw 'lhm-pins.txt names no LibreHardwareMonitorLib.dll'
}
Say "checked sampler.ps1 and $($dlls.Count) DLLs against setup's hashes"
if (-not (Get-Service -Name PawnIO -ErrorAction SilentlyContinue)) {
    Write-Host '!!  the PawnIO driver is not installed: CPU and board readings will be null until it is' -ForegroundColor Yellow
}

# ---- stop the running sampler: it holds the DLLs open ------------------------------------------

$task = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Say 'stopping the running task'
    Stop-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName
    $deadline = [Diagnostics.Stopwatch]::StartNew()
    while ((Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName).State -eq 'Running') {
        if ($deadline.Elapsed.TotalSeconds -gt 30) { throw 'the task did not stop within 30 s' }
        Start-Sleep -Milliseconds 250
    }
}

# ---- code dir --------------------------------------------------------------------------------

Say "installing to $Root"
Ensure-Dir $Root $null @()
$lib = Join-Path $Root 'lib'
Ensure-Dir $lib $null @()
foreach ($f in [IO.Directory]::GetFiles($lib)) {
    if (-not $dlls.Contains([IO.Path]::GetFileName($f))) { [IO.File]::Delete($f) }
}
foreach ($name in $dlls.Keys) { [IO.File]::WriteAllBytes((Join-Path $lib $name), $dlls[$name]) }
[IO.File]::WriteAllBytes((Join-Path $Root 'sampler.ps1'), $sampler)
foreach ($f in @([IO.Directory]::GetFiles($Root)) + @([IO.Directory]::GetFiles($lib))) {
    Set-Acl -LiteralPath $f -AclObject (New-Acl $false $null)
}

# ---- data dir --------------------------------------------------------------------------------

Say "data dir $Data"
Ensure-Dir $Data $null @()
Ensure-Dir (Join-Path $Data 'wsl') $UserSid @($UserSid)

# ---- the task --------------------------------------------------------------------------------

Say "registering task $TaskPath$TaskName (SYSTEM, at startup)"
$action = New-ScheduledTaskAction -Execute $PowerShell `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Root\sampler.ps1`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId $SidSystem -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
[void](Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force)
Start-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName
Say 'done: the first row lands within 15 s; back in WSL, setup checks it'
