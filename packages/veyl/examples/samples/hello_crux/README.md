# Hello Veyl (Crux Desktop Starter)

Minimal runnable Crux desktop application embedding a `.uix` interface and rendering through Veyl + Rhift (`D3d12` on Windows, `Vulkan` on Linux).

## Files

- `clynx.toml` — Declares `veyl` and `rhift` path dependencies.
- `ui/App.uix` — Counter + theme switcher + text input UI.
- `ui/veyl.json` — Allows validating the UI standalone with `veyl check ui/veyl.json`.
- `src/main.cx` — Opens a native desktop window (`Win32DesktopHost<D3d12>` / `LinuxDesktopHost<Vulkan>`), mounts `ui/App.uix`, and runs an idle-friendly event loop.

## Commands

```powershell
# Validate the UI markup
veyl check examples/samples/hello_crux/ui/veyl.json

# Type-check the Crux application
clynx check --offline --manifest-path examples/samples/hello_crux/clynx.toml

# Build & run
clynx run --offline --release --manifest-path examples/samples/hello_crux/clynx.toml
```
