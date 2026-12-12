# sampler.ps1: the Windows half of the thermal log (docs/thermal-log.md). A scheduled task runs it
# as SYSTEM at boot, from C:\Program Files\dotclaude-thermal-log, where install.ps1 put it with an
# ACL that lets only SYSTEM and Administrators write. It runs nothing from any other path: the
# library DLLs sit in lib\ beside it (each checked against thermal-log-win/lhm-pins.txt at
# install), nvidia-smi comes from System32, and nothing is downloaded.
#
# Every 15 s it appends one JSON row to C:\ProgramData\dotclaude-thermal-log\win-YYYYMMDD.jsonl
# (UTC day), opened with WriteThrough and flushed to disk before the next row, so the rows before
# a hard reset survive it:
#   cpu    package and hottest temperatures, other CPU temperatures (Tctl, CCDs), highest core
#          clock, average clock, total load, package power (LibreHardwareMonitorLib over PawnIO)
#   gpu    temperature, power, SM and memory clocks, clock event (throttle) reasons, use, P-state,
#          fan (nvidia-smi, 5 s cap: a hung driver shows as gpu_error, not a stalled log)
#   board  every voltage, fan and temperature of the board's monitoring chips, plus v12, v5, v33
#          and vcore picked out by name when the chip names them
#   disk   C: free and total, in GB of 2^30 bytes (what Windows shows). The warning toast is the
#          WSL half's (bin/thermal-log sample): a SYSTEM task can't show one to the user
# A sensor it can't read is null, never a dropped row. A tick that throws writes an error row and
# the loop goes on. At start it writes a start row with the OS boot time and the newest earlier
# Kernel-Power 41 (its EventData), so `thermal-log around --last-41` needs no access to the event
# log. Day files older than 60 days are removed. The data dir allows only SYSTEM and
# Administrators to write (install.ps1), so no user can plant a link this process would follow.

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2

$Root = 'C:\Program Files\dotclaude-thermal-log'
$Lib = Join-Path $Root 'lib'
$Data = 'C:\ProgramData\dotclaude-thermal-log'
$NvidiaSmi = 'C:\Windows\System32\nvidia-smi.exe'
$Period = 15
$KeepDays = 60
$Format = 1
$Inv = [Globalization.CultureInfo]::InvariantCulture

if ($PSCommandPath -ne (Join-Path $Root 'sampler.ps1')) {
    throw "sampler.ps1 runs only from $Root, not $PSCommandPath"
}

function Stamp([datetime]$t) {
    $t.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", $Inv)
}

function Round2($v) {
    if ($null -eq $v) { return $null }
    $d = [double]$v
    if ([double]::IsNaN($d) -or [double]::IsInfinity($d)) { return $null }
    [math]::Round($d, 2)
}

function Write-Row($row) {
    $now = [datetime]::UtcNow
    $row['v'] = $Format
    $row['t'] = Stamp $now
    $row['src'] = 'win'
    $path = Join-Path $Data ('win-' + $now.ToString('yyyyMMdd', $Inv) + '.jsonl')
    $line = ($row | ConvertTo-Json -Compress -Depth 6) + "`n"
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($line)
    $share = [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete
    $fs = New-Object IO.FileStream($path, [IO.FileMode]::Append, [IO.FileAccess]::Write, $share,
                                   4096, [IO.FileOptions]::WriteThrough)
    try {
        $fs.Write($bytes, 0, $bytes.Length)
        $fs.Flush($true)
    } finally {
        $fs.Dispose()
    }
}

function Remove-OldDays {
    $cutoff = [datetime]::UtcNow.AddDays(-$KeepDays).ToString('yyyyMMdd', $Inv)
    foreach ($f in [IO.Directory]::GetFiles($Data, 'win-*.jsonl')) {
        $name = [IO.Path]::GetFileName($f)
        if ($name -match '^win-(\d{8})\.jsonl$' -and $Matches[1] -lt $cutoff) {
            [IO.File]::Delete($f)
        }
    }
}

# ---- LibreHardwareMonitorLib ---------------------------------------------------------------

$Computer = $null
$LhmError = $null
try {
    [AppDomain]::CurrentDomain.add_AssemblyResolve({
        param($sender, $e)
        $n = (New-Object Reflection.AssemblyName $e.Name).Name
        $p = Join-Path $Lib "$n.dll"
        if ([IO.File]::Exists($p)) { [Reflection.Assembly]::LoadFrom($p) } else { $null }
    })
    Add-Type -Path (Join-Path $Lib 'LibreHardwareMonitorLib.dll')
    $Computer = New-Object LibreHardwareMonitor.Hardware.Computer
    $Computer.IsCpuEnabled = $true
    $Computer.IsMotherboardEnabled = $true
    $Computer.Open()
} catch {
    $LhmError = "$($_.Exception.GetType().Name): $($_.Exception.Message)"
    $Computer = $null
}

function First-Value($sensors, [string[]]$names) {
    foreach ($n in $names) {
        foreach ($s in $sensors) {
            if ($s.Name -eq $n -and $null -ne $s.Value) { return Round2 $s.Value }
        }
    }
    $null
}

function Real-Temp($v) {
    # LibreHardwareMonitor reads 0 for a temperature it can't reach (no PawnIO, no admin).
    $r = Round2 $v
    if ($null -ne $r -and $r -le 0) { return $null }
    $r
}

function Max-Value($sensors) {
    $best = $null
    foreach ($s in $sensors) {
        if ($null -ne $s.Value -and ($null -eq $best -or [double]$s.Value -gt $best)) {
            $best = [double]$s.Value
        }
    }
    Round2 $best
}

function Cpu-Row {
    $row = [ordered]@{ pkg_c = $null; core_max_c = $null; temps_c = [ordered]@{};
                       clock_max_mhz = $null; clock_avg_mhz = $null; load_pct = $null;
                       pkg_w = $null }
    if ($null -eq $Computer) { return $row }
    $sensors = @()
    foreach ($h in $Computer.Hardware) {
        if ("$($h.HardwareType)" -eq 'Cpu') { $h.Update(); $sensors += @($h.Sensors) }
    }
    $temps = @($sensors | Where-Object { "$($_.SensorType)" -eq 'Temperature' -and $null -ne (Real-Temp $_.Value) })
    $clocks = @($sensors | Where-Object { "$($_.SensorType)" -eq 'Clock' })
    $row.pkg_c = First-Value $temps @('CPU Package', 'Core (Tctl/Tdie)', 'Core (Tctl)', 'Package', 'Tdie')
    $row.core_max_c = First-Value $temps @('Core Max')
    if ($null -eq $row.core_max_c) {
        $row.core_max_c = Max-Value @($temps | Where-Object { $_.Name -match '^(Core|CCD|P-Core|E-Core)' })
    }
    foreach ($s in $temps) {
        if ($s.Name -notmatch '^(P-|E-)?Core #\d+') { $row.temps_c[$s.Name] = Round2 $s.Value }
    }
    $row.clock_max_mhz = Max-Value @($clocks | Where-Object { $_.Name -match '^(P-|E-)?Core #\d+$' })
    $row.clock_avg_mhz = First-Value $clocks @('Cores (Average)')
    $row.load_pct = First-Value @($sensors | Where-Object { "$($_.SensorType)" -eq 'Load' }) @('CPU Total')
    $row.pkg_w = First-Value @($sensors | Where-Object { "$($_.SensorType)" -eq 'Power' }) @('Package', 'CPU Package')
    $row
}

function Board-Row {
    $row = [ordered]@{ v12 = $null; v5 = $null; v33 = $null; vcore = $null;
                       volts = [ordered]@{}; fans_rpm = [ordered]@{}; temps_c = [ordered]@{} }
    if ($null -eq $Computer) { return $row }
    foreach ($h in $Computer.Hardware) {
        if ("$($h.HardwareType)" -ne 'Motherboard') { continue }
        $h.Update()
        foreach ($sub in $h.SubHardware) {
            $sub.Update()
            foreach ($s in $sub.Sensors) {
                $v = Round2 $s.Value
                switch ("$($s.SensorType)") {
                    'Voltage' {
                        $row.volts[$s.Name] = $v
                        if ($null -eq $row.v12 -and $s.Name -match '^\+?12V') { $row.v12 = $v }
                        elseif ($null -eq $row.v5 -and $s.Name -match '^\+?5V') { $row.v5 = $v }
                        elseif ($null -eq $row.v33 -and $s.Name -match '^\+?3\.3V|^3VCC') { $row.v33 = $v }
                        elseif ($null -eq $row.vcore -and $s.Name -match '^(Vcore|CPU Core|CPU VCORE)') { $row.vcore = $v }
                    }
                    'Fan' { $row.fans_rpm[$s.Name] = $v }
                    'Temperature' { $row.temps_c[$s.Name] = Real-Temp $s.Value }
                }
            }
        }
    }
    $row
}

function Disk-Row {
    $d = New-Object IO.DriveInfo 'C'
    [ordered]@{ c_free_gb = Round2 ($d.AvailableFreeSpace / 1GB); c_total_gb = Round2 ($d.TotalSize / 1GB) }
}

# ---- nvidia-smi ------------------------------------------------------------------------------

$GpuFields = 'temperature.gpu,power.draw,clocks.sm,clocks.mem,clocks_event_reasons.active,utilization.gpu,pstate,fan.speed'
$GpuKeys = @('temp_c', 'power_w', 'sm_mhz', 'mem_mhz', 'throttle', 'util_pct', 'pstate', 'fan_pct')

function Run-NvidiaSmi([string]$fields) {
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $NvidiaSmi
    $psi.Arguments = "--query-gpu=$fields --format=csv,noheader,nounits"
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $p = [Diagnostics.Process]::Start($psi)
    $out = $p.StandardOutput.ReadToEndAsync()
    $err = $p.StandardError.ReadToEndAsync()
    if (-not $p.WaitForExit(5000)) {
        try { $p.Kill() } catch { }
        throw 'nvidia-smi gave no answer within 5 s'
    }
    if ($p.ExitCode -ne 0) { throw "nvidia-smi exit $($p.ExitCode): $($err.Result.Trim())" }
    $out.Result
}

function Gpu-Row {
    $row = [ordered]@{}
    foreach ($k in $GpuKeys) { $row[$k] = $null }
    if (-not [IO.File]::Exists($NvidiaSmi)) { return $row }
    try {
        $text = Run-NvidiaSmi $GpuFields
    } catch {
        # Drivers before clock event reasons know the field only by its old name.
        $text = Run-NvidiaSmi ($GpuFields -replace 'clocks_event_reasons', 'clocks_throttle_reasons')
    }
    # @() keeps one line a list: [0] of a bare string is its first character.
    $first = @($text -split "`r?`n" | Where-Object { $_.Trim() })[0]
    if ($null -eq $first) { throw 'nvidia-smi printed no GPU' }
    $parts = @($first -split ',\s*')
    for ($i = 0; $i -lt $GpuKeys.Count -and $i -lt $parts.Count; $i++) {
        $p = $parts[$i].Trim()
        if ($p -match '^\[') { continue }  # [N/A], [Not Supported]
        $d = 0.0
        if ($GpuKeys[$i] -in @('throttle', 'pstate')) { $row[$GpuKeys[$i]] = $p }
        elseif ([double]::TryParse($p, [Globalization.NumberStyles]::Float, $Inv, [ref]$d)) {
            $row[$GpuKeys[$i]] = Round2 $d
        }
    }
    $row
}

# ---- start row -------------------------------------------------------------------------------

function Last-41 {
    $e = Get-WinEvent -FilterHashtable @{ LogName = 'System';
                                          ProviderName = 'Microsoft-Windows-Kernel-Power'; Id = 41 } `
                      -MaxEvents 1 -ErrorAction SilentlyContinue
    if ($null -eq $e) { return $null }
    $out = [ordered]@{ time = Stamp $e.TimeCreated }
    $xml = [xml]$e.ToXml()
    # InnerText: under StrictMode, '#text' throws on an empty <Data/> and loses the whole 41.
    foreach ($d in $xml.Event.EventData.Data) { $out[$d.Name] = $d.InnerText }
    $out
}

function Assert-AdminOnly([string]$path) {
    # SYSTEM writes and deletes here, so only an administrator may own or change the dir: a user
    # who could would redirect those writes through a link. install.ps1 makes it so; this
    # refuses to run if anything (a race at install, a later change) left it otherwise.
    $item = Get-Item -LiteralPath $path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "$path is a link or junction" }
    $sidType = [Security.Principal.SecurityIdentifier]
    $trusted = @('S-1-5-18', 'S-1-5-32-544', 'S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    $mask = 0x2 -bor 0x4 -bor 0x10 -bor 0x40 -bor 0x100 -bor 0x10000 -bor 0x40000 -bor 0x80000 `
        -bor 0x10000000 -bor 0x40000000
    $acl = Get-Acl -LiteralPath $path
    if ($acl.GetOwner($sidType).Value -notin $trusted) { throw "$path is not owned by an administrator" }
    foreach ($ace in $acl.GetAccessRules($true, $true, $sidType)) {
        if ("$($ace.AccessControlType)" -eq 'Allow' -and $ace.IdentityReference.Value -notin $trusted `
                -and ([int64]$ace.FileSystemRights -band $mask)) {
            throw "$path lets $($ace.IdentityReference.Value) write it"
        }
    }
}

if (-not [IO.Directory]::Exists($Data)) { throw "$Data is missing: run install.ps1" }
Assert-AdminOnly $Data
$start = [ordered]@{ kind = 'start'; os_start = $null; prev_41 = $null; lhm_error = $LhmError }
try { $start.os_start = Stamp (Get-CimInstance Win32_OperatingSystem).LastBootUpTime } catch { }
try { $start.prev_41 = Last-41 } catch { $start['prev_41_error'] = $_.Exception.Message }
Write-Row $start
try { Remove-OldDays } catch { }
$day = [datetime]::UtcNow.Date

# ---- the loop --------------------------------------------------------------------------------

$clock = [Diagnostics.Stopwatch]::StartNew()
$due = 0.0
while ($true) {
    try {
        $row = [ordered]@{ kind = 'sample' }
        $row.cpu = Cpu-Row
        try { $row.gpu = Gpu-Row } catch { $row.gpu = $null; $row.gpu_error = $_.Exception.Message }
        $row.board = Board-Row
        try { $row.disk = Disk-Row } catch { $row.disk = $null; $row.disk_error = $_.Exception.Message }
        Write-Row $row
    } catch {
        try { Write-Row ([ordered]@{ kind = 'error'; error = "$($_.Exception.Message)" }) } catch { }
    }
    if ([datetime]::UtcNow.Date -ne $day) {
        $day = [datetime]::UtcNow.Date
        try { Remove-OldDays } catch { }
    }
    $due += $Period
    $wait = $due - $clock.Elapsed.TotalSeconds
    if ($wait -lt 0) {  # a stall: keep the grid from now, no burst of rows
        $due = $clock.Elapsed.TotalSeconds
        $wait = 0
    }
    Start-Sleep -Milliseconds ([int]($wait * 1000))
}
