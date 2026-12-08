"""thermal-log-win/*.ps1, read statically (powershell.exe can't run in the sandbox; the scripts
were parsed by PowerShell 5.1 and the sampler smoke-run unelevated when written, see
docs/thermal-log.md). Each rule the SYSTEM task's safety or the log's survival depends on is a
check over the source returning a list of problems. Rules runs each check on the real files;
CatchesRegressions runs it on a copy with that rule broken, so a check that stops seeing its
regression fails too."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WIN = os.path.join(REPO, "thermal-log-win")
CLI = os.path.join(REPO, "bin", "thermal-log")
ROOT = r"C:\Program Files\dotclaude-thermal-log"
DATA = r"C:\ProgramData\dotclaude-thermal-log"
SYS32 = "C:\\Windows\\System32\\"
NETWORK = re.compile(r"Invoke-WebRequest|Invoke-RestMethod|\biwr\b|\birm\b|\bcurl\b|\bwget\b|"
                     r"WebClient|Net\.Http|HttpClient|Start-BitsTransfer|Download(String|File|Data)"
                     r"|Invoke-Expression|\biex\b|Add-Type\s+-TypeDefinition|Import-Module", re.I)


def read(name):
    with open(os.path.join(WIN, name), encoding="utf-8") as f:
        return f.read()


def code(text):
    """The text with comment lines dropped: a rule about calls must not match prose."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def ascii_only(text):
    # Windows PowerShell 5.1 reads a BOM-less script as the ANSI code page.
    return [f"non-ASCII at offset {i}" for i, c in enumerate(text) if ord(c) > 127][:1]


def no_network(text):
    return [f"fetches or evaluates code: {m.group()}" for m in NETWORK.finditer(code(text))]


def drive_paths(text):
    """Every drive-letter path literal names the install dir, the data dir or System32."""
    out = []
    for m in re.finditer(r"['\"]([A-Za-z]:\\[^'\"]*)", code(text)):
        p = m.group(1)
        if not p.startswith((ROOT, DATA, SYS32)):
            out.append(f"path outside the trusted dirs: {p}")
    return out


def top_level(c):
    """The code outside every function body (bodies blanked, offsets kept): the statements the
    script runs as it starts, in order."""
    out = list(c)
    for m in re.finditer(r"(?m)^function [\w-]+[^{\n]*\{", c):
        depth, j = 0, m.end() - 1
        for j in range(m.end() - 1, len(c)):
            depth += {"{": 1, "}": -1}.get(c[j], 0)
            if depth == 0:
                break
        for k in range(m.start(), j + 1):
            if out[k] != "\n":
                out[k] = " "
    return "".join(out)


def sampler_rules(text):
    c = code(text)
    out = []
    if "[IO.FileOptions]::WriteThrough" not in c:
        out.append("rows are not opened WriteThrough")
    if "$fs.Flush($true)" not in c:
        out.append("rows are not flushed to disk")
    if not re.search(r"if \(\$PSCommandPath -ne \(Join-Path \$Root 'sampler\.ps1'\)\) \{\s*throw", c):
        out.append("runs from any path, not only the install dir")
    if re.search(r"\bGet-Date\b|\[datetime\]::Now\b|\.ToLocalTime\(", c):
        out.append("reads a local time; rows are UTC")
    top = top_level(c)
    check = re.search(r"\nAssert-AdminOnly \$Data\n", top)
    # The file writes and deletes this text scan knows: the script's own helpers, .NET file
    # calls (with or without System.), the cmdlets and aliases that write, and redirection.
    # PowerShell ignores case, and so does this. Known limit: a write inside a new helper
    # function called at top level is invisible here (bodies are blanked); name the helper
    # below when adding one.
    write = re.search(r"Write-Row|Remove-OldDays|FileStream|StreamWriter|Start-Transcript|"
                      r"\[(System\.)?IO\.(File|Directory|FileInfo|DirectoryInfo)\]::"
                      r"(Write|Append|Delete|Create|Move|Copy|Open|Replace|Set)|"
                      r"\b(Remove-Item|Set-Content|Add-Content|Out-File|New-Item|Move-Item|"
                      r"Copy-Item|Rename-Item|Clear-Content|Tee-Object|Export-\w+|Set-Acl|"
                      r"Set-ItemProperty)\b|"
                      r"(?<![\w$.:-])(del|rm|ri|rd|rmdir|erase|ni|md|mkdir|sc|ac|clc|mi|mv|move|"
                      r"cpi|cp|copy|ren|rni|tee|epcsv|epcli)\b(?!-)|"
                      r"\.(Delete|MoveTo|CopyTo|Create\w*|Append\w*|OpenWrite|Replace|Encrypt|"
                      r"SetAccessControl|WriteAll\w*)\(|"
                      r"\d?>>?\s*[^&\s]", top, re.I)
    if not check or not write or check.start() > write.start():
        out.append("writes or deletes before checking that only administrators can change its "
                   "data dir")
    if not re.search(r"try \{ \$row\.disk = Disk-Row \} catch", c) \
            or "New-Object IO.DriveInfo 'C'" not in c:
        out.append("sample rows carry no C: free space, or a failure reading it loses the row")
    if ".'#text'" in c:
        out.append("reads '#text', which StrictMode throws on for an empty element")
    if "[datetime]::UtcNow" not in c:
        out.append("no UTC clock")
    if re.search(r"Join-Path \$Data|GetFiles\(\$Data", c) is None:
        out.append("writes nowhere under $Data")
    for m in re.finditer(r"Join-Path\s+\$(\w+)", c):
        if m.group(1) not in ("Root", "Lib", "Data"):
            out.append(f"builds a path from ${m.group(1)}")
    return out


def install_rules(text):
    c = code(text)
    out = []
    if not re.search(r"if \(-not \$me\.IsInRole\(\[Security\.Principal\.WindowsBuiltInRole\]"
                     r"::Administrator\)\) \{\s*throw", c):
        out.append("no elevation check that refuses")
    reads = re.findall(r"\[IO\.File\]::ReadAllBytes", c)
    if len(reads) != 1 or not re.search(
            r"function Read-Checked[^{]*\{\s*\$b = \[IO\.File\]::ReadAllBytes", c):
        out.append("reads a staged file outside Read-Checked")
    if re.search(r"Copy-Item|Move-Item|\[IO\.File\]::Copy", c):
        out.append("copies a staged file instead of writing the checked bytes")
    if "SetAccessRuleProtection($true, $false)" not in c:
        out.append("ACLs inherit")
    if "-UserId $SidSystem" not in c or "$SidSystem = 'S-1-5-18'" not in c:
        out.append("the task does not run as SYSTEM")
    if not re.search(r"Ensure-Dir \(Join-Path \$Data 'wsl'\) \$UserSid", c):
        out.append("the WSL subdir is not the one the user may write")
    if re.search(r"Ensure-Dir \$(Root|Data) \$UserSid", c):
        out.append("the user may write the code or data dir")
    ensure = re.search(r"function Ensure-Dir[^{]*\{(.*?)\n\}", c, re.S)
    if not ensure or "Set-Acl" in ensure.group(1) or not ensure.group(1).rstrip().endswith(
            "Assert-Trusted $path $alsoMayWrite"):
        out.append("Ensure-Dir re-ACLs a dir, or doesn't check it after creating it")
    return out


def constants_agree(sampler, install, cli):
    """The paths and the task's command line are spelled once per file; all three agree."""
    out = []
    for name, text in (("sampler.ps1", sampler), ("install.ps1", install)):
        if f"$Root = '{ROOT}'" not in text:
            out.append(f"{name}: $Root is not {ROOT}")
        if f"$Data = '{DATA}'" not in text:
            out.append(f"{name}: $Data is not {DATA}")
    for want in (f'WIN_ROOT = r"{ROOT}"', f'WIN_DATA = r"{DATA}"',
                 r'TASK = r"\dotclaude\thermal-log"',
                 r'WIN_POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"'):
        if want not in cli:
            out.append(f"bin/thermal-log lacks {want}")
    if "$TaskPath = '\\dotclaude\\'" not in install or "$TaskName = 'thermal-log'" not in install:
        out.append("install.ps1's task is not \\dotclaude\\thermal-log")
    if "$PowerShell = 'C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe'" not in install:
        out.append("install.ps1's task runs another powershell")
    if ('-Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Root\\sampler.ps1`""'
            not in install):
        out.append("install.ps1's task arguments differ from what verify-install expects")
    return out


def cli_text():
    with open(CLI, encoding="utf-8") as f:
        return f.read()


class Rules(unittest.TestCase):
    def test_both_ascii_and_offline(self):
        for name in ("sampler.ps1", "install.ps1"):
            self.assertEqual(ascii_only(read(name)) + no_network(read(name)) +
                             drive_paths(read(name)), [], name)

    def test_sampler(self):
        self.assertEqual(sampler_rules(read("sampler.ps1")), [])

    def test_install(self):
        self.assertEqual(install_rules(read("install.ps1")), [])

    def test_constants(self):
        self.assertEqual(constants_agree(read("sampler.ps1"), read("install.ps1"), cli_text()), [])


class CatchesRegressions(unittest.TestCase):
    def broken(self, check, name, old, new, *more):
        text = read(name)
        self.assertIn(old, text)
        self.assertTrue(check(text.replace(old, new, 1), *more), f"{check.__name__}: {new!r}")

    def test_ascii(self):
        self.broken(ascii_only, "sampler.ps1", "# sampler.ps1:", "# sampler.ps1\u2014")

    def test_network(self):
        self.broken(no_network, "sampler.ps1", "$Computer.Open()",
                    "$Computer.Open(); Invoke-WebRequest x")
        self.broken(no_network, "install.ps1", "Say 'done", "iex $x; Say 'done")

    def test_paths(self):
        self.broken(drive_paths, "sampler.ps1", "$NvidiaSmi = 'C:\\Windows\\System32\\nvidia-smi.exe'",
                    "$NvidiaSmi = 'C:\\Users\\u\\nvidia-smi.exe'")

    def test_sampler(self):
        for old, new in (("[IO.FileOptions]::WriteThrough", "[IO.FileOptions]::None"),
                         ("$fs.Flush($true)", "$fs.Flush()"),
                         ("if ($PSCommandPath -ne", "if ($false -and $PSCommandPath -ne"),
                         ("$now = [datetime]::UtcNow", "$now = Get-Date"),
                         ("Join-Path $Data (", "Join-Path $env:TEMP ("),
                         ("\nAssert-AdminOnly $Data\n", "\n"),
                         ("$d.InnerText", "$d.'#text'"),
                         ("try { $row.disk = Disk-Row } catch", "$row.disk = Disk-Row; try { } catch"),
                         ("New-Object IO.DriveInfo 'C'", "New-Object IO.DriveInfo 'D'")):
            self.broken(sampler_rules, "sampler.ps1", old, new)
        # The check moved after the first write still fails the rule.
        text = read("sampler.ps1")
        moved = text.replace("\nAssert-AdminOnly $Data\n", "\n", 1).replace(
            "\ntry { Remove-OldDays } catch { }\n$day",
            "\ntry { Remove-OldDays } catch { }\nAssert-AdminOnly $Data\n$day", 1)
        self.assertNotEqual(moved, text)
        self.assertTrue(sampler_rules(moved))
        # So does a new top-level write placed before it.
        early = text.replace("\nAssert-AdminOnly $Data\n",
                             "\nWrite-Row ([ordered]@{ kind = 'boot' })\nAssert-AdminOnly $Data\n", 1)
        self.assertTrue(sampler_rules(early))
        for write in ("[System.IO.File]::AppendAllText((Join-Path $Data 'x'), 'y')",
                      "Remove-Item (Join-Path $Data 'x')", "'y' | Out-File (Join-Path $Data 'x')",
                      "'y' >> (Join-Path $Data 'x')", "remove-item (Join-Path $Data 'x')",
                      "del (Join-Path $Data 'x')", "'y' | sc (Join-Path $Data 'x')",
                      "(Get-Item (Join-Path $Data 'x')).Delete()", "'y' | Tee-Object x",
                      "mkdir (Join-Path $Data 'x')", "ren (Join-Path $Data 'x') y",
                      "Set-Acl $Data $a", "clc (Join-Path $Data 'x')",
                      "(Get-Item x).CreateText()", "[IO.File]::SetAttributes('x', 1)"):
            text2 = text.replace("\nAssert-AdminOnly $Data\n",
                                 f"\n{write}\nAssert-AdminOnly $Data\n", 1)
            self.assertTrue(sampler_rules(text2), write)

    def test_install(self):
        for old, new in (("if (-not $me.IsInRole", "if ($false -and $me.IsInRole"),
                         ("$sampler = Read-Checked (Join-Path $Stage 'sampler.ps1') $SamplerSha256",
                          "$sampler = [IO.File]::ReadAllBytes((Join-Path $Stage 'sampler.ps1'))"),
                         ("[IO.File]::WriteAllBytes((Join-Path $Root 'sampler.ps1'), $sampler)",
                          "Copy-Item (Join-Path $Stage 'sampler.ps1') $Root"),
                         ("SetAccessRuleProtection($true, $false)", "SetAccessRuleProtection($false, $true)"),
                         ("-UserId $SidSystem", "-UserId $UserSid"),
                         ("Ensure-Dir $Data $null @()", "Ensure-Dir $Data $UserSid @()"),
                         ("    Assert-Trusted $path $alsoMayWrite\n}",
                          "    Assert-Trusted $path $alsoMayWrite\n    Set-Acl -LiteralPath $path -AclObject (New-Acl $true $extraSid)\n}")):
            self.broken(install_rules, "install.ps1", old, new)

    def test_constants(self):
        s, i, c = read("sampler.ps1"), read("install.ps1"), cli_text()
        self.assertTrue(constants_agree(s.replace("ProgramData", "ProgramDat"), i, c))
        self.assertTrue(constants_agree(s, i.replace("$TaskName = 'thermal-log'",
                                                     "$TaskName = 'other'"), c))
        self.assertTrue(constants_agree(s, i.replace("-ExecutionPolicy Bypass -File",
                                                     "-File"), c))
        self.assertTrue(constants_agree(s, i, c.replace(r'TASK = r"\dotclaude\thermal-log"',
                                                        r'TASK = r"\thermal-log"')))


if __name__ == "__main__":
    unittest.main()
