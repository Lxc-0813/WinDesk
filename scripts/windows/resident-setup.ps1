# Fixed SSH deployment entrypoint. Input is a JSON object with an optional archive.
$ErrorActionPreference = 'Stop'
try {
    $request = [Console]::In.ReadLine() | ConvertFrom-Json
    $python = $null
    foreach ($command in @('python.exe','python3.exe','py.exe')) {
        $candidate = Get-Command $command -ErrorAction SilentlyContinue
        if (!$candidate -or $candidate.Source -like '*WindowsApps*') { continue }
        $args = @('-I','-c','import sys,sqlite3; assert sys.version_info >= (3,9); print(sys.executable)')
        if ($command -eq 'py.exe') { $args = @('-3') + $args }
        $found = & $candidate.Source @args 2>$null
        if ($LASTEXITCODE -eq 0 -and $found) { $python = [string]($found | Select-Object -Last 1); break }
    }
    if (!$python) { throw 'Windows requires installed Python 3.9+ with sqlite3 on PATH' }
    if ($request.op -eq 'check') {
        @{ok=$true; python=$python; service=([bool](Get-ScheduledTask -TaskName 'WinDesk Preview Resident' -ErrorAction SilentlyContinue))} | ConvertTo-Json -Compress
        exit
    }
    if ($request.op -ne 'install') { throw 'Unsupported deployment action' }
    $temp = Join-Path $env:TEMP ('WinDesk-Resident-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory $temp | Out-Null
    try {
        $zip = Join-Path $temp 'worker.zip'
        [IO.File]::WriteAllBytes($zip, [Convert]::FromBase64String($request.archive))
        Expand-Archive -Path $zip -DestinationPath (Join-Path $temp 'worker')
        & (Join-Path $temp 'worker\install-resident.ps1') -Codex $request.codex -Python $python | Out-Null
        @{ok=$true} | ConvertTo-Json -Compress
    } finally {
        Remove-Item -Recurse -Force $temp
    }
} catch {
    @{error=$_.Exception.Message} | ConvertTo-Json -Compress
    exit 1
}
