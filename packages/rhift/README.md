# rhift

GPU hardware abstraction layer for Agni targeting Direct3D 12 (Windows), Vulkan 1.3 (Windows and Linux), and a deterministic headless `Null` backend, plus C11 ([`capi/include/rhift.h`](capi/include/rhift.h)) and header-only C++20/23 ([`capi/include/rhift.hpp`](capi/include/rhift.hpp)) bindings.

## Install

```sh
agni add rhift
```

```toml
[dependencies]
rhift = "0.10.1"
```

For local checkout development when sibling directories share a parent:

```toml
[dependencies]
rhift = { path = "../agni-packages/packages/rhift" }
```

## Quickstart

Headless device setup, buffer upload, command submission, and explicit retirement ([`examples/quickstart.agni`](examples/quickstart.agni)):

```agni
module main;

import rhift::{BufferDesc, DeviceDesc, GpuError, Instance, InstanceDesc, Null, QueueKind};
import std::io;

fn run() fails GpuError {
    let inst = try Instance<Null>::create(InstanceDesc { allow_software: true, .. });
    let adapters = inst.adapters();
    var dev = try inst.open(&adapters[0], DeviceDesc { .. });
    var buf = try dev.core.create_buffer(BufferDesc::upload(64));
    let payload: u32[4] = [1, 2, 3, 4];
    try dev.core.write_value(&mut buf, 0, &payload);

    var pool = try dev.core.create_command_pool(QueueKind::graphics);
    let cl = try pool.begin(&dev.core);
    let sub = try dev.graphics.submit(&dev.core, move cl);
    assert(try dev.core.wait(sub, 5_000_000_000));

    try dev.core.retire_buffer(move buf, sub);
    try dev.core.collect_retired(dev.graphics.id());
    (move dev).close();
    discard io::println($"Submitted serial {sub.serial.repr()} on {adapters[0].name_view()}");
    return ok();
}

fn main(): i32 {
    match run() {
        ok() => {
            return 0;
        },
        err(_) => {
            discard io::eprintln("rhift quickstart failed");
            return 1;
        },
    }
}
```

## Features

- **Static monomorphization**: Backends implement `hal::backend::Backend` (`D3d12`, `Vulkan`, `Null`) plus opt-in decorators (`Validated<B>`, `Faulty<B>`, `Profiled<B>`, `Traced<B>`, `Budgeted<B>`) with no virtual dispatch in draw/dispatch loops.
- **Explicit linear resource lifetimes**: `Buffer`, `Texture`, `TextureView`, `Sampler`, pipelines, `CommandList`, and `FrameImage` are `linear` types that must be retired against a submission serial (`retire_*` / `retire_after`) or explicitly abandoned with `.abandon()`.
- **Mutable borrow tracking**: Active `RenderPass`, `ComputePass`, and acquired swapchain frames hold mutable borrows that prevent overlapping operations through the Agni API.
- **Opt-in helpers**: [`FrameRing`](src/frame.agni), [`UploadRing`](src/frame.agni) + `WriteSlice`, [`FrameGraph`](src/graph.agni), [`TransferBatch`](src/transfer.agni), [`GpuAllocator`](src/gpu_alloc.agni), [`PipelineCache`](src/cache.agni), and async waits ([`FenceWait` / `PresentWait` / `VisibilityWait`](src/async_wait.agni)).
- **C11 & C++ wrappers**: Exported `rhift_*` entry points validate non-null pointers, descriptor `size_bytes`, bounds, and generation-tagged handles, exercised by `rhift_capi`'s `deny-panic-from` check and fuzz suite.

## Responsibility & Checks

`rhift` wraps native GPU APIs and checks descriptor sizes, handle generations, and API-level linear lifetimes. It does **not** guarantee GPU/driver memory safety, shader correctness, OS process isolation, or freedom from driver faults or crashes. Consumers are responsible for shader validation, synchronization correctness, valid native window/pointer lifetimes across FFI boundaries, untrusted asset/shader handling, and host driver/runtime configuration.

## Samples

| Task | Source | Guide |
| --- | --- | --- |
| Minimal headless device, buffer & submit | [`examples/quickstart.agni`](examples/quickstart.agni) | [01. Getting Started](docs/guide/01-getting-started.md) |
| Discover adapters & pick platform backend | [`samples/tutorials/src/main.agni`](samples/tutorials/src/main.agni) | [01. Getting Started](docs/guide/01-getting-started.md) |
| Open a window, draw & present a triangle | [`samples/first_window/src/triangle.agni`](samples/first_window/src/triangle.agni) | [First window](samples/first_window/README.md) |
| Offscreen triangle with typed push block | [`samples/tutorials/tests/01_hello_triangle.agni`](samples/tutorials/tests/01_hello_triangle.agni) | [02. Graphics & Compute](docs/guide/02-graphics-and-compute.md) |
| Compute dispatch with generated layout | [`samples/tutorials/tests/02_compute_buffer.agni`](samples/tutorials/tests/02_compute_buffer.agni) | [02. Graphics & Compute](docs/guide/02-graphics-and-compute.md) |
| FrameGraph, FrameRing & TransferBatch | [`samples/tutorials/tests/03_frame_graph_and_uploads.agni`](samples/tutorials/tests/03_frame_graph_and_uploads.agni) | [04. FrameGraph & Helpers](docs/guide/04-frame-graph-and-helpers.md) |
| Async fence & present waits | [`samples/tutorials/tests/04_async_frame_loop.agni`](samples/tutorials/tests/04_async_frame_loop.agni) | [03. Frames & Async](docs/guide/03-frames-swapchains-and-async.md) |
| Downstream consumer smoke test | [`samples/consumer_smoke/src/main.agni`](samples/consumer_smoke/src/main.agni) | [05. Shaders, C/C++ & Debugging](docs/guide/05-shaders-c-cpp-and-debugging.md) |
| 3D lighting, shadows & orbiting camera | [`samples/lit_shadow_3d/src/main.agni`](samples/lit_shadow_3d/src/main.agni) | [06. 3D Lighting & Shadows](docs/guide/06-3d-lighting-shadows-and-camera.md) |
| Vortex compute/render demo | [`samples/vortex_demo/src/main.agni`](samples/vortex_demo/src/main.agni) | [04. FrameGraph & Helpers](docs/guide/04-frame-graph-and-helpers.md) |
| Upload, window & retirement tests | [`tests/frame_upload.agni`](tests/frame_upload.agni), [`tests/window_frame.agni`](tests/window_frame.agni), [`tests/retire_after.agni`](tests/retire_after.agni) | [Migration table](docs/guide/07-api-migration.md) |

## Verification & Docs

```powershell
# Adapter discovery & tutorials
agni build --offline --locked --manifest-path samples/tutorials/agni.toml
agni test --offline --locked --manifest-path samples/tutorials/agni.toml

# Windows verification suite (set AGNI_BIN or pass -AgniBin PATH)
pwsh -NoProfile -File tools/check.ps1 -SkipLinux
```

- [Architecture specification](docs/architecture/rhift-design.md)
- [Window API review](docs/window-api-review.md)
- [Verification report](docs/api-verification.md)
- [Shader build instructions](tools/shaders/README.md)
- [Reproducing bindings](bindings/README.md)

## License

MIT — see [LICENSE](LICENSE).
