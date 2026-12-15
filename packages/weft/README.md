# weft

Opinionated HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework for Agni, backed by `knot` (JWT/JWS/JWKS), `loom` (lifecycle/health), `validate`, and `http_conditional`.

## Capabilities

- **Fluent `HostBuilder` & router** — Serve HTTP/1.1, HTTP/2, HTTPS (including reloadable TLS), and HTTP/3 (`bind_http`, `bind_https`, `bind_h3`) with specificity-ordered routing, graceful drain, and OS signal / Windows service / systemd integration.
- **Typed controllers & binding v2** — Annotation-driven controllers (`@Controller`, `@Get`/`@Post`/`@Put`/`@Delete`/`@Patch`) with typed extractors (`binding::Route<T>`, `binding::JsonBody<T>`, `@FromQuery`, `@FromHeader`, `@FromCookie`, `@FromForm`, `@FromMultipart`, `@FromServices`, `@FromPrincipal`), validation, content negotiation, and RFC 9457 `ProblemDetails` error advice.
- **Built-in middleware & ops** — CORS (`enable_cors`), security headers (`enable_security_headers`), compression, static / SPA / embedded assets (`serve_static`), OpenAPI 3.1 + `/docs` explorer (`enable_openapi`), structured JSON access logging, Prometheus `/metrics`, and `/health/live` + `/health/ready` probes (`enable_ops`, `use_loom_health`).
- **Authentication & WebSockets** — `knot`-powered JWT/JWKS bearer auth, API keys, Basic auth, AEAD cookie sessions + CSRF (`add_jwt_auth`, `add_api_key_auth`, `enable_auth`), and origin-hardened WebSocket routes (`ws`, `ws_with`, `WsSession`).
- **Zero-port `testkit`** — `TestServer` runs your exact `HostBuilder` setup in-memory or over loopback HTTP with config/DI overrides and an RFC 6265 cookie jar.

## Quickstart

Add `weft` to `agni.toml`:

```toml
[dependencies]
weft = { path = "../weft" }
```

### 5-Line Hello World

```agni
import std::http::message::Response;
import weft;

fn main(): i32 {
    var hb = weft::Host.builder();
    hb.get("/", fn(_ctx: &mut weft::RequestContext): Response { return Response.text(200, "hello, weft"); });
    return match hb.run("127.0.0.1:8080") { ok() => 0, err(_) => 1 };
}
```

## Examples

### Typed Controller (`binding::Route<T>` & `binding::JsonBody<T>`)

```agni
import std::json::typed::Decode;
import std::json::typed::Encode;
import std::string::String;
import weft::binding;
import weft::controller as ctrl;
import weft::host::HostBuilder;
import weft::router::RequestContext;

struct CreateItem impl Decode {
    pub title: String;
}

struct ItemView impl Encode {
    pub id: i64;
    pub title: String;
}

@ctrl::Controller { prefix: "/api/items" }
struct ItemsController {}

@ctrl::Get { path: "/{id}" }
pub fn ItemsController.get(
    self: &Self,
    _ctx: &mut RequestContext,
    id: binding::Route<i64>
): ctrl::Json<ItemView> {
    return ctrl::Json<ItemView>.ok(ItemView {
        id: (move id).into_inner(),
        title: String.from("widget"),
    });
}

@ctrl::Post { path: "" }
pub fn ItemsController.create(
    self: &Self,
    _ctx: &mut RequestContext,
    body: binding::JsonBody<CreateItem>
): ctrl::Json<ItemView> {
    let input = (move body).into_inner();
    return ctrl::Json<ItemView>.created(ItemView { id: 1, title: move input.title });
}

fn mount_items(hb: &mut HostBuilder) {
    hb.add_controller_v2<ItemsController>();
}
```

### CORS, Static / SPA Files, Security Headers & Ops Middleware

```agni
import loom;
import std::context::Context;
import std::sync::AtomicShared;
import std::time::duration::Duration;
import weft::host::Host;
import weft::middleware;
import weft::ops;
import weft::static_files::StaticConfig;

fn configure_platform() {
    let loom_health = AtomicShared.new(loom::HealthRegistry.new());
    loom_health.get().register_fn(
        "db",
        .readiness,
        Duration.from_secs(1),
        fn(_c: &Context): loom::HealthCheckResult { return loom::HealthCheckResult.healthy(); }
    );

    let cors = middleware::CorsConfig.new()
        .with_allowed_origin("https://app.example")
        .with_allowed_methods("GET, POST, OPTIONS")
        .with_allowed_headers("Content-Type, Authorization")
        .with_allow_credentials(true);

    var hb = Host.builder();
    hb.enable_ops(ops::OpsConfig.with_service("store-api", "0.1.0"))
        .use_loom_health(loom_health)
        .enable_security_headers(middleware::SecurityHeadersConfig.new())
        .enable_cors(move cors)
        .serve_static("./dist", StaticConfig.new().with_spa_fallback(true));
}
```

### `knot`-Backed JWT Authentication

```agni
import std::http::message::Response;
import weft::auth;
import weft::controller as ctrl;
import weft::host::HostBuilder;
import weft::router::RequestContext;

@ctrl::Controller { prefix: "/api" }
struct SecureController {}

@ctrl::Get { path: "/public" }
@auth::AllowAnonymous
pub fn SecureController.public(self: &Self, _ctx: &mut RequestContext): Response {
    return Response.text(200, "public");
}

@ctrl::Get { path: "/admin" }
@auth::RequireRole { role: "admin" }
pub fn SecureController.admin(self: &Self, ctx: &mut RequestContext): Response {
    if let p = auth::principal(ctx) {
        return Response.text(200, p.subject.view());
    }
    return Response.text(401, "unauthorized");
}

fn configure_jwt(hb: &mut HostBuilder, jwks: auth::JwksCache) {
    let jwt_cfg = auth::JwtVerifyConfig.new()
        .allow_alg(.eddsa)
        .with_jwks_cache(move jwks)
        .with_issuer("https://idp.example")
        .with_audience("my-api");

    hb.add_jwt_auth(move jwt_cfg)
        .require_auth_by_default()
        .add_controller_v2<SecureController>();
}
```

### WebSockets (`WsRouteConfig` & `WsSession`)

```agni
import std::context::Context;
import weft::host::HostBuilder;
import weft::ws::WsRouteConfig;
import weft::ws::WsSession;

fn configure_ws(hb: &mut HostBuilder) {
    // Same-origin policy is enforced by default to prevent CSWSH.
    let cfg = WsRouteConfig.new().require_auth();
    hb.ws_with(
        "/ws/echo",
        move cfg,
        fn(session: &mut WsSession, ctx: &Context) {
            while (true) {
                match session.recv(ctx) {
                    ok(msg_opt) => {
                        if let msg = move msg_opt {
                            if let txt = msg.as_text() {
                                discard session.send_text(ctx, txt);
                            }
                        } else {
                            break;
                        }
                    },
                    err(_) => { break; },
                }
            }
        }
    );
}
```

### OpenAPI Vendor Extensions (`x-*`)

```agni
@ctrl::Get { path: "/admin" }
@openapi::Extension { key: "x-required-capability", value: "\"admin\"" }
pub fn AdminController.show(self: &Self, _ctx: &mut RequestContext): Response {
    return Response.text(200, "ok");
}
```

### Integration Testing (`testkit`)

```agni
import weft::host::HostBuilder;
import weft::testkit::TestServer;

fn test_app(configure: fn(&mut HostBuilder)) {
    var srv = match TestServer.configure(configure)
        .override_toml("[app]\nbanner = \"test\"\n")
        .start() {
        ok(s) => move s,
        err(_) => { assert(false, "TestServer failed"); return; },
    };

    var cli = srv.client();
    let res = cli.get("/api/items/42").send();
    res.assert_ok();
    let item = res.assert_json<ItemView>();
    assert(item.id == 42, "decoded JSON response");
}
```

For a full multi-file application showcase (config, DI, filters, error advice, auth, OpenAPI, ops, WebSockets, and tests), see [samples/todo_api/README.md](samples/todo_api/README.md).

## API Quick Reference

| Area / Type | Key Methods / Purpose |
| --- | --- |
| `Host` / `HostBuilder` | `Host.builder()`, `get`/`post`/`put`/`delete`/`patch`/`route`, `add_controller_v2<C>()`, `add_scoped_controller_v2<C>()`, `enable_cors`, `enable_security_headers`, `serve_static`, `enable_ops`, `use_loom_health`, `enable_openapi`, `add_jwt_auth`/`add_api_key_auth`/`add_basic_auth`/`add_cookie_session`, `require_auth_by_default`, `ws`/`ws_with`, `bind_http`/`bind_https`/`bind_h3`, `build()`, `run(addr)`, `run_until_signal()`, `run_as_service(name)` |
| Controllers & Binding | `@Controller`, `@Get`/`@Post`/`@Put`/`@Delete`/`@Patch`, `binding::Route<T>`, `binding::JsonBody<T>`, `@FromQuery`/`@FromRoute`/`@FromHeader`/`@FromCookie`/`@FromForm`/`@FromMultipart`/`@FromServices`/`@FromPrincipal`, `ctrl::Json<T>`, `ctrl::Created<T>`, `ctrl::NoContent` |
| Auth (`weft::auth`) | `JwtVerifyConfig`, `JwtVerifier`, `JwtSigner`, `JwksCache`, `ApiKeyAuth`, `BasicAuth`, `CookieSessionManager`, `AuthRegistry`, `Principal`, `@AllowAnonymous`, `@Authorize`, `@RequireRole`, `@RequireAnyRole`, `@RequireScope`, `@RequirePolicy`, `principal(ctx)`, `shared_principal(ctx)` |
| Middleware & Static | `CorsConfig`, `SecurityHeadersConfig`, `CompressionConfig`, `StaticConfig`, `StaticDir`, `StaticAssets`, `TrustedProxyConfig` |
| Ops & OpenAPI | `OpsConfig`, `HealthRegistry`, `HealthCheckResult`, `PrometheusMetricStore`, `OpenApiConfig`, `@Summary`, `@Description`, `@ResponseDoc`, `@Extension`, `@HideFromDocs`, `set_route_extension`, `set_route_extension_str` |
| WebSockets (`weft::ws`) | `WsRouteConfig`, `WsSession` (`recv`, `recv_idle`, `recv_json<T>`, `send_text`, `send_binary`, `send_json<T>`, `ping`, `pong`, `close`, `principal`, `path_param`, `query_param`, `shared<T>`) |
| Testing (`weft::testkit`) | `TestServer.configure(fn)`, `with_mode(.in_memory \| .live_http)`, `override_toml`, `override_env`, `replace_singleton_instance<T>`, `start()`, `client()`, `TestClient` (`get`/`post`/`put`/`delete`, `send`, `cookie`), `TestResponse` (`assert_ok`, `assert_status`, `assert_json<T>`, `text`) |
| Error types | `ConfigError` (`ConfigErrorKind`), `BindingError` (`BindingErrorKind`), `AuthError` (`AuthErrorKind`), `WsSessionError`, `ProblemDetails` (`HttpProblem`, `ErrorAdviceRegistry`) |

## Check & Test

```sh
agni check --target windows-x64 --test --lint
agni check --target linux-x64 --test --lint
agni test --test-jobs 4
```

## License

MIT
