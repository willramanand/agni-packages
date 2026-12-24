# rhift

Rhift is a GPU hardware abstraction layer for **Agni** targeting **Direct3D 12** (Windows), **Vulkan 1.3** (Windows and Linux) and a deterministic headless **Null** backend for testing. It also exports a panic-free **C11 ABI** ([`capi/include/rhift.h`](capi/include/rhift.h)) and header-only **C++20 / C++23 RAII** wrapper ([`capi/include/rhift.hpp`](capi/include/rhift.hpp)).

Use `rhift` when building custom 2D/3D renderers, compute pipelines, or desktop UI engines (such as `veyl`) that require explicit GPU lifetime control without virtual-dispatch overhead.

## Start with a task

| Task | Working example |
|---|---|
| Open a window, draw and present | [First window](samples/first_window/README.md) and [source](samples/first_window/src/triangle.agni) |
| Generate application shaders and the bundled catalog | [Agni and Slang](tools/shaders/README.md) |
| Choose automatic or manual frame control | [Window API review](docs/window-api-review.md) |
| Draw a triangle with a typed push block | [Triangle](samples/tutorials/tests/01_hello_triangle.agni) |
| Dispatch compute with a generated binding layout | [Compute](samples/tutorials/tests/02_compute_buffer.agni) |
| Upload an image or strided region into a frame | [Upload checks](tests/frame_upload.agni) and [Veyl](../veyl/src/render/rhift_renderer.agni) |
| Record, cancel or present a drawable frame | [Window outcomes](tests/window_frame.agni) |
| Retire related owners against a receipt | [Shadow scene](samples/lit_shadow_3d/src/main.agni) and [retirement tests](tests/retire_after.agni) |

Read the [migration table](docs/guide/07-api-migration.md) for the corresponding low-level operations. The [verification report](docs/api-verification.md) records what has been measured.

## Key Characteristics

- **Static monomorphization**: Backends implement [`hal::backend::Backend`](src/hal/backend.agni) (`D3d12`, `Vulkan`, `Null`, plus opt-in decorators `Validated<B>`, `Faulty<B>`, `Profiled<B>`, `Traced<B>`, `Budgeted<B>`) with zero virtual dispatch on hot draw/dispatch loops.
- **Compile-time resource safety**: `Buffer`, `Texture`, `TextureView`, `Sampler`, pipelines, `CommandList`, and `FrameImage` are `linear` â€” dropping them without retiring (`retire_*` + fence serial) or calling `.abandon()` fails compilation. Active passes and acquired swapchain images prevent overlapping operations via mutable borrows.
- **Explicit control + opt-in conveniences**: Core types never hide synchronization or allocation. Opt in to [`FrameRing`](src/frame.agni), [`UploadRing`](src/frame.agni) + [`WriteSlice`](src/frame.agni), [`FrameGraph`](src/graph.agni), [`TransferBatch`](src/transfer.agni), [`GpuAllocator`](src/gpu_alloc.agni), [`PipelineCache`](src/cache.agni), and async waits ([`FenceWait`](src/async_wait.agni) / [`PresentWait`](src/async_wait.agni)).
- **Audited C/C++ FFI**: Exported `rhift_*` functions validate pointers, descriptor `size_bytes`, bounds, and generation-tagged handles, verified by the `rhift_capi` manifestâ€™s `deny-panic-from` check and a 1M-iteration C ABI fuzzer.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add rhift
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
rhift = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
rhift = { path = "../agni-packages/packages/rhift" }
```

## Quick Start

### Adapter Discovery & Backend Selection

```agni
module main;

import rhift;
import rhift::Backend;
import rhift::GpuError;
import rhift::Instance;
import rhift::InstanceDesc;
import rhift::Null;
import rhift::Preference;
import rhift::Vulkan;
import std::io;
import std::string::StringView;

@target::os("windows")
import rhift::D3d12;

fn list_adapters<B: Backend>(label: StringView) fails GpuError {
    let inst = try Instance<B>.create(InstanceDesc {
        allow_software: true,
        ..
    });
    let adapters = inst.adapters();
    discard io::println($"[{label}] {adapters.len()} adapter(s)");
    return ok();
}

fn main(): i32 {
    match rhift::pick(Preference.auto) {
        ok(p) => { discard p; },
        err(_) => { return 1; },
    }
    discard list_adapters<Null>("Null");
    discard list_adapters<Vulkan>("Vulkan");
    return 0;
}
```

### Run Tutorials & Samples

```powershell
# Inspect available backends & adapters
agni build --offline --locked --manifest-path samples/tutorials/agni.toml
.\samples\tutorials\.agni\build\dev\rhift_tutorials.exe

# Run interactive GPU tutorials (Triangle, Compute, FrameGraph, Async)
agni test --offline --locked --manifest-path samples/tutorials/agni.toml

# Run the full Windows verification suite
pwsh -NoProfile -File tools/check.ps1 -SkipLinux

# Run the windowed 3D lit shadow demo
agni build --offline --locked --manifest-path samples/lit_shadow_3d/agni.toml
.\samples\lit_shadow_3d\.agni\build\dev\lit_shadow_3d.exe
```

The check scripts use `AGNI_BIN`, then `AGNI`, then `agni` on `PATH`.
Use `-AgniBin PATH` to select the Windows executable. Set the Linux executable
in the Linux environment when running the WSL checks. Pass `--agni PATH` to
`tools/gen-bindings.py` for both `bind-c` generation and layout checks.
See [Reproducing Rhift bindings](bindings/README.md) for the two-host
regeneration procedure and how to recover the original binder outputs.

## API Quick Reference

### Core GPU & Execution

| Symbol | Purpose |
|---|---|
| `Instance<B>` / `InstanceDesc` | Backend entry point and adapter enumeration (`adapters()`) |
| `Device<B>` / `DeviceCore<B>` / `Queue<B>` | Logical device, linear resource factory/retirement, and command submission |
| `CommandPool<B>` / `CommandList<B>` / `CommandBatch` | Command recording (`RenderPass`, `ComputePass`, barriers, copies) |
| `Swapchain<B>` / `FrameImage<B>` / `Acquired<B>` | Presentation surfaces (Win32 HWND/DComp, Linux XCB/Wayland) and dirty-rect present |
| `Buffer<B>` / `Texture<B>` / `TextureView<B>` / `Sampler<B>` | Linear GPU resources with explicit fence-tracked retirement (`RetireQueue`) |
| `GraphicsPipeline<B>` / `ComputePipeline<B>` / `MeshPipeline<B>` | Pipeline state objects, `BindGroupLayout<B>`, `BindGroup<B>`, `AccelStruct<B>` |
| `pick(Preference): Picked` | Selects platform-default backend (`D3d12` on Windows, `Vulkan` on Linux, or `Null`) |

### Opt-In Helpers & Backends

| Symbol | Purpose |
|---|---|
| `FrameRing<B>` / `FrameContext<B>` / `UploadRing<B>` / `WriteSlice<T>` | Scoped recording, flush before submit and receipt-based slot reuse. [Migrate from `ring.end`](docs/guide/03-frames-swapchains-and-async.md#record-and-submit-a-frame) |
| `FrameGraph<B>` / `GraphRenderPass` / `GraphComputePass` | Declarative pass scheduling, barrier synthesis, and transient resource aliasing |
| `GpuAllocator` / `OffsetAllocator` / `TransferBatch` | Sub-allocation over `GpuHeap` and batched staging uploads |
| `PipelineCache<B>` / `load_cache_file` / `save_cache_file` | SHA-256 verified atomic on-disk pipeline cache |
| `fence_wait` / `present_wait` / `visibility_wait` | Async GPU completion waits (`FenceWait`, `PresentWait`, `VisibilityWait`) |
| Backends & Decorators | `D3d12` (Windows), `Vulkan`, `Null`, `Validated<B>`, `Faulty<B>`, `Profiled<B>`, `Traced<B>`, `Budgeted<B>` |
| Errors | `GpuError`, `GraphError`, `InvalidKind`, `LostReason`, `NativeError` |

## Learning Path

Follow the guides in order alongside the runnable tutorials in [`samples/tutorials/tests/`](samples/tutorials/tests/):

| Guide | Topic | Companion Example |
|---|---|---|
| [01. Getting Started](docs/guide/01-getting-started.md) | Package setup, instances, adapters, devices, capability tokens, linear resource retirement | [`samples/tutorials/src/main.agni`](samples/tutorials/src/main.agni) |
| [02. Graphics & Compute](docs/guide/02-graphics-and-compute.md) | Render passes, push constants, bind groups, compute dispatches, vertex layouts | [`01_hello_triangle.agni`](samples/tutorials/tests/01_hello_triangle.agni), [`02_compute_buffer.agni`](samples/tutorials/tests/02_compute_buffer.agni) |
| [03. Frames, Swapchains & Async](docs/guide/03-frames-swapchains-and-async.md) | `FrameRing` + `WriteSlice`, swapchain resize/occlusion/dirty rects, async waits | [`04_async_frame_loop.agni`](samples/tutorials/tests/04_async_frame_loop.agni), [`tests/swapchain_render.agni`](tests/swapchain_render.agni) |
| [04. FrameGraph & Opt-In Helpers](docs/guide/04-frame-graph-and-helpers.md) | `FrameGraph`, `TransferBatch`, `GpuAllocator`, `PipelineCache`, HAL decorators | [`03_frame_graph_and_uploads.agni`](samples/tutorials/tests/03_frame_graph_and_uploads.agni), [`samples/vortex_demo/src/main.agni`](samples/vortex_demo/src/main.agni) |
| [05. Shaders, C11/C++ & Debugging](docs/guide/05-shaders-c-cpp-and-debugging.md) | Slang workflow & reflection, `rhift.h` (C11) & `rhift.hpp` (C++20/23), validation & diagnostics | [`capi/tests/test_c11.c`](capi/tests/test_c11.c), [`capi/tests/test_cpp.cpp`](capi/tests/test_cpp.cpp) |
| [06. 3D Lighting, Shadows & Camera](docs/guide/06-3d-lighting-shadows-and-camera.md) | Windowed 3D cube & mesh, moving point light, `d32_float` PCF shadow mapping, orbiting camera | [`samples/lit_shadow_3d/src/main.agni`](samples/lit_shadow_3d/src/main.agni), [`shaders/lit_shadow.slang`](shaders/lit_shadow.slang) |

## Repository Layout

- [`src/`](src/) â€” Core Agni library (`lib.agni`, `core/`, `types/`, `graph/`, `hal/{null_backend,d3d12,vulkan}/`, `frame.agni`, `transfer.agni`, `gpu_alloc.agni`, `cache.agni`, `async_wait.agni`, `retire.agni`).
- [`shaders/programs/`](shaders/programs/) supplies optional editable pipeline descriptors and a compute layout.
- [`shaders/`](shaders/) â€” Precompiled Slang DXIL/SPIR-V shaders (`out/`), Agni reflection modules (`src/gen_*.agni`), and lockfile (`shaders.lock.json`).
- [`bindings/`](bindings/) â€” Generated `rhift_d3d12` (`bind-c --com`) and `rhift_vulkan` bindings.
- [`samples/`](samples/) â€” Runnable samples (`tutorials/`, `lit_shadow_3d/`, `consumer_smoke/`, `triangle/`, `vortex_demo/`).
- [`capi/`](capi/) â€” Shared library (`rhift.dll` / `librhift.so`), C11 header (`include/rhift.h`), C++20/23 RAII header (`include/rhift.hpp`), and C/C++/fuzz tests.
- [`tests/`](tests/) â€” Integration tests across Null, D3D12, and Vulkan 1.3, plus compile-fail fixtures (`tests/reject/`).
- [`docs/architecture/rhift-design.md`](docs/architecture/rhift-design.md) â€” Architecture specification.

## License

MIT â€” see [LICENSE](LICENSE).
