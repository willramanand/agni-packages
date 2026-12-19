# Source API changes

These changes require source updates for callers of the affected APIs. The values on disk and the supported native interfaces retain their existing representations.

## SQL drivers

`ColReader.col_type` now returns `std::sql::ColumnKind`. The SQLite, ODBC and wire drivers share the same cases. Replace `COL_INTEGER` with `ColumnKind.integer`, `COL_FLOAT` with `.floating`, `COL_BOOL` with `.boolean` and `COL_NULL` with `.null_value`. The other names map to `.text`, `.blob`, `.date`, `.time`, `.timestamp`, `.decimal` and `.uuid`. Use `.raw()` at an integer boundary. Check the optional result of `ColumnKind.from_raw` before using an external tag.

## Weft and Seam callbacks

`App.visit_routes`, the controller registration callbacks for `register_with`, `register_scoped_with`, `register_v2_with` and `register_v2_scoped_with`, and the frame and event callbacks to `SeamApp.run_with` accept `FnMut`. Capture mutable state directly. A closure that only reads captures still works. Keep borrowed state alive while the caller can invoke the callback.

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

## Weft and HTTP

Pass `message::ResponseWriteOptions { keep_alive: reuse, is_head: head }` to `Response.write_to` after the writer. Low-level head encoders take `h1::HeadOptions { content_len: length, chunked: chunks, keep_alive: reuse }`.

## Ownership

A list or byte buffer returned from a loop iteration can remain live during subsequent iterations. Reuse scratch space only when no caller can retain a view or ownership of its previous contents.
