> **Superseded (historical M0 record):** The additive controller stance below is superseded by the pre-1.0 breaking API cutover documented in [`../migration-guide.md`](../migration-guide.md).

# Weft — design

Status: draft for review (2026-12-08). Nothing moved yet.

## 1. Problem

`std::http` (25.5k lines, cairn `stdlib/std/http/`) mixes two things:
- **mechanism**: protocols, parsers, transport. Every framework needs these; there's one correct way to do them.
- **policy**: how an app is laid out (routing, middleware order, controllers, binding, CORS defaults, SPA static hosting).

Goal: std = building blocks anyone can build a framework on; weft = opinionated .NET MVC / Spring-style framework on top.

Rules (user 2026-12-08):
1. Pure move: existing behaviour unchanged, nothing removed, no lost capability.
2. Only user change: depend on weft + change import root (`std::http::X` → `weft::X`). Same names, same signatures.
3. New weft designs are additions on top. Existing `App`/controller code compiles + behaves the same.

## 2. Split

Test: stays in std if any framework needs it and there's one correct way (RFC behaviour, wire format, security-sensitive parsing). Moves if it decides app structure.

### Stays in std (`std::http`)
| File | Why |
|---|---|
| types, message, parser | core protocol |
| cookie | RFC 6265; `message.agni` needs it (`Request.cookies`, `Response.set_cookie`) |
| events | transport telemetry; h2 is generic over the event hook |
| multipart | streaming RFC 7578 parser, primitive |
| compress | content-coding negotiation, primitive |
| client, h2, qpack | protocol |
| h3 | stays; decoupled from `App` (see 3.2) |
| **new `server.agni`** | transport half of `router.agni` (3.1) |
| **new `conditional.agni`** | ETag / If-None-Match / Range / 206 / 416 evaluation + safe path resolution, lifted from `static_files.agni` (3.3) |
| `mime_for_path` | primitive; moves from static_files to `types` or its own module, same name |

### Moves to weft
| From std | To weft | Contents |
|---|---|---|
| `router.agni` sections b–f (~1.7k lines) | `weft::router` | `App`, `RouteTemplate`, `RouteMeta`, `Next`, `MiddlewareFn`, `PipelineStage`, `PipelineOutcome`, `ConfigError(Kind)`, `RequestContext` (framework fields), `BodyStream` re-export |
| `controller.agni` | `weft::controller` | annotations, binding, `IntoResponse`, `Json`/`Created`/`NoContent`/`HttpProblem`, `ControllerGroup`, `register*` |
| `middleware.agni` | `weft::middleware` | `CorsConfig`, `apply_cors`, `SecurityHeadersConfig`, `apply_security_headers` (opinionated defaults: CSP, HSTS) |
| `static_files.agni` minus primitives | `weft::static_files` | `StaticConfig` (SPA fallback, `/assets/` immutable, `/api/` exclude), `StaticDir`, `StaticAssets` |
| `App.serve*` / `try_serve*` / `serve_tls*` / `serve_tls_reloadable` / `serve_listener` | same methods on `weft::App` | thin delegation to `std::http::server` |
| h3 `serve(app, …)` / `serve_with_drain` / `serve_endpoint*` taking `AtomicShared<App>` | `weft::h3::serve*` | same signatures, wrap std h3 handler API |

Facade: `weft` lib root (`src/lib.agni`) re-exports moved names the way `std/http.agni` did (`weft::App`, `weft::RequestContext`, `weft::CorsConfig`, …). `std/http.agni` drops those lines and keeps the rest.

Migration for users:
```
// before                                   // after (agni.toml: weft = { path = ".../packages/weft" })
import std::http::App;                      import weft::App;
import std::http::controller;               import weft::controller;
import std::http::middleware::CorsConfig;   import weft::middleware::CorsConfig;
import std::http::h3;  (h3::serve(app,..))  import weft::h3;   (h3::serve(app,..))
```
Annotations change root too: `@controller::Get{..}` keeps its form, with `controller` now bound to `weft::controller`.

## 3. Std-side refactors (behaviour-preserving, needed so std stays complete)

### 3.1 `std::http::server` (from router.agni section a, ~2.4k lines)
Today the transport calls `App.dispatch_ctx(&mut RequestContext)`, and `RequestContext` holds the lazy body reader. Split:
- `Exchange`: transport half of `RequestContext`: `req`, lazy `HttpReader` body (`read_body`, `body_stream`, `BodyStream`), 100-continue writer, `max_body_bytes`, raw read/write adapters (router.agni 620-691, 758-935).
- `Server { limits: ServerLimits, handler, on_event }`. Handler = `own Fn(&mut Exchange): Response + Share + Transfer`.
- Stay in std: `ShutdownToken`, `ReloadableTls`, `error_response_for_http`, h1 shards + monitor, worker pool, accept loop, TLS/ALPN, h2 glue, slowloris / deadline guards. Same behaviour and limits.
- `serve_accept_loop` no longer calls `validate_routes`; `weft::App.serve*` validates before handing over (same order as today: validate → bind → accept).
- `HttpReader` `pub(std)` methods stay `pub(std)`, because their only users stay in std.

weft `RequestContext` = `Exchange` + framework fields (items, extensions, route tags, `last_stage`). It wraps the `&mut Exchange`, and all existing `RequestContext` methods keep their signatures (body methods forward).

### 3.2 h3 decoupling
h3 server takes the h2-style handler: `F: Fn(Request): Response + Share + Transfer`, `ServerLimits`, `&ShutdownToken`. `App` is gone from std. The `H3Client` half is untouched.

### 3.3 `static_files` primitives
ETag generation, conditional / Range evaluation and traversal-safe path join → `std::http::conditional` (pub). `weft::static_files` calls them. Byte-identical responses.

### 3.4 `pub(std)` items weft needs
- `types.agni` `is_valid_header_name` / `is_valid_header_value` → `pub` (useful to any framework).
- `eq_ascii_icase`, `eq_sv` → weft keeps private copies (trivial, wrong home for public std API).
- `cookie.agni` `parse_cookie_pair_bounds` stays `pub(std)` (only `message.agni` uses it).

## 4. Tests, benches, docs

- Inline router/controller/middleware/static tests in `tests/test_compiler.py` (controller_ergonomics, std_http_and_controller, controller_auto_register, validate_and_controller_groups, middleware_and_extensions, static_spa_and_compress, embed_dir_basic_and_static_assets, http_concurrent_shutdown_wildcard_stream, cookies, server_events_and_json_logger, sql_prepared_cursor_pool_savepoint, os_windows_service_api, …): each program moves to `packages/weft/tests/` as an integration test (`fn main(): i32`) with only its imports changed. Assertions identical.
- `tests/std_os/http/*.agni` (18): transport ones (h1_shards, slowloris, tls_slowloris, stream_pending, h3_*, https_hardening) are **duplicated**. The cairn copy is rewritten against `std::http::server` to keep std's transport covered; the weft copy is unchanged apart from imports, to prove `App` behaves the same. Framework ones (path_routing, middleware_ext, static_spa_compress, streaming_multipart, cookies' App parts) move.
- Regression proof: run the full old suite on cairn `main` → record pass list → after the move, every test passes in its new home. Counts must match.
- `benchmarks/http/crux/server.agni` → `packages/weft/benchmarks/http/`; std gets a raw-`Server` bench, so App overhead vs raw transport becomes measurable.
- `docs/std-index.md` regenerated (`scripts/gen_std_index.py`). `http-design-review.md` / `http-perf.md`: framework sections copied to `packages/weft/docs/`, cairn keeps transport parts + pointer.

## 5. Rollout order (each step builds + tests green alone)

1. **cairn**: add `server.agni`, `conditional.agni`, h3 handler API. `router.agni` keeps `App` but runs on `std::http::server` internally. Full http suite green. No public change.
2. **weft**: package skeleton (`agni.toml`, `src/lib.agni`), copy router b–f, controller, middleware, static_files, h3 wrappers. Port tests + bench. Green against step-1 cairn.
3. **cairn**: delete moved code + facade lines; move or duplicate tests; regen std-index; docs. Green.
4. Repoint anything outside cairn that used `std::http::App` (none found besides benchmarks).

cairn work happens on a branch in a worktree (cairn `main` is ahead 58 + has local edits; not touched).

## 6. New weft designs (additive)

Shaped by Agni facts: no macros, no owned trait objects (`own Fn` closures for dynamic storage), comptime `meta::methods/fields` + user annotations, `AtomicShared` for shared state, no hidden allocation, panic = abort, `fails`/`try` errors.

| # | Design | .NET / Spring analog | Shape |
|---|---|---|---|
| D1 | **Host** | `WebApplication` / Spring Boot | `Host.builder()` → config + services + logging + `App` + lifecycle (graceful shutdown on signal / Windows service stop via `ShutdownToken`). `host.run()`. Plain `App` still works without it. |
| D2 | **Services (DI)** | `IServiceCollection` / `@Autowired` | Type-keyed container. Lifetimes: singleton (`AtomicShared<T>`), scoped (per request, stored in `RequestContext` items), transient (`own Fn(&Scope): T`). Constructor injection: controller fields annotated `@weft::Inject` filled via `meta::fields`. Whole graph checked at `build()`: missing service, cycle, scoped-into-singleton (captive) → `ConfigError` at startup, never per request. No hidden global. |
| D3 | **Typed config** | `IOptions<T>` / `@ConfigurationProperties` | Layered sources (json file → env → args, later wins) → `T: Decode + Validate`, `@weft::Section{name}`. Injected as a singleton. Invalid config fails startup. |
| D4 | **Filters + interceptors** | Action filters / `HandlerInterceptor` | `interface Filter { fn before(self: &Self, ctx): Response?; fn after(self: &Self, ctx, resp: &mut Response); }`. Global, per-group, per-controller (`ControllerGroup.with_filter`). Built on existing `RouteMeta` policies + after-hooks; no new pipeline. |
| D5 | **Error advice** | `@ControllerAdvice` / exception filters | Controller methods annotated `@weft::Handles` map an error type → `Response`. Default: RFC 9457 problem via existing `HttpProblem`. |
| D6 | **Binding v2** | model binding / `@RequestParam` | New sources `@Form`, `@Cookie`, `@Service`. Drop `default_input` boilerplate (known gap) by using field default initializers via `meta`. Old `Bindable.default_input` still honoured. |
| D7 | **Eager route validation** | startup route check | `Host.build()` runs `validate_routes`, so conflicts surface at boot (known gap: deferred today). `App` behaviour unchanged. |
| D8 | **Content negotiation** | output formatters | `interface Formatter`; JSON default; picked by `Accept`. `Json<T>` unchanged. |
| D9 | **Test kit** | `WebApplicationFactory` / `MockMvc` | `TestClient` drives `App.dispatch` in memory (no sockets) + service overrides. Fast tests for user apps. |
| D10 | **OpenAPI** | Swashbuckle / springdoc | Comptime walk of controller annotations + `json::typed` shapes → OpenAPI 3.1 JSON, optionally served at `/openapi.json`. |
| D11 | **Auth** | `[Authorize]` / Spring Security | Auth scheme interface (bearer, cookie session) + `@weft::Authorize{policy}` → existing route policies. Needs a std crypto check first (HMAC/JWS). |
| D12 | **Ops** | health checks / Actuator | `/health` (live + ready), request-log middleware on `std::log::JsonLogger`, server events → metrics. |
| D13 | **Views** | Razor / Thymeleaf | Typed templates compiled at build time (`@build::embed_text` + const parse) → `View<Model>`. Later milestone. |
| D14 | **Async handlers** | async controllers | Waits on std http going async (server is thread-per-connection / shards today). Tracked, not designed yet. |

## 7. File map (weft)
```
packages/weft/
  agni.toml  agni.lock  README.md  ROADMAP.md  STATE.md
  src/lib.agni              facade (same names as old std::http facade for moved items)
  src/router.agni  controller.agni  middleware.agni  static_files.agni  h3.agni   (moved)
  src/host.agni  di.agni  config.agni  filter.agni  ...                         (new, D1+)
  tests/*.agni              ported integration tests
  benchmarks/http/
  docs/architecture/weft.md
```

## 8. Verification
- Step gates: build + touched tests.
- Extraction done when: old-suite pass list == new pass list (cairn + weft combined); bench within noise of the pre-move baseline (same machine, A/B); `agni check` clean on cairn stdlib + weft; std-index check green.
- New designs: one test per feature, plus a sample app (`packages/weft/samples/todo_api`) that uses D1–D9 end to end.

## 9. Open questions
- Package / annotation root name: `weft` (`@weft::Inject`). Assumed.
- Manifest: `agni.toml` (new name) for weft; rhift/veyl still on `crux.toml` + stale lock format 3 issue (separate fix).
