# Choosing the level of control

Start with the task in the middle column. Existing entry points stay available. The new methods operate on the same resources and queues. None of the descriptor factories creates a device object. Use the existing `rhift` imports for ordinary resources, the optional program package for the bundled shader adapters and the full HAL for backend work.

## Recording and data

| Existing operation | Common call | What remains explicit |
|---|---|---|
| Pack bytes for `DeviceCore.write_buffer` | `core.write_value(&mut buffer, byte_offset, &value)` or `core.write_slice(&mut buffer, byte_offset, values)` | Upload memory, bounds, alignment and synchronization |
| `UploadRing.write_bytes` | `upload.write_value(&value, align)` or `upload.write_slice(values, align)` | Alignment and subsequent copies using the returned range |
| `UploadRing.alloc` and `WriteSlice` | Keep for parallel filling | Split disjoint ranges and join all writers before submit |
| `set_push_constants(offset, bytes)` | `pass.push(&block)` on direct and graph render and compute passes | Bind the pipeline first. Partial writes use bytes. |
| Draw three vertices with default offsets | `pass.draw_vertices(3)` | Use `draw(DrawArgs)` for instancing and offsets on direct or graph passes |
| Assign the color format after building a descriptor | `rhift_programs::triangle_for(format)` or `lit_shadow_for(format, bindings, attrs)` | Raster, depth, pipeline creation and cache |
| Manual pipeline stage assembly | `rhift_programs::triangle()`, `compute_fill()`, `lit_shadow(bindings, attrs)` or `lit_shadow_depth(format, bindings, attrs)` | Color and depth policy, buffers, attributes, raster state, layout keys and cache |
| Handwritten compute layout entries | `rhift_programs::compute_fill_layout()` | Populate resources, ranges and dynamic offsets yourself |
| `GraphComputePass.set_compute_pipeline` | `set_pipeline` | Graph resource declarations and dependencies |
| `set_compute_bind_group` | `set_bind_group` | Set index and device |
| `set_compute_bind_group_dynamic` | `set_bind_group_with_offsets` | Offset order and count |
| `set_compute_push_constants` | `set_push_constants` or `push` | Byte offset or complete typed range |

Typed writes require a supported `Plain` representation. Do not reinterpret pointers, booleans or uninitialized gaps as payload. The generated program types establish layout. A generic pass verifies the byte range and alignment, so a different type of the same size could still represent the wrong shader data. Keep the generated type associated with its program. See the [original triangle](../../tests/fixtures/tutorials/01_hello_triangle.agni.in), [typed triangle](../../samples/tutorials/tests/01_hello_triangle.agni), [original compute](../../tests/fixtures/tutorials/02_compute_buffer.agni.in) and [typed compute](../../samples/tutorials/tests/02_compute_buffer.agni). Run the original and current cases with `python -I tests/tutorial_parity.py` from the package directory.

## Resources, uploads and lifetimes

| Existing operation | Common call | What remains explicit |
|---|---|---|
| Literal `BufferDesc` | `vertex(n)`, `index(n)`, `uniform(n)`, `storage(n)`, `upload(n)` or `readback(n)` on `BufferDesc` | Byte size and additional usages. Only the last two select host-visible memory and a copy direction. |
| Basic `TextureDesc` and extended creation | `TextureExDesc.d2(w, h, format, usage)`, `cube(edge, format, usage)` or `render_target(w, h, format)` | A color target starts with color-attachment usage only. Add sampling or transfer yourself. |
| Default `TextureViewDesc` | `core.create_view(&texture)` | Use the extended view API for selected aspects, layers, reinterpretation and mip ranges |
| Basic sampler conversion | `SamplerExDesc.linear()` or `nearest()` | All three filters are selected together. Edit comparison, borders, anisotropy or LOD as needed. |
| Dedicated texture plus default view | `ColorTarget.create<B>(&core, desc)` | Transitions, actual clear, format and retirement. Use separate owners for placed or externally managed resources. |
| Replace a target and its view | `target.resize<B>(&core, &queue, w, h, receipt)` | Caller proves final use. A failed replacement leaves the old pair usable. |
| Literal render pass and attachments | `RenderPassDesc.color_only(extent, color)`, `color_depth(extent, color, depth)` or existing `depth_only` | Clear, load, store, resolve and read-only behavior. Preserve the extended route for multiple attachments. |
| Full viewport then scissor | `pass.set_full_extent(extent)` | Records exactly these two commands, in order |
| Mapped upload and buffer copy | `ctx.upload_buffer(&dst, offset, values, before, after)` | `ctx.copy_buffer(&dst, offset, values)` leaves transitions to the caller |
| Full sampled image | `ctx.upload_texture(&tex, pixels, before, after)` | Supply exactly the required bytes. Use one mip, one layer, single-sample color or supported block compression. |
| Strided image copy | `ctx.upload_texture_region(&tex, region, pixels, before, after)` | `ctx.copy_texture_region(&tex, region, pixels)` leaves all barriers to the caller |
| Dedicated staging or `TransferBatch` | Check `ring.upload_capacity()` for a fresh slot | Caller chooses fallback. No automatic grow, wait, batch, queue switch or submission. |
| `core.retire_*` | `let retire = core.retire_after(receipt)` and `try retire.buffer(move buf)` | Each call consumes one owner immediately. End the shared borrow before closing the device. |

The receipt helper provides `buffer`, `texture`, `texture_view`, `sampler`, `heap`, `bind_group`, `bind_group_layout`, `graphics_pipeline`, `compute_pipeline`, `mesh_pipeline`, `accel_struct`, `query_pool` and `pipeline_cache`. It forwards to existing operations. It does not batch, poll or join queues. A generic consuming interface method failed the Agni compile probe with E0901. Explicit typed methods preserve move checking. See [retirement tests](../../tests/retire_after.agni).

The [Veyl integration](../../../veyl/src/render/rhift_renderer.agni) takes the complete image prefix for existing callers. Small images and glyph pages use the ring. Large ones use explicitly allocated staging. Both paths publish after submission. Consecutive nonempty region writes keep their write-after-write barriers. The optional co-recorded path is deferred. Callers already rely on immediate availability, and externally supplied lists have a different submission owner. A queued path would need separate pending and committed entries with retry on cancellation. The [replay fixture](../../tests/fixtures/veyl_upload.agni.in) exercises both storage choices.

## Presentation and diagnostics

| Existing operation | Common call | Behavior |
|---|---|---|
| `Queue.submit_and_present` and `submit_and_present_dirty` | `submit_present` and `submit_present_dirty` | Existing spellings still forward |
| Submit a frame with an empty dirty slice | `(move ctx).submit_present(&mut queue, move image)` | Use `submit_present_dirty` when supplying rectangles |
| Separate dedicated texture and default view | `TextureWithView.create(&core, desc)` and `(move pair).retire(&core, receipt)` | Transition explicitly. Retire dependent groups first. Use separate owners for custom views and placed resources. |
| Pick an adapter and request presentation | `inst.open_default(DeviceDesc.presenting())` | Explicit selection via `open`. No automatic fallback after device creation fails. |
| Separate instance and presenting device | `DefaultGpu.open(config)` or `Gpu<B>.open_with(config, desc)` | Dedicated renderer. Keep explicit instance selection for a specific adapter. |
| Window, swapchain and presentation ring | `gpu.open_window(config)` | Two slots by default. Override the swapchain, slots and finite duration with `open_window_with`. |
| Event and acquisition loop | `while let next = try window.next_frame()` | Use `begin_frame()` to choose retry, resize and occlusion policy yourself. |
| Separate shader data and program dependencies | [Application module](../../tools/shaders/README.md) | The same module supplies `Push` and `pipeline(format)`. |
| Dedicated presentation resources | `try (move window).finish(move pipeline)` then `try (move gpu).shutdown()` | Use `close()` for separately managed pipelines. See [ownership and failure behavior](../window-api-review.md). |
| Own native handles and swapchain separately | [`WindowSurface<B>.open` or `attach`](../../window/src/lib.agni) | Events, resize, device and graphics queue stay under caller control |
| Allocate upload memory for push-only draws | `FrameRing<B>.presentation(&core, slots)` | 1–4 slots, command pools, acquisition and pacing. Use `new` for uploads. |
| Full discard, color pass, viewport, scissor and present transition | `frame.clear(color)` then `(move frame).present()` | Use `commands()` or upload-backed `recording()` for explicit transitions, loads, depth and additional passes |
| Separate slot start, image acquisition, skip and present | `ring.begin_window(&core, &mut queue, &mut sc, timeout_ns)` | Slot first. The acquire uses the remaining budget. No implicit resize or retry. |
| Separate list, upload and image borrows | `try frame.recording()` | Release the loans before consuming the frame with `present()`, `present_dirty(rects)` or `cancel()` |
| `BACKEND_*` and raw error byte | `NativeBackend`, `native.backend_kind()` and `NativeBackend.vulkan.failure(code, site)` | Preserve unknown vendor codes in `NativeError.backend` |
| `HAZARD_*` and raw validation readers | `validated_last_hazard<B>(&dev.core)` and `validated_hazard_count<B>(&dev.core)` | Check `Hazard?` for known codes. Raw constants derive their values from the enums. |

[Window examples](../../tests/window_frame.agni) cover successful acquisition, explicit cancel and early error cleanup. For a reactor that presents an image without recording commands, keep the [direct async route](../../samples/tutorials/tests/04_async_frame_loop.agni). Adding an empty submitted list would change that workload.

## Rollback order

1. Restore the sample or Veyl consumer and its manifest and lock together. The [explicit fixtures](../../tests/fixtures/tutorials/) preserve working raw calls.
2. Switch consumers back to separate view, staging, queue and retirement operations before removing helpers. Preserve all receipt and transition obligations.
3. Revert the generator, generated modules, companion package and shader lock together after consumers no longer import them. Run lock verification and regeneration checks.
4. Revert convenience methods only after checking downstream use. Retain public raw tags, C layouts and existing method spellings. Re-run the [verification matrix](../api-verification.md) after each affected change.
