# veyl

Native desktop and embedded UI engine and `.uix` UI framework written in Agni, rendering via `rhift` (Direct3D 12 and Vulkan 1.3) with multi-language C11/C++17/C# host bindings.

## Install

```sh
agni add veyl
agni add rhift
```

```toml
[dependencies]
veyl = "0.10.1"
rhift = "0.10.1"
```

Include `rhift` when opening a GPU host directly. For standalone C++17 integration, see the [SDK guide](docs/guides/standalone-sdk.md) and [Settings example](examples/sdk/main.cpp). For local checkout development when sibling directories share a parent:

```toml
[dependencies]
veyl = { path = "../agni-packages/packages/veyl" }
rhift = { path = "../agni-packages/packages/rhift" }
```

## Quickstart

Compile and mount a `.uix` component in a native Windows D3D12 window (see [`examples/samples/hello_agni/src/main.agni`](examples/samples/hello_agni/src/main.agni) for the full cross-platform version with Linux Vulkan):

```agni
module main;

import rhift::{D3d12, DebugLevel, Extent2D, Instance, InstanceDesc};
import veyl::{RendererConfig, Win32DesktopHost, Win32HostOptions, monotonic_ms};

fn main(): i32 {
    let inst = match Instance<D3d12>::create(
        InstanceDesc { debug: DebugLevel::off, allow_software: true, .. }
    ) {
        ok(i) => move i,
        err(_) => { return 1; },
    };
    var host = match Win32DesktopHost<D3d12>::open(
        &inst,
        0,
        "Hello Veyl",
        Extent2D { width: 920, height: 580 },
        Win32HostOptions { visible: false, with_swapchain: true },
        RendererConfig::defaults()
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
                    if (wait_ms > 0) { host.wait_idle(wait_ms); }
                }
            },
            err(_) => { break; },
        }
    }
    (move host).close();
    return 0;
}
```

## Features

- **Retained UI engine (`src/`)**: Scoped `TaskScheduler` & timers, generational SoA `NodeStore`, Flexbox/CSS Grid/`calc()`/`clamp()`/`@container` layout, DirectWrite & FreeType/HarfBuzz/ICU text shaping, piece-table `TextDocument`, `GlyphAtlas`, `DevToolsInspector` (`F12`), `MultiWindowHub`, and Win32/Linux (XCB + Wayland) platform hosts.
- **`.uix` compiler & runtime**: Razor-flavored `.uix` markup with design tokens (`:root`/`[data-theme]`, `var()`), state-preserving `hot_reload_uix`, `.uib` bytecode bundles with format/bounds checks, and transactional `BatchTxn` state updates returning `StateError` / `StoreError`.
- **Controls & design systems**: 14 headless primitives + 8 enterprise controls (`DataGridControl`, `TreeViewControl`, `ComboboxControl`, `DatePickerControl`, `ColorPickerControl`, `SplitPaneControl`, `DockTabsControl`, `ContextMenuControl`), plus reusable **Lumen**, **Material Design 3**, and **Fluent 2** packages ([`design_systems/`](design_systems/README.md)).
- **Tooling & versioned C11 ABI**: `veyl` CLI (`check`, `build`, `inspect`, `watch`, `bindgen`, `migrate`, `fmt`, `lsp`) and versioned C11 ABI (`veyl_get_api` in [`include/veyl/veyl.h`](include/veyl/veyl.h)) returning status/error codes.
- **Accessibility**: Windows UI Automation (`UiaAdapter`) and Linux AT-SPI2 (`AtspiAdapter`) integration.

## Responsibility & Checks

`veyl` validates `.uib` bundle structure and bounds, checks transactional state writes before committing, and returns error codes across its versioned C11 ABI. It does **not** guarantee absolute memory safety, driver/shader safety, OS window or process isolation, or safe handling of arbitrary untrusted `.uix`/`.uib`/input data. Consumers are responsible for bundle and input provenance, validating untrusted user data, maintaining valid pointer/buffer lifetimes across C/C++/C# bindings, handling returned errors, and configuring the host OS, accessibility, and GPU environment.

## Samples

| Sample | Focus | Entry |
| --- | --- | --- |
| [`hello_agni`](examples/samples/hello_agni/README.md) | Minimal native window (Win32 D3D12 / Linux Vulkan), theme toggle & idle loop | [`src/main.agni`](examples/samples/hello_agni/src/main.agni) |
| [`node_graph`](examples/samples/node_graph/src/main.agni) | Interactive `<canvas>` node editor on headless `Validated<Null>` | [`src/main.agni`](examples/samples/node_graph/src/main.agni) |
| [`settings_app`](examples/samples/settings_app/README.md) | Fluent 2 settings UI with generated typed bindings | [`src/main.agni`](examples/samples/settings_app/src/main.agni) |
| [`system_monitor`](examples/samples/system_monitor/README.md) | Lumen responsive KPI grid, tabs & log console | [`src/main.agni`](examples/samples/system_monitor/src/main.agni) |
| [`tasks_app`](examples/samples/tasks_app/README.md) | Material 3 checklist with filtering, keyed rows & undo | [`tasks.agni`](examples/samples/tasks_app/tasks.agni) |
| [`sdk`](examples/sdk/main.cpp) | Standalone C++17 SDK consumer | [`examples/sdk/main.cpp`](examples/sdk/main.cpp) |

See the full sample index in [`examples/samples/README.md`](examples/samples/README.md).

## Guides & Verification

- [Documentation Index](docs/README.md) — [Getting Started](docs/guides/getting-started.md), [`.uix` Language](docs/guides/uix-language.md), [Styling & Theming](docs/guides/styling-and-theming.md), [Controls & A11y](docs/guides/controls-and-accessibility.md), [Design Systems](docs/guides/design-systems.md), [Host Integration](docs/guides/host-integration.md), and [Standalone SDK](docs/guides/standalone-sdk.md).
- [Architecture Specs](docs/architecture/veyl-design.md) · [SDK Assembly](tools/sdk/README.md) · [Third-Party Notices](THIRD_PARTY_NOTICES.md).

```powershell
# Agni test suite (Windows Debug & Release; accepts -AgniBin PATH)
pwsh -File tools/check.ps1
pwsh -File tools/check.ps1 -Release

# Interactive design-system showcase
agni build --offline --release --manifest-path tools/veyl-showcase/agni.toml
.\tools\veyl-showcase\.agni\build\release\veyl_showcase.exe

# Linux (XCB + Wayland + Vulkan 1.3 + AT-SPI2)
bash tools/check-linux.sh
```

Note on API migrations: `Win32DesktopHost::open` and `LinuxDesktopHost::open` take `Extent2D` and `Win32HostOptions`/`LinuxHostOptions`; `PathBuilder::arc_to` takes `ArcFlags`; state setters return `bool fails StateError`; use `list_view` (borrowed) or `snapshot_list` (owned copy); call `dispose_scope` to permanently close a task scope. See [Host Integration](docs/guides/host-integration.md) for details.

## License

MIT — see [LICENSE](LICENSE).
