# Find a usable Python 3.10-3.12 (64-bit)
# Prints the path of the first usable one to stdout. Prints why others were rejected to stderr.
$ErrorActionPreference = 'SilentlyContinue'
# The app reads this output as UTF-8 (folder names may not be English).
if ($env:PYTHONUTF8) { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 }
$root  = Split-Path -Parent $PSScriptRoot
$check = Join-Path $PSScriptRoot 'pycheck.py'
$cand  = New-Object System.Collections.Generic.List[string]

# 1) Private Python from an earlier setup run
$cand.Add((Join-Path $root 'runtime\python\python.exe'))

# 2) py launcher
if (Get-Command py.exe) {
    foreach ($line in (& py.exe -0p 2>$null)) {
        if ($line -match '([A-Za-z]:\\.*?python\.exe)') { $cand.Add($Matches[1]) }
    }
}

# 3) Registry (python.org installs, any user/all users)
foreach ($hive in 'HKCU:', 'HKLM:') {
    foreach ($sub in 'SOFTWARE\Python\PythonCore', 'SOFTWARE\WOW6432Node\Python\PythonCore') {
        $k = "$hive\$sub"
        if (Test-Path $k) {
            foreach ($ver in (Get-ChildItem $k)) {
                $ip = Get-ItemProperty (Join-Path $ver.PSPath 'InstallPath')
                if ($ip.ExecutablePath) { $cand.Add($ip.ExecutablePath) }
                elseif ($ip.'(default)') { $cand.Add((Join-Path $ip.'(default)' 'python.exe')) }
            }
        }
    }
}

# 4) Standard install folders
foreach ($pat in "$env:LOCALAPPDATA\Programs\Python\Python3*", "$env:ProgramFiles\Python3*", "${env:ProgramFiles(x86)}\Python3*", "C:\Python3*") {
    foreach ($d in (Get-ChildItem -Path $pat -Directory)) { $cand.Add((Join-Path $d.FullName 'python.exe')) }
}

# 5) PATH
foreach ($p in (& where.exe python 2>$null)) { $cand.Add($p) }
foreach ($p in (& where.exe python3 2>$null)) { $cand.Add($p) }

$seen = @{}
foreach ($p in $cand) {
    if (-not $p) { continue }
    $key = $p.ToLowerInvariant()
    if ($seen.ContainsKey($key)) { continue }
    $seen[$key] = $true
    if (-not (Test-Path $p)) { continue }
    if ($p -match 'WindowsApps' -and (Get-Item $p).Length -eq 0) { continue }   # Microsoft Store alias stub
    $out = (& $p $check 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $out) { Write-Output $out; exit 0 }
    [Console]::Error.WriteLine("  Skipped $p : $out")
}
exit 1
