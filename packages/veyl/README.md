# veyl

Independent native desktop and embedded UI engine + language-agnostic UI framework written in **Clynx** and rendered on GPU via **Rhift** (Direct3D 12 + Vulkan 1.3).

Use `veyl` to build hardware-accelerated desktop applications, embedded engine UIs (`EmbeddedHost<B>`), or multi-language UI hosts (C11, C++17, Clynx, C#) authored in declarative `.uix` markup with compile-time reactivity, Flexbox/Grid layout, native text shaping, and OS accessibility (Windows UIA & Linux AT-SPI2).

## Architecture Overview

1. **Retained UI Engine (`src/`):** Scoped `TaskScheduler` & timers (`core`), generational SoA scene tree (`tree`), Flexbox + CSS Grid + `fixed`/`sticky` + `calc()`/`clamp()` + `@container` layout (`layout`), DirectWrite / FreeType+HarfBuzz+ICU text shaping, BiDi rich text, piece-table `TextDocument`, and `GlyphAtlas` (`text`), hit-testing/scrollbars/keymaps (`input`), accessibility tree (`a11y`), display list, shadows/gradients/clip-path, `DevToolsInspector` (`F12`), `MultiWindowHub`, and GPU rendering on `rhift` (`render`), plus Win32 and Linux (XCB + Wayland) platform seams.
2. **Framework, Controls, Tooling & ABI (`controls`, `uix`, `bundle`, `framework`, `behavior`, `cli`, `abi`):** Razor-flavored `.uix` compiler with design tokens (`:root`/`[data-theme]`, `var()`), state-preserving `hot_reload_uix`, validated `.uib` bytecode bundles, 14 headless primitives + 8 enterprise controls (`DataGridControl`, `TreeViewControl`, `ComboboxControl`, `DatePickerControl`, `ColorPickerControl`, `SplitPaneControl`, `DockTabsControl`, `ContextMenuControl`), reusable design systems (**Lumen**, **Material Design 3**, **Fluent 2**), `veyl-cli` (`check`, `build`, `inspect`, `watch`, `bindgen`, `lsp`), and a single versioned, never-abort C11 ABI (`veyl_get_api` in `include/veyl/`).

## Installation

Add `veyl` (and `rhift` when opening a GPU host directly) to your `clynx.toml`:

```toml
[dependencies]
veyl = "0.1.0"
rhift = "0.1.0"
```

Or reference local checkouts:

```toml
[dependencies]
veyl = { path = "../clynx-packages/packages/veyl" }
rhift = { path = "../clynx-packages/packages/rhift" }
```

## Quick Start

### Compile & Mount a `.uix` Component in a Native Window (Windows D3D12)

```clynx
module main;

import rhift::DebugLevel;
import rhift::D3d12;
import rhift::Instance;
import rhift::InstanceDesc;
import veyl::RendererConfig;
import veyl::Win32DesktopHost;
import veyl::monotonic_ms;

fn run_window(): i32 {
    var idesc = InstanceDesc { .. };
    idesc.debug = DebugLevel.off;
    idesc.allow_software = true;

    let inst = match Instance<D3d12>.create(idesc) {
        ok(i) => move i,
        err(_) => { return 1; },
    };

    var host = match Win32DesktopHost<D3d12>.open(
        &inst,
        0,
        "Hello Veyl",
        920,
        580,
        false,
        true,
        RendererConfig.defaults()
    ) {
        ok(h) => move h,
        err(_) => { return 1; },
    };

    let uix = "@ui 1\n@component App\n<div><span>Hello from Veyl</span></div>\n";
    if (!host.scene.compile_and_mount_uix(uix)) {
        (move host).close();
        return 1;
    }

    let bg: f32[4] = [0.96, 0.96, 0.97, 1.0];
    discard host.tick_present(bg);
    host.window.show();

    while (!host.scene.close_requested) {
        discard host.scene.tick_animations(monotonic_ms());
        match host.tick_present(bg) {
            ok(res) => {
                if (res.skipped_idle && !host.scene.has_active_animations()) {
                    let wait_ms = host.scene.next_wake_delay_ms(monotonic_ms()) ?? 250;
                    if (wait_ms > 0) {
                        host.wait_idle(wait_ms);
                    }
                }
            },
            err(_) => {},
        }
    }

    (move host).close();
    return 0;
}
```

### Build & Verify

```powershell
# Run the Clynx test suite (Windows Debug & Release)
pwsh -File tools/check.ps1
pwsh -File tools/check.ps1 -Release

# Run the live interactive design-system showcase
clynx build --offline --release --manifest-path tools/veyl-showcase/clynx.toml
.\tools\veyl-showcase\.clynx\build\release\veyl_showcase.exe
# Flags: --mode <lumen-light|lumen-dark|ember|material-light|fluent-dark|...>, --vulkan, --warp, --smoke

# Linux (WSL / XCB + Wayland + Vulkan 1.3 + AT-SPI2)
bash tools/check-linux.sh
```

## API Quick Reference

### Hosts, Rendering & Scene

| Symbol | Purpose |
|---|---|
| `Win32DesktopHost<B>` / `LinuxDesktopHost<B>` | Full desktop window + input + text + GPU swapchain host (`open`, `tick_present`, `wait_idle`, `close`) |
| `EmbeddedHost<B>` / `Win32EmbeddedHost<B>` / `LinuxEmbeddedHost<B>` | Overlay/embedded UI host rendering into a caller-owned Rhift texture or command list (`AdoptedTarget`, `RecordedUiFrame`) |
| `MultiWindowHub` / `Win32MultiWindowHost<B>` | Multi-window lifecycle and event routing |
| `SceneHost` / `HotReloadReport` | Headless UI scene driver (`compile_and_mount_uix`, `hot_reload_uix`, `tick_animations`, `take_keys`) |
| `RhiftRenderer<B>` / `RendererConfig` / `GpuTelemetry` | GPU renderer over Rhift (`NullRenderer` for headless tests) |
| `NodeStore` / `NodeId` / `NodeStyle` / `LayoutEngine` | Generational SoA scene tree and Flexbox/Grid layout engine |
| `DevToolsInspector` | Built-in `F12` live tree/layout/style inspector |

### `.uix` Compiler, Bundles, Runtime & Controls

| Symbol | Purpose |
|---|---|
| `compile_uix` / `compile_uix_project` | Compiles single-file or multi-file `.uix` into `CompileOutput` / `ProjectCompileOutput` (`.uib` bytecode + diagnostics) |
| `Bundle` / `BundleWriter` / `ComponentInstance` | Validated `.uib` bytecode loader, writer, and reactive component store (`BatchTxn`, `KeyedList`, `VirtualModel`, `Value`) |
| Primitives (`controls::primitives`) | `ButtonControl`, `CheckboxControl`, `SwitchControl`, `RadioGroupControl`, `SliderControl`, `TextFieldControl`, `NumberStepperControl`, `TabsControl`, `DialogControl`, `MenuControl`, `DisclosureControl`, `ProgressControl`, `ToastQueueControl`, `TooltipControl`, `TableControl`, `GridControl`, `ScrollListControl`, `CompassControl` |
| Enterprise Controls (`controls::enterprise`) | `DataGridControl`, `TreeViewControl`, `ComboboxControl`, `DatePickerControl`, `ColorPickerControl`, `SplitPaneControl`, `DockTabsControl`, `ContextMenuControl` |
| Text & A11y | `TextDocument`, `EditController`, `RichTextDoc`, `GlyphAtlas`, `DirectWriteBackend` (Win32), `PortableTextBackend` (Linux), `A11yRegistry`, `UiaAdapter` (Win32), `AtspiAdapter` (Linux) |
| C ABI & CLI | `veyl_get_api` (`include/veyl/veyl.h`, `veyl_framework.h`), `run_cli`, `generate_veneer`, `lsp_handle_message` |
| Errors | `AppError`, `DesktopHostError`, `RenderError`, `TreeError`, `StoreError`, `VmError`, `ImageError`, `PathError` |

## Documentation & Samples

- [Documentation Index (`docs/README.md`)](docs/README.md) — Central entry point for author guides, design systems, samples, and architecture specs.
- [Author Guides (`docs/guides/`)](docs/guides/getting-started.md) — Getting Started, [`.uix` Language](docs/guides/uix-language.md), [Styling & Theming](docs/guides/styling-and-theming.md), [Controls & A11y](docs/guides/controls-and-accessibility.md), [Design Systems](docs/guides/design-systems.md), and [Host Integration](docs/guides/host-integration.md).
- [Reusable Design Systems (`design_systems/`)](design_systems/README.md) — Lumen, Material Design 3, and Fluent 2 `.uix` packages.
- [Sample Apps (`examples/samples/`)](examples/samples/README.md) — Multi-file desktop UI samples.
- [Architecture Specs (`docs/architecture/`)](docs/architecture/veyl-design.md) — Engine design, framework direction, `.uix` language, `.uib` bundle, ABI, and accessibility specs.
- [Third-Party Notices](THIRD_PARTY_NOTICES.md) — Attributions for adapted algorithms and system libraries.

## License

MIT — see [LICENSE](LICENSE).
