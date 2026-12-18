# Framework C ABI — FW-A (PROPOSAL)

Status: split 2026-11-13; engine half (discovery, handles, status, threads/post, callbacks, strings, diag,
app core E-A1 step 2, windows/run E-A2 step 4, plugins) = [engine-abi.md](engine-abi.md), which wins on conflict.
Rescoped 2026-11-13 per engine-abi.md §Edits: this doc keeps only the framework provider half
(bundle/component/instance, slots, events, batches, models, reload, metadata JSON, generators) behind
`veyl_get_api(FRAMEWORK)`.
Design proposal 2026-11-13 (research lane). Not approved API. Inputs: F1-F15
([framework-direction.md](framework-direction.md)), [contract draft](../framework-contract-draft.md) §C ABI, §Store,
§Bundle, §Reload, §First slice (still the base), [precedents](../research/framework-precedents.md) ABI recs 1-9.
Bundle format, VM and store internals belong to FW-D; markup and `@bind` grammar to FW-B. This doc fixes only the
boundary those layers sit behind.

## Problem
- Engine reachable only from C3 internals. No exported symbol, no DLL target: `config/targets.json` builds only the
  windows-x64 executable; native kernels are C/Rust DLLs the engine consumes (`tools/build/windows.ps1:40,82`).
- F7/F14 need one generic, versioned C ABI. C++ and C3 hosts reach the engine only through it. Typed veneers generated
  from per-component metadata.
- F11 needs plugin registration for native behavior. F12 needs two-way binding visible in the ABI (revisions, queued
  writes). F13 needs `READ_ONLY`.

## Goals / non-goals
- Goals: stable C boundary (`veyl_get_api` + function tables; engine half in engine-abi.md); checked generational
  handles; explicit owned/borrowed rules; main-thread rule plus one thread-safe `veyl_post`; callbacks with drop;
  batches; per-type slots; events; two list models; schema hash; reload report; plugins; generators for C, C3, C++.
- Non-goals: bundle/VM/store implementation (FW-D), language spec (FW-B), AOT (gated on profiling, no ABI hooks),
  C#/Rust/Python veneers (later, same generator), host-supplied GPU devices/surfaces, multi-process isolation.
- Never claimed: memory safety, sandboxing, Arc-style sharing. Conventions plus runtime checks; checks stay on in
  optimized builds (AGENTS.md).

## Source facts (checked 2026-11-13)
Exists, design binds to it:
- Generational checked handles: `ownership::lease` Owner/Weak (registry identity + generation, slot retires at
  `ulong::max`, `src/core/ownership.c3:13-23,25-50`); `ElementId{tree,generation,slot}` (`src/ui/elements/tree.c3:40`);
  App observer/scope slots (`src/core/app.c3:35,61,317-325`).
- Entity clone/take/release/downgrade/upgrade (`src/core/entity.c3:124-143`) = model for owned ABI handles. `DropFn`
  shape (`app.c3:37`).
- Main-thread check `app.thread != os::thread_id()` → `WRONG_THREAD` (`app.c3:130,141`).
- Cross-thread wake: background completion publishes under mutex + sets `wake::Signal` (`src/core/background.c3:146-156`);
  process-lifetime weak directory (`background_waker.c3:1-38`); Win32 wait takes one extra HANDLE
  (`src/platform/windows/native/window.c:587`).
- Desktop Host `init` / `open(AnyView* root, title, w, h)` / `next(RoutedBatch*, wait, timeout)` / `draw` / `close`
  (`src/ui/window/desktop_host.c3:13,25,50,62,161,243`); caller drives loop. `AnyView` mount erasure
  (`src/ui/view/any.c3:8-12`).
- Lists: `Frame.uniform_list(UniformListSpec{count,item_height,overscan})` renders visible range only
  (`src/ui/elements/uniform_list.c3:8,59`); variable list `State.splice/reset` (`src/ui/list/behavior.c3:16`,
  `src/ui/list/cache.c3:43-45`).
- Keyed element state (`element_state.c3:14-25`). Custom element request/measure/phase/drop seam
  (`src/ui/elements/custom.c3:8-12`) = future paint-capable plugin seam.
- Text input `Controller{history, composition, composing}` (`src/ui/text_input.c3:7-14`) = F12 edit-buffer owner.
- ABI fact-check pattern: clang-AST generator (`tools/bindings/wgpu.py:1`) + facts TU (`tests/abi/generated_wgpu.c`);
  native `abi(field)` probes (`src/assets/codec.c3:7-15`); C hosts in `tests/native-smoke/`.

Missing:
- Exported symbol + DLL target; growable handle table (lease registries fixed 64 objects / 256 leases,
  `ownership.c3:9-10`); thread-safe post queue; schema/slots/store/bundle/VM (FW-D).
- **Tree capacity blocks FW-D/FW-F** (not ABI work): `LIMIT = 64` nodes, `DEPTH = 16`, 4 KiB text per frame
  (`tree.c3:227-238`, lead-verified) vs contract 100,000 mounted nodes. Also App `LIMIT` 64 (`app.c3:15`), max 8
  Dedicated threads (`dedicated.c3:7`).

## ABI surface
Engine half moved to [engine-abi.md](engine-abi.md) §C ABI shape (wins on conflict). This doc adds only
framework provider tables + handle kinds behind `veyl_get_api(FRAMEWORK, ...)`; all entries below are `veyl_`-prefixed.

**Discovery.** → engine-abi.md "Discovery" + "Provider registry" (one export `veyl_get_api(api, major, caller_size,
out)`; the framework registers its table from `@init` via `abi::provider`).

**Handles.** → engine-abi.md "Handles". Framework kinds BUNDLE, COMPONENT, INSTANCE, MODEL in provider range 16-63.

**Owned / borrowed.** → engine-abi.md "Owned / borrowed" (`_clone` = new handle slot, EA4). Framework: `_load`,
`_mount` also return owned handles; instance also owned by its window: `veyl_unmount` detaches, window close
unmounts; releasing last host reference does not unmount.

**Status.** → engine-abi.md "Status" (full numbered list, one number space in `veyl.h`, engine-owned; includes the
framework-only values this doc uses, reserved by name there).

**Diagnostics.** → engine-abi.md "Diagnostics" (process ring, one app per process; `VeylDiag` has no slot / event
fields). Framework slot / component / event ids go in the diag `code` and UTF-8 text via `abi::provider`; messages
never contain addresses.

**Strings/slices.** → engine-abi.md "Slices / strings" (`VeylStr`, `VeylBytes`, 1 MiB cap, copy-out reads). Framework
read: `veyl_get_string(inst, slot, char* buf, cap, size_t* len, uint64_t* rev)`. Epoch views later behind capability
bit (D5). `f64` finite else `NON_FINITE`.

**Callbacks.** → engine-abi.md "Callbacks" (`VeylCallback`, drop exactly once, D4). Framework addition: non-OK return
discards the dispatch's staged writes (D7); framework extends the drop matrix with unmount / model release.

**Threading.** → engine-abi.md "Threading" + "Re-entrancy" (`veyl_post` / posters are engine entries).

**Lifecycle.** → engine-abi.md "App / window / pump". Framework windows host a framework root `AnyView` through the
`abi::provider` window-root seam; `app_run` / `app_pump` / `window_create` are engine entries.

**Batches.** `batch_begin/commit/abort(app)`. Writes validated when issued; first failure poisons batch, commit
returns it and discards all. Outside a batch each set is its own transaction. Writes inside a callback join the
dispatch's transaction. A nested `batch_begin` returns `REENTRANT`. Equal-value writes neither dirty nor bump revision.

Every write is checked, including entries later overwritten. The final value of each slot is compared with its
pre-batch value and committed once. A stale participant or failed expression rolls back all participants,
including earlier components in the same window. An explicit batch preserves queued events and does not emit
individual callbacks. A changed immediate write enqueues its callback.

For rejected state writes `diag_get` returns code 5201. `source_index` is the zero-based write index and
`line` is the slot ID. The message names the field when available. If a failing expression combines multiple
writes, the diagnostic names the changed inputs on that component, identifies its first final write and
uses `UINT32_MAX` for the ambiguous slot.
Evaluation/events run after commit at next update; a set never dispatches synchronously.

**Mount.** `bundle_load(app, VeylBytes)` copies + FW-D validation. `component_find(bundle, VeylStr qualified_name,
uint64 interface_hash, VeylComponent* out)` → `SCHEMA_MISMATCH` (diag names first differing slot) or `NOT_FOUND`.
`mount(window, component, const VeylMountDesc*, VeylInstance* out)`; malformed initial mount leaves no partial
component. `unmount(inst)` cleanup once; inside the instance's own dispatch → deferred, `QUEUED`.

**Slots.** `uint32` ids from metadata; generated code bakes them, mount hash check makes that safe. Dynamic hosts:
`slot_find(component, name, type, uint32* id)`. Per type `set_/get_{bool,i64,f64,string,handle}(inst, slot, v,
uint64_t* rev)`, plus `set_none`/`get_present` for optionals. Records flattened into field slots in v1 (D15); whole
record replacement via batch. Kinds (F13): `state` (host + inline handlers), `prop` (parent; host is parent of a root
it mounted), `derived` (set → `READ_ONLY`).

**Revisions (F12).** Per-slot `uint64` revision bumps on each committed change; returned by set/get, carried by
change events. `@bind` engine owns edit buffer (`text_input` Controller). Host set during active edit/IME composition
follows binding metadata policy: `queue` (default, D6) → `QUEUED`, latest wins, applied after commit/blur, user
commit lands first (revision order user then host); `reject` → `EDIT_ACTIVE` + diagnostic.
`VEYL_EVENT_SLOT_CHANGED{slot, revision, origin}` fires only for `origin=USER` commits; host writes never echo.
Unchanged committed value keeps caret/selection.

**Events.** `on(inst, event_id, const VeylCallback*, VeylSub* out)`, `on_change(inst, slot, cb, out)`, `off(sub)`.
Each subscription clone owns a distinct handle. Both `off` and `handle_release` consume
only the supplied handle. The final release drops the callback once. During dispatch the
final release returns `VEYL_QUEUED` and defers the drop until delivery finishes. Explicit
unmount and app shutdown also end active subscriptions.
`VeylEvent{struct_size, instance (borrowed), event_id, slot, revision, origin, const VeylValue* args, uint32 n}`;
`VeylValue{uint32 type; union{u8,i64,f64,VeylStr,VeylHandle}}`. Queued, delivered after commit; nested dispatch →
`REENTRANT`.

**List models (F9).**
- (a) Engine-owned keyed (`list<Record>` slot; ≲1k rows aimed, hard cap 65,536): `list_splice(inst, slot, at,
  remove_n, const VeylRow* rows, n)`, `list_move(inst, slot, from, n, to)`,
  `list_update(inst, slot, at, const VeylRow*)`, `list_reset`.
  `VeylRow{struct_size, const VeylValue* fields, uint32 count}`. Duplicate key rejects whole op. Moves keep node
  identity + focus.
- (b) Host-pulled virtual: `model_create(app, const VeylModelDesc*{struct_size, row_type, key_type, initial_count,
  fill, ud1, ud2, drop}, VeylModel*)`, `set_model(inst, slot, model)`. `fill(ud1, ud2, first, n, VeylRowWriter*)` once
  per newly visible range, ~2x overscan over `uniform_list` (variable height later via `ui::list::State`). Writer valid
  only inside `fill`; writes outside `[first, first+n)` → `INVALID_ARGUMENT`; every row writes its key. Notifies (main
  thread): `model_inserted(m, at, n, new_count)`, `model_removed(m, at, n, new_count)`, `model_moved(m, from, n, to)`,
  `model_changed(m, at, n)`, `model_reset(m, new_count)`. Engine checks `old ± n == new_count` + bounds; mismatch →
  `MODEL_INCONSISTENT`, model unchanged, only `reset` recovers. Count cap 2^31−1. Key uniqueness checked among
  materialized rows only; duplicate diagnosed, row skipped.

**Schema hash + reload.** `interface_hash` = 64-bit FNV-1a over canonical metadata JSON (sorted keys, no whitespace)
of `{component, slots, events, records}` only; `format` + additive keys excluded so metadata minors keep the hash
(D10; framework-bundle.md B12). Template/style changes leave it unchanged → hot reload never touches
host code. Detects mismatch only, not authentication. `bundle_reload(app, VeylBytes, flags, VeylReloadReport*)`
validates candidate aside (contract §Reload), counts preserved/reset/dropped slots. Held instance with changed
interface hash → reload `SCHEMA_MISMATCH` naming slot; dev flag `ALLOW_INTERFACE_CHANGE` instead makes those
instances return `SCHEMA_MISMATCH` on use and emits `VEYL_EVENT_RELOADED{new_hash}`. Failed reload keeps committed
generation.

**Plugins (F11).** → engine-abi.md "Plugins (F11)" (registry, descriptor, caps, name rules, `BUSY`, drop; D9).
Framework keeps only the bundle side: import resolves by name + hash through the engine's plugin lookup, absent →
`MISSING_IMPORT`, different hash → `SCHEMA_MISMATCH`; register before the first importing bundle loads. `create` gets
the engine table + instance handle (borrowed); plugins call back only through the table. Same metadata JSON schema.
v1 behavior-only (input, slots, emit, children from markup); custom measure/paint later over `custom.c3`.

## Metadata contract + generators
Compiler (FW-C) emits one JSON per component, `"format": 1`; generators reject unknown major.
Counter (hash value illustrative; regenerated in FW-C step 3, framework-bundle.md B12):
```json
{"format":1,"component":"demo.Counter","interface_hash":"0x5c1fa3d2e8b47706",
 "slots":[{"id":0,"name":"count","kind":"state","type":"i64","default":0},
          {"id":1,"name":"label","kind":"derived","type":"string"},
          {"id":2,"name":"title","kind":"state","type":"string","bind":{"policy":"queue"}},
          {"id":3,"name":"items","kind":"prop","type":"model","row":"demo.Item","key":"id","mode":"virtual"}],
 "events":[{"id":0,"name":"clicked","args":[]}],
 "records":[{"name":"demo.Item","fields":[{"name":"id","type":"i64"},{"name":"name","type":"string"}]}]}
```
C (ground truth: engine `include/veyl/veyl.h` + framework `include/veyl/veyl_framework.h` excerpt + generated
`demo_counter.veyl.h`):
```c
typedef uint64_t VeylHandle; typedef VeylHandle VeylInstance; typedef int32_t VeylStatus;
typedef struct VeylStr { const char* ptr; size_t len; } VeylStr;
typedef struct VeylCallback { uint32_t struct_size; VeylStatus (*fn)(void*, void*, const VeylEvent*);
                              void* ud1; void* ud2; void (*drop)(void*, void*); } VeylCallback;
VEYL_EXPORT VeylStatus veyl_get_api(uint32_t api, uint32_t major, uint32_t caller_size, const void** out);
/* generated; hash illustrative, regenerated in FW-C step 3 */
#define DEMO_COUNTER_HASH 0x5c1fa3d2e8b47706ull
enum { DEMO_COUNTER_COUNT = 0, DEMO_COUNTER_LABEL = 1, DEMO_COUNTER_EV_CLICKED = 0 };
static inline VeylStatus demo_counter_set_count(const VeylFrameworkApi* api, VeylInstance i, int64_t v, uint64_t* rev)
{ return api->set_i64(i, DEMO_COUNTER_COUNT, v, rev); }
```
C3 (generated module over `bindings/c3/veyl.c3`; typed handles, statuses → faults, explicit release, no engine
internals):
```c3
module demo::counter;
import veyl;
const ulong HASH = 0x5c1fa3d2e8b47706;
struct Counter { veyl::Instance inst; }
fn Counter? mount(veyl::Window w, veyl::Bundle b) { return { veyl::mount(w, b, "demo.Counter", HASH)! }; }
fn ulong? Counter.set_count(self, long v) => veyl::set_i64(self.inst, 0, v);
fn String? Counter.label(self, Allocator a) => veyl::get_string(self.inst, 1, a); // derived: no setter emitted
fn veyl::Sub? Counter.on_clicked(self, veyl::EventFn f, void* ctx, veyl::DropFn drop = null) => veyl::on(self.inst, 0, f, ctx, drop);
fn void? Counter.release(&self) => self.inst.release();
```
C++17 header-only (`bindings/cpp/veyl.hpp` + generated `demo/counter.veyl.hpp`):
```cpp
namespace demo {
class Counter {
 public:
  static veyl::Result<Counter> mount(veyl::Window& w, veyl::Bundle& b);  // checks HASH
  veyl::Result<uint64_t> set_count(int64_t v) { return inst_.set_i64(0, v); }
  veyl::Result<std::string> label() const { return inst_.get_string(1); }  // derived: no setter
  template <class F> veyl::Result<veyl::Subscription> on_clicked(F&& f) { return inst_.on(0, std::forward<F>(f)); }
 private:
  veyl::Instance inst_;  // move-only; dtor -> veyl_handle_release; trampoline catches all -> CALLBACK_FAILED
};
}
```
`veyl::Subscription` RAII (dtor → `off`); closure boxed into `ud1`, `drop` deletes box; `std::string_view` in,
`std::string` out.

## Versioning / evolution
- C ABI v1.0. Minor = append function, struct field, status value, capability bit. Major = any removal, reorder, size
  or semantic change. Caller `struct_size` ≥ v1 size; larger accepted only if the unknown tail is all zero, else
  `UNSUPPORTED` (D16, engine-abi.md EA5 wins) → new fields zero-safe or capability-gated.
- Metadata JSON format 1: additive optional keys = minor; generators fail on unknown major / unknown required keys;
  goldens per generator.
- Plugin descriptor versioned by `abi_major` + `struct_size`. Bundle format + expression ISA versioned in FW-D; ABI
  exposes only `BUNDLE_INVALID`/`UNSUPPORTED`. FW-A persists nothing.

## Security review items (each with a test)
Owner per [engine-abi.md](engine-abi.md) §Security review points: engine owns 2, 3a, 4, 5, 6, 7, 8, 9-plugin
descriptors; framework owns 1, 3b, 9-hash, 10, plus its extensions of 5 and 6. Engine items listed for the tests the
framework extends.
1. (framework) Untrusted bundle bytes: 64 MiB cap before copy; copy before validation.
   `bundle_oversize_rejected_before_alloc`, `bundle_truncated_each_prefix` (FW-D extends).
2. (engine) Forged handles: `forged_handles_1e6_no_crash` (random u64 across every entry → `STALE_HANDLE`/
   `INVALID_ARGUMENT`); framework kinds join the same loop.
3. (3a engine) Strings/counts: UTF-8, 1 MiB cap, checked `n*size`. `utf8_invalid_rejected`, `string_cap_plus_one`.
   (3b framework) Models: splice/fill bounds, model count cap. `splice_overflow_n`, `fill_write_outside_range`,
   `notify_count_mismatch_rejected`.
4. (engine) Struct size: `short_struct_size_rejected`, `long_struct_tail_nonzero_unsupported` (EA5, replaces
   `long_struct_tail_ignored`), `unknown_major_rejected`.
5. (engine guard; framework adds batch / reload cases) Reentrancy: pump/run/batch_begin/reload in callback →
   `REENTRANT`; self-unmount + last release deferred. `reentrant_pump_rejected`, `self_unmount_in_handler_deferred`,
   `set_in_handler_joins_txn`.
6. (engine; framework extends the matrix with unmount / model) Callback lifetime: `drop_exactly_once_matrix` (off,
   unmount, model release, close, in-flight; no drop on failed register); `cpp_throw_becomes_callback_failed`.
7. (engine) Threading: `wrong_thread_every_entry` (iterate table from Dedicated thread), `post_after_close_app_closed`,
   `post_queue_full_keeps_ownership`, `queued_post_dropped_at_close`.
8. (engine) Diagnostics: `diag_truncation_and_no_pointers`.
9. Plugins: (engine) descriptor/metadata caps, name rules, `BUSY`: `plugin_release_busy`, `plugin_desc_short`.
   (framework) hash check: `plugin_hash_mismatch`. Plugins documented as trusted in-process code.
10. (framework) F12: `host_set_during_ime_queued`, `reject_policy_edit_active`, `no_echo_for_host_write`,
    `revision_order_user_then_host`.

## File map (FW-A lane owns all)
Engine-owned pieces (export, handle table, status, diag, strings, callbacks, post, app/window, plugins, `veyl.h`)
= engine-abi.md §File map; not listed here.
New: `include/veyl/veyl_framework.h` (hand-written ground truth, D11; same generator as `veyl.h`);
`framework/abi/*` (provider-side files: api table, bundle/component/instance, batch, slots, events, models, reload;
no export, registers through `abi::provider`), `types.c3` (generated mirror),
`runtime_seam.c3` (interface FW-D implements; fixture runtime until then); `bindings/c3/veyl.c3`;
`bindings/cpp/veyl.hpp`;
`tools/bindgen/{metadata.py,gen_c.py,gen_c3.py,gen_cpp.py,component.schema.json}` (ABI facts come from engine
`tools/bindings/veyl_abi.py`, which also generates `veyl_framework.abi.json`);
`tools/build/framework.ps1` (builds into `veyl.dll`, no second DLL; single-dll.md D3b).
Tests: `tests/abi/veyl_framework_facts.c`,
`tests/framework/abi/*.c3`, `tests/framework/hosts/{counter_cpp.cpp,counter_c3.c3}` (`negotiate.c` = engine,
`tests/abi/hosts/`), `tests/tools/test_bindgen.py` + goldens `tests/data/bindgen/`.
Changed: none engine-side from this doc (post wake + `desktop_host.c3` pump hook = engine-abi.md §File map).
Lead-only: `config/targets.json`, `tools/build/windows.ps1`, `tests/unit/runner.c3`, `tests/support/main.c3`,
`docs/port-progress.json`.

## Steps (one session each)
1. Removed: header, C3 mirror, DLL export spike, `veyl_get_api`, status, handle table → engine-abi.md E-A1 steps 1-2.
2. Removed: thread check, diagnostics ring, strings, callbacks, poster/post + wake → engine-abi.md E-A1 steps 2-3.
3. Mount only (needs E-A2 provider seam, FW-A ← E-A2): runtime seam + fixture component; mount, unmount, find,
   `slot_find` over the `abi::provider` window-root seam. App / window / run / pump = engine-abi.md E-A2 step 4.
   Check: `mount_hash_mismatch_names_slot`, `malformed_mount_no_partial`, `unmount_cleanup_once`; hidden window
   open/close, live-handle count back to zero.
4. Per-type set/get, revisions, `READ_ONLY`, batches, events, reentrancy.
   Check: item 5; `derived_set_read_only`, `batch_poison_discards_all`, `equal_write_no_rev_bump`,
   `events_after_commit_only`.
5. F12 over `text_input` Controller: queue/reject, echo suppression, caret kept.
   Check: item 10 with simulated composition; real IME = FW-F, recorded deferred, never passed.
6. List models: engine-owned keyed + host-pulled virtual over `uniform_list`.
   Check: `duplicate_key_rejects_op`, `move_preserves_identity_focus`, `notify_count_mismatch_rejected`,
   `fill_once_per_new_range` (count fills scrolling 10k rows), `fill_write_outside_range`.
7. Schema-hash reload report only (plugin registry = engine-abi.md E-A2 step 6). Security review.
   Check: item 9-hash (`plugin_hash_mismatch`); `reload_impl_change_keeps_handles`, `reload_interface_change_rejected`,
   `allow_interface_change_emits_reloaded`.
8. Metadata schema, three generators, counter hosts in C3 and C++ over fixture runtime. Phase-end security review.
   Check: goldens; C++ `/std:c++17 /W4 /WX`; C3 host builds; both hosts run counter (click → set → derived label).

## Verification
- Every step: focused `-Fast`, then optimized with lifetime checks on, then `check-portable`. New guards shown failing
  on old code.
- Phase end: frozen suites, `build-prototype --headless --hidden-verify`, DLL + both hosts.
- Measured, not claimed: FFI crossings per click and per scroll frame, `veyl_post` wake latency (engine-abi.md
  measures it).

## Risks
- C3 toolchain DLL export with C3 runtime/allocator inside: engine-abi.md E-A1 step 1 spike (EA9); fallback static
  link + import shim.
- Tree capacity (64 nodes, 4 KiB text) blocks FW-F → engine-side fix scheduled before FW-D.
- Generator drift: one metadata schema + goldens per generator.
- GC host holding callbacks past close: drop-at-close + `APP_CLOSED`.

## Open calls (defaults taken)
- D1: prefix `veyl_` / `Veyl` / `VEYL_`, DLL `veyl.dll` (K4; was `ui_` / `Ui` / `UI_`, `gpui_c3_ui.dll`; engine-abi.md).
- D2: handle split kind 8 / gen 24 / index 32; retire at max generation.
- D3: one app per process in v1; multi-app later via APP field.
- D4: callback ownership transfers only on OK.
- D5: copy-out reads only in v1; epoch views later behind capability bit.
- D6: `@bind` default `queue`, latest wins; `reject` opt-in.
- D7: failing callback discards its staged writes.
- D8: key types i64 + string; engine-owned list cap 65,536; virtual cap 2^31−1.
- D9: plugins statically registered by host; engine never loads a library named by a bundle; v1 behavior-only.
- D10: 64-bit FNV-1a over canonical JSON; mismatch detection, not authentication.
- D11: hand-written header is ground truth; C3 mirror + facts generated via clang AST.
- D12: C++17 `veyl::Result<T>`; no exceptions required; trampolines catch.
- D13: both blocking `app_run` and host-driven `app_pump`.
- D14: `veyl_post` shares App wake signal (Win32 wait takes one HANDLE); second handle only if measured costly.
- D15: records flattened into field slots in v1.
- D16: larger `struct_size` accepted only with an all-zero unknown tail, else `UNSUPPORTED` (was "tail ignored";
  engine-abi.md EA5 wins); new fields zero-safe or capability-gated.
