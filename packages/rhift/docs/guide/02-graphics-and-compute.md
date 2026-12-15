# 02. Graphics Pipelines & Compute Workloads

This guide explains how to record rendering and compute passes, configure descriptors and bind groups, and define vertex formats safely at compile time.

Follow along with the runnable code:
- Graphics: [`samples/tutorials/tests/01_hello_triangle.agni`](../../samples/tutorials/tests/01_hello_triangle.agni)
- Compute: [`samples/tutorials/tests/02_compute_buffer.agni`](../../samples/tutorials/tests/02_compute_buffer.agni)
- 3D Vertex Layouts: [`samples/vortex_demo/src/main.agni`](../../samples/vortex_demo/src/main.agni)

---

## 1. Graphics Rendering Basics (`01_hello_triangle.agni`)

### Render Targets, Views, and Row-Pitch Alignment

When creating an offscreen texture that you plan to copy to a CPU `readback` buffer:

1. Include both `.color_attachment` and `.copy_src` in `TextureUsage`:
   ```agni
   var tex_usage = Flags<TextureUsage>.empty();
   tex_usage.insert(.color_attachment);
   tex_usage.insert(.copy_src);
   ```
2. Create a `TextureView` for rendering:
   ```agni
   let color_view = try dev.core.create_texture_view(&color_tex, TextureViewDesc { .. });
   ```
3. Align your readback buffer's `row_pitch` to **256 bytes** (`D3D12_TEXTURE_DATA_PITCH_ALIGNMENT`):
   For a `64 x 64` `rgba8_unorm` image (`64 * 4 = 256` bytes per row), `row_pitch = 256` is already aligned (`readback.size = 256 * 64`). For wider textures (e.g., `128 px = 512 B`, already 256-aligned; or `100 px = 400 B -> round up to 512`), round `row_bytes` up to a multiple of `256`.

### Creating a `GraphicsPipeline`

Every `GraphicsPipelineDesc` carries both DXIL (`*_dxil`) and SPIR-V (`*_spv`) bytecode slices so the same descriptor compiles on D3D12 and Vulkan:

```agni
let no_vb: VertexBinding[0] = [];
let no_va: VertexAttribute[0] = [];
let pdesc = GraphicsPipelineDesc {
    vs_dxil: rhift_shaders::triangle_vs_dxil(),
    ps_dxil: rhift_shaders::triangle_ps_dxil(),
    vs_spirv: rhift_shaders::triangle_vs_spv(),
    ps_spirv: rhift_shaders::triangle_ps_spv(),
    color_format: Format.rgba8_unorm,
    depth_stencil: DepthStencilState { .. },
    blend: BlendState { .. },
    topology: Topology.triangle_list,
    cull: CullMode.none,
    front_face: FrontFace.cw,
    sample_count: 1,
    push_constant_bytes: gen_triangle::PUSH_CONSTANT_BYTES, // e.g., 40 (max 128)
    vertex_bindings: (&no_vb)[0..0],
    vertex_attributes: (&no_va)[0..0],
    bind_groups: PipelineBindGroups.none(),
    cache: null, // Or pass &pipeline_cache.key()
};
let pso = try dev.core.create_graphics_pipeline(&pdesc);
```

### Barriers and Scoped Render Passes

Textures start in `ResourceState.undefined`. Transition them explicitly before rendering and before copying:

```agni
var pool = try dev.core.create_command_pool(QueueKind.graphics);
var cl = try pool.begin(&dev.core);

cl.texture_barrier(&color_tex, ResourceState.undefined, ResourceState.render_target);
{
    let rp_desc = RenderPassDesc {
        color: ColorAttachment {
            view: color_view.key(),
            load: LoadOp.clear,
            store: StoreOp.store,
            clear_color: [0.0, 0.0, 1.0, 1.0],
            resolve_target: null,
        },
        depth: null,
        width: 64,
        height: 64,
    };
    var rp = cl.render(&rp_desc);
    rp.set_pipeline(&pso);
    rp.set_viewport(Viewport { width: 64.0, height: 64.0, .. });
    rp.set_scissor(Scissor { width: 64, height: 64, .. });
    rp.set_push_constants(0, (&push_bytes)[0..40]);
    rp.draw(DrawArgs { vertex_count: 3, .. });
    // Scope exit drops `rp`, which automatically ends the render pass.
}
cl.texture_barrier(&color_tex, ResourceState.render_target, ResourceState.copy_src);
cl.copy_texture_to_buffer(&color_tex, &readback, 64, 64, 256, 0);

let sub = try dev.graphics.submit(&dev.core, move cl);
```

Because `rp: RenderPass<B>` holds `&mut cl`, Crux prevents calling `cl.copy_*`, `cl.buffer_barrier`, or opening a second `cl.render(...)` while `rp` is alive (`E0202`).

---

## 2. Vertex Buffers & `const fn` Compile-Time Layouts

For real 3D geometry, define your Crux vertex struct and compute stride and attribute offsets at compile time using Crux `L-7 const fn`, `memory::size_of`, and `memory::offset_of` (verified with `static_assert`):

```agni
import std::memory;

struct MeshVertex {
    pos: f32[3];
    color: f32[4];
}

const fn mesh_stride(): u32 { return memory::size_of<MeshVertex>() as u32; }
const fn mesh_pos_offset(): u32 { return memory::offset_of<MeshVertex>(.pos) as u32; }
const fn mesh_color_offset(): u32 { return memory::offset_of<MeshVertex>(.color) as u32; }

const MESH_STRIDE: u32 = mesh_stride();
const MESH_POS_OFFSET: u32 = mesh_pos_offset();
const MESH_COLOR_OFFSET: u32 = mesh_color_offset();

static_assert(MESH_STRIDE == 28, "MeshVertex stride must be 28 bytes");
static_assert(MESH_POS_OFFSET == 0, "pos must be at offset 0");
static_assert(MESH_COLOR_OFFSET == 12, "color must be at offset 12");
```

Then pass those constants into `VertexBinding` and `VertexAttribute` and bind vertex/index buffers inside the render pass with `rp.set_vertex_buffer(0, &vb, 0, MESH_STRIDE)` and `rp.set_index_buffer(&ib, 0, IndexFormat.u16)`. See [`samples/vortex_demo/src/main.agni`](../../samples/vortex_demo/src/main.agni) for a full 3D depth-buffered cube + alpha-blended overlay.

---

## 3. Compute Pipelines & Bind Groups (`02_compute_buffer.agni`)

Compute pipelines require the `.compute` capability token (`dev.features.compute`):

1. **Create a `BindGroupLayout`** matching your shader's bindings (slot numbers come directly from Slang reflection constants in `rhift_shaders::gen_compute_fill`):
   ```agni
   var cs_stage = Flags<ShaderStage>.empty();
   cs_stage.insert(.compute);
   let lentries: BindGroupLayoutEntry[2] = [
       BindGroupLayoutEntry {
           binding: gen_compute_fill::BINDING_PARAMS_SLOT,
           kind: BindingKind.uniform_buffer,
           stages: cs_stage,
       },
       BindGroupLayoutEntry {
           binding: gen_compute_fill::BINDING_DATA_BUF_SLOT,
           kind: BindingKind.storage_buffer,
           stages: cs_stage,
       },
   ];
   let ldesc = BindGroupLayoutDesc { entries: (&lentries)[0..2] };
   let bgl = try dev.core.create_bind_group_layout(&ldesc);
   ```

2. **Create a `BindGroup`** pointing those slots at live buffer `.key()` handles:
   ```agni
   let gentries: BindGroupEntry[2] = [
       BindGroupEntry { binding: 0, resource: BindResource.buffer { key: ubo.key(), offset: 0, size: 256 } },
       BindGroupEntry { binding: 1, resource: BindResource.buffer { key: storage.key(), offset: 0, size: BYTE_LEN } },
   ];
   let gdesc = BindGroupDesc { layout: bgl.key(), entries: (&gentries)[0..2] };
   let bg = try dev.core.create_bind_group(&gdesc);
   ```

3. **Create the `ComputePipeline`** and record `cl.compute(cap)`:
   ```agni
   let cp_desc = ComputePipelineDesc {
       cs_dxil: rhift_shaders::compute_fill_cs_dxil(),
       cs_spirv: rhift_shaders::compute_fill_cs_spv(),
       push_constant_bytes: gen_compute_fill::PUSH_CONSTANT_BYTES,
       bind_groups: PipelineBindGroups.one(bgl.key()),
       cache: null,
   };
   let pso = try dev.core.create_compute_pipeline(cap, &cp_desc);

   cl.buffer_barrier(&storage, ResourceState.common, ResourceState.copy_dst);
   cl.copy_buffer(&upload, 0, &storage, 0, BYTE_LEN);
   cl.buffer_barrier(&storage, ResourceState.copy_dst, ResourceState.unordered_access);
   {
       var cpass = cl.compute(cap);
       cpass.set_pipeline(&pso);
       cpass.set_bind_group(0, &bg);
       cpass.set_push_constants(0, (&push_bytes)[0..8]);
       cpass.dispatch(ELEM_COUNT / gen_compute_fill::WORKGROUP_SIZE_X, 1, 1);
   }
   cl.buffer_barrier(&storage, ResourceState.unordered_access, ResourceState.copy_src);
   cl.copy_buffer(&storage, 0, &readback, 0, BYTE_LEN);
   cl.buffer_barrier(&readback, ResourceState.copy_dst, ResourceState.common);
   ```

> **Note on dynamic offsets & bindless**:
> - For dynamic uniform/storage offsets, set `kind: BindingKind.dynamic_uniform_buffer` / `dynamic_storage_buffer` and pass `set_bind_group_with_offsets(...)`.
> - For Tier-3 features (MRT, depth/stencil compare, dual-source blend, mesh shaders, ray queries, VRS, bindless), see the capability tokens on `dev.features` and examples in [`tests/p2_multi_workload.agni`](../../tests/p2_multi_workload.agni) and [`tests/p4_nextgen_tier3.agni`](../../tests/p4_nextgen_tier3.agni).
