# Rhift design (G0): Crux-native GPU layer

> The original frame-loop sketches below predate the [scoped frame API](../guide/03-frames-swapchains-and-async.md#record-and-submit-a-frame). The implementation now begins the command list inside `FrameRing.begin`. `FrameContext.submit` and `submit_present_dirty` flush before submitting and store the returned receipt. This supersedes the `FrameRing.end` design.

Status: accepted by user 2026-11-21 (walkthrough §11). G0, lane C. Paper only: no Crux code builds, no compiler
changes. Decisions R-G1..R-G31 in §10, user verdicts U1-U10 in §11 (body below already applies them).
Inputs: tag `c3-final` (`docs/architecture/rhift-requirements.md` = `REQ`, `ROADMAP.md` = `C3R`),
C3 m0/m1/m3/m4/h0-h3/never-abort docs (lessons), Vortex RHI (`ProjectVortex/src/Simulation/VortexRHI/public/Vortex/RHI/*.h`
+ `VortexRenderer` use sites, read-only), Crux spec `cairn/docs/Crux_Language_Spec.md` (= `spec`), Crux design docs
`generics-borrowing.md`, `r4-foundations.md`, `core-ergonomics.md`. The H2-H9 design docs named in the brief
(`raw-memory.md`, `layout-control.md`, `memory-model.md`, `simd.md`, `native-interop.md`) do **not exist yet**; this
doc uses the spec rules folded from the Systems Hardware amendment (spec §5, §12, §14, §15) and is an input to them.

User direction (2026-11-21): Rhift flexes Crux and tests the language. Not a port of C3. C3 = goals, requirements,
test scenarios, perf bar, lessons. General purpose: games, tools, viewers, compute, editors. Vortex = one client.

Feature legend in paper code + tables: **[B]** built in Crux today · **[P:x]** specified, planned in phase x ·
**[G]** gap: Crux today / planned cannot express it cleanly (proposal in §7, not a decision).

## 1. Problem + goals

Problem:
- C3 Rhift proved the shape (D3D12 + Vulkan triangle + goldens, T0 hardening) but its safety lives in runtime checks
  (generation handles, thread-id checks, state latches, never-abort sweeps). C3 has no ownership, no borrows, no
  generics with bounds, no linear types: every misuse class became a status code + a test.
- Crux has exactly those tools. A GPU layer is the hardest everyday systems API (resource lifetimes that outlive CPU
  scopes, cross-thread recording, FFI-heavy, COM, layout-exact structs, perf bar = raw API). Building it in Crux is
  the best stress test of the language before 1.0, and the result should be safer + simpler than C3.

Goals:
- G-1 One general GPU API for D3D12 (Windows) + Vulkan 1.3 (Windows, Linux; MoltenVK later), Metal-ready concepts.
- G-2 Misuse that C3 caught at run time is a **compile error** in Crux where the type system can express it (use
  after retire, forgotten submit / present, recording on two threads, submit from two threads, nested passes,
  wrong push-constant type, wrong bind-group layout, feature used without enabling it).
- G-3 Perf: hot-path CPU per call ≤ 5% over a hand-written raw D3D12 / Vulkan twin, release, checks on (C3
  Principle 7 / RQ-OC8, kept). No per-call heap allocation, locks or hashing on record paths.
- G-4 Pay for what you use: features off → no extensions, allocations, threads, code (build features compile out
  whole backends, runtime capability tokens gate the rest).
- G-5 C ABI (G4) for Ptah / Vortex / any C host, never-abort at that edge, fuzzed.
- G-6 Headless + deterministic testing: Null backend, WARP, lavapipe, fault injection, goldens.
- G-7 Language feedback: every place Crux cannot express the best design lands in §7 for the H / R / L design docs.

Non-goals (kept from C3 `REQ` §Non-goals, minus the render graph): no scene graph, material system, runtime shader
compiler in ship builds, windowing or input. No D3D11 / GL / WebGPU backends. No hidden policy (implicit barriers in
core, implicit keep-alive, Rhift-owned threads). A frame graph exists, but as an optional layer (§4.10, R-G6).

## 2. Principles (Crux-first)

1. **Types carry the protocol.** Each GPU protocol (record → submit, acquire → present, begin → end frame, map →
   unmap) is a linear value or a `ref struct` with a destructor. The checker enforces order; runtime checks remain
   only where types cannot see (GPU timelines, C ABI).
2. **Ownership = CPU-side lifetime; serials = GPU-side lifetime.** Owner tokens say who may use / retire an
   object. Retire is deferred until the GPU is done (§4.4). The borrow checker never pretends to see the GPU.
3. **Static dispatch first.** Backends implement one interface; app code is generic over `B: Backend` and
   monomorphizes. Runtime backend choice = one `match` at startup (`rhift.pick(.auto)` → `run<B>(&dev)`, U2), never
   per call. No vtable, no per-call enum branch on any hot path.
4. **Allocation visible** (spec rule 11a): every GPU allocation names its placement; CPU-side scratch comes from
   explicit allocators; record calls never allocate.
5. **Hot paths infallible.** Recording calls return `void`; recording faults (OOM in a command chunk) mark the list
   and surface at `submit` (`fails`). `fails` lives on create / submit / present / wait.
6. **Unsafe only at the FFI edge** (`rhift::hal::*` backends); `rhift::core`, `rhift::graph` and samples are safe
   Crux. Each unsafe block states its invariant.
7. **Mechanism, not policy** (C3 kept): frames in flight, queue set, allocator strategy, barrier strategy, layouts
   are caller choices. Profiles (Ptah, Vortex, viewer, compute) are examples + tests, not core types.
8. **Two levels, one model:** typed API (generated from shader reflection, compile-time checked) for apps, dynamic
   API (runtime reflection data, runtime checked) for editors / viewers / tools loading arbitrary shaders. Typed is
   a zero-cost layer over dynamic, never a second implementation.
9. **No global state** (spec T11, embeddable): no statics with state, no process-wide hooks; instance = root.
10. **Measure.** Every perf claim has a raw twin microbench; every safety claim has a rejection test (compile-fail
    fixture) or a runtime test.
11. **GPU waits are awaitable** (U1). Every wait on the GPU timeline (fences / `wait`, readback, upload completion,
    present pacing) has an async form returning a future (`let data = await buf.read_back(q)`) that needs no
    executor of Rhift's own and is safe to drop (cancel = stop waiting, GPU work unaffected). The blocking form
    stays as the fallback for hosts without an executor and for R8-only builds. Async lands with R9 (§7 R9 group).
12. **Design bar.** Every API must be (1) performant — G-3 / Principle 3 / Principle 10, raw-twin microbench for hot
    paths; (2) easy to use — the common case (device, swapchain, triangle) is short and obvious, defaults for
    everything optional, misuse = compile error (G-2), docs show the simple path first; (3) never restricting —
    Principle 7 mechanism-not-policy, every abstraction has an escape hatch (`native()` handles, ADOPT, dynamic API
    under typed API), no hidden policy. If a choice trades one of these for another, write the trade-off in the
    design doc and flag it to the user; don't decide silently.

## 3. Architecture

```
app / Ptah / Vortex adapter / tools
   │  app code generic over B: Backend               C ABI (G4): rhift.h, function table, handle tables
   │  startup: rhift.pick(.auto) -> run<B>(&dev)        │   + dynamic editor level
   ▼  (one match, zero per-call dispatch)               ▼
rhift::graph   optional frame graph (closures, transients, barrier derivation)      capi::Gpu enum / dyn
rhift::core    Instance<B>, Device<B>, Queue<B>, tokens, retire, frames, recording,   (runtime choice at
               typed layer, async waits (R9)                                           the C / editor edge)
   │  interface hal::Backend (static dispatch)
   ▼
rhift::hal::d3d12 | hal::vulkan | hal::null    (+ wrappers: Validated<B>, Faulty<B>, Traced<B>)
   ▼
bindings/ (generated: crux bind-c on vulkan_core.h, COM mode on d3d12.h / dxgi1_6.h / dcomp.h)
```

Repo layout (R-G15): `src/rhift/{core,graph,typed,capi}`, `src/rhift/hal/{d3d12,vulkan,null,wrap}`,
`bindings/{vulkan,d3d12,dxgi,dcomp,xcb,wayland}` (generated, checked in, lock file), `shaders/` (Slang sources +
manifest), `samples/{triangle,textured,compute,viewer}`, `tests/`, `tools/` (shader tool, binding regen), with C3 reference archived at tag `c3-final`.

## 4. Subsystems

Paper code is Crux per spec; generic-method spelling follows generics-borrowing Q2 default
(`fn Device.create_buffer<B: Backend>(self: &Device<B>, ..)`). Bodies elided. Names are proposals.

### 4.1 Instance, adapters, device, features

```c
module rhift::core;

pub struct InstanceDesc {                       // field defaults [P:R4b b4]
    pub debug: DebugLevel = .off;               // .off | .validation | .gpu_validation
    pub gpu_crash_info: bool = false;           // DRED / VK_EXT_device_fault
}

pub fn Instance.create<B: Backend>(desc: InstanceDesc): Instance<B> fails GpuError;
pub fn Instance.adapters<B: Backend>(self: &Instance<B>): Slice<AdapterInfo>;   // snapshot at create

pub struct AdapterInfo {
    pub index: u32; pub vendor: u32; pub device: u32; pub luid: u64?;
    pub kind: AdapterKind;                       // .discrete | .integrated | .software (WARP / lavapipe)
    pub limits: Limits;                          // Vortex DeviceLimits superset
    pub supported: FeatureSet;                   // what open() may grant
}

pub struct DeviceDesc {
    pub request: FeatureSet = FeatureSet.t0();   // per-feature bits (C3 tiers = named bundles)
    pub queues: QueueRequest = { compute: false, copy: false };
    pub frames_in_flight: u32 = 2;               // 1..8
}

pub fn Instance.open<B: Backend>(self: &Instance<B>, adapter: &AdapterInfo, desc: DeviceDesc)
    : Device<B> fails GpuError;                  // missing requested feature -> .unsupported { feature }
```

**Capability tokens** (R-G11). `open` returns `Device.features: Features`, a struct of optional copyable tokens.
A token exists only if the feature was requested **and** granted; its fields are private, so only Rhift can mint
one. Calls that need a feature take the token:

```c
pub struct Features {
    pub depth: DepthCap?;   pub compute: ComputeCap?;   pub indirect_count: IndirectCountCap?;
    pub bindless: BindlessCap?;   pub mesh: MeshCap?;   pub ray_query: RayQueryCap?;   // ...one per bit
}
pub struct MeshCap { device: DeviceId; }        // copyable, unforgeable outside rhift::core

fn record_meshlets<B: Backend>(pass: &mut Pass<B>, f: &Features, n: u32) {
    if let mesh = f.mesh {                       // proof the bit is on: no runtime "unsupported" path below
        pass.draw_mesh(mesh, [n, 1, 1]);
    } else {
        record_fallback(pass, n);                // consumer owns fallback policy (C3 REQ kept)
    }
}
```

Reasoning: C3 returned `UNSUPPORTED` from every gated entry and tested each; tokens turn "called mesh draw without
enabling mesh" into a type error and remove the runtime check from the hot path (one device-id compare stays,
C ABI keeps the full check). Alternatives: (a) runtime bitmask checks on every call (C3) — cost + test burden;
(b) type-level feature sets `Device<B, F>` — combinatorial generic explosion, every function generic over `F`.

### 4.2 Backend abstraction

```c
module rhift::hal;

pub interface Backend {                          // [P:R4c c2-c5]
    type Device; type Queue; type Buffer; type Texture; type View; type Sampler;
    type Layout; type Pipeline; type Group; type CommandList; type CommandAllocator;
    type Swapchain; type Heap;

    // receiver-less interface functions, called as B.create_buffer(..)   [G: R4-1]
    fn create_buffer(dev: &Self.Device, desc: &BufferDesc, at: Placement): Self.Buffer fails GpuError;
    fn destroy_buffer(dev: &Self.Device, raw: Self.Buffer);
    fn cmd_draw(cl: &mut Self.CommandList, d: Draw);
    fn cmd_barriers(cl: &mut Self.CommandList, batch: Slice<NativeBarrier>);
    fn submit(q: &mut Self.Queue, lists: SliceMut<Self.CommandList>, sync: &SubmitSync): Serial fails GpuError;
    // ~120 entries total; optional features have default bodies returning .unsupported   [P:L7]
}

pub struct D3d12 {}  impl Backend for D3d12 { type Buffer = d3d12::Buffer; /* ... */ }
pub struct Vulkan {} impl Backend for Vulkan { /* ... */ }
pub struct Null {}   impl Backend for Null { /* records calls, validates, no GPU */ }
```

Core types are generic over `B`: `Instance<B>`, `Device<B>`, `Queue<B>`, `CommandList<B>`, `Pass<B>`. **App code
is generic too** (U2, option C): the renderer, frame loop, passes and samples are `fn ..<B: Backend>(..)`, and the
only runtime backend choice is one `match` at startup:

```c
pub enum Picked { d3d12, vulkan, null }          // ordinary enum value, no payload, no forwarders
pub fn pick(pref: Preference): Picked fails GpuError;   // .auto = D3D12 on Windows, else Vulkan; env / flag override

fn main(): i32 fails GpuError {
    match try rhift.pick(.auto) {                // the one dispatch in the program
        .d3d12 => return run<rhift::hal::D3d12>(),
        .vulkan => return run<rhift::hal::Vulkan>(),
        .null => return run<rhift::hal::Null>(),
    }
}
fn run<B: Backend>(): i32 fails GpuError {
    let inst = try Instance.create<B>(.{ debug: .validation });
    var dev = try inst.open(&inst.adapters()[0], .{});
    return frame_loop<B>(&mut dev);              // every call below: static, monomorphized, inlinable
}
```

Zero per-call dispatch; a build-time single-backend app skips the `match` (`type G = rhift::Device<rhift::hal::Vulkan>;`,
transparent alias [B]). Cost moves to compile time: the app's generic call graph is instantiated once per enabled
backend (3 with Null). That cost is a measured G2 check (S3, §9 G2.1): compile time + code size of 3 backends ×
samples vs 1 backend, within P1 budgets; an overrun is a language / compiler problem (U6), not a reason to bring
back a facade. Unused backends are not compiled (`@build::feature`, [P:H5]; G2 depends on H5).

No per-call `Gpu` facade in core (U2): the ~150 hand-written `match` forwarders and their generator are dropped.
A `Gpu` enum (or a dyn table) exists only where the backend is data, not code: the C ABI (§4.13, `capi::Gpu`, one
branch per C call is the C-edge cost anyway) and the dynamic editor level (tools that open a device chosen at run
time and drive it through runtime-reflected layouts).

Gating rule (R-G28 flipped by U9): an inactive backend is a **gated enum variant** (H5-2 language fix: conditions
on variants of closed enums, match arms of an inactive variant gated too, exhaustiveness per configuration), so
`Picked.d3d12` / `capi::Gpu.d3d12` and their arms vanish when feature `d3d12` is off; each `hal::<backend>` module +
its bindings import is gated as a whole declaration, no binding parsed. Fallback only if the H5 review rejects
H5-2 (U6 rule: written case + user OK): gated-in stub `pub struct D3d12 {}` with an uninhabited `Device` type
(`Instance.create` → `.unsupported`), variant kept, arm dead code.

Wrappers via generics (zero cost when unused): `Validated<B>` (dev-only hazard tracker, C3 M2 2.3),
`Faulty<B>` (fault injection: fail call n, device lost at serial s), `Traced<B>` (records a call trace for
replay / golden diffs). Each is `impl<B: Backend> Backend for Validated<B>` (generic impl [P:R4c]).

Reasoning: the interface is the backend contract checked by the compiler (completeness E0702-class errors replace
C3's "forgot the vulkan:: arm" review findings). Generic wrappers replace C3 `TEST_HOOKS` builds.
Alternatives: (a) `&Backend` interface references (dyn) — vtable per call, object safety forbids generic methods
and receiver-less functions, rejected for hot paths (kept at the C ABI / editor edge only); (b) enum only (C3
switch) — simple, but no wrappers without editing every arm and no single-backend monomorphization; rejected (U4);
(c) generic core + per-call `Gpu` enum facade (draft R-G1) — one branch per call + ~150 generated forwarders;
superseded by U2; (d) `@target`-selected single backend per build — kept as a build profile on top of generic app
code, not the only mode (tests open two backends in one process).

### 4.3 Queues, submission, synchronization

```c
pub struct Device<B: Backend> {
    pub core: DeviceCore<B>;      // Share [P:H4]: create, retire, record from any thread
    pub graphics: Queue<B>;       // exclusive: submit / present need &mut Queue
    pub compute: Queue<B>?;       // granted when requested + present
    pub copy: Queue<B>?;
    pub features: Features;
}

distinct Serial: u64;                              // [B] distinct; monotonic per queue timeline
pub struct Submission { pub queue: QueueId; pub serial: Serial; }   // copyable

pub fn Queue.submit<B: Backend>(self: &mut Queue<B>, cl: CommandList<B>): Submission fails GpuError;
pub fn Queue.submit_batch<B: Backend>(self: &mut Queue<B>, batch: Batch<B>): Submission fails GpuError;
pub fn Queue.wait_for<B: Backend>(self: &mut Queue<B>, other: Submission);     // GPU-side cross-queue wait
pub fn DeviceCore.completed<B: Backend>(self: &DeviceCore<B>, q: QueueId): Serial;   // Atomic<u64> cache [P:H4]
pub fn DeviceCore.wait<B: Backend>(self: &DeviceCore<B>, s: Submission, timeout_ns: u64): bool fails GpuError;
// async form (Principle 11, [P: R9-1] + [G: R9-2]): future borrows the core, completes at the serial
pub fn DeviceCore.done<B: Backend>(self: &DeviceCore<B>, s: Submission): FenceWait<B> from self;
impl<B: Backend> Future for FenceWait<B> { type Output = Result<void, GpuError>; /* poll: compare completed() */ }
```

Async waits (U1): `await core.done(sub)` replaces a blocking `wait` inside an async frame loop or tool task.
`FenceWait` is executor-free: `poll` compares the cached completed serial (one atomic load) and, when not reached,
registers the waker with the device's **wake source** — a native event (D3D12 `SetEventOnCompletion` /
Vulkan timeline semaphore + `os::WaitHandle`) the host's executor or reactor already waits on (R9-2); Rhift owns no
thread and no executor (Principle 7). Dropping an un-awaited `FenceWait` = cancel: it deregisters its waker, the
GPU work and the serial are unaffected (R9-3). Blocking fallback: `wait(s, timeout)` stays for hosts without an
executor and for builds before R9; `FenceWait.block(timeout)` = same path.

Disjoint public fields (spec §6 field disjointness [B]) give the threading model for free:

```c
fn frame<B: Backend>(dev: &mut Device<B>, pa: &mut CommandPool<B>, pb: &mut CommandPool<B>, scene: &Scene)
    fails GpuError {
    let core = &dev.core;                         // shared: workers may record with it
    let q = &mut dev.graphics;                    // exclusive: only this thread submits
    var shadows = try pa.begin();                 // lists begun on this thread, lent to jobs
    var main = try pb.begin();
    jobs::scope(fn(s: &mut jobs::Scope) {         // scoped jobs [P:R8], borrows allowed, joined at scope end
        s.spawn(fn() { record_shadows(core, &mut shadows, scene); });
        record_main(core, &mut main, scene);
    });                                           // loans end: both lists are back here
    var batch = q.batch();                        // owned value, no loan on q (D129: no two-phase borrows)
    batch.add(move shadows); batch.add(move main);
    discard try q.submit_batch(move batch);       // checks batch.queue == q.id
    return ok();
}
```

A job that begins its own list (pool per job, count known only at run time) must hand a linear value back through
`join`: scoped jobs returning linear values = [G: R8-5]. Until then the lend pattern above covers fixed fan-out.

Batch: `submit_batch` consumes a linear `Batch<B>` that took linear command lists by value (`batch.add(move cl)`).
Containers of linear values are not admitted by plain generic `T` (generics-borrowing D120), so `Batch` is a
Rhift-owned container that destructures each token into its internal key on `add` (R4-4).

Cross-queue resource ownership (R-G25): buffers touched by >1 queue family are created `CONCURRENT` (Vulkan) —
cheap, no transfer step. Textures stay `EXCLUSIVE` (concurrent images lose compression on some GPUs) and move
between queues by a **linear transfer token**: `let t = copy_cl.release(&tex, to: .graphics);` …
`gfx_cl.acquire(move t);` — forgetting the acquire half = E0208, acquiring on the wrong queue family = runtime
check at submit. Vulkan lowers to the release / acquire barrier pair; D3D12 lowers release to a barrier into
`COMMON` (copy queues only see `COMMON`; implicit promotion / decay cover the graphics side), acquire to nothing.

Reasoning: `&mut Queue` = C3 "externally synchronized" rule, enforced by the checker. Timeline serials (D3D12
fence values, Vulkan timeline semaphores) are the only GPU-time sync primitive in the API; blocking and async
waits are two views of the same serial. Binary semaphores for
present stay backend-internal but are carried by `FrameImage`: `submit_present` waits its acquire semaphore and
signals its render-done semaphore (§4.9). Alternatives: (a) queues behind a mutex in the device (hidden lock on submit,
rejected: policy + cost); (b) `Queue` as a separate owned value taken from the device (lets a queue outlive /
race device close; field split keeps the device borrowed while a queue is used).

### 4.4 Resources + lifetimes

Device-owned stores hold the native objects; the app holds **linear owner tokens**:

```c
pub linear struct Buffer {                       // linear [P:R4b b5]: must be retired or abandoned
    key: Key;                                    // private: device id + slot + generation
    pub size: u64;
    pub usage: BufferUsage;
    pub address: GpuAddress?;                    // BDA / GPU VA when granted
}
pub linear struct Texture { key: Key; pub desc: TextureInfo; }
pub linear struct View { key: Key; pub format: Format; }   // child: pins its texture (below)

pub fn DeviceCore.create_buffer<B: Backend>(self: &DeviceCore<B>, desc: &BufferDesc, at: Placement)
    : Buffer fails GpuError;
pub fn DeviceCore.retire<B: Backend, R: Resource + Linear>(self: &DeviceCore<B>, r: R);   // deferred destroy
pub fn Buffer.abandon(self: Buffer);             // consume without destroy: device close frees it
```

- **Use** takes `&Buffer` (recording, binding, mapping). A live `&Buffer` blocks `retire(move buf)` (E0202 [B]),
  so "destroy while recording uses it" is a compile error within a scope.
- **Retire is GPU-deferred by epochs** (R-G3): retire stamps the current recording epoch; the slot is destroyed
  once every command list *opened* at or before that epoch has been submitted and its serial completed, or was
  abandoned. So `cl.draw(&vb); dev.core.retire(move vb); q.submit(move cl)` is legal and safe; the GPU finishes
  with `vb` before its memory is freed. One atomic epoch counter + per-queue completed serial; no per-use tracking.
  Cost of the rule: a command list left open pins **every** retire stamped after it opened (memory held, never
  freed early); `Validated<B>` warns on lists open > `frames_in_flight` frames.
- **Derived objects pin their parents** (R-G27). Views, bind groups, bindless slots and transfer tokens are
  linear **child tokens**; creating one bumps a pin count on each parent slot in the store (create path, not
  record path). Retiring a parent with pins > 0 is legal: the slot moves to a pending list and is destroyed only
  when its pins reach 0 **and** its own epoch completed; retiring a child unpins after the child's epoch. So
  `retire(move tex)` while a group still names its view keeps the native texture alive until the group, view
  and slot are retired and the GPU passed them: no dangling descriptor, ever. Abandoned children keep parents
  until close (bounded leak, visible). Children store no loan, so renderers can keep them in ordinary structs.
- **Static validity:** a token cannot be stale (unique, consumed once), so the safe Crux API skips the
  generation check C3 paid on every call; only a device-id compare remains (one token, wrong device). The C ABI
  moves tokens into `Store`-style handle tables and checks `{index, generation}` there (§4.13).
- **Device close** `dev.close()` consumes `Device<B>` (needs no live loans [B]) and frees every remaining slot:
  close-after-lost is leak-free by construction (C3 M1 1.3 / RQ-11 goal). Tokens still alive after close can only
  be `abandon`ed (no device to retire against): explicit, visible.
- **Bulk storage:** `ResourceTable<R>` (Rhift container, linear itself) stores linear tokens and hands out
  copyable `Handle<R>` for scenes with 10^5 textures; `dev.core.retire_table(move t)`. Needs either a
  container-of-linear lift (R4-5) or unsafe `Uninit` slots inside Rhift (H2) — the latter is G2's plan.

Error exits: a linear token alive on an error exit is cleaned up field-wise (spec §9 [P:R4b b5]); the native object
stays in the store until close (leak bounded by device lifetime, never use-after-free: epochs cover GPU use,
pins cover derived objects, tokens cover CPU use).

Verification (G2.2 / G2.4): compile-fail `tests/reject/` — use of a view / group after `retire(move ..)` (E0208
use-after-move), `retire(move tex)` while `&tex` is lent to a recording call (E0202); runtime on `hal::Null` +
WARP + lavapipe — retire texture → bind its group → submit → complete: native texture alive (live-object count)
until view, group and bindless slot are retired and their epochs completed, then 0; GBV / sync validation clean.

Alternatives: (a) copyable `Handle<T>` + explicit destroy (C3): every call validates generation, forgotten
destroy = silent leak, double destroy = runtime status; derived-object alternatives: views as `ref struct`
borrowing the texture (sound, but cannot live in renderer structs, spec §6 storage) or views owned by the
texture behind `&Texture` accessors (sound for views, groups still need pins) — both rejected for R-G27; (b) owners with `drop` that enqueue retire: `drop` cannot
take the device argument, so the owner would need a refcounted device pointer (`AtomicShared`, R8) or a global
registry (T11 violation) — kept as R-G2 option b; (c) `ref struct` owners borrowing the device: cannot live in
ordinary structs (spec §6 storage rule) → unusable for renderers. Chosen: linear tokens (strongest checks, no
refcount, no globals); cost = explicit `retire` lines, which is the protocol GPUs need anyway.

### 4.5 Memory + allocators

```c
pub ref enum Placement {                         // [G: R4-13 ref enum]
    committed,                                   // own allocation (Ptah default: smallest footprint)
    dedicated,                                   // never suballocated (Vortex DedicatedDevice)
    pool { pool: &GpuPool },                     // suballocated (OffsetAllocator port, C3 m4 4.5 design kept)
    placed { heap: &Heap, offset: u64 },         // caller-managed heap / aliasing
}
pub enum MemoryUsage { device, upload, readback }    // Vortex AutoPreferDevice / HostMappedSequentialWrite / Readback
```

Spec §6 allows borrowed fields only in `ref struct`s, so an enum with a borrowed payload needs a `ref enum`
(same storage rules as `ref struct`; R4-13). Fallback today: `ref struct Placement { kind: PlacementKind; pool:
&GpuPool?; heap: &Heap?; offset: u64 }` + constructors (`Placement.pool(&p)`), runtime kind/field check.
Allocation is visible at every create (rule 11a). `GpuPool` is internally synchronized (`Share`), so `&GpuPool`
works from jobs.

Mapped memory as typed, loan-carrying views. Map / flush / invalidate need the native device, so the mapping
must borrow both the device and the buffer; a returned borrow cannot name two sources (spec §6 today), but a
`ref struct` literal may carry several loans. Shape today (pre-R4-14; the chosen `core.map` surface follows):

```c
@layout::gpu("std430")                           // [P:H3.4]
c struct Light { position: f32[3]; radius: f32; color: f32[3]; intensity: f32; }

pub ref struct Mapping<B: Backend> { pub core: &DeviceCore<B>; pub buf: &mut Buffer; }   // both loans, one value
pub fn Mapping.write<B: Backend, T: Plain>(self: &mut Mapping<B>, first: u64, count: u64)
    : WriteSlice<T> from self;                   // [G: R4-10 Plain bound]; device-id check once here
pub fn Mapping.read<B: Backend, T: Plain>(self: &Mapping<B>, after: Submission, first: u64, count: u64)
    : ReadSlice<T>? from self;                   // none until `after` completed; invalidates non-coherent ranges

fn upload_lights<B: Backend>(core: &DeviceCore<B>, buf: &mut Buffer, lights: Slice<Light>) {
    var m = Mapping { core: core, buf: buf };
    var dst = m.write<Light>(0, lights.len() as u64);
    dst.copy_from(lights);                       // write-only view: no reads from write-combined memory
}                                                // dst ends -> flush non-coherent ranges (atom-aligned) via m.core
```

`WriteSlice<T>` holds the mapped raw pointer, so it is neither `Share` nor `Transfer` by inference (spec §12
rule 7); Rhift adds `unsafe impl Transfer` (invariant: exclusive loan on a disjoint mapped range) and
`split_at(n)` for parallel fill from scoped jobs, never `Share`.

Chosen surface (R-G30 flipped by U9): multi-source `from a, b` (R4-14) lets the core build the mapping, so the
caller-built literal above is only the pre-R4-14 shape:

```c
pub fn DeviceCore.map<B: Backend>(self: &DeviceCore<B>, buf: &mut Buffer): Mapping<B> from self, buf;   // [G: R4-14]

fn upload_lights<B: Backend>(core: &DeviceCore<B>, buf: &mut Buffer, lights: Slice<Light>) {
    var m = core.map(buf);                       // loans on core + buf, device-id check once
    m.write<Light>(0, lights.len() as u64).copy_from(lights);
}                                                // slice end flushes; m ends -> both loans end
```

Fallback (last resort, U6): keep the `Mapping { core, buf }` literal if R4-14 is proven unfeasible. Ring flush at
`FrameRing.end` stays either way.

Async readback + upload (Principle 11, U1): `let data = await buf.read_back(q, &mut staging)` copies into a readback
staging buffer, submits, awaits the serial (`FenceWait`, §4.3), invalidates and returns a `ReadSlice<T>` tied to
the mapping; `await q.upload(&mut dst, src_slice)` = staged copy whose future completes when the GPU copy is done
(dst usable by other queues without a `wait_for`). Both are thin compositions of submit + `done` + `map`, no new
sync primitive; drop before completion = cancel the wait, staging memory retired by epoch (§4.4). Blocking
fallback: `wait` + `Mapping.read` (the §4.8 compute example).

Per-frame upload ring: `frame.upload.alloc<T>(n): WriteSlice<T> from frame` — single source, no device needed at
slice end: the ring records dirty ranges and `FrameRing.end(frame, core, last)` flushes them in one call. The slice
cannot outlive the frame (loan), so "CPU writes a ring region the GPU still reads" can only come from a wrong
frames-in-flight count, which the ring checks against completed serials. Limits of the model (documented, not hidden): the borrow checker sees
CPU aliasing only; CPU-write vs GPU-read races are prevented by serial gating, not by types.

Budget: `DeviceCore.memory_budget(): Budget` (DXGI QueryVideoMemoryInfo / VK_EXT_memory_budget). Transient aliasing
= `placed` + the frame graph's lifetime ranges (§4.10). CPU-side metadata (stores, pools, graph) takes an explicit
`&mut Allocator` [P:R5] at device open, so the C3 never-abort allocation sweep becomes a failing-allocator test.

Alternatives: (a) strategy per device (C3 RQ-3) — hides the choice at call sites; kept as `Placement` default per
device desc for terse code; (b) VMA / D3D12MA via C — rejected (C3 decision kept: own OffsetAllocator port, guards
1-5 from `C3R` M4 kept as G2/G3 checks).

### 4.6 Descriptors + bindings

Model = bind groups (set / table) + push constants + optional bindless heap (C3 shape kept: maps to Vulkan sets,
D3D12 tables, Metal argument tables). Crux adds typing.

Typed level (generated by the shader tool from Slang reflection, R-G7 / U7). Slang is the source of truth: every
generated struct carries compile-time `size_of` + per-field `offset_of` asserts against the reflection data, so a
layout mismatch (hand edit, stale module, `@layout::gpu` rule bug) is a compile error, never silent GPU data
corruption (S5):

```c
// generated: shaders/gen/material.agni  (from material.slang; never hand-edited, lock-hashed)
module shaders::material;

@layout::gpu("std140")
pub c struct Params { pub base_color: f32[4]; pub roughness: f32; pub _pad: u8[12]; }
static_assert(memory::size_of<Params>() == 32, "matches Slang reflection");   // [P:H2.3]
static_assert(memory::offset_of<Params>(.roughness) == 16, "matches Slang reflection");   // one per field (U7)

pub ref struct Group0 {                          // borrows resources only while creating the group
    pub params: UniformRange<Params>;            // typed buffer range: Params is the shader's type
    pub albedo: &View;
    pub sampler: &Sampler;
}
impl GroupLayout for Group0 {
    const LAYOUT: LayoutDesc = { /* bindings, stages, counts from reflection */ };   // [G: R4-11 assoc const]
    fn write(self: &Group0, w: &mut GroupWriter) { /* fixed sequence, no hashing */ }
}

pub linear struct Group<L: GroupLayout> { key: Key; }   // child token: pins every resource it names (§4.4)

// app
let group: Group<shaders::material::Group0> = try dev.core.create_group(&layout_m, shaders::material::Group0 {
    params: params_buf.uniform<Params>(0), albedo: &albedo_view, sampler: &linear_clamp,
});
```

Dynamic level (editors, viewers): `LayoutDesc` built from runtime reflection JSON, `GroupWriter.set(binding, ..)`
with runtime type checks → `.invalid` errors. Typed `write` lowers to the same writer calls. Editors expose a
group's CPU-side params through `reflect` structs (spec §13 runtime descriptors [G: L-7, no roadmap row]): the
property panel walks `Params`' descriptors and writes through a checked loan — no hand-written per-material UI.

Bindless: `BindlessHeap` (needs `BindlessCap`) hands out a linear `BindlessSlot` child token (pins its resource);
`slot.index(): TextureIndex` (`distinct u32`, copyable) goes into shader data. `heap.remove(move slot)` writes a
null descriptor and returns the index to the free list only after the retire epoch completes, so a stale index
reads null, never freed memory; out-of-range GPU reads are defined (ROBUST bit, C3 §Security kept).

Vulkan descriptor backend (R-G24): groups = `VkDescriptorSet` from per-layout pools (widest support: lavapipe,
validation, MoltenVK); per-draw small groups may use push descriptors (`VK_KHR_push_descriptor`, core 1.4);
`VK_EXT_descriptor_buffer` = later optional path behind a cap. D3D12: one shader-visible CBV/SRV/UAV heap + one
sampler heap per device; persistent groups + bindless in a static region (free list), per-frame groups from a
serial-gated ring region.

Alternatives: (a) derive layouts from hand-written Crux structs by compile-time reflection — best ergonomics, but
spec §13 excludes generic reflection loops; proposal R4-12 / L-7; (b) untyped binding API only (C3, Vortex) —
general but every mismatch is runtime; kept as the dynamic level.

### 4.7 Shaders + pipelines

Slang is the only shader source language (R-G26 / U5: mature, no Crux shading phase); the dynamic level still
accepts any prebuilt DXIL / SPIR-V blob with runtime reflection data. Offline compile only (C3 RQ-13 kept). Blobs enter the binary with `@embed`
[P:L4] (aligned for SPIR-V u32 words):

```c
// generated: shaders/gen/triangle.agni
pub const VS: ShaderBlobs = {
    dxil: @embed("../out/triangle.vs.dxil"), spirv: @embed("../out/triangle.vs.spv", align = 4), entry: "vs_main",
};
pub c struct Push { pub tint: f32[4]; }
@layout::gpu("scalar") pub c struct Vertex { pub pos: f32[2]; pub color: f32[3]; }
pub const VERTEX: VertexLayout = VertexLayout.of<Vertex>(&[                 // const fn [G: L-7]
    attr(0, .rg32_float, offset_of<Vertex>(.pos)), attr(1, .rgb32_float, offset_of<Vertex>(.color)),
]);                                              // stride = size_of<Vertex>(); offset_of / size_of [P:H2.3]
static_assert(VERTEX.stride == 20, "matches Slang reflection");
static_assert(memory::offset_of<Vertex>(.color) == 8, "matches Slang reflection");   // per field (R-G7 / U7)
static_assert(memory::size_of<Push>() == 16, "matches Slang reflection");
```

No hardcoded stride: the layout is derived from the Crux struct; the generated `size_of` / `offset_of`
`static_assert`s pin it against the shader's reflection data (Slang = source of truth), so editing `Vertex` without
re-running the tool fails the build.

Typed pipelines carry their interface as type parameters:

```c
pub linear struct Pipeline<Bind, Push, Vert> { key: Key; }      // phantom params [G: R4-3]

let tri: Pipeline<NoGroups, triangle::Push, triangle::Vertex> = try dev.core.create_graphics(GraphicsDesc {
    vs: triangle::VS, fs: triangle::FS,
    colors: &[ ColorState { format: swap.format() } ],   // other fields defaulted [P:R4b b4]
    topology: .triangle_list,
});
```

`GraphicsDesc` is a `ref struct` (it holds `Slice` + `StringView` label) with field defaults; named arguments
[P:L6] are an alternative for small descs. Pipeline cache: blob in / out with header (magic, backend, vendor,
device, driver, shader-lock hash) + SHA-256 validated before any driver sees bytes, size cap, atomic temp+rename
(C3 §Security kept; parsing via `memory::read_from<T>` [P:H2.3], the fix for C3 finding A1 misaligned reads).

Dynamic pipelines: `Pipeline<Dyn, Dyn, Dyn>` with runtime layout; `pass.pipeline_dyn(&p)` checks at bind.
Alternatives: (a) runtime shader compile (Slang API) in ship builds — rejected (C3 kept: dev hot reload only);
(b) shader modules as separate objects (Vortex `CreateShaderModule`) — folded into pipeline descs (D3D12 has no
module object; Vulkan modules are created and destroyed inside `create_graphics`).

### 4.8 Command recording

```c
pub linear struct CommandList<B: Backend> { raw: B.CommandList; alloc: B.CommandAllocator; epoch: u64;
                                            fault: RecordFault?; }
// Transfer, not Share [P:H4]: may move to another thread, never used from two threads at once.

pub fn CommandPool.begin<B: Backend>(self: &mut CommandPool<B>): CommandList<B> fails GpuError;
```

Native model (R-G23, C3 VK-1.8 rule kept): each `CommandList` **owns its native allocator** — D3D12
`ID3D12CommandAllocator` + list, Vulkan one TRANSIENT `VkCommandPool` + one primary `VkCommandBuffer`. `CommandPool`
is only a recycler: `begin` leases a free pair (reset once its serial completed) or creates one; submit returns
the pair to the pool's serial-gated free list. So moving a list to another thread never shares a native pool
with a list recorded elsewhere (Vulkan pools are externally synchronized), and `Transfer` on the list is true.

```c
pub ref struct Pass<B: Backend> { cl: &mut CommandList<B>; }      // [P:R4b b6]
drop Pass { /* end rendering */ }                                  // runs before the loan on cl ends

pub ref struct Draws<B: Backend, Bind, Push, Vert> { pass: &mut Pass<B>; }
pub fn Pass.pipeline<B: Backend, G, P, V>(self: &mut Pass<B>, p: &Pipeline<G, P, V>): Draws<B, G, P, V> from self;
pub fn Draws.bind<B: Backend, G, P, V, L: GroupLayout>(self: &mut Draws<B, G, P, V>, at: SetSlot<G, L>,
    group: &Group<L>);                           // SetSlot<G, L> = generated phantom const: pipeline G, set index, layout L
pub fn Draws.push<B: Backend, G, P: Plain, V>(self: &mut Draws<B, G, P, V>, value: &P);
pub fn Draws.vertices<B: Backend, G, P, V>(self: &mut Draws<B, G, P, V>, slot: u32, r: VertexRange<V>);
pub fn Draws.draw<B: Backend, G, P, V>(self: &mut Draws<B, G, P, V>, d: Draw);

// compute: same shape, no render targets, needs the capability token
pub linear struct ComputePipeline<Bind, Push> { key: Key; }        // from create_compute(ComputeDesc { cs, .. })
pub ref struct ComputePass<B: Backend> { cl: &mut CommandList<B>; }
pub fn CommandList.compute<B: Backend>(self: &mut CommandList<B>, cap: ComputeCap): ComputePass<B> from self;
pub ref struct Dispatches<B: Backend, Bind, Push> { pass: &mut ComputePass<B>; }
pub fn ComputePass.pipeline<B: Backend, G, P>(self: &mut ComputePass<B>, p: &ComputePipeline<G, P>)
    : Dispatches<B, G, P> from self;
pub fn Dispatches.bind<B: Backend, G, P, L: GroupLayout>(self: &mut Dispatches<B, G, P>, at: SetSlot<G, L>,
    group: &Group<L>);
pub fn Dispatches.dispatch<B: Backend, G, P>(self: &mut Dispatches<B, G, P>, groups: u32[3]);
```

Generated per shader (from Slang reflection): `pub const SET0: SetSlot<material::Bind, material::Group0> =
SetSlot.at(0);`. Binding the wrong group is a type error, not a runtime layout compare:

```c
d.bind(material::SET0, &material_group);         // ok: Group<material::Group0>
d.bind(material::SET0, &frame_group);            // type error: Group<frame::Group1> where Group<material::Group0>
d.bind(skin::SET0, &material_group);             // type error: SetSlot<skin::Bind, ..> vs pipeline Bind = material::Bind
```

Compute + readback (compute-tool client, §5):

```c
var cl = try pool.begin();
{
    var cp = cl.compute(compute_cap);
    var k = cp.pipeline(&histogram);
    k.bind(histogram::SET0, &hist_group);
    k.dispatch([(w + 15) / 16, (h + 15) / 16, 1]);
}
cl.copy_buffer(&hist_gpu, &hist_readback);       // outside passes
let done = try dev.graphics.submit(move cl);   // or the compute queue when granted
discard try dev.core.wait(done, 1_000_000_000);  // blocking fallback; async: try await dev.core.done(done)
let m = dev.core.map(&mut hist_readback);        // R4-14 (§4.5)
if let bins = m.read<u32>(done, 0, 256) { report(bins.as_slice()); }
```

Use:

```c
var cl = try frame.pool.begin();
{
    var pass = cl.render(RenderDesc { colors: &[ ColorTarget { view: image.view(), load: .clear(BLACK) } ] });
    var d = pass.pipeline(&tri);
    d.push(&triangle::Push { tint: [1.0, 1.0, 1.0, 1.0] });
    d.vertices(0, vb.vertices<triangle::Vertex>(0, 3));
    d.draw(Draw { vertices: 3 });                 // Draw has defaults: instances 1, firsts 0
    // cl.copy(..) here -> E0202: cl is exclusively borrowed by pass
    // d.push(&other::Push { .. }) -> type error: pipeline's Push type differs
}                                                 // drop d, then pass: end rendering
let sub = try dev.graphics.submit(move cl);       // forgetting this line -> E0208 (linear)
```

- Nested passes, recording outside a pass, forgotten end, push-constant type mismatch: compile errors.
- Barriers: `cl.barriers(&[ Barrier.texture(&tex, .color_attachment, .sampled), .. ])` = one native call per
  batch (sync2 / enhanced barriers, legacy fallback; C3 RQ-8 kept). Access kinds are an enum; split barriers =
  `begin_barriers` returning a linear `PendingBarriers` that `end_barriers` consumes (forgetting the end half is a
  compile error, a C3 runtime-hazard class).
- Labels: linear push / pop pair, no loan: `let l = cl.push_label("shadows"); .. cl.pop_label(move l);` —
  forgetting the pop = E0208; out-of-order pops caught by a depth stamp in the token (one compare). A `ref struct`
  label borrowing `cl` would block every recording call in between (Vortex: 30 `BeginDebugLabel` sites).
  Optional helper after R4d (R-G31, U10): `cl.labelled("shadows", fn(cl: &mut CommandList<B>) { .. })` = push +
  closure + pop, for scopes without `try` inside; the token pair stays the primary form.
- Queries: `cl.timestamp(&mut qpool, i)`; resolve into readback buffer; `FrameStats` exposes per-pass GPU ms.
- Immediate submit (Vortex `SubmitImmediate`): `q.immediate(&mut pool, fn(cl: &mut CommandList<B>) { .. })` —
  closure [P:R4d d3]; returns `Submission`.
- Recording faults: OOM growing a command chunk sets `fault`; later calls no-op; `submit` returns the error. Hot
  calls stay `void` (Principle 5).

Alternatives: (a) closure-scoped passes `cl.render(desc, fn(p: &mut Pass<B>) { .. })` — equal safety, but `try`
inside a closure body needs `fails` closures and adds closure codegen to every pass; core keeps `ref struct Pass`
(R-G5), `rhift::graph` uses the closure-scoped form for its passes (U7, §4.10); (b) begin/end calls with runtime
state latch (C3) — rejected.

### 4.9 Swapchain, surface, present

Rhift never creates windows (C3 kept). The host passes a native handle:

```c
pub enum NativeWindow {
    win32 { hwnd: usize, hinstance: usize },     // usize: opaque OS values, not pointers Rhift derefs
    dcomp { hwnd: usize },                       // DirectComposition target (Ptah premul path)
    xcb { connection: usize, window: u32 }, xlib { display: usize, window: u64 },
    wayland { display: usize, surface: usize }, metal_layer { layer: usize },
}
pub unsafe fn DeviceCore.create_swapchain<B: Backend>(self: &DeviceCore<B>, w: NativeWindow, desc: SwapchainDesc)
    : Swapchain<B> fails GpuError;               // unsafe: caller guarantees the window outlives the swapchain
```

Acquire returns a **linear borrowed image** that locks the swapchain until present:

```c
pub linear ref struct FrameImage<B: Backend> { swap: &mut Swapchain<B>; index: u32; sems: PresentSems; }
pub ref enum Acquired<B: Backend> {              // [G: R4-13 ref enum: payload is a ref struct]
    ready { image: FrameImage<B> }, suboptimal { image: FrameImage<B> }, out_of_date, occluded,
}

pub fn Swapchain.acquire<B: Backend>(self: &mut Swapchain<B>, q: &Queue<B>): Acquired<B> fails GpuError from self;
// submit waits sems.acquired, signals sems.render_done, then presents waiting render_done; consumes both
pub fn Queue.submit_present<B: Backend>(self: &mut Queue<B>, cl: CommandList<B>, image: FrameImage<B>)
    : Submission fails GpuError;
// image not drawn: empty submit that only waits sems.acquired (Vulkan needs the wait before the semaphore is reused)
pub fn Queue.skip<B: Backend>(self: &mut Queue<B>, image: FrameImage<B>) fails GpuError;

match try swap.acquire(&dev.graphics) {
    .ready { image } => {
        var cl = try frame.pool.begin();          // error exit with `image` live: backstop below
        draw_into(&mut cl, &image, scene);
        discard try dev.graphics.submit_present(move cl, move image);
    },
    .suboptimal { image } => { try dev.graphics.skip(move image); try swap.resize(window.size()); },
    .out_of_date => try swap.resize(window.size()),
    .occluded => {},                              // no work, no error (C3 RQ-9 kept)
}
```

Fallback until R4-13: `acquire` returns a `linear ref struct Acquired { status: AcquireStatus; image: FrameImage? }`.
Error exits: field-wise cleanup of a live `FrameImage` cannot run a GPU submit, so the swapchain keeps a `held`
latch (set by acquire, cleared by `submit_present` / `skip`); the next `acquire`, `resize` or destroy that finds it
set issues the wait-only submit itself (runtime backstop, off the hot path; C3 h1-review C8). Batches:
`Batch.present(move image)` attaches the image to a `submit_batch` the same way.

`resize` while an image is held → E0202 (C3 finding A3 "acquire without submit → stuck" is unrepresentable).
Present modes fifo / mailbox / immediate, alpha opaque / premultiplied, HDR color spaces + metadata (C3 M2 2.5
kept), frame-latency waitable exposed as `os::WaitHandle` for host loops (Ptah B8 idle budget). Swapchain images
start in an undefined state; `image.view()` gives the render target; `.present` is an access kind.

Present pacing (Principle 11, U1): `await swap.ready()` completes when the swapchain can accept the next frame
(DXGI frame-latency waitable / Vulkan `VK_KHR_present_wait` id, else the previous frame's `FenceWait`), so an async
frame loop yields instead of blocking in `acquire`; `ready()` is a `PresentWait<B> from self` future over the same
wake source as §4.3, drop = cancel. Blocking fallback: the host waits the `os::WaitHandle` itself, or `acquire`
blocks as today.

```c
async fn frame_loop<B: Backend>(dev: &mut Device<B>, swap: &mut Swapchain<B>, ring: &mut FrameRing<B>)
    fails GpuError {                              // [P: R9-4] await inside the frame loop
    while (running()) {
        try await swap.ready();                   // pacing: yields, no blocked thread
        var frame = try ring.begin(&dev.core);    // slot reuse waits via FenceWait when needed
        // acquire / record / submit_present as above
    }
    return ok();
}
```

Alternatives: (a) copyable image index + runtime state (C3, Vortex `FrameAcquireResult.ok`) — rejected;
(b) callback-based frame (`swap.frame(fn(img) {..})`) — hides the present failure path inside the closure.

### 4.10 Frame loop + frame graph

Frame ring (core):

```c
pub linear ref struct Frame<B: Backend> {
    pub pool: &mut CommandPool<B>; pub upload: &mut UploadRing; pub arena: &mut Arena;   // [P:R5] arena
    pub slot: u32; pub stats: FrameStats;            // fence-wait ms, acquire-wait ms (Vortex)
}
pub fn FrameRing.begin<B: Backend>(self: &mut FrameRing<B>, core: &DeviceCore<B>): Frame<B> fails GpuError from self;
pub fn FrameRing.end<B: Backend>(frame: Frame<B>, core: &DeviceCore<B>, last: Submission);
    // linear: forgetting end -> E0208; flushes the upload ring's dirty non-coherent ranges in one call
```

Frame graph (`rhift::graph`, optional, R-G6 / U3): declare passes with read / write sets; the graph culls, orders,
allocates transients (aliased in placed heaps), derives batched barriers, runs passes. Graph passes use the
closure-scoped pass form (R-G5 / U7): the graph begins / ends each pass around the closure.

```c
fn render<B: Backend>(frame: &mut Frame<B>, cl: &mut CommandList<B>, scene: &Scene, image: &FrameImage<B>)
    fails GpuError {
    var g = graph::Graph<B>.begin(frame.arena);          // ref struct over the frame arena
    let depth = g.transient(.{ format: .d32_float, extent: image.extent() });
    let hdr = g.transient(.{ format: .rgba16_float, extent: image.extent() });
    let back = g.import(image.view(), .present);
    g.pass("geometry", &[ .depth_write(depth), .color(hdr) ],
        fn(p: &mut Pass<B>, r: &graph::Resolved) { draw_scene(p, scene); });          // borrows scene  [P:R4d]
    g.pass("tonemap", &[ .sampled(hdr), .color(back) ],
        fn(p: &mut Pass<B>, r: &graph::Resolved) { tonemap(p, r.view(hdr)); });
    return g.execute(cl);                                  // [G: R4-5] stores borrowing closures in the arena
}
```

`TextureId` (transient / imported) is a copyable `distinct u32` scoped to the graph; `Resolved` maps ids to views
during execute. Validation = Vortex `RenderPassDependencies` generalized: read without earlier writer, duplicate
names, unused writes → errors at `execute` with pass labels.

The gap: each closure has its own anonymous `ref struct` type; `Graph` must hold N of them until `execute`.
Spec today: borrowing closures cannot go into containers (D120 / D122), only `own Fn` (all captures owned) can be
heap-stored. R4-5 is a G2 gate need (frame graph). Fallback (last resort, U6: written case + user OK) if R4-5 is
proven unfeasible: plan iteration without stored closures:

```c
let plan = try g.compile();
while (true) {
    if let step = plan.next(cl) {                          // emits barriers, begins the pass
        match step.tag { .geometry => draw_scene(step.pass(), scene), .tonemap => tonemap(step.pass(), ..) }
    } else { break; }
}
```

Alternatives: (a) no graph (C3 non-goal) — leaves barrier derivation to every client; Vortex and editors both
need it; (b) graph as a separate package — kept possible: `rhift::graph` depends only on public core API.

### 4.11 Errors, device lost, never-abort

```c
pub enum GpuError {
    device_lost { reason: LostReason },          // latched: every later call on that device returns it
    out_of_memory { kind: MemoryKind },          // host | device | descriptor | pool
    unsupported { feature: FeatureId },          // open() or dynamic paths
    invalid { what: Invalid },                   // dynamic level + C ABI only (typed level: compile errors)
    surface_lost,
    timeout,
    native wraps NativeError,                    // HRESULT / VkResult + call site id   [P:R4b b3]
}
pub fn DeviceCore.lost_info<B: Backend>(self: &DeviceCore<B>): LostInfo?;   // DRED breadcrumbs, page fault, VK fault
```

- One error enum for all device calls (R-G4): `try` composes everywhere; app enums `wraps GpuError` one step.
  Present status (suboptimal, out of date, occluded) is a value, not an error.
- Programmer errors the types cannot catch (vertex count overflow, index past a bound slice) **panic** in the
  Crux API (spec §8 semantics: violated check = panic). The C ABI validates every input before calling core and
  never panics: never-abort (C3 `never-abort.md`) holds at the C edge, proven by a reachability gate (R6a-5).
- Recovery: drop / close `Device`, reopen, recreate (C3 RQ-11 kept). Tokens of a lost device: `abandon`.
- Fault injection: `Faulty<B>` (device lost at serial n, fail create k, OOM in recording) replaces C3
  `TEST_HOOKS`; allocation sweep = failing `Allocator` [P:R5].

Alternatives: per-family error enums (`CreateError`, `SubmitError`) — precise, but `wraps` is one step and nominal,
so app code needs one wrapping variant per family; rejected for the core, open for C ABI status codes.

### 4.12 Threading

| Type | Share | Transfer | Why |
|---|---|---|---|
| `DeviceCore<B>` | yes (`unsafe impl`, internal locks / atomics) | yes | create / retire / pools from jobs |
| `Queue<B>` | no | yes | submit = `&mut`; render thread may own it |
| `CommandPool<B>`, `CommandList<B>` | no | yes | one recorder at a time, any thread (replaces C3 thread-id check, finding A5); each list owns its native allocator / `VkCommandPool` (R-G23), so lists from one pool record on different threads safely |
| `WriteSlice<T>` | no | yes (`unsafe impl`, disjoint mapped range) | parallel upload fill via `split_at` |
| `Swapchain<B>` | no | yes | present thread = queue owner |
| tokens (`Buffer`, ..) | yes (no interior mutability) | yes | binding from any thread |
| `GpuPool`, `BindlessHeap` | yes (internal lock-free free lists) | yes | streaming workers |

COM wrappers: `Com<ID3D12Device>` free-threaded → `unsafe impl Share`; `Com<ID3D12GraphicsCommandList>` →
Transfer only. Vulkan dispatchable handles follow the spec's external-sync tables. No Rhift-owned threads (C3
kept); background pipeline compile = caller-driven job with `&DeviceCore`.

### 4.13 C ABI export & Modern C++20 RAII Wrapper (G4)

`capi/` (`rhift_capi` RF2 `[lib] kind = "shared"`, `name = "rhift"`, `header = "include/rhift.h"`) = dedicated
safe-boundary package exporting `rhift.dll` + `rhift.lib` (Windows) and `librhift.so` (Linux) alongside the
compiler-generated C11 header `capi/include/rhift.h` (with `_Static_assert` on `sizeof`/`_Alignof`/`offsetof`).

- **Strongly-typed distinct handles**: every handle is a distinct 8-byte `c struct Rhift* { uint64_t raw; }`
  (compile-time distinct in both C11 and C++20) packing `[kind:4 | backend:4 | generation:24 | index:32]`
  (generation starts at 1, wraps skipping 0, never reused without bumping).
- **Size-first descriptors**: every descriptor `c struct` begins with `uint32_t size_bytes` validated against
  `sizeof(T)` at the boundary; every pointer, enum domain, alignment, and length bound is checked before touching
  core `rhift`. Never aborts or panics across the FFI boundary (`--deny-panic-from` verified in G4 hardening).
- **Generic handle tables & per-device locking**: `DeviceTable<B: Backend>` implements per-device buffer,
  texture, texture view, sampler, bind-group layout, bind group, graphics pipeline, compute pipeline, swapchain,
  command pool, command list, render/compute pass record/replay, and R-G27 cascade cleanup once generically for
  `Null`, `Vulkan`, and `D3d12` (Windows). A global `REGISTRY` mutex protects only short ~20 ns instance/device
  slot lookups and 3-state (`free`/`live`/`busy`) lifecycle transitions, while each live device owns an
  independent `AtomicShared<Mutex<DeviceTable<B>>>` with zero nested locks — concurrent threads operating on
  distinct devices (including blocking `rhift_queue_wait` / `rhift_device_wait_idle`) never serialize on each
  other (`test_per_device_concurrency` verified with native OS threads on Windows and Linux).
- **Modern C++20 RAII wrapper (`capi/include/rhift.hpp`)**: header-only wrapper over generated `rhift.h`
  compiling cleanly in both C++20 and C++23 with `-fno-exceptions` (`/EHs-c-`) and `-Wall -Wextra -Werror`
  (`/W4 /WX`). Provides move-only RAII classes (`rhift::Instance`, `Device`, `Buffer`, `Texture`, `TextureView`,
  `Sampler`, `BindGroupLayout`, `BindGroup`, `GraphicsPipeline`, `ComputePipeline`, `Swapchain`, `CommandPool`,
  `CommandList`, scoped `RenderPass` / `ComputePass`), zero-exception `[[nodiscard]] rhift::Expected<T>`,
  designated-initializer descriptors, strongly-typed bitflags, and `std::span` / `std::string_view` parameters.
- **Host gates & hardening**: `capi/tests/test_c11.c` (`-std=c11 -Wall -Wextra -Werror -pedantic`),
  `capi/tests/fuzz_capi.c` (1,000,000-iteration deterministic C ABI fuzzer across all 68 `rhift_*` entrypoints),
  `capi/tests/test_cpp.cpp` (both `-std=c++20` and `-std=c++23` with `-fno-exceptions -Wall -Wextra -Werror`),
  and `tools/check-capi-panic.py` (`cruxc check --deny-panic-from` over all 68 exported C symbols with audited
  platform allowlists `capi/panic-allowlist-{windows,linux}.txt` and `--unsafe-checks=off` matching `--release`
  library codegen, `F-040`) run in both `tools/check.ps1` and `tools/check-linux.sh` with tolerance 0 and 0 debug
  messages on Windows (D3D12 WARP + Vulkan) and Linux (Vulkan llvmpipe).
- **Crux-native Ptah / Vortex path**: root `rhift` remains a pure Crux library package with zero C ABI table
  overhead for Crux hosts (`samples/vortex_demo`, Ptah, Vortex rewrite); `capi/` is strictly opt-in for C/C++ hosts.

### 4.14 Testing + headless

- `hal::Null`: full validation, no GPU; records a call trace; ABI fuzz target; logic tests run everywhere.
- Real backends on WARP (D3D12) + lavapipe (Vulkan, Linux / WSL) in the gate; hardware on dev machines.
- `test "name" { }` declarations [P:L3]; GPU-less environments skip with reason (skip ≠ pass; needs L-3).
- Goldens: offscreen render → `readback(rect)` → PAM / PNG compare; same golden for both backends (C3 kept).
- Compile-fail fixtures: each "compile error" claim in §4 has a `tests/reject/*.agni` case with the expected code.
- Perf: microbench per hot call vs raw twin (Crux calling the bindings directly), release, checks on.
- C3 scenario port list (G3): `tests/c/gpu/{device,queue,resource,pipeline,command,present,golden,limits}.c`
  (46 cases) + `abi_test.c` + alloc sweep scenarios (`never-abort.md`).

## 5. Clients: Vortex inventory → general API

Source: `VortexRHI/public/Vortex/RHI/Device.h` (IRenderDevice, 242 lines), `Descriptors.h`, `Handles.h`;
use sites in `VortexRenderer` (counts = grep of `src/Simulation`, 2026-11-21).

| Vortex need (call / use sites) | General Rhift API |
|---|---|
| `DeviceCreateInfo` {SDL_Window, validation, GPU markers} | `InstanceDesc.debug`, `NativeWindow` from SDL3 properties (HWND / wl_surface / xcb) |
| `ConfigureSwapchain`, `BeginFrame` / `EndFrame`, `FrameAcquireResult{ok}` | `Swapchain.acquire` → linear `FrameImage`; `FrameRing.begin/end` |
| `GetLastBeginFrameFenceWaitMs`, `..AcquireWaitMs` | `Frame.stats` (fence-wait, acquire-wait ms) |
| `CreateBuffer` / `UpdateBuffer` / `DestroyBuffer` | `create_buffer(desc, placement)`, `Mapping.write` / upload ring / `queue.write_buffer`, `retire` |
| `AllocateBuffer/Image(usage)` {HostMappedSequentialWrite, AutoPreferDevice, HostMappedReadback, DedicatedDevice} (9) | `MemoryUsage` {upload, device, readback} × `Placement` {committed, dedicated, pool, placed} |
| `FlushAllocation` (non-coherent, 2) | `WriteSlice` end flushes atom-aligned ranges via its `Mapping`; ring flushes at `FrameRing.end` |
| `CreateTexture` / `CreateTextureView` / `CreateImageView` raw (7) / `CreateSampler` | `create_texture`, `create_view` (format reinterpret, mip / layer ranges), `create_sampler` (compare, aniso, LOD) |
| `CreateShaderModule` + `CreateGraphicsPipeline` / `CreatePipelineLayout` / `CreateDescriptorSetLayout` | blobs in `GraphicsDesc`; `create_layout`; typed via generated modules |
| `CreateRawVulkanGraphicsPipeline`, `GetVulkan*` accessors, raw descriptor pools / sets / `UpdateDescriptorSets` | `native()` export + ADOPT import for migration; steady state: bind groups + `BindlessHeap` |
| `DeviceLimits` (6 fields) + 12 `Supports*` bools | `AdapterInfo.limits` + `Features` capability tokens |
| bindless decor arrays (partially bound, variable count, update-after-bind, non-uniform) | `BindlessHeap` (BindlessCap), ROBUST default on |
| `GetCurrentFrameSlot` (8), `GetFrameCommandBuffer` (15), `IsFrameCommandBufferRecording` (9) | `Frame.slot`, `Frame.pool.begin()`; "is recording" = a live `CommandList` value (type, not query) |
| `SubmitImmediate(std::function)` (8) | `queue.immediate(&mut pool, fn(cl) {..})` + `wait` |
| `GetCurrentSubmissionSerial` (13) / `GetLastSubmissionSerial` (6), serial-gated releases | `Submission`, `completed()`, `retire` epochs |
| `UsesDedicatedUploadQueue` | `Device.copy: Queue?` + `wait_for`; buffers `CONCURRENT`, textures via linear release → acquire token (§4.3, R-G25) |
| `WaitIdle` (11) | `DeviceCore.wait_idle()` (fails) |
| debug-label fn pointers, `BeginDebugLabel` (30) | `cl.push_label(name)` → linear token → `cl.pop_label(move l)` |
| swapchain image / view / extent, Transition…ForColorAttachment / ForPresent / ForReadback / Restore | `FrameImage.view()/extent()`; transitions = barriers with `.present` / `.copy_src` access kinds; readback needs `SwapchainDesc.usage.copy_src` |
| `pipelineBarrier` (26) | `cl.barriers(batch)` or `graph` derivation |
| copies (copyBuffer 5, copyBufferToImage 2, copyImageToBuffer 4), clears (color 2, depth 2) | `cl.copy_*`, `cl.clear_*` (outside passes) / load-op clears |
| `beginRendering` / `endRendering`, viewport / scissor, bind pipeline / VB / IB / sets, push constants | `cl.render` → `Pass` → `Draws` (typed) |
| draw, drawIndexed, drawIndexedIndirect (2), MDI, first instance, Bresenham lines | `Draws.draw / draw_indexed / draw_indirect`; `MdiCap`, `LineRasterCap` tokens |
| writeTimestamp / resetQueryPool | `QueryPool`, `cl.timestamp`, `FrameStats.passes` |
| `RenderPassDependencies` (16 passes, topology check) | `rhift::graph` validation (+ barriers it derives) |
| test doubles `FailNext*`, `Destroyed*` counters | `Faulty<B>`, `hal::Null` trace counters |
| render thread owns device; game thread extracts | `Device<B>` is Transfer; jobs record with `&dev.core` |

V6 mapping: phase 1 = C++ `IRenderDevice` implemented on the Rhift C ABI (thin adapter, Vulkan backend, ADOPT-free);
raw Vulkan hatches served by `native()` until each cache migrates; phase 2 = `VortexRenderer` passes ported to Crux
on `rhift::graph`, one pass at a time, frame-image compare per pass (`ROADMAP.md` V6 rule).

Other clients the API is checked against (sample per class in G2 / G3): **Ptah** (T0 only, D3D12 + DComp premul,
waitable latency 1, 2 frames, in-process recovery, ADOPT inside Vortex); **viewer / editor** (dynamic layouts from
runtime reflection, many windows = many swapchains, idle = 0 presents); **compute tool** (no swapchain, compute
queue, readback, headless); **game** (frame ring, upload ring, bindless, graph).

## 6. Stress points (where Rhift pushes Crux hardest)

**Fallback rule (U6, user):** the fallbacks below are last resort only. When Crux falls short, fix the language /
compiler / std first: new need in §7 → its owning phase. A fallback is taken only if that fix is proven unfeasible
or clearly not worth it, and only after the lead writes the case (evidence, cost, what is lost) and the user
decides. Never silently take a fallback.

| # | Stress point | Features exercised | If Crux falls short |
|---|---|---|---|
| S1 | **Linear tokens at scale**: every resource, child token (view, group, bindless slot, queue transfer, label), command list, batch, frame, frame image, pending barrier is linear; scenes hold 10^5 of them | `linear`, `errdefer`, containers of linear (D120 lift), destructure-consume | fix in language first (R4-4, R4-5, R5-2); fallback (last resort): copyable handles + runtime checks (C3 safety level) |
| S2 | **Frame graph closures**: N borrowing closures stored until `execute`, in a frame arena | closures (R4d d3), `ref T` containers, arena loans (R5) | fix in language first (R4-5, R5-3); fallback (last resort): plan iteration (less ergonomic, still safe) |
| S3 | **Generic app code over ~12-assoc-type backend interface + receiver-less fns + generic wrappers**, whole renderer monomorphized × 3 backends (U2) | R4c c2-c5, generic impls, monomorphization cost (P1 / P2). **Measured at G2** (U6): compile time + code size, 3 backends × samples vs 1 backend, within P1 budgets; overrun = language / compiler problem | fix in language / compiler first (instantiation sharing, P2 backend); fallback (last resort): per-call `Gpu` enum facade (dropped by U2) |
| S4 | **Borrowed protocol objects with destructors**: `Pass`, `Draws`, `Dispatches`, `Mapping`, `FrameImage` (linear ref struct) | `ref struct` + `drop` + `from self` / `from a, b`, reborrows, field disjointness | fix in language first (R4-7, R4-13, R4-14); fallback (last resort): runtime state latches |
| S5 | **GPU layout exactness**: push / uniform / storage structs match Slang byte-for-byte; vec3 / f16 / Simd fields | H3 `@layout::gpu`, H7 `Simd` / `f16`, `static_assert`, `offset_of` | fix in language first (H3-1, H3-2); no fallback: silent GPU data corruption is not acceptable |
| S6 | **COM + Vulkan FFI volume**: ~1500 bound functions, pNext chains, out-params, struct returns, SAL contracts | R6a bind-c, H9 COM mode, H2 raw ptrs / `Uninit`, `std::dylib` | fix in tools / language first (R6a-1, H9-1, H9-2); fallback (last resort): hand-written bindings, C3-style generator scripts |
| S7 | **Typed pipelines via phantom generics** + generated reflection modules | generic structs with unused params, assoc consts, `Plain` bound | fix in language first (R4-3, R4-10, R4-11); fallback (last resort): untyped API only |
| S8 | **Share / Transfer correctness** of device internals (lock-free retire, atomics, COM thread rules) | H4 atomics, `unsafe impl Share`, R8 scoped jobs | fix in language first (H4-1, H9-4); no fallback: data races hidden behind `unsafe impl` are not acceptable |
| S9 | **Never-abort C edge over a panicking language** | panic reachability analysis, checked arithmetic APIs | fix in tools first (R6a-5); fallback (last resort): manual audit + fuzz only |
| S10 | **Perf parity with checks on**: monomorphized hot paths, no Result on record calls, inlining across modules | generics + cross-module inlining, P2 | fix in compiler first (P2); removing checks is forbidden, never a fallback |
| S11 | **Async GPU waits** (U1): awaitable fence / readback / upload / present-pacing futures, executor-free, cancel on drop, `await` in the frame loop | R9 async (`Future`, wakers, `async fn` with `fails`), `os::WaitHandle`, borrows held across `await` | fix in language first (R9-1..R9-4); fallback (last resort): blocking waits only (Principle 11 lost) |

Top 3 = S1, S2, S3 (they decide whether Crux delivers Principle 1 / 3).

## 7. Language needs (for H2-H9 / R / L design docs; each doc's step 0 reads its group)

Format: **need** — why Rhift needs it — pickup step — gap / proposal (proposals, not decisions).

### R4 generics, interfaces, closures (`generics-borrowing.md`, `r4-foundations.md`)
- R4-1 (**G1 gate**) **Receiver-less interface functions** + call through a type param (`B.create_buffer(..)`) — backend
  contract (§4.2) — R4c c2 slice 2 / c3 — [G] spec §11 shows only `self` methods; proposal: allow `fn` without
  `self` in interfaces, callable as `T.name(..)`; not object-safe (fine: never via `&I`).
- R4-2 **Bounds on associated types** (`type Device: RawDevice;`) — split backend interface per object — c5 —
  [G] spec excludes initially; workaround = one big interface (chosen); lift later = smaller interfaces.
- R4-3 (**G1 gate**) **Phantom / unused type parameters** (`Pipeline<Bind, Push, Vert>`, `VertexRange<V>`) — typed pipelines
  (S7) — c5 — [G] spec silent; proposal: unused params allowed, variance-free (no lifetimes), zero size.
- R4-4 (**G1 gate**) **Destructure-consume of a linear value in its defining module** (`let CommandList { raw, .. } = move cl;`)
  — `Batch.add`, C ABI tables (§4.3, §4.13) — R4b b5 — [G] spec lists consumers (move into fn / field / return)
  but not destructuring; proposal: destructuring in the defining module consumes.
- R4-5 (**G2 gate (frame graph)**) **Containers of `ref` values in an arena** (store N borrowing closures as `&mut FnMut(..)` in a frame arena
  list) — frame graph (S2) — c5 + d3 + R5 arena — [G] D120 / D122 reject; proposal: `ArenaList<ref T>` whose
  loans join the arena's scope (arena outlives all, reset needs no live loans).
- R4-6 **dropped by U2** (id kept). Was: generic closures (`fn<B: Backend>(d: &Device<B>)`) to collapse a per-call
  `Gpu` facade. U2 removed the facade (generic app code + one startup `match`, §4.2), so no need remains; generic
  closures stay excluded by spec §11.
- R4-7 (**G1 gate**) **Linear `ref struct` with `from` result and destructor** (`FrameImage`, `Frame`,
  `PendingBarriers`) — §4.8-§4.10 — b6 / b7 — [P]; check: spec allows linear + destructor on ref structs; need tests for `match try ..`
  binding a linear payload by move (with R4-13).
- R4-8 **Field-disjoint borrows of public fields into scoped jobs** (`&dev.core` + `&mut dev.graphics`) — §4.3 —
  b7 + R8 — [B] for locals; need tests across closures / jobs.
- R4-9 **Const generics with linear arrays** (`submit_n<const N: usize>(lists: CommandList<B>[N])`) — fixed-size
  submits without a batch object — c6 — check: array of linear is linear (spec §9); consumption of the array.
- R4-10 **`Plain` (and `Copy`) as generic bounds** (`fn Mapping.write<T: Plain>`) — mapped memory, push constants —
  c3 + H2.3 — [G] spec §15 makes `Plain` an inferred property, not a bound; proposal: compiler marker interface
  like `Copy` (D121).
- R4-11 **Associated constants in interfaces** (`const LAYOUT: LayoutDesc;`) — generated group layouts (§4.6) —
  c5 — [G] spec has associated types only; proposal: `const NAME: T;` member, value = constant expression.
- R4-12 **Compile-time field iteration** (`const fn` over `fields_of<T>()`) to derive vertex / binding layouts
  from hand-written structs — §4.6 / §4.7 alternative (a) — R4 later / §13 design — [G] spec §13 excludes
  generic reflection loops; Rhift's default does not need it (shader tool generates); proposal only.
- R4-13 (**G1 gate**) **`ref enum`**: tagged unions whose payloads borrow (`Placement.pool { pool: &GpuPool }`) or hold a
  `ref struct` (`Acquired.ready { image: FrameImage }`) — §4.5, §4.9 — b6 — [G] spec §6 allows borrowed fields
  only in `ref struct`; proposal: `ref enum` with `ref struct` storage rules, linear if any payload is linear.
- R4-14 (**G1 gate**) **Multi-source returned borrows** (`fn DeviceCore.map(self: &DeviceCore<B>, buf: &mut Buffer):
  Mapping<B> from self, buf`) — §4.5 — b6 / b7 — [G] spec §6 rejects several independent dependencies;
  proposal: `from a, b` = union of both loans (chosen by U9 / R-G30: `core.map(&mut buf)`); fallback (last
  resort, U6) = caller-built `ref struct` literal.

### L core ergonomics (`core-ergonomics.md`)
- L-1 `@embed(.., align = N)` for SPIR-V / DXIL, large blobs — §4.7 — L4 — planned [P]; check: align honoured in
  rodata, digest in cache key (shader rebuild → Crux rebuild). **G1 (`F-007`, `ugly`, TEMP WORKAROUND)**: exporting
  `@build::embed` as `pub const: Slice<u8>` or `pub fn(): Slice<u8>` fails `E0204`, forcing a `ShaderBlob` raw-pointer
  wrapper in `shaders/src/lib.agni`; needs static-lifetime `Slice<u8>` (shared with H4-2).
- L-2 Field defaults inside nested initializers and array literals of descs (`colors: &[ColorState { format }]`),
  defaults in `ref struct` descs — §4.7 — R4b b4 + L6 — check: nested `{ }` with defaults, `&[..]` temporary
  slice lifetime to end of the full call expression. **G1 (`F-004`, `ugly`, TEMP WORKAROUND)**: struct field defaults
  still fail `E0003`, forcing `WindowConfig.defaults()` + explicit fields in callers.
- L-3 **Test skip with reason** (`test "x" { if (!gpu_present()) { skip("no adapter"); } }`) — GPU tests (skip ≠
  pass, C3 gate rule) — L3 — [G] D637-D640 have pass / fail / expected panic only; proposal: `std::test::skip(reason)`
  reported as skipped by the runner + json.
- L-4 Interface default bodies for optional backend features (default `.unsupported`) — §4.2 — L7 — planned.
- L-5 Range-for + slice patterns over attachments / barriers / adapters — everywhere — L1 / L8 — planned.
- L-6 **Native flag sets** (`BufferUsage = .vertex | .copy_dst`) — every desc — L or R5 — [G] spec has C flag
  enums (§14) but no native flags type; proposal: std `Flags<E>` over a fieldless enum (needs variant-count query,
  §13) with `BitOr` (c7).
- L-7 **`const fn` + `reflect` runtime descriptors** (`VertexLayout.of<Vertex>(..)`, editor property panels over
  `reflect struct Params`) — §4.6 / §4.7 — no roadmap row (ROADMAP "`const fn` later") — [G] both in spec §13,
  unscheduled; proposal: R-phase rows "const fn v1 (struct literals, calls, `offset_of` / `size_of`)" and
  "`reflect` descriptors v1 (public fields, read + checked write)".

### H2 raw memory + unsafe (`raw-memory.md`, not written yet)
- H2-1 (**G1 gate**) `&raw mut` chains for Vulkan `pNext` + a safe `ref struct Chain` builder that borrows each link and only
  materialises pointers at the FFI call — device / feature queries — H2.0 — [P]; check: pattern compiles without
  `unsafe` outside the call.
- H2-2 (**G1 gate**) `Uninit<T>` out-params for `vkCreate*` / COM `**ppv` (`_COM_Outptr_`) — every create — H2.0 / H2.3 — [P];
  want ergonomic `Uninit<T>.new()` → `&raw mut` → `assume_init` in one unsafe block. **G1 (`F-010`, `F-018`, `minor`)**:
  `memory::zeroed<T>()` rejects C out-structs with tail padding (`E0832`, e.g. `DXGI_ADAPTER_DESC1`,
  `VkPhysicalDeviceProperties`), forcing manual zero literals or heap-zeroed `RawBuf<T>`; and non-null C out-pointer
  params (`VkDevice*?` = pointer to non-null `VkDevice_T*`) cannot take `&raw mut opt`, forcing `void*?` slot casts
  and transmutes (`F-018`). Add `memory::c_zeroed<T>()` and ergonomic `Uninit<T>` out-param support.
- H2-3 (**G1 gate**) `memory::read_from<T>` + `Plain` for pipeline-cache headers, DXBC / SPIR-V scans (C3 A1) — H2.3 — [P].
- H2-4 (**G1 gate**) **Slice from raw parts** (`unsafe Slice.from_raw(ptr, len)` / `SliceMut`) for mapped GPU memory and
  driver-returned arrays — §4.5 — H2.2 — [G] spec §15 rule list has no raw-parts view constructor; proposal: add
  with alignment + bounds obligations, `--unsafe-checks` covered.
- H2-5 (**G1 gate**) **Provenance of foreign pointers** (mapped memory, `vkGetInstanceProcAddr` results) — §4.5 — H2.0 — [G]
  clarify: a pointer returned by `extern C` carries foreign-allocation provenance (no `with_exposed_provenance`
  needed).
- H2-6 **Generic `memory::transmute<F>` checked after monomorphization** (`F-011`, G1.5, `minor`) — dynamic Vulkan
  `vkGetInstanceProcAddr` / `vkGetDeviceProcAddr` loader wrappers — H2.3 / R4c — [G] `E0831` currently rejects
  `memory::transmute<F>(p)` on an unconstrained type param `F`, forcing per-call-site transmutes at 70+ Vulkan entry
  points (partially mitigated by H9-3 `Library.load_table` for DLL exports, still needed for `gipa`/`gdpa`).

### H3 layout control (`layout-control.md`, not written yet)
- H3-1 (**G1 gate**) `@layout::gpu("std140" | "std430" | "scalar" | "hlsl_cbuffer")` on generated + hand-written structs; the
  shader tool also emits `static_assert(offset_of ..)` — S5 — H3.4 — [P]; ask: check `hlsl_cbuffer` against DXC
  reflection, std430 against spirv-reflect in H3 tests (C3 lane S had both oracles).
- H3-2 (**G1 gate**) GPU layout of `Simd` / `f16` / `bf16` fields (vec3 = size 12 align 16 in std430; `Simd<f32, 3>` CPU size
  = 16) — S5 — H3.4 + H7.0 — [G] proposal: `@layout::gpu` computes GPU rules per field and rejects a field whose
  CPU layout differs (E0841 with fix: `f32[3]` + align); math lib exposes GPU-facing `Vec3` as `c struct`.
- H3-3 Bitfields in Vulkan / D3D12 structs (`VkAccelerationStructureInstanceKHR`, C3 skipped them) — T3 ray
  tracing — H3.3 — [P].
- H3-4 (**G1 gate**) `distinct` handles with exact C ABI (`VkBuffer` = u64 non-dispatchable, `RhiftBuffer`) — bindings + C ABI
  — H3.1 — [P] (spec §15 rule 5).
- H3-5 **Imported `c enum` accepted in `c struct` fields across modules** (`F-009`, G1.4, `ugly`, TEMP WORKAROUND) —
  helper C structs wrapping bound D3D12 / Vulkan enums — H3.1 — [G] `E0609` rejects an imported `pub c enum` as a
  `c struct` field (`d3d::DXGI_FORMAT` in `d3d12_cmd.agni`), forcing raw `i32` fields + `.raw()` casts.

### H4 atomics + statics (`memory-model.md`, not written yet)
- H4-1 `Atomic<u64>` (completed serials, retire epoch), `unsafe impl Share` / `Transfer` with invariant comments for
  `DeviceCore`, COM and Vulkan wrappers — §4.12 — H4.1 / H4.2 — [P]; ask: a negative case "Transfer but not
  Share" must be expressible for `CommandList` (holds a raw pointer → neither by default → `unsafe impl Transfer`
  only). **G1 input**: `Atomic<u64>` (`fetch_add_wrapping`/`load`) and `Atomic<usize>` worked cleanly in G1 for
  Vulkan debug-utils callback counters and Win32 `WndProc` globals; G2 needs `unsafe impl Share`/`Transfer` so
  `SafeCommandList` (`Transfer`, not `Share`) and device/queue wrappers (`Share`) are statically thread-checked.
- H4-2 `static` constant tables of `extern C fn` pointers (`rhift_get_api` function table) — §4.13 — H4.3 — [P];
  check: function addresses are constant initializers, table lands in rodata, `.CRT$XC*` empty. **G1 input (`F-007`)**:
  static rodata `Slice<u8>` (from `@build::embed` and constant byte tables) is blocked by `E0204`; H4.3 should define
  static-lifetime read-only slices/views so `rhift_shaders` drops its `ShaderBlob` raw-pointer workaround.

### H5 build conditions (`build-config.md`, not written yet)
- H5-1 `@build::feature("d3d12" | "vulkan" | "null")` + `@target::os("windows")` compile whole backends out; an
  inactive backend's bindings never parsed — G-4 — H5.3 / H5.4 — [P]; G2 depends on it. **G1 (`F-005`, `F-012`, `ugly`)**:
  `@target::os` is disallowed on `module` (`E0003`) and `crux test` compiles every `.agni` file under `src/` regardless
  of gated imports, forcing per-item `@target::os` on every declaration in platform modules; also release O2
  whole-program lowering of the 48k-line `d3d12.agni` + 23k-line `win32.agni` takes ~60–90s (`F-012`), reinforcing
  whole-module gating + dead-item pruning / compile-time budgets (S3) before G2.
- H5-2 **Gated enum variants / fields** (`Picked.d3d12`, `capi::Gpu.d3d12` only with feature `d3d12`) — §4.2 —
  H5.3 — [G] spec §16 rule 5 keeps E0122; proposal (chosen by U9 / R-G28 flip): allow conditions on variants of
  closed enums, match arms of an inactive variant must be gated too (exhaustiveness per configuration). Fallback
  only if the H5 review rejects it: gated stub backend types (or one whole-enum decl per feature combination, 2^n).

### H6 codegen control
- H6-1 `@link::visibility("hidden")` for all non-API symbols in the static lib + DLL export list (C3 M0-OC6:
  static lib must export nothing) — §4.13 — H6.2 — [P].

### H7 SIMD + numerics (`simd.md`, not written yet)
- H7-1 `f16` for half vertex formats, scRGB clear values, FP16 readback compares — §4.7 / §4.9 — H7.2 — [P].
- H7-2 Math lib (`Mat4`, `Vec4` on `f32x4`) + its GPU-layout stance (H3-2) — samples, Vortex passes — H7.0 +
  ROADMAP G "Math lib" — [P]; decision needed in H7.0: which math types are `@layout::gpu`-safe. **G1 input**:
  G1 proved 40B push constants (`float4 color; float2 v0, v1, v2;` passed as `f32[10]`) match Slang DXIL + SPIR-V
  byte-for-byte with 0 pixel diff across WARP, RTX 5090 (D3D12 + Vulkan), and Mesa lavapipe; H7.0 should define
  `@layout::gpu`-safe `Vec2`/`Vec4`/`Mat4` so G2/G3 samples replace raw `f32[N]` arrays with typed GPU structs.

### H9 native interop (`native-interop.md`, not written yet)
- H9-1 (**G1 gate**) COM mode from `d3d12.h` / `dxgi1_6.h` / `dcomp.h` **C declarations** (CINTERFACE), incl. struct-returning
  methods (`GetCPUDescriptorHandleForHeapStart`, `GetDesc`, `GetAdapterLuid`: C3 found these need the hidden
  return pointer form) — G1 — H9.3 — [P]; ask: one test per struct-returning method shape. **G1 (`F-008`, `ugly`,
  TEMP WORKAROUND)**: `crux bind-c --com` succeeded on 215 COM interfaces and 745 clang-matched records, but skipped
  C structs with anonymous unions (`D3D12_RESOURCE_BARRIER`, `D3D12_TEXTURE_COPY_LOCATION`, `D3D12_ROOT_PARAMETER`,
  `D3D12_CLEAR_VALUE`) and widened their method params to `(const void*)?`; bind-c needs anonymous-union synthesis
  before G2 drops the manual structs in `d3d12_cmd.agni`.
- H9-2 (**G1 gate**) **SAL annotations → pointer contracts** (`_In_reads_(n)`, `_Out_writes_`, `_COM_Outptr_`, `_In_opt_`) so
  the binding tool emits nullability + length obligations — S6 — H9.0 / R6a header tool — [G] spec §14 import keeps
  non-null annotations as obligations but does not mention SAL; proposal: SAL + Vulkan `len` / `optional` (vk.xml)
  as binding-overlay inputs.
- H9-3 (**G1 gate**) **Library + symbols bundle**: `Symbol<F>` borrows its `Library` (spec §14), so a table of `Symbol`s cannot
  sit next to the `Library` in one owned struct — G1 — H9.2 — [G] gap partly exists: spec §14 already lets the
  caller copy the raw fn pointer out of a `Symbol` (unsafe, caller obligation), so an owned `{ lib, table of raw
  extern fn ptrs }` works today with one unsafe invariant; proposal for the safe form:
  `Library.load_table<T: c struct of fn ptrs>(): Loaded<T> fails` owning both, table access `&T` from the owner.
- H9-4 Per-interface thread-safety in COM mode output (`ID3D12Device` Share, command lists Transfer) — §4.12 —
  H9.3 — [G] proposal: binding config lists Share / Transfer per interface, emitted as `unsafe impl` with the SDK
  doc citation as invariant comment.
- H9-5 **Unify identical `extern C fn` declarations across modules (or `std::ffi` C `malloc`/`free`)** (`F-006`, G1.2,
  `ugly`) — freeing C-library-allocated buffers such as `libxcb` replies — H9 / R6a — [G] declaring `extern C fn free`
  fails `E0611` against `std::sys::posix`, forcing a `dylib` lookup for `free`.

### R5 allocation + collections
- R5-1 (**G1 gate**) `Allocator` interface for all CPU-side metadata + fault-injecting allocator for sweeps — §4.5 / §4.11 —
  R5 allocator core (lane B) — [P].
- R5-2 **`Store<T>` / `Handle<T>`** (spec §6 Handles) for C ABI tables + `ResourceTable` — §4.4 / §4.13 — R5 —
  [G] specified but on no roadmap row; proposal: R5 row "checked handle store" with generation-exhaustion tests.
- R5-3 (**G1 gate**) Arena with `create` returning arena-tied loans, reset only without live loans — frame arena, graph —
  R5 — [P].
- R5-4 (**G1 gate**) `ArrayList<T>` with explicit allocator + `reserve`, no growth on hot paths (record chunks) — §4.8 — R5 — [P].

### R6a OS layer + C interop
- R6a-1 (**G1 gate**) `crux bind-c` on `vulkan_core.h` + `vulkan_win32.h` / `vulkan_xcb.h` / `vulkan_wayland.h`, xcb, Win32
  subset; cached per SDK — G1 — R6a C header import tool — [P]; ask: overlay file for vk.xml facts (H9-2). **G1
  (`F-003`, `minor`)**: Linux CMake / `bind-c` should also probe versioned `libclang-23.so.23` when the unversioned
  `-dev` symlink is absent.
- R6a-2 (**G1 gate**) C callbacks with context (`VkDebugUtilsMessengerCallbackEXT` + `pUserData`, D3D12 InfoQueue1 callback,
  Win32 `WndProc` for samples) — G1 — R6a C interop M3 — [P] (spec §14 callback contracts).
- R6a-3 (**G1 gate**) `os::WaitHandle` (Win32 HANDLE / fd) for the waitable swapchain + host loops — §4.9 — R6a — [G] no OS
  handle type planned; proposal: owned `WaitHandle` with `wait(timeout)`.
- R6a-4 Process spawn + SHA-256 + file atomic rename for the shader tool port and pipeline cache — §4.7 — R6a /
  R7 — [P].
- R6a-5 **Panic reachability gate** for `export C` entries (`crux check --deny-panic-from rhift::capi`): lists
  P-codes reachable from each export — S9 — R6 "Embeddable libraries" — [G] proposal: call-graph query over
  checked-op sites; allowlist with reasons (C3 `never-abort-allow.txt` pattern).
- R6a-6 **Package-CLI library ergonomics** (`F-001`, `F-002`, G1.0, `minor`) — allow `tests/*.agni` integration tests to
  import the root package by package name (`import rhift;`), and make `crux build` succeed on library packages
  (`entry = "src/lib.agni"`) without requiring `fn main()` — R6 package CLI — [G].

### R8 concurrency
- R8-1 Scoped jobs borrowing `&DeviceCore` + per-job `CommandPool` — §4.3 — R8 — [P].
- R8-2 Mutex + lock-free MPSC for retire queue / pools — §4.12 — R8 — [P].
- R8-3 `MainThread<T>` for window-thread-bound host objects in samples (Win32 message loop) — samples — R8 — [P].
- R8-4 Blocking fence waits on worker threads (the Principle 11 fallback); async form = R9 group — §4.3 — R8 —
  [P].
- R8-5 **Scoped job returns a linear value** (`let h = s.spawn(fn(): CommandList<B> { .. }); batch.add(move
  h.join());`) — jobs that begin their own lists (§4.3) — R8 — [G] spec §12 scoped jobs cover borrows, not linear
  results; proposal: linear join handle (dropping it unjoined = E0208), `join` moves the result out.

### R9 async (owning doc = R9 design gate, ROADMAP R9 "Async I/O design")
- R9-1 **`async fn` with `fails` + `try await`, borrows held across `await`** (`async fn frame_loop<B>(dev: &mut
  Device<B>, ..)`, `try await core.done(s)`) — Principle 11, §4.3 / §4.5 / §4.9 — R9 async design — [P] spec §12
  (operation values, loans kept to completion); check: generic `async fn` over `B: Backend`, loans on
  `&DeviceCore` / `&mut Swapchain` through a suspended operation.
- R9-2 **Awaitable leaf futures without executor dependency** (`FenceWait`, `PresentWait`: hand-written leaf
  operation = poll + waker registration on a native wake source, `os::WaitHandle` / fd) — §4.3 / §4.9 — R9 async
  design — [G] spec §12 defines `async fn` operations and library executors but no interface for a library-written
  leaf operation or waker; proposal: std leaf-operation interface (poll, waker) + reactor hook for native handles
  (IOCP / epoll / eventfd), so any executor drives Rhift futures and Rhift links no executor.
- R9-3 **Safe cancel on drop** (dropping a pending `FenceWait` / `read_back` deregisters its waker synchronously;
  GPU work unaffected, staging retired by epoch) — §4.3 / §4.5 — R9 cancellation design — [G] spec §12 leaves the
  cancellation representation to the R9 gate; proposal: drop of a not-completed leaf operation = synchronous
  destructor (no async drop), test: drop at every poll state under ASan / TSan.
- R9-4 **`await` in the frame loop** (one long-lived task per window: `await swap.ready()` each frame, no
  allocation per await, rule 11a) — §4.9 — R9 async design — [P] spec §12 (task-frame storage proof pending);
  check: task frame allocated once, steady-state frame loop allocation-free, async entry / executor startup rule
  (spec §2: async entry points = later extension).

G1 gate = needed before G1 starts (G1 = raw bindings + triangle, §9): R4-1, R4-3, R4-4, R4-7, R4-13, R4-14,
H2-1..H2-5, H3-1, H3-2, H3-4, H9-1, H9-2, H9-3, R6a-1, R6a-2, R6a-3, R5-1, R5-3, R5-4 (23: 11 [G], 12 [P]). G2 gate (frame graph): R4-5.

Counts: R4 14 (R4-6 dropped by U2: 13 live) · L 7 · H2 6 · H3 5 · H4 2 · H5 2 · H6 1 · H7 2 · H9 5 · R5 4 · R6a 6 ·
R8 5 · R9 4 = **63** ids, **62** live (gaps [G]: 30 live, +4 added from G1 friction `F-001..F-028` in `docs/crux-friction.md`; G1 gate 23, G2 gate 1).

## 8. C3 choices kept / rejected + why

| C3 choice (`REQ` / docs) | Verdict | Why |
|---|---|---|
| D3D12 + Vulkan 1.3 only; no D3D11 / GL / WebGPU; Metal-ready concepts | kept | both needed on Windows; WARP covers fallback; no web / GL target |
| Per-feature bits, tiers = bundles, missing → open fails naming it | kept + extended | capability tokens make the check static (§4.1) |
| C ABI is the only API | rejected (as primary) | Crux API is primary (types carry protocols); C ABI = G4 layer over it |
| `{index, generation}` checked handles everywhere | rejected in Crux API, kept at C ABI | linear tokens are statically valid; C callers still need runtime checks |
| Switch dispatch, no fn-pointer table | rejected (U2) | generic app code + one startup `match`; enum switch only at the C ABI / editor edge |
| Size-first descs, append-only enums | kept at C ABI only | Crux descs use field defaults (source-level growth, no ABI) |
| Serial-keyed deferred destruction | kept + epoch rule | covers retire-before-submit safely (§4.4) |
| Explicit batched barriers, sync2 / enhanced + legacy, split barriers | kept | mechanism; split = linear pending token |
| "No render graph" non-goal | rejected | optional `rhift::graph`; Vortex + editors need it; flexes closures |
| Memory strategy per device (COMMITTED / SUBALLOC) | changed | per-call `Placement` (allocation visible, rule 11a) |
| OffsetAllocator port + guards 1-5 (VMA heuristics audit, validator, A/B, soak) | kept | algorithm + guards are language-independent |
| Slang + offline RQ-13 tool, lock file, reflection checks | kept | Slang = only shader source language (U5 / R-G26); generated output = Crux modules (with `size_of` / `offset_of` asserts) + C header; tool port to Crux = R-G8 |
| Generated host code for C / C++ / C3 | changed | Crux (typed level) + C (ABI) |
| Never-abort in every build | kept at C edge | Crux API panics on contract violation (Crux semantics), C ABI never |
| Runtime thread-id check per command list | rejected | `Transfer` / not `Share` (static); C ABI keeps a check |
| Externally synchronized queue submit | kept, enforced | `&mut Queue` |
| No Rhift-owned threads | kept | Ptah B8 idle budget |
| Device lost latch + reopen recovery, close-after-lost leak-free | kept | close consumes `Device`, stores free all |
| Pipeline cache: size cap, header + SHA-256 before driver, atomic write | kept | drivers crash on bad blobs |
| ABI fuzz 1e6 on NONE, alloc-failure sweep | kept | via `hal::Null` + failing `Allocator` |
| ≤ 5% CPU over raw twin, checks on | kept | G-3 |
| D3D viewport convention (Vulkan negative height) | kept | proven in C3 VK-1.8 golden |
| Resources start undefined, DISCARD flag | kept | matches both APIs |
| One-shot command list consumed by submit | kept as linear | compile error instead of DEAD state |
| Backend on instance, two instances for two backends | kept | `Instance<B>` generic |
| DComp composition swapchain, premul, waitable latency | kept | Ptah requirement |
| Own PAL (`src/pal`) | rejected | Crux std (R6a) + C interop |
| Python binding generators from vk.xml / headers | rejected | `crux bind-c` + COM mode + overlay (R6a-1, H9-2) |
| Prototype mode, review deferred to H phase | rejected | Crux crew pipeline: reviewer per step |
| Ptah policy (one shared layout, 4096 ring, fixed transition table) as core | kept out of core | profile values, tested as a sample |

## 9. G1-G4 step outline (each step < 1 h or sliced; checks per step)

Readiness (ROADMAP G): G1 needs R6a C interop + header import, H2, H3, H9 COM / dylib / varargs, generics +
closures + owned text (exact list = §7 "G1 gate" tags); H4 + H7 before G2; R4-5 before G2.8. Each step logs friction → `docs/friction-log.md` (Crux repo) and updates
§7 here.

**G1 Crux calls Vulkan + D3D12 directly (no Rhift abstraction yet): window + triangle, Windows + Linux**
- G1.0 Repo skeleton: Crux package `rhift` (manifest, `src/`, `tests/`, gate script), C3 stays in `reference/`.
  Check: `crux build` + `crux test` empty suite green Win + Linux (WSL).
- G1.1 Bindings: `crux bind-c` → `bindings/vulkan` (+ win32 / xcb surface headers), COM mode → `bindings/d3d12`,
  `dxgi`; lock file; layout tests vs clang (`size_of` / `offset_of` asserts generated). Check: binding layout tests
  green; regen byte-identical.
- G1.2 Sample window helpers (Win32 `WndProc` callback, xcb) in `samples/common` (not Rhift). Check: window opens,
  closes, resize events, Win + Linux (WSLg).
- G1.3 Shaders: triangle.slang → DXIL + SPIR-V by pinned slangc / dxc (hash-checked, C3 pins reused as data);
  `@embed`. Check: blobs hash-locked; spirv-val clean.
- G1.4 D3D12 triangle: device (WARP + hw), queue, fence, swapchain (HWND flip), root sig, PSO, draw, present;
  offscreen + readback golden. Check: golden PAM matches C3 triangle golden (tolerance 0); debug layer clean;
  user sees window.
- G1.5 Vulkan triangle Win + Linux: instance (dylib loader), device, dynamic rendering, sync2, swapchain (Win32 /
  xcb), golden. Check: same golden as G1.4 on hw + lavapipe; validation + sync validation clean.
- G1.6 G1 review: friction log → §7 update + H4 / H7 design-doc inputs. Check: reviewer PASS; user play-test
  (window + triangle on both backends, both OSes).

**G2 Rhift core in Crux (device, resources, frames, recording, swapchain, bindings, pipelines, graph v1)**
- G2.1 `hal::Backend` interface + `hal::Null` + core `Instance` / `Device` / features / tokens + `rhift.pick` /
  `run<B>` startup dispatch (U2). Check: Null suite; compile-fail fixtures for token misuse (E0208, E0202);
  **S3 measurement** (U6): compile time + code size of 3 backends × samples vs 1 backend, recorded per G2 step,
  within P1 budgets (overrun = language / compiler issue filed in §7, not a facade).
- G2.2 Queues, serials, epochs, retire, child pins, close. Check: retire-before-submit test, parent-retired-first
  pin tests + reject fixtures (§4.4 Verification), close-after-lost leak-free (debug layer live-object report 0).
- G2.3 Memory: placements, OffsetAllocator port (+ fuzz 1e6, parity trace vs C++ OffsetAllocator), upload ring,
  `WriteSlice`. Check: allocator fuzz, alloc sweep (failing `Allocator`), budget query.
- G2.4 Textures, views, samplers, layouts, bind groups (typed + dynamic), pipelines, pipeline cache. Check:
  security fixtures (truncated / oversize / bad-magic cache), layout mismatch → compile error (typed) / `.invalid`
  (dynamic).
- G2.5 Recording: `Pass`, `Draws`, barriers, labels, queries, immediate. Check: textured golden both backends;
  rejection fixtures (nested pass, wrong push type).
- G2.6 Swapchain + frame ring (HWND flip, DComp, Vulkan Win32 / xcb / Wayland), present modes, waitable, resize,
  occlusion. Check: present suite (C3 `present.c` scenarios), 0 presents when idle, `skip` + error-exit backstop
  (acquire → fail → re-acquire / destroy) clean under Vulkan sync validation.
- G2.7 Shader tool: generated Crux modules (typed level) + port decision R-G8. Check: two runs byte-identical,
  off-layout binding → build red, generated `static_assert`s compile.
- G2.8 `rhift::graph` v1 (closure form if R4-5 landed, else plan form) + `Validated<B>` + `Faulty<B>`. Check:
  Vortex-shaped 16-pass topology test, barrier set == hand-written twin, hazard tracker catches planted bugs.
- G2.9 Phase end: conformance suite both backends, validation + GBV clean, microbench vs raw twin ≤ 5%, S3
  compile-time + code-size table (3 vs 1 backend) within P1 budgets, async waits (`done`, `read_back`, `ready`)
  vs blocking twins when R9 landed, security review (pipeline cache, blobs). Check: reviewer high + gates.

**G3 Parity with C3 samples + scenarios**
- G3.1 Port C3 scenarios (46 GPU cases + `abi_test` + sweep scenarios) as Crux tests. Check: all pass on WARP +
  lavapipe + hw.
- G3.2 Frame-image compare vs C3 goldens (triangle, textured, present). Check: identical goldens.
- G3.3 Perf vs C3 build (tag `c3-final` built in scratch): CPU frame time, startup (Ptah B1-B6 floors), idle (B8).
  Check: no regression beyond noise (paired A/B, memory `shared-bench-host`).
- G3.4 T1 sample (depth, MSAA, compute dispatch, indirect) as the Vortex-shaped scene. Check: golden + perf row.

**G4 C ABI export + package publish**
- G4.1 `rhift::capi`: handle tables, size-first descs, status codes, function table, generated `rhift.h` + ABI
  manifest. Check: C11 + C++ host link tests, ABI manifest diff gate.
- G4.2 Fuzz every entry 1e6 (Null + WARP), panic reachability gate (R6a-5) empty allowlist. Check: fuzz clean,
  gate green; security review (ABI input).
- G4.3 ADOPT + native export (Vulkan + D3D12). Check: host-device sample renders through Rhift without Rhift
  releasing host objects.
- G4.4 Ptah-profile + Vortex-adapter smoke (C++ `IRenderDevice` subset on the C ABI, triangle + textured).
  Check: smoke golden; Vortex not modified in its repo (adapter lives in Rhift `samples/`).
- G4.5 Publish Rhift Crux package (manifest, version 0.1.0, docs). Check: fresh project depends on it, builds,
  renders the triangle; user sign-off.

## 10. Open questions / decisions for user review (default taken = first option)

- **R-G1** *Superseded by U2* (generic app code + one startup `match`, `Gpu` enum only at C ABI / editor level).
  Draft text: generic `Device<B>` + `Gpu` enum facade + generic wrappers (default) · enum only (C3) · `&Backend` dyn.
- **R-G2** Resource ownership: linear owner tokens + device stores + explicit `retire` (default) · owners with
  `drop` + `AtomicShared` device pointer · copyable handles + destroy (C3).
- **R-G3** GPU-deferred retire by recording epochs (default) · retire only after N frames (simpler, coarse) ·
  per-resource last-use serial tracking (precise, per-use cost).
- **R-G4** Errors: one `GpuError` for device calls, present status as value, Crux-side contract violations panic,
  C ABI never panics (default) · per-family error enums · no panics anywhere (every check `fails`).
- **R-G5** Pass recording: `ref struct Pass` + destructor (default) · closure-scoped passes.
- **R-G6** Frame graph: optional `rhift::graph` in the Rhift package, closure form if R4-5 lands else plan form
  (default) · separate package · no graph (C3).
- **R-G7** Binding layouts: generated Crux modules from Slang reflection (typed) + dynamic level (default) ·
  dynamic only · compile-time struct reflection (needs R4-12).
- **R-G8** Shader tool: G1 uses pinned slangc / dxc via a small script; RQ-13 tool rewritten in Crux at G2.7 as
  dogfood, Python C3 tool = byte-identical oracle during the port (default) · keep Python tool permanently.
- **R-G9** Memory: per-call `Placement` + device default for terse code; own OffsetAllocator (default) · VMA /
  D3D12MA via C.
- **R-G10** Threading: `Device` public field split (`core` Share, queues exclusive) (default) · queues as separate
  owned values · internal queue locks.
- **R-G11** Features: capability tokens on top of the per-feature bit mask (default) · bitmask + runtime checks.
- **R-G12** C ABI: fresh `rhift.h` v1 designed in G4 (no C3 ABI compat; no consumer shipped on C3) (default) ·
  keep C3 `rhift.h` shapes.
- **R-G13** Platforms for G1: Windows (D3D12 + Vulkan) + Linux via WSL (Vulkan, xcb window, lavapipe) (default);
  Wayland at G2.6 · Wayland in G1 too.
- **R-G14** macOS: out of G1-G4 (MoltenVK later; native Metal per C3 RQ-OC10 trigger) (default).
- **R-G15** Repo layout per §3 (default).
- **R-G16** Hazard tracking: `Validated<B>` wrapper in dev builds only, zero code in release (default) · built
  into core behind a flag.
- **R-G17** Typed pipelines with phantom params, dynamic `Dyn` escape for tools (default) · untyped only.
- **R-G18** Perf bar ≤ 5% CPU per hot call vs raw twin, release, checks on (default, C3 kept) · other number.
- **R-G19** Device lost: latch `.device_lost`, recovery = close + reopen, tokens `abandon` (default).
- **R-G20** Hot paths: record calls infallible, faults reported at submit (default) · every call `fails`.
- **R-G21** Windows in samples: own minimal Win32 / xcb helpers in `samples/common` (default) · SDL3 via C interop
  (matches Vortex, adds a C dependency).
- **R-G22** Language gaps marked [G]: lead files each as an input to the named design doc's step 0; none is
  built for Rhift's sake without that doc's own review (default).
- **R-G23** Native list model: each `CommandList` owns its allocator / `VkCommandPool`, `CommandPool` = serial-gated
  recycler (default, C3 VK-1.8) · one native pool per `CommandPool` (lists then not `Transfer`-safe) · per-thread
  pools owned by Rhift (hidden thread policy).
- **R-G24** Descriptors: Vulkan `VkDescriptorSet` pools + push descriptors for small per-draw groups; D3D12 one
  shader-visible resource + sampler heap, static region + serial-gated ring (default) · `VK_EXT_descriptor_buffer`
  as primary (less support: lavapipe / MoltenVK gaps) · bindless-only model (no groups).
- **R-G25** Queue ownership: buffers `CONCURRENT`, textures `EXCLUSIVE` + linear release → acquire token, D3D12
  release = barrier to `COMMON` (default) · everything `CONCURRENT` (simple; texture compression loss) · explicit
  ownership barriers without tokens (forgettable half).
- **R-G26** Shader language: Slang only for the typed level + generated modules; dynamic level accepts any
  DXIL / SPIR-V blob with runtime reflection data (default) · Slang only everywhere · also HLSL / GLSL sources in
  the shader tool.
- **R-G27** Derived objects (views, groups, bindless slots, transfer tokens): linear child tokens pinning parents,
  parent destroy waits for pins 0 + epoch (default) · views as `ref struct` borrows · texture-owned views via
  `&Texture` + pins for groups only.
- **R-G28** *Flipped by U9: gated enum variants via H5-2 (stubs only if the H5 review rejects it).* Draft text:
  backend gating: whole-module `@build::feature` + stub backend types keep `Gpu` variants (default) · one
  whole-enum decl per feature combination · wait for gated variants (H5-2).
- **R-G29** Present: `submit_present(cl, image)` + `skip(image)` + swapchain `held` backstop on error exits
  (default) · `submit(cl, signal: &image)` then `present(image)` (two calls, same tokens) · present semaphores
  exposed to apps.
- **R-G30** *Flipped by U9: `core.map(&mut buf)` via multi-source `from` (R4-14), ring flush kept.* Draft text:
  mapping: caller-built `Mapping { core, buf }` ref struct + ring flush at `FrameRing.end` (default) ·
  `core.map(&mut buf)` after multi-source `from` (R4-14) · persistent-mapped raw pointer API (unsafe).
- **R-G31** Labels: linear push / pop token pair (default) · `ref struct` wrapping the list (`lbl.cl.draw(..)`) ·
  closure-scoped `cl.labelled(name, fn(cl) {..})`.

## 11. User decisions (walkthrough 2026-11-21)

- **U1 Principle 11 async (accepted):** GPU waits are awaitable: fences, `wait`, readback, uploads, present pacing
  (`let data = await buf.read_back(q)`); blocking form kept as fallback. Adds R9 language needs (async fence
  futures, executor-free poll, cancel). To apply across §2, §4.3, §4.5, §4.9, §7 R9 group.
- **U2 Backend dispatch = option C (accepted):** app code generic over `B: Backend`, one runtime `match` at startup
  (`rhift.pick(.auto)` → `run<B>(&dev)`); zero per-call dispatch. Per-call `Gpu` enum facade (~150 forwarders, R4-6
  generator) dropped from core; `Gpu` enum / dyn only at C ABI (G4) + dynamic editor level. Stress: big generic call
  graphs, monomorphization × 3 backends, compile time + code size measured (G2 perf check). Rewrite §4.2, R-G for
  dispatch.
- **U3 Frame graph (R-G6 accepted):** keep optional `rhift::graph`.
- **U4 C3 table (§8) accepted as is**, except row "Switch dispatch" -> rejected (U2: generic app code + one startup dispatch).
- **U5 Shaders = Slang only (user: mature).** No Crux shading phase; R-G on Slang as sole shader language = accepted.
- **U6 Stress points (§6) accepted + S11 async GPU waits (U1) + S3 measured at G2** (compile time + code size, 3 backends
  × samples vs 1 backend, within P1 budgets; overrun = language problem). **Fallback rule (user):** fallbacks in §6 are
  last resort only. When Crux falls short, fix the language / compiler / std first (new need in §7 -> owning phase).
  Fallback only if the fix is proven unfeasible or clearly not worth it: lead writes the case (evidence, cost, what
  is lost) and the user decides. Never silently take a fallback.
- **U7 Batch 1:** R-G1 superseded by U2. R-G2, R-G3, R-G4, R-G8 defaults accepted. R-G5 default + closure-scoped pass form
  in `rhift::graph`. R-G6 = U3. R-G7 default + compile-time `offset_of` / `size_of` asserts vs reflection data in the
  generated modules (mismatch = compile error; Slang = source of truth).
- **U8 Batch 2:** R-G9..R-G16 defaults accepted. R-G13 note: WSL Linux = lavapipe (software) -> G1 proves Linux
  correctness only; real-GPU Linux perf waits for a native Linux host.
- **U9 Batch 3:** R-G17..R-G24 defaults accepted. R-G22 tightened by U6 (gaps fixed in the language; Rhift workaround
  only with a written case + user OK). **R-G28 flipped:** gated enum variants via H5-2 language fix (stubs only if the
  H5 review rejects it). **R-G30 flipped:** multi-source `from` (R4-14) -> `core.map(&mut buf)`; ring flush at
  `FrameRing.end` kept either way.
- **U10 Batch 4:** R-G25, R-G26, R-G27, R-G29 defaults accepted; R-G31 default + optional closure-scoped label helper
  after R4d. All R-G1..R-G31 decided.

## 12. Measured Benchmarks (G2/G4, `tools/bench.py`, Crux `e5176310`)

Reproducible via `python -I tools/bench.py` (Windows) and `python3 -I tools/bench.py` (WSL Linux) in `--release`
mode with Crux runtime checks enabled (design §4.14 / §6 S3 / §6 S10 / G-3 ≤ 5% bar).

### 12.1 Hot-path CPU draw recording (`RenderPass.draw` vs raw `Backend.cmd_draw` twin)

Median of 5 rounds (after 1 warmup round), `DebugLevel.off`, `--release` (checks on):

| Platform | Backend | Draws / round | Rhift `RenderPass.draw` | Raw `Backend.cmd_draw` | Delta | Overhead |
|---|---|---:|---:|---:|---:|---:|
| Windows (RTX 5090) | `Null` | 500,000 | 0.03 ns/draw | 0.03 ns/draw | +0.00 ns | +0.00% |
| Windows (RTX 5090) | `Vulkan` | 20,000 | 14.84 ns/draw | 15.34 ns/draw | -0.50 ns | -3.29% |
| Windows (RTX 5090) | `D3d12` | 20,000 | 6.39 ns/draw | 6.20 ns/draw | +0.20 ns | +3.23% |
| Linux WSL (lavapipe) | `Null` | 500,000 | 0.02 ns/draw | 0.02 ns/draw | +0.00 ns | +0.03% |
| Linux WSL (lavapipe) | `Vulkan` | 20,000 | 12.68 ns/draw | 12.68 ns/draw | +0.00 ns | +0.02% |

All backends clear the ≤ 5% G-3 overhead target with checks enabled.

### 12.2 S3 monomorphization cost (multi-backend generic app vs 1-backend)

Clean cold `--release --offline` builds of an identical generic `run_generic_renderer<B: Backend>()` using
`Instance<B>`, `Device<B>`, `FrameGraph`, `CommandPool<B>`, `RenderPass<B>`, textures/buffers/pipelines, and
readback:

| Platform | Configuration | Cold `--release` compile | Binary size | Ratio vs 1 backend |
|---|---|---:|---:|---|
| Windows | 1 backend (`Vulkan`) | 1.93 s | 296.5 KiB (303,616 B) | 1.00× / 1.00× |
| Windows | 3 backends (`Null` + `Vulkan` + `D3d12`) | 3.10 s | 445.5 KiB (456,192 B) | 1.61× compile / 1.50× size |
| Linux WSL | 1 backend (`Vulkan`) | 5.70 s | 176.6 KiB (180,832 B) | 1.00× / 1.00× |
| Linux WSL | 2 backends (`Null` + `Vulkan`) | 5.45 s | 232.1 KiB (237,624 B) | 0.96× compile / 1.31× size |

Result: U2 static monomorphization adds ~1.5× binary size and ~1.6× cold compile time for 3 backends on Windows
(~445 KiB total), well within budget — no runtime enum facade needed in core.
