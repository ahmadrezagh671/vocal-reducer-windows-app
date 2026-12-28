# Installs Python (version from config.json) for the CURRENT USER into <app>\runtime\python.
# No admin rights, no PATH changes, no file associations.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$tmp = $null
$code = 0
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $root = Split-Path -Parent $PSScriptRoot
    $cfg = Get-Content (Join-Path $root 'config.json') -Raw | ConvertFrom-Json
    $target = Join-Path $root 'runtime\python'
    $tmp = Join-Path $env:TEMP ('dvr_python_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tmp | Out-Null
    $installer = Join-Path $tmp 'python-installer.exe'

    Write-Host "Downloading Python $($cfg.python.version) from python.org ..."
    Invoke-WebRequest -Uri $cfg.python.installer_url -OutFile $installer -UseBasicParsing

    $sig = Get-AuthenticodeSignature $installer
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
        throw "The downloaded installer is not signed by the Python Software Foundation (signature status: $($sig.Status))."
    }
    Write-Host "Installer signature verified. Installing Python (1-2 minutes) ..."
    $argList = @('/quiet', 'InstallAllUsers=0', "TargetDir=`"$target`"", 'PrependPath=0', 'Shortcuts=0',
                 'Include_launcher=0', 'InstallLauncherAllUsers=0', 'Include_test=0', 'Include_doc=0',
                 'AssociateFiles=0', 'Include_pip=1', 'Include_tcltk=1')
    $p = Start-Process -FilePath $installer -ArgumentList $argList -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "The Python installer exited with code $($p.ExitCode)." }
    if (-not (Test-Path (Join-Path $target 'python.exe'))) { throw "python.exe was not found after installation." }
    Write-Host "Python installed in $target"
} catch {
    Write-Host ""
    Write-Host "ERROR: $($_.Exception.Message)"
    if ($_.Exception.Message -match '1638') {
        Write-Host ""
        Write-Host "Windows says a Python 3.12 is ALREADY installed, but this setup could not use it."
        Write-Host "Look at the 'Skipped ... : reason' lines printed above - the most common cause is that tkinter is missing."
        Write-Host "Fix: Windows Settings > Apps > Python 3.12 > Modify > Modify > tick 'tcl/tk and IDLE' and 'pip' > Next > Install,"
        Write-Host "then try the setup again."
    } else {
        Write-Host "Check your internet connection / antivirus, or install Python 3.12 (64-bit) manually from"
        Write-Host "https://www.python.org/downloads/ and try the setup again."
    }
    $code = 1
}
if ($tmp -and (Test-Path $tmp)) { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
exit $code
