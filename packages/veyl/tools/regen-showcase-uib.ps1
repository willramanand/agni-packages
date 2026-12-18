param(
    [string]$AgniBin = ""
)
$ErrorActionPreference = 'Stop'

if (-not $AgniBin) { $AgniBin = $env:AGNI_BIN }
if (-not $AgniBin) { $AgniBin = $env:AGNI }
if (-not $AgniBin) { $AgniBin = 'agni' }
$AgniBin = (Get-Command -Name $AgniBin -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

& $AgniBin build --offline --release --manifest-path (Join-Path $PSScriptRoot '../tools/veyl-showcase/agni.toml')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& (Join-Path $PSScriptRoot '../tools/veyl-showcase/.agni/build/release/veyl_showcase.exe') --emit-uib
exit $LASTEXITCODE
