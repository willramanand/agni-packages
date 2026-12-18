# 03. Frames, Swapchains & Async Reactor Loops

This guide covers multi-frame CPU/GPU pacing (`FrameRing`), windowed presentation (`Swapchain`), and integrating GPU waits with Crux R9 async (`OsReactor` + `FenceWait<B>` + `PresentWait<B>`).

See runnable code in:
- [`samples/tutorials/tests/03_frame_graph_and_uploads.agni`](../../samples/tutorials/tests/03_frame_graph_and_uploads.agni)
- [`samples/tutorials/tests/04_async_frame_loop.agni`](../../samples/tutorials/tests/04_async_frame_loop.agni)
- [`tests/swapchain_render.agni`](../../tests/swapchain_render.agni)
- [`tests/async_waits.agni`](../../tests/async_waits.agni)

---

## 1. Per-Frame Pacing with `FrameRing`, `UploadRing`, and `WriteSlice`

Creating a new upload buffer and command pool every frame wastes driver memory. `FrameRing<B>` manages `frames_in_flight` slots (1..4), giving each slot its own `CommandPool<B>` and bump-allocated mapped `UploadRing`:

```agni
var ring = try FrameRing<B>.new(&dev.core, 2, 65536); // 2 frames in flight, 64 KiB upload/slot
```

### Record and submit a frame

`begin` waits for the selected slot's last submission and collects completed work before lending the slot. The returned linear `FrameContext` owns its command list. Borrow the list and upload storage together, finish all writes, then consume the context.

```agni
var ctx = try ring.begin(&dev.core, timeout_ns);
let (cl, upload) = ctx.recording();
let part = try upload.write_bytes(data, 256);
cl.copy_buffer(upload.buffer(), part.offset, &destination, 0, part.size);
let sub = try (move ctx).submit(&mut dev.graphics);
```

The destination must be ready for copying. For typed writes, `upload.alloc<T>(count, align)` returns a write-only `WriteSlice<T>`. [The parallel fill example](../../tests/frame_ring_heaps.agni) splits a slice across jobs and joins them before submission.

**Migration.** Replace `ctx.pool.begin`, `ctx.flush`, direct queue submission and `ring.end` with the sequence above. A context flushes dirty bytes before queue submission and saves the actual receipt before returning it. Use `(move ctx).submit_present_dirty(&mut dev.graphics, move image, rects)` for a held swapchain image. It skips the image if flushing fails. Keep standalone pools and `CommandBatch` for lower-level multi-list work.

- Before submission, `(move ctx).abandon()` discards the recording. Propagating an error with `try` also releases the unsubmitted list. The next `begin` reuses the same slot and frame number. If you acquired an image separately and leave before calling `submit_present_dirty`, release it with `Queue.skip`.
- After submission, retire transient resources against `sub`. A cleanup error leaves the real receipt on the slot, so a retry waits for it. Never substitute an earlier receipt.
- A queue error can occur after the GPU accepted work but before signaling its fence. If `ring.requires_device_close()` is true, propagate the original error, stop submitting, abandon the ring and close the device. Regular collection is blocked until teardown. [Fault-injection tests](../../tests/frame_failures.agni) exercise these boundaries.

On a normal shutdown, retire the ring with the final graphics submission.

```agni
try (move ring).retire(&dev.core, last_sub);
```

---

## 2. Windowed Presentation (`Swapchain<B>`)

Request `.swapchain` when opening the device (`dev.features.swapchain`), then create a `Swapchain<B>` bound to a platform window (`NativeWindow.win32`, `NativeWindow.dcomp`, `NativeWindow.xcb`, `NativeWindow.wayland`, or `NativeWindow.headless` on `Null`):

```agni
var sc = try dev.core.create_swapchain(cap, &mut dev.graphics, win.native(), SwapchainDesc {
    width: 1280,
    height: 720,
    format: Format.rgba8_unorm, // Common SDR swapchain format; also bgra8_unorm / rgba16_float (HDR)
    buffer_count: 2,
    present_mode: PresentMode.fifo, // fifo, immediate, mailbox (when supported)
    alpha_mode: AlphaMode.opaque,   // Use AlphaMode.premultiplied for NativeWindow.dcomp
    waitable: true,                 // Enables DXGI frame-latency waitable handle on D3D12
});
```

### Handling All 4 `AcquireStatus` Outcomes

```agni
if (try sc.wait_for_frame(10000000000)) {
    match try sc.acquire(&dev.core, &mut dev.graphics, 10000000000) {
        .ready { image } => {
            // Render into `image.view()` / `image.texture()` ...
            let sub = try dev.graphics.present(&dev.core, move image);
        },
        .suboptimal { image } => {
            let sub = try dev.graphics.present(&dev.core, move image);
            try sc.resize(&dev.core, &mut dev.graphics, new_w, new_h);
        },
        .out_of_date => {
            try sc.resize(&dev.core, &mut dev.graphics, new_w, new_h);
        },
        .occluded => {
            // Window minimized/occluded: skip rendering this frame.
        },
    }
}
```

- **Linear `FrameImage<B>`**: Every acquired `image` **must** be consumed by either `dev.graphics.present(&dev.core, move image)` (or `present_dirty(..., dirty_rects)`) or `dev.graphics.skip(&dev.core, move image)`. Dropping `image` unconsumed fails compilation (`E0208`), and resizing the swapchain while `image` is held fails borrow checking (`E0202`).
- **Dirty-rect presentation**: Use `dev.graphics.present_dirty(&dev.core, move image, dirty_slice)` for partial UI damage updates (uses `IDXGISwapChain3.Present1` natively on Windows with `FLIP_DISCARD` dirty rects, `VK_KHR_incremental_present` when available on Vulkan).
- **Combined submit + present**: If you want to record commands and present in a single queue submission, use `dev.graphics.submit_present(&dev.core, move cl, move image)` (or `submit_present_dirty`).

---

## 3. Async Waits with Crux R9 (`OsReactor`, `FenceWait<B>`, `PresentWait<B>`)

Instead of blocking an OS thread in `dev.core.wait(...)` or `sc.wait_for_frame(...)`, use [`FenceWait<B>`](../../src/async_wait.agni) (`rhift::fence_wait`) and [`PresentWait<B>`](../../src/async_wait.agni) (`rhift::present_wait`) under `std::task::reactor::OsReactor`:

- `rhift::fence_wait(&dev.core, sub)` (`FenceWait<B>`) returns `GpuError?` (`null` on success):
  - **D3D12**: Arms `ID3D12Fence::SetEventOnCompletion` on a manual-reset Win32 event (no worker thread spawned).
  - **Vulkan**: Waits on `vkWaitSemaphores` for the timeline serial and signals the event handle.
  - **Null**: Hooks `Null` serial advancement/device-lost notifications so async tests exercise real `.pending` -> OS event wakeups cleanly.
  - Under `task::block_on` (no reactor in `Context`), falls back automatically to synchronous `device_wait_serial`.
  - Dropping `FenceWait<B>` mid-flight immediately deregisters its `OsReactor` watch (`reactor.len()` drops back to `0`).
- `rhift::present_wait(&*sc)` (`PresentWait<B>`) waits on a waitable D3D12 swapchain's frame-latency handle via `OsReactor` (or completes immediately if a slot is free or on Vulkan/Null). Note: Windows `OsReactor` uses `WaitForMultipleObjectsEx`, which consumes one semaphore count upon waking from DXGI's `GetFrameLatencyWaitableObject`.

### Example Async Render Loop (`04_async_frame_loop.agni`)

```agni
import std::task::reactor::OsReactor;
import std::task::timer;
import std::time::Duration;

// Write concrete `async fn` per backend (`B: Null`, `D3d12`, `Vulkan`):
// generic `async fn<B: Backend>` is not yet supported in Crux (E0901).
async fn frame_loop(
    dev: &mut rhift::Device<D3d12>,
    sc: &mut rhift::Swapchain<D3d12>,
): i32 {
    for (var i: u32 = 0; i < 60; i += 1) {
        if (await rhift::present_wait(&*sc) != null) { return 1; }

        match sc.acquire(&dev.core, &mut dev.graphics, 5000000000) {
            ok(acq) => {
                match move acq {
                    .ready { image } | .suboptimal { image } => {
                        match dev.graphics.present(&dev.core, move image) {
                            ok(sub) => {
                                if (await rhift::fence_wait(&dev.core, sub) != null) { return 2; }
                            },
                            err(_) => { return 3; },
                        }
                    },
                    .out_of_date => { discard sc.resize(&dev.core, &mut dev.graphics, 1280, 720); },
                    .occluded => { discard await timer::sleep(Duration.from_millis(16)); },
                }
            },
            err(_) => { return 4; },
        }
    }
    return 0;
}
```

Drive the coroutine to completion on an OS reactor:

```agni
var r = try OsReactor.new();
let rc = try r.block_on(frame_loop(&mut dev, &mut sc));
assert(r.len() == 0);
```
