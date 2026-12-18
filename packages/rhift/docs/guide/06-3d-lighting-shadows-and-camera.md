# 06. 3D Lighting, Point-Light Shadows & Orbiting Camera

This guide walks through a complete real-time **windowed 3D sample** ([`samples/lit_shadow_3d/src/main.agni`](../../samples/lit_shadow_3d/src/main.agni)) that renders:
- A resting **3D cube** and a spinning **faceted octahedron crystal** over an **8x8 checkerboard floor**
- A **moving point light** (shown as a glowing bulb marker mesh) that casts real-time **shadow-mapped shadows** onto the floor and nearby surfaces
- An **orbiting perspective camera** animating around the scene inside a resizable desktop window

Companion files:
- Application & tests: [`samples/lit_shadow_3d/src/main.agni`](../../samples/lit_shadow_3d/src/main.agni)
- Two-pass shadow shader (`shadow_vs` + `vs_main` + `ps_main`): [`shaders/lit_shadow.slang`](../../shaders/lit_shadow.slang)

---

## 1. Run the Live 3D Windowed Demo

Build and launch `lit_shadow_3d.exe` with no extra flags to open an `800x600` desktop window immediately (uses D3D12 by default on Windows and Vulkan 1.3 on Linux):

```powershell
agni build --offline --locked --manifest-path samples/lit_shadow_3d/agni.toml
.\samples\lit_shadow_3d\.agni\build\dev\lit_shadow_3d.exe
```

Useful CLI flags:
- `--backend vulkan` or `--backend d3d12` or `--backend null` â€” select the GPU backend explicitly
- `--software` / `--warp` â€” force WARP (D3D12) or a software Vulkan adapter
- `--frames N` â€” exit cleanly after rendering `N` frames (`0` runs continuously until the window closes)
- `--hidden` â€” create an invisible window (useful in automated CI swapchain smoke checks)
- `--offscreen` â€” render offscreen frames and run pixel/shadow assertions without opening a window
- `--no-debug` â€” disable D3D12 debug / Vulkan validation layers

You can also run its automated verification suite (Null + D3D12 WARP vs Vulkan pixel parity + shadow contrast assertions + hidden-window swapchain smoke test):

```powershell
agni test --offline --locked --manifest-path samples/lit_shadow_3d/agni.toml
```

---

## 2. Vertex Format & Compile-Time Layout Checks (`L-7 const fn`)

Each vertex stores position, outward surface normal, and RGBA albedo (`40` bytes total). Notice how `lit_shadow_3d` derives byte stride and attribute offsets at compile time using `const fn`, `memory::size_of`, `memory::offset_of`, and `static_assert`:

```agni
struct LitVertex {
    pos: f32[3];
    normal: f32[3];
    color: f32[4];
}

const fn lit_vertex_stride(): u32 { return memory::size_of<LitVertex>() as u32; }
const fn lit_vertex_pos_offset(): u32 { return memory::offset_of<LitVertex>(.pos) as u32; }
const fn lit_vertex_normal_offset(): u32 { return memory::offset_of<LitVertex>(.normal) as u32; }
const fn lit_vertex_color_offset(): u32 { return memory::offset_of<LitVertex>(.color) as u32; }

const LIT_VERTEX_STRIDE: u32 = lit_vertex_stride();
const LIT_POS_OFFSET: u32 = lit_vertex_pos_offset();
const LIT_NORMAL_OFFSET: u32 = lit_vertex_normal_offset();
const LIT_COLOR_OFFSET: u32 = lit_vertex_color_offset();

static_assert(LIT_VERTEX_STRIDE == 40, "LitVertex stride must equal 40 bytes");
```

All four procedural meshes (the checkerboard floor, cube, faceted crystal, and glowing bulb marker) are packed sequentially into one shared vertex buffer and one `u16` index buffer, drawn by `MeshRange { first_index, index_count }` sub-ranges.

---

## 3. Orbiting Camera & Moving Point-Light Transforms

Every frame, `build_frame_scene(t, aspect)` computes:
1. **Camera matrices** (`std::math::linalg`):
   - `cam_pos` orbits on a radius-`5.6` circle around `(0, -0.20, 0)` with gentle vertical bobbing
   - `Mat4.look_at_rh` + `Mat4.perspective_rh` produce `view_proj` (column-major, `[0..1]` depth range on both D3D12 and Vulkan)
2. **Light matrices & shadow frustum**:
   - `light_pos` orbits at radius `2.15` (so the glowing bulb orbits through the camera view and sweeps shadows across the floor and cube)
   - `light_vp = Mat4.perspective_rh(1.85, 1.0, 0.35, 16.0) * Mat4.look_at_rh(light_pos, (0, -0.50, 0), up)` transforms world points into light clip space
3. **Per-object `model` matrix push constants (`64` bytes)**:
   - `model_push` fills the generated `LitPush` columns explicitly. Each draw lends the initialized block to `rp.push(push)`.
4. **Shared `SceneUbo` (`176` bytes padded to `256` bytes)**:
   - `SceneUbo` occupies 176 bytes. The host wrapper initializes 80 tail bytes and verifies a total size of 256 bytes. `dev.core.write_value(&mut gpu.ubo, 0, &scene.uniform)` writes the whole value before recording.

---

## 4. Two-Pass Shadow Mapping Architecture

Each frame executes two graphics passes inside one `CommandList<B>`:

### Pass 1: Depth-Only Shadow Map (`1024x1024`, `Format.d32_float`)

1. Barrier `shadow_tex` into `ResourceState.depth_write` (`undefined -> depth_write` on frame 0; `shader_read -> depth_write` on subsequent frames).
2. Begin a depth-only `cl.render(&RenderPassDesc.depth_only(shadow_view.key(), 1024, 1024))` pass using `shadow_pipe`:
   - `rhift_programs::lit_shadow_depth` selects `shadow_vs`, supplies no pixel shader and enables depth testing and writes. The sample supplies its own vertex bindings, attribute offsets, counterclockwise winding and depth bias.
   - Bind group layout `shadow_bgl` binds **only** `SceneUbo` at binding `0` (so `shadow_view` is never simultaneously bound as both DSV and SRV!)
   - `RasterState` applies small `depth_bias = 2` and `depth_bias_slope_scale = 2.0`
3. Draw only the shadow-casting meshes (cube and crystal), excluding the floor and light bulb marker.
4. Transition `shadow_tex` with `cl.texture_barrier(&shadow_tex, ResourceState.depth_write, ResourceState.shader_read)`.

### Main camera pass with 3×3 hardware PCF

`rhift_programs::lit_shadow` supplies the two shader stages. The caller owns the vertex layout, front face, color and depth formats, bind groups and sampler. `SceneGpu` owns both pipelines and their dependencies. On shutdown it attempts every cleanup in dependency order and preserves the first error. A failed queue handoff without a reliable receipt requires device teardown.

1. Ensure the managed main depth buffer (`depth: DepthTarget`, `Format.d32_float`) is ready with `depth.ensure_ready(cl)` (transitions `undefined -> depth_write` on frame 0 or right after a resize).
2. Transition the render target into `ResourceState.render_target` (`cl.frame_image_barrier` for swapchain images, `cl.texture_barrier` for offscreen targets).
3. Begin `cl.render(&RenderPassDesc { color: ..., depth: depth.attachment(), width, height })` using `lit_pipe` (whose `color_format` matches `sc.format()` in windowed mode) and bind `lit_bg` (UBO at `0`, `shadow_view` at `1`, comparison `Sampler` at `2`).
4. In [`shaders/lit_shadow.slang`](../../shaders/lit_shadow.slang):
   - Surfaces with `color.a < 0.5` render directly as emissive (used for the orbiting bulb marker).
   - Lit surfaces compute Blinn-Phong diffuse + specular with quadratic distance attenuation and hemisphere ambient.
   - To sample `shadow_map`, offset the world position slightly along the surface normal and project by `light_vp`:
     ```hlsl
     float2 suv = float2(lndc.x * 0.5 + 0.5, 0.5 - lndc.y * 0.5);
     ```
     Because Rhift's Vulkan backend applies a negative-height viewport to match D3D12 (`+Y` up in NDC, `V = 0` at top of texture, `[0..1]` depth), this exact UV formula produces identical shadows on D3D12 and Vulkan without `#ifdef` branches.
   - A 3x3 `shadow_map.SampleCmpLevelZero(shadow_samp, suv + off, sz)` loop averages comparison samples from `SamplerExDesc { compare_enable: true, compare_op: CompareOp.less_equal, address_u/v/w: clamp_to_border, border_color: opaque_white, .. }` for soft shadow edges.

---

## 5. Windowed Swapchain Loop & Resizing

`run_windowed<B>` connects `sample_common::Window` (`800x600`, `visible: true` by default) to `Swapchain<B>`:
- Queries `let sc_fmt = sc.format()` after `create_swapchain` so `lit_pipe` matches the negotiated swapchain pixel format (e.g., `rgba8_unorm` or `bgra8_unorm`) with zero validation warnings.
- Polls `win.poll_event()` each frame:
  - `.close_requested` breaks out cleanly.
  - `.resized { width, height }` waits idle, calls `sc.resize(...)`, and calls `try depth.resize(&dev.core, width, height, idle_r)` which allocates the new depth texture/view, resets initialization state, and safely retires the previous depth target.
- Handles `AcquireStatus` variants (`.ready`, `.suboptimal`, `.out_of_date`, `.occluded`), transitions the acquired `FrameImage` from `render_target` to `present`, and calls `dev.graphics.submit_and_present(&dev.core, move cl, move image)`.
- On exit, waits for GPU idle, explicitly retires every `linear` resource (`lit_pipe`, `shadow_pipe`, bind groups, layouts, sampler, textures/views, UBO/IB/VB), collects retired slots (`pending_retire_count() == 0`), asserts `debug_message_count() == 0`, and closes cleanly.
