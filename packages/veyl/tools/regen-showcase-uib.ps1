param(
    [string]$CruxBin = 'C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe'
)
$ErrorActionPreference = 'Stop'

& $CruxBin build --offline --release --manifest-path (Join-Path $PSScriptRoot '../tools/veyl-showcase/clynx.toml')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& (Join-Path $PSScriptRoot '../tools/veyl-showcase/.clynx/build/release/veyl_showcase.exe') --emit-uib
exit $LASTEXITCODE
