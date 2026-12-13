# Rhift

**Rhift** is a thin, zero-overhead GPU hardware abstraction layer written in [Crux](https://github.com/cairn-lang) targeting **Direct3D 12** (Windows), **Vulkan 1.3** (Windows & Linux), and a deterministic headless **Null** backend for testing. It also exports a panic-free **C11 ABI** ([`capi/include/rhift.h`](capi/include/rhift.h)) and header-only **C++20 / C++23 RAII** wrapper ([`capi/include/rhift.hpp`](capi/include/rhift.hpp)).

## Key Characteristics

- **Static monomorphization**: Backends implement [`hal::backend::Backend`](src/hal/backend.cx) (`D3d12`, `Vulkan`, `Null`, plus opt-in wrappers `Validated<B>`, `Faulty<B>`, `Profiled<B>`, `Traced<B>`, `Budgeted<B>`) with zero virtual dispatch overhead on hot draw/dispatch loops.
- **Compile-time safety via Crux linear & borrow types**: `Buffer`, `Texture`, `TextureView`, `Sampler`, pipelines, `CommandList`, and `FrameImage` are `linear` — dropping them without retiring (`retire_*` + fence serial) or calling `.abandon()` fails compilation (`E0208`). Active render/compute passes and acquired swapchain images lock overlapping operations via mutable borrows (`E0202`).
- **Explicit GPU lifetime control + opt-in conveniences**: Core types never hide synchronization or allocation behind hidden queues. When you want convenience, opt in to [`FrameRing`](src/frame.cx), [`UploadRing`](src/frame.cx) + [`WriteSlice`](src/frame.cx), [`FrameGraph`](src/graph.cx), [`TransferBatch`](src/transfer.cx), [`GpuAllocator`](src/gpu_alloc.cx), [`PipelineCache`](src/cache.cx), and Crux R9 async waits ([`FenceWait`](src/async_wait.cx) / [`PresentWait`](src/async_wait.cx)).
- **Audited C/C++ FFI**: Every exported `rhift_*` function validates pointers, descriptor `size_bytes`, bounds, and generation-tagged handles, and is verified by `cruxc --deny-panic-from` + a 1,000,000-iteration C ABI fuzzer.

---

## Quick Start

### 1. Set Up the Environment (Windows)

```powershell
$env:CRUX_STDLIB = "C:/repos/cairn/.claude/worktrees/rhift-cc/stdlib"
$env:PATH = "C:/repos/cairn/.claude/worktrees/rhift-cc/build-release;$env:PATH"
```

*(On Linux, see [`tools/check-linux.sh`](tools/check-linux.sh) for `CRUX_LINUX_BIN` and Xvfb usage.)*

### 2. Run the Follow-Along Tutorials

Start with the standalone `rhift_tutorials` package in [`samples/tutorials/`](samples/tutorials/):

```powershell
# 1. Inspect available backends & hardware/software adapters
crux build --offline --locked --manifest-path samples/tutorials/crux.toml
.\samples\tutorials\.crux\build\dev\rhift_tutorials.exe

# 2. Run all 4 interactive GPU tutorials (Triangle, Compute, FrameGraph, Async)
crux test --offline --locked --manifest-path samples/tutorials/crux.toml
```

### 3. Build & Verify Everything

```powershell
# Run the full Windows verification suite (bindings, shaders, 19 GPU tests, samples, C11/C++20/C++23 C ABI)
pwsh -NoProfile -File tools/check.ps1 -SkipLinux

# Run the windowed 3D cube & mesh point-light shadow demo (opens a live 800x600 window)
crux build --offline --locked --manifest-path samples/lit_shadow_3d/crux.toml
.\samples\lit_shadow_3d\.crux\build\dev\lit_shadow_3d.exe

# Run the windowed/offscreen 3D multi-pass FrameGraph demo
crux build --offline --locked --manifest-path samples/vortex_demo/crux.toml
.\samples\vortex_demo\.crux\build\dev\vortex_demo.exe --window
```

---

## Learning Path

Follow the guides in order alongside the runnable tutorials in [`samples/tutorials/tests/`](samples/tutorials/tests/):

| Guide | Topic | Companion Example |
|---|---|---|
| [01. Getting Started](docs/guide/01-getting-started.md) | Package setup, instances, adapters, devices, capability tokens, linear resource retirement | [`samples/tutorials/src/main.cx`](samples/tutorials/src/main.cx) |
| [02. Graphics & Compute](docs/guide/02-graphics-and-compute.md) | Render passes, push constants, bind groups, compute dispatches, `const fn` vertex layouts | [`01_hello_triangle.cx`](samples/tutorials/tests/01_hello_triangle.cx), [`02_compute_buffer.cx`](samples/tutorials/tests/02_compute_buffer.cx) |
| [03. Frames, Swapchains & Async](docs/guide/03-frames-swapchains-and-async.md) | `FrameRing` + `WriteSlice`, swapchain resize/occlusion/dirty rects, Crux R9 `await fence_wait` / `present_wait` | [`04_async_frame_loop.cx`](samples/tutorials/tests/04_async_frame_loop.cx), [`tests/swapchain_render.cx`](tests/swapchain_render.cx) |
| [04. FrameGraph & Opt-In Helpers](docs/guide/04-frame-graph-and-helpers.md) | `FrameGraph`, `TransferBatch`, `GpuAllocator`, `PipelineCache`, HAL decorators (`Validated`, `Faulty`, `Profiled`, `Traced`, `Budgeted`) | [`03_frame_graph_and_uploads.cx`](samples/tutorials/tests/03_frame_graph_and_uploads.cx), [`samples/vortex_demo/src/main.cx`](samples/vortex_demo/src/main.cx) |
| [05. Shaders, C11/C++ & Debugging](docs/guide/05-shaders-c-cpp-and-debugging.md) | Slang workflow & reflection, `rhift.h` (C11) & `rhift.hpp` (C++20/23), validation & crash diagnostics | [`capi/tests/test_c11.c`](capi/tests/test_c11.c), [`capi/tests/test_cpp.cpp`](capi/tests/test_cpp.cpp) |
| [06. 3D Lighting, Shadows & Camera](docs/guide/06-3d-lighting-shadows-and-camera.md) | Live windowed 3D cube & crystal mesh, moving point light, `d32_float` 3x3 PCF shadow mapping, orbiting camera & resize | [`samples/lit_shadow_3d/src/main.cx`](samples/lit_shadow_3d/src/main.cx), [`shaders/lit_shadow.slang`](shaders/lit_shadow.slang) |

---

## Repository Layout

- [`src/`](src/) — Core Crux library (`lib.cx`, [`core.cx`](src/core.cx) + [`src/core/`](src/core/), [`types.cx`](src/types.cx) + [`src/types/`](src/types/), [`graph.cx`](src/graph.cx) + [`src/graph/`](src/graph/), `error.cx`, `frame.cx`, `transfer.cx`, `gpu_alloc.cx`, `cache.cx`, `async_wait.cx`, `retire.cx`, `slot_table.cx`, and [`src/hal/`](src/hal/) with modular [`null_backend/`](src/hal/null_backend/), [`d3d12/`](src/hal/d3d12/), [`vulkan/`](src/hal/vulkan/), and split decorator wrappers).
- [`shaders/`](shaders/) — Precompiled Slang DXIL/SPIR-V shaders (`out/`), Crux reflection modules (`src/gen_*.cx`), and lockfile (`shaders.lock.json`).
- [`bindings/`](bindings/) — Generated `rhift_d3d12` (`bind-c --com`) and `rhift_vulkan` bindings plus COM overlay TOML.
- [`samples/`](samples/) — Runnable samples: [`tutorials/`](samples/tutorials/), [`lit_shadow_3d/`](samples/lit_shadow_3d/), [`consumer_smoke/`](samples/consumer_smoke/), [`triangle/`](samples/triangle/), [`vortex_demo/`](samples/vortex_demo/), and windowing/golden helpers in [`common/`](samples/common/).
- [`capi/`](capi/) — Shared library (`rhift.dll` / `librhift.so`), modular C ABI implementation ([`capi/src/`](capi/src/): `lib.cx`, `registry.cx`, `generic_state.cx`, `slots.cx`, `ops_*.cx`, `types.cx`, `d3d12_*.cx`), C11 header (`include/rhift.h`), C++20/23 RAII header (`include/rhift.hpp`), panic allowlist, and C/C++/fuzz tests.
- [`tests/`](tests/) — Integration tests across Null, D3D12 (WARP + HW), and Vulkan 1.3, plus compile-fail fixtures in [`tests/reject/`](tests/reject/).
- [`tools/`](tools/) — Verification scripts (`check.ps1`, `check-linux.sh`), shader compiler (`compile-shaders.py`), bindings generator (`gen-bindings.py`), and benchmarks (`bench.py`).
- [`docs/architecture/rhift-design.md`](docs/architecture/rhift-design.md) — Architecture specification; [`docs/crux-friction.md`](docs/crux-friction.md) — Crux compiler feedback & active workarounds.
- Archived C3 reference implementation preserved in git history at tag `c3-final` (live shader pins migrated to [`shaders/dependencies.json`](shaders/dependencies.json)).
