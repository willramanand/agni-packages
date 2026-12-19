# Getting Started with Veyl

This guide covers building the `veyl` CLI, authoring and inspecting `.uix` UI files, and running a native desktop window in Agni.

## Prerequisites (Windows)

- **Agni:** `agni` on `PATH` for both package and single-file builds
- **Sibling Rhift checkout:** `packages/rhift` in this monorepo (referenced via `../rhift` in `agni.toml`)
- **Python 3.13+**, MSVC / LLVM, and Vulkan SDK / `slangc` (for tool tests and shader checks)

On Linux (WSL Ubuntu), you also need `clang`, `libfontconfig1`, `libharfbuzz0b`, `libfreetype6`, `libicu74`, `libxkbcommon0`, `libxcb1`, `libwayland-client0`, and `libdbus-1-3`.

## 1. Build the `veyl` CLI

```powershell
agni build `
  tools/veyl-cli/main.agni `
  --module-root src `
  -o build/veyl.exe
```

Use `build/veyl.exe --help` to see all options. The main commands are shown here.

```text
veyl check <file.uix|veyl.json> [--json]
veyl build <file.uix|veyl.json> -o <out.uib> [--meta <out.meta.json>] [--meta-dir <dir>]
veyl inspect <file.uib> [--a11y] [--json]
veyl watch <file.uix|veyl.json> -o <out.uib> [--meta <out.meta.json>] [--interval-ms <N>] [--max-ticks <N>]
veyl bindgen --meta <file.meta.json> --lang <c|cpp|agni|csharp> --out <path>
veyl fmt <file.uix|veyl.json> (--check | --write) [--json]
veyl migrate <veyl.json> --to 2 (--check | --write | --rollback) [--json]
veyl lsp
```

## 2. Author & Validate Your First `.uix` File

Create `Counter.uix`:

```uix
@ui 2
@component demo.Counter

@state count: i64 = 0
@event increment()

<column class="root p-4 gap-3">
  <text class="title">Count {count}</text>
  <button class="btn" on:click={count += 1; emit increment()}>Increment</button>
</column>

<style>
.root { width: 100vw; height: 100vh; background-color: #f4f6f6; }
.title { font-size: 20px; font-weight: 600; color: #111a1c; }
.btn { height: 34px; padding: 0px 14px; border-radius: 8px; background-color: #0b7a70; color: #ffffff; }
</style>
```

Check, build, and inspect it (including the accessibility tree):

```powershell
build/veyl.exe check Counter.uix
build/veyl.exe build Counter.uix -o Counter.uib --meta Counter.meta.json
build/veyl.exe inspect Counter.uib --a11y
```

## 3. Multi-File Projects with `veyl.json`

The [System Monitor sample](../../examples/samples/system_monitor/README.md) declares its components and the Lumen package in `examples/samples/system_monitor/veyl.json`. Resolve package paths relative to this manifest.

```json
{
  "uiVersion": 2,
  "components": [
    "SystemMonitor.uix"
  ],
  "packages": {
    "lumen": "../../../design_systems/lumen"
  }
}
```

Run the following from the Veyl package root to check the project and produce a bundle with its component metadata.

```powershell
build/veyl.exe check examples/samples/system_monitor/veyl.json
build/veyl.exe build examples/samples/system_monitor/veyl.json -o build/monitor.uib --meta-dir build/meta
```

## 4. Run a Native Desktop Window

Look at [examples/samples/hello_agni/](../../examples/samples/hello_agni/README.md) for a minimal runnable Agni desktop app:

```powershell
agni run --offline --release --manifest-path examples/samples/hello_agni/agni.toml
```

Or launch the built-in multi-design-system GPU showcase:

```powershell
agni build --offline --release --manifest-path tools/veyl-showcase/agni.toml
tools/veyl-showcase/.agni/build/release/veyl_showcase.exe
```

Showcase hotkeys (when no text input is focused):
- `1`–`4`: VeryaOS Lumen Light / Dark / Lite & Vortex Ember & Ash
- `5`–`6`: Reusable Lumen Package Light / Dark
- `7`–`8`: Material Design 3 Light / Dark (also `--mode material-teal`)
- `9`–`0`: Microsoft Fluent 2 Light / Dark (also `--mode fluent-hc`)
- `F12`: Toggle the built-in `DevToolsInspector` overlay (`SceneHost` also binds `F12` in host apps)
- `S`: Save a lossless `.qoi` screenshot
- `Esc`: Dismiss active popup/dialog or quit

## 5. Hot Reload & Live Diagnostics

- Use `veyl watch App.uix -o App.uib` during iteration; it polls file metadata/content and emits JSON events (`{"event":"reloaded",...}` or diagnostics).
- In Agni host code, call `scene.hot_reload_uix(new_source)` on `SceneHost` to recompile and remount while preserving compatible `@state` slot values (see `HotReloadReport`).
- Run `veyl lsp` over stdio for editor diagnostics on `.uix` files.
