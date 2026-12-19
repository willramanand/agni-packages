# 05. Shaders, C11/C++ Integration & Debugging

This guide explains how Rhift compiles Slang shaders with typed reflection, how to link Rhift from C11 or C++20/C++23 projects, and how to diagnose validation or device-lost errors.

---

## 1. Slang shader workflows

For [First window](../../samples/first_window/README.md), declare the entries in the application manifest and run the [native Agni shader tool](../../tools/shaders/README.md). The resulting [application module](../../samples/first_window/src/shaders/triangle.agni) provides both `Push` and `pipeline(format)`. The tool verifies standalone push-only graphics programs. The module checks sizes and offsets at compile time.

### Bundled shader catalog

Rhift generates the following files from the `.slang` sources in `shaders/`.

- **DXIL** (`.dxil`) for D3D12. The default is `sm_6_0`. Mesh-triangle and ray-query stages use `sm_6_5`.
- **SPIR-V** (`spirv_1_6 / vulkan1.3`, `.spv`) for Vulkan
- **Agni reflection modules** (`shaders/src/gen_<name>.agni`) containing binding slot constants and C-layout structs with runtime `verify_layout()` checks
- **A locked SHA-256 manifest** (`shaders/shaders.lock.json`)

The [optional program package](../../shaders/programs/src/lib.agni) supplies static descriptors for the bundled examples. The shader package itself does not import Rhift. It exposes generated binding kinds as integer-backed enums and keeps slots, byte counts and workgroup sizes as quantities. Shader reflection happens during generation. There is no per-draw descriptor lookup.

A generated `Plain` block has checked field offsets, size and initialization. Validate `verify_layout()` once before creating each program. For the triangle, SPIR-V reports a 48-byte aligned extent and DXIL reports 40 bytes. Both layouts have the same 40 occupied bytes. Upload exactly those bytes. If the targets disagree on a field or the host layout cannot be proved, keep explicit packing and update the generation tests.

### From a bundled shader to a descriptor

`rhift_programs::triangle_for(surface.format())` is an ordinary Agni function in [the generated module](../../shaders/programs/src/lib.agni). It constructs a `GraphicsPipelineDesc` with references to the existing shader binaries, reflected entry points, the 40-byte push range, empty vertex input slices and the color format supplied by the caller. The application edits raster policy and calls `create_graphics_pipeline` once. The descriptor does no shader compilation, reflection lookup or GPU allocation. `triangle()` keeps the default color format.

`slangc` emits per-target reflection JSON during regeneration. [The generator](../../tools/shaders/src/catalog.agni) checks layouts and stage combinations and emits the typed data and descriptor functions. Changing a shader can require regeneration. Building or running the committed application needs neither Python nor Slang. The repository verification scripts still use Python.

### Commands

Use the [Agni shader tool](../../tools/shaders/README.md#bundled-shader-catalog) from the Rhift package directory. Set `RHIFT_TOOLCHAIN_DIR` to an absolute path if the pinned Windows tools are outside `.local/toolchain`. The portable lock check verifies 85 files without invoking Slang. On Linux omit `.exe` and use only `--verify-lock`.

```powershell
agni build --manifest-path tools/shaders/agni.toml --offline --locked --release -j 1
$shader = './tools/shaders/.agni/build/release/rhift_shader.exe'
& $shader --catalog --verify-lock

# After editing the catalog on Windows, regenerate and compare the outputs.
& $shader --catalog --build
& $shader --catalog --check
```

### Embedding Your Own Shader Blobs

Inside Agni packages, embed precompiled shader bytes at compile time with `@build::embed`:

```agni
const MY_VS_DXIL: Slice<u8> = @build::embed("../shaders/out/triangle_vs.dxil");
const MY_VS_SPV:  Slice<u8> = @build::embed("../shaders/out/triangle_vs.spv");
```

Or depend on `rhift_shaders` (`shaders/agni.toml`) and call helpers such as `rhift_shaders::triangle_vs_dxil()` and `rhift_shaders::gen_triangle::verify_layout()`.

---

## 2. Using Rhift from C11 (`capi/include/rhift.h`)

[`capi/`](../../capi/) builds `rhift.dll` + `rhift.lib` (Windows) / `librhift.so` (Linux) and generates [`capi/include/rhift.h`](../../capi/include/rhift.h).

### Build the C Shared Library

```powershell
agni build --offline --locked --manifest-path capi/agni.toml          # Dev
agni build --offline --locked --manifest-path capi/agni.toml --release # Release
```

### Minimal C11 Pattern ([`capi/tests/test_c11.c`](../../capi/tests/test_c11.c))

1. **Always set `desc.size_bytes = sizeof(desc)`** on every descriptor struct (version/bounds protection).
2. **Check `RhiftStatus == RhiftStatus_ok`** on every call. Handle out-parameters are 64-bit generation-checked tokens (`RhiftDevice`, `RhiftBuffer`, etc.) and are zeroed automatically on failure.

```c
#include "rhift.h"
#include <stdio.h>
#include <string.h>

int main(void) {
    RhiftInstanceDesc idesc;
    memset(&idesc, 0, sizeof(idesc));
    idesc.size_bytes = (uint32_t)sizeof(idesc);
    idesc.backend = RhiftBackend_vulkan; // Or Null / D3d12 (Windows)
    idesc.debug = RhiftDebugLevel_validation;
    idesc.allow_software = true;

    RhiftInstance inst = {0};
    if (rhift_instance_create(&idesc, &inst) != RhiftStatus_ok) return 1;

    RhiftDeviceDesc ddesc;
    memset(&ddesc, 0, sizeof(ddesc));
    ddesc.size_bytes = (uint32_t)sizeof(ddesc);
    ddesc.frames_in_flight = 2u;

    RhiftDevice dev = {0};
    if (rhift_device_create(inst, &ddesc, &dev) != RhiftStatus_ok) {
        rhift_instance_destroy(inst);
        return 2;
    }

    /* Record & submit work, retire handles, then clean up */
    rhift_device_wait_idle(dev);
    rhift_device_destroy(dev);
    rhift_instance_destroy(inst);
    return 0;
}
```

Compile on Windows with Clang (`vcvars64.bat` environment):
```cmd
clang -std=c11 -Wall -Wextra -Werror -Icapi\include my_app.c capi\.agni\build\release\rhift.lib -o my_app.exe
```
Compile on Linux:
```bash
clang -std=c11 -pthread -Wall -Wextra -Werror -Icapi/include my_app.c -Lcapi/.agni/build/release -lrhift -Wl,-rpath,capi/.agni/build/release -o my_app
```
Remember to place `rhift.dll` alongside `my_app.exe` on Windows.

---

## 3. Using Rhift from C++20 / C++23 (`capi/include/rhift.hpp`)

[`capi/include/rhift.hpp`](../../capi/include/rhift.hpp) provides a header-only, **zero-exception** (`-fno-exceptions`) RAII layer returning `rhift::Expected<T>` (and automatically ends render/compute passes when `RenderPass`/`ComputePass` leaves scope):

```cpp
#include "rhift.hpp"

int main() {
    auto inst_r = rhift::Instance::create({
        .backend = rhift::Backend::Vulkan,
        .debug = rhift::DebugLevel::Validation,
        .allow_software = true,
    });
    if (!inst_r) return 1;
    auto inst = std::move(inst_r).value();

    auto dev_r = inst.open_device({.adapter_index = 0u, .frames_in_flight = 2u});
    if (!dev_r) return 2;
    auto dev = std::move(dev_r).value();

    auto pool_r = dev.create_command_pool(rhift::QueueKind::Graphics);
    auto cl_r = pool_r.value().begin();
    auto cl = std::move(cl_r).value();

    // ... barriers, begin_render_pass / draw, end block ...
    auto sub = dev.submit(std::move(cl)).value();
    dev.wait(sub);
    // RAII destructors retire/destroy in safe order cleanly.
    return 0;
}
```

See the full C++ golden triangle + compute + swapchain example in [`capi/tests/test_cpp.cpp`](../../capi/tests/test_cpp.cpp).

---

## 4. Debugging, Validation & Troubleshooting

### Enabling Validation & Assert-Zero Messages

During development, open instances with `DebugLevel.validation` (or `DebugLevel.gpu_validation` for deep shader-level checks). Assert zero validation warnings or errors before shutdown:

```agni
let msgs = dev.core.debug_message_count();
assert(msgs == 0);
```

### Reading typed diagnostics

Use `validated_hazard_count<B>(&dev.core)` and `validated_last_hazard<B>(&dev.core)` on a `Device<Validated<B>>`. The latter returns `Hazard?`. An initial reading is `Hazard.none`. Unknown or unavailable readings return `null`. Raw observation hooks remain available to existing tooling.

Use `NativeError.backend_kind()` for known backends and keep the original `backend` byte for telemetry. The diagnostic IDs are Null 0, D3D12 1 and Vulkan 2. Packed C handles use their own private tags. Never pass one encoding to the other.

C declarations and public layouts are unchanged. Regenerate the header and library together with the same Agni version and rebuild hosts. The link guard covers the generator banner, which changed with the unified driver.

### Handling Device Lost & GPU Crash Diagnostics

Set `gpu_crash_info: true` on `InstanceDesc` to enable GPU breadcrumb/crash diagnostics (`VK_EXT_device_fault` / DRED where supported). When any call returns `GpuError.device_lost { reason }`, query the crash report:

```agni
if (dev.core.is_lost()) {
    let report = dev.core.query_crash_report();
    // Inspect report fields / LostReason before closing resources
}
```

### Common Compile & Validation Errors

| Diagnostic / Error | Cause & Fix |
|---|---|
| `E0208: unconsumed linear value` | You let a `Buffer`, `Texture`, `Pipeline`, `CommandList`, `FrameImage`, or `FrameRing` drop without retiring (`retire_*` + `sub`), submitting (`submit`), presenting (`present`/`skip`), or calling `.abandon()`. |
| `E0202: overlapping mutable borrow` | A `RenderPass`/`ComputePass` (`cl.render(...)` / `cl.compute(...)`) or acquired `FrameImage` is still in scope while calling another command or `sc.resize(...)`. Put passes inside a `{ ... }` block so they close before transitions/copies. |
| `E0106: a borrow requires an addressable place` | Passed `&Struct { .. }` directly; bind `let d = Struct { .. };` first and pass `&d`. |
| D3D12 copy/pitch validation message | Texture-to-buffer copy `row_pitch` must be a multiple of `256` bytes (`D3D12_TEXTURE_DATA_PITCH_ALIGNMENT`). |
| `InvalidKind.invalid_state` on `write_buffer` / `read_buffer` | `write_buffer` requires `MemoryUsage.upload` or `MemoryUsage.gpu_upload`; `read_buffer` requires `MemoryUsage.readback`. Device-local buffers use `TransferBatch` or `copy_buffer`. |
| `GpuError.unsupported` on `create_compute_pipeline` / `create_swapchain` | Request the capability in `DeviceDesc.request` (`.compute`, `.swapchain`, etc.) and check your adapter's `supported` flags. |
