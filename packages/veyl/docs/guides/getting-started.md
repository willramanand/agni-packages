# Getting Started with Veyl

This guide covers building the `veyl` CLI, authoring and inspecting `.uix` UI files, and running a native desktop window in Crux.

## Prerequisites (Windows)

- **Clynx compiler / driver:** `clynx` (`clynxc` for single-file builds) on `PATH`
- **Sibling Rhift checkout:** `packages/rhift` in this monorepo (referenced via `../rhift` in `clynx.toml`)
- **Python 3.13+**, MSVC / LLVM, and Vulkan SDK / `slangc` (for tool tests and shader checks)

On Linux (WSL Ubuntu), you also need `clang`, `libfontconfig1`, `libharfbuzz0b`, `libfreetype6`, `libicu74`, `libxkbcommon0`, `libxcb1`, `libwayland-client0`, and `libdbus-1-3`.

## 1. Build the `veyl` CLI

```powershell
clynxc build `
  tools/veyl-cli/main.cx `
  --module-root src `
  -o build/veyl.exe
```

Run `--help` to see all subcommands:

```text
veyl check <file.uix|veyl.json> [--json]
veyl build <file.uix|veyl.json> -o <out.uib> [--meta <out.meta.json>] [--meta-dir <dir>]
veyl inspect <file.uib> [--a11y] [--json]
veyl watch <file.uix> -o <out.uib> [--meta <out.meta.json>] [--interval-ms <N>] [--max-ticks <N>]
veyl bindgen --meta <file.meta.json> --lang <c|cpp|crux|csharp> --out <path>
veyl lsp
```

## 2. Author & Validate Your First `.uix` File

Create `Counter.uix`:

```uix
@ui 1
@component demo.Counter

@state i64 count = 0
@derived string label = "Count: " + str(count)
@event increment()

<column class="root p-4 gap-3">
  <text class="title">@label</text>
  <button class="btn" on:click="count = count + 1; emit increment()">Increment</button>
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

When a UI spans tokens, reusable components, and a root screen, declare them in a `veyl.json` manifest:

```json
{
  "components": [
    "../../design_systems/lumen/LumenTokens.uix",
    "../../design_systems/lumen/LmButton.uix",
    "App.uix"
  ]
}
```

Then check or build the whole project into one `.uib` bundle:

```powershell
build/veyl.exe check veyl.json
build/veyl.exe build veyl.json -o app.uib --meta-dir meta/
```

## 4. Run a Native Desktop Window

Look at [examples/samples/hello_crux/](../examples/samples/hello_crux/README.md) for a minimal runnable Crux desktop app:

```powershell
clynx run --offline --release --manifest-path examples/samples/hello_crux/clynx.toml
```

Or launch the built-in multi-design-system GPU showcase:

```powershell
clynx build --offline --release --manifest-path tools/veyl-showcase/clynx.toml
tools/veyl-showcase/.clynx/build/release/veyl_showcase.exe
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
- In Crux host code, call `scene.hot_reload_uix(new_source)` on `SceneHost` to recompile and remount while preserving compatible `@state` slot values (see `HotReloadReport`).
- Run `veyl lsp` over stdio for editor diagnostics on `.uix` files.
