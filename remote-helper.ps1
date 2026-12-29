# Fixed Windows remote helper entrypoint. Requests arrive on stdin JSON only.
$ErrorActionPreference = 'Stop'
try {
    $raw = [Console]::In.ReadToEnd()
    $req = $raw | ConvertFrom-Json
    $root = [IO.Path]::GetFullPath([string]$req.root)
    function Assert-Inside([string]$p) {
        $full = [IO.Path]::GetFullPath($p)
        $r = $root.TrimEnd('\')
        if ($full -ine $r -and -not $full.StartsWith($r + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Path outside project root'
        }
        return $full
    }
    $op = [string]$req.op
    switch ($op) {
        'fs_list' {
            $dir = if ($req.path) { Assert-Inside ([string]$req.path) } else { $root }
            $items = @(Get-ChildItem -LiteralPath $dir -Force | Where-Object { $_.Name -ne '.git' } | ForEach-Object {
                @{
                    name = $_.Name
                    path = $_.FullName
                    is_dir = [bool]$_.PSIsContainer
                    size = if ($_.PSIsContainer) { 0 } else { [int64]$_.Length }
                    mtime = [double]([DateTimeOffset]$_.LastWriteTimeUtc).ToUnixTimeSeconds()
                }
            })
            @{ path = $dir; entries = $items } | ConvertTo-Json -Compress -Depth 4
        }
        'fs_preview' {
            $file = Assert-Inside ([string]$req.path)
            $info = Get-Item -LiteralPath $file
            $bytes = [IO.File]::ReadAllBytes($file)
            $limit = [Math]::Min($bytes.Length, 262144)
            $slice = New-Object byte[] $limit
            [Array]::Copy($bytes, 0, $slice, 0, $limit)
            $text = [Text.Encoding]::UTF8.GetString($slice)
            @{ path = $file; name = $info.Name; kind = 'text'; size = [int64]$info.Length; content = $text; truncated = ($bytes.Length -gt 262144) } | ConvertTo-Json -Compress
        }
        'git_status' {
            Push-Location $root
            try {
                $ok = (git rev-parse --is-inside-work-tree 2>$null)
                if ($LASTEXITCODE -ne 0 -or $ok -ne 'true') {
                    @{ is_repo = $false; branch = ''; files = @() } | ConvertTo-Json -Compress
                } else {
                    $branch = [string](git rev-parse --abbrev-ref HEAD 2>$null)
                    $st = @(git status --porcelain=v1 -uall 2>$null)
                    $files = @()
                    foreach ($line in $st) {
                        if ($line.Length -lt 4) { continue }
                        $code = $line.Substring(0,2)
                        $rel = $line.Substring(3).Trim().Trim('"')
                        $files += @{ path = $rel; status = $(if ($code -eq '??') {'untracked'} else {$code.Trim()}); staged = ($code[0] -ne ' ' -and $code[0] -ne '?'); additions = 0; deletions = 0; is_binary = $false }
                    }
                    @{ is_repo = $true; branch = $branch.Trim(); files = $files } | ConvertTo-Json -Compress -Depth 4
                }
            } finally { Pop-Location }
        }
        'git_diff' {
            Push-Location $root
            try {
                $args = @('diff')
                if ($req.staged) { $args += '--cached' }
                if ($req.file) { $args += '--'; $args += [string]$req.file }
                $diff = (git @args 2>$null) -join "`n"
                @{ file = [string]$req.file; staged = [bool]$req.staged; diff = $diff } | ConvertTo-Json -Compress
            } finally { Pop-Location }
        }
        default {
            @{ error = ('Unsupported op: ' + $op) } | ConvertTo-Json -Compress
        }
    }
} catch {
    @{ error = $_.Exception.Message } | ConvertTo-Json -Compress
    exit 1
}
