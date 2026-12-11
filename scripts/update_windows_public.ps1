# Update the existing cloud deployment, retaining its database, keys and relay.
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$target = Join-Path $env:ProgramData 'YanluDemo'
$python = Join-Path $target '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'The cloud deployment was not found.' }
$files = @('app.py','demo_access.py','templates\base.html','templates\login.html','templates\access.html')
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backup = Join-Path $target ('instance\deployment-backups\'+$stamp)
New-Item -ItemType Directory -Force -Path $backup | Out-Null
foreach ($file in $files) {
    $destination = Join-Path $backup $file
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
    Copy-Item -LiteralPath (Join-Path $target $file) -Destination $destination
}
Copy-Item -LiteralPath (Join-Path $target '.env') -Destination (Join-Path $backup '.env')
& $python (Join-Path $target 'scripts\backup_demo.py') --database (Join-Path $target 'instance\restricted-demo\yanlu.sqlite3') --directory (Join-Path $backup 'database')
if ($LASTEXITCODE -ne 0) { throw 'Pre-update database backup failed.' }
Copy-Item -LiteralPath (Join-Path $source 'scripts\provision_public_logins.py') -Destination (Join-Path $target 'scripts\provision_public_logins.py') -Force
& $python (Join-Path $target 'scripts\provision_public_logins.py')
if ($LASTEXITCODE -ne 0) { throw 'Demo login provisioning failed; application files were not changed.' }
foreach ($file in $files) { Copy-Item -LiteralPath (Join-Path $source $file) -Destination (Join-Path $target $file) -Force }
$envFile=Join-Path $target '.env'
$config=[IO.File]::ReadAllText($envFile)
$config=[regex]::Replace($config,'(?m)^YANLU_PUBLIC_BROWSING=.*\r?\n?','')
[IO.File]::WriteAllText($envFile,$config.TrimEnd()+"`nYANLU_PUBLIC_BROWSING='1'`n",(New-Object Text.UTF8Encoding($false)))
# Restart only the app behind port 3010. The relay and its assigned URL remain running.
$listeners=@(Get-NetTCPConnection -LocalPort 3010 -State Listen -ErrorAction SilentlyContinue)
foreach ($listener in $listeners) {
    $process=Get-CimInstance Win32_Process -Filter ('ProcessId = '+$listener.OwningProcess)
    if (-not $process.ExecutablePath -or -not $process.ExecutablePath.StartsWith($target+'\',[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Port 3010 belongs to an unexpected process. No process was stopped.'
    }
    & taskkill.exe /PID $listener.OwningProcess /T /F | Out-Null
}
$ready=$false
for($attempt=0;$attempt -lt 30;$attempt++) {
    Start-Sleep -Seconds 2
    try {
        $response=Invoke-WebRequest -Uri 'http://127.0.0.1:3010/' -UseBasicParsing -TimeoutSec 3 -MaximumRedirection 0
        if($response.StatusCode -eq 200 -and $response.Content -match 'class="card-grid"') { $ready=$true;break }
    } catch {}
}
if(-not $ready) { throw ('Public browsing did not pass verification. Code backup: '+$backup) }
@{public_browsing=$true;app_restart_verified=$true;backup=$backup;updated=(Get-Date).ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'instance\public-update-status.json') -Encoding UTF8
Write-Output 'Cloud homepage and mentor profiles now allow anonymous browsing. Password login and separate owner verification are enabled.'
