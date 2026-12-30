# Source API changes

These changes require source updates for callers of the affected APIs. The values on disk and the supported native interfaces retain their existing representations.

## SQL drivers

`ColReader.col_type` now returns `std::sql::ColumnKind`. The SQLite, ODBC and wire drivers share the same cases. Replace `COL_INTEGER` with `ColumnKind.integer`, `COL_FLOAT` with `.floating`, `COL_BOOL` with `.boolean` and `COL_NULL` with `.null_value`. The other names map to `.text`, `.blob`, `.date`, `.time`, `.timestamp`, `.decimal` and `.uuid`. Use `.raw()` at an integer boundary. Check the optional result of `ColumnKind.from_raw` before using an external tag.

## Weft and Seam callbacks

`App.visit_routes`, the controller registration callbacks for `register_with` and `register_scoped_with`, and the frame and event callbacks to `SeamApp.run_with` accept `FnMut`. Capture mutable state directly. A closure that only reads captures still works. Keep borrowed state alive while the caller can invoke the callback.

Keep `App.handle` for a synchronous exchange passed by value. `App.handle_async` borrows `&mut Exchange` while the server shard can suspend and resume the request. Choose `App.ws_async` or `HostBuilder.ws_async` for a WebSocket handler that runs on that shard. Their handler bounds express the scheduling and sharing requirements.

## Rhift

- Direct users of `hal::d3d12::state` now use `u32` and `NO_ROOT_PARAMETER` for an absent root parameter. The sentinel retains the bit pattern `0xFFFFFFFF`. The exported C header and packed handles are unchanged.
- Within the C API implementation, use `HandleKind` and `HandleBackend` variants for the former `KIND_*` and `BE_*` tags. Pass a native table index (`usize`) to `DeviceState.res_idx`. The allocator checks that the slot fits the 16-bit field.
- Use `GraphError.description()` to display a borrowed diagnostic description.

- Replace `BACKEND_NULL`, `BACKEND_D3D12`, `BACKEND_VULKAN` with `NativeBackend.null_backend`, `.d3d12`, `.vulkan` respectively. Their raw IDs remain 0, 1 and 2. Use `.failure(code, site)` for known devices, `.raw()` at a byte boundary and `.cache_id()` in a cache fingerprint. Raw diagnostics retain the original byte. `CacheFingerprint.backend_kind()` refuses unknown and high-bit values.
- Replace the six `HAZARD_*` constants with `Hazard.none`, `.barrier_state_mismatch`, `.copy_state_or_uninit`, `.render_pass_state`, `.unclosed_render_pass` and `.write_without_barrier`. The facade exposes `Hazard` and the typed observation remains optional. Raw codes 0 through 5 and the raw accessor are unchanged.
- `load_linux_ext_fns` now takes `LinuxFdExtensions { memory, semaphore }`. The sample's `run_window_demo` takes `WindowOptions { max_frames, visible, debug }`. Its Vulkan instance function loader takes `InstanceExtensions { debug_utils, surface }`. Existing CLI behavior and render paths are unchanged.
- The native shader tool's `reflection::parse` accepts `Stage` and `Target`. Block layout accepts `Target` and `BlockKind`. The package-private publication helper uses one `PublishMode`. Generated shader sources, bindings, lock files and native tools have not been replaced.

## Spool

`SpoolTelemetry.finish_job_err` consumes the span and borrows `&NackOutcome` before the error message. Remove the custom label and final boolean arguments. Retries and dead letters increment their existing counters. A lost lease reports duration and error span without increasing either counter.

## Veyl

The public C structures, function table, SDK version and native SDK entry points are unchanged.

| Call | New argument | Preserved behavior |
|---|---|---|
| `DataGridControl.select_row` | `RowSelection` | Replace, toggle or select the inclusive range. Single selection always replaces. Use range for the formerly simultaneous toggle and range flags. |
| `TreeViewControl.add_node` | `TreeNodeState` | Named has_children and expanded values. |
| `ContextMenuControl.add_item` | `ContextItemOptions` | Disabled state and submenu state remain independent. |
| `MenuControl.push_item` | `MenuItemOptions` | Disabled state and check mark remain independent. |
| `DialogControl.new` | `DialogOptions` | Modal focus and dangerous-action backdrop policy remain independent. |
| `RichTextDoc.push_span` | `RichTextStyle` | Byte ranges still refer to document-owned text. |
| `Win32DesktopHost.open` | `Win32HostOptions` | Visibility and swapchain creation remain independent. Hidden does not imply offscreen. |
| `cli::driver::format_inspect_report` | `InspectOptions` | JSON and the accessibility snapshot remain independent. |

All control and rendering option types are reexported through `veyl`, with Win32 types limited to their original platform. The inspector type lives in its CLI module.

## Seam

Replace the nine `KEY_*` imports with `NamedKey`. The seven navigation keys and F1 through F12 have explicit `u32` values. For example, use `KeyChord.named(Modifiers.primary(), .delete)` or `KeyChord.named(Modifiers.none(), .f7)`. Use `NamedKey.home.raw()` when passing a normalized code across a numeric boundary. The `KeyChord` layout, normalized numbers and platform conversions stay unchanged. Keep using `from_char` for characters and the platform constructors for raw virtual keys or keysyms.

## Weft

`BindingError.from_fields` takes ownership of the original list and a `FieldFailure`. The error order and HTTP status follow the same behavior as before.

| Old parse or missing flag | Old validation flag | New argument | HTTP status |
|---|---|---|---|
| true | false | `.parse_or_missing` | 400 |
| false | true | `.validation` | 422 |
| true | true | `.combined` | 422 |
| false | false | `.combined` | 422 |

## SQL ODBC

`stmt_cache_allowed` takes a `StatementLifetime` followed by a `TransactionMode`. The first argument changes from `true` to `.transaction` and from `false` to `.connection`. The second changes from `true` to `.explicit_tx` and from `false` to `.autocommit`. For example, `stmt_cache_allowed(.transaction, .autocommit)` rejects reuse. This is also the conservative behavior for a driver with unknown statement lifetime.

## SQL Wire

Call `proto::negotiate_capabilities(server_caps, proto::CapabilityOptions { has_db: db, found_rows: matched, use_ssl: tls, compression: mode })` for both compressed and uncompressed connections. Omitted switches default to `false`. The `MySqlCompressMode` enum selects exactly one of `.off`, `.zlib` and `.zstd`. Use `.zstd` when migrating a call that requested both codecs, preserving the old priority. A missing server capability still means uncompressed framing.

For `ScramClient.start`, replace the two positional switches with `auth::ScramOptions { use_plus: plus, tls_active: send_cb_y }`. Pass the existing binding bytes as the final argument.

## Veyl

In `PathBuilder.arc_to`, replace the two SVG flags with `ArcFlags { large_arc: large, sweep: clockwise }`. Preserve both values independently.

## Weft — One Public Controller API (W01 Breaking Change)

Legacy controller/binding APIs and unified compatibility dispatch have been removed with no forwarding aliases. The former v2 contract now occupies the ordinary unversioned names.

| Removed | Replacement | Notes |
| --- | --- | --- |
| `HostBuilder.add_controller_v2<C>()` | `add_controller<C>()` | Singleton controller, auto-DI or existing registration |
| `HostBuilder.add_scoped_controller_v2<C>()` | `add_scoped_controller<C>()` | Per-request scoped controller |
| `HostBuilder.add_controller_v2_in<C>(group)` | `add_controller_in<C>(group)` | Group prefix, policies, filters, singleton |
| `HostBuilder.add_scoped_controller_v2_in<C>(group)` | `add_scoped_controller_in<C>(group)` | Group prefix, policies, filters, scoped |
| `register_v2` / `register_unified` | `register` | Free function and `ControllerGroup` method |
| `register_v2_with` | `register_with` | Preserves `FnMut(StringView, EndpointSpec)` once per action |
| `register_v2_scoped` / `register_unified_scoped` | `register_scoped` | Request-scope controller resolution |
| `register_v2_scoped_with` | `register_scoped_with` | Scoped enrichment |
| `ctrl::Bindable` / `default_record<T>` | `binding::BindFromRequest` | Native field defaults or `@config::Default*` |
| `ctrl::FromParam` | `binding::BindField` | Use `FieldParseError::validation` / `problem` to preserve custom 422 |
| `@ctrl::Path` / `PathAs` | `@binding::FromRoute` / `FromRouteAs` | Exact wire capture name |
| `@ctrl::Query` / `QueryAs` | `@binding::FromQuery` / `FromQueryAs` | Preserves omitted/empty/repeated values |
| `@ctrl::Header { name }` | `@binding::FromHeaderAs { name }` | Case-insensitive header lookup |
| `@ctrl::Body` | `@binding::FromBody` on `binding::JsonBody<T>` | Explicit JSON body wrapper |
| `ctrl::EmptyInput` | Omit the parameter | Use `(ctx)` or `(ctx, JsonBody<T>)` directly |
| `ctrl::result_to_response` / `Result impl IntoResponse` | `advice::IntoActionResult` | Domain errors use explicit `HostBuilder.on_error<E>` |
| `bind_input` / `validate_input_bindings` | Prepared binding plan + `Input::bind_request` | Bidirectional capture coverage checked at build |

Preserved: `ControllerGroup.group`, `mount`/`mount_json`/`mount_ctx`, `binding::Route<T>`, `binding::Query<T>`, `binding::Header<T>`, `binding::JsonBody<T>`, `ctrl::Route`, `@Get`/`@Post`/`@Put`/`@Patch`/`@Delete`, and `advice::IntoHttpError` / `HttpProblem` for standalone use.

Validation note: invalid payloads now consistently return `422` RFC 9457 `ProblemDetails` across direct, grouped, and host registrations (legacy `register` previously returned `400`).

Wave 4 contract tightenings:
- `EntityTag.weak` renamed to `EntityTag.is_weak` (avoids colliding with constructor `EntityTag::weak`).
- `SseEvent::data` constructor renamed to `SseEvent::from_data`; `SseReleaseHookFn` replaced by `Transfer`-safe `SseReleaseHook`.
- `PatchBody` `.json_partial` rejects `application/merge-patch+json` with HTTP `415`, and `decode_patch_bytes` enforces `max_depth` unconditionally (even when `reject_duplicates == false`).
- `controller_plan` now fails closed with `.policy_violation` if `limit.rate`/`limit.admission`/`limit.class` is present on a bare `App` missing `RateLimitFilter`/`AdmissionFilter`.
- `AllowedHostsConfig` rejects raw control/CR/LF bytes, non-IPv6 `:port` patterns, invalid RFC labels, and spoofed suffixes; `HostBuilder.allow_hosts` rejects invalid `Host` headers with `400` (`host.invalid_host`).

## Weft and HTTP

Pass `message::ResponseWriteOptions { keep_alive: reuse, is_head: head }` to `Response.write_to` after the writer. Low-level head encoders take `h1::HeadOptions { content_len: length, chunked: chunks, keep_alive: reuse }`.

## Ownership

A list or byte buffer returned from a loop iteration can remain live during subsequent iterations. Reuse scratch space only when no caller can retain a view or ownership of its previous contents.
