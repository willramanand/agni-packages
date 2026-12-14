# http3

RFC 9114 HTTP/3 (`h3`) multiplexed server and client for Clynx, built on `quic` (`ngtcp2` + `aws-lc`) and RFC 9204 static-table QPACK (`std::http::qpack`).

Use `http3` to serve HTTP/3 traffic from any `Fn(Request): Response` handler or `std::http::server::Service` (including `weft` / `std::http::Server`), or to issue multiplexed HTTP/3 requests with `H3Client` and graceful `GOAWAY` draining.

## Installation

Add `http3` (and `quic` when configuring TLS `Identity` / `Trust`) to your `clynx.toml`:

```toml
[dependencies]
http3 = "0.1.0"
quic = "0.1.0"
```

Or reference a local checkout:

```toml
[dependencies]
http3 = { path = "../clynx-packages/packages/http3" }
quic = { path = "../clynx-packages/packages/quic" }
```

## Quick Start

### Serve HTTP/3 with a Handler Function

```clynx
module main;

import http3;
import quic;
import std::context::Context;
import std::http::message::Request;
import std::http::message::Response;
import std::http::types::ServerLimits;
import std::http::types::Status;
import std::net::addr as net;
import std::string::StringView;
import std::time::duration::Duration;

fn handle(_req: Request): Response {
    return Response.text(Status.ok, "hello over HTTP/3");
}

fn run_server(ctx: &Context) fails quic::QuicError {
    let names: StringView[1] = ["localhost"];
    let identity = try quic::Identity.self_signed(&names[..], Duration.from_secs(86400));

    // Advertise HTTP/3 on an accompanying HTTP/1.1 or HTTP/2 listener:
    let alt_svc = http3::alt_svc_value(443, Duration.from_secs(3600));
    discard alt_svc;

    let addr = net::SocketAddr.v4(127, 0, 0, 1, 4433);
    try http3::serve_handler(handle, ServerLimits.default(), addr, move identity, ctx);
    return ok();
}
```

### Multiplexed HTTP/3 Client

```clynx
import http3;
import quic;
import std::context::Context;
import std::http::message::Request;
import std::net::addr as net;
import std::time::duration::Duration;

fn fetch_h3(ctx: &Context, remote: net::SocketAddr, trust: quic::Trust) fails quic::QuicError {
    var client = try http3::H3Client.connect(ctx, remote, "localhost", move trust);
    let req = Request.get("/");
    let resp = try client.send(ctx, &req, Duration.from_secs(5));
    discard resp;
    client.close();
    return ok();
}
```

## API Quick Reference

### Server Entrypoints

| Symbol | Purpose |
|---|---|
| `serve<S>(app, addr, identity, ctx)` | Binds UDP `addr` with ALPN `"h3"` and serves `&AtomicShared<S: Service>` (10s drain) |
| `serve_with_drain<S>(app, addr, identity, ctx, drain_timeout)` | Same as `serve` with custom `GOAWAY` drain timeout; returns `bool` (clean drain) |
| `serve_endpoint<S>` / `serve_endpoint_with_drain<S>` | Serves an `&AtomicShared<S: Service>` on an already-bound `quic::Endpoint` |
| `serve_handler<F>` / `serve_handler_with_drain<F>` | Binds UDP `addr` and serves a closure `Fn(Request): Response` under `ServerLimits` |
| `serve_handler_endpoint<F>` / `serve_handler_endpoint_with_drain<F>` | Serves a closure on an already-bound `quic::Endpoint` |

### Client, Config & Constants

| Symbol | Purpose |
|---|---|
| `H3Client` | Multiplexed HTTP/3 client: `connect(ctx, remote, server_name, trust)`, `send(ctx, &req, timeout)`, `start_request(&req)`, `track_stream(sid)`, `await_response(ctx, sid, timeout)`, `await_goaway(ctx, timeout)`, `conn_id()`, `endpoint()`, `close()` |
| `server_config(identity)` / `client_config(trust)` | Builds `quic::ServerConfig` / `quic::ClientConfig` preconfigured with ALPN `"h3"` |
| `alt_svc_value(port, max_age)` | Re-exported helper formatting an `Alt-Svc: h3=":<port>"; ma=<secs>` header value |
| `H3_ALPN` | `"h3"` ALPN string constant |
| `H3_*` & `QPACK_DECOMPRESSION_FAILED` | RFC 9114 §8.1 (`H3_NO_ERROR = 0x0100` .. `H3_VERSION_FALLBACK = 0x0110`) and RFC 9204 §8 (`0x0200`) error code constants |
| Errors | All fallible operations return `quic::QuicError` |

## License

MIT — see [LICENSE](LICENSE).
