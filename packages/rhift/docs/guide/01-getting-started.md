# 01. Getting Started with Rhift

This guide walks through creating a new Agni project that uses Rhift, discovering GPUs, opening a device safely, and understanding Rhift's ownership rules.

For a real window, start with [First window](../../samples/first_window/README.md). Use `DefaultGpu.open` and `gpu.open_window` from the optional `rhift_window` package for a dedicated display. The [window API review](../window-api-review.md) covers explicit device, swapchain and queue control. Headless applications only need `rhift`.

```agni
let inst = try Instance<B>.create(InstanceDesc { .. });
var dev = try inst.open_default(DeviceDesc.presenting());
```

`presenting()` adds swapchain support to the normal request. Edit the descriptor before opening to request other queues or features. The first adapter advertising the whole request wins in backend order. No match returns `no_suitable_adapter`. If opening the selected adapter fails, the original error is returned. Use `inst.adapters()` and `inst.open(...)` for explicit selection. Surface creation can still fail for the chosen platform window.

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
rhift = { path = "../path/to/rhift", version = "0.10.1" }
rhift_programs = { path = "../path/to/rhift/shaders/programs", version = "0.1.0" }
rhift_shaders = { path = "../path/to/rhift/shaders", version = "0.1.0" }
```

The two shader packages are optional checkout dependencies. Use `rhift_shaders` for the blobs and reflected types. Add `rhift_programs` for the ready-to-edit descriptors used in [the graphics and compute tutorial](02-graphics-and-compute.md). Keep the checkout layout, including Rhift’s sibling `jobs` package. A client supplying its own shaders can omit both shader packages.

Before building offline with `--locked`, generate your package lockfile once:

```powershell
agni fetch --manifest-path agni.toml
agni build --offline --locked --manifest-path agni.toml
```

---

## 2. Backends and Cross-Platform Imports

Backends implement [`hal::backend::Backend`](../../src/hal/backend.agni). You pick the backend via a generic type parameter `B: Backend` on your renderer functions:

- `rhift::Null` â€” Software/mock backend available everywhere. Ideal for fast CI, unit tests, and deterministic fault/timeline testing without GPU drivers.
- `rhift::Vulkan` â€” Vulkan 1.3 backend (Windows & Linux).
- `rhift::D3d12` â€” Direct3D 12 backend (**Windows only**, gated with `@target::os("windows")`).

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

## 5. Resource ownership and completion

A successful queue submission returns a `Submission`. Keep that receipt. Retirement consumes an owner immediately and queues its GPU resource for reclamation after the relevant work completes. You can bind one receipt when several resources have the same final use.

```agni
let retire = dev.core.retire_after(sub);
try retire.compute_pipeline(move pso);
try retire.bind_group(move bg);
try retire.bind_group_layout(move bgl);
try retire.buffer(move params_ubo);
try retire.buffer(move storage);
try retire.buffer(move upload);
try retire.buffer(move readback);
```

Each call has its own result. If one fails, earlier operations stay committed. Never retry a moved owner. For best-effort cleanup that attempts every remaining operation and returns the first error, see [SceneGpu.retire](../../samples/lit_shadow_3d/src/main.agni). The equivalent single call is `try dev.core.retire_buffer(move readback, sub)`.

Use a receipt from this device that follows **every** use. When multiple queues use a resource, explicitly join their dependencies before retiring it. The highest numeric serial alone says nothing about another queue. Keep the device alive for as long as its resources are in use.

### Teardown

Discard a recording with `(move ctx).abandon()`. Abandoning a resource token leaves the tracked resource for device teardown. Use ordinary retirement to reclaim unused resources on a live device. A failed queue handoff can require device close. Check `ring.requires_device_close()` and stop using the ring in that case.

For normal shutdown, finish or cancel the active frame, drain outstanding work, collect completed resources for each used queue and close the swapchain before closing the device. This single-queue example has no swapchain.

```agni
try dev.wait_idle();
try dev.core.collect_retired(dev.graphics.id());
(move dev).close();
```

[Ownership checks](../../tests/reject/) cover reuse after a move, overlapping recording loans and resizing a borrowed swapchain.
