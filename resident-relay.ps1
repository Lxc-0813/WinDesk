# Fixed entrypoint. Requests travel on stdin, never in a PowerShell command.
$ErrorActionPreference = 'Stop'
try {
    $root = Join-Path $env:LOCALAPPDATA 'WinDeskPreview\Resident'
    $python = [IO.File]::ReadAllText((Join-Path $root 'python.path')).Trim()
    & $python -I (Join-Path $root 'resident.py') relay
    if ($LASTEXITCODE -ne 0) { exit 1 }
} catch { [Console]::WriteLine('{"error":"Windows 常驻服务不可用，请先安装"}'); exit 1 }
