param(
    [switch]$Release,
    [string]$CruxBin = ""
)
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $CruxBin) {
    if ($env:CRUX_BIN) {
        $CruxBin = $env:CRUX_BIN
    } else {
        $CruxBin = 'C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe'
    }
}
if (-not (Test-Path -LiteralPath $CruxBin)) {
    throw "crux binary not found: $CruxBin (set CRUX_BIN or pass -CruxBin)"
}

$manifest = Join-Path $repoRoot 'clynx.toml'
$lockFile = Join-Path $repoRoot 'clynx.lock'
$lockArgs = @('--offline')
if (Test-Path -LiteralPath $lockFile) {
    $lockArgs += '--locked'
}

$extra = @()
if ($Release) { $extra += '--release' }

Write-Host "[check] crux version:" (& $CruxBin --version)

Write-Host "[check] crux check $($lockArgs -join ' ')"
& $CruxBin check @lockArgs --manifest-path $manifest
if ($LASTEXITCODE -ne 0) { throw "crux check failed ($LASTEXITCODE)" }

Write-Host "[check] crux test $($lockArgs -join ' ') $($extra -join ' ')"
& $CruxBin test @lockArgs --manifest-path $manifest @extra
if ($LASTEXITCODE -ne 0) { throw "crux test failed ($LASTEXITCODE)" }

Write-Host "[check] ALL PASS"
