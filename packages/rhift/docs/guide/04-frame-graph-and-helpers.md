# 04. FrameGraph & Opt-In Helpers

Rhift keeps its core low-level, and provides zero-cost opt-in utilities layered cleanly on top of `DeviceCore<B>`, `CommandList<B>`, and `Backend`.

Follow along with:
- [`samples/tutorials/tests/03_frame_graph_and_uploads.agni`](../../samples/tutorials/tests/03_frame_graph_and_uploads.agni)
- [`samples/vortex_demo/src/main.agni`](../../samples/vortex_demo/src/main.agni)
- [`tests/p3_nextgen_helpers.agni`](../../tests/p3_nextgen_helpers.agni)

---

## 1. Declarative Passes with `FrameGraph` (`src/graph.agni`)

[`FrameGraph`](../../src/graph.agni) compiles pass dependencies inside a frame-local bump `Arena`, culls unused passes, aliases transient GPU heaps via `OffsetAllocator`, inserts optimal pipeline/resource barriers (including UAV-to-UAV write hazards), and records all live passes into your `CommandList<B>`.

### Step-by-Step Usage (`03_frame_graph_and_uploads.agni`)

1. **Create an `Arena` and begin the graph**:
   ```agni
   var arena = Arena.new(AllocRef.heap());
   var fg = FrameGraph<B>.begin(&arena);
   ```
2. **Declare resources**:
   - **Transient textures/buffers** (allocated & aliased automatically during `execute`):
     ```agni
     let rt_id = try_or_record(fg.transient_texture(TextureDesc {
         width: 64, height: 64, format: Format.rgba8_unorm, usage: rt_usage, ..
     }));
     ```
   - **Imported textures/buffers** (existing linear resources, specifying `(initial_state, final_state)`):
     ```agni
     let rb_id = fg.import_buffer(&readback, ResourceState.common, ResourceState.common);
     let tex_id = fg.import_texture(&tex, &view, ResourceState.undefined, ResourceState.present);
     ```
3. **Add typed passes with arena-allocated closures**:
   `FrameGraph<B>` uses three typed pass lists (parameterized by `<B: Backend>` for static dispatch):
   - `fg.add_render_pass(name, w, h, tex_uses, buf_uses, &*cb)` -> `GraphRenderPass<B>`
   - `fg.add_compute_pass(name, side_effect, tex_uses, buf_uses, &*cb)` -> `GraphComputePass<B>`
   - `fg.add_async_compute_pass(name, side_effect, tex_uses, buf_uses, &*cb)` -> `GraphComputePass<B>` (dispatched on dedicated compute queue via `execute_multi_queue`!)
   - `fg.add_command_pass(name, side_effect, tex_uses, buf_uses, &*cb)` -> `GraphCommandPass<B>` (copies)

   Inside a `GraphCommandPass<B>`, access transient resources by ID through `resolved: &Resolved`:
   ```agni
   let p_copy = arena.create(fn(p: &mut GraphCommandPass<B>, r: &Resolved) {
       p.copy_graph_texture_to_buffer(rt_id, r, &readback, 64, 64, 256, 0);
   });
   discard fg.add_command_pass("copy", true, (&c_tex)[0..1], (&c_buf)[0..1], &*p_copy);
   ```
   Set `side_effect = true` on final output/present/readback passes so dead-pass culling keeps them alive (together with everything they depend on).

4. **Compile, execute, and retire `GraphExecution`**:
   ```agni
   match fg.execute(&dev.core, &mut cl) {
       ok(exec) => {
           let sub = try dev.graphics.submit(&dev.core, move cl);
           // Retire any transient heaps/textures allocated by the graph against `sub`:
           try (move exec).retire(&dev.core, sub);
       },
       err(_) => { (move cl).abandon(); },
   }
   ```

You can also inspect graphs via `fg.last_aliasing_report()`, `fg.export_dot()`, or `fg.export_json()`.

---

## 2. Coalesced Uploads (`TransferBatch`, `src/transfer.agni`)

[`TransferBatch`](../../src/transfer.agni) accumulates multiple buffer and texture (whole or sub-rect) uploads into **one** upload staging buffer, automatically pads D3D12/Vulkan 256-byte row pitches and 512-byte offsets, emits barriers, and flushes everything in a single command submission:

```agni
var tb = TransferBatch.new();
try tb.stage_buffer(&gpu_buf, 0, data_slice, ResourceState.common, ResourceState.vertex_buffer);
try tb.stage_texture(&tex, w, h, Format.rgba8_unorm, rgba_slice, ResourceState.shader_read);
let opt_sub = try tb.flush(&dev.core, &mut dev.graphics, &mut pool);
```

---

## 3. Pooled Multi-Slab Sub-Allocator (`GpuAllocator`, `src/gpu_alloc.agni`)

Creating hundreds of individual D3D12 committed resources or `VkDeviceMemory` allocations hits driver limits cleanly solved by [`GpuAllocator`](../../src/gpu_alloc.agni):

```agni
var alloc = GpuAllocator.new(GpuAllocatorConfig {
    default_slab_bytes: 16 * 1024 * 1024,
    max_allocs_per_slab: 1024,
    max_slabs: 32,
});
var sb = try alloc.allocate_buffer(&dev.core, BufferDesc {
    size: 4096,
    usage: BufferUsage.storage,
    memory: MemoryUsage.device,
});
// Use `sb.buffer`, then free back to the slab once GPU finishes `sub`:
try alloc.free_buffer(&dev.core, move sb, sub);
alloc.reclaim(&dev.core);
```

When shutting down, retire all remaining slabs with `(move alloc).retire_all(&dev.core, last_sub)`.

---

## 4. Pipeline Caching (`PipelineCache`, `src/cache.agni`)

Save driver PSO cache blobs across runs with automatic SHA-256 integrity headers tied to the active GPU adapter (`dev.core.pipeline_cache_fingerprint()`):

```agni
let loaded = try dev.core.create_pipeline_cache_from_file(cache_file_path); // Safe fallback on corrupt/stale files
let status = loaded.status();
let cache = loaded.into_cache();
let pdesc = GraphicsPipelineDesc {
    cache: cache.key(), // Optional ResourceKey? = null when omitted
    ..
};
let pso = try dev.core.create_graphics_pipeline(&pdesc);
// On exit, save updated blob and retire the cache handle:
try dev.core.save_pipeline_cache_to_file(&cache, cache_file_path);
try dev.core.retire_pipeline_cache(move cache, last_sub);
```

---

## 5. Zero-Cost HAL Decorators (`Validated`, `Faulty`, `Profiled`, `Traced`, `Budgeted`)

Because Rhift parameterizes `Instance<B>` and `Device<B>` over `B: Backend`, you can wrap any backend cleanly with zero runtime cost when removed:

| Wrapper | Purpose | Module |
|---|---|---|
| `Validated<B>` | Tracks resource states, uninitialized reads, write-without-barrier hazards, and unclosed passes before driver submission | [`src/hal/validated.agni`](../../src/hal/validated.agni) |
| `Faulty<B>` | Injects deterministic OOM (`faulty_arm_oom_at`) and device lost (`faulty_arm_device_lost_at_serial`) + leak counter checks | [`src/hal/faulty.agni`](../../src/hal/faulty.agni) |
| `Profiled<B>` | Atomic counters (`profiled_stats()`): calls, submits, draws, dispatches, barriers, creations | [`src/hal/decorators.agni`](../../src/hal/decorators.agni) |
| `Traced<B>` | Bounded call trace ring (`traced_snapshot()`) | [`src/hal/decorators.agni`](../../src/hal/decorators.agni) |
| `Budgeted<B>` | Simulates/enforces custom device memory budgets (`budgeted_set_limit(bytes)`) returning `out_of_memory` above cap | [`src/hal/decorators.agni`](../../src/hal/decorators.agni) |

You can compose wrappers directly: e.g., `Instance<Validated<Vulkan>>` or `Instance<Faulty<Null>>`.
