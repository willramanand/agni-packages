# Veyl status (Crux rewrite, 2026-11-28)

## NOW
- **Vortex-Ready Baseline (`v0.1.0-vortex-ready`, Rhift `master 3c64e60`):**
  - **P0–P4 & Design Systems COMPLETE:** Headless Crux engine + reactive runtime (`core`, `tree`, `layout`, `text`, `input`, `a11y`, `render`, `bundle`, `framework`), C11 ABI (`include/veyl/*.h`, `veyl_get_api` Framework ABI `1.1`), `tools/bindgen/` (`c`/`cpp`/`crux`/`csharp`), 1M ABI fuzz, **Lumen**, **Material 3**, **Fluent 2**, and **Vortex Ember & Ash** (`ember_ash/`).
  - **Renderer & Host Modularity:** Split `rhift_renderer.cx` into 5 acyclic modules (`rhift_ssbo`, `rhift_resources`, `rhift_graph`, `rhift_renderer`, `rhift_swapchain`) and `desktop_host.cx` into `desktop_host`, `scene_text_paint`, and `desktop_host_test`; trimmed private `*_gate_marker` and `controls::showcase::*` blobs from [src/lib.cx](src/lib.cx).
  - **Vortex Embedding Seams:** Added `EmbeddedHost<B>` ([src/render/embedded_host.cx](src/render/embedded_host.cx)), `Win32EmbeddedHost<B>`, `LinuxEmbeddedHost<B>`, `AdoptedTarget`, `RecordedUiFrame`, `RhiftRenderer.record_into_command_list`, `RhiftRenderer.render_into_texture_ex` (`LoadOp.load` + non-blocking submit), and `FocusManager.has_trap()`.
  - **Ember & Ash Visual Audit:** Added `ember_ash.qoi` to `veyl-showcase --dump-dir`, fixed `.pt-btn-label`/`.ea-actions` sizing in [ember_ash_showcase.uix](examples/design_systems/ember_ash/ember_ash_showcase.uix), rebuilt `.uib`, and visually verified `ember_ash.png`.
- **Full Verified Gate (`tools/check.ps1` + `tests/tools` + WSL `tools/check-linux.sh`):**
  - Windows Debug **139/139 PASS** & Release **139/139 PASS** (sequential runs; includes `embedded_host` overlay/D3D12/Vulkan/pass-through tests); `veyl-showcase` D3D12 & Vulkan `--smoke` PASS (`SHOWCASE_SMOKE_OK`); `tests/tools` **25/25 OK** (`bindgen`, C11/C++17/Crux multihost, `--deny-panic-from=veyl_get_api`, UIA probe, shader parity).
  - WSL Linux (`tools/check-linux.sh`): **127/127 PASS** (`rhift::Vulkan` swapchain/dmabuf, `EmbeddedHost`, `LinuxEmbeddedHost`, Ember & Ash), P6 Debug & Release `VEYL_LINUX_P6_ALL_OK`, live WSLg `WAYLAND_LIVE_OK`, and live D-Bus `ATSPI_PROBE_OK`.

## NEXT
- Consume Veyl `v0.1.0-vortex-ready` from Vortex via `EmbeddedHost<B>` / `Win32EmbeddedHost<B>` / `LinuxEmbeddedHost<B>`.
- Remaining/unexecuted outside scope: kernel/HW `dmabuf`/`sync_fd`/`syncobj` zero-copy swapchain, live wlroots compositor tests, P5.1 visual Mica/Explorer tray session, P7 macOS, P8.1 publish, and human AT.

## Toolchain & Friction
- Crux compiler (`0.4.1-prototype`, read-only): Windows `C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/cruxc.exe` (`crux.exe`); Linux WSL `/mnt/c/repos/cairn/.claude/worktrees/rhift-cc/build-linux-release/cruxc` (`crux`).
- Rhift (`../rhift` at `3c64e60`, read-only): pure Crux package dep (`../rhift`, locked offline).
- Friction log ([docs/crux-friction.md](docs/crux-friction.md)): `P-001..P-011` closed (`P-004`/`P-009`/`P-011` limits noted).

## Rules
- Never edit `C:/repos/cairn`, `rhift-cc`, or `../rhift`.
- Focused conventional commits, no attribution trailers. Keep `STATE.md` <= 40 lines.
