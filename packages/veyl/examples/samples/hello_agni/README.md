# Hello Veyl (Agni Desktop Starter)

Minimal runnable Agni desktop application embedding a `.uix` interface and rendering through Veyl + Rhift (`D3d12` on Windows, `Vulkan` on Linux).

## Files

- `agni.toml` — Declares `veyl` and `rhift` path dependencies.
- `ui/App.uix` — Counter + theme switcher + text input UI.
- `ui/veyl.json` — Allows validating the UI standalone with `veyl check ui/veyl.json`.
- `src/main.agni` — Opens a native desktop window (`Win32DesktopHost<D3d12>` / `LinuxDesktopHost<Vulkan>`), mounts `ui/App.uix`, and runs an idle-friendly event loop.

## Commands

```powershell
# Validate the UI markup
veyl check examples/samples/hello_agni/ui/veyl.json

# Type-check the Agni application
agni check --offline --manifest-path examples/samples/hello_agni/agni.toml

# Build & run
agni run --offline --release --manifest-path examples/samples/hello_agni/agni.toml
```
