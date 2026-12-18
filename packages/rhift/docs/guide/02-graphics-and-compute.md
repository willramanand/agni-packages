# 02. Graphics Pipelines & Compute Workloads

This guide explains how to record rendering and compute passes, configure descriptors and bind groups, and define vertex formats safely at compile time.

Follow along with the runnable code:
- Graphics: [`samples/tutorials/tests/01_hello_triangle.agni`](../../samples/tutorials/tests/01_hello_triangle.agni)
- Compute: [`samples/tutorials/tests/02_compute_buffer.agni`](../../samples/tutorials/tests/02_compute_buffer.agni)
- 3D Vertex Layouts: [`samples/vortex_demo/src/main.agni`](../../samples/vortex_demo/src/main.agni)

---

## 1. Graphics Rendering Basics (`01_hello_triangle.agni`)

### Create a target and select a program

The example uses a dedicated texture and default view. The application chooses readback usage, the optimized clear color and winding policy. Keep the texture and view separate for placed memory or a custom view range.

```agni
let width: u32 = 64;
let height: u32 = 64;
let row_pitch: u32 = 256;

// Step 3: Create the offscreen color Texture, its TextureView, and a CPU-readable Buffer.
let blue: f32[4] = [0.0, 0.0, 1.0, 1.0];
var desc = TextureExDesc.render_target(width, height, Format.rgba8_unorm);
desc.usage.insert(.copy_src);
desc.clear_color = blue;
let target = try ColorTarget.create<B>(&dev.core, desc);
let readback = try dev.core.create_buffer(BufferDesc.readback((row_pitch as u64) * (height as u64)));

// Step 4: Create a GraphicsPipeline. Empty vertex bindings/attributes since vertices arrive via push constants.
var pdesc = rhift_programs::triangle_for(Format.rgba8_unorm);
pdesc.cull = CullMode.none;
let pso = try dev.core.create_graphics_pipeline(&pdesc);
```

The generated descriptor supplies both binaries, entry points and the active push range. Create the pipeline once. Validate `gen_triangle::verify_layout()` at setup as in the [complete example](../../samples/tutorials/tests/01_hello_triangle.agni). The readback pitch above applies to 64 RGBA8 pixels. Round wider rows up to a multiple of 256 bytes.

### Record a draw

Use `draw_vertices(count)` for one instance starting at zero. Direct and graph passes both keep `draw(DrawArgs { .. })` for offsets and instancing.

```agni
let push_data = gen_triangle::Push {
    color: [1.0, 0.0, 0.0, 1.0],
    v0: [-0.75, 0.75],
    v1: [0.75, 0.75],
    v2: [0.0, -0.75],
};

// Step 5: Record GPU work. Note the scoped `{ var rp = cl.render(...); }` block:
// the render pass closes automatically via RAII when `rp` goes out of scope.
var pool = try dev.core.create_command_pool(QueueKind.graphics);
var cl = try pool.begin(&dev.core);
cl.texture_barrier(target.texture(), ResourceState.undefined, ResourceState.render_target);
{
    let rp_desc = RenderPassDesc.color_only(target.extent(), target.attachment(blue));
    var rp = cl.render(&rp_desc);
    rp.set_pipeline(&pso);
    rp.set_full_extent(target.extent());
    rp.push(&push_data);
    rp.draw_vertices(3);
}
cl.texture_barrier(target.texture(), ResourceState.render_target, ResourceState.copy_src);
cl.copy_texture_to_buffer(target.texture(), &readback, width, height, row_pitch, 0);
```

The pass sets a viewport and scissor only when you ask for them. `push` checks the complete byte range against the pipeline bound in this pass. A matching byte count cannot identify a shader type. Use the reflected block for this program. For partial updates keep `set_push_constants(offset, bytes)`. A command fault surfaces through submission.

The [tutorial](../../samples/tutorials/tests/01_hello_triangle.agni) submits once, waits for readback and checks the red center and blue corner. The target retires its view and parent together. Its receipt must cover both.

---

## 2. Vertex Buffers & `const fn` Compile-Time Layouts

For real 3D geometry, define your Agni vertex struct and compute stride and attribute offsets at compile time using `const fn`, `memory::size_of`, and `memory::offset_of` (verified with `static_assert`):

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

## 3. Compute pipelines and bindings

Request compute support at device creation and use the resulting capability. [The compute example](../../samples/tutorials/tests/02_compute_buffer.agni) uploads 256 unsigned integers, creates storage with explicit copy directions and initializes the full 256-byte uniform. `write_slice` and `write_value` take **byte offsets**. The caller owns synchronization for mapped writes.

```agni
var upload = try dev.core.create_buffer(BufferDesc.upload(BYTE_LEN));
var input: u32[256] = [0; 256];
for (var i: u32 = 0; i < ELEM_COUNT; i += 1) {
    input[i as usize] = i * 5 + 1;
}
try dev.core.write_slice(&mut upload, 0, (&input)[0..input.len()]);

var storage_desc = BufferDesc.storage(BYTE_LEN);
storage_desc.usage.insert(.copy_src);
storage_desc.usage.insert(.copy_dst);
let storage = try dev.core.create_buffer(storage_desc);

var uniform = BufferDesc.uniform(256);
uniform.memory = MemoryUsage.upload;
var params_ubo = try dev.core.create_buffer(uniform);
// Initialize the whole 256-byte uniform binding, including its unused tail.
var params = memory::zeroed<gen_compute_fill::FillParams[16]>();
params[0].mul_val = 3;
try dev.core.write_value(&mut params_ubo, 0, &params);

let readback = try dev.core.create_buffer(BufferDesc.readback(BYTE_LEN));
```

Validate `gen_compute_fill::verify_layout()` once. The generated layout supplies binding kinds and visibility. The application still supplies resource keys, offsets, lengths and the bind group used by the pipeline.

```agni
let lentries = rhift_programs::compute_fill_layout();
let ldesc = BindGroupLayoutDesc {
    entries: (&lentries)[0..2],
};
let bgl = try dev.core.create_bind_group_layout(&ldesc);

let gentries: BindGroupEntry[2] = [
    BindGroupEntry {
        binding: gen_compute_fill::BINDING_PARAMS_SLOT,
        resource: BindResource.buffer { key: params_ubo.key(), offset: 0, size: 256 },
    },
    BindGroupEntry {
        binding: gen_compute_fill::BINDING_DATA_BUF_SLOT,
        resource: BindResource.buffer { key: storage.key(), offset: 0, size: BYTE_LEN },
    },
];
let gdesc = BindGroupDesc {
    layout: bgl.key(),
    entries: (&gentries)[0..2],
};
let bg = try dev.core.create_bind_group(&gdesc);

// Step 4: Create the ComputePipeline gated by `ComputeCap`.
var cp_desc = rhift_programs::compute_fill();
cp_desc.bind_groups = PipelineBindGroups.one(bgl.key());
let pso = try dev.core.create_compute_pipeline(cap, &cp_desc);

let push = gen_compute_fill::FillPush { count: ELEM_COUNT, add_val: 7 };
```

Record the dispatch between the explicit copy and readback transitions.

```agni
var pool = try dev.core.create_command_pool(QueueKind.graphics);
var cl = try pool.begin(&dev.core);
cl.buffer_barrier(&storage, ResourceState.common, ResourceState.copy_dst);
cl.copy_buffer(&upload, 0, &storage, 0, BYTE_LEN);
cl.buffer_barrier(&storage, ResourceState.copy_dst, ResourceState.unordered_access);
{
    var cpass = cl.compute(cap);
    cpass.set_pipeline(&pso);
    cpass.set_bind_group(0, &bg);
    cpass.push(&push);
    cpass.dispatch(ELEM_COUNT / gen_compute_fill::WORKGROUP_SIZE_X, 1, 1);
}
cl.buffer_barrier(&storage, ResourceState.unordered_access, ResourceState.copy_src);
cl.copy_buffer(&storage, 0, &readback, 0, BYTE_LEN);
cl.buffer_barrier(&readback, ResourceState.copy_dst, ResourceState.common);
```

The result for element `i` is `(i * 5 + 1) * 3 + 7`. The dispatch covers exactly 256 elements. Adjust workgroup rounding and bounds checks together for other inputs. For dynamic uniform or storage bindings use `set_bind_group_with_offsets` with offsets in layout order. See [multi-workload coverage](../../tests/p2_multi_workload.agni) for explicit sampler, attachment and view options.
