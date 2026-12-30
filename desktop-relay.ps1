# Fixed SSH entrypoint for WinDesk Session 0 -> Session 1 Computer Use.
$ErrorActionPreference = 'Stop'
try {
    $root = Join-Path $env:LOCALAPPDATA 'WinDeskPreview\DesktopAgent'
    $python = [IO.File]::ReadAllText((Join-Path $root 'python.path')).Trim()
    $state = Join-Path $root 'state'
    & $python -I (Join-Path $root 'desktop_service.py') relay --state $state
    if ($LASTEXITCODE -ne 0) { exit 1 }
} catch {
    [Console]::WriteLine('{"error":"Windows 桌面代理未安装或不可用，请参考 DESKTOP_AGENT.md 安装"}')
    exit 1
}
