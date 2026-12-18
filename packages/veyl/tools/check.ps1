param(
    [switch]$Release,
    [string]$AgniBin = ""
)
$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $AgniBin) { $AgniBin = $env:AGNI_BIN }
if (-not $AgniBin) { $AgniBin = $env:AGNI }
if (-not $AgniBin) { $AgniBin = 'agni' }
$AgniBin = (Get-Command -Name $AgniBin -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

$manifest = Join-Path $repoRoot 'agni.toml'
$lockFile = Join-Path $repoRoot 'agni.lock'
$lockArgs = @('--offline')
if (Test-Path -LiteralPath $lockFile) {
    $lockArgs += '--locked'
}

$extra = @()
if ($Release) { $extra += '--release' }

Write-Host "[check] agni version:" (& $AgniBin --version)

Write-Host "[check] agni check $($lockArgs -join ' ')"
& $AgniBin check @lockArgs --manifest-path $manifest
if ($LASTEXITCODE -ne 0) { throw "agni check failed ($LASTEXITCODE)" }

Write-Host "[check] agni test $($lockArgs -join ' ') $($extra -join ' ')"
& $AgniBin test @lockArgs --manifest-path $manifest @extra
if ($LASTEXITCODE -ne 0) { throw "agni test failed ($LASTEXITCODE)" }

Write-Host "[check] ALL PASS"
