# Weft roadmap

Design: `docs/architecture/weft.md`. Steps gate on build + touched tests; network code → reviewer high.

## M0 — Extraction from std::http (pure move, no behaviour change)
- [x] E0 Baseline: cairn http test pass list + bench numbers on cairn `main` (doc §4, §8)
- [x] E1 cairn: `std::http::server` (Exchange, Server, transport from router.cx §a), `std::http::conditional`, h3 handler API; `App` runs on top; no public change (doc §3)
- [x] E2 weft skeleton + move router b–f, controller, middleware, static_files, h3 wrappers; port tests + bench; green vs E1 cairn (doc §2, §5.2)
- [x] E3 cairn: delete moved code + facade lines, split/duplicate tests, regen std-index, docs (doc §4, §5.3) (cairn `87e8a2307`)
- [x] E4 Sign-off: pass list parity (42 cairn + 27 weft + 6x2 check), `clynx check` clean

## std follow-ups (found during M0, cairn)
- [ ] F1 503-on-saturation path closes with unread request → Windows RST, client loses 503 (pre-existing; flakes
  `test_http_concurrent_shutdown_wildcard_stream` exit 22, base 2/120). Fix: shutdown(write) + bounded drain
  (≤4 KiB / ≤50 ms) off accept thread before close (server.cx ~2539).
- [ ] F2 cairn `main` doesn't build on Linux (`src/daemon.cpp:1865` waitpid, `src/codegen/pool.cpp:137` parse_count)
  → blocks Linux runs for weft + syn.
- [ ] F3 compiler ICE E9000 "unchecked resource copy reached lowering": `if let v = found` (found: non-Copy `T?` from
  `ok(found)` match) nested in `for` over arrays; plain fn gives E0205 correctly. Repro
  `C:/repos/tmp/syn-ice/names_e9000_repro.cx` (found by syn S3).

## M1 — App model
- [x] D7 eager route validation via Host
- [x] D1 Host builder + lifecycle
- [x] D2 Services / DI (startup graph check)
- [x] D3 Typed layered config

## M2 — MVC ergonomics
- [x] D4 Filters / interceptors
- [x] D5 Error advice
- [x] D6 Binding v2
- [x] D8 Content negotiation
- [x] D9 Test kit
- [x] Sample `samples/todo_api` (D1–D9)

## M3 — Platform (done 2026-12-11; design + impl notes `docs/architecture/m3-platform.md` §8)
- [x] S1 D11 Auth (JWT / API key / Basic / AEAD cookie + CSRF, `AuthRegistry` + `AuthFilter`, D7 checks)
- [x] S2 D12 Ops: request log, traces, Prometheus metrics, health live / ready, drain grace, trusted proxies
- [x] S3 WebSocket helpers (`WsSession`, `WsRouteConfig`, auth before 101, same-origin default, 1001 close)
- [x] S4 D10 OpenAPI 3.1 + `/docs` (builtin explorer, CDN only with SRI), router precedence by specificity
- [x] S5 `samples/todo_api` M3 showcase (API key, spec + docs, ops, `/ws/todos` feed) + full gate

### M3 sign-off
Automated (from `packages/weft`):
- [x] `python tools/check.py --clynx <clynx>`: 6 targets x (check, check --test), reject fixtures, embed fixture,
      `clynx test`, todo_api check + test
Manual (user, from `samples/todo_api`, `clynx run`):
- [ ] `curl -i localhost:8080/api/v1/todos` -> 200 without a key
- [ ] `POST /api/v1/todos` without key -> 401 `WWW-Authenticate: ApiKey`; with `X-API-Key: demo-only-insecure-todo-key` -> 201
- [ ] `TODO_AUTH__API_KEY=<new key> clynx run`: demo key now 401, new key 201
- [ ] Browser `http://localhost:8080/docs`: explorer loads, no console CSP errors, lists `todos` ops, lock on writes
- [ ] `curl localhost:8080/health/ready` -> 200; `curl localhost:8080/metrics` -> `http_server_request_duration_seconds`
      with `http_route="/api/v1/todos/{id}"` labels
- [ ] WS: `websocat ws://localhost:8080/ws/todos` (no Origin) connects, a text frame returns `{"cursor":..,"events":[..]}`
      after a write; `websocat -H 'Origin: https://evil.example' ...` -> 403
- [ ] Ctrl+C: graceful stop, process exits 0 (sample has no drain grace, so no observable 503 window)

### M3 follow-ups (open; detail in m3-platform.md)
- [ ] Auth: raw `AtomicShared<AuthRegistry>` on a bare `App` not detected (needs std reflection of generic args) (§2.6)
- [ ] Auth: `ApiKeyAuth.with_query_param` documents header form only (two OR'd schemes needed) (§5.3)
- [ ] Config-driven auth schemes: AuthRegistry should resolve secrets from Config at build/validate time, so
      configure_host needs no early config snapshot and TestServer.configure works again (phase A candidate)
- [ ] Ops: switch gauges to std `UpDownCounter` once it exists; drop `observe_gauges` (§3.4)
- [ ] Ops: `url.scheme` + `error.type` attrs on `http.server.request.duration` (§3.4)
- [ ] Ops: `proto=` / `host=` from trusted proxies (same single-header walk) (§3.4)
- [ ] WS: `HostBuilder` allowed-hosts list vs DNS rebinding (§4.3)
- [ ] WS: server-push feed in todo_api once std reads can time out without aborting the H1 socket (std G3.5) (§8)
- [ ] OpenAPI: shared-bytes `ResponseBody` to drop the per-request spec memcpy (std gap) (§5.3)
- [ ] std rows (repo ROADMAP): G0.6 borrowck `&mut` through field, G2.6 `escape_js_string`, G3.5 WS close after
      cancel, G3.6 request scheme / is-secure

## A — audit fixes (2026-12-11, `docs/audit-2026-12-11.md` #n)
- [x] A0 cairn std: `Exchange.into_parts` keeps Context (#6), `Duration.parse` (#22), `SecretString`/`SecretBytes` (#16)
- [x] A1 weft sec: CORS creds+wildcard (#1), dotfiles (#3), form param cap + std percent_decode (#4, #19), Range seek (#10) + tests (#32)
- [x] A2 weft ctx + lifecycle: `RequestContext.context()` (#6), health ctx/deadline/TTL (#7), drain_grace (#8), Windows service + systemd (#26)
      (needs cairn A0: std `into_parts` 3-tuple, `service::run_service_with`, `std::os::systemd`)
- [x] A2 follow-up: SCM stop wait hint (was std's fixed 5 s `STOP_PENDING`, no checkpoints): std
      `ServiceOptions` + checkpoint ticker + preshutdown, weft passes `Host.stop_budget()` (grace + drain +
      stop hooks + 2 s; ASP.NET `RequestAdditionalTime` parity)
- [ ] A2 follow-ups: controller actions bind `&Context` directly (today via `RequestContext.context()`); systemd
      `STATUS=` / `RELOADING=1` (config reload) / `EXTEND_TIMEOUT_USEC` during long drains; weft-level
      systemd test once std can receive unix datagrams (std test covers the wire format); preshutdown timeout is
      written to the installed service config on every start (persistent, silent without change-config rights) →
      doc it in the service guide, or move it to an installer step
- [ ] Static files over MAX_PATH (260 chars) return 404: the `\\?\` prefix is kept on the opened file's real
      path but not on the root, so the containment check fails
- [ ] A3 weft perf: dispatch borrows (#11), typed auth meta (#12), metric store (#13), lazy DI scope (#14), openapi bytes (#15), ParsedForm name index (linear lookup today, capped by FormLimits.max_params); bench A/B
- [ ] A4 weft vocab: StringView helpers (#21), SystemTime (#17), std Duration/Secret (#16, #22), std http types / cookie jar (#18, #20)
- [ ] A5 design: DescribeResponse (#24), ws borrows/logger + same-origin default (#25, #2), trusted proxy (#27), raw_json (#28), docs escape/CSP (#9)
- [ ] A7 Range planner → std conditional (pending cairn): weft `plan_ranges` / `if_range_allows` switch to the std multi-range planner + If-Range helper in `std::http::conditional` once it lands
- [x] A8 CORS registration hook: `HostBuilder.enable_cors(cfg)` and `middleware::install_cors(&mut app, cfg)` validate `CorsConfig` at build/install time -> `ConfigError`
- [x] A9 Extract config + DI + host → own package `loom` (implemented in `packages/loom`; `weft` depends on `loom` and bridges `loom::HealthRegistry` via `use_loom_health` and `LoomError`/`HostedService` re-exports). Remaining weft-side DI/config ergonomics follow-ups tracked separately.
- [x] A6 JOSE home (#23): extracted to `packages/knot`; `weft::auth` delegates JWT/JWS/JWKS verification to `knot`

## M4 — Later
- [ ] D13 Views
- [ ] D14 Async handlers on std async http (repo ROADMAP G5.1; no `block_on` stopgap, user 2026-12-11): `async fn`
      actions + filters + ws handlers on the single reworked std server (plain fn = ready future); Context through
      every await; port weft router / host / testkit off the old sync API. Starts after M3 + A.
- [ ] D15 Native TypeScript + Zod client codegen (`weft::openapi` / `weft::codegen`): emit typed TS interfaces,
      Zod v4 schemas, and path/method/request/response bindings directly from `OpenApiDoc` / Clynx `@jtyped`
      reflection (deterministic output, honors `@jtyped::Rename`, `Option<T>`, `int64` safe bounds, `x-*`
      extensions) so Clynx+TS apps avoid frontend/backend contract drift without Node OpenAPI codegen deps.
