# Only emit a validated loopback port and a model identifier. Never emit config contents.
$ErrorActionPreference = 'Stop'
try {
    $dir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $section = ''
    $model = ''
    $provider = 'openai'
    $routes = @{}
    foreach ($line in [IO.File]::ReadLines((Join-Path $dir 'config.toml'))) {
        if ($line -match '^\s*\[([^\]]+)\]') { $section = $Matches[1]; continue }
        if ($line -notmatch '^\s*(model|model_provider|openai_base_url|base_url)\s*=\s*["'']([^"'']+)["'']') { continue }
        $key = $Matches[1]
        $v = $Matches[2]
        if (!$section) {
            if ($key -eq 'model') { $model = $v }
            if ($key -eq 'model_provider') { $provider = $v }
            if ($key -eq 'openai_base_url') { $routes['openai'] = $v }
        } elseif ($section -match '^model_providers\.([a-zA-Z0-9_-]+)$' -and $key -eq 'base_url') {
            $routes[$Matches[1]] = $v
        }
    }
    if ($model -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,119}$' -or
        [string]$routes[$provider] -notmatch '^http://(?:127\.0\.0\.1|localhost):([0-9]{2,5})/v1/?$') {
        [Console]::WriteLine('NO_ROUTE'); exit
    }
    $port = [int]$Matches[1]
    $pids = @(Get-Process -Name 'cc-switch' -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
    foreach ($entry in (netstat.exe -ano -p TCP)) {
        if ($entry -match "^\s*TCP\s+127\.0\.0\.1:$port\s+0\.0\.0\.0:0\s+\S+\s+(\d+)\s*$" -and
            $pids -contains [int]$Matches[1]) {
            [Console]::WriteLine("ROUTE $port $model"); exit
        }
    }
    [Console]::WriteLine('NO_LISTENER')
} catch { [Console]::WriteLine('NO_ROUTE') }
