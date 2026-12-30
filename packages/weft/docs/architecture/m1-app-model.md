> **Superseded (historical M1 record):** Additive controller/config startup notes below are superseded by `after_config<T>` and the breaking cutover in [`../migration-guide.md`](../migration-guide.md).

# Weft M1 Architecture: Production App Model (D7 + D1 + D2 + D3)

Status: Proposed (Phase A Design)  
Scope: `packages/weft` — `weft::di` (D2), `weft::config` (D3), `weft::host` (D1 + D7), integration with `weft::router`, `weft::controller`, `weft::h3`.

---

## 1. Module Layout & Integration Overview

M1 adds three modules under `packages/weft/src/` and re-exports public types through `packages/weft/src/lib.agni` without breaking standalone `weft::App` usage:

| Module | File | Responsibility |
| --- | --- | --- |
| `weft::di` | `packages/weft/src/di.agni` | Service lifetimes (`singleton`, `scoped`, `transient`), `ServiceCollection`, `ServiceProvider`, `ServiceScope`, `@weft::Inject`, startup graph validation |
| `weft::config` | `packages/weft/src/config.agni` | Layered `ConfigBuilder` (TOML, JSON/JSONC, env `APP__`, CLI `--k=v`, programmatic overrides), deep merge, `@weft::Section` typed binding + validation, secret redaction |
| `weft::host` | `packages/weft/src/host.agni` | `HostBuilder`, `Host`, D7 eager validation & bind-before-listen pipeline, `on_start`/`on_stop` lifecycle hooks, `host.run(&ctx)`, `host.run_until_signal()` |
| `weft::router` | `packages/weft/src/router.agni` | Additive `ConfigErrorKind` variants; `RequestContext` DI scope helpers (`service<T>`, `try_service<T>`, `shared_service<T>`, `create_service<T>`) |
| `weft::controller` | `packages/weft/src/controller.agni` | Shared `bind_input` / `decode_and_validate_json` / route helpers reused by `Host` for DI-wired singleton and per-request scoped controllers |
| `weft::lib` | `packages/weft/src/lib.agni` | Facade `pub import` re-exports (`Host`, `HostBuilder`, `ServiceCollection`, `ServiceProvider`, `ServiceScope`, `Lifetime`, `Inject`, `ConfigBuilder`, `ConfigSnapshot`, `ConfigBind`, `Options`, `Section`, `Key`, `Secret`, `DenyUnknown`, ...) |

### 1.1 Additive `ConfigErrorKind` Variants (`router.agni`)

Existing variants (`invalid_route`, `duplicate_path_param`, `multiple_body_binders`, `unknown_path_param`, `missing_path_binding`, `policy_violation`) stay unchanged. M1 appends:

- `missing_dependency` — required service dependency is unregistered.
- `dependency_cycle` — cycle in dependency graph (`A -> B -> ... -> A`).
- `captive_dependency` — `singleton` depends directly or transitively (through `transient`) on a `scoped` service.
- `duplicate_service` — duplicate registration via strict `add_*` methods.
- `service_build_failed` — singleton factory or `@weft::Inject` construction failed at startup.
- `config_load` — file I/O, TOML/JSON parse, env UTF-8, or CLI syntax error.
- `config_bind` — section binding error (type mismatch, overflow, invalid duration, missing required field, unknown key under `@DenyUnknown`).
- `config_validation` — `std::validate` constraints or custom `Validate` check failed on bound config struct.
- `host_lifecycle` — listener bind failure, invalid bind address literal, or `on_start` hook failure.

### 1.2 Standalone `App` Backward Compatibility

Plain `weft::App` retains all existing constructors, routing, middleware, policies, controllers, static files, WebSockets, and `serve*` methods. When an `App` runs without `Host` (direct `app.dispatch(req)` or `App.serve(...)`):
- `RequestContext` has no DI scope attached; calls to `ctx.try_service<T>()` return `null`.
- All 27 existing M0 unit/integration tests and 5 reject fixtures continue compiling and passing unchanged.

---

## 2. D2 — Dependency Injection (`weft::di`)

### 2.1 Core Types & Lifetimes

```agni
pub enum Lifetime: u8 impl fmt::Describe {
    singleton = 0,
    scoped,
    transient,
}
```

| Type | Ownership / Thread Safety | Role |
| --- | --- | --- |
| `ServiceCollection` | Mutable builder (`Send`/owned single-thread setup) | Collects service registrations, dependency edges, and `@Inject` constructors prior to `build()` |
| `ServiceProvider` | `impl unsafe Share, unsafe Transfer` (wraps `AtomicShared<ProviderInner>`) | Immutable validated root container holding eagerly constructed singletons and scoped/transient factories |
| `ServiceScope` | Single-request handle (`ref struct` or request-local struct inside `RequestContext`) | Holds root `ServiceProvider` clone + lazily created per-request scoped service slots; dropped at end of request |

### 2.2 Ownership & Non-`Copy` Storage Model in Agni

Agni has no `Clone` interface and structs containing `String`, `ArrayList`, `Mutex`, or sockets are non-`Copy`. DI solves sharing cleanly with `std::sync::AtomicShared<T>`:

1. **Canonical Singleton & Scoped Entries (`T`)**:
   - `add_singleton<T: Share + Transfer>(...)` and `add_scoped<T>(...)` store resolved instances inside `AtomicShared<T>`.
   - Borrowed access (`provider.get<T>(): &T from self`, `scope.get<T>(): &T from self`, `ctx.service<T>(): &T from self`) returns `&T` directly with zero allocation or cloning.
2. **Automatic `AtomicShared<T>` Handle Alias**:
   - Whenever `T` is registered with lifetime `singleton` or `scoped`, `ServiceCollection` **also registers an automatic alias descriptor** for `reflect::type_id<AtomicShared<T>>()` pointing to `alias_of = reflect::type_id<T>()` (`effective_lifetime = T`'s lifetime).
   - Resolving `AtomicShared<T>` clones the shared handle (`(*shared).clone()`). Thus controllers and other services can declare non-`Copy` shared dependencies directly via `@weft::Inject db: AtomicShared<DbPool>` or `@weft::Inject req_tx: AtomicShared<RequestTracker>`.
3. **Owned By-Value Resolution (`T`)**:
   - `transient` services create a fresh owned `T` on every resolution (`@weft::Inject svc: MyTransient` or `ctx.create_service<MyTransient>()`).
   - `Copy` singletons registered via `add_singleton_copy<T: Copy + Share + Transfer>(...)` may also be injected by value `@weft::Inject val: T`.
   - Injecting a non-`Copy` `singleton` or `scoped` type `T` directly by value (instead of `AtomicShared<T>`) is rejected cleanly via compile-time interface bounds (`InjectableByValue`) or graph error (`captive`/storage error) rather than risking shallow bitwise copies.

### 2.3 Annotations, `InjectField`, & Auto-Wiring (`@weft::Inject`)

```agni
/// Marks a struct field to be auto-wired by `weft::di`.
@meta::annotation("field")
pub struct Inject {}

/// Marks an optional `Option<X>` field; injects `null` if `X` is unregistered.
@meta::annotation("field")
pub struct InjectOptional {}

/// Compile-time field contract satisfied by every auto-injected field type `F`.
pub interface InjectField {
    fn inject_dep_type_id(): TypeId { return reflect::type_id<Self>(); }
    fn inject_dep_type_name(): StringView { return reflect::type_name<Self>(); }
    fn inject_is_optional(): bool { return false; }
    fn inject_resolve(scope: &ServiceScope, consumer: StringView, field: StringView): Self fails ConfigError { ... }
}
```

Builtin `InjectField` implementations eliminate manual boilerplate for shared/optional handles and scalars:
- `AtomicShared<T: InjectField> impl InjectField` — resolves shared handle (`singleton` or `scoped`) via `scope.shared<T>()` (services/controllers injected as `AtomicShared<S>` declare 1-line `S impl InjectField;` using all default method bodies).
- `Options<T> impl InjectField` — resolves immutable config wrapper `Options<T>`.
- `Option<T: InjectField> impl InjectField` — sets `inject_is_optional() = true`, forwards `T.inject_dep_type_id()`, and resolves cleanly as `null` when `T` is unregistered or `Some(try T.inject_resolve(...))` when registered (zero `X`/`Option<X>` layout punning or UB).
- Built-in scalars (`bool`, ints, floats, `String`) and user transient structs (`MyTransient impl InjectField;`, inheriting default `inject_resolve` via `scope.resolve_owned<Self>()`).

**How `meta::fields<T>()` builds an auto-wired `T`:**

1. `static_assert(!meta::has_hidden<T>(), "DI auto-wired types require all fields pub or @meta::fields(\"all\")");`
2. Registration iterates bounded `const for <F: InjectField>(f in meta::fields<T>())` to build `ArrayList<DepEdge>` at registration time:
   - If `f.has<Inject>()`: record required edge `(field_name: f.name(), dep_id: F.inject_dep_type_id(), dep_name: F.inject_dep_type_name(), optional: false)`.
   - Else if `f.has<InjectOptional>()`: enforce `F.inject_is_optional()` (deferred error if applied to a non-`Option` field) and record optional edge `(optional: true)`.
   - Else: push deferred `ConfigError(.service_build_failed, meta::of<T>().name(), "field missing @weft::Inject annotation")`.
3. Factory construction executes `build_injected<T: meta::Record>(scope: &ServiceScope, consumer: StringView): T fails ConfigError`:
   - Allocates `var slot = memory::Uninit<T>.new();` and `var init_mask = FieldMask.new(field_count);` (supports >64 fields via `u64` inline + overflow words).
   - Iterates `const for <F: InjectField>(f in meta::fields<T>())`:
     - Calls `F.inject_resolve(scope, consumer, f.name())`.
     - On `ok(val)`: writes `val` at `slot.as_mut_ptr() + f.offset()`, sets bit `f.index()` in `init_mask`.
     - On `err(e)`: runs cleanup loop over `const for <G: InjectField>(g in meta::fields<T>())` reading & dropping **only** fields whose bit in `init_mask` is set (`let _ = gp.read();`), then returns `err(e)` without calling `assume_init()`.
   - When all fields succeed, returns `ok(slot.assume_init())`.

### 2.4 `ServiceCollection` Registration API

All `add_*` methods share a fluent/error-accumulating builder pattern (errors surfaced deterministically in `build()`), alongside `try_add_*` (first-wins no-op if `TypeId` exists) and `replace_*` (unconditional overwrite):

- **Manual Factories**:
  - `add_singleton<T: Share + Transfer, F: Fn(&ServiceProvider): T + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_singleton_err<T: Share + Transfer, F: Fn(&ServiceProvider): Result<T, ConfigError> + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_singleton_instance<T: Share + Transfer>(self: &mut Self, instance: T)`
  - `add_singleton_copy<T: Copy + Share + Transfer, F: Fn(&ServiceProvider): T + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_scoped<T, F: Fn(&ServiceScope): T + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_scoped_err<T, F: Fn(&ServiceScope): Result<T, ConfigError> + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_transient<T, F: Fn(&ServiceScope): T + Share + Transfer>(self: &mut Self, factory: F)`
  - `add_transient_err<T, F: Fn(&ServiceScope): Result<T, ConfigError> + Share + Transfer>(self: &mut Self, factory: F)`
- **Declarative `@weft::Inject` Auto-Wiring**:
  - `add_singleton_auto<T: meta::Record + Share + Transfer>(self: &mut Self)`
  - `add_scoped_auto<T: meta::Record>(self: &mut Self)`
  - `add_transient_auto<T: meta::Record>(self: &mut Self)`
- **Explicit Dependency Edges for Manual Factories**:
  - Registration returns a lightweight `pub ref struct ServiceReg { owner: &mut ServiceCollection; node_id: TypeId; }` (`from self` borrow methods): `services.add_singleton<UserRepo>(...).depends_on<DbPool>()` so whole-graph startup validation covers manual closures alongside `@weft::Inject` structs.
- **Variants**:
  - `try_add_singleton*`, `try_add_scoped*`, `try_add_transient*`
  - `replace_singleton*`, `replace_scoped*`, `replace_transient*`

### 2.5 Startup Graph Validation Algorithm (`ServiceCollection.build(): ServiceProvider fails ConfigError`)

Executed in five deterministic passes before any socket is bound:

1. **Deferred Registration Errors**: Fail immediately if any `add_*` call recorded `duplicate_service` or non-`@Inject` fields in an auto-wired record.
2. **Missing Dependency Pass**: For every node `u` and every required edge `u -> v` (resolving aliases `AtomicShared<X> -> X`), verify target `v` exists in the node table. Otherwise fail with `ConfigErrorKind.missing_dependency`, naming `u` (type + field) and `v`.
3. **Cycle Detection (3-Color DFS + Topological Order)**:
   - Traverse all nodes with `0 = unvisited`, `1 = visiting`, `2 = visited` plus active DFS path stack.
   - Reaching a `visiting` node reconstructs the minimal cycle chain (`UserService -> AuthService -> TokenService -> UserService`) and fails with `ConfigErrorKind.dependency_cycle`.
   - Post-order emissions yield topological build order `[leaves ..., dependents]`.
4. **Transitive Captive Dependency Pass**:
   - Compute boolean `reaches_scoped[u]` in topological order (leaves first):
     - `reaches_scoped[u] = (u.lifetime == .scoped)` OR (`u.lifetime == .transient` AND `any child v of u has reaches_scoped[v] == true`).
     - Recording `scoped_witness[u]` (first downstream path reaching a `scoped` node) gives pinpoint diagnostics.
   - For every node `u` with `u.lifetime == .singleton`: if any child `v` has `reaches_scoped[v] == true`, fail with `ConfigErrorKind.captive_dependency`, reporting full chain (e.g., `SingletonCache -> TransientHelper -> ScopedDbSession`).
   - Note: `scoped -> transient -> scoped` is explicitly allowed.
5. **Singleton Construction & Lazy-Resolve States Inside `build()`**:
   - During `build()`, each canonical `singleton` descriptor carries a build state atomic (`0 = UNBUILT`, `1 = BUILDING`, `2 = BUILT`) and construction slot inside `ProviderInner`.
   - Pass 5 iterates topological order; if manual singleton `A`'s factory calls `sp.get<B>()` without having declared `.depends_on<B>()`:
     - If `B` is `BUILT`: returns cached `&B`.
     - If `B` is `UNBUILT`: transitions `B` to `BUILDING`, invokes `B`'s factory recursively, promotes `B` to `BUILT`, and returns `&B`.
     - If `B` is `BUILDING`: returns `ConfigErrorKind.dependency_cycle` cleanly (caught during `build()`, never panics or loops).
     - If `B` is `scoped` / `transient`: returns `ConfigErrorKind.captive_dependency` cleanly.
   - Once `build()` completes, every singleton slot is permanently `BUILT` (`AtomicShared<T>` stored immutably), so runtime `sp.get<T>()` during HTTP request serving is wait-free and lock-free.

### 2.6 Per-Request `ServiceScope` & `RequestContext` Accessors

- **Lock-Free Scoped Factory Execution & Reverse Drop Order**:
  - `ServiceScope` guards its `instances: ArrayList<ScopedEntry>` (stored in creation order) and `visiting: ArrayList<TypeId>` stack under a `Mutex`.
  - Resolving a scoped `T`:
    1. Lock `state` -> if `tid` exists in `instances`, extract stable heap pointer / clone handle, unlock, and return immediately.
    2. If `tid` is present in `visiting`: unlock and return `ConfigErrorKind.dependency_cycle` (detects manual nested `scope.get<A>()` cycles cleanly).
    3. Push `tid` to `visiting` and **UNLOCK** before invoking the factory closure (so nested `scope.get<Dep>()` calls never deadlock!).
    4. Execute factory outside the lock; re-lock, remove `tid` from `visiting` (both on `ok` and `err`), insert newly created `ScopedEntry` (if not already populated) into `instances`, and unlock.
  - Because each `ScopedEntry` stores a heap-allocated `AtomicShared<T>` (stable heap address regardless of `ArrayList` resizing), `&T from self` borrows on `RequestContext` stay sound across subsequent `ctx.service<U>()` calls.
  - **`drop fn ServiceScope`** destroys `instances` in **reverse creation order** (`(len - 1)..=0`), ensuring scoped dependents drop before their scoped dependencies.
- **`RequestContext` Methods**:
  - `pub fn RequestContext.service<T>(self: &Self): &T from self` — asserts active scope exists and `T` is registered as singleton/scoped (intended for handler code; checks singleton wait-free first, then per-request scope).
  - `pub fn RequestContext.try_service<T>(self: &Self): &T? from self` — returns `null` if no scope attached or `T` unregistered/non-resolvable.
  - `pub fn RequestContext.shared_service<T>(self: &Self): AtomicShared<T> fails ConfigError` — returns an owned cloned `AtomicShared<T>` handle (avoids holding an `&RequestContext` borrow across `ctx.read_body()` / `&mut RequestContext` calls).
  - `pub fn RequestContext.create_service<T>(self: &Self): T fails ConfigError` — constructs a `transient` (or auto-wired) `T` on demand inside the active scope.
- **End-of-Request Cleanup**: `ServiceScope` is stored in `RequestContext` (`di_scope: ServiceScope?`), attached by `Host`'s outer middleware before `next.run(ctx)` and dropped deterministically inside `drop fn RequestContext`, releasing all request-scoped instances before the worker moves to the next keep-alive request.

---

## 3. D3 — Typed Layered Configuration (`weft::config`)

### 3.1 Intermediate AST & Deep-Merge Model (`ConfigValue`)

TOML (`std::encoding::toml::Value`) and JSON (`std::json::Value`) normalize into a unified `ConfigValue` tree:

```agni
pub enum ConfigValue {
    null_val,
    bool_val { pub value: bool },
    int_val { pub value: i64 },
    float_val { pub value: f64 },
    str_val { pub value: String },
    list_val { pub items: ArrayList<ConfigValue> },
    table_val { pub entries: ArrayList<ConfigEntry> },
}

pub enum ValueOrigin: u8 {
    default_layer = 0,
    file_toml,
    file_json,
    env_var,
    cli_arg,
    override_layer,
}
```

Each leaf/table node tracks `origin: ValueOrigin` and `source_label: String` (file path, env var name `APP__SERVER__PORT`, or CLI flag `--server.port`). Knowing `origin` enables:
- **Strict typing for structured files** (`toml` / `json` / `jsonc`: string `"8080"` does NOT silently coerce into `u16`).
- **Controlled coercion for string-only layers** (`env_var` and `cli_arg`: `"8080" -> u16`, `"true"/"1"/"yes"` -> `bool`, `"15s" -> Duration`, `"a,b,c"` or `["a","b"]` -> `ArrayList<String>`).

**Deep-Merge Rules** (applying layer `B` over `A`):
- `table_val + table_val`: merge recursively by key; keys present only in `A` are preserved; matching keys merge/replace recursively; new keys append.
- Any non-table type or mismatched type (`list_val`, scalars, `null_val`): `B` replaces `A` completely.

### 3.2 Configuration Layers & Precedence

Lowest to highest priority:

1. **Struct Defaults**: Baseline record initialized via `ConfigBind.default_config()` + `@DefaultStr` / `@DefaultInt` / `@DefaultBool` / `@DefaultFloat` field annotations.
2. **TOML Files** (`add_toml_file(path, required: bool)`): Read via `std::fs::read_to_string`, parsed with `std::encoding::toml::parse`. Missing file is ignored only when `required == false` (`io::ErrorKind.not_found`); parse error or non-`not_found` I/O failure always yields `ConfigErrorKind.config_load`.
3. **JSON / JSONC Files** (`add_json_file(path, required)`, `add_jsonc_file(path, required)`): Read via `std::fs::read_to_string`, parsed with `std::json::parse_bytes(text.bytes(), &opts)` (`Options.new()` or `Options.jsonc()` with comments + trailing commas). Rejects duplicate keys (`Duplicates.reject`).
   - Note: `add_toml_file` / `add_json_file` / `add_jsonc_file` may be interleaved in any call order; later file calls override earlier file calls.
4. **Environment Variables** (`add_env(prefix: StringView)`):
   - Reads `std::env::vars()`. Non-UTF-8 keys/values matching `prefix` return `ConfigErrorKind.config_load` (`invalid_data`) without leaking the raw bytes.
   - Normalizes keys: strip `prefix` (e.g. `"APP__"`), split on `"__"`, lowercase ASCII segments -> nested table path (`APP__SERVER__READ_TIMEOUT=15s` -> `server.read_timeout = "15s"`).
   - Indexed array segments (`APP__ORIGINS__0`, `APP__ORIGINS__1`, ...) must be dense zero-based (`0..N`) without gaps or mixed non-numeric keys in the same table (sparse indices or mixed keys fail `config_load`). JSON array literals (`["a","b"]`) also bind cleanly to `ArrayList<T>`.
5. **CLI Arguments** (`add_cli_args(args: Slice<String>)` / `add_process_args()` using `std::env::args()`, skipping `argv[0]`):
   - Grammar:
     - `--a.b.c=value`: binds `a.b.c = value` (empty string preserved after `=`).
     - `--a.b.c value`: when next arg exists and does not start with `--` (or single `-` flag, unless `--` stopped flags), binds `a.b.c = value`.
     - `--flag`: standalone flag without following value sets `flag = "true"`.
     - `--no-flag`: sets `flag = "false"`.
     - `--`: terminates flag parsing; remaining args are ignored/left unparsed.
     - Single positional tokens without `--` or dangling `--key=`? Empty `--` / malformed `--=v` fails `config_load`.
6. **Programmatic Overrides** (`set_str`, `set_int`, `set_bool`, `set_float`, `set_value` on dotted paths): Highest priority, ideal for tests and dynamic overrides.
7. **`${ENV}` Interpolation**: Evaluated on resolved string leaves during `ConfigBuilder.build()` (`${VAR}` requires env var present -> `config_load` if unset; `${VAR:-default}` supplies fallback if unset or empty; `$${LIT}` produces literal `${LIT}`; recursive expansion capped at depth 8 -> `config_load` on cycle). Values at `@Secret` / secret-suffix paths never echo expanded raw secrets in error details.

### 3.3 Typed Binding Annotations & `ConfigBind`

```agni
/// Binds a config struct from a named configuration section (`"server"`, `"db.primary"`, `""` for root).
@meta::annotation("struct")
pub ref struct Section { pub name: StringView; }

/// Overrides the config key name for a struct field (defaults to field identifier).
@meta::annotation("field")
pub ref struct Key { pub name: StringView; }

/// Marks a string/secret field for automatic `[REDACTED]` masking in dumps & diagnostics.
@meta::annotation("field")
pub struct Secret {}

/// Rejects unknown keys present in this section's `ConfigValue` table.
@meta::annotation("struct")
pub struct DenyUnknown {}

/// Field-level default annotations applied over `ConfigBind.default_config()`.
@meta::annotation("field") pub ref struct DefaultStr   { pub value: StringView; }
@meta::annotation("field") pub struct    DefaultInt   { pub value: i64; }
@meta::annotation("field") pub struct    DefaultBool  { pub value: bool; }
@meta::annotation("field") pub struct    DefaultFloat { pub value: f64; }
```

**`ConfigBind` Interface (auto-derived default for any `meta::Record`)**:

```agni
pub interface ConfigBind {
    fn default_config(): Self {
        return default_config_record<Self>();
    }
    fn bind_config(val: &ConfigValue, path: StringView): Self fails ConfigError {
        return bind_config_record<Self>(val, path);
    }
}
```

Built-in `impl ConfigBind` covers:
- Signed/unsigned integers (`i8`, `i16`, `i32`, `i64`, `isize`, `u8`, `u16`, `u32`, `u64`, `usize`) with exact range checking (e.g. `70000` into `u16` -> `config_bind` at path `server.port`).
- `f32`, `f64` (rejecting non-finite NaN/Inf on parse), `bool`, `String`.
- `std::time::Duration` (integer milliseconds OR suffix string: `ns`, `us`, `ms`, `s`, `m`, `h`, e.g. `"500ms"`, `"15s"`).
- `std::net::addr::SocketAddr`, `IpAddr`.
- `Option<T: ConfigBind>` (`null_val` or absent key -> `null`; present -> `T.bind_config`).
- `ArrayList<T: ConfigBind>` (each element path formatted `path[0]`, `path[1]`, ...; env string coercion accepts JSON array `[...]` or comma-separated scalars for primitive lists).
- Nested user structs: one-line opt-in `MyNestedCfg impl ConfigBind;` inherits `default_config_record<Self>()` and `bind_config_record<Self>(...)`!

**Binding & Validation Semantics (`ConfigSnapshot.bind<T>(): T fails ConfigError`)**:
1. Lookup section table from `@weft::Section.name` (supports dotted section paths like `"database.primary"`). If section absent: use empty table so structs where every field has defaults or `Option<T>` still bind cleanly; if non-table value is at section path -> fail `ConfigErrorKind.config_bind`.
2. If `T` carries `@weft::DenyUnknown`, compare table keys against known field/key names -> fail `config_bind` naming offending key path.
3. Construct baseline via `T.default_config()` applying any `@DefaultStr`/`@DefaultInt`/`@DefaultBool`/`@DefaultFloat` annotations.
4. For each field `f` in `meta::fields<T>()`: if key exists in table, bind via `F.bind_config(entry_val, full_path)`; track `@Secret` paths on `ConfigSnapshot` automatically. (Note: required fields without `@Default*` / non-`Option` missing from config can be flagged via `@validate::NonBlank` / `@validate::Positive` / `@Required` — let's provide `@weft::Required {}` field annotation to fail `config_bind` with `"missing required config key"` whenever absent from merged layers!)
5. Run `std::validate::validate<T>(&bound)` if `T: Validate`, else `std::validate::validate_fields<T>(&bound)`. Any violations map to `ConfigErrorKind.config_validation` formatting dotted config field paths (`server.port: must be in [1, 65535]`).

### 3.4 Secret Redaction & DI Integration

- **Read-Only DI Registration (`host.configure<T>()` / `host.configure_with<T, V>(validator)`)**:
  - Registers `T` as an immutable `singleton` in `ServiceCollection` (and therefore automatically provides `&T` via `ctx.service<T>()` + `AtomicShared<T>` via `@weft::Inject` + `Options<T>` wrapper struct `{ inner: AtomicShared<T> }` with `.get(): &T from self`).
- **Pre-Registered Secret Paths & Redaction Rules**:
  - `ConfigBuilder.register_secrets<T>()` (called by `host.configure<T>()` / `config.register_section<T>()` **before** `ConfigBuilder.build()`) walks `meta::fields<T>()` recursively and pre-registers all `@weft::Secret` dotted paths (e.g. `"auth.jwt_secret"`), alongside explicit `config.mark_secret("...")` calls and heuristic leaf suffixes (`secret`, `password`, `passwd`, `token`, `api_key`, `private_key`, `connection_string`).
  - `ConfigSnapshot` stores the sorted deduplicated `secret_paths: ArrayList<String>` immutably at `build()` time (never mutated through `&ConfigSnapshot`).
  - `ConfigSnapshot.redacted_summary(): String` and `bind<T>()` pass/consult `is_secret_path(path, redacted_flag)` so `@Secret` values always print `"[REDACTED]"` — even before `bind<T>()` is invoked — and `ConfigError` diagnostics for secret or missing-env interpolation paths emit `"invalid value at <path> (value redacted)"`.

---

## 4. D1 + D7 — `Host`, `HostBuilder`, and Lifecycle (`weft::host`)

### 4.1 `HostBuilder` & `Host` API

```agni
pub type StartHookFn = own Fn(&ServiceProvider, &Context): Result<void, ConfigError>;
pub type StopHookFn  = own Fn(&ServiceProvider, &Context): void;

pub struct LifecycleHook {
    pub name: String;
    pub start: StartHookFn?;
    pub stop: StopHookFn?;
}
```

**`HostBuilder` methods:**
- `Host.builder(): HostBuilder`
- Configuration:
  - `config(self: &mut Self): &mut ConfigBuilder`
  - `add_toml_file(self: &mut Self, path: StringView, required: bool)`
  - `add_json_file(self: &mut Self, path: StringView, required: bool)`
  - `add_jsonc_file(self: &mut Self, path: StringView, required: bool)`
  - `add_env(self: &mut Self, prefix: StringView)`
  - `add_cli_args(self: &mut Self, args: Slice<String>)`
  - `add_process_args(self: &mut Self)`
  - `configure<T: meta::Record + Share + Transfer + ConfigBind>(self: &mut Self)`
  - `configure_validated<T: meta::Record + Share + Transfer + ConfigBind, V: Fn(&T): Result<void, ConfigError> + Share + Transfer>(self: &mut Self, check: V)`
- DI & Controllers:
  - `services(self: &mut Self): &mut ServiceCollection`
  - `app(self: &mut Self): &mut App`
  - `with_limits(self: &mut Self, limits: ServerLimits)`
  - `add_controller<C: meta::Record + Share + Transfer>(self: &mut Self)` (singleton controller resolved/built via DI; graph-validated)
  - `add_scoped_controller<C: meta::Record>(self: &mut Self)` (per-request scoped controller constructed inside `ServiceScope` on each dispatch)
  - `add_controller_in<C: meta::Record + Share + Transfer>(self: &mut Self, group: &ControllerGroup)`
  - `add_scoped_controller_in<C: meta::Record>(self: &mut Self, group: &ControllerGroup)`
- Listeners & Drain:
  - `bind_http(self: &mut Self, addr: SocketAddr)` / `bind_http_addr(self: &mut Self, addr_str: StringView)`
  - `bind_https(self: &mut Self, addr: SocketAddr, tls: AtomicShared<ServerContext>)`
  - `bind_https_reloadable(self: &mut Self, addr: SocketAddr, tls: ReloadableTls)`
  - `bind_h3(self: &mut Self, addr: SocketAddr, identity: quic::Identity)`
  - `with_drain_timeout(self: &mut Self, timeout: Duration)` (default: `Duration.from_secs(10)`)
- Lifecycle Hooks:
  - `add_lifecycle<S: Fn(&ServiceProvider, &Context): Result<void, ConfigError> + Share + Transfer, T: Fn(&ServiceProvider, &Context): void + Share + Transfer>(self: &mut Self, name: StringView, start: S, stop: T)`
  - `on_start<F: Fn(&ServiceProvider, &Context): Result<void, ConfigError> + Share + Transfer>(self: &mut Self, hook: F)`
  - `on_stop<F: Fn(&ServiceProvider, &Context): void + Share + Transfer>(self: &mut Self, hook: F)`
- Build:
  - `build(self: Self): Host fails ConfigError`

**`Host` methods:**
- `services(self: &Self): &ServiceProvider from self`
- `config(self: &Self): &ConfigSnapshot from self`
- `app(self: &Self): &AtomicShared<App> from self`
- `http_addrs(self: &Self): Slice<SocketAddr> from self` (bound addresses after port-0 resolution)
- `h3_addrs(self: &Self): Slice<SocketAddr> from self`
- `dispatch(self: &Self, req: Request): Response` (in-memory dispatch through DI middleware + `App`)
- `run(self: &mut Self, ctx: &Context) fails ConfigError`
- `run_until_signal(self: &mut Self) fails ConfigError`

### 4.2 D7 Eager Validation & Boot Pipeline (`HostBuilder.build()`)

`HostBuilder.build()` executes in strict fail-fast order **before opening any network socket**:

1. **Builder Pre-Checks**: Return first deferred builder error (e.g. malformed address string in `bind_http_addr`) if any.
2. **Configuration Load & Merge**: Evaluate `ConfigBuilder.build()` -> produce `ConfigSnapshot` (fails `config_load` on missing required file, invalid TOML/JSON, or bad env UTF-8).
3. **Section Binding & Validation**: Bind and validate all registered `configure<T>()` sections (fails `config_bind` / `config_validation`). Register immutable `T` singletons (plus `Options<T>` and `AtomicShared<T>` aliases) in `ServiceCollection`. Also if user bound `ServerLimits` via config, apply to `app`.
4. **DI Whole-Graph Validation & Singleton Construction**:
   - Include all `add_controller<C>()` nodes (with lifetime `singleton`) and `add_scoped_controller<C>()` nodes (with lifetime `scoped`) in the dependency graph! Thus a singleton controller injecting a scoped dependency immediately fails with `captive_dependency`, while missing deps and cycles across controllers + services are also caught before listening.
   - Run `services.build()` -> eagerly instantiate all singletons in topological order (`ServiceProvider`).
5. **Controller Mounting & Scope Middleware Wiring**:
   - Install outer `Host` scope middleware on `app` **ahead** of any existing middlewares (creating a `ServiceScope` for `ServiceProvider` and storing it in `RequestContext` before delegating `next.run(ctx)`; `RequestContext` drop releases the `ServiceScope` cleanly after `after_hooks` complete). Note: if user also added middlewares earlier, `Host` prepends scope creation so middlewares and policies can call `ctx.service<T>()` too!
   - Mount all registered singleton controllers (`controller::register` / `group.register`) and scoped controllers (lightweight per-request wrapper resolving `C` via `ctx.create_service<C>()` then executing existing `bind_input` / `decode_and_validate_json` / handler / `into_response`).
6. **Route Validation (`D7`)**: Run `app.validate_routes()` — catches invalid templates, duplicate `(method, pattern)`, controller `@Path` vs `{param}` mismatches, multiple `@Body` fields, and `add_route_check` policy violations.
7. **Listener Binding**: Bind configured TCP (`TcpListener.bind`) and QUIC (`quic::Endpoint.bind`) sockets ONLY after Steps 1–6 pass. If binding fails (e.g. `address_in_use`, TLS/QUIC init error), previously bound listeners in step 7 drop cleanly and `build()` returns `ConfigErrorKind.host_lifecycle`. Resolved local `SocketAddr`s (including ephemeral `:0` ports) are stored on `Host` for inspection prior to `host.run(&ctx)`.

### 4.3 D1 Graceful Run, Signal Handling, & Reverse Teardown

```text
  Host.run(&ctx)
    ├── 0. Re-entry guard: Atomic<bool> CAS false->true (already running -> ConfigErrorKind.host_lifecycle)
    │      + ctx.check() (if already cancelled, reset guard and abort before start hooks)
    ├── 1. Paired hooks[0..N]: execute start?(&provider, ctx) in order
    │       └── on err at k: iterate i = (k - 1)..=0 executing hooks[i].stop?(&provider, &Context.none()), return err
    ├── 2. Move Option listeners out (http: TcpListener?, h3: quic::Endpoint?); child_src = CancelSource.child_of(ctx)
    │       ├── 1 listener -> serve on current thread with child_src.context()
    │       └── N listeners -> spawn N-1 threads taking moved listener + child_src.canceller() (cancels siblings on exit/error) + join all
    ├── 3. ctx or child_src cancels -> listeners stop accepting, h2/h3 emit GOAWAY, wait <= drain_timeout
    ├── 4. All active RequestContexts & ServiceScopes finish and drop
    └── 5. Paired hooks[(N-1)..=0]: execute stop?(&provider, &teardown_ctx) in reverse order; clear running guard
```

**`Host.run_until_signal()` Implementation & `SignalCancel` Drop Safety:**
- Creates local `let src = CancelSource.new(); let ctx = src.context();`.
- Installs OS signal listener via `let sig_guard = std::os::signal::cancel_on(&[Signal.interrupt, Signal.terminate], src.canceller());` (falling back or reporting `host_lifecycle` `ConfigError` on watcher creation error).
- Calls `let run_res = self.run(&ctx);`.
- **Crucial lifetime invariant** (`std/os/signal.agni` L390): `SignalCancel` joins its watcher thread inside `drop fn SignalCancel`. Because `sig_guard` lives in `run_until_signal()`'s stack frame *outside* `on_stop` hooks and `run()`, `sig_guard` is never dropped inside a hook of its own scope, preventing deadlock.

**Windows Service Compatibility (`std::os::windows::service`):**
`Host.run(&ctx)` accepts any `&Context`, matching `run_service_or_console` directly with zero Windows-specific dependencies in `weft`:

```agni
let exit_code = windows::service::run_service_or_console("MyApiSvc", is_console, fn(svc_ctx: &Context): i32 {
    match host.run(svc_ctx) {
        ok() => return 0,
        err(_) => return 1,
    }
});
```

---

## 5. Agni Language Constraints Check

Every design element above has been audited against Agni compiler semantics in `C:\repos\cairn\stdlib\std\...` and `tests\test_compiler.py`:

| # | Mechanism Used | Agni Constraint | Design Solution & Verification |
| --- | --- | --- | --- |
| 1 | `@Inject` field reflection over mixed types | `const for` over fields must satisfy trait bounds when calling trait methods (`InjectField`) | `InjectField` trait bounds (`const for <F: InjectField>(f in meta::fields<T>())`) + explicit `f.has<Inject>()` / `f.has<InjectOptional>()` and `static_assert(!meta::has_hidden<T>(), ...)`; `Option<T: InjectField>` builds `Option` safely with zero UB type punning. |
| 2 | Partial initialization rollback in `build_injected<T>` | Returning early from `Uninit<T>` mid-`const for` leaves uninitialized fields unless tracked; calling `assume_init` on half-filled `Uninit<T>` is UB | Track bitmask `FieldMask` indexed by `f.index()`. On dependency lookup error, loop `const for <G: InjectField>(g in meta::fields<T>())` dropping initialized offsets (`let _ = gp.read();`) before returning `err(...)`. |
| 3 | Non-`Copy` singletons & services | Stdlib has **no `Clone` trait**; `String`, pools, and sockets are linear/movable, not `Copy` | Store singletons/scoped entries as `AtomicShared<T>`, auto-register `AtomicShared<T>` handle alias (`clone()`), and expose borrowed `ctx.service<T>(): &T from self` (`RequestContext`). |
| 4 | Borrowing `&T` from `ServiceScope` | `ctx.service<T>(self: &Self): &T from self` borrows from `ServiceScope`; appending to `ArrayList<T>` directly would invalidate prior `&T` pointers on reallocation | Heap-box each scoped instance (`AtomicShared<T>` / `ExtBoxPtr`) inside `ServiceScope`; `ArrayList` only stores boxed handles/pointers, so heap addresses of `T` remain pinned until `RequestContext` drops. |
| 5 | Middleware & hook closures | Agni has no owned trait objects; thread-shared callbacks must be `own Fn(...)` constructed from `+ Share + Transfer` closures | Every stored hook (`StartHookFn`, `StopHookFn`, DI factories) takes generic `F: Fn(...) + Share + Transfer` at call site and boxes via `new fn [move f](...)` once. `ServiceReg` and `RequestContext` (`ref struct`) stay local/borrowed (`from self`). |
| 6 | Annotation struct kinds | String-carrying annotations require `ref struct` (`StringView`); marker annotations use empty `struct` (`@Inject` without `{}`) | `@Section { name }`, `@Key { name }`, `@DefaultStr { value }` are `pub ref struct`; `@Inject`, `@InjectOptional`, `@Secret`, `@DenyUnknown`, `@Required` are zero-field `pub struct`. |
| 7 | `ConfigBind` generic derivation | `@weft::Section` structs contain nested user structs + std primitives + `Duration` + `Option<T>` + `ArrayList<T>` | `ConfigBind` trait defines default methods delegating to `default_config_record<Self>()` and `bind_config_record<Self>(val, path)` using `const for <F: ConfigBind>(f in meta::fields<T>())`. User structs add a 1-line `MyCfg impl ConfigBind;` (identical to `controller::Bindable`). |
| 8 | Host middleware ordering | `Host` needs per-request `ServiceScope` active during user-added global middlewares & Stage 1 policies | Maintain `di_middleware: MiddlewareFn?` (or prepend slot inside `App` via `pub(weft)` helper `app.prepend_middleware(...)` / `Host` middleware list ordering) so `ServiceScope` wraps user middlewares too. |
| 9 | Signal watcher drop rule | Dropping `std::os::signal::SignalCancel` joins its watcher thread (`signal.agni` L390 — never drop inside own hook) | `SignalCancel` lives in `Host.run_until_signal()` stack frame outside `run()` and `on_stop` hooks; dropped cleanly after `run()` completes. |

---

## 6. Verification Plan

Implementation (Phase B) will add deterministic unit, integration, and compile-fail tests under `packages/weft/tests/` and verify them via `python tools/check.py` (all 6 target profiles + host execution).

### 6.1 DI (`weft::di`) Test Matrix
- **Lifetimes**:
  - Singleton factory invoked exactly once across multiple scopes; identical pointer/counter across requests.
  - Scoped factory invoked at most once per `ServiceScope`, shared within one request across middleware -> controller -> nested transient, isolated across concurrent requests, and dropped cleanly when request finishes (verified with atomic drop counter).
  - Transient factory invoked on every injection and `ctx.create_service<T>()` call.
- **Auto-wiring & Partial Rollback**:
  - `@weft::Inject` multi-field struct mixing `AtomicShared<Singleton>`, `AtomicShared<Scoped>`, and by-value `Transient`.
  - `@weft::InjectOptional` resolves `Some` when registered and `null` when absent.
  - Partial initialization error on 2nd field drops 1st initialized field cleanly (drop-count assertion: constructed == dropped).
- **Failure Modes (all verified before any server socket binds)**:
  - `ConfigErrorKind.missing_dependency` naming consumer struct + field + missing dependency type.
  - `ConfigErrorKind.dependency_cycle` for 2-node (`A <-> B`) and 3-node (`A -> B -> C -> A`) cycles, verifying cycle chain diagnostic.
  - `ConfigErrorKind.captive_dependency` for direct `singleton -> scoped` AND transitive `singleton -> transient -> scoped` (verifying `scoped -> transient -> scoped` passes).
  - `ConfigErrorKind.duplicate_service` on duplicate `add_*`; first-wins on `try_add_*`; override on `replace_*`.
  - Unannotated field in `add_*_auto<T>` produces clear startup `ConfigError`.

### 6.2 Configuration (`weft::config`) Test Matrix
- **Layer Precedence & Deep Merge**:
  - Base TOML + override JSON/JSONC file deep-merge nested tables while overriding leaf scalars and replacing arrays.
  - Env vars (`APP__SERVER__PORT`, `APP__LIMITS__READ_TIMEOUT`) override files; CLI args (`--server.port=9090`, `--logging.pretty`, `--no-logging.debug`) override env vars; programmatic `set(...)` overrides CLI.
- **Typed Binding & Validation**:
  - Bind `@weft::Section` nested structs with `u16`, `i64`, `f64`, `bool`, `String`, `Duration` (`"250ms"`, `"10s"`, ms int), `SocketAddr`, `Option<T>`, `ArrayList<T>`, `@Key`, and `@Default*`.
  - Strict structured file typing (`"abc"` in TOML -> `config_bind` error with dotted path) vs env/CLI string coercion.
  - Bounds overflow (`port = 70000` -> `config_bind`), `@Required` missing key, `@DenyUnknown` unexpected key, `@validate::Range` / `@validate::NonBlank` / custom `Validate` hook -> `config_validation`.
- **Secret Redaction**:
  - `@weft::Secret` and secret-named keys appear as `"[REDACTED]"` in `redacted_summary()` and NEVER appear in `ConfigError` descriptions on bind/validation errors.

### 6.3 End-to-End Host + Controller + Lifecycle (`weft::host`)
- **Controller E2E**:
  - `@weft::Section` config injected via `ctx.service<Settings>()` and `@Inject cfg: AtomicShared<Settings>`.
  - Singleton controller injecting singleton service + scoped controller injecting `AtomicShared<ScopedReqCtx>` exercised over real TCP HTTP/1.1 (`dispatch` AND bound `127.0.0.1:0` loopback socket via `std::http::client`).
- **D7 Fail-Fast Gate**:
  - Broken config, DI cycle, captive dep, or invalid controller `@Path` mismatch causes `HostBuilder.build()` to return `ConfigError` **without binding any socket** (verified by asserting listener port remains free / unused and `on_start` never ran).
- **D1 Lifecycle Ordering & Rollback**:
  - Multiple `on_start` (`S1, S2`) and `on_stop` (`T1, T2`) hooks run in `S1 -> S2 -> serve -> T2 -> T1` order.
  - Failing `S2` invokes rollback teardown `T1` and aborts `host.run` without listening.
  - Cancelling `Context` triggers graceful drain up to `drain_timeout`, completes an active slow request before shutting down, then runs reverse `on_stop` hooks.
  - Standalone `Host.run_until_signal()` build check across all 6 target triples (`windows-x64`, `windows-arm64`, `linux-x64`, `linux-arm64`, `macos-x64`, `macos-arm64`).
- **6-Target CI Gate**:
  - `python tools/check.py --agni C:\repos\cairn\build\crux.exe` exits `0` (`[weft] PASS`).
