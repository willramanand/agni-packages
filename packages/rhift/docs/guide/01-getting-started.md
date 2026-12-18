# 01. Getting Started with Rhift

This guide walks through creating a new Agni project that uses Rhift, discovering GPUs, opening a device safely, and understanding Rhift's ownership rules.

See runnable code for this chapter in:
- [`samples/tutorials/src/main.agni`](../../samples/tutorials/src/main.agni) (adapter discovery)
- [`samples/tutorials/tests/01_hello_triangle.agni`](../../samples/tutorials/tests/01_hello_triangle.agni) (first device & resource lifecycle)

---

## 1. Create a New Package Using Rhift

Create an `agni.toml` manifest next to your `src/main.agni`:

```toml
[package]
name = "my_app"
version = "0.1.0"
entry = "src/main.agni"

[dependencies]
rhift = { path = "../path/to/rhift", version = "0.2.0" }
rhift_shaders = { path = "../path/to/rhift/shaders", version = "0.1.0" }
```

Before building offline with `--locked`, generate your package lockfile once:

```powershell
agni fetch --manifest-path agni.toml
agni build --offline --locked --manifest-path agni.toml
```

---

## 2. Backends and Cross-Platform Imports

Backends implement [`hal::backend::Backend`](../../src/hal/backend.agni). You pick the backend via a generic type parameter `B: Backend` on your renderer functions:

- `rhift::Null` — Software/mock backend available everywhere. Ideal for fast CI, unit tests, and deterministic fault/timeline testing without GPU drivers.
- `rhift::Vulkan` — Vulkan 1.3 backend (Windows & Linux).
- `rhift::D3d12` — Direct3D 12 backend (**Windows only**, gated with `@target::os("windows")`).

Guard `D3d12` imports so your code stays portable to Linux:

```agni
import rhift;
import rhift::Backend;
import rhift::Null;
import rhift::Vulkan;

@target::os("windows")
import rhift::D3d12;
```

You can also ask Rhift which native backend it recommends at runtime using `rhift::pick(Preference.auto)` (`D3d12` on Windows, `Vulkan` on Linux).

---

## 3. Instance Creation & Adapter Discovery

Every Rhift program starts by creating an `Instance<B>` and listing available `AdapterInfo` entries:

```agni
let inst = try Instance<B>.create(InstanceDesc {
    debug: DebugLevel.validation, // Enable D3D12 debug layer / Vulkan validation in dev
    allow_software: true,         // Include WARP / SwiftShader / llvmpipe adapters
    ..
});

let adapters = inst.adapters();
for (var i: usize = 0; i < adapters.len(); i += 1) {
    let a = &adapters[i];
    // Human-readable name (`name_view()`), VRAM size, and `a.limits` hardware metrics:
    discard io::println($"[{a.index}] {a.name_view()} vram={a.dedicated_video_memory}");
}
```

### Checking Optional Features

`AdapterInfo.supported` is a `FeatureSet` bitmask (`Flags<Feature>`). T0 core features (buffers, 2D textures, views, samplers, graphics pipelines, basic queues) are enabled by default in `DeviceDesc { .. }`. For optional capabilities, request them explicitly:

```agni
var req = rhift::feature_set_t0();
req.insert(.compute);    // Optional: compute queues/pipelines
req.insert(.swapchain);  // Optional: window presentation
// Other flags: .depth, .indirect_count, .bindless, .timeline,
//              .dynamic_rendering, .external_interop, .mesh_shader, .ray_query, .vrs

var dev = try inst.open(&adapters[0], DeviceDesc {
    request: req,
    queues: QueueRequest { compute: true, copy: false },
    frames_in_flight: 2, // Allowed range: 1..8
    ..
});
```

When `inst.open` succeeds, it mints unforgeable capability tokens on `dev.features` (for example `dev.features.compute: ComputeCap?` and `dev.features.swapchain: SwapchainCap?`). APIs like `create_compute_pipeline(cap, ...)` and `cl.compute(cap)` accept the token, turning unsupported GPU usage into a compile-time/capability check.

---

## 4. Two Core Agni Rules You Will Use Everywhere

1. **Struct literals passed by reference need a `let` binding first (`E0106`)**:
   In Agni, `&GraphicsPipelineDesc { .. }` fails with `E0106: a borrow requires an addressable place`. Always assign the descriptor to a local variable first:
   ```agni
   let desc = GraphicsPipelineDesc { ... };
   let pso = try dev.core.create_graphics_pipeline(&desc);
   ```
2. **Error propagation uses `try` + `fails GpuError` (or explicit `match`)**:
   Functions returning `T fails GpuError` return early on `try ...`. When returning normally at the end, wrap the value in `return ok(val);` (or `return ok();` for void). Remember `match` arms on noncopyable `Result` payloads must move the value (`match move res`).

---

## 5. GPU Resource Lifetimes (Linear Ownership)

In C/C++ GPU APIs, two classic bugs cause intermittent crashes:
1. Forgetting to destroy a buffer/texture/pipeline (leak).
2. Destroying a resource while a submitted GPU command list is still reading it (GPU use-after-free).

Rhift makes both **compile-time errors (`E0208`)**:

- Resource types (`Buffer`, `Texture`, `TextureView`, `Sampler`, `BindGroupLayout`, `BindGroup`, `GraphicsPipeline`, `ComputePipeline`, `CommandList<B>`, `FrameImage<B>`, `FrameRing<B>`) are `linear` structs. You **cannot** silently drop them or fall off the end of a scope with them still in variables.
- Instead, you consume every resource by either:
  1. **Retiring it with the last `Submission` that used it** (normal path):
     ```agni
     let sub = try dev.graphics.submit(&dev.core, move cl);

     try dev.core.retire_graphics_pipeline(move pso, sub);
     try dev.core.retire_texture_view(move color_view, sub);
     try dev.core.retire_texture(move color_tex, sub);
     try dev.core.retire_buffer(move readback, sub);

     // Once `sub` finishes (or during `FrameRing.begin`), reclaim finished handles:
     discard try dev.core.wait(sub, 10000000000);
     discard try dev.core.collect_retired(dev.graphics.id());
     ```
  2. **Abandoning it cleanly on an unsubmitted error path**:
     If command recording fails *before* submission (or on an unused resource), call `(move res).abandon()` (or `(move cl).abandon()`). Calling `abandon()` releases the CPU/GPU object immediately without waiting on a fence, so never call `abandon()` on something a live GPU queue is currently reading.

### Teardown Order

Always wait for work (or retire & collect all resources) and close the device cleanly at shutdown:

```agni
try dev.wait_idle();
discard try dev.core.collect_retired(dev.graphics.id());
(move dev).close();
```

If you opened a swapchain, drain the device (`try dev.wait_idle()`), close the `Swapchain<B>` (`(move sc).close()`), wait idle again if needed, and then `(move dev).close()`. You can inspect [`tests/reject/`](../../tests/reject/) to see the exact compile-time errors Rhift enforces against unconsumed buffers, unconsumed command lists, unconsumed frame images, nested render passes, and resizing a swapchain while a frame is held.
