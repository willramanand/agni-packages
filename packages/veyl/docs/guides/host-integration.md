# Host & ABI Integration Guide

Veyl supports two host integration models:
1. **Agni-native hosts** (direct package dependency — ready today for desktop apps on Windows and Linux).
2. **Versioned C ABI & generated veneers** (`veyl_get_api` for C11, C++17, Agni, and C#).

---

## Building one generation

From the Veyl package root, build the role example and its C++17 bindings together.

```sh
veyl build tests/data/events/roles/veyl.json -o build/app.uib --meta-dir build/meta --bindings-dir build/gen --lang cpp
```

Choose `c`, `cpp`, `agni`, or `csharp`. The native CLI checks the complete generation before changing the named outputs. With shared Agni or C# definitions, include the generated `veyl_types` tree once. Single-component generation also works through `veyl bindgen --meta build/meta/demo_parent.meta.json --lang cpp --out build/gen/demo_parent.hpp`.

To consume a coherent multi-file build during watch mode, read `build/app.uib.veyl/current.json` once. For each file, read `objects/<sha256>` relative to that manifest and verify the digest and byte count. The manifest's logical names include `bundle.uib`, component metadata and the requested binding sources. Older objects stay available to readers that pinned a previous generation. The named files are for independent consumers. On a write failure the CLI restores changed files and leaves the previous manifest active.

A scalar-only interface can use metadata format 1. Format 2 records qualified names, signed tags, optional fields, row identities, keys and slot permissions. Preserve the interface hash as a 16-digit hexadecimal string. A color change or unrelated type leaves the hash intact. Regenerate bindings when an event field, requiredness, key, record layout, or public enum member changes.

## An Agni project with generated views

Install the [native SDK](standalone-sdk.md). Set `AGNI_VEYL_SDK` to the absolute path of the extracted `veyl-sdk` directory, or place it in the Agni installation root. Use a stable Veyl SDK version 0.3.0 or newer with the `UIX SDK 2` interface marker. The native platform and producer Agni version must match the consuming toolchain exactly. A package version bump alone does not require a new compiler. With no `[veyl]` table an Agni project never searches for the SDK.

The [Settings manifest](../../examples/samples/settings_app/agni.toml) names a UIX project relative to the package root.

```toml
[veyl]
project = "veyl.json"
module = "ui"
```

Run `agni check` to check every generated component. `agni build` deploys the runtime beside the program. `agni run` builds and executes the same project. Import `ui::{App, SettingsApp, SettingsApp_Props, load}` and call `try load(&app)`. A component module such as `ui::sample_settings_app` also exports its shared row types. `ui::views` provides the SDK's typed filtering and paging helpers. See the [complete host](../../examples/samples/settings_app/src/main.agni).

Development uses an executable-relative `.uib` sidecar. To reload after a successful rebuild, call `try ui::reload(&app, &bundle)` between pumps. Release embeds the bundle. Use `assets = "external"` or `assets = "embed"` to choose explicitly. An embedded build has no sidecar reload helper. A host still owns event pumping, deployment of other application resources, and any decision to retry a failed operation.

In external mode a style edit can replace the bundle and metadata without invoking bindgen when the checked metadata, model projection, generator and dependency set stay unchanged. The first check discovers inputs before emitting wrappers. A new dependency or a changed contract can require a second UIX pass. Embedded builds also depend on the bundle bytes. The build validates inputs again before publishing a revision.

Keep deployed DLLs, shared libraries and external bundles separate from files you edit by hand. The driver checks both the build directory and any `--copy-to` directory. A switch to embedded mode retires a previously deployed sidecar only if it still matches the recorded bytes. Retry a build interrupted during publication after resolving the disk or file-lock error.

Run `agni check` after changes to refresh `.agni/veyl`. Both language servers use the published declarations, UTF-8 source ranges and content hashes for navigation. Rename updates the original files and skips generated wrappers. Save edits and check again when the index is stale.

### Exporting selected Agni models

Set `models = "models.toml"` in `[veyl]`. The selector is relative to the Agni project. Its source path is relative to the selector. Match `generated` to the module chosen above.

```toml
source = "src/app/types.agni"
module = "app.types"
generated = "ui"
enums = ["app::types::UserRole"]

[records]
"app::types::User" = ["id", "name", "email", "role"]
```

Write `@import app::types::{User, UserRole}` in UIX. The exporter checks the model independently, before UIX generation. A model importing its generated view creates a cycle. Choose explicit public portable fields. Keep pointers, callbacks, package-private fields and application-only state in the host. A partial export accepts the native record on input and returns a projection on reads. This preserves private state and distinguishes a missing email from an empty string.

A producer can also run the steps separately. Use the same SDK and module root as the project.

```sh
agni check src/app/types.agni --module-root src --veyl-export models.toml --veyl-out build/model
veyl build veyl.json -o build/app.uib --types build/model/types.uix --origins build/model/types.origin.json --meta-dir build/meta --bindings-dir build/gen --lang agni --inputs build/inputs.json
```

`--types` supplies the portable module. `--origins` verifies its correspondence to the native model. The [SDK publishing example](../../examples/sdk/user/README.md) distributes a portable schema and component to C++ and C# without the producer's sources or tools.

## Generated Agni clients

For a standalone app, generate with `--lang agni`, put the [Agni runtime veneer](../../bindings/agni/veyl.agni) beside the generated modules, and ship the matching `veyl.dll` or `libveyl.so` beside the executable. Open it on the UI thread with `App.open_beside_exe()`. This loads only the executable's copy and pins its code until the last derived handle drops. If you supply an explicit `GetApiFn` via `Api.discover`, keep its provider loaded yourself through final cleanup.

The [complete client](../../tests/abi/generated/client.agni) uses the [test interface](../../tests/abi/generated/Client.uix). Its setup takes a borrowed bundle byte slice and a caller-owned `Client_Props`. The props record contains every writable prop, including optional values, but excludes state and derived values.

```agni
let app = try App.open_beside_exe();
let window = try app.window_create(null);
let bundle = try app.bundle_load(bytes);
let client = try Client.mount_with(&window, &bundle, &props);
let changes = try client.watch_selected();
let navigation = try client.on_navigated();

try client.set_selected(8);
let doubled = try client.get_doubled();
discard try app.pump(0);
let updates = try changes.drain();
let events = try navigation.drain();
```

* `mount_with` mounts the UIX defaults and applies the props in one batch before returning. A conversion or commit failure unwinds the batch and mount. For components using only UIX defaults, use `mount_from`. Generated getters follow slot types and setters appear only on writable slots.
* Pump on the UI thread and drain each subscription there. Each change records instance, slot, origin and revision. The getter returns the current value. Named event records own their payloads, so strings survive unmount. Each receiver holds at most `MAX_PENDING_NOTICES` undrained notices. On overflow, drain reports `budget_exhausted`, clears the failed batch, and allows future deliveries.
* Consume a subscription with `try (move navigation).off()` or let it drop. Use `try (move client).release()` for explicit error handling. Generated mounts automatically unmount on drop. Unmount cancels outstanding subscriptions and all cloned handles to those subscriptions. Explicit cancellation after unmount reports `stale_handle`.
* Call `try app.bundle_reload(&bundle, bytes)` between pumps with no open batch or active composition. A compatible replacement prepares all active mounts before publishing any of them. It preserves root state and props, recomputes derived values, retains subscriptions and discards queued messages from the replaced generation. Unrelated bundles keep their messages. The report counts state slots across affected mounts. Its hash identifies the first component in the new bundle. A schema mismatch or a failed reactive expression leaves the prior generation in place.
* Unmount behavior plugins before replacing their owning screen. A reload cannot roll back external attach and detach callbacks. See the [multi-window reload test](../../tests/abi/generated/reload.agni) for rollback, retained component handles and revision checks.

## Keyed lists and user activation

The [external C++17 test](../../tests/abi/host_cpp_events.cpp) mounts the same [keyed component](../../tests/data/events/keyed/) as the headless renderer. It subscribes to `navigated`, supplies seven records, reorders them, and checks that activating Display delivers ID 701 once. See [the build and host test](../../tests/tools/test_event_host.py) for shared-library discovery. Provide the absolute paths `VEYL_CLI` and `VEYL_RUNTIME` to exercise prebuilt binaries.

* Request `VEYL_API_DATA` 1.0 for `set_list`. Provide the component interface hash from its metadata and the key declared by the template. Values are borrowed for the duration of the call, in row-major order. The runtime checks field count, field types, key uniqueness and the owning slot. This operation replaces the collection.
* Request `VEYL_API_DEBUG` 1.1 for semantic activation by label. It requires a unique enabled target. The 1.0 prefix remains usable. Activation goes through the mounted event route. Programmatic writes do not trigger user activation.
* Read event arguments during the callback. The pump publishes committed values before invoking subscribers. A callback write belongs to a later transaction. Do not retain borrowed pointers beyond the callback.

### Data 1.1

Negotiate the 1.1 table before calling its appended entries. The [C header](../../include/veyl/veyl_framework.h) defines each sized descriptor. The [data project](../../tests/data/events/data/) and [Agni](../../tests/abi/host_data.agni), [C++](../../tests/abi/host_cpp_events.cpp) and [C#](../../tests/abi/host_data.cs) consumers use a shared schema.

| Operation | Lifetime and validation |
|---|---|
| `set_value` | Supply one scalar or one flat record in declaration order. The runtime copies accepted data. Supply a tagged NONE for an absent optional field. An absent optional record has no row. |
| `patch` | Pass the declared key field and either a complete row for upsert or one key cell for removal. An unchanged row preserves its revision. Issue the patch outside an active batch or callback. A rejected patch invalidates that batch. |
| `read_range` | Request a bounded range of committed rows. On `VEYL_BUFFER_TOO_SMALL`, allocate the reported cell and UTF-8 capacities and retry with the reported revision. Returned strings refer to the caller's buffer. Copy data before reusing that buffer. |

Use the slot revision to reject a stale edit. A zero expected revision accepts the current value. Read a materialized model using the same range call. Lazy provider attachment remains a native API.

The engine and framework table sizes stay unchanged. Negotiate extensions through `veyl_get_api` and check the result before using any optional entry point.

### Reloading a screen

The default reload preserves state by name, kind, nominal schema and key. It rejects losing a state slot or changing its type. The previous screen remains active if compilation, validation or propagation fails. To deliberately reset incompatible state, use `ComponentInstance.reload_with_policy` with `.reset_incompatible` and check `preserved`, `initialized` and `dropped` in the result. End pending edits before swapping the generation. Transactions created against the old generation cannot commit to the new one.

## 1. Agni-Native Desktop Host (`SceneHost` + Platform Host)

Add `veyl` and `rhift` in `agni.toml` (see [examples/samples/hello_agni/](../../examples/samples/hello_agni/README.md)):

```toml
[dependencies]
veyl = { path = "../../..", version = "0.10.1" }
rhift = { path = "../../../../rhift", version = "0.10.1" }
```

### Key Host Types (`import veyl::*;`)
- `SceneHost`: holds `NodeStore`, `ComponentInstance`, `A11yRegistry`, `GlyphAtlas`, `MotionEngine`, `TaskScheduler`, and `DevToolsInspector`.
- `Win32DesktopHost<D3d12>` / `Win32DesktopHost<Vulkan>` (Windows): manages `Win32Window`, `UiaAdapter`, `DirectWriteBackend`, `RhiftRenderer<B>`, and `SwapchainSurface<B>`.
- `LinuxDesktopHost<Vulkan>` (Linux): manages XCB / native Wayland windowing, `PortableTextBackend` (Fontconfig/HarfBuzz/FreeType/ICU), `AtspiAdapter`, and `RhiftRenderer<Vulkan>`.

### Loading Single-File vs Multi-File `.uix`
- **Single-file at runtime / hot reload:**
  ```agni
  discard host.scene.compile_and_mount_uix(src.view());
  // Later on edit:
  let rep = host.scene.hot_reload_uix(updated_src.view());
  ```
- **Multi-file `.uib` / `compile_uix_project`:**
  ```agni
  let po = compile_uix_project(sources.as_slice());
  // Load and mount by @component name (note: topological order places root last):
  if let bun = Bundle.load(po.uib.as_slice()) {
      discard host.scene.mount_bundle_component(move bun, "sample.SettingsApp");
  }
  ```

### Custom Fonts, Images & Pipeline Cache
- **Fonts:** `host.stage_font_bytes(ttf_slice)` followed by `host.commit_fonts()` before mounting.
- **Images (PNG / QOI / GIF / BMP / JPEG):** `host.scene.register_image_bytes("hero.png", bytes)` and reference `src="hero.png"` in `<img />`.
- **Pipeline Cache:** Set `cfg.pipeline_cache_path` on `RendererConfig` to persist compiled GPU pipelines (`.rhpc`).
- **Idle Loop:** Only sleep (`host.wait_idle(wait_ms)`) when `res.skipped_idle && !host.scene.has_active_animations()`, waking immediately on window events or `next_wake_delay_ms(...)` timers.

---

## 2. C11 / C++17 / C# Host ABI (`veyl_get_api`)

> **Packaging note:** Non-Agni host tests compile and link against the ABI object files directly (`tests/tools/test_multihost.py`); the C ABI surface (`include/veyl/veyl.h`, `include/veyl/veyl_framework.h`) and veneers are already stable.

### Bootstrap Flow
1. Build your `.uib` and `.meta.json` with `veyl build`:
   ```powershell
   veyl build Counter.uix -o Counter.uib --meta Counter.meta.json
   ```
2. Generate typed host bindings from `.meta.json`:
   ```powershell
   veyl bindgen --meta Counter.meta.json --lang cpp --out Counter.hpp
   # Supported --lang values: c | cpp | agni | csharp
   ```

   For Agni output, use `--lang agni`. The shared ABI module is in [`bindings/agni/veyl.agni`](../../bindings/agni/veyl.agni).

3. Negotiate the versioned API tables without linking brittle flat symbols:
   ```c
   const VeylEngineApi* engine = NULL;
   const VeylFrameworkApi* fw = NULL;
   veyl_get_api(VEYL_API_ENGINE, VEYL_ENGINE_ABI_MAJOR, sizeof(VeylEngineApi), (const void**)&engine);
   veyl_get_api(VEYL_API_FRAMEWORK, VEYL_FRAMEWORK_ABI_MAJOR, sizeof(VeylFrameworkApi), (const void**)&fw);
   ```
4. Create `VeylApp` / `VeylWindow`, load the `.uib` bytes (`bundle_load`), look up the component (`component_find` with `interface_hash`), `mount`, subscribe to events (`on`), and drive `app_pump` / `app_wait_source`.

### Thread Safety & Cross-Thread Posting
- All UI handles (`VeylApp`, `VeylWindow`, `VeylInstance`, etc.) are **main-thread-affined**. Calling API functions from another thread returns `VEYL_WRONG_THREAD` (never aborts).
- Use `engine->poster_create(app, &poster)` + `engine->post(poster, fn, ud1, ud2, drop)` to marshal work safely from background threads onto the UI loop.
- Generated veneers also guard `interface_hash` mismatches (`VEYL_SCHEMA_MISMATCH`) and support `bundle_reload` for state-preserving hot reload.


### Local references and dialog focus

Use an element id in the owning component to obtain a local `ComponentRef` through `scene.reference("field")`. Missing, hidden, disabled and ambiguous targets fail lookup. A component can also issue a reference for a live node using `scene.comp.reference(node, &scene.store)`. References belong to one instance and mount generation. Resolve again after a successful reload, removal or unmount.

`scene.focus_ref(target)` requires a focusable control in the active scope. `scene.select_ref(target)` selects text in a text input or textarea. `scene.scroll_ref(target)` scrolls the live target into view. Each returns false for a stale or unsupported operation. A visible top-layer element with its own dismiss handler opens a trapped scope. Tab cycles through the scope, Escape runs the dismiss handler, and closing restores the previous live trigger. The [Settings program](../../tests/uix_settings.agni) exercises the Fluent dialog without a window.

See [component lifetimes](lifecycle.md) for opt-in mount, ready and disposal events, including when the scheduler cancels queued work.

## Context and localization

A native host can use `Context<T>` with a copyable value, a qualified key and a reference to the mounted provider. The closest ancestor wins. Pass a fallback or handle a missing provider. Keep the dependency returned on lookup so the host can refresh only consumers whose provider changed. See the [live inbox example](../../examples/context/README.md) for English, German and Arabic counts and a scoped direction change. The host selects mirrored containers and schedules refreshes. This catalog covers integer counts. Applications can supply their own formatter for additional locales and value types.

## Component tests without a window

[The form and tab tests](../../tests/uix_headless.agni) exercise the same scene, focus, transactions, events and accessibility snapshots as a window. From this package run `agni test uix_headless --offline --locked -j 1 --test-jobs 1`. For a packaged screen use `ComponentTest.from_bundle` in place of `mount`.

```agni
var form = try ComponentTest.mount("tests/data/forms/veyl.json", "app.Account");
try form.focus(ROLE_TEXT_INPUT, "Name");
try form.type_text("Ada");
try form.activate(ROLE_BUTTON, "Submit");
let emitted = form.events();
assert(emitted.len() == 1 && emitted[0].name == "invalid");
assert(form.scene.focus_first_invalid());
```

`events()` drains pending events. `advance` moves the test clock and drives timers deterministically. Semantic lookups use a role and accessible name. Disabled controls reject activation. Run separate platform checks for native window events, text composition, assistive technology and rendering.
