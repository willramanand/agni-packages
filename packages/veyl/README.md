# veyl

Start with the [UIX 2 language guide](docs/guides/uix-language.md), [standalone SDK](docs/guides/standalone-sdk.md) or [Agni project integration](docs/guides/host-integration.md#an-agni-project-with-generated-views). The [Settings app](examples/samples/settings_app) uses generated typed bindings and the [Tasks example](examples/samples/tasks_app) demonstrates filtering and undo with keyed rows.

Independent native desktop and embedded UI engine + language-agnostic UI framework written in **Agni** and rendered on GPU via **Rhift** (Direct3D 12 + Vulkan 1.3).

Use `veyl` to build hardware-accelerated desktop applications, embedded engine UIs (`EmbeddedHost<B>`), or multi-language UI hosts (C11, C++17, Agni, C#) authored in declarative `.uix` markup with compile-time reactivity, Flexbox/Grid layout, native text shaping, and OS accessibility (Windows UIA & Linux AT-SPI2).

## Architecture Overview

1. **Retained UI Engine (`src/`):** Scoped `TaskScheduler` & timers (`core`), generational SoA scene tree (`tree`), Flexbox + CSS Grid + `fixed`/`sticky` + `calc()`/`clamp()` + `@container` layout (`layout`), DirectWrite / FreeType+HarfBuzz+ICU text shaping, BiDi rich text, piece-table `TextDocument`, and `GlyphAtlas` (`text`), hit-testing/scrollbars/keymaps (`input`), accessibility tree (`a11y`), display list, shadows/gradients/clip-path, `DevToolsInspector` (`F12`), `MultiWindowHub`, and GPU rendering on `rhift` (`render`), plus Win32 and Linux (XCB + Wayland) platform seams.
2. **Framework, Controls, Tooling & ABI (`controls`, `uix`, `bundle`, `framework`, `behavior`, `cli`, `abi`):** Razor-flavored `.uix` compiler with design tokens (`:root`/`[data-theme]`, `var()`), state-preserving `hot_reload_uix`, validated `.uib` bytecode bundles, 14 headless primitives + 8 enterprise controls (`DataGridControl`, `TreeViewControl`, `ComboboxControl`, `DatePickerControl`, `ColorPickerControl`, `SplitPaneControl`, `DockTabsControl`, `ContextMenuControl`), reusable design systems (**Lumen**, **Material Design 3**, **Fluent 2**), `veyl` (`check`, `build`, `inspect`, `watch`, `bindgen`, `migrate`, `fmt`, `lsp`), and a single versioned, never-abort C11 ABI (`veyl_get_api` in `include/veyl/`).

## Installation

For a standalone C++17 application, follow the [SDK guide](docs/guides/standalone-sdk.md) and [Settings example](examples/sdk/main.cpp). The prebuilt CLI compiles UIX and generates typed bindings. Maintainers can [assemble and test a native SDK](tools/sdk/README.md).

From your project directory, install from the Agni registry. Include `rhift` when opening a GPU host directly.

```sh
agni add veyl
agni add rhift
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
veyl = "0.10.0"
rhift = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
veyl = { path = "../agni-packages/packages/veyl" }
rhift = { path = "../agni-packages/packages/rhift" }
```

## Quick Start

### Compile & Mount a `.uix` Component in a Native Window (Windows D3D12)

```agni
module main;

import rhift::DebugLevel;
import rhift::D3d12;
import rhift::Instance;
import rhift::InstanceDesc;
import veyl::RendererConfig;
import veyl::Win32DesktopHost;
import veyl::Win32HostOptions;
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
        Win32HostOptions { visible: false, with_swapchain: true },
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

### Window visibility and presentation

Pass `LinuxHostOptions { visible: false, with_swapchain: true }` to
`LinuxDesktopHost.open` after the width and height to prepare a hidden XCB window for
presentation. This replaces the two adjacent flags. Use `Win32HostOptions` in the same
position for `Win32DesktopHost.open`. Set `with_swapchain` to `false` for offscreen rendering
without a presentation surface.

### Drawing SVG arcs

`PathBuilder.arc_to` takes an `ArcFlags` value in place of the two positional flags.
Keep the SVG order of radii, rotation in degrees, flags and endpoint. For example,
the path `M0 0 A10 10 0 0 1 10 0` takes the short clockwise arc.

```agni
import veyl::ArcFlags;
import veyl::PathBuilder;
import veyl::PathError;

fn append_arc(path: &mut PathBuilder) fails PathError {
    path.move_to(0.0, 0.0);
    let flags = ArcFlags { large_arc: false, sweep: true };
    try path.arc_to(10.0, 10.0, 0.0, flags, 10.0, 0.0);
    return ok();
}
```

### Build & Verify

Select the executable with `AGNI_BIN`, `AGNI` or `agni` on `PATH`, in that order.
The PowerShell scripts also accept `-AgniBin PATH`. The Windows multihost test
links runtime objects directly and requires an Agni development build. Point
`AGNI_BIN` at that build’s executable, next to the `generated/runtime` directory
containing `panic-O0.o` and `builtins.a`. With an installed compiler, set
`VEYL_TEST_AGNI_RUNTIME` to the matching development runtime directory.
For tests against a Windows SDK set `VEYL_CLI` to `bin/veyl.exe` and
`VEYL_RUNTIME` to `bin/veyl.dll` under the SDK root. The C and C++ tests
resolve its import library in `lib/veyl.lib`.

The offline shader check uses Rhift's versions from `shaders/dependencies.json`
in the Rhift package. For a linked checkout, point `RHIFT_TOOLCHAIN_DIR`
at the shared directory containing the versioned Slang and SPIRV-Tools
folders. Explicit `SLANGC` and `SPIRV_VAL` paths take precedence. Run
`python tools/compile_shaders.py --check` to reproduce both formats and
check layout parity without replacing committed shaders.

```powershell
# Run the Agni test suite (Windows Debug & Release)
pwsh -File tools/check.ps1
pwsh -File tools/check.ps1 -Release

# Run the live interactive design-system showcase
agni build --offline --release --manifest-path tools/veyl-showcase/agni.toml
.\tools\veyl-showcase\.agni\build\release\veyl_showcase.exe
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
| Errors | `AppError`, `DesktopHostError`, `RenderError`, `TreeError`, `StoreError`, `StateError`, `VmError`, `ImageError`, `PathError` |

### State writes and migration

`SceneHost` and its embedded wrappers return `bool fails StateError` from `set_state`, its typed setters, `set_list_state` and `apply_state_batch`. Handle errors before deciding whether to redraw. An empty batch on a mounted host and writes that leave the committed value unchanged both succeed with `false`.

```agni
discard try host.set_state_str("title", "Accounts");
let changed = try host.apply_state_batch(patches.as_slice());
```

The host validates every patch in submission order, including overwritten values. Only the last valid value for each field is applied. `StateError.cause` carries a `StoreError`. A field error includes its zero-based `index` and its original `field` spelling. Batch-wide failures have no index. A failed write leaves the committed values, editing session and rendered tree intact.

For low-level updates, pass the originating component to `txn.set_value(&instance, slot, move value)`. `txn.first_error()` returns the first rejected write's index, slot and cause. Consume the linear transaction with `instance.commit_txn` or `instance.abort_txn`. Another component cannot commit it, even with identical slots. Successful reload or unmount invalidates outstanding transactions. Failed reload leaves them valid.

Shrinking a `DataGridControl` clamps its viewport, focus and anchor and removes selections beyond the new row count. Those selections stay cleared if the dataset grows.

### List patches and views

Use `host.list_view("rows")` for a borrowed list. Finish the read before mutating or reloading the host. Replace calls to the former copying getter, `get_list_state`, with `host.snapshot_list("rows")` when the result must outlive the host state. Both return an optional value and are available through embedded and native hosts.

On the host, `apply_list_patch` returns `bool fails StateError`. On the component, `apply_list_patch` returns `bool fails StoreError`, as does `UiList.apply_patch`. Match the error before testing whether the patch changed anything. An indexed upsert replaces a row below the length and appends at exactly the length. Gaps fail with `invalid_index`. A keyed edit requires a nonempty field name and a non-null key in the patch and each existing row. Missing keys fail with `missing_key`. Multiple matches for the requested key fail with `duplicate_key`. A valid removal with no match or a repeated identical update succeeds with `false`.

`VirtualWindow.sync` puts the pinned focus row first if it exists, then the clamped overscan interval in index order with the pin omitted. A missing row leaves the previous window, node identities, accessibility metadata and committed pull count intact. The model may already have seen fetch calls. Correct the model and retry.

### Task scope lifetime

Create scope IDs on the scheduler that will use them. `cancel_scope` cancels pending work but keeps the scope reusable, its throttle history and any completed notifications. `dispose_scope` closes the scope once, cancels pending tasks, drops undrained notifications and forgets the scope's throttle entries. Later ordinary and debounced requests return an invalid task ID, and throttled requests return `null`. Remounting a component disposes its old scope. Already drained notifications belong to the caller.

## Documentation & Samples

- [Documentation Index (`docs/README.md`)](docs/README.md) — Central entry point for author guides, design systems, samples, and architecture specs.
- [Author Guides (`docs/guides/`)](docs/guides/getting-started.md) — Getting Started, [`.uix` Language](docs/guides/uix-language.md), [Styling & Theming](docs/guides/styling-and-theming.md), [Controls & A11y](docs/guides/controls-and-accessibility.md), [Design Systems](docs/guides/design-systems.md), and [Host Integration](docs/guides/host-integration.md).
- [Reusable Design Systems (`design_systems/`)](design_systems/README.md) — Lumen, Material Design 3, and Fluent 2 `.uix` packages.
- [Sample Apps (`examples/samples/`)](examples/samples/README.md) — Multi-file desktop UI samples.
- [Architecture Specs (`docs/architecture/`)](docs/architecture/veyl-design.md) — Engine design, framework direction, `.uix` language, `.uib` bundle, ABI, and accessibility specs.
- [Third-Party Notices](THIRD_PARTY_NOTICES.md) — Attributions for adapted algorithms and system libraries.

## Performance checks

Run `python tools/check_perf_gate.py` from `packages/veyl` on a quiet Windows host with D3D12 and Vulkan. Set `AGNI_BIN` to the installed Agni executable or put `agni` on `PATH`. The P4.3 gate measures CPU and GPU workloads and checks release binary sizes against `docs/perf-baselines-p4.json`.

Both benchmark tools run on Windows. The CPU and memory benchmark uses Win32 performance
counters and process memory statistics. The GPU benchmark also uses DirectWrite.
From another host, check both Windows targets without running measurements.

```sh
agni check tools/veyl-bench/main.agni --module-root src --target windows-x64
agni check --manifest-path tools/veyl-gpu-bench/agni.toml --locked --offline --target windows-x64
```

## License

MIT — see [LICENSE](LICENSE).
