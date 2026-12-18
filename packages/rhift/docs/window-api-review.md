# First window API review

The [complete loop](../samples/first_window/README.md) uses existing Agni language features. The only Agni toolchain change forwards project arguments after `agni run --`. It enables an explicit shader build command. A normal application build reads committed generated files.

## Language decision

Before implementation, compiler probes accepted grouped imports, module aliases, explicit descriptors and rollback through `try`. Anonymous `.{}` descriptors failed parsing (E0003), duplicate function names failed declaration checking (E0101), and forgetting a live linear value on success failed ownership checking (E0208). A fallible entry point needs a describable error (E0107).

* **Safety.** Retain explicit moves, linear frame consumption, private owners and a mutable device borrow. A failed `try` unwinds live owners in reverse order. Successful exits must account for linear resources. The [negative fixtures](../window/tests/reject/) exercise these boundaries.
* **Simplicity.** Named configuration records, type aliases and distinct method names keep defaults and overrides visible. Overload resolution, anonymous descriptor inference and implicit consuming receivers add language rules without unlocking a required operation.
* **Performance.** Backend types and ownership groups are concrete. The window loop reuses the existing presentation ring. It adds event and state checks, tracks the last requested extent and can sleep when no drawable is available. A clamped swapchain extent alone never triggers repeated resize. There is no per-frame shader lookup, global resource list, additional upload buffer or unconditional GPU wait.
* **Build speed.** The parser, type checker, borrow checker and code generator are unchanged. The generator is a separate host project. Running it costs a tool build or cache check plus lock verification and, for changed inputs, Slang compilation. Ordinary builds skip that path. Timing parity requires controlled measurements.

## Twelve decisions

| # | Application choice | Explicit control |
|---|---|---|
| 1 | `Gpu<B>` owns instance and device | Use separate `Instance` and `Device` for custom adapters. |
| 2 | `DefaultGpu` and `DefaultBackend` select the platform backend | Instantiate `Gpu<Vulkan>` or another supported backend directly. |
| 3 | `gpu.open_window(WindowConfig { .. })` | Supply a swapchain descriptor or attach an existing window through `WindowSurface`. |
| 4 | [Native Agni project tool](../tools/shaders/README.md) reads `[tool.slang.NAME]` | Compile, compare or verify a single program explicitly. |
| 5 | `shaders::triangle` owns `Push` and `pipeline(format)` | Inspect and edit the descriptor before pipeline creation. |
| 6 | `Display<B>` owns a two-slot presentation ring | Select the number of slots or use an independent upload-backed ring. |
| 7 | `next_frame` drains events and coalesces resizes | Call `poll_event` and `resize` to implement custom behavior. |
| 8 | A drawable carries the frame context until consumed | `begin_frame` exposes acquisition outcomes. Present or cancel the image explicitly. |
| 9 | `Duration` converts once at setup | Use zero to poll. Raw APIs retain their nanosecond sentinel. |
| 10 | Typed resource groups retire the ring and one dedicated pipeline via `finish` | Use `close` and explicit retirement receipts for separately managed resources. |
| 11 | `SurfaceError` composes window and GPU failures through `try` | Match the original cause to report native codes or handle recovery. |
| 12 | Grouped imports and a local shader alias | Import individual names from each package as needed. |

## Lifetime and scheduling

The [display](../window/src/lib.agni) borrows the device exclusively. For multi-window renderers and split queue access use the independent surface. In the automatic loop a close event returns `null`. A suboptimal drawable remains valid until consumed. A subsequent automatic acquisition rebuilds the swapchain. Repeated out-of-date results have bounded retries. A format change stops automatic rendering with `surface_lost`.

The acquisition timeout covers a slot and image together for one attempt. Minimized or occluded visible windows may wait indefinitely for progress. The final receipt wait has its own budget. Resizing and underlying device teardown may block. After an uncertain submission, `requires_device_close()` rules out further acquisition or resize. Propagate failure out of the renderer and close the dedicated device. The [display tests](../window/tests/display.agni) cover rollback, cancellation, timeout bounds, allocation failure and device loss.
