# Install WinDesk Session 0 Desktop Service + Session 1 Interactive Desktop Agent.
param(
    [string]$Python = (Get-Command python.exe -ErrorAction Stop).Source,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Windows only' }
$Python = (Resolve-Path $Python).Path
if ($Python -like '*WindowsApps*') { throw 'Use an installed Python 3.9+, not the Store alias' }
& $Python -I -c 'import sys; assert sys.version_info >= (3,9)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.9+ required' }

$root = Join-Path $env:LOCALAPPDATA 'WinDeskPreview\DesktopAgent'
$state = Join-Path $root 'state'
$svcTask = 'WinDesk Preview Desktop Service'
$agentTask = 'WinDesk Preview Desktop Agent'

if ((Test-Path $root) -and -not $Force) {
    throw 'DesktopAgent directory already exists. Pass -Force to update.'
}
New-Item -ItemType Directory -Force $root | Out-Null
New-Item -ItemType Directory -Force $state | Out-Null

# Restrict binaries, ipc.key, and audit logs to Current User, SYSTEM, and Administrators.
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $root /inheritance:r /grant:r "*${sid}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Unable to protect DesktopAgent directory' }

$files = @('common.py', 'automation.py', 'desktop_ipc.py', 'desktop_win32.py', 'desktop_browser.py', 'desktop_agent.py', 'desktop_service.py')
foreach ($name in $files) {
    Copy-Item (Join-Path $PSScriptRoot $name) (Join-Path $root $name) -Force
}
$utf8 = New-Object Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Join-Path $root 'python.path'), $Python, $utf8)

$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

$svcAction = New-ScheduledTaskAction -Execute $Python -Argument ('-I "' + (Join-Path $root 'desktop_service.py') + '" serve --state "' + $state + '"') -WorkingDirectory $root
$svcTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$svcPrincipal = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
Register-ScheduledTask -TaskName $svcTask -Action $svcAction -Trigger $svcTrigger -Principal $svcPrincipal -Settings $settings -Force | Out-Null

$agentAction = New-ScheduledTaskAction -Execute $Python -Argument ('-I "' + (Join-Path $root 'desktop_agent.py') + '" serve --state "' + $state + '"') -WorkingDirectory $root
$agentTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$agentPrincipal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $agentTask -Action $agentAction -Trigger $agentTrigger -Principal $agentPrincipal -Settings $settings -Force | Out-Null

Start-ScheduledTask -TaskName $svcTask
Start-ScheduledTask -TaskName $agentTask
Start-Sleep -Seconds 3
& $Python -I (Join-Path $root 'desktop_service.py') health --state $state
Write-Host 'WinDesk Preview Desktop Agent installed (Session 0 broker + Session 1 interactive agent).'
