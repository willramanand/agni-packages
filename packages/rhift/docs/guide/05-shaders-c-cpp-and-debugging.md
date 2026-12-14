# 05. Shaders, C11/C++ Integration & Debugging

This guide explains how Rhift compiles Slang shaders with typed reflection, how to link Rhift from C11 or C++20/C++23 projects, and how to diagnose validation or device-lost errors.

---

## 1. Slang Shader Workflow (`tools/compile-shaders.py`)

Rhift compiles `.slang` sources in `shaders/` into:
- **DXIL** (`sm_6_0`, `.dxil`) for D3D12
- **SPIR-V** (`spirv_1_6 / vulkan1.3`, `.spv`) for Vulkan
- **Crux reflection modules** (`shaders/src/gen_<name>.cx`) containing binding slot constants and C-layout structs with runtime `verify_layout()` checks
- **A locked SHA-256 manifest** (`shaders/shaders.lock.json`)

### Commands

```powershell
# Recompile all shaders/*.slang and update shaders/shaders.lock.json (Windows)
python tools/compile-shaders.py --build

# Verify lockfile hashes and ensure recompiling produces byte-identical blobs
python tools/compile-shaders.py --check

# Fast cross-platform lock + header check (Windows & Linux)
python tools/compile-shaders.py --verify-lock
```

### Embedding Your Own Shader Blobs

Inside Crux packages, embed precompiled shader bytes at compile time with `@build::embed`:

```crux
const MY_VS_DXIL: Slice<u8> = @build::embed("../shaders/out/triangle_vs.dxil");
const MY_VS_SPV:  Slice<u8> = @build::embed("../shaders/out/triangle_vs.spv");
```

Or depend on `rhift_shaders` (`shaders/clynx.toml`) and call helpers such as `rhift_shaders::triangle_vs_dxil()` and `rhift_shaders::gen_triangle::verify_layout()`.

---

## 2. Using Rhift from C11 (`capi/include/rhift.h`)

[`capi/`](../../capi/) builds `rhift.dll` + `rhift.lib` (Windows) / `librhift.so` (Linux) and generates [`capi/include/rhift.h`](../../capi/include/rhift.h).

### Build the C Shared Library

```powershell
clynx build --offline --locked --manifest-path capi/clynx.toml          # Dev
clynx build --offline --locked --manifest-path capi/clynx.toml --release # Release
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
clang -std=c11 -Wall -Wextra -Werror -Icapi\include my_app.c capi\.clynx\build\release\rhift.lib -o my_app.exe
```
Compile on Linux:
```bash
clang -std=c11 -pthread -Wall -Wextra -Werror -Icapi/include my_app.c -Lcapi/.clynx/build/release -lrhift -Wl,-rpath,capi/.clynx/build/release -o my_app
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

```crux
let msgs = dev.core.debug_message_count();
assert(msgs == 0);
```

### Handling Device Lost & GPU Crash Diagnostics

Set `gpu_crash_info: true` on `InstanceDesc` to enable GPU breadcrumb/crash diagnostics (`VK_EXT_device_fault` / DRED where supported). When any call returns `GpuError.device_lost { reason }`, query the crash report:

```crux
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
| `E0901` on generic `async fn` or `await` | Crux R9 currently lowers `await` only inside non-generic `async fn`s. Write one concrete `async fn` per backend (`Null`, `D3d12`, `Vulkan`); `rhift::fence_wait` and `rhift::present_wait` already work inside any concrete `async fn`. |
| D3D12 copy/pitch validation message | Texture-to-buffer copy `row_pitch` must be a multiple of `256` bytes (`D3D12_TEXTURE_DATA_PITCH_ALIGNMENT`). |
| `InvalidKind.invalid_state` on `write_buffer` / `read_buffer` | `write_buffer` requires `MemoryUsage.upload` or `MemoryUsage.gpu_upload`; `read_buffer` requires `MemoryUsage.readback`. Device-local buffers use `TransferBatch` or `copy_buffer`. |
| `GpuError.unsupported` on `create_compute_pipeline` / `create_swapchain` | Request the capability in `DeviceDesc.request` (`.compute`, `.swapchain`, etc.) and check your adapter's `supported` flags. |
