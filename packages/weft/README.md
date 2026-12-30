# weft

HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework for Agni, built on `knot`, `loom`, `validate`, `http3`, `quic`, and `http-conditional`.

## Install

```sh
agni add weft
```

Or pin in `agni.toml`:

```toml
[dependencies]
weft = "0.12.1"
```

## Quickstart

From [examples/hello_server.agni](examples/hello_server.agni):

```agni
module main;

import std::http::message::Response;
import std::io;
import weft;

fn build_host(): weft::HostBuilder {
    var hb = weft::Host::builder();
    hb.get(
        "/",
        fn(_ctx: &mut weft::RequestContext): Response {
            return Response::text(200, "hello, weft");
        }
    );
    return hb;
}

fn main(): i32 {
    var hb = build_host();
    match hb.build() {
        ok(_host) => {
            return 0;
        },
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    }
}
```

To listen on a socket, call `hb.run("127.0.0.1:8080")` (or `hb.bind_http(...)` / `hb.bind_https(...)` / `hb.bind_h3(...)` followed by `build()` and `run_until_signal()`).

## Features

- `HostBuilder` / `Host` routing HTTP/1.1, HTTP/2, HTTPS (including reloadable TLS), and HTTP/3 with drain timeouts and signal/service integration.
- Annotation-driven controllers (`@Controller`, `@Get`, `@Post`, `@Put`, `@Delete`, `@Patch`) with typed extractors (`binding::Route<T>`, `binding::JsonBody<T>`, `@FromQuery`, `@FromHeader`, `@FromCookie`, `@FromForm`, `@FromMultipart`, `@FromServices`, `@FromPrincipal`), `validate` rules, content negotiation, and RFC 9457 `ProblemDetails`.
- Middleware and ops helpers: CORS (`enable_cors`), security headers (`enable_security_headers`), compression, static / SPA / embedded assets (`serve_static`), OpenAPI 3.1 + `/docs` (`enable_openapi`), JSON access logging, Prometheus `/metrics`, and `/health/live` + `/health/ready` probes (`enable_ops`, `use_loom_health`).
- Auth helpers (`weft::auth`) backed by `knot`: JWT/JWKS bearer auth (including ML-DSA / RFC 9964 AKP keys), API keys, Basic auth, cookie sessions, and route annotations (`@AllowAnonymous`, `@Authorize`, `@RequireRole`, `@RequireAnyRole`, `@RequireScope`, `@RequirePolicy`).
- WebSocket routes (`ws`, `ws_with`, `ws_async`, `WsRouteConfig`, `WsSession`) with configurable same-origin check and auth integration.
- `weft::testkit` (`TestServer`, `TestClient`, `TestResponse`) for in-memory or loopback HTTP testing with config/DI overrides and cookie jars.

## Common Patterns

### Typed controller with `binding::Route<T>` and `binding::JsonBody<T>`

From [examples/routing.agni](examples/routing.agni):

```agni
@ctrl::Controller { prefix: "/api/items" }
struct ItemsController {}

@ctrl::Get { path: "/{id}" }
pub fn ItemsController.get(
    _ctx: &mut RequestContext,
    id: binding::Route<i64>
): ctrl::Json<ItemView> {
    return ctrl::Json<ItemView>::ok(
        ItemView { id: (move id).into_inner(), title: String::from("widget") }
    );
}

@ctrl::Post { path: "" }
pub fn ItemsController.create(
    _ctx: &mut RequestContext,
    body: binding::JsonBody<CreateItem>
): ctrl::Created<ItemView> {
    let input = (move body).into_inner();
    return ctrl::Created<ItemView>::new(
        "/api/items/1",
        ItemView { id: 1, title: move input.title }
    );
}
```

### Auth route annotation

```agni
@ctrl::Get { path: "/admin" }
@auth::RequireRole { roles: "admin" }
pub fn SecureController.admin(self: &Self, ctx: &mut RequestContext): Response {
    if let p = auth::principal(ctx) {
        return Response::text(200, p.subject.view());
    }
    return Response::text(401, "unauthorized");
}
```

For a full multi-file application showcase (config, DI, filters, error advice, auth, OpenAPI, ops, WebSockets, and tests), see [samples/todo_api/README.md](samples/todo_api/README.md).

## API Summary

| Area | Key Symbols |
| --- | --- |
| Host & Routing | `Host::builder()`, `get`/`post`/`put`/`delete`/`patch`/`route`, `add_controller<C>()`, `add_scoped_controller<C>()`, `add_controller_in<C>(&group)`, `add_scoped_controller_in<C>(&group)`, `bind_http`, `bind_https`, `bind_https_reloadable`, `bind_h3`, `bind_h3_config`, `build()`, `run(addr)`, `run_until_signal()`, `run_as_service(name)` |
| Controllers & Binding | `@Controller`, `@Get`/`@Post`/`@Put`/`@Delete`/`@Patch`, `binding::Route<T>`, `binding::JsonBody<T>`, `@FromQuery`/`@FromRoute`/`@FromHeader`/`@FromCookie`/`@FromForm`/`@FromMultipart`/`@FromServices`/`@FromPrincipal`, `ctrl::Json<T>`, `ctrl::Created<T>`, `ctrl::NoContent`, `BindingError::from_fields` |
| Auth (`weft::auth`) | `JwtVerifyConfig`, `JwtVerifier`, `JwtSigner`, `JwksCache`, `ApiKeyAuth`, `BasicAuth`, `CookieSessionManager`, `AuthRegistry`, `Principal`, `@AllowAnonymous`, `@Authorize`, `@RequireRole`, `@RequireAnyRole`, `@RequireScope`, `@RequirePolicy` |
| Middleware & Ops | `CorsConfig`, `SecurityHeadersConfig`, `CompressionConfig`, `StaticConfig`, `TrustedProxyConfig`, `OpsConfig`, `HealthRegistry`, `OpenApiConfig`, `@Summary`, `@Description`, `@ResponseDoc`, `@Extension`, `@HideFromDocs` |
| WebSockets (`weft::ws`) | `WsRouteConfig`, `WsSession`, `AsyncWsSession`, `ws_route`, `ws_async_route` |
| Testing (`weft::testkit`) | `TestServer`, `TestHostBuilder`, `TestClient`, `TestRequestBuilder`, `TestResponse` |
| Errors | `ConfigError`, `BindingError` (`FieldFailure`), `AuthError`, `WsSessionError`, `ProblemDetails` |

## Notes for Consumers

- **Controller API migration (breaking):** Legacy `ctrl::Bindable`, `ctrl::FromParam`, `ctrl::EmptyInput`, `ctrl::register_v2*`, `HostBuilder.add_*_controller_v2*`, unified dispatch, and `@ctrl::{Path,PathAs,Query,QueryAs,Header,Body}` have been removed. Use unversioned `register*` / `add_*_controller*`, `binding::BindFromRequest`, `binding::BindField`, `@binding::From*`, and `binding::JsonBody<T>` (see [../../docs/first-party-migrations.md](../../docs/first-party-migrations.md)).
- **Binding & validation details:** Optional repeated fields (`ArrayList<String>?`) distinguish omitted (`null`) from empty (`?tag=` -> `[""]`). For cross-field `validate_struct` on auto-registered JSON bodies, declare `pub fn MyBody.validate_struct(...)`; private methods from another module are not discovered by reflective binding. Construct field errors with `BindingError::from_fields(move issues, category)` (`.parse_or_missing` -> 400, `.validation` / `.combined` -> 422).
- **OpenAPI & media negotiation:** Register request/response records with `HostBuilder.openapi_register_record<T>()` and verify generated schemas, headers, and error responses against live HTTP tests. Custom codecs accept a bare media type or a single `charset=utf-8` parameter.
- **Security responsibilities:** `weft` supplies authentication, CORS, security-header, CSRF, origin-check, proxy, and TLS policy hooks, but your application must configure and verify them for its threat model—including explicit auth requirements on sensitive routes (e.g., `/metrics`, admin APIs), trusted proxy CIDRs, CORS origins, secret key storage/rotation, request/upload size limits, TLS certificates and policies (`KeyExchangePolicy`, `PeerSignaturePolicy`), and error-response redaction.
- Optional `@FromServices` fields return `null` only when unregistered; lookup/factory errors produce a binding error (HTTP 500).

## License

MIT — see [LICENSE](LICENSE).
