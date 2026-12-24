# weft

Opinionated HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework for Agni, backed by `knot` (JWT/JWS/JWKS), `loom` (lifecycle/health), `validate`, and `http_conditional`.

## Capabilities

- **Fluent `HostBuilder` & router** — Serve HTTP/1.1, HTTP/2, HTTPS (including reloadable TLS), and HTTP/3 (`bind_http`, `bind_https`, `bind_h3`) with specificity-ordered routing, graceful drain, and OS signal / Windows service / systemd integration.
- **Typed controllers & binding v2** — Annotation-driven controllers (`@Controller`, `@Get`/`@Post`/`@Put`/`@Delete`/`@Patch`) with typed extractors (`binding::Route<T>`, `binding::JsonBody<T>`, `@FromQuery`, `@FromHeader`, `@FromCookie`, `@FromForm`, `@FromMultipart`, `@FromServices`, `@FromPrincipal`), validation, content negotiation, and RFC 9457 `ProblemDetails` error advice.
- **Built-in middleware & ops** — CORS (`enable_cors`), security headers (`enable_security_headers`), compression, static / SPA / embedded assets (`serve_static`), OpenAPI 3.1 + `/docs` explorer (`enable_openapi`), structured JSON access logging, Prometheus `/metrics`, and `/health/live` + `/health/ready` probes (`enable_ops`, `use_loom_health`).
- **Authentication & WebSockets** — `knot`-powered JWT/JWKS bearer auth, API keys, Basic auth, AEAD cookie sessions + CSRF (`add_jwt_auth`, `add_api_key_auth`, `enable_auth`), and origin-hardened WebSocket routes (`ws`, `ws_with`, `WsSession`).
- **Zero-port `testkit`** — `TestServer` runs your exact `HostBuilder` setup in-memory or over loopback HTTP with config/DI overrides and an RFC 6265 cookie jar.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add weft
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
weft = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
weft = { path = "../agni-packages/packages/weft" }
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

## Binding optional fields

For a query field `tag: ArrayList<String>?`, an omitted key binds to `null`,
`?tag=` binds to one empty string, and `?tag=red&tag=blue` preserves both values
in order. Repeated headers work the same way. Every supplied item must parse.
Plain lists still bind to an empty list when omitted, and scalar fields still
use the first value.

With an attached DI scope, an optional `@FromServices` field is absent only
when its registration is missing. A missing scope, failed factory or missing
dependency of a registered service yields a binding error (HTTP 500).
`RequestContext.try_service<T>()` still returns `null` on lookup errors.

If you construct a `DiScopeHandle` yourself, replace the `try_borrow` callback
with `has_id`, a registration check that never constructs a service. A custom
`BindField` service wrapper should override `service_type_id()` when its key
differs from the wrapper type. For example, `ServiceRef<T>` uses the
`AtomicShared<T>` registration.

After a nonfatal parse failure the binder checks successfully bound fields
with the same Validate rules used for complete requests. Cross-field
`validate_struct` hooks run only on complete records. For field rules alone,
a JSON body used with automatic controller registration can implement `Decode`
without an empty validation hook. For cross-field rules on this path, expose
`pub fn MyBody.validate_struct(self: &Self, out: &mut validate::ValidationErrors)`
even on a private record. Automatic registration and reflective record binding
cannot discover private methods from another module and will skip them.
The explicit `controller::mount_json` entry requires `validate::Validate`
and calls its method through the interface, including private implementations
on module-local records.

### Building a field error

Pass one `FieldFailure` to `BindingError.from_fields` in place of the old
`(parse_or_missing, validation)` flags. The constructor takes ownership of
the field list and preserves the order, messages and application-defined codes.

| Previous flags | Category | HTTP status |
| --- | --- | --- |
| true, false | .parse_or_missing | 400 |
| false, true | .validation | 422 |
| true, true or false, false | .combined | 422 |

```agni
let failure = BindingError.from_fields(move issues, .parse_or_missing);
```

The reflected binder checks every initialized field before rejecting a partial
record. For example, an invalid integer and a required empty string can both
appear in the same 422 response. Fatal request errors still take precedence.
Repeated query or header fields always use `parse_many`, even with one value.
A single match borrows request storage. Additional matches require a contiguous
scratch list in wire order. Parse borrowed text into an owned value if the
result needs to survive the request.

## Media negotiation and test requests

Register a bare codec media type or add a single `charset=utf-8` parameter.
The same registration replaces its encoder. Adding or dropping the charset
on an existing custom codec, supplying a profile or choosing another charset
fails registration. `HostBuilder.add_codec` reports the error when building
the host. An Accept range with unsupported constraints matches no candidate.
A requested UTF-8 charset matches only candidates that emit it. Extensions
after `q` do not affect ranking.

In the test client, a per-request `Content-Type` wins in either call order.
Otherwise the selected body helper sets the type, including any multipart
boundary. The client default applies when neither supplies a value.

## Validation and generated schemas

The binder uses Unicode whitespace for blank and trimmed-length checks.
OpenAPI enums preserve spaces and empty choices from `OneOf` and list each
value once. The wholly empty declaration excludes all strings, while a
nullable property can still be null. `Length` describes raw input.
`TrimmedLength` appears in the description and can raise the raw minimum.
Padding does not count toward a trimmed maximum.

### Checking a generated client against a controller

Register each request and response record with `HostBuilder.openapi_register_record<T>()`
before generating the document. Check the emitted properties, required fields and nullable
members against an actual response. A client generated from an anonymous object schema
can compile while losing those details.

For a domain conflict, register a shared `on_error_response` handler and test the public
status, typed details and headers together. Keep private causes in the handler. Test the
unconfigured host separately. A missing registration and a failed service lookup have
different meanings even when a convenience accessor returns `null` for both.

Review the document alongside HTTP tests. In a controller with typed catalog responses, the 201 response
described `Location`, while the 200 response's `ETag`, the raw file payload, a manually
parsed query limit and the automatic 415 response needed separate checks. The document
covered 503 only through its default response. Declare such details explicitly where
supported and verify that the generated client handles the remaining cases. Test policy
decisions independently of any capability metadata.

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
| Error types | `ConfigError` (`ConfigErrorKind`), `BindingError` (`BindingErrorKind`, `FieldFailure`), `AuthError` (`AuthErrorKind`), `WsSessionError`, `ProblemDetails` (`HttpProblem`, `ErrorAdviceRegistry`) |

## Check & Test

```sh
agni check --target windows-x64 --test --lint
agni check --target linux-x64 --test --lint
agni test --test-jobs 4
```

### Post-Quantum Authentication & Transport Policy

- **ML-DSA JWT / JWKS auth (`weft::auth`)**: `JwtVerifyKey::ml_dsa(mldsa::VerifyingKey)` verifies `ML-DSA-44`, `ML-DSA-65`, and `ML-DSA-87` bearer tokens alongside RFC 9964 AKP `JwksCache` issuers (enforcing explicit algorithm allow-lists and failing closed on tampered signatures, algorithm confusion, or `"priv"` JWKs).
- **Hybrid TLS & HTTP/3 (`weft::host`)**: HTTPS and WebSocket listeners preserve `std::net::tls::ServerConfig` `KeyExchangePolicy` and `PeerSignaturePolicy` across hot certificate reloads; `HostBuilder.bind_h3_config(addr, quic::ServerConfig)` binds HTTP/3 with explicit QUIC key-exchange and peer-signature policy enforcement.

## License

MIT
