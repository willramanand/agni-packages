# 03. Frames, Swapchains & Async Reactor Loops

This guide covers multi-frame CPU/GPU pacing (`FrameRing`), windowed presentation (`Swapchain`), and integrating GPU waits with Agni async functions (`OsReactor` + `FenceWait<B>` + `PresentWait<B>`).

See runnable code in:
- [`samples/tutorials/tests/03_frame_graph_and_uploads.agni`](../../samples/tutorials/tests/03_frame_graph_and_uploads.agni)
- [`samples/tutorials/tests/04_async_frame_loop.agni`](../../samples/tutorials/tests/04_async_frame_loop.agni)
- [`tests/swapchain_render.agni`](../../tests/swapchain_render.agni)
- [`tests/async_waits.agni`](../../tests/async_waits.agni)

---

## 1. Per-Frame Pacing with `FrameRing`, `UploadRing`, and `WriteSlice`

Creating a new upload buffer and command pool every frame wastes driver memory. `FrameRing<B>.new` manages `frames_in_flight` slots (1..4), giving each slot its own `CommandPool<B>` and bump-allocated mapped `UploadRing`:

```agni
var ring = try FrameRing<B>.new(&dev.core, 2, 65536); // 2 frames in flight, 64 KiB upload/slot
```

### Upload an image in place

For one complete, tightly packed sampled image, create the texture with `.copy_dst` and `.sampled` usage. Retain it through the returned receipt. This example initializes a new texture. A replacement in an existing texture needs its actual prior state.

```agni
var ctx = try ring.begin(&dev.core, timeout_ns);
try ctx.upload_texture(&tex, pixels, .undefined, .shader_read);
let sub = try (move ctx).submit(&mut dev.graphics);
```

The frame copies the source into mapped slot storage during the call. Only submission flushes and hands off the list. Use `upload_texture_region` with `TextureUpload` for a strided source or `copy_texture_region` when you own the transitions. Coordinates are texels. Offset and stride are bytes, measured between block rows for compressed formats. The last row needs only the bytes actually copied. Explicitly order consecutive writes, including overlapping rectangles.

For device buffers, `ctx.upload_buffer(&dst, byte_offset, values, before, after)` records transitions and a typed copy. Use `copy_buffer` on the borrowed command list when managing the source yourself. Preflight failure consumes no bytes for that call. If a later call fails, abandon the recording and retry the whole group. Choose a larger slot or standalone transfer before recording a group that cannot fit. Rhift never submits an extra batch on your behalf.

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

## 2. Windowed presentation

[First window](../../samples/first_window/README.md) uses `gpu.open_window` and `window.next_frame()`. The display owns a presentation ring and borrows the device exclusively. For manual scheduling on that display use `poll_event`, `resize` and `begin_frame`. For separate device and ring ownership use `WindowSurface<B>.open` for a new window or `attach` to take ownership of an existing one. Both keep the native handle valid through swapchain teardown. For a renderer with its own window lifetime, create the swapchain from a live platform handle with the swapchain capability. The unsafe creation call requires the window to outlive the swapchain. [The shadow sample](../../samples/lit_shadow_3d/src/main.agni) shows native setup and explicit resize. [The window tests](../../tests/window_frame.agni) show a headless setup, cancellation and failure cases.

For a single graphics queue, `begin_window` starts a slot and spends the remaining timeout acquiring the image. Both ready and suboptimal states give you a drawable. Only the application decides when to recreate the swapchain. This branch intentionally cancels a frame before any work is submitted.

```agni
match try ring.begin_window(&dev.core, &mut dev.graphics, &mut sc, timeout_ns) {
    .drawable { frame, suboptimal } => {
        discard suboptimal;
        try (move frame).cancel();
    },
    .occluded => {},
    .out_of_date => {},
}
```

A presentation-only ring uses one graphics command pool per slot and allocates no mapped upload storage. Choose one recording path per drawable.

```agni
var ring = try FrameRing<B>.presentation(&dev.core, 2);
```

Inside the drawable arm, a full clear discards the old contents, begins a color pass and sets the full viewport and scissor. Leaving the scope ends the pass. Presentation records the final transition.

```agni
var f = move frame;
{
    var pass = try f.clear([0.0, 0.0, 1.0, 1.0]);
    pass.set_pipeline(&pipeline);
    pass.push(&data);
    pass.draw_vertices(3);
}
let receipt = try (move f).present();
```

For manual transitions, `f.commands()` returns the list and image on either ring. `f.recording()` additionally borrows upload storage and requires a ring built with `new`. Never reset or replace referenced upload storage before completion. The presentation ring rejects upload-dependent calls. Once manual recording has started, `clear` returns an invalid-state error. A clear also excludes a second pass or manual recording on that frame.

For a manual draw with uploads, move the frame into a mutable local and borrow the three recording values together. Here the acquired image starts in the present state. The application supplies the pipeline and any bindings required by it.

```agni
var f = move frame;
{
    let (cmd, _, image) = try f.recording();
    let extent = image.extent();
    cmd.frame_image_barrier(image, .present, .render_target);
    {
        let color = ColorAttachment { view: image.view_key(), .. };
        let desc = RenderPassDesc.color_only(extent, color);
        var pass = cmd.render(&desc);
        pass.set_full_extent(extent);
        pass.set_pipeline(&pipeline);
        pass.draw(DrawArgs { vertex_count: 3, .. });
    }
    cmd.frame_image_barrier(image, .render_target, .present);
}
let receipt = try (move f).present();
```

Use `present_dirty(rects)` for dirty rectangles. A failed early return releases the acquired image through the held queue. Explicit cancellation lets you handle any skip error. Failed handoff or failed skip can require device close. Only a real receipt advances the slot. Let the event loop decide when to retry on occlusion, out-of-date, timeout or surface loss. Finish the frame borrow before resizing or closing.

Manual acquisition stays available through `swap.acquire`. Handle `.ready`, `.suboptimal`, `.occluded` and `.out_of_date` separately. For a separately acquired image use `(move ctx).submit_present(&mut dev.graphics, move image)` or the dirty variant. Release an unused image with `Queue.skip`. The async tutorial keeps its reactor and direct presentation because it has no command list to submit.

---

## 3. Async Waits in Agni (`OsReactor`, `FenceWait<B>`, `PresentWait<B>`)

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

// This example uses the D3d12 backend for both the device and the swapchain.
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
