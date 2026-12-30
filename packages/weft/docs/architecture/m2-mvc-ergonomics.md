> **Superseded (historical M2 record):** References to `Bindable`/`FromParam`/`EmptyInput`/`_v2` below are superseded by [`../migration-guide.md`](../migration-guide.md).

# `weft` M2 Architecture — MVC Ergonomics (`D4`, `D5`, `D6`, `D8`, `D9`, `samples/todo_api`)

> **Status**: Phase A Architecture & Design Specification (M2 — Revised for Review Parity)
> **Scope**: `packages/weft` (`src/filter.agni`, `src/advice.agni`, `src/binding.agni`, `src/negotiate.agni`, `src/testkit.agni`, integration into `router.agni`, `controller.agni`, `host.agni`, `lib.agni`, and `samples/todo_api/`)
> **Prerequisites**: M0 Foundation (`router`, `controller`, `middleware`, `static_files`, `ws`, `h3`, `metrics`) + M1 App Model (`config`, `di`, `host`, D1/D2/D3/D7)

---

## 1. Overview & Module Map

M2 completes the ergonomic MVC application stack on top of M1's `Config` / `DI` / `Host` foundation without breaking any M0 or M1 public APIs.

### 1.1 New Modules & Modified Integration Points

| Module / File | Pillar | Responsibility | Status |
|---|---|---|---|
| `src/filter.agni` | **D4** | Route-aware & controller/action-aware filter pipeline (`ActionFilter`, `FilterContext`, `FilterNext`, `RouteMetadata`, deterministic ordering, short-circuiting, `@UseFilter` / `@UseFilters` / `@Tags`) | New |
| `src/advice.agni` | **D5** | Typed `ErrorAdviceRegistry` keyed by `std::reflect::TypeId`, RFC 9457 `ProblemDetails`, `IntoActionResult`, dev/prod redaction, trace/request ID propagation, default framework error mappers | New |
| `src/binding.agni` | **D6** | Unified multi-source extractor (`BindField`, `BindFromRequest`), `@FromRoute`, `@FromQuery`, `@FromHeader`, `@FromCookie`, `@FromForm`, `@FromBody`, `@FromServices`, `@FromMultipart`, `@Required`, `@Default*`, `@Pattern` (startup-cached `Regex`), `std::validate::Validate`, full multi-field error accumulation | New |
| `src/negotiate.agni` | **D8** | Bounded RFC 9110 `Accept` quality-factor & specificity parser, `Content-Type` matching (`415`), `Negotiable` + `TypeMap` `CodecRegistry` (JSON, Problem+JSON, PlainText, HTML, custom), `Vary: Accept`, `406 Not Acceptable`, `Negotiated<T>` | New |
| `src/testkit.agni` | **D9** | `TestServer` (`Host?` + `ServiceProvider` + split lifecycle hooks for zero-socket `in_memory` & ephemeral `127.0.0.1:0` `live_http`), `TestClient`, `TestRequestBuilder`, `TestResponse` assertions, DI/config overrides, RFC 6265 `CookieJar` | New |
| `src/router.agni` | Integration | `RouteMetadata` capture, `ErrorAdviceRegistry` + `CodecRegistry` attachment on `App` / `RequestContext`, normalized `404`/`405` through `ErrorAdvice`, trace ID extraction/propagation | Modified |
| `src/controller.agni` | Integration | `IntoActionResult` dispatch after M0 `IntoResponse`, `BindFromRequest` + legacy `Bindable`, `@UseFilter`/`@UseFilters`/`@Tags` discovery, D4 filter wrapping around Stage 3 + Stage 4, startup-cached `@Pattern` regex plans | Modified |
| `src/host.agni` | Integration | `HostBuilder` ergonomic methods (`add_filter*`, `add_named_filter*`, `on_error*`, `add_codec*`, `with_problem_config`), split `Host.run_start_hooks` / `Host.run_listeners` / `Host.run_stop_hooks` for `TestServer` | Modified |
| `src/lib.agni` | Facade | Public modules & re-exports (`filter`, `advice`, `binding`, `negotiate`, `testkit`, annotations, core types) | Modified |
| `samples/todo_api/` | Sample | Multi-file production-style sample exercising D1–D9 end-to-end + `TestKit` suite | New |

### 1.2 End-to-End Request Pipeline Order

Every incoming request (`App.dispatch_ctx` / `Host.dispatch` / live HTTP/1.1, H2, H3) flows through deterministic stages:

```
Request arrives
  │
  ▼
[Stage 0] Route Match (App.dispatch_ctx)
  ├─ Populates ctx.req.path_params, ctx.route_pattern, ctx.route_tags, RouteMetadata
  └─ Reads/sanitizes trace header (default X-Request-Id) onto ctx
  │
  ▼
[Stage 1a] Global Onion Middleware (App.middlewares)
  ├─ [0] HostBuilder DI ServiceScope attachment (prepended by HostBuilder.build)
  ├─ [1..] User global middleware (RequestId, CORS, SecurityHeaders, Metrics, Logging)
  │
  ├── If matched_idx == null ──► [D5 Unmatched Handler] 404 / 405 (+ Allow header)
  │                                  └─ Normalized via ErrorAdvice / ProblemDetails ──► [Stage 5 AfterHooks]
  ▼
[Stage 1b] Route-Scoped Onion Middleware (RouteMeta.middleware)
  │
  ▼
[Stage 1c] PreAuth Policies (RouteMeta.policies)  ◄── Runs BEFORE reading request body
  └─ Early Response? ──► ctx.cancelled = true, last_stage = .pre_auth ──► [Stage 5 AfterHooks]
  │
  ▼
[Stage 2] D4 Authorization Filters (FilterPhase.authorization)
  ├─ Ordered by (scope_tier, explicit_order, registration_seq)
  ├─ Runs BEFORE resource filters and BEFORE body read/binding
  └─ Early Response? ──► short-circuits downstream stages ──► [Stage 5 AfterHooks]
  │
  ▼
[Stage 2.5 -> 4] D4 Resource Filters (FilterPhase.resource) wrapping Stage 3 + Stage 4
  │  Resource FilterNext.run executes:
  │  ├─ [Stage 3] D6 Binding v2 + Validation (+ D8 Content-Type check -> 415 on mismatch)
  │  │    ├─ Zero-field records skip body read; rejects >1 body source at registration (D7)
  │  │    ├─ Binds @FromRoute/@FromQuery/@FromHeader/@FromCookie/@FromForm/@FromBody/@FromServices/@FromMultipart
  │  │    ├─ Validates @validate::*, cached @Pattern regex, and std::validate::Validate
  │  │    └─ Failure? ──► [D5 ErrorAdvice] (400/422 ProblemDetails) (unwinds through Resource filters)
  │  │
  │  └─ [Stage 4] D4 Action Filters (FilterPhase.action) wrapping Action Handler
  │       ├─ Action FilterNext.run executes Action Handler
  │       ├─ Typed Err(E) / ctx.advise(e) ──► [D5 ErrorAdviceRegistry] (by reflect::TypeId<E>, fallback)
  │       ├─ D8 Output Negotiation (for Negotiated<T>; appends Vary: Accept)
  │       └─ Unwinds through Action Filter.after -> Resource Filter.after
  ▼
[Stage 5] After-Hooks (RouteMeta.after_hooks, then App.after_hooks)
```

**Stage 0 route precedence** (M3 S4 review S7, `router.agni`): among routes matching the path and method, the most specific wins, independent of registration order. Templates compare segment by segment, left to right, static > `{param}` > `{*wildcard}`; the first differing segment decides (`/items/hello` beats `/items/{id}` in either order; for `/a/b`, `/a/{*rest}` beats `/{x}/b`). If every shared segment ties, a route without a catch-all beats one with it (`/files` over `/files/{*rest}` for `/files`). Same shape across methods: an exact method match beats the `HEAD` -> `GET` fallback. Specificity is compared before method, so for `HEAD /h/static` a more specific `GET /h/static` (via the fallback) beats an explicit `HEAD /h/{y}`. Two same-method routes of one shape (equal length, same segment kinds, equal static text; parameter names ignored, e.g. `/items/{id}` + `/items/{name}`) -> `ConfigError(.ambiguous_route)` from `route_with_meta`, or deferred to `validate_routes()` for shorthand registration; an identical pattern stays `.invalid_route` ("duplicate route registration"). `405 Allow` is unchanged. Tests: `tests/route_precedence.agni`.

> **Invariant**: `PreAuth` policies (Stage 1c) and `FilterPhase.authorization` (Stage 2) ALWAYS run before body read/binding. `FilterPhase.resource` truly wraps Stage 3 (Binding + Validation) AND Stage 4 (Action Filters + Handler), so outer resource filters observe and can transform `400`/`415`/`422`/`500` responses produced during binding or action execution.

---

## 2. D4 — Filters & Interceptors (`weft::filter`)

### 2.1 Motivation & Contrast with Middleware and Policies

- **Global Middleware (`App.use_middleware`)** runs *before* route match (`404`/`405`) and lacks controller/action identity.
- **Stage 1 Policies (`RouteMeta.add_policy`)** are pre-auth allow/deny gates without around-execution or response mutation hooks.
- **D4 Filters (`ActionFilter`)** execute **only after route match**, carry `RouteMetadata`, support **Before / Around / After** interception and clean **short-circuiting**, resolve DI services safely via owned `AtomicShared<F>` handles, and attach at **Global**, **Group**, **Controller**, or **Action** scope.

### 2.2 Core Types & Interfaces (`src/filter.agni`, Pure Agni Syntax)

```agni
module filter;

/// Scope tier determining filter precedence when multiple scopes attach filters.
pub enum FilterScope impl ops::Eq {
    global,      // tier 0: outermost
    group,       // tier 1: ControllerGroup
    controller,  // tier 2: @Controller struct
    action,      // tier 3: endpoint method (innermost)
}

/// Pipeline phase at which a filter runs.
pub enum FilterPhase impl ops::Eq {
    authorization, // Stage 2: runs before body read and resource filters
    resource,      // Stage 2.5..4: FilterNext wraps Stage 3 (Bind) + Stage 4 (Action)
    action,        // Stage 4: FilterNext wraps Action Handler after binding succeeds
}

/// Immutable metadata describing the matched route, controller, and action.
pub struct RouteMetadata impl unsafe Share, unsafe Transfer {
    pub method: Method;
    pub pattern: String;            // e.g. "/api/v1/todos/{id}"
    pub controller_name: String;    // meta::of<C>().name(), empty for closure routes
    pub controller_id: TypeId?;     // reflect::type_id<C>(), null for closure routes
    pub action_name: String;        // meta::Method.name(), empty for closure routes
    pub tags: ArrayList<QueryParam>;
}

pub fn RouteMetadata.tag(self: &Self, key: StringView): StringView? from self;
pub fn RouteMetadata.has_tag(self: &Self, key: StringView): bool;
```

**Execution Context & Onion Continuation (`ref struct` borrowing `RequestContext`)**:

```agni
/// Ephemeral filter invocation state borrowing the active `RequestContext`.
pub ref struct FilterContext {
    pub http: &mut RequestContext;
    pub route: &RouteMetadata;
    pub phase: FilterPhase;
    pub argument: StringView;       // optional arg string from @UseFilter { arg: ... }
}

pub fn FilterContext.tag(self: &Self, key: StringView): StringView? from self;
pub fn FilterContext.set_item(self: &mut Self, key: StringView, val: StringView);
pub fn FilterContext.get_item(self: &Self, key: StringView): StringView? from self;
pub fn FilterContext.shared_service<T>(self: &Self): AtomicShared<T> fails ConfigError;
pub fn FilterContext.create_service<T>(self: &Self): T fails ConfigError;

/// Continuation handle for around-style filter execution.
pub ref struct FilterNext {
    /* internal slice of sorted FilterEntry pointers, index cursor, and terminal target closure */
}

pub fn FilterNext.run(self: &mut Self, fctx: &mut FilterContext): Response;
```

**Filter Interface (`ActionFilter`)**:

```agni
/// Action/resource/authorization filter interface. Default methods pass through so
/// implementations only override the hook(s) they require.
pub interface ActionFilter {
    fn phase(self: &Self): FilterPhase { return .action; }
    fn order(self: &Self): i32 { return 0; }

    /// Runs before downstream filters/target. Returning `Response` short-circuits
    /// downstream filters and target; outer `after` hooks still run on unwind.
    fn before(self: &Self, fctx: &mut FilterContext): Response? {
        discard fctx;
        return null;
    }

    /// Onion hook wrapping downstream execution. Default runs `before`, `next.run`, `after`.
    fn around(self: &Self, fctx: &mut FilterContext, next: &mut FilterNext): Response {
        if let early = self.before(fctx) {
            fctx.http.cancelled = true;
            return move early;
        }
        var resp = next.run(fctx);
        self.after(fctx, &mut resp);
        return move resp;
    }

    /// Runs on produced `Response` (including D5 error responses) during unwind.
    fn after(self: &Self, fctx: &FilterContext, resp: &mut Response) {
        discard fctx;
        discard resp;
    }
}
```

### 2.3 Scoped DI Filter Lifetime & Registration Models

> **Borrow Safety Fix**: A scoped filter CANNOT use `ctx.resolve_service<F>()` (which borrows `&RequestContext` immutably and would conflict with `&mut FilterContext` passed into `F.around(&mut fctx, next)`!). Instead, scoped filter wrappers call **`ctx.http.shared_service<F>()`**, obtaining an owned `AtomicShared<F>` that immediately releases the immutable borrow on `RequestContext`. Calling `shared.get().around(fctx, next)` then compiles cleanly with zero borrow conflict!

> **Agni Compiler Constraint**: `meta::Method.annotation<A>()` returns at most one `A?` per annotation type, and annotation fields cannot hold closures or `Type` objects.

**Built-in Annotations (`weft::filter`, re-exported from `weft`)**:

```agni
/// Attaches one named filter with optional argument and explicit order override.
@meta::annotation("struct", "fn")
pub ref struct UseFilter {
    pub name: StringView;
    pub arg: StringView;
    pub order: i32;
}

/// Attaches multiple ordered named filters: `"auth:admin@10,audit@-5,etag"` (`name[:arg][@order]`).
@meta::annotation("struct", "fn")
pub ref struct UseFilters {
    pub specs: StringView;
}

/// Attaches key/value tags (`"role=admin,audit=write"`) to `RouteMetadata.tags` and `ctx.route_tags`.
@meta::annotation("struct", "fn")
pub ref struct Tags {
    pub entries: StringView;
}
```

**Registration APIs**:
1. `App.add_filter<F: ActionFilter + Share + Transfer>(self: &mut Self, filter: F)` / `HostBuilder.add_filter<F: ...>(...)` — global singleton filter.
2. `HostBuilder.add_scoped_filter<F: ActionFilter + meta::Record>(self: &mut Self)` — auto-registers scoped `F` in DI (`svcs.try_add_scoped_auto<F>()`) and attaches global wrapper resolving `AtomicShared<F>` via `fctx.http.shared_service<F>()`. (On DI resolution error, emits normalized `500` via D5 `ErrorAdvice`!)
3. `App.register_filter<F: ActionFilter + Share + Transfer>(self: &mut Self, name: StringView, filter: F)` / `HostBuilder.add_named_filter<F: ...>(...)` / `HostBuilder.add_named_scoped_filter<F: ActionFilter + meta::Record>(...)` — binds names for `@UseFilter` / `@UseFilters`.
4. `App.register_filter_fn(name, phase, order, fn)` — closure-based named filter.
5. `ControllerGroup.use_filter<F: ...>`, `ControllerGroup.use_scoped_filter<F: ...>`, `ControllerGroup.use_named_filter(name, arg, order)` + `RouteMeta.add_filter(...)`.

**Startup Fail-Fast Validation (D7)**:
`App.validate_routes()` (called by `HostBuilder.build()` before socket bind) validates all `@UseFilter`/`@UseFilters` specs against the filter registry. Unregistered filter names or malformed specs fail fast with `ConfigError { kind: .invalid_route, ... }`.

### 2.4 Deterministic Ordering & Short-Circuit Semantics

All filters on a route sort deterministically at registration / `validate_routes()` by `(phase_rank, scope_tier, explicit_order, registration_seq)`:
- `phase_rank`: `authorization (0) < resource (1) < action (2)`
- `scope_tier`: `global (0) < group (1) < controller (2) < action (3)`
- `explicit_order`: `@UseFilter.order` / `@UseFilters` `@order`, else `filter.order()` (`i32`)
- `registration_seq`: monotonic `usize` insertion counter.

**Short-Circuit Invariant**:
When filter `B` returns `Response` from `before`: `B` sets `fctx.http.cancelled = true`, skips downstream filters/bind/handler, skips `B.after`, and **unwinds through outer filter `A.after` / `A.around`** followed by Stage 5 `after_hooks`.

---

## 3. D5 — Error Advice & RFC 9457 `ProblemDetails` (`weft::advice`)

### 3.1 RFC 9457 `ProblemDetails` Model

```agni
module advice;

pub struct ProblemFieldError {
    pub field: String;
    pub message: String;
    pub code: String;               // e.g. "required", "length", "range", "pattern", "format"
}

pub enum ProblemExtValue {
    str { val: String },
    int { val: i64 },
    float { val: f64 },
    bool { val: bool },
    raw_json { val: String },
}

pub struct ProblemExtension {
    pub key: String;
    pub value: ProblemExtValue;
}

/// Typed RFC 9457 Problem Details payload (`Content-Type: application/problem+json`).
pub struct ProblemDetails impl IntoResponse, IntoActionResult {
    pub status: u16;
    pub type_uri: String;           // defaults to "about:blank"
    pub title: String;
    pub detail: String;
    pub instance: String;           // filled with ctx.req.uri.path when empty
    pub trace_id: String?;          // populated from X-Request-Id when valid
    pub errors: ArrayList<ProblemFieldError>;
    pub extensions: ArrayList<ProblemExtension>;
}
```

**Builder API**:
```agni
pub fn ProblemDetails.new(status: u16, title: StringView): Self;
pub fn ProblemDetails.of(status: u16, type_uri: StringView, title: StringView, detail: StringView): Self;
pub fn ProblemDetails.with_detail(self: Self, detail: StringView): Self;
pub fn ProblemDetails.with_type(self: Self, type_uri: StringView): Self;
pub fn ProblemDetails.with_instance(self: Self, instance: StringView): Self;
pub fn ProblemDetails.with_trace_id(self: Self, trace_id: StringView): Self;
pub fn ProblemDetails.with_field_error(self: Self, field: StringView, message: StringView, code: StringView): Self;
pub fn ProblemDetails.with_validation_errors(self: Self, errs: &ValidationErrors): Self;
pub fn ProblemDetails.with_ext_str(self: Self, key: StringView, val: StringView): Self;
pub fn ProblemDetails.with_ext_int(self: Self, key: StringView, val: i64): Self;
pub fn ProblemDetails.with_ext_bool(self: Self, key: StringView, val: bool): Self;
pub fn ProblemDetails.to_json_string(self: &Self): String;
pub fn ProblemDetails.into_response(self: Self): Response;
```

**JSON Wire Shape (RFC 9457)**:
- Standard members: `"type"`, `"title"`, `"status"`, `"detail"` (omitted if empty/redacted), `"instance"`.
- Extensions: `"traceId"` (if set), `"errors"` (`{ "<field>": ["<msg>", ...] }` compatible with `std::validate::ValidationErrors.to_problem_json()`) + `"errorDetails"` (`[{ "field", "code", "message" }]` when present), plus custom extension keys (reserved RFC 9457 keys `type`, `title`, `status`, `detail`, `instance` are blocked from `extensions` to keep schema canonical).

### 3.2 Redaction & Environment Policy (`ProblemConfig`)

```agni
pub struct ProblemConfig impl unsafe Share, unsafe Transfer {
    pub expose_internal_details: bool; // false in production (default), true in dev/test
    pub include_trace_id: bool;        // true by default
    pub trace_header: String;          // default "X-Request-Id"
    pub default_type_base: String;     // default "about:blank"
    pub validation_status: u16;        // 422 (default for D5/D6)
}
```

- **Security Invariant (`5xx` Redaction)**: When `expose_internal_details == false`, any `5xx` problem has raw `detail` replaced with `"An unexpected internal error occurred"` before serialization, while `traceId` remains intact for server log correlation.
- **Header Injection Prevention**: Incoming `trace_header` value is accepted only if `1..=128` printable ASCII bytes without CR, LF, or NUL; invalid values are discarded/ignored.

### 3.3 `ErrorAdviceRegistry` (Typed Error Dispatch via `std::reflect::TypeMap`)

```agni
pub type AdviceHandlerFn = own Fn(const u8*, &RequestContext): ProblemDetails;
pub type AdviceResponseFn = own Fn(const u8*, &RequestContext): Response;
pub type AdviceFallbackFn = own Fn(TypeId, StringView, &RequestContext): ProblemDetails;

pub struct ErrorAdviceRegistry impl unsafe Share, unsafe Transfer {
    handlers: TypeMap<AdviceEntry>;   // keyed by std::reflect::TypeId
    fallback: AdviceFallbackFn?;
    config: ProblemConfig;
}
```

**Registration & Dispatch APIs**:
```agni
pub fn ErrorAdviceRegistry.new(cfg: ProblemConfig): Self;
pub fn ErrorAdviceRegistry.with_defaults(cfg: ProblemConfig): Self;

/// Registers a typed handler producing RFC 9457 `ProblemDetails` for error type `E`.
/// Type safety: keyed strictly by `reflect::type_id<E>()`; pointer cast is valid only on exact `TypeId` match.
pub fn ErrorAdviceRegistry.handle<E, F: Fn(&E, &RequestContext): ProblemDetails + Share + Transfer>(
    self: &mut Self,
    handler: F
);

pub fn ErrorAdviceRegistry.handle_response<E, F: Fn(&E, &RequestContext): Response + Share + Transfer>(
    self: &mut Self,
    handler: F
);

pub fn ErrorAdviceRegistry.set_fallback<F: Fn(TypeId, StringView, &RequestContext): ProblemDetails + Share + Transfer>(
    self: &mut Self,
    handler: F
);

pub fn ErrorAdviceRegistry.dispatch<E>(self: &Self, err: &E, ctx: &RequestContext): Response;
```

### 3.4 Action Result Dispatch & Coherence with M0 `IntoHttpError`

In `controller.agni`, define `IntoActionResult`:
```agni
pub interface IntoActionResult {
    fn into_action_result(self: Self, ctx: &mut RequestContext): Response;
}
```
Implemented by concrete response types (`Response`, `NoContent`, `Json<T>`, `Created<T>`, `String`, `StringView`, `ProblemDetails`, `Negotiated<T>`) plus **one** generic impl:
```agni
Result<T: IntoActionResult, E> impl IntoActionResult;
```
Inside `Result<T: IntoActionResult, E>.into_action_result(self: Self, ctx: &mut RequestContext): Response`:
- `ok(v)` => `(move v).into_action_result(ctx)`
- `err(e)` => `ctx.advise_error<E>(&e)` (queries `ErrorAdviceRegistry` by `reflect::type_id<E>()`, applies `ProblemConfig` normalization + `traceId` + `instance` + redaction, returns RFC 9457 `Response`).

**Dispatch in `controller.agni` (`m.match_fn2`)**:
1. M0 `ctrl::register` / `ctrl::register_scoped` match `const for <R: IntoResponse>` — preserving 100% of M0/M1 `Result<T, E: IntoHttpError>` and custom `IntoResponse` structs while still running D4 filters and `finalize_error_trace` (`trace_header` stamping).
2. `ctrl::register_v2`, `ctrl::register_v2_scoped`, and `HostBuilder.add_controller` (`register_unified*`) match `const for <R: IntoActionResult>` (because Crux `match_fn2` enforces loop-type bounds at compile time across all methods of `C`): built-in `HttpProblem` is pre-registered in `ErrorAdviceRegistry.with_defaults()`, domain errors route through `ErrorAdviceRegistry`, and `Negotiated<T>` resolves via `CodecRegistry`.
3. Additionally, any plain handler or filter can call `ctx.advise_error<E>(&err): Response`.

**Default Built-in Handlers (`ErrorAdviceRegistry.with_defaults()`)**:
- `ValidationErrors` -> `config.validation_status` (`422` default) with `"errors"` map.
- `BindingError` -> `400` / `413` / `415` depending on `BindingErrorKind`, with field error details.
- `json::Error` -> `400 Bad Request` (`"Malformed JSON body"`).
- `NegotiationError` -> `406` / `415` with `supported` media types.
- `ConfigError` -> `500 Internal Server Error` (detail redacted in prod).
- `HttpProblem` -> normalized to `ProblemDetails` using `ProblemConfig` (`instance`, `traceId`, `5xx` redaction).
- Unmatched routes (`404` / `405` + `Allow` header) -> produced through `ctx.problem_response(...)`.

---

## 4. D6 — Binding v2 & Validation (`weft::binding`)

### 4.1 Design Goals

1. Keep M0 `Bindable`, `@Path`, `@PathAs`, `@Query`, `@QueryAs`, `@Header`, `@Body` 100% working.
2. Remove `default_input()` boilerplate via `BindFromRequest` (`memory::Uninit<Self>` + `FieldMask` drop safety).
3. Support `@FromRoute`, `@FromQuery`, `@FromHeader`, `@FromCookie`, `@FromForm`, `@FromBody`, `@FromServices`, `@FromMultipart` + `@Required`, `@Default*`, `@Pattern` + `std::validate::*` + `std::validate::Validate`.
4. Reject `>1` body-consuming field (`@FromBody` / `@FromForm` / `@FromMultipart`) on a single request struct at startup (`validate_input_bindings` / D7), handle zero-field structs cleanly, and cache compiled `@Pattern` `Regex` instances at route mount time.

### 4.2 Annotations & Core Interfaces (`src/binding.agni`)

```agni
module binding;

@meta::annotation("field") pub ref struct FromRoute { pub name: StringView; }
@meta::annotation("field") pub ref struct FromQuery { pub name: StringView; }
@meta::annotation("field") pub ref struct FromHeader { pub name: StringView; }
@meta::annotation("field") pub ref struct FromCookie { pub name: StringView; }
@meta::annotation("field") pub ref struct FromForm { pub name: StringView; }
@meta::annotation("field") pub struct FromBody {}
@meta::annotation("field") pub struct FromServices {}
@meta::annotation("field") pub struct FromMultipart {}

@meta::annotation("field") pub struct Required {}
@meta::annotation("field") pub ref struct DefaultStr { pub value: StringView; }
@meta::annotation("field") pub struct DefaultInt { pub value: i64; }
@meta::annotation("field") pub struct DefaultFloat { pub value: f64; }
@meta::annotation("field") pub struct DefaultBool { pub value: bool; }

@meta::annotation("field")
pub ref struct Pattern {
    pub regex: StringView;
    pub message: StringView;
}
```

**`BindField` & `BindFromRequest` Interfaces**:

```agni
/// Field-level binder implemented for scalars, Option<T>, ArrayList<T>, AtomicShared<T>,
/// MultipartForm, and JSON body DTOs (`Decode` via `JsonBody<T>` or `bind_body_field`).
pub interface BindField {
    fn is_optional_field(): bool { return false; }
    fn is_repeated_field(): bool { return false; }

    /// Parses single wire value string into `Self`.
    fn parse_single(raw: StringView): Self fails String;

    /// Parses repeated wire values (used for ArrayList<T>; defaults to last value or single).
    fn parse_many(values: Slice<String>): Self fails String {
        if (values.is_empty()) {
            return Self.parse_single("");
        }
        return Self.parse_single(values[values.len() - 1].view());
    }

    /// Empty/absent default (used only for `Option<T>` and `ArrayList<T>`).
    fn absent_value(): Self fails String {
        return err(String.from("missing required field"));
    }

    /// True if `self` is considered empty by `@Required` (null Option, empty String, empty ArrayList).
    fn is_empty_required(self: &Self): bool {
        return false;
    }
}

/// Request-record extractor derived via `const for` default body (`MyInput impl BindFromRequest;`).
pub interface BindFromRequest {
    fn bind_request(
        ctx: &mut RequestContext,
        compiled_patterns: Slice<CompiledFieldPattern>,
        errs: &mut BindingErrors
    ): Self fails BindingError {
        static_assert(!meta::has_hidden<Self>(), "BindFromRequest requires pub fields");
        // 1. Handle zero-field records immediately: return Uninit<Self>.as_ptr().read() / empty init.
        // 2. Initialize each field via @FromRoute / @FromQuery / @FromHeader / @FromCookie /
        //    @FromForm (lazy-cached on ctx) / @FromBody / @FromServices / @FromMultipart.
        // 3. Track FieldMask of initialized fields; on error, drop ONLY initialized fields
        //    using fp.read() (identical pattern to std::json::typed::Decode) before returning err!
    }
}
```

**Startup Compile-Time / Mount-Time Validation Plan (`CompiledBindingPlan`)**:
In `validate_input_bindings<T>()` (invoked during `App.validate_routes()` for every mounted endpoint):
1. Verify at most ONE source annotation per field (`ConfigError { kind: .invalid_binding }` if conflict).
2. Verify at most ONE body-source mode across all fields (`@FromBody`, `@FromForm` group, or `@FromMultipart` cannot be mixed on the same request record — rejects `>1` body consumer at startup, AND runtime `body_was_read()` guards against double body reads!).
3. Pre-compile every `@Pattern { regex, message }` on `T` using `std::regex::Regex.compile(pat)` and store `ArrayList<CompiledFieldPattern>` (`field_index: usize, regex: Regex, message: String`) inside the mounted route's closure. Invalid regex patterns fail fast at `build()` (D7) and per-request validation performs zero regex compilation!

### 4.3 `application/x-www-form-urlencoded` & Bounded `multipart/form-data`

- **Form Extraction**: Validates `Content-Type` (`415` on mismatch before body consumption when header is wrong), enforces `ServerLimits.max_body_bytes` (`413`), splits `&`/`=` with `std::http::types::percent_decode(raw, true)`, and caches `ParsedForm` on `ctx` via `ctx.set<ParsedForm>(...)` so multiple `@FromForm` fields parse the body only once.
- **Bounded Multipart (`MultipartPolicy`, `MultipartForm`, `with_multipart`)**:
  > **Lifetime Safety Fix**: `BodyStream` borrows `&mut RequestContext`, so `MultipartReader<BodyStream>` cannot be returned from a helper that owns `BodyStream` by value. Instead, provide BOTH:
  > 1. **Callback-scoped streaming helper (`with_multipart`)**:
  ```agni
  pub fn with_multipart<R, F: Fn(&mut MultipartReader<BodyStream>): Result<R, BindingError>>(
      ctx: &mut RequestContext,
      policy: &MultipartPolicy,
      reader_fn: F
  ): R fails BindingError {
      var ct = StringView.from("");
      if let v = ctx.req.content_type() { ct = v; } else {
          return err(BindingError.unsupported_media("multipart/form-data"));
      }
      let boundary = match parse_multipart_boundary(ct) {
          ok(b) => move b,
          err(_) => { return err(BindingError.bad_request("boundary", "invalid multipart boundary")); },
      };
      var stream = match ctx.body_stream_with_limit(policy.max_total_bytes) {
          ok(s) => move s,
          err(e) => { return err(BindingError.from_http(e)); },
      };
      var reader = MultipartReader.new(&mut stream, boundary.view(), policy.to_limits());
      return reader_fn(&mut reader);
  }
  ```
  > 2. **Buffered bounded collector (`MultipartForm.from_request(ctx, &policy)`)**: wraps `with_multipart` to collect `fields: ArrayList<MultipartField>` and `files: ArrayList<UploadedFile>` subject to `max_parts`, `max_part_header_bytes`, `max_field_bytes`, `max_file_bytes`, and `max_total_bytes`, always sanitizing every `filename` through `std::http::multipart::sanitize_filename`.

### 4.4 Validation Pipeline & Error Accumulation

1. **Field Extraction Errors** (`missing`, `parse_single` failure, `required`) append `BindingIssue { field, code, message }` and continue scanning all remaining fields.
2. **`std::validate::validate_fields<T>(&bound)`** runs all `@Length`, `@TrimmedLength`, `@NonBlank`, `@OneOf`, `@Email`, `@Positive`, `@Range`, `@FloatRange` rules.
3. **Cached `@Pattern` + `@Required`** rules run against all fields using the pre-compiled `Regex` cache.
4. **`std::validate::Validate`**: In `controller.agni`, `match_fn2` checks `<Input: BindFromRequest + Validate>` before `<Input: BindFromRequest>`, and `<B: Decode + Validate>` before `<B: Decode>` (mirroring `std::validate::validate<T>()`), invoking `validate_struct(&mut errs)` when implemented! (Also preserved for M0 `Bindable` + `Decode + Validate`!)
5. All issues aggregate into `BindingError` / `ValidationErrors` and are formatted by **D5 ErrorAdvice** (`422` RFC 9457 `ProblemDetails` with field map).

---

## 5. D8 — Content Negotiation (`weft::negotiate`)

### 5.1 Bounded RFC 9110 `Accept` & `Content-Type` Parsing

```agni
module negotiate;

pub const MAX_ACCEPT_BYTES: usize = 2048;
pub const MAX_ACCEPT_RANGES: usize = 32;

pub struct MediaType impl unsafe Share, unsafe Transfer {
    pub type_part: String;          // lowercased ASCII token
    pub subtype_part: String;       // lowercased ASCII token
    pub essence: String;            // "<type>/<subtype>"
    pub charset: String?;
}

pub struct MediaRange {
    pub type_part: String;
    pub subtype_part: String;
    pub q_milli: u16;               // 0..=1000
    pub param_count: usize;         // specificity tie-breaker (excluding q)
    pub raw_idx: usize;
}

pub fn parse_accept(header: StringView): ArrayList<MediaRange> fails NegotiationError;
pub fn parse_media_type(header: StringView): MediaType fails NegotiationError;
```

**Parsing & DoS Guards**:
- If `header.byte_len() > MAX_ACCEPT_BYTES` -> `err(NegotiationError.invalid_accept("Accept header exceeds limit"))` (`400 Bad Request`).
- Cap parsed media ranges at `MAX_ACCEPT_RANGES` (`32`); excess ranges fail cleanly with `400`.
- **Strict RFC 9110 `q=` validation**: only `"0"`, `"1"`, `"0."` followed by `1..=3` ASCII digits, or `"1."` followed by `1..=3` `'0'` chars (`q=1.001`, `q=-1`, `q=abc`, `q=1.2345` all return `400 Bad Request`!).

**Selection Precedence**:
1. Absent or empty `Accept` -> treats as `*/*;q=1.0` (selects highest-priority server codec, default `application/json`).
2. Matches registered codecs in `CodecRegistry` against `MediaRange[]`: specificity `3` (`type/subtype` exact + param bonus), `2` (`type/*`), `1` (`*/*`). Highest-specificity matching range sets `effective_q`.
3. `effective_q == 0` explicitly excludes that media type.
4. Winner maximizes `(effective_q, specificity, -codec_priority_index)`.
5. No match (`406 Not Acceptable`) emits RFC 9457 `ProblemDetails` via D5 listing `supported` media types.
6. Every negotiated response appends **`Vary: Accept`** cleanly without clobbering `Vary: Origin`.

### 5.2 `Negotiable` & `CodecRegistry` (`TypeMap` + Built-in Formatters)

```agni
/// Domain/view payload capable of multi-format rendering beyond `json::Encode`.
/// Default methods cover `application/json` (when using `NegotiatedJson`) and structured text/HTML fallbacks.
pub interface Negotiable {
    fn encode_json_bytes(self: &Self): ArrayList<u8> fails String;
    fn render_plain_text(self: &Self): String;
    fn render_html_fragment(self: &Self): String {
        // Default safely HTML-escapes `render_plain_text()` inside `<pre>...</pre>`.
        return default_html_escape_pre(self.render_plain_text().view());
    }
}

/// Action return wrapper (`impl IntoActionResult`) selecting response representation from `Accept`.
pub struct Negotiated<T: Negotiable> impl IntoActionResult {
    pub status: u16;
    pub value: T;
    pub location: String?;
}

pub fn Negotiated.ok(value: T): Self;
pub fn Negotiated.with_status(status: u16, value: T): Self;
pub fn Negotiated.created(location: StringView, value: T): Self;

/// Codec registry attached to `App` / `RequestContext` supporting built-in media types
/// (`application/json`, `text/plain`, `text/html`) plus custom per-media-type & per-`TypeId` formatters.
pub type CustomEncodeFn = own Fn(const u8*): Result<ArrayList<u8>, String>;

pub struct CodecRegistry impl unsafe Share, unsafe Transfer {
    media_order: ArrayList<MediaType>;             // server preference order
    custom_codecs: TypeMap<ArrayList<TypeCodec>>;  // custom per-(TypeId, media_type) overrides
    allow_wildcard_json_suffix: bool;              // matches application/*+json
}
```

- Built-in codecs: `application/json` (and `application/*+json`), `text/plain; charset=utf-8`, `text/html; charset=utf-8`.
- Extensible custom codecs (e.g. `application/toml`, `text/csv`):
  `CodecRegistry.register_for<T>(self: &mut Self, media_type: StringView, encoder: fn(&T): Result<ArrayList<u8>, String>)`
  checked by `reflect::type_id<T>()` + negotiated `MediaType` before falling back to `Negotiable` built-in methods!
- Also provide **`NegotiatedJson<T: Encode + fmt::Describe>`** helper for existing `Encode + Describe` structs without writing a separate `Negotiable` impl!

---

## 6. D9 — Test Kit (`weft::testkit`)

### 6.1 Lifecycle Ownership & Dual-Mode `TestServer`

> **Ownership & Lifecycle Fix**: In `host.agni`, `HostBuilder.build()` creates a single `Host` owning listeners and `ServiceProvider`. To support both `in_memory` and `live_http` without borrow conflicts or moving a live `Host` out from under hooks, `host.agni` splits lifecycle execution cleanly:
> - `Host.run_start_hooks(self: &mut Self, ctx: &Context) fails ConfigError` (runs forward hooks with rollback on failure)
> - `Host.run_stop_hooks(self: &mut Self)` (runs reverse stop hooks under `self.drain` timeout; idempotent once per start)
> - `Host.run_listeners_only(self: &mut Self, ctx: &Context) fails ConfigError` (serves listeners without hooks, or `Host.run` composes all 3!)
>
> `TestServer` stores `host: Host?`, `sp: ServiceProvider`, `app_shared: AtomicShared<App>`, and `hooks_started: bool`:
> - **`in_memory` mode**: keeps `host` directly in `self.host`, runs `run_start_hooks` on `start()`, dispatches directly via `self.app_shared.get().dispatch(req)`, runs `run_stop_hooks` on `shutdown()`/`drop`.
> - **`live_http` mode**: binds `127.0.0.1:0` synchronously inside `HostBuilder.build()`, records `base_url = "http://127.0.0.1:<port>"`, clones `sp` & `app_shared`, calls `run_start_hooks` on the test thread, moves `Host` into the `weft-test-server` thread to run `run_listeners_only(&child_ctx)`, and on `shutdown()`/`drop` cancels `cancel_src`, joins the thread, receives `Host` back (or triggers `run_stop_hooks` on teardown)! Zero dangling borrows, zero socket races, deterministic cleanup!

```agni
module testkit;

pub enum TestServerMode impl ops::Eq {
    in_memory,  // zero sockets; calls App.dispatch directly with full Host DI/config/filters/advice
    live_http,  // synchronous 127.0.0.1:0 TCP bind in build(), served via Host.run_listeners_only
}

pub struct TestHostBuilder {
    inner: HostBuilder;
    mode: TestServerMode;
    live_addr: String;              // default "127.0.0.1:0"
}

pub struct TestServer {
    mode: TestServerMode;
    host: Host?;                    // present in in_memory mode; moved to worker thread & returned on join in live_http
    sp: ServiceProvider;
    app_shared: AtomicShared<App>;
    base_url: String;
    cancel_src: CancelSource?;
    worker: thread::JoinHandle<Host>?;
    started: bool;
    stopped: bool;
}
```

**Builder & Override API**:
```agni
pub fn TestServer.new(): TestHostBuilder;
pub fn TestServer.from_host_builder(hb: HostBuilder): TestHostBuilder;
pub fn TestServer.configure<F: Fn(&mut HostBuilder): void>(f: F): TestHostBuilder;

pub fn TestHostBuilder.with_mode(self: Self, mode: TestServerMode): Self;
pub fn TestHostBuilder.override_toml(self: Self, toml: StringView): Self;
pub fn TestHostBuilder.override_env(self: Self, prefix: StringView, pairs: Slice<(String, String)>): Self;
pub fn TestHostBuilder.replace_singleton_instance<T: Share + Transfer>(self: Self, inst: T): Self;
pub fn TestHostBuilder.replace_singleton<T: Share + Transfer, F: Fn(&ServiceProvider): T + Share + Transfer>(self: Self, f: F): Self;
pub fn TestHostBuilder.replace_scoped<T, F: Fn(&ServiceScope): T + Share + Transfer>(self: Self, f: F): Self;
pub fn TestHostBuilder.start(self: Self): TestServer fails ConfigError;

pub fn TestServer.client(self: &Self): TestClient from self;
pub fn TestServer.services(self: &Self): &ServiceProvider from self;
pub fn TestServer.base_url(self: &Self): StringView from self;
pub fn TestServer.shutdown(self: &mut Self);
```

### 6.2 `TestClient`, RFC 6265 `CookieJar`, & `TestResponse` Assertions

**RFC 6265 `CookieJar` Invariants**:
1. Captures all `Set-Cookie` headers from every `TestResponse` (`name=value; Path=...; Domain=...; Max-Age=...; Secure; HttpOnly; SameSite=...`).
2. **Storage & Eviction**:
   - `Domain` validation: host-only by default (defaults to target host e.g. `test.local` or `127.0.0.1`); rejects domain attributes that do not domain-match target host.
   - `Path` default: directory of request URI path per RFC 6265 §5.1.4 if `Path` omitted.
   - `Max-Age <= 0` immediately deletes matching `(name, domain, path)` cookie from the jar!
   - Non-positive `Max-Age` or expired timestamp evicts stored cookies before constructing outgoing `Cookie` header.
3. **Outgoing Replay**:
   - Matches cookies where `domain_matches(req_host, c.domain)`, `path_matches(req_path, c.path)`, and `(!c.secure || is_https)`.
   - Sorts matching cookies longest `path` first (RFC 6265 §5.4) and merges with any per-request `.cookie(k, v)` overrides into `Cookie: k1=v1; k2=v2`.

**`TestClient` & `TestRequestBuilder` API**:
```agni
pub ref struct TestClient {
    server: &TestServer;
    http_client: client::Client?;
    cookies: CookieJar;
    default_headers: Headers;
}

pub fn TestClient.with_default_header(self: &mut Self, name: StringView, val: StringView): &mut Self from self;
pub fn TestClient.with_bearer(self: &mut Self, token: StringView): &mut Self from self;
pub fn TestClient.clear_cookies(self: &mut Self);
pub fn TestClient.cookie(self: &Self, name: StringView): StringView? from self;

pub fn TestClient.get(self: &mut Self, path: StringView): TestRequestBuilder from self;
pub fn TestClient.post(self: &mut Self, path: StringView): TestRequestBuilder from self;
pub fn TestClient.put(self: &mut Self, path: StringView): TestRequestBuilder from self;
pub fn TestClient.patch(self: &mut Self, path: StringView): TestRequestBuilder from self;
pub fn TestClient.delete(self: &mut Self, path: StringView): TestRequestBuilder from self;
pub fn TestClient.request(self: &mut Self, method: Method, path: StringView): TestRequestBuilder from self;

pub fn TestRequestBuilder.query(self: Self, key: StringView, val: StringView): Self;
pub fn TestRequestBuilder.header(self: Self, name: StringView, val: StringView): Self;
pub fn TestRequestBuilder.cookie(self: Self, name: StringView, val: StringView): Self;
pub fn TestRequestBuilder.bearer(self: Self, token: StringView): Self;
pub fn TestRequestBuilder.accept(self: Self, media_range: StringView): Self;
pub fn TestRequestBuilder.bytes(self: Self, content_type: StringView, data: Slice<u8>): Self;
pub fn TestRequestBuilder.text(self: Self, body: StringView): Self;
pub fn TestRequestBuilder.json<T: Encode>(self: Self, payload: &T): Self;
pub fn TestRequestBuilder.form(self: Self, fields: Slice<QueryParam>): Self;
pub fn TestRequestBuilder.multipart_bytes(self: Self, boundary: StringView, raw_body: Slice<u8>): Self;
pub fn TestRequestBuilder.send(self: Self): TestResponse;
```

**`TestResponse` Assertions** (pure Agni signatures — no Rust `::<>` syntax):
```agni
pub struct TestResponse {
    pub status: u16;
    pub headers: Headers;
    pub body: ArrayList<u8>;
}

pub fn TestResponse.text(self: &Self): StringView from self;
pub fn TestResponse.json<T: Decode>(self: &Self): T fails json::Error;
pub fn TestResponse.assert_status(self: &Self, expected: u16): &Self from self;
pub fn TestResponse.assert_ok(self: &Self): &Self from self;
pub fn TestResponse.assert_created(self: &Self): &Self from self;
pub fn TestResponse.assert_no_content(self: &Self): &Self from self;
pub fn TestResponse.assert_header(self: &Self, name: StringView, expected: StringView): &Self from self;
pub fn TestResponse.assert_header_contains(self: &Self, name: StringView, substr: StringView): &Self from self;
pub fn TestResponse.assert_content_type(self: &Self, prefix: StringView): &Self from self;
pub fn TestResponse.assert_text(self: &Self, expected: StringView): &Self from self;
pub fn TestResponse.assert_text_contains(self: &Self, substr: StringView): &Self from self;
pub fn TestResponse.assert_json<T: Decode>(self: &Self): T;
pub fn TestResponse.assert_problem(self: &Self, status: u16, title_substr: StringView): &Self from self;
pub fn TestResponse.assert_validation_error(self: &Self, field: StringView): &Self from self;
```

---

## 7. `samples/todo_api/` — End-to-End Reference Application

### 7.1 Directory Layout

```
packages/weft/samples/todo_api/
├── agni.toml                 # path dependency on weft = "../.."
├── config.toml                # non-secret defaults
├── src/
│   ├── main.agni                # calls configure_host, builds & runs until OS signal
│   ├── app.agni                 # shared configure_host(&mut HostBuilder)
│   ├── config.agni              # @weft::Section TodoSettings (with @Secret api_key)
│   ├── domain.agni              # Todo, TodoListView (impl Negotiable), TodoError enum
│   ├── repo.agni                # Clock + TodoRepoState (thread-safe Mutex singleton)
│   ├── service.agni             # Scoped TodoService (impl InjectField, @Inject repo/clock/options)
│   ├── filters.agni             # RequestIdFilter, AuthFilter, scoped AuditFilter
│   ├── advice.agni              # Domain TodoError -> RFC 9457 ProblemDetails handlers
│   └── controller.agni          # @weft::Controller("/api/v1/todos") CRUD, negotiated list, multipart upload
└── tests/
    └── todo_api_test.agni       # TestKit suite: CRUD, validation 422, 404/409 ProblemDetails,
                               # auth filter 401/403, Accept JSON vs text/plain, CookieJar, multipart,
                               # DI Clock mock, and live_http loopback test
```

### 7.2 Sample Composition Sketch (`app.agni`, `controller.agni`, `todo_api_test.agni`)

```agni
// samples/todo_api/src/app.agni
pub fn configure_host(hb: &mut HostBuilder) {
    discard hb.add_toml_file("config.toml", false)
      .add_env("TODO_")
      .configure<TodoSettings>();

    discard hb.services()
      .add_singleton<TodoRepoState>(fn(_sp: &ServiceProvider): TodoRepoState { return TodoRepoState.new(); })
      .add_singleton<Clock>(fn(_sp: &ServiceProvider): Clock { return Clock.system(); })
      .add_scoped_auto<TodoService>();

    discard hb.add_filter(RequestIdFilter {})
      .add_named_filter("auth", AuthFilter.new())
      .add_named_scoped_filter::<AuditFilter>("audit")
      .on_error<TodoError>(map_todo_error)
      .on_start("seed-demo", fn(sp: &ServiceProvider, _ctx: &Context): void fails ConfigError {
          let repo = try sp.try_resolve<TodoRepoState>();
          repo.seed_defaults();
          return ok();
      })
      .add_scoped_controller::<TodoController>();
}
```

```agni
// samples/todo_api/src/controller.agni
@weft::Controller { prefix: "/api/v1/todos" }
@weft::UseFilters { specs: "auth,audit@10" }
pub struct TodoController {
    @weft::Inject
    pub svc: AtomicShared<TodoService>; // M1 DI shares scoped services via AtomicShared<T>
}

pub struct ListQuery impl BindFromRequest {
    @FromQuery @DefaultInt { value: 1 } @Range { min: 1, max: 1000 }
    pub page: i32;
    @FromQuery @DefaultInt { value: 20 } @Range { min: 1, max: 100 }
    pub limit: i32;
    @FromQuery
    pub tag: ArrayList<String>;
}

pub struct CreateTodoDto impl Decode, Validate {
    @validate::TrimmedLength { min: 1, max: 120 }
    pub title: String;
    @validate::OneOf { values: "low|medium|high" }
    pub priority: String;
    @binding::Pattern { regex: "^[a-z0-9-]+$", message: "slug must be kebab-case" }
    pub slug: String?;
}

pub fn CreateTodoDto.validate_struct(self: &Self, out: &mut ValidationErrors) {
    discard self;
    discard out;
}

@weft::Get { path: "/" }
pub fn TodoController.list(
    self: &Self,
    ctx: &mut RequestContext,
    q: ListQuery
): Negotiated<TodoListView> fails TodoError {
    discard ctx;
    let items = try self.svc.get().list(&q);
    return ok(Negotiated.ok(move items));
}

@weft::Post { path: "/" }
@weft::UseFilter { name: "auth", arg: "writer", order: 1 }
pub fn TodoController.create(
    self: &Self,
    ctx: &mut RequestContext,
    _q: EmptyInput,
    body: CreateTodoDto
): Created<Todo> fails TodoError {
    discard ctx;
    let todo = try self.svc.get().create(move body);
    return ok(Created.new(todo.location.view(), move todo));
}
```

```agni
// samples/todo_api/tests/todo_api_test.agni
test "todo_api CRUD, validation, negotiation, filter auth, and DI override" {
    var srv = match TestServer.configure(configure_host)
        .override_toml("[todo]\npage_limit = 50\n")
        .replace_singleton_instance(Clock.fixed(1_700_000_000))
        .start() {
        ok(s) => move s,
        err(_) => { assert(false); return; },
    };
    var client = srv.client();

    // Unauthenticated rejected by D4 AuthFilter BEFORE D6 binding
    let unauth = client.post("/api/v1/todos")
        .json(&CreateTodoDto { title: String.from("Milk"), priority: String.from("low"), slug: null })
        .send();
    discard unauth.assert_problem(401, "Unauthorized");

    // Validation error accumulates all invalid fields as RFC 9457 ProblemDetails (D5 + D6)
    discard client.with_bearer("writer-token");
    let bad = client.post("/api/v1/todos")
        .json(&CreateTodoDto { title: String.from("   "), priority: String.from("urgent"), slug: String.from("Bad Slug!") })
        .send();
    discard bad.assert_problem(422, "Validation failed")
        .assert_validation_error("title")
        .assert_validation_error("priority")
        .assert_validation_error("slug");

    // Create + Content Negotiation (D8)
    let created_resp = client.post("/api/v1/todos")
        .json(&CreateTodoDto { title: String.from("Ship weft M2"), priority: String.from("high"), slug: String.from("ship-weft-m2") })
        .send();
    discard created_resp.assert_created().assert_header("Location", "/api/v1/todos/1");
    let created = created_resp.assert_json<Todo>();
    discard created;

    let plain_resp = client.get("/api/v1/todos")
        .accept("text/plain;q=0.9, application/json;q=0.5")
        .send();
    discard plain_resp.assert_ok()
        .assert_header_contains("Vary", "Accept")
        .assert_content_type("text/plain");
}
```

---

## 8. Implementation Slices & Agni Verification Matrix

### 8.1 Build Order

1. **S1 (`src/advice.agni`)**: `ProblemDetails`, `ProblemConfig`, `ErrorAdviceRegistry` (`TypeMap` keyed by `TypeId`), default mappers, `IntoActionResult` base.
2. **S2 (`src/filter.agni`)**: `RouteMetadata`, `FilterScope`/`FilterPhase`, `FilterContext`/`FilterNext`, `ActionFilter`, `@UseFilter`/`@UseFilters`/`@Tags`, deterministic sorter & nested `FilterNext` executor.
3. **S3 (`src/binding.agni`)**: `BindField`, `BindFromRequest` (`memory::Uninit` + `FieldMask` rollback), all `@From*`/`@Default*`/`@Required`/`@Pattern`, startup `CompiledBindingPlan`, form & bounded `with_multipart` / `MultipartForm`.
4. **S4 (`src/negotiate.agni`)**: Bounded `parse_accept` / `parse_media_type`, `Negotiable`, `Negotiated<T>`, `CodecRegistry` (`TypeMap`), `406`/`415`, `Vary: Accept` merge.
5. **S5 (`router.agni` + `controller.agni` + `host.agni` + `lib.agni`)**: Wire D4/D5/D6/D8 cleanly into `App`, `RequestContext`, `Next.run`, `ControllerGroup`, `HostBuilder`, split `Host` lifecycle hooks for D9.
6. **S6 (`src/testkit.agni` + `samples/todo_api/` + `tests/m2_*.agni` + `tools/check.py`)**: `TestServer` (`in_memory` + `live_http`), `TestClient`, RFC 6265 `CookieJar`, `TestResponse`, full sample app + tests, CI check gate.

### 8.2 Agni Language & Stdlib Compatibility Audit

| Design Element | Verified Agni / Stdlib Backing | Constraint / Invariant Checked |
|---|---|---|
| Typed `ErrorAdviceRegistry` | `std::reflect::{TypeId, type_id<T>(), TypeMap<V>}` | Pointer cast gated strictly by `TypeId` lookup; `const u8*` pointer parameter (`&err` view) |
| Action return dispatch (`fails TodoError`) | `const for <R: IntoResponse>` then fallback `const for <R: IntoActionResult>` | Zero overlapping impls; preserves 100% M0/M1 `IntoHttpError` |
| Scoped DI filters | `FilterContext.shared_service<F>()` -> `AtomicShared<F>` | Releases `&RequestContext` borrow before `around(&mut fctx, next)` |
| Non-repeatable annotations | `@UseFilter`, `@UseFilters { specs }`, `@Tags { entries }` | Honors singular `Method.annotation<A>(): A?` rule |
| Boilerplate-free `BindFromRequest` | `BindField` + `const for (f in meta::fields<Self>())` + `Uninit<Self>` + `FieldMask` | Drops only initialized fields via `fp.read()` on partial error; handles 0-field records; rejects `>1` body source at D7 startup |
| `@Pattern` validation | `std::regex::Regex.compile(pat)` | Thompson NFA ReDoS-safe; compiled once & cached per route in `CompiledBindingPlan` |
| Bounded multipart streaming | `with_multipart` callback borrowing `BodyStream` (`ctx.body_stream_with_limit`) + `MultipartReader` + `sanitize_filename` | No dangling borrow of local `BodyStream`; enforces `MultipartPolicy` byte/part caps |
| Accept header bounds | `MAX_ACCEPT_BYTES = 2048`, `MAX_ACCEPT_RANGES = 32`, strict `q=` parser | Prevents malformed/oversized `Accept` DoS; exact RFC 9110 `q=` 0..1000 validation |
| TestServer lifecycle & live_http | `Host?` + split `run_start_hooks` / `run_listeners_only` / `run_stop_hooks` + `TcpListener.bind("127.0.0.1:0")` | Synchronous socket bind in `build()`, clean `Host` thread move & join teardown, zero port races |
| CookieJar RFC 6265 | Host/domain matching, longest-path prefix, `Secure` flag gate, `Max-Age <= 0` eviction | Deterministic cookie replay without leaking across hosts/paths/schemes |
