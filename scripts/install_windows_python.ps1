# Invoked by setup-windows.cmd. Installs only into this project directory.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$runtime = Join-Path $projectRoot '.runtime'
$python = Join-Path $runtime 'python.exe'
if (Test-Path -LiteralPath $python) {
    & $python --version
    if ($LASTEXITCODE -ne 0) { throw 'Existing project Python did not start.' }
    exit 0
}
$work = Join-Path $projectRoot 'instance'
New-Item -ItemType Directory -Force -Path $work | Out-Null
$installer = Join-Path $work 'python-3.12.10-amd64.exe'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Write-Host 'Downloading Python from python.org...'
Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $installer -UseBasicParsing -TimeoutSec 180
$signature = Get-AuthenticodeSignature -LiteralPath $installer
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
    throw 'Python installer signature verification failed. Installation was not started.'
}
$arguments = @('/quiet', 'InstallAllUsers=0', 'Include_launcher=0', 'Include_test=0', 'PrependPath=0', ('TargetDir="' + $runtime + '"'))
Write-Host 'Installing the verified Python package into the project directory...'
$process = Start-Process -FilePath $installer -ArgumentList $arguments -Wait -PassThru -WindowStyle Hidden
if ($process.ExitCode -notin @(0,3010)) { throw ('Python installer failed: ' + $process.ExitCode) }
if (-not (Test-Path -LiteralPath $python)) { throw 'Python executable was not created.' }
& $python --version
if ($LASTEXITCODE -ne 0) { throw 'Python installation could not be verified.' }
