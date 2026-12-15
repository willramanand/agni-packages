# Veyl Engine Design (G0): Crux-Native UI Engine

Status: **ACCEPTED by user 2026-11-25** (decisions **D1–D10** approved; C3 veneer dropped in D3 — C11 ground truth +
C++17 + Crux veneers first). P1 implementation unlocked.

**Mission:** A general-purpose, native desktop UI engine and language-agnostic framework reachable from any host
language through a versioned C ABI (proven first in **C**, **C++17**, and **Crux**; extensible to C#, Rust, Python,
Zig). Desktop applications are first-class; the same engine also covers **Vortex** (game HUD, menus, editor panels) and
**VeryaOS** (Wayland shell, chrome, system apps).

**Core principles:**
1. **Custom modern UIs without fighting the toolkit** — engine-drawn controls (F15), first-class design tokens,
   materials (backdrop blur/saturate + fallback), blend layers, transitions, analytic paths, and crisp native text.
2. **Smooth, ergonomic DX** — Razor-flavored `.uix` markup, static reactivity, hot reload, source-mapped diagnostics,
   and clean typed host veneers (generated from component metadata) plus an ergonomic direct Crux API.
3. **Native performance & low footprint** — retained SoA data layout, fine-grained dirty propagation, zero per-frame
   FFI, zero idle wakes, GPU-first rendering on Rhift, measured against C3 (tag `c3-final`) baselines.
4. **Language agnostic at the boundary** — one versioned C ABI (`veyl_get_api`), C11 header as ground truth, never-abort
   at the C edge, zero Crux runtime types leaking across the boundary.

**Binding framework specs (unchanged unless revised in §8):**
- `docs/architecture/framework-direction.md` (decisions F1–F17)
- `docs/framework-contract-draft.md` (ABI negotiation, ownership, store, transactions, VM validation, keyed patches,
  reload, budgets)
- `docs/architecture/framework-language.md` (`.uix` grammar, expression language, CSS subset, tokens)
- `docs/architecture/framework-bundle.md` (`.uib` binary container, sections, expression ISA, load caps)
- `docs/architecture/framework-abi.md` (framework provider ABI, slots, events, list models, reload, metadata JSON)
- `docs/architecture/accessibility.md` (F16 engine-owned tree, `a11y-dump/1`, semantic action path)
- Archived C3 reference: git tag `c3-final` (behaviors, workbench scenarios, results JSON, perf baselines —
  live baseline copy at `docs/prototype-idle-baseline.json`).

**Feature legend in paper code & tables:**
- **[B]** Built in Crux today (`cruxc 0.4.1-prototype` at `C:/repos/cairn/.claude/worktrees/__KEEP_VEYL_CC__/build-release/cruxc.exe`)
- **[P:x]** Specified in `C:/repos/cairn/docs/Crux_Language_Spec.md`, in flight for Cairn phase `x` (logged in
  `docs/crux-friction.md`, worked around temporarily with `// TEMP WORKAROUND P-0NN`)
- **[G]** Gap not yet covered by Crux spec/roadmap (proposal in §7; fallback rule applies: fix in Crux first, fallback
  only with written evidence + user approval).

---

## 1. Architectural Shift: Why Replace GPUI's Immediate-Rebuild Core

In the C3 prototype, Veyl ported Zed GPUI's immediate-mode element rebuild model (`Frame.add` rebuilding the element
tree every frame, `Entity<T>` lease registries, and `ViewCache` trying to replay cached quads). That created severe
structural friction once the binding framework (F1–F17) was added:

1. **Double tree:** The reactive `.uix` runtime already maintains a retained mounted component/site tree with static
   dependency graphs (F5). Feeding it into an immediate-mode GPUI tree forced rebuilding elements every frame and then
   bolting on `CacheKey` / `CacheRecord` / `PathTable` to recover retention.
2. **Memory & traffic explosion:** In C3, `NodeData` grew to **53,136 B/node** (6.4–8.4 GB for 100k nodes before 1.5H2
   slimming, still ~2.6–4.5 KB/node after) and `Scene` held fixed 132 B `Quad[8192]` arrays + 1 MiB/line staging buffers
   (tag `c3-final` `docs/architecture/node-storage.md`, `scene-capacity.md`).
3. **FFI & dependency bloat:** C3 linked 7 native DLLs (wgpu, Taffy, Lyon/path, resvg, icu_segmenter, AccessKit,
   image), paying **531 ms** startup and **375–450 MiB** private memory at idle (`prototype-memory-stages.json`,
   `prototype-idle-baseline.json`).

**Proposed Crux-native core (Decision D5):** Replace GPUI's immediate-mode element rebuild with a **Retained
Data-Oriented UI Tree (`NodeStore`)** backed by hot/cold Structure-of-Arrays (SoA) generational slot tables and
four-level fine-grained dirty propagation (`STYLE`, `LAYOUT`, `PAINT`, `A11Y`), while **keeping every proven GPUI
subsystem that actually earns its keep**:
- **Keep:** GPUI-grade text editing & IME (F17), keymaps/contexts/actions/focus scopes, hit-test & pointer capture,
  SDF rounded rects & borders, Levien analytic shadows, winding-number path tiles (Slug / GPUI #66809), dual-filter
  backdrop blur materials (`engine-materials.md`), W3C blend-mode layers (`blend-layers.md`), and F16 engine-owned
  accessibility.
- **Replace:** Immediate per-frame element tree rebuild, `AnyView`/`ViewCache`, `Entity<T>` lease soup, Rust Taffy
  FFI, `wgpu` renderer, and fixed-size inline node/scene arrays.

```
Hosts (C / C++17 / Crux / future C# / Rust / Zig)           Direct Crux Apps & Tools
  │ generated typed veneers (F7, F14)                          │ safe Crux API
  ▼                                                            ▼
C ABI boundary (veyl_get_api: ENGINE + FRAMEWORK + DEBUG)  ──► veyl::framework (bundle .uib, VM, store, DAG, keyed patches)
                                                               │ mutates retained nodes directly (zero double tree)
                                                               ▼
                                                           veyl::core (App, Windows, EventLoop, Timers, NodeStore SoA)
                                                            ├── veyl::layout  (Crux-native Flex + Grid, 2-slot cache)
                                                            ├── veyl::text    (TextBackend: DirectWrite COM -> portable F15)
                                                            ├── veyl::input   (Keymaps, Contexts, Actions, Focus, HitTest, IME)
                                                            ├── veyl::a11y    (Portable tree, a11y-dump/1 -> UIA / AT-SPI)
                                                            └── veyl::render  (RenderBackend: NullRenderer | RhiftRenderer<B>)
                                                                                  └── Rhift (D3D12+DComp / Vulkan / Null)
```

---

## 2. Crux-Native Language Strategy

Veyl is designed natively around Crux's ownership, borrowing, and zero-overhead abstraction model — not translated from
C3 idioms:

| Crux Feature | Status | How Veyl Uses It |
|---|---|---|
| `own T`, `new`, explicit `move`, `drop` | **[B]** | Single-owner tree/window/atlas/renderer lifetimes; deterministic teardown with zero GC and no manual lease tables. |
| `linear struct` / `linear ref struct` | **[B]** | Protocol enforcement: `BatchTxn` (must `commit`/`abort`), `FrameScope` (must `finish`), `EditSession`, `DispatchGuard`. Forgetting to finish is compile error `E0208`. |
| `ref struct`, `ref enum`, `from a, b`, `from self.field` | **[B]** | Zero-copy borrowed iterators over `NodeStore`, `Slice<Glyph>`, `TextMeasureCtx`, scoped view borrows without lifetime-parameter noise. |
| `Arena`, `ArenaList`, `AllocRef`, `memory::testing::{Counting, Failing}` | **[B]** | Per-frame scratch arena, per-update VM string arena (32 MiB cap), deterministic OOM & allocation-count regression tests. |
| `distinct` IDs | **[B]** | Nominal typed indices (`NodeId`, `WindowId`, `FontId`, `StyleId`, `TokenId`, `BundleId`, `SlotId`) — `Copy`, zero overhead, impossible to mix up. |
| Interfaces + generics (`B: RenderBackend`) | **[B]** | Static monomorphized dispatch for `RenderBackend`, `PlatformBackend`, `TextBackend`, `A11yAdapter`; runtime enum dispatch lives only at the C ABI edge. |
| Closures (`Fn`/`FnMut`, `[move]` `FnOnce`) | **[B]** / **[P:R4-5]** | Immediate tree walks, measure callbacks, event filters use borrowing `FnMut`. Stored callbacks use `own Fn` or typed handler records until `R4-5` slice 3 lands (`P-001`). |
| `fails` / `wraps` / `try` | **[B]** | Typed fallible errors internally (`VeylError` wrapping `AllocError`, `BundleError`, `IoError`, `GpuError`); translated to `VeylStatus` + diagnostic ring at the C ABI edge. |
| Struct field defaults, module-level `@target::os`, static `@build::embed` slices | **[B]** | Concise descriptor structs (`WindowDesc { title: "Hi", .. }`), clean OS module gating (`@target::os("windows") module veyl::platform::win32;`), zero-copy embedded shaders & default fonts. |
| `bind-c` + `--com`, `std::os::windows::{com, ole, bstr}`, `std::dylib` | **[B]** | Direct Win32 (`user32`, `dwmapi`, `imm32`, `shell32`), DirectWrite (`dwrite_3.h`), WIC (`wincodec.h`), Shell dialogs (`shobjidl.h`) in Crux without C glue. |
| `std::atomic`, `std::sync::{Mutex, channel}`, `std::thread::MainThread`, `std::os::WaitHandle` | **[B]** / **[P:R8]** | `MainThread<T>` enforces main-thread ownership statically; bounded MPSC `channel` + `WaitHandle` powers cross-thread `veyl_post` wakeups. |
| `Simd<T, N>` (`f32x4`, `u8x16`) | **[P:H7]** | Batch bounds transforms, hit-test AABB sweeps, color/premultiply conversion, path tile binning. Scalar clean fallback until H7 lands (`P-003`). |
| `async` / `await` (`Future`) | **[P:R9]** | Awaitable timers, Rhift `FenceWait`/`PresentWait`, async file dialogs & background image decode without spawning Veyl-owned executors. Sync/wait-handle loop first (`P-004`). |
| `export C`, shared lib + C header emit | **[P:RF2.a/b]** | `veyl.dll` + `veyl.h` + ABI manifest emitted directly by `cruxc`. Until RF2 lands, develop engine + in-process tests + hand-verified `veyl.h` (`P-005`). |
| `com::Object<T>` (Crux COM server) | **[P:H9.3d]** | Pure-Crux `IDWriteInMemoryFontFileLoader` / `IUIAutomationProvider` / `ITextProvider` without C++/Rust shims (`P-006`). |
| `reflect` / `const fn` | **[G:L-7]** | Inspector property dumps & compile-time vocab tables; generated Crux tables until L-7 lands. |

---

## 3. Subsystems

Each subsystem records: **(a) Crux design**, **(b) C3 / GPUI choice kept or replaced + why**, and **(c) Crux gaps**.

### 3.1 App Model, Multi-Window, Event Loop, Async, Timers, Frame Pacing, DPI

#### (a) Crux Design
No global mutable state (`Crux Spec §1 T11`): `App` is an owned root object bound to the thread that created it (guarded
by thread ID on C ABI calls and `MainThread` semantics in Crux).

```agni
module veyl::core;

pub struct AppDesc {
    pub host_driven: bool = false;          // true for Vortex / VeryaOS compositor embedding [B]
    pub max_nodes: u32 = 100_000;
    pub update_budget_units: u32 = 4_000_000;
    pub update_arena_bytes: usize = 32 * 1024 * 1024;
}

pub struct Scale {                          // rational per-surface scale (os-shell R-7)
    pub num: u32 = 96;                      // Windows: dpi/96; Wayland: n/120; host: any
    pub den: u32 = 96;
}

pub struct WindowDesc {
    pub title: StringView = "";
    pub width: u32 = 1280;
    pub height: u32 = 720;
    pub visible: bool = true;
    pub resizable: bool = true;
    pub close_manual: bool = false;
    pub chrome: ChromeMode = .system;       // .system | .client | .borderless
    pub backdrop: WindowBackdrop = .opaque; // .opaque | .transparent | .mica | .mica_alt | .acrylic
    pub role: WindowRole = .normal;         // .normal | .external (+ reserved Wayland roles)
}
```

- **Multi-window:** `App` owns a generational `SlotMap<WindowId, Window>`. Each window owns its `NodeStore` root, focus
  state, input queue, text-input controller, a11y snapshot, damage tracker, and optional platform surface / Rhift
  swapchain. Windows share `App`-owned caches (font DB, glyph atlas, image cache, bundle registry, theme table).
- **Event loop (two modes, one core):**
  - `app.run()` — blocks on the OS wait primitive (`MsgWaitForMultipleObjectsEx` on Windows, `epoll` on Linux) waiting
    on OS window messages, the cross-thread wake `WaitHandle`, the next timer deadline, and any registered foreign
    watches (`watch_add`). **Idle contract:** when no animations, timers, or dirty windows exist, timeout is `INFINITE`
    → **0 wakes/s, 0% CPU**.
  - `app.pump(timeout_ms)` — `timeout_ms == 0` is strictly non-blocking (drains ready OS events, posted tasks, expired
    timers, flushes dirty reactive batches, renders dirty windows if not `host_driven`). Exposes `app.wait_source()`
    (`os-shell.md R-3`: Windows wake `HANDLE` + `NEEDS_MSG_WAIT`, Linux single `epoll` fd + deadline) so Vortex or a
    Wayland compositor can drive Veyl inside its own loop.
- **Timers:** Binary min-heap keyed by monotonic `Instant` (`QueryPerformanceCounter` on Windows, `CLOCK_MONOTONIC` on
  Linux; `FakeClock` in headless tests for 100% deterministic animation/debounce/tooltip tests).
- **Cross-thread posting & async:** `Poster` (`Share + Transfer`) wraps a bounded MPSC channel (default 4,096 slots,
  full → `budget_exhausted`) + atomic wake signal (`SetEvent` / `eventfd`). Background workers (asset decode, host
  threads) post completions to main without touching `App`. Once Crux `R9` async lands, `App` gains an optional
  single-threaded main-thread `LocalExecutor` driven by the same wake handle, awaiting Rhift `FenceWait`/`PresentWait`
  and timer futures with zero extra threads.
- **Frame pacing (`os-shell.md R-4`):** Never self-timed `Sleep(16)`. Windows uses DXGI's `GetFrameLatencyWaitableObject`
  (`latency = 1`) integrated into the wait handle set; Wayland uses `wl_surface.frame`; `HOST_DRIVEN` / `EXTERNAL`
  surfaces render strictly when the host calls `surface_frame(surface, target, present_ns)`.
- **DPI:** Rational `Scale { num, den }` everywhere; logical layout coordinates in `f32`, device pixel rounding at the
  render/glyph boundary (`ceil(logical * num / den)`). Per-monitor `WM_DPICHANGED` updates scale, invalidates glyph
  raster/layout, and fires a scale event.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** Single-threaded main-thread ownership, zero-wake idle blocking wait, `os-shell.md R-3/R-4/R-7` host-loop
  and rational-scale contracts, process-safe poster wake design.
- **Replaced:** GPUI's `App` + `WindowContext` + `DesktopHost` three-layer split collapsed into one `App` owning
  `Window`s behind a `PlatformBackend` interface (so `HeadlessPlatform` and `Win32Platform` share 100% of the loop,
  timer, and scheduling logic).

#### (c) Crux Gaps
- `P-002` (R8): Full `std::sync::channel` / `Transfer` ergonomics if still stabilizing in `__KEEP_VEYL_CC__`.
- `P-004` (R9): Native `async`/`await` for `LocalExecutor` and Rhift `FenceWait`/`PresentWait` (sync `WaitHandle` path
  works cleanly in P1–P3).

---

### 3.2 Retained UI Tree (`NodeStore`) & Ownership Without GC

#### (a) Crux Design
Every UI element in a window is a persistent entry in `NodeStore`, addressed by a `Copy` generational `NodeId`:

```agni
module veyl::tree;

pub distinct NodeId: u64;                   // [B] index:32 | gen:32; 0 = invalid

pub struct TreeLink {                       // 24 B hot topology
    pub parent: NodeId = NodeId.invalid();
    pub first_child: NodeId = NodeId.invalid();
    pub last_child: NodeId = NodeId.invalid();
    pub next_sibling: NodeId = NodeId.invalid();
    pub prev_sibling: NodeId = NodeId.invalid();
    pub flags: NodeFlags = NodeFlags.none(); // visible, focusable, interactive, clip, is_layout_root, ...
    pub dirty: DirtyBits = DirtyBits.all();  // own + subtree summary bits (u16)
}

pub struct LayoutBox {                      // 48 B hot computed geometry (logical px)
    pub x: f32 = 0.0; pub y: f32 = 0.0;
    pub w: f32 = 0.0; pub h: f32 = 0.0;
    pub content_w: f32 = 0.0; pub content_h: f32 = 0.0;
    pub scroll_x: f32 = 0.0; pub scroll_y: f32 = 0.0;
    pub baseline: f32 = -1.0;               // < 0 = none
    pub pad: u32[3] = [0; 3];               // or clip rect index + paint order
}
```

**Hot / Cold SoA Storage (`NodeStore`):**
- **Hot dense arrays** (indexed by `node.index`, allocated via `AllocRef`, grown geometrically up to `max_nodes`):
  - `generations: ArrayList<u32>` (4 B) — generation increments on free; retires at `u32::MAX` (never resurrects stale IDs).
  - `links: ArrayList<TreeLink>` (48 B with 64-bit IDs, or 24 B using `u32` slot links internally since all links live in
    the same `NodeStore`! Using `u32` internal links: `parent`, `first_child`, `last_child`, `next_sibling`,
    `prev_sibling`, `flags: u16`, `dirty: u16` = **24 B/node**!).
  - `boxes: ArrayList<LayoutBox>` (48 B).
  - `styles: ArrayList<CompactStyle>` (~80 B: display, flex basics, size/pad/margin/inset compact tagged values, bg color,
    border width/radius, opacity, cursor, overflow, plus `u32` indices into cold side-tables; `0 = none`).
  - `ext_refs: ArrayList<ExtHandles>` (24 B: `u32` indices into cold pools: `grid`, `text`, `paint_ext`, `a11y`, `input`,
    `transition`, `plugin`).
  - **Total hot footprint per plain box node: ~180 B/node** (100,000 nodes ≈ **18 MiB**, compared to C3's 5.3 GB raw /
    260–450 MiB post-1.5H2!).
- **Cold side-tables** (0 bytes allocated when unused):
  - `grids: SlotPool<GridStyle>` (track lists, auto-flow, placement)
  - `texts: SlotPool<TextNode>` (UTF-8 `String` or interned ref, style runs, cached `ShapedParagraph`, truncation/clamp)
  - `paint_exts: SlotPool<PaintExt>` (multi-stop/radial gradients, layered backgrounds, per-side border colors, box
    shadows ≤ 4, `Material` backdrop, blend mode / group opacity, SVG/image handle)
  - `a11ys: SlotPool<A11yNode>` (role, name, description, states, live, author_id, relations, virtual set pos/size)
  - `inputs: SlotPool<InputNode>` (event handler bitmask, key context ID, tabindex, focus-scope config, drag payload,
    optional `TextInputController` for `text-input` nodes)
  - `transitions: SlotPool<TransitionState>` (active CSS property transitions)
  - `plugins: SlotPool<PluginNode>` (plugin ID + opaque host state)
- **Unified identity (`NodeKey`):** Framework-mounted nodes carry a compact `NodeKey { instance_id: u32, site: u32, row_key_hash: u64 }`
  mapped 1:1 to `NodeId`. Keyed `@foreach` moves reparent/reorder the existing `NodeId` in O(1) — preserving focus,
  scroll offset, running transitions, text-input caret/IME state, and UIA element identity automatically!
- **No GC, no `Entity<T>` lease table:**
  - Application state lives in either (1) the host language (C++/Crux/C# code-behind) reflected into the framework's
    typed `Store` slots (F4), or (2) direct Crux structs owned by the Crux app.
  - Immutable shared assets (font byte buffers, decoded image bitmaps, compiled `.uib` bundles, SVG outlines) use Crux's
    explicit `std::shared::Shared<T>` (single-thread) or `AtomicShared<T>` (cross-thread asset decode).
  - Mutable UI state is single-owner inside `Window` / `NodeStore` and accessed through `&mut` borrows.
- **Fine-grained dirty propagation:**
  - Four pairs of bits per node: `(OWN_STYLE, SUBTREE_STYLE)`, `(OWN_LAYOUT, SUBTREE_LAYOUT)`, `(OWN_PAINT,
    SUBTREE_PAINT)`, `(OWN_A11Y, SUBTREE_A11Y)`.
  - Marking a node dirty walks up `parent` setting `SUBTREE_*` and **stops immediately** once an ancestor already has
    that bit set (amortized O(1)!).
  - `DIRTY_LAYOUT` additionally stops bubbling across layout containment boundaries (nodes with explicit fixed width &
    height + `overflow: hidden/scroll`, like a `<virtual-list>` viewport or fixed panel).

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Replaced:** GPUI immediate-mode `Element` rebuild, `PathTable` refcounting, `CacheKey`/`CacheRecord`/`ViewCache`,
  and `Entity<T>` 64-object lease registries. All of those existed only to patch over immediate-mode rebuilds and C3's
  lack of ownership.
- **Kept:** Generational handles, bounded resource caps (`max_nodes`), atomic transaction commits, and keyed identity
  preservation across list moves.

#### (c) Crux Gaps
- None blocking P1 (`ArrayList`, `distinct`, `Arena`, `Shared` are all **[B]**). `Option.ok_or` (`RF1.l` slice 2) is a
  minor ergonomic improvement (`P-002`).

---

### 3.3 Layout Engine (Crux-Native Flex + Grid — Decision D4)

#### (a) Crux Design
A pure-Crux CSS Flexbox + CSS Grid + Block/Absolute layout engine (`veyl::layout`) operating directly on `NodeStore` via
a zero-cost `LayoutTree` interface (so unit tests can also run `veyl::layout` on tiny standalone trees without creating
a `Window`):

```agni
module veyl::layout;

pub struct AvailableSpace { pub width: AvailDim; pub height: AvailDim; } // .definite { px } | .min_content | .max_content
pub struct MeasuredSize { pub width: f32; pub height: f32; pub baseline: f32; } // baseline < 0 => none

pub interface LayoutTree {
    fn style(self: &Self, node: NodeId): &LayoutStyle from self;
    fn grid_style(self: &Self, node: NodeId): &GridStyle? from self;
    fn children(self: &Self, node: NodeId): ChildIter from self;
    fn measure_leaf(self: &mut Self, node: NodeId, known_w: f32?, known_h: f32?, avail: AvailableSpace): MeasuredSize;
    fn set_layout(self: &mut Self, node: NodeId, box_out: ComputedLayout);
    fn cache_mut(self: &mut Self, node: NodeId): &mut LayoutCache from self;
}
```

- **Supported CSS subset (matches `framework-language.md` §CSS support table completely, plus closes C3 gaps):**
  - `display`: `flex`, `grid`, `block`, `none`.
  - **Flexbox:** `flex-direction` (row/col + reverse), `flex-wrap`, `flex-grow`, `flex-shrink`, `flex-basis`, `gap`
    (`row-gap`, `column-gap`), `justify-content` (`start`, `center`, `end`, `space-between`, `space-around`,
    `space-evenly`), `align-items` / `align-self` / `align-content` (including **`baseline`** using real first-line text
    baselines!), `order` (optional), `margin: auto` centering.
  - **Grid (pay-for-what-you-use):** `grid-template-columns` / `grid-template-rows` (`px`, `rem`, `%`, `fr`, `auto`,
    `min-content`, `max-content`, `minmax`, `repeat`), `grid-auto-flow`, `grid-auto-rows/columns`, explicit placement +
    spans (`grid-column`, `grid-row`), `justify-items/self`, `align-items/self`. Zero memory or branch cost for non-grid
    nodes.
  - **Box model:** `width`/`height`/`min-*`/`max-*` (`px`, `rem`, `%`, `auto`), `padding`, `margin`, `border-width`,
    `box-sizing: border-box` (default), `aspect-ratio`, `position: relative | absolute` + `top/right/bottom/left`
    insets, `overflow` (hidden/clip/scroll/auto with content-size reporting).
- **Incremental caching & performance:**
  - Every node keeps a compact **2-entry layout cache** (1 final layout slot + 1 measure slot keyed by
    `(known_w, known_h, avail_w, avail_h, run_mode)`), the exact technique Taffy uses to guarantee O(N) time on deeply
    nested flex trees instead of exponential re-measurement.
  - Combined with `NodeStore`'s `DIRTY_LAYOUT` / `SUBTREE_LAYOUT` flags: clean subtrees whose parent gives the same
    constraints return in **O(1)** without touching children!
  - Pixel-snapping pass (`round_layout`) runs as an optional post-pass at device scale so 1px borders and text baselines
    never blur.
- **Verification:** Port the Flexbox & Grid conformance test corpus (CSS WPT / Taffy fixtures, >200 cases covering wrap,
  flex shrink, min/max clamping, aspect-ratio, baseline alignment, grid `fr`/`minmax`/auto-placement, absolute insets,
  nested caches) and validate against C3 (tag `c3-final`) layout goldens.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Replaced:** Rust `taffy` (`native/layout` DLL) removed completely. Eliminates Rust build dependency, C ABI struct
  marshaling of every node every frame, and measure-callback trampolines across the DLL edge.
- **Kept:** Taffy's proven algorithmic structure (CSS Flexbox/Grid spec algorithms, 2-slot measure/layout cache,
  `AvailableSpace` + `RunMode`, `MeasuredSize` with `baseline`).

#### (c) Crux Gaps
- None blocking (`f32` math, slices, interfaces, generics are **[B]**). `Simd` (`H7`) can optionally accelerate batch
  offset/rounding passes later.

---

### 3.4 Text Stack, Shaping, Bidi, Line Break, IME, Fonts & Atlas (F15 & F17)

#### (a) Crux Design
Text sits behind a clean `TextBackend` interface so **Windows ships fast in P1–P5 using DirectWrite via `crux bind-c --com`**
while keeping the exact architectural seam needed for **F15 cross-OS Chromium-model sameness** (HarfBuzz/HarfRust +
ICU4X line-break/bidi + native OS rasterizer) before P6 Linux:

```agni
module veyl::text;

pub distinct FontId: u32;
pub struct ShapedGlyph {
    pub glyph_id: u32;
    pub font_id: FontId;
    pub cluster: u32;                       // UTF-8 byte offset into source string
    pub x_offset: f32; pub y_offset: f32;
    pub x_advance: f32;
    pub is_color: bool;
}

pub interface TextBackend {
    fn register_font_bytes(self: &mut Self, bytes: Shared<ArrayList<u8>>): FontFaceInfo fails TextError;
    fn resolve_font(self: &mut Self, desc: &FontDesc, chain: &FallbackChain): FontId fails TextError;
    fn shape_and_layout(self: &mut Self, req: &ParagraphReq, out: &mut ShapedParagraph) fails TextError;
    fn rasterize_glyph(self: &mut Self, key: GlyphKey, out_pixels: &mut ArrayList<u8>): GlyphMetrics fails TextError;
}
```

- **Phase 1 (P1–P5, Windows-first): `DirectWriteBackend` + `MockTextBackend`**
  - `MockTextBackend`: deterministic fixed-metrics monospace/proportional shaper + Unicode grapheme/word/line splitter in
    pure Crux — runs headless tests in microseconds with zero OS font dependencies!
  - `DirectWriteBackend`: generated COM bindings (`crux bind-c --com` on `dwrite_3.h`) directly in Crux:
    - Bundled font loading via `IDWriteFactory5::CreateInMemoryFontFileLoader` (zero-copy via `ownerObject` once
      `H9.3d com::Object<T>` lands; copy fallback logged under `P-006`).
    - Font fallback chain per F15: requested family → app fallback list → bundled default chain → system fallback
      (`IDWriteFontFallback::MapCharacters`) unless `strict: bundled-only` is set (diagnoses uncovered scripts instead of
      silent tofu).
    - Shaping, bidi (UBA), script itemization, variable font axes (`IDWriteFontFace5`), OpenType features, line breaking,
      and native ClearType / grayscale / COLRv0 glyph rasterization (`IDWriteGlyphRunAnalysis`).
    - Pure-Crux Unicode grapheme cluster & word boundary tables (generated from Unicode 17 UCD data) for caret movement
      and hit-testing, plus DirectWrite cluster/caret alignment.
- **Phase 2 (before P6 Linux, per tag `c3-final` `docs/architecture/text-stack.md`):** `PortableShaperBackend`
  - One portable shaper (HarfBuzz C / HarfRust via thin C ABI) + `read-fonts`/`skrifa` metrics + ICU4X dictionary line
    breaker (Thai/Lao/Khmer/Myanmar) + `unicode-bidi` so glyph IDs, positions, and line breaks are **bit-identical across
    Windows, Linux, and macOS** for bundled fonts, while glyph rasterization stays native per OS (DirectWrite / FreeType
    / CoreText) into the shared atlas!
- **Glyph Atlas (`veyl::text::GlyphAtlas`):**
  - Growable shelf-packed atlas starting small (1024×512 A8 + lazy RGB/RGBA pages for ClearType & color emoji — saves
    startup/idle memory vs C3's eager 3.4 MiB!).
  - Keyed by `(FontId, glyph_id, size_q16, subpixel_x_bin, style_flags, variation_hash)`.
  - LRU page eviction / atlas reset on overflow with automatic re-rasterize on next paint (never crashes with `TEXT_FULL`
    on large documents!).
- **F17 Text Editing & IME (`veyl::text::EditController`):**
  - Preserves GPUI/Zed editor-grade editing semantics: UTF-8 rope/gap-buffer or `String` with grapheme-safe cursor &
    selection anchor/head, word-jump, line-jump, multi-line soft-wrap navigation, undo/redo transaction grouping (typing
    bursts grouped by time/action), bidi caret affinity, clipboard cut/copy/paste.
  - **IME composition (hard slice requirement, F12 & F17):** owns active composition range + underline attributes +
    candidate-window caret rect (fed to Win32 `ImmSetCompositionWindow` / TSF, later Wayland `text-input-v3`).
  - **F12 `@bind:value` rules:** host writes during active edit/composition obey slot policy (`queue` latest-wins after
    commit/blur with user-then-host revision order, or `reject` → `EDIT_ACTIVE`); host writes never echo `SLOT_CHANGED`;
    unchanged committed value preserves caret & selection.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** F15 Chromium-model endgame, F17 GPUI text-input & IME semantics, shelf-packed subpixel glyph atlas,
  bundled-first + system-fallback font policy, `strict` bundled-only mode.
- **Replaced:** Hand-written C DirectWrite glue (`dwrite.c`) replaced by `crux bind-c --com` Crux bindings; fixed-cap
  `TEXT_FULL` atlas & 1 MiB/line staging replaced by growable LRU atlas + direct primitive emission; headless
  `MockTextBackend` enables fast deterministic layout/editing tests without OS fonts.

#### (c) Crux Gaps
- `P-006` (`H9.3d`): `com::Object<T>` for implementing COM callbacks in Crux (`IDWriteTextRenderer`,
  `IDWriteInMemoryFontFileLoader` owner object). Temporary workaround: small C++/.c shim or `CreateCustomFontFile`
  copy until `H9.3d` lands.

---

### 3.5 Input, Keymaps, Actions, Focus, Drag-Drop & Clipboard

#### (a) Crux Design
Unified platform-neutral `InputEvent` stream fed by either `Win32Platform`, future Wayland/macOS platforms, headless
tests, or the `surface_input` C ABI hook (`os-shell.md R-16` for Vortex/VeryaOS):

- **Hit-testing (`veyl::input::HitTester`):**
  - Because `NodeStore` is retained with computed `LayoutBox` + clip/scroll offsets + stacking layers (normal flow +
    overlay/popover/deferred layers), hit-testing walks the committed tree back-to-front in paint order with clip
    pruning — **zero per-frame hit-box allocation**!
  - Pointer capture (`capture_pointer(node_id)`) routes move/up events directly to the capturing node (scrollbars,
    drag handles, text selection drags) even outside window bounds.
  - `surface_hit(x, y)` pre-query returns whether a point hits opaque UI vs transparent pass-through (critical for Vortex
    HUD pass-through and VeryaOS shaped overlays).
- **Focus & Focus Scopes (`veyl::input::FocusManager`):**
  - Focus targets a `NodeId` directly (automatically invalidated if the node is unmounted or becomes `disabled`/`hidden`,
    restoring focus to the scope's restore target or nearest focusable ancestor).
  - Supports `tabindex` (`-1`, `0`, positive local order inside nearest `<focus-scope>`), keyboard Tab/Shift+Tab
    traversal, `<focus-scope trap restore autofocus>` (modals/popovers), and `:focus` vs `:focus-visible` (keyboard vs
    pointer modality tracking).
- **Keymaps, Contexts & Typed Actions (GPUI model kept):**
  - Nodes may attach a `KeyContext` (e.g., `"TextInput"`, `"Modal"`, `"Editor"`). Active context stack is derived by
    walking from the focused `NodeId` to the root.
  - `Keymap` matches single strokes and multi-stroke chords (`ctrl-k ctrl-c`) with pending-stroke timeout/cancel against
    the active context stack, resolving to a typed `ActionId` + payload.
  - Dispatch runs **two-phase (capture root → target, then bubble target → root)**; any handler returning `.handled` stops
    propagation.
  - Semantic accessibility actions (F16: `CLICK`, `FOCUS`, `SET_VALUE`, `EXPAND`, `COLLAPSE`, `SCROLL_INTO_VIEW`) enter
    the **exact same per-window input queue** so ordering, `origin = USER`, and transaction batching are identical.
- **Drag-Drop & Clipboard:**
  - Internal drag-drop (`<drag-source>` / `<drop-target>`): pointer threshold detection, typed payload (`i64` | `string`),
    drag-enter/over/leave/drop events, optional drag ghost overlay.
  - OS drag-drop (Win32 `IDropTarget` / `WM_DROPFILES` for file drops) & OS clipboard (UTF-8 text + image/custom MIME
    via Win32 `OpenClipboard` / `CF_UNICODETEXT` / `CF_DIB`).

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** GPUI's keymap + context stack + chord resolution + capture/bubble action dispatch + focus scopes + pointer
  capture + tooltip delay state machine.
- **Replaced:** Separate `ListenerNode`/`TabEntry`/`HitBox` per-frame rebuilt banks replaced by direct reads of the
  retained `NodeStore` + cold `InputNode` table (0 bytes for non-interactive layout boxes).

#### (c) Crux Gaps
- `P-001` (`R4-5` slice 3): Storing heterogeneous borrowing closures in containers if an internal Crux caller registers
  many closures. Engine core avoids this cleanly via `own Fn` / typed handler IDs + context handles.

---

### 3.6 Rendering on Rhift (Decision D2)

#### (a) Crux Design
Rendering is strictly decoupled from `NodeStore` and the framework via a **Display List (`PaintList`)** and a narrow
`RenderBackend` interface:

```agni
module veyl::render;

pub interface RenderBackend {
    fn create_surface(self: &mut Self, desc: SurfaceDesc): SurfaceId fails RenderError;
    fn resize_surface(self: &mut Self, id: SurfaceId, w: u32, h: u32, scale: Scale) fails RenderError;
    fn destroy_surface(self: &mut Self, id: SurfaceId);
    fn upload_atlas_region(self: &mut Self, atlas: AtlasId, rect: RectU32, pixels: Slice<u8>) fails RenderError;
    fn upload_image(self: &mut Self, id: ImageId, desc: ImageDesc, pixels: Slice<u8>) fails RenderError;
    fn release_image(self: &mut Self, id: ImageId);
    fn render_frame(self: &mut Self, id: SurfaceId, list: &PaintList, damage: Slice<RectU32>): FrameReport fails RenderError;
}
```

- **Two backends:**
  1. **`NullRenderer` (P1):** Implements `RenderBackend` with zero GPU dependencies. Validates every primitive, clip
     balance, layer depth, backdrop cap, and buffer limit; records deterministic draw/batch/damage traces for headless
     unit & CI tests.
  2. **`RhiftRenderer<B: rhift::hal::Backend>` (P3, once Rhift G2 lands):** Monomorphized over `rhift::hal::D3d12`,
     `rhift::hal::Vulkan`, or `rhift::hal::Null` (one `match` at startup, zero per-call vtable overhead, matching Rhift's
     Principle 3). Supports:
     - **Owned desktop swapchains:** D3D12 + DirectComposition (`NativeWindow.dcomp` for premultiplied alpha / Acrylic /
       Mica on Windows), Vulkan swapchains on Windows & Linux.
     - **Embedded / `ADOPT` mode (`os-shell.md R-5/R-17`):** Renders into an external host texture (`Target.external`) on
       an adopted Rhift device/queue with timeline semaphore/fence handoff — zero extra GPU device for Vortex!
- **Display List (`PaintList`) & Compact Typed Primitives (replaces C3's monolithic 132 B `Quad`):**
  Instead of stuffing every primitive into one 132 B uber-quad (where a simple solid rect or glyph wastes 80+ bytes),
  `PaintList` stores a compact **64 B `QuadInstance`** (bounds, clip rect, corners/uv, primary color, flags + payload
  offset) plus out-of-line typed side buffers (uploaded only when non-empty):
  - **Core quads (64 B):** solid/rounded rects, per-side solid/dashed borders, image/sprite quads, A8 & dual-source
    ClearType glyph quads, underlines/strikethroughs.
  - **Paint word table (16 B `vec4` words):** multi-stop linear & radial gradients (≤ 16 stops, premultiplied sRGB/OKLab,
    interleaved-gradient dither), per-side border colors (4 words, CSS miter join).
  - **Shadows (48 B `ShadowInstance`):** Levien analytic erf rounded-rect drop & inset shadows (blur ≤ 256 px, spread).
  - **Paths & SVGs (40 B `PathCurve` + `PathTile`):** Eric Lengyel Slug / GPUI #66809 analytic winding-number tile
    renderer (CPU monotone-quadratic curve binning cached per `(PathId, scale)`, GPU fragment winding evaluation — crisp
    AA at any scale, zero atlas pressure, free sub-pixel translation).
  - **Images & SVG cache (`ImageCache`):** bounded LRU memory budget, WIC decode on Windows + pure-Crux bounded PNG/QOI
    decoder (security-hardened `ByteCursor`, no untrusted C decoders); SVGs parsed into `PathCurve`s or cached raster
    icons.
  - **Clip stack:** axis-aligned + rounded-rect clip masks (`clip_id` index, zero stencil-buffer churn for simple clips;
    SDF clip for rounded overflow containers).
  - **Layers & W3C Blend Modes (`blend-layers.md`):** isolated offscreen layer groups (16 W3C `mix-blend-mode`s +
    `plus-lighter` + CSS group opacity), managed as transient textures by `rhift::graph` (64 px size buckets, 64 MiB
    pool cap, depth ≤ 8, graceful flatten fallback + diagnostic counter). **Zero-overhead invariant:** frames without
    layers or backdrops render in a single direct swapchain pass with 0 offscreen textures!
  - **Backdrop Blur Materials (`engine-materials.md`):** dual-filter Kawase downsample + residual separable Gaussian +
    cubic B-spline upsample + sRGB saturate + linear tint + interleaved-gradient dither, hoisted across non-overlapping
    backdrops to minimize pass breaks. Automatic solid fallback when `reduce_transparency` / `high_contrast` / software
    GPU / budget exceeded, reporting exact fallback reason to inspector. Window-level Mica/Acrylic via DWM on Windows /
    `ext-background-effect-v1` on Wayland.
  - **Damage tracking:** each frame computes the union of previous and current dirty node bounds (≤ 8 damage rects). When
    damage is empty, **no render or present occurs**. When non-empty, `PaintList` culls primitives outside damage/viewport
    and passes dirty rects to DXGI `Present1` / Vulkan incremental present (full-frame fallback when backdrops or layer
    scrolls invalidate the full viewport).
- **Shaders:** Authored once in **Slang**, compiled offline to DXIL + SPIR-V with reflection + hash lock and embedded via
  `@build::embed` (matching Rhift G1.3 / G2). **Eliminates C3's 109 ms runtime FXC shader compilation at startup!**

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** Every proven visual algorithm (SDF rects/borders, Levien shadows, Slug/GPUI #66809 path winding tiles,
  dual-filter backdrop blur + fallback policy, W3C blend layers, linear-light compositing, dual-source ClearType).
- **Replaced:** `wgpu` replaced by **Rhift** (eliminates ~328 ms adapter + 109 ms FXC + ~230 MiB private overhead);
  132 B fixed `Quad[8192]` replaced by 64 B `QuadInstance` + typed side streams + `rhift::graph` transient pooling +
  damage tracking.

#### (c) Crux Gaps
- Depends on **Rhift G2** landing before P3 starts (P1–P2 develop cleanly on `NullRenderer`).
- `P-003` (`H7` SIMD) helps path binning & bounds culling (scalar works first).

---

### 3.7 Framework Runtime: Bundle Validator, VM, Store, Keyed Patches & Compiler

#### (a) Crux Design
Implements the **exact binding `.uib` binary format, Expression ISA v1, and trust-boundary validation rules** from
`docs/architecture/framework-bundle.md`, written in pure safe Crux (`veyl::bundle` + `veyl::framework`):

- **Shared `veyl::bundle` module** (used by both the `.uix` compiler and the runtime):
  - **Zero-trust iterative loader (`Bundle.load(bytes: Slice<u8>)`):**
    1. Rejects `len > 64 MiB` before allocating; copies untrusted bytes into an owned buffer.
    2. Validates magic (`\x89PTB\r\n\x1a\n`), CRC32, `format_major/minor`, `isa_major/minor`, `header_size` (zero tail),
       required/optional feature bits.
    3. Validates section & subtable directories using Crux's **checked arithmetic** (overflow never silently wraps!),
       8-byte alignment, non-overlap, zero gaps, zero unknown record tails.
    4. Validates `STRS` UTF-8 once, `CNST` finite `f64`, all cross-section indices & component-local ranges, iterative
       TMPL nesting (depth ≤ 64, `@foreach` depth ≤ 8, static mount DP ≤ 100,000 nodes).
    5. One-pass abstract-interpretation bytecode verifier over `CODE` (forward-only jumps, exact type-stack match at join
       points, stack ≤ 64, instrs ≤ 4,096, `EXPR` vs `HANDLER` opcode legality).
    6. Recomputes read sets, derived DAG topological order (Kahn's algorithm; cycles rejected with names), token→site
       maps, and FNV-1a 64-bit `interface_hash` (never trusted from bytes!).
    7. All checks are explicit validation returning `BundleError` (`UI51xx` + `{section, sub, record, field}`), **never
       `panic`**.
- **Expression VM (`veyl::framework::vm`):**
  - Fixed stack `Cell[64]` (16 B tagged `Cell`: `bool | i64 | f64 | StringSlice | Handle | RecordRef | Optional`).
  - Per-update `Arena` (capped at 32 MiB) for intermediate strings; strings > 1 MiB fail with `VM_FAILED` without
    committing.
  - Total semantics (F3 / D3): saturating `i64` arithmetic, `/0` and `%0` → `0`, non-finite `f64` → `0.0`, bumping a
    per-binding fallback counter + `UI5001` dev diagnostic.
  - Update budget: 4,000,000 instruction units + 32 MiB arena per flush; exceeding rolls back the transaction cleanly and
    suspends repeated failing updates until new input.
- **Reactive Store & Atomic Linear Transactions (`veyl::framework::Store`):**
  - Uses a Crux **`linear struct BatchTxn`** internally: writes stage into a delta journal (`staged_writes`), validated
    on issue; any failure poisons the batch; `commit()` applies writes atomically, runs topological dirty propagation over
    dependent derived slots and bindings (with equal-value cutoff!), and directly patches the bound `NodeId`s in
    `NodeStore`! `abort()` discards staged writes with zero partial UI state.
  - Binding evaluation counters are built in (proving dependent-only evaluation in tests and dev inspector).
- **Keyed Patches & Virtual Lists (F9):**
  - `list<R>` (engine-owned keyed list, cap 65,536): `splice`/`move`/`update`/`reset` with `Map<RowKey, NodeId>`
    tracking; duplicate keys reject the entire op; moves reorder existing `NodeId`s in place (preserving focus, caret,
    a11y incarnation).
  - `model<R>` (host-pulled virtual list, cap `2^31 - 1`): `<virtual-list>` computes visible range + overscan, pulls
    only newly visible rows via `fill(first, count, RowWriter)`, recycles off-screen `NodeId`s (while pinning the focused
    row per F16 A5), and validates `old ± n == new_count` on notifications (`MODEL_INCONSISTENT` on mismatch).
- **Hot Reload:** Validates candidate `.uib` off-to-the-side; preserves `@state` slots where `(component, slot_name,
  type)` matches; keeps `NodeId`s for unchanged site paths; unmounts removed nodes with exactly-once cleanup; failed
  reload leaves the committed generation untouched.
- **`.uix` Compiler (`veyl` CLI, P4):** Rewritten cleanly in Crux (using `veyl::bundle` directly for round-trip fidelity,
  sharing `primitives.json` vocabulary) — single native binary for `veyl check`, `veyl build`, `veyl bindgen`, dev
  hot-reload server, and LSP.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** 100% of the binding framework design (`framework-direction.md` F1–F17, `framework-language.md`,
  `framework-bundle.md`, `framework-abi.md`).
- **Replaced:** C3 `fw::*` implementation replaced by Crux `veyl::bundle` + `veyl::framework` patching `NodeStore`
  directly (eliminating the C3 engine/framework double-tree and `AnyView` adapter boilerplate).

#### (c) Crux Gaps
- None blocking P1! Checked arithmetic, `Arena`, `Map`, `ArrayList`, `linear struct`, `fails`/`wraps`, and `crux fuzz`
  (libFuzzer for 1e6 bundle fuzzing) are all **[B]**.

---

### 3.8 C ABI Export & Veneer Generators (Decisions D1, D3)

#### (a) Crux Design
Preserves the exact versioned, component-agnostic C ABI contract from `engine-abi.md` and `framework-abi.md`:

- **Single exported entry point:**
  ```c
  VeylStatus veyl_get_api(uint32_t api, uint32_t major, uint32_t caller_size, const void** out);
  ```
  - `api = 1` (`VEYL_API_ENGINE`), `api = 2` (`VEYL_API_FRAMEWORK`), `api = 3` (`VEYL_API_DEBUG`, test builds only).
  - Returned static function tables start with `{ uint32_t struct_size, major, minor, reserved; uint64_t caps; }`
    followed by append-only function pointers.
  - Every input descriptor starts with `uint32_t struct_size`; short → `INVALID_ARGUMENT`, larger than known with non-zero
    tail → `UNSUPPORTED` (never silently ignores caller fields).
- **Handles:** `VeylHandle = uint64_t` (`kind:8 | gen:24 | index:32`, `0 = invalid`), backed by a growable main-thread
  handle table (cap 1M). `_clone` allocates a **new handle slot** to the same underlying object so double-release is
  always `STALE_HANDLE`. Generations retire at `2^24 - 1`.
- **Never-abort boundary:** Every `export C unsafe fn` validates all pointers, sizes, UTF-8, finite `f64`, count
  multiplication overflows, thread ownership (`WRONG_THREAD`), and reentrancy (`REENTRANT`) **before** calling core Crux
  code. Core Crux `fails` errors map through one table to fixed `VeylStatus` codes + structured process diagnostic ring
  (`VeylDiag`, no addresses). Panic-reachability gate (`R6a-5`) + 1e6 forged-handle/ABI fuzzing enforce never-abort.
- **Strings & Callbacks:** UTF-8 `VeylStr { const char* ptr; size_t len; }` (no NUL required, 1 MiB cap, copied on set,
  copy-out `(buf, cap, &needed)` on get; no Crux heap allocation crosses the ABI). `VeylCallback { struct_size, fn, ud1,
  ud2, drop }` guarantees `drop` runs **exactly once** after the last dispatch (deferred if released mid-dispatch).
- **C Header Ground Truth & Generated Veneers (D3):**
  - `include/veyl/veyl.h` + `include/veyl/veyl_framework.h` are the C11 ground truth (once Cairn `RF2.a`/`RF2.b` library
    output + C header emit land, Crux exports `veyl.dll` and validates/emits the C ABI manifest directly; until then,
    `veyl.h` + `veyl.abi.json` + `_Static_assert` layout facts are checked against clang + `cruxc`).
  - One generator (`tools/bindgen`, reading `*.abi.json` + per-component metadata JSON from `veyl build`) emits thin,
    idiomatic, type-safe veneers with **zero engine internals**:
    1. **C11 (`*.veyl.h`)**: inline typed slot/event wrappers + `INTERFACE_HASH` constants.
    2. **C++17 (`bindings/cpp/veyl.hpp` + `*.veyl.hpp`)**: header-only, move-only RAII handles, `veyl::Result<T>` (no
       exceptions required; callback trampolines `catch(...)` → `CALLBACK_FAILED`), `std::string_view` in / `std::string`
       out, callable lambdas boxed with `drop`, derived slots omit setters at compile time.
    3. **Crux (`bindings/crux/veyl.agni` + `*.veyl.agni`)**: **replaces C3 as the "host proves the ABI" language** —
       distinct handle wrappers with `drop`, `fails VeylStatus`, `StringView` in / `String` out, `[move]` closures,
       linking strictly against the C ABI (`veyl_get_api`), never importing engine internals!
    4. **Future languages (C#, Rust, Python, Zig, optional C3):** Same metadata JSON + `veyl.abi.json` inputs; zero ABI
       changes needed.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** Entire `veyl_get_api` discovery, handle encoding, status space, `struct_size` zero-tail rule, callback drop
  matrix, threading/poster contract, `os-shell.md` hooks, and metadata-driven veneer generator design.
- **Replaced:** Engine/framework exported from Crux (`RF2.a`/`RF2.b`) instead of C3 `dynamic-lib`; **Crux veneer**
  replaces C3 veneer as the primary native peer alongside C and C++17 (user decides in D3 whether to keep a C3 veneer
  too).

#### (c) Crux Gaps
- `P-005` (`RF2.a` / `RF2.b`): Shared/static library output (`.dll`/`.lib`/`.so`) and C header/manifest emission from
  `cruxc`. **Unblocked workflow:** P1 develops engine + headless tests in-process; P2 starts C ABI tables, handle
  table, validation, and veneer generators in-process, then flips on the real DLL + C/C++/Crux external host link tests
  the moment `RF2.a`/`RF2.b` lands in `__KEEP_VEYL_CC__`.

---

### 3.9 Desktop Integration (Windows First, Cross-Platform Seams)

#### (a) Crux Design
All desktop services sit behind narrow traits/interfaces in `veyl::platform::desktop` with Win32 implementations in P5
(Linux XDG/portal/SNI in P6, macOS AppKit in P7):

- **Native file dialogs (F15):** Windows `IFileOpenDialog` / `IFileSaveDialog` via `crux bind-c --com` (`shobjidl.h`) —
  open single/multi, save, folder picker, extension filters, parent HWND modal ownership, async/non-blocking completion
  posted back to main thread.
- **Notifications (F15):** Windows toast notifications (WinRT `ToastNotificationManager` / Shell `Shell_NotifyIconW`
  fallback) with click/dismiss callbacks routed via `Poster`.
- **System tray:** `Shell_NotifyIconW` icon, tooltip, left-click/context-menu events, DPI-aware icon updates, clean
  removal on `App` drop.
- **Custom window chrome (F15):** `ChromeMode.client` extends client area into titlebar (`DwmExtendFrameIntoClientArea`
  + `WM_NCCALCSIZE`), maps UI elements tagged with `ChromeHit` (`caption`, `min`, `max`, `close`, `resize_edges`) in
  `WM_NCHITTEST` — preserving native Windows 11 Snap Layouts, shadows, maximize bounds, and DWM animations.
- **System preferences & Dark mode:** Reads `ImmersiveColorSet` / `IUISettings` (light/dark appearance, accent color,
  `high_contrast`, `reduce_motion`, `reduce_transparency` via `IUISettings4::get_AdvancedEffectsEnabled`), sets
  `DWMWA_USE_IMMERSIVE_DARK_MODE`, updates active framework theme `$modes` automatically on `WM_SETTINGCHANGE`.
- **Opt-in native menu bar (F15):** `Window.set_menu_bar(MenuSpec)` creates native Win32 `HMENU` (later macOS global
  `NSMenu` / Linux DBusMenu) and dispatches selected menu item IDs as standard actions. Off by default; desktop apps opt
  in when native chrome/menu bar is desired.

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** F15 boundary (engine draws controls; OS owns dialogs, notifications, tray, IME, a11y, clipboard/drag data,
  opt-in menu bar, custom chrome).
- **Replaced:** Hand-written C Win32 helper files replaced by `crux bind-c` + `--com` Crux modules behind
  `@target::os("windows")` whole-module gates.

#### (c) Crux Gaps
- WinRT projection for `IUISettings4` / Toasts: thin COM vtable binding via `bind-c` (or small C helper if WinRT MIDL
  headers hit bind-c limits; logged to `docs/crux-friction.md` if hit).

---

### 3.10 Accessibility (F16 — Engine-Owned Tree, UIA First)

#### (a) Crux Design
Follows `docs/architecture/accessibility.md` faithfully, simplified by the retained `NodeStore`:

- **Phase 1 (P1 & P4, OS-free hooks — built from day one):**
  - Cold `A11yNode` side-table on `NodeStore` (roles, `name`, `description`, `value`, `toggled`, `expanded`, `selected`,
    `disabled`, `read_only`, numeric `value/min/max`, `live`, `author_id`, `labelledby`, `pos_in_set`/`size_of_set`,
    advertised actions bitmask).
  - Stable `NodeId` + `incarnation` shared with keyed patches and inspector.
  - Projection builds a compact `A11ySnapshot` only when `DIRTY_A11Y` is set: prunes `generic-container` layout boxes,
    omits `aria-hidden` subtrees, flattens text into name for name-from-contents roles (`button`, `link`, `list-item`,
    `tab`, `switch`, `check-box`), pins focused virtual-list rows (`A5`), enforces capacity with graceful overflow
    (`UI5301`, scene still commits, `A6`).
  - Deterministic `a11y-dump/1` text & JSON serializer (identical schema to tag `c3-final` A11Y-N1 goldens!).
  - Semantic actions (`CLICK`, `FOCUS`, `BLUR`, `SET_VALUE`, `EXPAND`, `COLLAPSE`, `SCROLL_INTO_VIEW`,
    `SET_TEXT_SELECTION`) enqueue directly into the window's shared `InputEvent` queue (`origin = USER`).
- **Phase 2 (P5, Windows UIA Provider — Decision D7):**
  - Behind `A11yAdapter` interface (`install`, `publish`, `drain_actions`, `handle_os_message`, `clear`).
  - **Preferred option (D7a): Pure-Crux Win32 UIA Provider** (once `H9.3d com::Object<T>` lands): implements
    `IRawElementProviderSimple` / `Fragment` / `FragmentRoot` + Invoke, Toggle, Value, RangeValue, ExpandCollapse,
    SelectionItem, ScrollItem, and **TextPattern** (per-line runs, glyph bounding rects, word boundaries, IME policy A10)
    directly in Crux over `UIAutomationCore.dll`! Eliminates the entire Rust `accesskit_windows` cdylib dependency AND
    directly fixes the `accesskit_windows` limitations (`TextEdit`, `ItemContainer`, `SetValue` BSTR hardening, panic
    safety, 256-node packet cap).
  - **Fallback option (D7b):** Keep the vendored hardened `accesskit_windows` C bridge (tag `c3-final` `native/accessibility`)
    if `com::Object<T>` is not ready by P5 or AT matrix testing shows `accesskit_windows` saves substantial effort.
  - Verified by an automated C++ `IUIAutomation` client probe (`uia_slice.cpp`) + explicit manual AT qualification rows
    (Narrator, NVDA, Magnifier, Voice Access — never claimed passed without human run).

#### (b) C3 / GPUI Choice Kept vs Replaced
- **Kept:** Exact F16 semantics, `a11y-dump/1` golden contract, shared input-queue action routing, UIA probe + honest AT
  qualification rules.
- **Replaced:** 256-node fixed 780 B/node by-value `Snapshot` replaced by sparse growable `A11ySnapshot` (up to 16,384
  exposed nodes); evaluated replacing Rust AccessKit bridge with pure-Crux COM UIA (D7).

#### (c) Crux Gaps
- `P-006` (`H9.3d`): `com::Object<T>` required for pure-Crux UIA provider (D7a); fallback D7b works without it.

---

## 4. Testing, Workbench Parity & Performance vs C3

### 4.1 Testing Pyramid
1. **Headless Unit & Integration (`crux test`, zero GPU, runs in seconds):**
   - `NodeStore` topology, dirty propagation, generational safety, 100k-node memory & allocation tests (`Counting` /
     `Failing` allocators verifying OOM atomicity).
   - `veyl::layout` conformance corpus (flexbox + grid + baseline + cache hits vs uncached oracle).
   - `veyl::text` shaping/wrap/caret/selection/undo/IME/F12 `@bind` matrix (`MockTextBackend` + Windows DirectWrite
     corpus).
   - `veyl::input` hit-testing, pointer capture, focus scopes, keymap chords, action capture/bubble, drag-drop.
   - `veyl::bundle` + VM: every validation cap ±1, every-prefix truncation, 1e6 libFuzzer (`crux fuzz`), totality
     fallbacks, DAG cycle detection, equal-value cutoff, transaction rollback, keyed list move/focus preservation,
     10k-row virtual list lazy pulls, hot reload slot preservation.
   - `veyl::a11y`: `a11y-dump/1` deterministic text/JSON goldens + semantic action dispatch tests.
   - `NullRenderer`: clip balance, layer/backdrop caps, damage-rect accuracy, batch count assertions.
2. **Compile-Fail Rejection Tests (`tests/reject/*.agni`):**
   - Proves linear protocol violations (`BatchTxn` not committed/aborted, `FrameScope` unclosed), borrow conflicts, and
     distinct-ID mixups fail at compile time with expected Crux diagnostic codes.
3. **C ABI & Multi-Host Tests (P2+):**
   - `_Static_assert` layout facts (`veyl_facts.c`), 1e6 forged-handle & malformed-struct fuzzing, wrong-thread sweep
     across every table entry, callback drop-exactly-once matrix, `host_loop.c` (`MsgWaitForMultipleObjectsEx` on
     `app_wait_source`), and identical Counter / vertical-slice host tests in **C11**, **C++17** (`/W4 /WX`), and
     **Crux** (proving the C ABI externally).
4. **GPU Golden Frames (P3+, Rhift WARP + Hardware + Linux Lavapipe):**
   - Offscreen readback PAM/PNG goldens covering: solid/rounded rects, per-side dashed/colored borders, multi-stop &
     radial gradients, Levien shadows, winding-number paths/SVGs, A8 & ClearType & color emoji text, images, clip stacks,
     16 W3C blend modes + group opacity, backdrop blur materials (Frost/Clear Glass + solid fallback), and 100k-quad
     stress frame.
5. **Workbench Parity (P4, vs tag `c3-final` scenarios):**
   - Port every C3 workbench & proof scenario: Counter + `@bind` text input + IME composition + 10k-row virtual list +
     theme-token switch + plugin behavior (FW-F slice), plus Lumen Quick Settings / Shelf and Ember & Ash HUD/panel
     screens, verified against tag `c3-final` `docs/*-results.json` behavioral expectations.

### 4.2 Performance Targets vs C3 Baselines
C3 baselines recorded in `docs/prototype-idle-baseline.json` and tag `c3-final` (`docs/prototype-memory-stages.json`,
`architecture/node-storage.md`, and `architecture/engine-startup-idle-budgets.md`:

| Metric | C3 Observed Baseline (wgpu, `-O1 --safe=yes`) | Crux Veyl Target (Rhift, release checks on) | Why It Improves |
|---|---|---|---|
| **Startup to first present (warm, median)** | 531 ms (328 ms adapter + 109 ms FXC) | **≤ 150 ms** (goal ≤ 100 ms) | Rhift direct D3D12/Vulkan + offline Slang DXIL/SPIR-V (`@build::embed`), 1 DLL instead of 7 |
| **Idle memory (1 window, private / WS)** | 371–451 MiB private / 206–229 MiB WS | **≤ 80 MiB private / ≤ 60 MiB WS** (engine delta ≤ 20 MiB over Rhift floor) | No wgpu (~230 MiB gone), lazy glyph/image atlases, compact SoA `NodeStore` |
| **Engine CPU struct overhead (idle)** | 13.6 MiB (`scene` 5.5 + `text_atlas` 3.4 + `tree` 2.7) | **≤ 2 MiB** | Lazy growable buffers + 180 B/node SoA |
| **100k mounted nodes (CPU memory)** | 5.3 GB raw / 260–450 MiB post-1.5H2 | **≤ 40 MiB** (hot SoA + layout + cold active) | Hot/cold SoA split, `u32` internal tree links |
| **Frame time (1k nodes interactive, CPU p95)** | Baseline to re-measure on same hardware | **≤ 0.5 ms** (144 Hz budget: < 1 ms interaction CPU) | Fine-grained dirty propagation skips untouched subtrees; zero FFI per frame |
| **Idle wakes & CPU (30 s settled)** | 0 wakes (production wait) / 0.22% 1-core | **0 wakes/s, 0 redraws, ≤ 0.05% CPU** | `INFINITE` blocking wait when no timers/animations |
| **Shipped binary size (`veyl.dll`)** | 7 DLLs (wgpu + 6 Rust/C kernels) | **≤ 6 MiB** (single DLL, stripped release) | Pure Crux engine + Rhift; no wgpu/Taffy/Lyon bloat |

*Honesty rule:* Targets above are engineering goals, never reported passed until measured with reproducible hardware
fingerprints on the same machine against C3 (tag `c3-final`) baselines. Platform, IME, and AT qualification rows remain
explicitly tracked and never reported passed without human execution.

---

## 5. Repository Layout (Crux Rewrite)

```
packages/veyl/
├── crux.toml                       # Root Crux package (veyl engine + framework)
├── include/veyl/
│   ├── veyl.h                      # C11 engine ABI ground truth
│   ├── veyl_framework.h            # C11 framework ABI ground truth
│   └── *.abi.json                  # Machine-readable ABI manifests
├── src/
│   ├── lib.agni                      # Public Crux crate root
│   ├── core/                       # App, Window, EventLoop, TimerHeap, Clock, Poster, Scale
│   ├── tree/                       # NodeStore SoA, NodeId, DirtyBits, Style, Transitions
│   ├── layout/                     # Crux-native Flex + Grid + Block + LayoutCache
│   ├── text/                       # TextBackend, MockTextBackend, GlyphAtlas, Grapheme, EditController
│   ├── input/                      # InputEvent, HitTester, FocusManager, Keymap, Actions, DragDrop
│   ├── a11y/                       # A11yNode, A11ySnapshot, a11y-dump/1, A11yAdapter
│   ├── render/                     # RenderBackend, PaintList, NullRenderer, RhiftRenderer<B>, PathBin, MaterialMath
│   ├── bundle/                     # Shared .uib container, ISA table, zero-trust loader/validator
│   ├── framework/                  # Expression VM, Store, DAG, BatchTxn, Keyed/Virtual Lists, Reload
│   ├── abi/                        # veyl_get_api, handle table, thread/reentrancy guard, status/diag, never-abort edge
│   └── platform/                   # PlatformBackend + @target::os("windows") win32/dwrite/wic/uia/desktop
├── bindings/
│   ├── win32/                      # Generated via `crux bind-c` (lock-hashed)
│   ├── cpp/                        # Generated C++17 header-only veneer
│   └── crux/                       # Generated Crux C-ABI host veneer
├── shaders/                        # Slang sources + compiled DXIL/SPIR-V + hash lock
├── compiler/                       # `veyl` CLI (.uix -> .uib, CSS/token compiler, LSP, bindgen)
├── tests/                          # Unit, headless integration, reject/, abi/, goldens/, perf/
└── docs/                           # Active design docs, crux-friction.md, prototype-idle-baseline.json
```

---

## 6. Vertical Slice Plan (P1 → P8)

Ordered strictly smallest vertical slice first — proving end-to-end architecture before expanding breadth:

- **P0 — Design (Current):** `docs/architecture/veyl-design.md` approved by user (D1–D10).
- **P1 — Headless Engine Vertical Slice (Windows, in-process):**
  1. `crux.toml` skeleton, `core` (`App`, `Window`, `FakeClock`, `TimerHeap`, `HeadlessPlatform`), `tree` (`NodeStore`
     SoA + dirty bits).
  2. `layout` (Crux-native Flex + Grid + 2-slot cache + conformance tests).
  3. `text` (`TextBackend` + `MockTextBackend` + `EditController` + F12 `@bind` rules + `DirectWriteBackend` via
     `bind-c --com`).
  4. `input` (hit-testing, focus, keymaps/actions) + `a11y` (`A11ySnapshot` + `a11y-dump/1` + semantic actions) +
     `NullRenderer`.
  5. `bundle` (`.uib` container + iterative validator + ISA verifier) + `framework` (VM, store, DAG, `linear BatchTxn`,
     keyed & virtual list patches).
  6. **P1 Gate:** One complete headless vertical slice (Counter + `@bind` text input + conditional + 10k virtual list +
     token theme switch) running end-to-end on `NullRenderer`, proving dependent-only binding evals, zero leaks
     (`Counting` allocator), OOM rollback (`Failing` allocator), and `a11y-dump/1` goldens.
- **P2 — C ABI + Generated Veneers:**
  - `veyl_get_api` (ENGINE + FRAMEWORK + DEBUG), generational handle table, thread/reentrancy guards, `veyl_post` +
    `app_wait_source` (`os-shell.md R-3`), `veyl.h`/`veyl_framework.h` + `veyl.abi.json`.
  - Veneer generator emitting **C11**, **C++17**, and **Crux** veneers; same Counter vertical slice driven from C,
    C++17, and Crux hosts (in-process until Cairn `RF2.a`/`RF2.b` lands, then real `veyl.dll` link + 1e6 ABI fuzzing).
- **P3 — Rhift Renderer (once Rhift G2 lands):**
  - Win32 HWND/DComp windowing (`Win32Platform`) + `RhiftRenderer<B>` (D3D12 + Vulkan + Null).
  - Slang offline shaders (quads, rounded rects, borders, multi-stop/radial gradients, Levien shadows, winding-number
    paths, A8/ClearType/color glyphs, images, clip, W3C blend layers, backdrop blur materials + fallback), damage
    tracking, `ADOPT` external-surface seam, WARP + hardware golden frames.
- **P4 — Behavior Primitives, `.uix` Compiler & Workbench Parity:**
  - All F11 native primitives (`text-input` + real Windows IME composition, `scroll`, `virtual-list`, `popover`,
    `focus-scope`, `drag-source`/`drop-target`, `tooltip`) + plugin registration.
  - Crux `.uix` / CSS / token compiler (`veyl` CLI) + hot reload + dev error overlay + inspector.
  - Workbench parity with C3 (tag `c3-final`) scenarios + Lumen / Ember & Ash screens + full perf comparison vs C3 baselines.
- **P5 — Desktop Integration + Accessibility (Windows):**
  - Native file dialogs, notifications, system tray, custom window chrome (Snap Layouts), dark mode & OS preferences,
    opt-in native menu bar.
  - Windows UIA provider (D7) + TextPattern + `uia_slice.cpp` probe + human AT qualification checklist.
- **P6 — Linux:**
  - Portable F15 text stack (HarfBuzz/HarfRust + ICU4X + FreeType raster), Wayland (`xdg-shell`, `wlr-layer-shell`,
    fractional scale, `text-input-v3`, `ext-background-effect-v1`), Rhift Vulkan + dmabuf/syncobj, AT-SPI, VeryaOS shell.
- **P7 — macOS:** CoreText raster, AppKit/Metal (or MoltenVK via Rhift), NSAccessibility.
- **P8 — Package Publish:** Crux package, prebuilt `veyl.dll`/`.so`/`.dylib`, headers, C++/Crux/C# veneers, third-party
  notices, CI perf/size gates.

---

## 7. Language Gaps & Friction Tracking

Every Crux gap hit during design or build is logged in `docs/crux-friction.md` (`P-001..`). **Fallback rule:** when
Crux falls short, the fix belongs in Crux/Cairn first; a fallback design is taken only if proven unfeasible, with a
written case (evidence, cost, loss) approved by the user. Never silently work around a language gap.

Initial tracked items in `docs/crux-friction.md`:
- `P-001`: Storing borrowing closures in arenas/containers (`R4-5` slice 3, in flight)
- `P-002`: Threads / jobs / channels / `try new` / `Option.ok_or` (`R8` + `RF1.l` slice 2, in flight)
- `P-003`: `Simd<T, N>` + vector/matrix math (`H7`, in flight)
- `P-004`: `async`/`await` futures (`R9`, planned)
- `P-005`: Library output (`.dll`/`.lib`/`.so`) + C header emit (`RF2.a` / `RF2.b`, in flight)
- `P-006`: `com::Object<T>` for Crux-authored COM servers (`H9.3d` slice 2, in flight — needed for zero-copy
  `IDWriteInMemoryFontFileLoader`, custom `IDWriteTextRenderer`, and pure-Crux UIA provider)

---

## 8. Decisions for User Review (D1–D10 — G0 Gate)

Please confirm, modify, or reject each decision before P1 code begins:

| # | Decision | Proposed Choice | Alternative / Trade-off |
|---|---|---|---|
| **D1** | Engine language *(revises F10 C3 → Crux)* | **Crux** (`C:/repos/cairn/.claude/worktrees/__KEEP_VEYL_CC__/build-release/cruxc.exe`). Formal record of the C3 → Crux change; develop engine + headless tests in-process until Cairn `RF2.a`/`RF2.b` library + header emit land. | Wait for `RF2` before starting (delays P1 unnecessarily). |
| **D2** | GPU renderer *(revises F15 "through wgpu")* | **Rhift** (D3D12 + Vulkan, Crux package) behind a small `RenderBackend` interface (`NullRenderer` for headless P1–P2, `RhiftRenderer<B>` in P3 once Rhift G2 lands). | Keep `wgpu` (loses startup, memory, and Crux-native wins). |
| **D3** | First host veneers *(revises F7 "C++ and C3")* | C11 header ground truth; first generated typed veneers: **C++17** and **Crux** (Crux proves the C ABI externally, replacing C3; C3 veneer dropped). | Also maintain a generated C3 veneer (extra generator + CI maintenance). |
| **D4** | Layout engine | **Crux-native Flex + Grid engine** (`veyl::layout`), pay-for-what-you-use, 2-slot cache, real text baselines, verified against CSS/Taffy conformance fixtures. | Bind Rust Taffy via C FFI (keeps Rust toolchain dep + per-frame FFI marshaling). |
| **D5** | Core UI tree architecture (replaces GPUI immediate-rebuild) | **Retained Data-Oriented SoA Tree (`NodeStore`)** with ~180 B/node hot arrays, cold side-tables, 4-level dirty propagation, and unified `NodeKey` — keeping GPUI's input/keymap/focus/text-editing/SDF-rendering algorithms. | Port GPUI's immediate-mode per-frame `Element` rebuild + `ViewCache` + `Entity` store (double tree with framework, higher memory & CPU cost). |
| **D6** | Text stack phasing | **DirectWrite COM** via `crux bind-c --com` first on Windows (P1–P5) behind `TextBackend` + `MockTextBackend` for headless tests; add portable F15 shaper (HarfBuzz/HarfRust + ICU4X) + native OS rasterizer before P6 Linux. | Build portable HarfBuzz/ICU stack upfront in P1 (adds C/Rust build dep and delays P1 vertical slice). |
| **D7** | Windows UIA accessibility provider (P5) | Build OS-free a11y tree + `a11y-dump/1` + action path in P1/P4; in P5 prefer a **pure-Crux COM UIA provider** once Cairn `H9.3d com::Object<T>` lands (eliminates Rust `accesskit_windows` dep & unlocks full TextPattern/hardening), with hardened `accesskit_windows` C bridge as documented fallback if needed. | Commit to Rust `accesskit_windows` bridge from the start (faster initial UIA, permanent Rust dependency + patch carry). |
| **D8** | Framework compiler & bundle runtime | Write both the `.uib` runtime (`veyl::bundle` + VM + store) and the `.uix`/CSS/token compiler (`veyl` CLI, P4) in **Crux**, sharing one `veyl::bundle` module and keeping the exact `framework-bundle.md` format & caps. | Keep C3 compiler or write compiler in another language (splits toolchain, loses shared bundle module). |
| **D9** | Embedded host support (Vortex & VeryaOS) | Keep `os-shell.md` hooks (`HOST_DRIVEN`, `app_pump(0)`, `app_wait_source`, `watch_add`, `EXTERNAL` surface, `surface_input`/`surface_hit`/`surface_frame`, rational `Scale`, Rhift `ADOPT` device) in the P1–P3 interfaces from day one; implement desktop first, embedded adapters when Vortex/VeryaOS plug in. | Desktop-only interfaces now, retrofit embedding later (risks breaking C ABI & loop/scale assumptions). |
| **D10** | Native dependency minimalism | Pure Crux + OS system APIs (Win32, DirectWrite, WIC, DWM, UIA) + Rhift + offline Slang shaders. Avoid Rust/C runtime DLLs on Windows; introduce C/Rust libs only where proven necessary (e.g., HarfBuzz/ICU for P6 cross-OS shaping if not pure-Crux). | Pull in Rust/C libraries early for layout/path/a11y/images (heavier build, larger binary, multi-runtime boundary). |
