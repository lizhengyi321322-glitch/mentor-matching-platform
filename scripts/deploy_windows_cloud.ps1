# Run on the selected ECS after its Python setup has completed.
# Public web traffic uses outbound relays. This script opens no inbound port.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$source = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$target = Join-Path $env:ProgramData 'YanluDemo'
if ($source -eq $target) { throw 'Run the initial deployment from the extracted source directory.' }
if (-not (Test-Path -LiteralPath (Join-Path $source '.venv\Scripts\python.exe'))) { throw 'Finish the Python setup first.' }
$sourcePython = Join-Path $source '.venv\Scripts\python.exe'
& $sourcePython -c 'import flask, waitress, openpyxl'
if ($LASTEXITCODE -ne 0) { throw 'Application dependencies are not installed yet.' }
if (Get-ScheduledTask -TaskName 'YanluDemo-Cloud' -ErrorAction SilentlyContinue) {
    throw 'The cloud task already exists. Inspect the running deployment before updating it.'
}
New-Item -ItemType Directory -Force -Path $target | Out-Null
foreach ($file in @('app.py','demo_access.py','serve.py','seed.json','requirements.txt')) {
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $target -Force
}
foreach ($folder in @('templates','static','scripts','.runtime')) {
    Copy-Item -LiteralPath (Join-Path $source $folder) -Destination $target -Recurse -Force
}
$python = Join-Path $target '.runtime\python.exe'
& $python -m venv (Join-Path $target '.venv')
if ($LASTEXITCODE -ne 0) { throw 'Could not create the service virtual environment.' }
Copy-Item -Path (Join-Path $source '.venv\Lib\site-packages\*') -Destination (Join-Path $target '.venv\Lib\site-packages') -Recurse -Force
$servicePython = Join-Path $target '.venv\Scripts\python.exe'
& $servicePython -c 'import flask, waitress, openpyxl'
if ($LASTEXITCODE -ne 0) { throw 'The service environment did not pass dependency verification.' }
if (-not (Test-Path -LiteralPath (Join-Path $target '.env'))) {
    & $servicePython (Join-Path $target 'scripts\configure_demo.py') --local
    if ($LASTEXITCODE -ne 0) { throw 'Could not generate isolated cloud access credentials.' }
}
& $servicePython (Join-Path $target 'scripts\provision_public_logins.py')
if ($LASTEXITCODE -ne 0) { throw 'Could not provision or verify the synthetic demo login accounts.' }
$tools = Join-Path $source 'instance\tools'
if (Test-Path -LiteralPath (Join-Path $tools 'cloudflared.exe')) {
    New-Item -ItemType Directory -Force -Path (Join-Path $target 'instance\tools') | Out-Null
    Copy-Item -LiteralPath (Join-Path $tools 'cloudflared.exe') -Destination (Join-Path $target 'instance\tools\cloudflared.exe') -Force
}
# Restrict the deployment code to administrators and SYSTEM. The low-privilege
# service account can read code and write only the data/log directory.
& icacls.exe $target /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-19:(OI)(CI)RX' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict deployment directory permissions.' }
& icacls.exe (Join-Path $target 'instance') /grant '*S-1-5-19:(OI)(CI)M' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not grant service data-directory permissions.' }
$action = New-ScheduledTaskAction -Execute (Join-Path $target '.venv\Scripts\pythonw.exe') -Argument 'scripts\cloud_supervisor.py' -WorkingDirectory $target
$trigger = New-ScheduledTaskTrigger -AtStartup
$principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'YanluDemo-Cloud' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Restricted synthetic-data demo with outbound temporary HTTPS relay and daily database backup.' | Out-Null
Start-ScheduledTask -TaskName 'YanluDemo-Cloud'
Write-Output ('Cloud deployment created in '+$target)
Write-Output 'Access codes are stored privately in instance\deployment-access.txt.'
Write-Output 'The temporary URL is written to instance\public-url.txt after relay connection.'
