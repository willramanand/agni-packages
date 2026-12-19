# Host & ABI Integration Guide

Veyl supports two host integration models:
1. **Agni-native hosts** (direct package dependency — ready today for desktop apps on Windows and Linux).
2. **Versioned C ABI & generated veneers** (`veyl_get_api` for C11, C++17, Agni, and C#).

---

## Keyed lists and user activation

The [external C++17 test](../../tests/abi/host_cpp_events.cpp) mounts the same [keyed component](../../tests/data/events/keyed/) as the headless renderer. It subscribes to `navigated`, supplies seven records, reorders them, and checks that activating Display delivers ID 701 once. See [the build and host test](../../tests/tools/test_event_host.py) for shared-library discovery. Provide the absolute paths `VEYL_CLI` and `VEYL_RUNTIME` to exercise prebuilt binaries.

* Request `VEYL_API_DATA` 1.0 for `set_list`. Provide the component interface hash from its metadata and the key declared by the template. Values are borrowed for the duration of the call, in row-major order. The runtime checks field count, field types, key uniqueness and the owning slot. This operation replaces the collection.
* Request `VEYL_API_DEBUG` 1.1 for semantic activation by label. It requires a unique enabled target. The 1.0 prefix remains usable. Activation goes through the mounted event route. Programmatic writes do not trigger user activation.
* Read event arguments during the callback. The pump publishes committed values before invoking subscribers. A callback write belongs to a later transaction. Do not retain borrowed pointers beyond the callback.

The engine and framework table sizes stay unchanged. Negotiate extensions through `veyl_get_api` and check the result before using any optional entry point.

## 1. Agni-Native Desktop Host (`SceneHost` + Platform Host)

Add `veyl` and `rhift` in `agni.toml` (see [examples/samples/hello_agni/](../../examples/samples/hello_agni/README.md)):

```toml
[dependencies]
veyl = { path = "../../..", version = "0.2.0" }
rhift = { path = "../../../../rhift", version = "0.2.0" }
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
