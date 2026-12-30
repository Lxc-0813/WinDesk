# Run as the Windows user paired over SSH, from the extracted worker package.
param([Parameter(Mandatory=$true)][string]$Codex,
      [string]$Python = (Get-Command python.exe -ErrorAction Stop).Source)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows only' }
$Python = (Resolve-Path $Python).Path
$Codex = (Resolve-Path $Codex).Path
if ($Python -like '*WindowsApps*') { throw 'Use an installed Python 3.9+, not the Store alias' }
& $Python -I -c 'import sys,sqlite3; assert sys.version_info >= (3,9)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.9+ with sqlite3 required' }
$root = Join-Path $env:LOCALAPPDATA 'WinDeskPreview\Resident'
$task = 'WinDesk Preview Resident'
if ((Test-Path $root) -or (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue)) {
    throw 'This preview service already exists. No files or scheduled tasks were replaced.'
}
New-Item -ItemType Directory -Force $root | Out-Null
# Limit private task data to this user, SYSTEM and administrators.
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $root /inheritance:r /grant:r "*${sid}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Unable to protect worker directory' }
foreach ($name in @('desk.py','common.py','resident.py','governance.py')) {
    Copy-Item (Join-Path $PSScriptRoot $name) (Join-Path $root $name) -Force
}
$utf8 = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $root 'python.path'), $Python, $utf8)
# Only the local CLI and a placeholder project are needed by the worker.
$config = @{codex=$Codex; project='C:\WinDesk-Placeholder'} | ConvertTo-Json -Compress
[IO.File]::WriteAllText((Join-Path $root 'host.json'), $config, $utf8)
$action = New-ScheduledTaskAction -Execute $Python -Argument ('-I "' + (Join-Path $root 'resident.py') + '" serve') -WorkingDirectory $root
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
Start-ScheduledTask -TaskName $task
Start-Sleep -Seconds 3
if ((Get-ScheduledTask -TaskName $task).State -ne 'Running') { throw 'Worker did not start. Check Task Scheduler.' }
Write-Host 'WinDesk Preview resident worker installed. Keep Windows signed in and awake. Locking the screen is supported.'
