# Rhift roadmap

The [Agni API implementation report](docs/api-verification.md) tracks the current adoption work. Use the [migration table](docs/guide/07-api-migration.md) for new code. The milestones below retain historical names for their original revisions.

Design: `docs/architecture/rhift-design.md` (G0, accepted 2026-11-21; Â§2 Principle 12 Design bar, Â§11 U1-U10, Â§12 Measured Benchmarks).
Archived C3 reference history: git tag `c3-final`.
Friction log: `docs/crux-friction.md`.

## First window

The [first-window lesson](samples/first_window/README.md) covers the next eight API changes. It brings together the optional window package, default device selection, a presentation ring without uploads, a frame-owned clear pass, single-count draws, format-aware generated programs, typed ownership groups and the runnable example. [Migration notes](docs/guide/07-api-migration.md) cover the explicit paths. The generator still uses Python and Slang for maintainer rebuilds. Ordinary application builds use the checked-in outputs.

## G1: Direct D3D12 + Vulkan from Crux (window + triangle, Windows + Linux)

- [x] **G1.0 Repo skeleton**: Crux package `rhift` (`crux.toml`, `src/`, `tests/`, gate scripts `tools/check.ps1` and `tools/check-linux.sh`), `.gitignore` clean, C3 archived at tag `c3-final`.
- [x] **G1.1 Bindings**: `crux bind-c` â†’ `bindings/vulkan` (+ Win32 / xcb surface headers, `vk.xml` overlay), COM mode (`--com` + overlay) â†’ `bindings/d3d12` (bundles DXGI for shared nominal types); lock file + regen script; generated layout tests vs clang (`size_of` / `offset_of`).
- [x] **G1.2 Sample window helpers**: minimal Win32 (`WndProc`) and Linux xcb helpers in `samples/common/` (not Rhift core).
- [x] **G1.3 Shaders**: Slang shaders (`triangle`, `mesh`, `textured_quad`, `compute_fill`, `ro_storage_quad`) â†’ DXIL + SPIR-V via pinned `slangc` / `dxc` / `spirv-val`, hash lock + `@embed` + Crux reflection codegen (`shaders/src/gen_*.agni`, 28/28 locked).
- [x] **G1.4 D3D12 triangle**: device (WARP + real GPU), queue, fence, swapchain (HWND flip), root signature, PSO, draw, present; golden PAM (tolerance 0), D3D12 debug layer clean.
- [x] **G1.5 Vulkan triangle (Win + Linux)**: instance (dylib loader), device, dynamic rendering, sync2, swapchain (Win32 / xcb), golden PAM (tolerance 0), Vulkan validation + sync validation clean.
- [x] **G1.6 G1 review**: friction folded into `docs/crux-friction.md` & `docs/architecture/rhift-design.md`; trust-boundary security review; full Win + Linux gate green.

## G2: Rhift Core in Crux

- [x] **G2.1 Core HAL & Device**: static-dispatch `hal::Backend` (`Null`, `D3D12`, `Vulkan 1.3`), `Instance<B>`, `Device<B>`, `DeviceCore<B>: Share`, `Queue<B>: Transfer`, timelines (`Submission`, `Serial`, `wait`, `wait_idle`, dedicated multi-queue `copy -> compute -> copy` sync via `Queue.wait_for`), capability tokens (`DepthCap`, `ComputeCap`, `IndirectCountCap`, `SwapchainCap`, `TimelineCap`, `DynamicRenderingCap`, `BindlessCap`), zero debug messages (`tests/device_timeline.agni`, `tests/frame_ring_heaps.agni`).
- [x] **G2.2 Swapchain & Frames**: `Swapchain<B>`, linear `FrameImage<B>`, `Acquired<B>`, per-device frame epochs, Win32 HWND + DComp premultiplied (`AlphaMode.premultiplied`) + frame-latency waitable handle, Linux xcb + Wayland surface creation/probing, resize, occlusion handling (`tests/swapchain.agni`).
- [x] **G2.3 Resources, Bind Groups, Compute, Heaps & FrameRing**: `OffsetAllocator` (O(1) coalescing, power-of-two alignment, ABA generation guards), `GpuHeap` placed resources + R-G27 parent pinning via `RetireQueue`, `FrameRing<B>` + `UploadRing` + affine `WriteSlice<T>` (parallel `split_at` fill), `BindGroupLayout`/`BindGroup`, `copy_buffer_to_texture`, linear resources (`Buffer`, `Texture`, `TextureView`, `Sampler`, `GraphicsPipeline`, `ComputePipeline`), `CommandPool`/`CommandList`/`RenderPass`/`ComputePass`/`CommandBatch` (`tests/golden_triangle.agni`, `tests/bind_groups_compute.agni`, `tests/frame_ring_heaps.agni`).
- [x] **G2.4 Labels, Queries, Indirect, MSAA & Pipeline Cache**: debug labels (`push_label`/`pop_label`), timestamp `QueryPool` (`reset`/`write`/`resolve`), indirect draw/indexed/dispatch, 4x MSAA + resolve, SHA-256 verified atomic on-disk `PipelineCache` (`tests/extras_and_cache.agni`).
- [x] **G2.5 Frame Graph, Jobs, `Validated<B>`, `Faulty<B>` & Reject Suite**: `rhift::graph::FrameGraph` (borrowing arena closures, RAW dead-pass culling, transient aliasing, automatic barriers), R8 `std::jobs::scope` parallel recording (`tests/graph_and_jobs.agni`), generic `Validated<B>` hazard-tracking wrapper + `Faulty<B>` OOM-sweep & `device_lost` fault-injection wrapper (`tests/validated_faulty.agni`), and automated compile-fail reject fixtures (`tests/reject/*.agni`, `tools/check-reject.py`).
- [x] **G2.6 Native Handle Export & ADOPT Interop**: `native_*_handle`, `native_queue_family`, `Device.adopt`, and `DeviceCore.adopt_texture` across `Null`, `D3d12` (COM `AddRef`/`Release`), and `Vulkan` (`adopted`/`owns_image` guards, timeline-only waits) (`tests/adopt_interop.agni`).

## G3: C3 Parity, Shader Reflection & Vortex Sample

- [x] **G3.1 Shader pipeline, reflection codegen & HAL trust boundary**: Slang â†’ DXIL sm_6_0 + SPIR-V 1.6 + Crux reflection structs (`shaders/src/gen_*.agni`, `verify_layout()` byte-exact checks), pre-driver DXBC/SPIR-V validation aligned across `d3d12.agni`, `vulkan.agni`, `shaders/src/lib.agni`, and `tools/compile-shaders.py` (`tests/test_compile_shaders.py`).
- [x] **G3.2 C3 behavior & visual parity (`tests/parity_suite.agni`)**: 6 scenarios (clear golden, u16+u32 vertex/index + `d32_float` depth occlusion, CW/CCW culling, 5 blend ops + write mask, scissor + `LoadOp.load` + `vertex_offset`/`first_index` + multi-list `CommandBatch`, sub-range buffer copy + negative validation), tolerance 0, 0 debug messages across Null, D3D12 (WARP + HW), Vulkan 1.3 (Win32 + Linux llvmpipe).
- [x] **G3.3 T1 Vortex-shaped 3D sample (`samples/vortex_demo`) & Benchmarks (`tools/bench.py`)**: 3-pass `FrameGraph`, `std::math::linalg`, `std::jobs::scope`, cross-backend D3D12 WARP vs Vulkan parity + hidden-window swapchain smoke; CPU recording overhead â‰¤ 5% vs raw HAL twin on all backends; S3 monomorphization verified (1.61Ã— compile / 1.50Ã— size for 3 backends on Windows, 0.96Ã— / 1.31Ã— for 2 backends on Linux; see `docs/architecture/rhift-design.md` Â§12).

## G4: C11 ABI, C++20/23 RAII Wrapper, Consumer Smoke & Hardening

- [x] **G4.1 C11 Shared Library ABI (`capi/`)**: RF2 `[lib] kind = "shared"` exporting `rhift.dll`/`librhift.so` + generated `capi/include/rhift.h` (68 `export C fn rhift_*` covering devices, resources, bind groups, compute, swapchains, passes; per-device `AtomicShared<Mutex<DeviceTable<B>>>` locking with zero global blocking; distinct 8-byte generational handles; size-first descriptors; 0 leaked backend types).
- [x] **G4.2 Modern C++20/23 RAII Wrapper (`capi/include/rhift.hpp`)**: header-only wrapper compiling cleanly in `-std=c++20` and `-std=c++23` with `-fno-exceptions -Wall -Wextra -Werror` (move-only RAII, zero-exception `Expected<T>`, designated-initializer descriptors, bitflags, `std::span`).
- [x] **G4.3 Host Tests, 1e6 Fuzzing, `--deny-panic-from` & Downstream Consumer Smoke**:
  - `capi/tests/{test_c11.c,test_cpp.cpp}`: boundary, cross-device isolation, multi-threaded per-device concurrency, swapchain, bind groups, compute, and golden triangle (tolerance 0, 0 debug messages) on Windows (D3D12 WARP + Vulkan) and Linux (Vulkan llvmpipe).
  - `capi/tests/fuzz_capi.c`: 1,000,000-iteration (1e6) deterministic C ABI fuzzer across all 68 entrypoints (0 crashes/panics).
  - `tests/hardening_fuzz.agni`: 50,000-iter `OffsetAllocator` + 10,000-iter `RetireQueue` + 500 D3D12 + 500 Vulkan malformed shader-container fuzzing (0 debug messages).
  - `tools/check-capi-panic.py`: `cruxc check --deny-panic-from` proves all 68 `export C fn rhift_*` exports reach no unaudited panic on Windows and Linux.
  - `samples/consumer_smoke/`: independent downstream Crux package depending solely on `rhift` + `rhift_shaders` (`crux build --offline --locked`), verified on Windows and Linux.

## Ptah UI Renderer Integration Enhancements (P1â€“P3)

- [x] **P1 Renderable Swapchain Backbuffer & `submit_present`** (`tests/swapchain_render.agni`): `FrameImage.view_key()`/`texture_key()`, `CommandList.frame_image_barrier`, `copy_texture_to_frame_image`, `copy_frame_image_to_buffer`, `copy_texture_to_texture`, and `Queue.submit_present`/`submit_and_present` with proper Vulkan acquire/present semaphore sync + D3D12 execute-then-present ordering across `Validated<Null>`, `Faulty<Null>`, Win32 HWND, DComp premultiplied, and Linux XCB (0 debug messages, 0 leaks).
- [x] **P2 UI Perf & FrameGraph Integration** (`tests/ptah_p2_features.agni`): `CommandList.copy_buffer_to_texture_region` `(dst_x, dst_y)` sub-rect upload, `Format.r8_unorm` (1 B/px), `BindingKind.read_only_storage_buffer` (`t#` raw/structured SRV on D3D12, VS/PS/CS read-only SSBO on Vulkan with `minStorageBufferOffsetAlignment` checks), `GraphPass.set_bind_group` + `copy_texture_to_texture`/`copy_graph_texture_to_texture`, plus `shaders/ro_storage_quad.slang` reflection.
- [x] **P3 Dirty-Rect Present, Linux `dmabuf`/`sync_fd` & Validation Polish** (`tests/ptah_p3_polish.agni`): `DirtyRect` + `Queue.present_dirty`/`submit_present_dirty`/`submit_and_present_dirty` (D3D12 `Present1` with first-frame/post-resize full-present fallback, Vulkan `VK_KHR_incremental_present` fallback); Linux Vulkan `external_interop_caps`, `create_exportable_dmabuf_texture`, `import_dmabuf_texture`, `export_sync_fd`, `import_wait_sync_fd`; Vulkan 1.3 `shaderDemoteToHelperInvocation`; D3D12 `clear_color_unspecified()` (`pOptimizedClearValue = null` + `AddStorageFilterEntries` 820/821 filter).

## Remaining Compiler-Gated Items (awaiting Crux language/stdlib work)

- [ ] **R9 Async GPU waits** (`await core.done(s)`, `await buf.read_back(q)`, `await swap.ready()`, executor-free leaf futures with synchronous cancel-on-drop) â€” blocked on Crux R9 async.
- [ ] **L-7 `const fn` vertex layout reflection** (`VertexLayout.of<T>()`) â€” blocked on Crux L-7 `const fn`.
- [ ] **H7.4+ SIMD / `f16` GPU-layout vectors** â€” blocked on Crux H7.4+ `std::arch` / `f16`.
