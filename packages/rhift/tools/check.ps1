param(
    [switch]$Release,
    [switch]$SkipLinux,
    [switch]$SkipShaders,
    [switch]$SkipSamples,
    [switch]$SkipCapi,
    [switch]$Fast,
    [switch]$TutorialParity,
    [int]$Jobs = 4,
    [string]$AgniBin = ""
)
$ErrorActionPreference = 'Stop'

if ($Fast) {
    $SkipLinux = $true
    $SkipShaders = $true
    Write-Host "[check] FAST MODE (-SkipLinux -SkipShaders)"
}
if ($Jobs -lt 1) { $Jobs = 1 }

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $AgniBin) { $AgniBin = $env:AGNI_BIN }
if (-not $AgniBin) { $AgniBin = $env:AGNI }
if (-not $AgniBin) { $AgniBin = 'agni' }
$AgniBin = (Get-Command -Name $AgniBin -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

$manifest = Join-Path $repoRoot 'agni.toml'
$extra = @()
if ($Release) { $extra += '--release' }
$profileDir = if ($Release) { 'release' } else { 'dev' }
$totalSw = [System.Diagnostics.Stopwatch]::StartNew()
$timings = [System.Collections.Generic.List[object]]::new()

function Add-Timing([string]$Name, [double]$Seconds) {
    $timings.Add([PSCustomObject]@{ Stage = $Name; Seconds = $Seconds })
}

function Invoke-LoggedStep([string]$Name, [scriptblock]$Action) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    & $Action
    $sw.Stop()
    Add-Timing $Name $sw.Elapsed.TotalSeconds
}

function Format-CommandArgs([string[]]$ArgList) {
    return ($ArgList | ForEach-Object {
        if ($_ -match '[\s"]') {
            '"' + ($_ -replace '"', '\"') + '"'
        } else {
            $_
        }
    }) -join ' '
}

function Invoke-ParallelProcessBatch {
    param(
        [Parameter(Mandatory = $true)]
        [array]$Specs,
        [int]$MaxConcurrent = 4,
        [string]$StageName = "parallel"
    )
    if ($Specs.Count -eq 0) { return }
    $stageSw = [System.Diagnostics.Stopwatch]::StartNew()
    $tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("rhift-gate-" + [System.Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
    try {
        $pending = [System.Collections.Generic.Queue[object]]::new()
        foreach ($s in $Specs) { $pending.Enqueue($s) }
        $running = [System.Collections.Generic.List[object]]::new()
        $completed = [System.Collections.Generic.List[object]]::new()

        while ($pending.Count -gt 0 -or $running.Count -gt 0) {
            while ($pending.Count -gt 0 -and $running.Count -lt $MaxConcurrent) {
                $spec = $pending.Dequeue()
                $safeName = ($spec.Name -replace '[^A-Za-z0-9_.-]', '_')
                $outPath = Join-Path $tmpDir "$($safeName)_$($completed.Count + $running.Count).out.log"
                $errPath = Join-Path $tmpDir "$($safeName)_$($completed.Count + $running.Count).err.log"
                $psi = [System.Diagnostics.ProcessStartInfo]::new()
                $psi.FileName = $spec.Exe
                $psi.Arguments = (Format-CommandArgs $spec.Args)
                $psi.WorkingDirectory = if ($spec.ContainsKey('Cwd') -and $spec.Cwd) { $spec.Cwd } else { $repoRoot }
                $psi.UseShellExecute = $false
                $psi.RedirectStandardOutput = $true
                $psi.RedirectStandardError = $true
                $psi.CreateNoWindow = $true
                if ($spec.ContainsKey('Env') -and $spec.Env) {
                    foreach ($kv in $spec.Env.GetEnumerator()) {
                        $psi.Environment[$kv.Key] = [string]$kv.Value
                    }
                }
                $proc = [System.Diagnostics.Process]::new()
                $proc.StartInfo = $psi
                $sw = [System.Diagnostics.Stopwatch]::StartNew()
                [void]$proc.Start()
                $outTask = $proc.StandardOutput.ReadToEndAsync()
                $errTask = $proc.StandardError.ReadToEndAsync()
                $running.Add([PSCustomObject]@{
                    Spec = $spec
                    Proc = $proc
                    OutTask = $outTask
                    ErrTask = $errTask
                    Stopwatch = $sw
                })
            }

            Start-Sleep -Milliseconds 40
            for ($i = $running.Count - 1; $i -ge 0; $i--) {
                $item = $running[$i]
                if ($item.Proc.HasExited) {
                    $item.Stopwatch.Stop()
                    $outText = $item.OutTask.GetAwaiter().GetResult()
                    $errText = $item.ErrTask.GetAwaiter().GetResult()
                    $code = $item.Proc.ExitCode
                    $item.Proc.Dispose()
                    $completed.Add([PSCustomObject]@{
                        Name = $item.Spec.Name
                        ExitCode = $code
                        Stdout = $outText
                        Stderr = $errText
                        Seconds = $item.Stopwatch.Elapsed.TotalSeconds
                    })
                    $running.RemoveAt($i)
                }
            }
        }

        $failed = $null
        foreach ($item in $completed) {
            Write-Host ("[check] {0} finished in {1:F2}s (exit={2})" -f $item.Name, $item.Seconds, $item.ExitCode)
            if ($item.Stdout) { Write-Host $item.Stdout.TrimEnd() }
            if ($item.Stderr) { Write-Host $item.Stderr.TrimEnd() }
            if ($item.ExitCode -ne 0 -and -not $failed) {
                $failed = $item
            }
        }
        if ($failed) {
            throw "$($failed.Name) failed ($($failed.ExitCode))"
        }
    } finally {
        Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue
        $stageSw.Stop()
        Add-Timing $StageName $stageSw.Elapsed.TotalSeconds
    }
}

Write-Host "[check] agni version:" (& $AgniBin --version)
Write-Host "[check] parallel worker budget: Jobs=$Jobs"

# Stage 1: Parallel pre-flight verification (trust boundaries, shaders, layout parity, reject fixtures)
Write-Host "[check] Stage 1: pre-flight checks (bindings, shaders, layout parity, reject fixtures)"
$shaderFlag = if ($SkipShaders) { '--verify-lock' } else { '--check' }
$shaderManifest = Join-Path $repoRoot 'tools\shaders\agni.toml'
$shaderTool = Join-Path $repoRoot "tools\shaders\.agni\build\$profileDir\rhift_shader.exe"
Invoke-LoggedStep "Stage 1: Native shader catalog $shaderFlag" {
    Push-Location $repoRoot
    try {
        & $AgniBin build --offline --locked -j $Jobs --manifest-path $shaderManifest @extra
        if ($LASTEXITCODE -ne 0) { throw "rhift_shader build failed ($LASTEXITCODE)" }
        & $AgniBin test --offline --locked -j $Jobs --manifest-path $shaderManifest @extra
        if ($LASTEXITCODE -ne 0) { throw "rhift_shader tests failed ($LASTEXITCODE)" }
        & $shaderTool --catalog $shaderFlag
        if ($LASTEXITCODE -ne 0) { throw "shader catalog $shaderFlag failed ($LASTEXITCODE)" }
    } finally {
        Pop-Location
    }
}
$preflightSpecs = @(
    @{ Name = 'test_gen_bindings.py'; Exe = 'python'; Args = @('-I', (Join-Path $repoRoot 'tests\test_gen_bindings.py')) },
    @{ Name = 'gen-bindings.py --verify-layout'; Exe = 'python'; Args = @('-I', (Join-Path $repoRoot 'tools\gen-bindings.py'), '--verify-layout', '--agni', $AgniBin) },
    @{ Name = 'window-reject.py'; Exe = 'python'; Args = @('-I', (Join-Path $repoRoot 'window\tests\check-reject.py'), '--agni', $AgniBin) },
    @{ Name = 'check-reject.py'; Exe = 'python'; Args = @('-I', (Join-Path $repoRoot 'tools\check-reject.py'), '--agni', $AgniBin) }
)
Invoke-ParallelProcessBatch -Specs $preflightSpecs -MaxConcurrent $Jobs -StageName 'Stage 1: Pre-flight (parallel)'

# Stage 2: Root rhift build + integration tests (agni build covers checker; no redundant agni check)
$cpuCount = [Environment]::ProcessorCount
if ($cpuCount -lt 2) { $cpuCount = 4 }
$rootCodegenJobs = [string]$cpuCount

Invoke-LoggedStep 'Stage 2a: rhift build' {
    Write-Host "[check] agni build --offline --locked $($extra -join ' ')"
    & $AgniBin build --offline --locked -j $rootCodegenJobs --manifest-path $manifest @extra
    if ($LASTEXITCODE -ne 0) { throw "agni build failed ($LASTEXITCODE)" }
}
Invoke-LoggedStep 'Stage 2b: rhift test' {
    Write-Host "[check] agni test --offline --locked $($extra -join ' ')"
    & $AgniBin test --offline --locked -j $rootCodegenJobs --manifest-path $manifest @extra
    if ($LASTEXITCODE -ne 0) { throw "agni test failed ($LASTEXITCODE)" }
}

# Optional two-build Null comparison. Independent of the GPU sample stage.
if ($TutorialParity) {
    Invoke-LoggedStep 'Stage 2c: Ordered tutorial parity (release)' {
        & python -I (Join-Path $repoRoot 'tests\tutorial_parity.py') --agni $AgniBin
        if ($LASTEXITCODE -ne 0) { throw "tutorial_parity.py failed ($LASTEXITCODE)" }
    }
}

# Stage 3: Parallel downstream builds (samples + capi each have isolated .agni/ dirs)
$buildJobs = [string]([Math]::Max(2, [int][Math]::Floor($cpuCount / [Math]::Min($Jobs, 4))))
$downstreamBuildSpecs = @()

if (-not $SkipSamples) {
    $downstreamBuildSpecs += @(
        @{ Name = 'rhift_shaders test'; Exe = $AgniBin; Args = (@('test', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'shaders\agni.toml')) + $extra) },
        @{ Name = 'rhift_programs test'; Exe = $AgniBin; Args = (@('test', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'shaders\programs\agni.toml')) + $extra) },
        @{ Name = 'sample_common build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\common\agni.toml')) + $extra) },
        @{ Name = 'rhift_triangle build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\triangle\agni.toml')) + $extra) },
        @{ Name = 'vortex_demo build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\vortex_demo\agni.toml')) + $extra) },
        @{ Name = 'first_window build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\first_window\agni.toml')) + $extra) },
        @{ Name = 'lit_shadow_3d build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\lit_shadow_3d\agni.toml')) + $extra) },
        @{ Name = 'consumer_smoke build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\consumer_smoke\agni.toml')) + $extra) },
        @{ Name = 'rhift_tutorials build'; Exe = $AgniBin; Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'samples\tutorials\agni.toml')) + $extra) }
    )
}
if (-not $SkipCapi) {
    $downstreamBuildSpecs += @{
        Name = 'rhift_capi build'
        Exe = $AgniBin
        Args = (@('build', '--offline', '--locked', '-j', $buildJobs, '--manifest-path', (Join-Path $repoRoot 'capi\agni.toml')) + $extra)
    }
}
if ($downstreamBuildSpecs.Count -gt 0) {
    Write-Host "[check] Stage 3: downstream package builds ($($downstreamBuildSpecs.Count) packages, max concurrency=$Jobs)"
    Invoke-ParallelProcessBatch -Specs $downstreamBuildSpecs -MaxConcurrent $Jobs -StageName 'Stage 3: Downstream builds (parallel)'
}

# Stage 4: Sample runtime/GPU tests (sequential GPU execution avoids adapter/window contention)
if (-not $SkipSamples) {
    Invoke-LoggedStep 'Stage 4: Sample runtime & GPU tests' {
        $sampleTests = @(
            @{ Name = 'sample_common test'; Manifest = 'samples\common\agni.toml' },
            @{ Name = 'rhift_triangle test'; Manifest = 'samples\triangle\agni.toml' },
            @{ Name = 'vortex_demo test'; Manifest = 'samples\vortex_demo\agni.toml' },
            @{ Name = 'rhift_window test'; Manifest = 'window\agni.toml' },
            @{ Name = 'lit_shadow_3d test'; Manifest = 'samples\lit_shadow_3d\agni.toml' }
        )
        foreach ($st in $sampleTests) {
            Write-Host "[check] $($st.Name) $($extra -join ' ')"
            & $AgniBin test --offline --locked -j $rootCodegenJobs --manifest-path (Join-Path $repoRoot $st.Manifest) @extra
            if ($LASTEXITCODE -ne 0) { throw "$($st.Name) failed ($LASTEXITCODE)" }
        }

        Push-Location $repoRoot
        try {
            & $shaderTool $shaderFlag --source samples/first_window/shaders/triangle.slang `
                --out samples/first_window/src/shaders --program triangle --vertex vs_main --fragment ps_main
            if ($LASTEXITCODE -ne 0) { throw "first_window shader verification failed ($LASTEXITCODE)" }
        } finally { Pop-Location }
        $first = Join-Path $repoRoot "samples\first_window\.agni\build\$profileDir\first_window.exe"
        & $first --hidden
        if ($LASTEXITCODE -ne 0) { throw "first_window D3D12 failed ($LASTEXITCODE)" }
        & $first --hidden --vulkan
        if ($LASTEXITCODE -ne 0) { throw "first_window Vulkan failed ($LASTEXITCODE)" }
        Write-Host "[check] lit_shadow_3d offscreen run + consumer_smoke + rhift_tutorials"
        & (Join-Path $repoRoot "samples\lit_shadow_3d\.agni\build\$profileDir\lit_shadow_3d.exe") --offscreen --frames 2
        if ($LASTEXITCODE -ne 0) { throw "lit_shadow_3d offscreen run failed ($LASTEXITCODE)" }

        & (Join-Path $repoRoot "samples\consumer_smoke\.agni\build\$profileDir\consumer_smoke.exe")
        if ($LASTEXITCODE -ne 0) { throw "consumer_smoke run failed ($LASTEXITCODE)" }

        & (Join-Path $repoRoot "samples\tutorials\.agni\build\$profileDir\rhift_tutorials.exe")
        if ($LASTEXITCODE -ne 0) { throw "rhift_tutorials run failed ($LASTEXITCODE)" }

        & $AgniBin test --offline --locked -j $rootCodegenJobs --manifest-path (Join-Path $repoRoot 'samples\tutorials\agni.toml') @extra
        if ($LASTEXITCODE -ne 0) { throw "rhift_tutorials test failed ($LASTEXITCODE)" }
    }
}

# Stage 5: C ABI header/panic verify + parallel host C/C++ compile + host tests
if (-not $SkipCapi) {
    $rhiftH = Join-Path $repoRoot 'capi\include\rhift.h'
    if (-not (Test-Path -LiteralPath $rhiftH)) { throw "rhift.h was not generated" }
    if ((Select-String -Path $rhiftH -Pattern 'Vk[A-Z]|PFN_vk|ID3D12|DXGI_').Count -ne 0) {
        throw "internal Vulkan/D3D12/DXGI types leaked into capi/include/rhift.h"
    }
    Invoke-LoggedStep 'Stage 5a: C ABI panic manifest verify' {
        Write-Host "[check] rhift_capi --deny-panic-from manifest & allowlist verify"
        $panicArgs = @('--verify-manifest-only') + $extra
        & python -I (Join-Path $repoRoot 'tools\check-capi-panic.py') @panicArgs
        if ($LASTEXITCODE -ne 0) { throw "rhift_capi --deny-panic-from gate failed ($LASTEXITCODE)" }
    }

    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $clangExe = 'C:\Program Files\LLVM\bin\clang.exe'
    $clangppExe = 'C:\Program Files\LLVM\bin\clang++.exe'
    if (-not (Test-Path -LiteralPath $clangExe)) {
        $c = Get-Command clang.exe -ErrorAction SilentlyContinue
        if ($c) { $clangExe = $c.Source }
    }
    if (-not (Test-Path -LiteralPath $clangppExe)) {
        $cpp = Get-Command clang++.exe -ErrorAction SilentlyContinue
        if ($cpp) { $clangppExe = $cpp.Source }
    }
    if (-not ((Test-Path -LiteralPath $vswhere) -and (Test-Path -LiteralPath $clangExe) -and (Test-Path -LiteralPath $clangppExe))) {
        throw "clang/clang++/vswhere required for G4 C11/C++20/C++23 host tests"
    }

    $vsPath = (& $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath).Trim()
    $vcvars = Join-Path $vsPath 'VC\Auxiliary\Build\vcvars64.bat'
    $capiOut = Join-Path $repoRoot "capi\.agni\build\$profileDir"
    $capiInc = Join-Path $repoRoot 'capi\include'
    $capiLib = Join-Path $capiOut 'rhift.lib'
    $c11Src = Join-Path $repoRoot 'capi\tests\test_c11.c'
    $cppSrc = Join-Path $repoRoot 'capi\tests\test_cpp.cpp'
    $fuzzSrc = Join-Path $repoRoot 'capi\tests\fuzz_capi.c'

    # Capture MSVC environment once so the 4 clang/clang++ builds can run in parallel cleanly.
    $vcEnv = @{}
    $envLines = & cmd.exe /c "`"$vcvars`" >nul && set"
    if ($LASTEXITCODE -ne 0) { throw "vcvars64.bat failed ($LASTEXITCODE)" }
    foreach ($line in $envLines) {
        $eq = $line.IndexOf('=')
        if ($eq -gt 0) {
            $k = $line.Substring(0, $eq)
            $v = $line.Substring($eq + 1)
            $vcEnv[$k] = $v
        }
    }

    Write-Host "[check] Stage 5b: parallel C11 + C++20 + C++23 + fuzz compiles ($profileDir)"
    $hostCompileSpecs = @(
        @{ Name = 'compile test_c11'; Exe = $clangExe; Env = $vcEnv; Args = @('-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic', '-D_CRT_SECURE_NO_WARNINGS', "-I$capiInc", $c11Src, $capiLib, '-o', (Join-Path $capiOut 'test_c11.exe')) },
        @{ Name = 'compile fuzz_capi'; Exe = $clangExe; Env = $vcEnv; Args = @('-O2', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic', '-D_CRT_SECURE_NO_WARNINGS', "-I$capiInc", $fuzzSrc, $capiLib, '-o', (Join-Path $capiOut 'fuzz_capi.exe')) },
        @{ Name = 'compile test_cpp20'; Exe = $clangppExe; Env = $vcEnv; Args = @('-std=c++20', '-fno-exceptions', '-Wall', '-Wextra', '-Werror', '-D_CRT_SECURE_NO_WARNINGS', "-I$capiInc", $cppSrc, $capiLib, '-o', (Join-Path $capiOut 'test_cpp20.exe')) },
        @{ Name = 'compile test_cpp23'; Exe = $clangppExe; Env = $vcEnv; Args = @('-std=c++23', '-fno-exceptions', '-Wall', '-Wextra', '-Werror', '-D_CRT_SECURE_NO_WARNINGS', "-I$capiInc", $cppSrc, $capiLib, '-o', (Join-Path $capiOut 'test_cpp23.exe')) }
    )
    Invoke-ParallelProcessBatch -Specs $hostCompileSpecs -MaxConcurrent 4 -StageName 'Stage 5b: C/C++ compiles (parallel)'

    Invoke-LoggedStep 'Stage 5c: C/C++ host tests + 1e6 fuzz' {
        & (Join-Path $capiOut 'test_c11.exe') $repoRoot
        if ($LASTEXITCODE -ne 0) { throw "test_c11.exe failed ($LASTEXITCODE)" }
        & (Join-Path $capiOut 'fuzz_capi.exe')
        if ($LASTEXITCODE -ne 0) { throw "fuzz_capi.exe failed ($LASTEXITCODE)" }
        & (Join-Path $capiOut 'test_cpp20.exe') $repoRoot
        if ($LASTEXITCODE -ne 0) { throw "test_cpp20.exe failed ($LASTEXITCODE)" }
        & (Join-Path $capiOut 'test_cpp23.exe') $repoRoot
        if ($LASTEXITCODE -ne 0) { throw "test_cpp23.exe failed ($LASTEXITCODE)" }
    }
}

if (-not $SkipLinux) {
    $wsl = Get-Command wsl.exe -ErrorAction SilentlyContinue
    if ($wsl) {
        $linuxRoot = (& wsl.exe -- wslpath -a ($repoRoot -replace '\\', '/')).Trim()
        if ($LASTEXITCODE -ne 0 -or -not $linuxRoot) {
            throw "wslpath failed for $repoRoot"
        }
        $linuxArgs = @('--jobs', "$Jobs")
        if ($Release) { $linuxArgs += '--release' }
        if ($TutorialParity) { $linuxArgs += '--tutorial-parity' }
        if ($SkipSamples) { $linuxArgs += '--skip-samples' }
        if ($SkipCapi) { $linuxArgs += '--skip-capi' }
        Invoke-LoggedStep 'Stage 6: WSL Linux gate' {
            Write-Host "[check] WSL Linux gate: $linuxRoot/tools/check-linux.sh $($linuxArgs -join ' ')"
            & wsl.exe -- bash "$linuxRoot/tools/check-linux.sh" @linuxArgs
            if ($LASTEXITCODE -ne 0) { throw "Linux gate failed ($LASTEXITCODE)" }
        }
    } else {
        Write-Host "[check] SKIP Linux gate (wsl.exe not found)"
    }
}

$totalSw.Stop()
Write-Host ""
Write-Host "[check] === Timing Summary ($profileDir) ==="
foreach ($t in $timings) {
    Write-Host ("  {0,-40} {1,7:F2}s" -f $t.Stage, $t.Seconds)
}
Write-Host ("  {0,-40} {1,7:F2}s" -f 'TOTAL', $totalSw.Elapsed.TotalSeconds)
Write-Host "[check] ALL PASS"
