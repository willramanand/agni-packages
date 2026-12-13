# Veyl

Independent native desktop UI engine and language-agnostic UI framework written in **Crux**.

Veyl separates authoring from host logic across two layers:

1. **Retained UI Engine (`src/`):** Crux-native event loop/timers & scoped `TaskScheduler` (`core`, OS `monotonic_ms`), generational SoA scene tree + sparse cold `PaintExt`/`TextExt`/`StyleExt` (`tree`), Flexbox + CSS Grid (`repeat(auto-fit/auto-fill, minmax(...))`) + Block + `position: fixed`/`sticky` + `calc()`/`min()`/`max()`/`clamp()`/`vw`/`vh` + `@container` queries (`layout`), DirectWrite (`IDWriteFactory5` custom font collections, OpenType `'tnum'` tabular numerals, 4-bin subpixel positioning)/FreeType/HarfBuzz/ICU text shaping, BiDi/RTL multi-span rich text + variable font axes (`text::rich`), scalable piece-table `TextDocument` with line indexing & undo/redo (`text::document`), clipboard/drag/multi-click editing & `Format.r8_unorm` sub-rect + RGBA8 color emoji `GlyphAtlas` (`text`), `z-index` + unclipped `top-layer` portals + `OVERFLOW_AUTO` overlay scrollbars + thumb drag + key-context/chord `Keymap` (`input`), accessibility tree + live UIA value updates (`a11y`), display list + `box-shadow: inset` + multi-stop gradients + `clip-path` + `DevToolsInspector` (`F12`) + `MultiWindowHub` (`render`), OS platform seams including Win32 `WM_DROPFILES` & live IMM IME (`platform/win32`, `platform/linux`), and GPU rendering directly on **Rhift** (`../rhift`, pure Crux package dep).
2. **Framework, Controls, Tooling & ABI (`controls`, `uix`, `bundle`, `framework`, `behavior`, `cli`, `abi`):** Razor-flavored `.uix` markup (single-file & multi-file `@import`, `<slot>`/`<fill>`, CSS `:root`/`[data-theme]` design tokens, `var()`, `rgba()`, `:hover`/`:active`/`:focus`/`:focus-visible`/`:focus-within`/`:disabled`, `@container`, `pointer-events`, `box-shadow`, `outline`, `transform`, `cursor`, `transition`, `@keyframes`, `font-family`/`font-variant-numeric`, `<text-input placeholder>` + multi-line `<textarea>` with caret/selection/clipboard/IME/wheel scroll, interactive `<slider>` with pointer drag + keyboard `@bind:value`, `key-context` + `on:action.<name>` chords, `draggable`/`drag-mime`/`drop-accept` + `on:drop`, anchored flip/clamp overlays with toggleable `dismiss-on-outside-click` + `Esc` dismissal, `<svg>`/`<img>`, `class:*`/`style:*`, and `@import plugin`) with a typed expression language and compile-time reactivity, 14 headless primitives + 8 enterprise control state machines (`src/controls/enterprise.cx`: `DataGridControl`, `TreeViewControl`, `ComboboxControl`, `DatePickerControl`, `ColorPickerControl`, `SplitPaneControl`, `DockTabsControl`, `ContextMenuControl`) & `.uix` templates verified against exact VeryaOS Lumen (with bundled Geist/Geist Mono fonts & stroke SVG icons) and Vortex Ember & Ash design systems, `veyl.json` project builds, state-preserving `hot_reload_uix`, validated `.uib` bytecode bundles, `.meta.json` contract metadata, and a single versioned, never-abort C ABI (`veyl_get_api` Framework `1.1` in `include/veyl/`) with generated typed host veneers for **C11**, **C++17** (RAII), **Crux** (`c enum` sets, closed `VeylError`, RAII `drop fn` handles), and **C#**.

Windows x64 is first-class; Linux (WSL/Vulkan 1.3/XCB/`xkbcommon`/Wayland seam/Fontconfig/HarfBuzz/FreeType/ICU/AT-SPI2) has verified engine, GPU, text, and AT-SPI2 foundations; macOS (P7) is planned. The archived C3 prototype history lives at git tag `c3-final` (with idle baseline preserved at `docs/prototype-idle-baseline.json`).

## Repository Layout

- `src/` — Crux engine & framework modules: `core`, `tree`, `layout`, `text`, `input`, `a11y`, `render`, `bundle`, `framework`, `behavior`, `controls`, `uix`, `cli`, `abi`, `platform/{win32,linux}`, `lib.cx`.
- `design_systems/` — Reusable multi-file `.uix` design-system packages: `lumen/` (VeryaOS Lumen), `material/` (Material Design 3), and `fluent/` (Microsoft Fluent 2).
- `shaders/` — Offline P3.1–P3.3 `.slang` shaders (`common`, `quad`, `path_slug`, `composite`, `backdrop_blur_down`, `backdrop_blur_up`) compiled to DXIL (`sm_6_0`) + SPIR-V 1.6 (`spirv-val --target-env vulkan1.3`).
- `include/veyl/` — Versioned C11 ABI headers (`veyl.h`, `veyl_framework.h`).
- `bindings/` — External typed runtime veneers (`cpp/veyl.hpp`, `crux/veyl.cx`, `csharp/Veyl.cs`).
- `tools/` — `veyl-cli` (`check`, `build`, `inspect`, `watch`, `bindgen`, `lsp`), `veyl-bench`, `veyl-gpu-bench`, `veyl-showcase` (live interactive desktop showcase app), `bindgen/gen.py`, `compile_shaders.py`, `bench_baselines.py`, `check_perf_gate.py`, `check.ps1`, `check-linux.sh`.
- `examples/` — `examples/samples/` runnable multi-file apps (`settings_app`, `tasks_app`, `system_monitor`, `hello_crux`), `examples/workbench/` proof screens (`workbench.uix`, `lumen_shell.uix`, `ember_ash_hud.uix`), and `examples/design_systems/` legacy single-file/headless showcases.
- `tests/` — Cross-process C/C++/Crux/C# ABI hosts, UIA probe (`tests/uia/`), Linux AT-SPI2 D-Bus probe (`tests/linux/`), and Python test suites (`tests/tools/`).

## Build & Verify

### Windows (PowerShell 7)

Requires Crux (`C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe` / `cruxc.exe` or `CRUX_BIN`), Python 3.13+, MSVC/LLVM, .NET 10 SDK (`dotnet`), and Vulkan SDK / `slangc`.

```powershell
# Engine & framework Crux test suite (Debug and Release)
pwsh -File tools/check.ps1
pwsh -File tools/check.ps1 -Release

# Full tool/host/shader/bindgen/UIA suite
C:/Users/willr/AppData/Local/Programs/Python/Python313/python.exe -I -m unittest discover -s tests/tools -v

# Individual gates
C:/Users/willr/AppData/Local/Programs/Python/Python313/python.exe tools/compile_shaders.py --check
C:/Users/willr/AppData/Local/Programs/Python/Python313/python.exe tools/check_perf_gate.py

# Live interactive design-system showcase window (Windows D3D12 / Vulkan)
# Modes: lumen-light (default), lumen-dark, lumen-lite, ember, lumen-pkg-light, lumen-pkg-dark,
#        material-light, material-dark, material-teal, fluent-light, fluent-dark, fluent-hc
# Hotkeys (when no text field is focused): 1-4 / Numpad 1-4 switch theme, F12 toggles Inspector, S saves QOI screenshot, Esc exits
C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe build --offline --release --manifest-path tools/veyl-showcase/crux.toml
tools/veyl-showcase/.crux/build/release/veyl_showcase.exe
# Useful flags: --mode <name>, --vulkan, --warp, --smoke, --dump-dir <dir>
```

### Linux (WSL Ubuntu)

Requires `cruxc` built for Linux, `xvfb-run`, `dbus-run-session`, `clang`, and runtime libraries (`libfontconfig1`, `libharfbuzz0b`, `libfreetype6`, `libicu74`, `libxkbcommon0`, `libxcb1`, `libwayland-client0`, `libdbus-1-3`).

```bash
bash tools/check-linux.sh
```

## Documentation & Status

- [Documentation Index (`docs/README.md`)](docs/README.md) — Central entry point for author guides, design systems, samples, and specs.
- [Author Guides (`docs/guides/`)](docs/guides/getting-started.md) — Getting Started, [`.uix` Language](docs/guides/uix-language.md), [Styling & Theming](docs/guides/styling-and-theming.md), [Controls & A11y](docs/guides/controls-and-accessibility.md), [Design Systems](docs/guides/design-systems.md), and [Host Integration](docs/guides/host-integration.md).
- [Reusable Design Systems (`design_systems/`)](design_systems/README.md) — Lumen, Material Design 3, and Fluent 2 `.uix` packages.
- [Sample Apps (`examples/samples/`)](examples/samples/README.md) — Multi-file desktop UI samples and `hello_crux` starter.
- [Current Status (`STATE.md`)](STATE.md) — Current verified state (`<= 40` lines) and blockers.
- [Roadmap (`ROADMAP.md`)](ROADMAP.md) — Phases P0–P8 completion and remaining Rhift G2 / platform gates.
- [G0 Architecture Design](docs/architecture/veyl-design.md) — Core decisions (D1–D10).
- [Framework Direction (F1–F17)](docs/architecture/framework-direction.md) — Language, bundle, ABI, and behavior specs under `docs/architecture/`.
- [Crux Friction Log](docs/crux-friction.md) — Toolchain gaps and workarounds (`P-001..`).
- [Performance Baselines (P4.3)](docs/perf-baselines-p4.json) — Headless/Win32 benchmarks & memory footprint vs C3.
- [Third-Party Notices](THIRD_PARTY_NOTICES.md) — Attributions for adapted algorithms and system libraries.

## Current Qualification Limits

- **Verified today:** P0–P2 headless engine + C/C++/Crux/C# ABI hosts & 1M ABI fuzz; P3.0–P3.3 `RhiftRenderer<B>` GPU pipeline, `GpuTelemetry`, `MultiWindowHub`/`Win32MultiWindowHost<B>`, & `Win32DesktopHost<B>`/`LinuxDesktopHost<B>` (XCB + native Wayland swapchain & `wl_seat`/fractional-scale input) across `Validated<Null>` (`0` hazards), `Faulty<Null>` (OOM sweeps + `device_lost` rebuild, `0` HAL leaks), Windows D3D12 WARP + HW + HWND/DComp premultiplied live swapchain readback + `DamageTracker` `submit_and_present_dirty` + Windows Vulkan 1.3 parity, and WSL Linux Vulkan 1.3 + XCB/Wayland live swapchain readback (`0` debug/validation messages); P4 framework/layout/controls/DX (`z-index`, `top-layer` portals, `OVERFLOW_AUTO` scrollbars + thumb drag + `scroll_node_into_view`, `fixed`/`sticky`, `calc`/`clamp`/`vw`/`vh`, Grid `auto-fit`/`auto-fill`, `@container` queries, `inset` shadows, multi-stop gradients, `clip-path`, BiDi/rich spans/variable font axes, piece-table `TextDocument`, clipboard/drag/multi-click editing, live IMM/`text_input_v3` IME preedit, `key-context` + `on:action.<name>` chords, in-app & `WM_DROPFILES` DnD, scoped `TaskScheduler`, state-preserving `hot_reload_uix`, `F12` `DevToolsInspector`, DPI atlas reset, 14 primitives + 8 enterprise controls) verified against exact VeryaOS Lumen Light/Dark/Lite & Vortex Ember & Ash showcases (`0/255` D3D12-vs-Vk diff), `veyl_showcase` live app + `--smoke` D3D12 & Vulkan (**125/125** Windows Debug & Release, **115/115** WSL Linux), CLI/workbench parity, and `tools/veyl-gpu-bench/` Release CPU+GPU perf gate (`24/24` `tests/tools`, `failures: []`); P5 Win32 desktop + COM UIA (`IUIAutomation`); P6.1/P6.2 Linux F15 text stack + XCB/`xkbcommon` + native Wayland (`xdg-shell`, `wlr-layer-shell`, `fractional-scale`, `text-input-v3`) with live WSLg Weston `xdg-shell` configure + D-Bus AT-SPI2 Lumen probe.
- **Remaining / unexecuted:** Hardware DRM `dmabuf`/`sync_fd`/`syncobj` swapchain roundtrip (beyond capability check returning `.unsupported` on software Mesa), live wlroots compositor verification for `wlr-layer-shell`/`fractional-scale`/`text-input-v3`/`ext-background-effect-v1` (only `xdg-shell` tested live on WSLg Weston), macOS P7, Windows desktop-session tray/dialog/Mica visual UI, dedicated-HW GPU golden frames beyond WARP/lavapipe/llvmpipe, and human assistive-technology testing (Narrator, NVDA, Magnifier, Voice Access, Orca).
