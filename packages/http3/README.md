# http3

RFC 9114 HTTP/3 (`h3`) multiplexed server and client for Agni, built on `quic` and static-table QPACK (`std::http::qpack`).

## Install

```sh
agni add http3
agni add quic
```

Or pin in `agni.toml` (include `quic` when configuring TLS `Identity` or `Trust` directly):

```toml
[dependencies]
http3 = "0.10.1"
quic = "0.10.1"
```

## Quickstart

From [examples/h3_server.agni](examples/h3_server.agni):

```agni
module main;

import http3;
import quic;
import std::context::Context;
import std::http::message::Request;
import std::http::message::Response;
import std::http::types::ServerLimits;
import std::net::addr as net;
import std::string::StringView;
import std::time::duration::Duration;

fn handle(_req: Request): Response {
    return Response::text(200, "hello over HTTP/3");
}

fn run_server(ctx: &Context) fails quic::QuicError {
    let names: StringView[1] = ["localhost"];
    let identity = try quic::Identity::self_signed(&names[..], Duration::from_secs(86400));

    let addr = net::SocketAddr::v4(127, 0, 0, 1, 4433);
    try http3::serve_handler(handle, ServerLimits::default(), addr, move identity, ctx);
    return ok();
}

fn main(): i32 {
    let alt_svc = http3::alt_svc_value(4433, Duration::from_secs(3600));
    if (!alt_svc.view().contains("h3=\":4433\"")) {
        return 1;
    }
    let _server = run_server;
    return 0;
}
```

## Features

- Server entrypoints for closures (`serve_handler*`) and `std::http::server::Service` (`serve*`), with configurable `GOAWAY` drain timeouts.
- Multiplexed `H3Client` with `send`, `start_request`, `track_stream`, `await_response`, and `await_goaway`.
- Per-response body cap (`set_max_response_bytes`, default 16 MiB) checked against each `DATA` frame length before buffering.
- Explicit client error constants (`H3_CLIENT_CANCELLED`, `H3_CLIENT_DEADLINE_EXCEEDED`) and RFC 9114 / 9204 error code constants.
- `connect_with_config` and `handshake_info()` pass through `quic::ClientConfig` key-exchange and peer-signature policies (`std::net::tls_policy`).

## Common Patterns

### Client request with body limit and cancellation check

From [examples/h3_client.agni](examples/h3_client.agni):

```agni
var client = try http3::H3Client::connect(ctx, remote, "localhost", move trust);
client.set_max_response_bytes(4 * 1024 * 1024);

let req = match Request::new(Method::get, "/") {
    ok(r) => move r,
    err(_e) => {
        // Static target "/" cannot fail request construction; close client cleanly.
        client.close();
        return err(quic::QuicError::new(.invalid_input));
    },
};
let res = client.send(ctx, &req, Duration::from_secs(5));
client.close();
match move res {
    ok(resp) => {
        return ok(resp.status.code);
    },
    err(e) => {
        if (e.kind == .io && e.code == http3::H3_CLIENT_DEADLINE_EXCEEDED) {
            return err(move e);
        }
        return err(move e);
    },
}
```

## API Summary

| Symbol | Purpose |
| --- | --- |
| `serve` / `serve_with_drain` / `serve_endpoint*` | Serve `&AtomicShared<S: Service>` over HTTP/3 |
| `serve_handler` / `serve_handler_with_drain` / `serve_handler_endpoint*` | Serve `Fn(Request): Response` under `ServerLimits` |
| `H3Client` | `connect`, `connect_with_config`, `send`, `start_request`, `track_stream`, `await_response`, `await_goaway`, `set_max_response_bytes`, `handshake_info`, `conn_id`, `endpoint`, `close` |
| `server_config` / `client_config` | Build `quic::ServerConfig` / `quic::ClientConfig` with ALPN `"h3"` |
| `alt_svc_value(port, max_age)` | Format an `Alt-Svc: h3=":<port>"; ma=<secs>` header value |
| `H3_ALPN`, `H3_*`, `QPACK_DECOMPRESSION_FAILED` | Protocol identifiers and RFC 9114 / 9204 error codes |
| `H3_CLIENT_CANCELLED`, `H3_CLIENT_DEADLINE_EXCEEDED` | Local `.io` error codes for context cancellation and deadlines |

## Notes for Consumers

- `H3Client` delivers only the final response; informational headers (`1xx`, excluding `101`) are skipped and trailers are validated separately without replacing final headers.
- A clean `FIN` inside a partial frame closes the connection with `H3_FRAME_ERROR`; exceeding the per-response byte cap fails that stream with `.too_large` / `H3_EXCESSIVE_LOAD`; control frames larger than 16 KiB close the connection with `.protocol` / `H3_EXCESSIVE_LOAD`.
- `set_max_response_bytes` caps payload bytes per response only; budget extra memory for QUIC queues, headers, array capacity, and concurrent streams.
- Applications must supply trusted certificates/pinning, choose `ServerLimits`, timeouts, and TLS policies, and validate request/response content for their threat model. Self-signed identities in examples are for local testing only.

## License

MIT — see [LICENSE](LICENSE).
