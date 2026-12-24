# http3

RFC 9114 HTTP/3 (`h3`) multiplexed server and client for Agni, built on `quic` (`ngtcp2` + `aws-lc`) and RFC 9204 static-table QPACK (`std::http::qpack`).

Use `http3` to serve HTTP/3 traffic from any `Fn(Request): Response` handler or `std::http::server::Service` (including `weft` / `std::http::Server`), or to issue multiplexed HTTP/3 requests with `H3Client` and graceful `GOAWAY` draining.

## Installation

From your project directory, install from the Agni registry. Include `quic` when configuring TLS `Identity` or `Trust` directly.

```sh
agni add http3
agni add quic
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
http3 = "0.10.0"
quic = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
http3 = { path = "../agni-packages/packages/http3" }
quic = { path = "../agni-packages/packages/quic" }
```

## Quick Start

### Serve HTTP/3 with a Handler Function

```agni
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
    return Response::text(Status::ok, "hello over HTTP/3");
}

fn run_server(ctx: &Context) fails quic::QuicError {
    let names: StringView[1] = ["localhost"];
    let identity = try quic::Identity::self_signed(&names[..], Duration::from_secs(86400));

    // Advertise HTTP/3 on an accompanying HTTP/1.1 or HTTP/2 listener:
    let alt_svc = http3::alt_svc_value(443, Duration::from_secs(3600));
    discard alt_svc;

    let addr = net::SocketAddr::v4(127, 0, 0, 1, 4433);
    try http3::serve_handler(handle, ServerLimits::default(), addr, move identity, ctx);
    return ok();
}
```

### Multiplexed HTTP/3 Client

```agni
import http3;
import quic;
import std::context::Context;
import std::http::message::Request;
import std::net::addr as net;
import std::time::duration::Duration;

fn fetch_h3(ctx: &Context, remote: net::SocketAddr, trust: quic::Trust) fails quic::QuicError {
    var client = try http3::H3Client::connect(ctx, remote, "localhost", move trust);
    let req = Request::get("/");
    let resp = try client.send(ctx, &req, Duration::from_secs(5));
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
| `H3Client::set_max_response_bytes(limit)` | Sets the cumulative DATA limit for each subsequently started or tracked response. The default is 16 MiB. |
| `server_config(identity)` / `client_config(trust)` | Builds `quic::ServerConfig` / `quic::ClientConfig` preconfigured with ALPN `"h3"` |
| `alt_svc_value(port, max_age)` | Re-exported helper formatting an `Alt-Svc: h3=":<port>"; ma=<secs>` header value |
| `H3_ALPN` | `"h3"` ALPN string constant |
| `H3_*` & `QPACK_DECOMPRESSION_FAILED` | RFC 9114 §8.1 (`H3_NO_ERROR = 0x0100` .. `H3_VERSION_FALLBACK = 0x0110`) and RFC 9204 §8 (`0x0200`) error code constants |
| Errors | All fallible operations return `quic::QuicError` |

### Response completion and errors

`H3Client::await_response` and `send` deliver only the final response. Each response header section starts with one valid `:status` from 100 through 599. HTTP/3 excludes 101. Other informational responses may precede the final response. Trailer fields are validated separately and do not replace or extend the final response headers. See [RFC 9114 §4.1](https://www.rfc-editor.org/rfc/rfc9114.html#section-4.1), [§4.3.2](https://www.rfc-editor.org/rfc/rfc9114.html#section-4.3.2), [§4.5](https://www.rfc-editor.org/rfc/rfc9114.html#section-4.5) and [RFC 9110 §15](https://www.rfc-editor.org/rfc/rfc9110.html#section-15).

| Condition | Result |
|---|---|
| Clean FIN in a partial frame, including an unknown frame | The connection closes with `H3_FRAME_ERROR` under [RFC 9114 §7.1](https://www.rfc-editor.org/rfc/rfc9114.html#section-7.1). Pending waiters receive `.protocol` and that code. |
| Missing, misplaced, duplicate or invalid status, or informational responses without a final response | Only that stream fails with `.protocol` and `H3_MESSAGE_ERROR`. |
| Peer resets a response stream | That stream returns `.closed` with the peer's application code. |
| Caller cancellation or deadline | The client returns `.io` with `H3_CLIENT_CANCELLED` or `H3_CLIENT_DEADLINE_EXCEEDED`. |

For callers upgrading from a version that returned `.io` with code zero for both context outcomes, match the named constants to distinguish the two. These local codes are outside the range of OS error codes and never appear on the wire. A cancelled or timed-out response wait abandons the stream and releases its buffered response. Start a new request if a retry is appropriate.

### Post-Quantum TLS Policy

`H3Client::connect_with_config(addr, host, ClientConfig)` and `H3Client.handshake_info()` preserve and expose `quic::ClientConfig` key-exchange and peer-signature policies (`std::net::tls_policy`) on HTTP/3 connections without dropping queued initial stream/datagram events.

### Response limits

Each stream captures its byte limit when the client starts or first tracks it. If your application needs larger responses, call `client.set_max_response_bytes(32 * 1024 * 1024)` before starting those requests for a 32 MiB limit. A limit of zero permits only empty bodies. The default matches `std::http::client::ClientConfig` without requiring the HTTP/1.1 and HTTP/2 transports. Callers using `track_stream` for an externally opened stream must finish its send side themselves.

The client checks each DATA declaration against the remaining budget before appending any payload from that frame. A response exceeding the limit returns `.too_large` with `H3_EXCESSIVE_LOAD` and releases its buffers. Other requests on the same connection can continue. A clean FIN already queued inside an incomplete frame takes precedence and produces `H3_FRAME_ERROR`. An open stream declaring too much data fails immediately.

The limit counts payload bytes per response. Allow extra memory for QUIC queues, array capacity, headers and other active streams. Completed bodies stay in the client until their callers collect them. The client reads responses in chunks of up to 8 KiB, skips unknown payloads incrementally and keeps the existing static QPACK limits of 256 fields and 64 KiB per decoded field section. A control frame larger than 16 KiB closes the connection with `.protocol` and `H3_EXCESSIVE_LOAD`.

## License

MIT — see [LICENSE](LICENSE).
