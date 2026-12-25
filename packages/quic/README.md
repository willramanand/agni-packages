# quic

QUIC v1 (RFC 9000 / 9001 / 9221) transport engine and UDP endpoint for Agni, built on vendored `ngtcp2` and `aws-lc` (TLS 1.3).

## Install

```sh
agni add quic
```

Or pin in `agni.toml`:

```toml
[dependencies]
quic = "0.10.2"
```

## Quickstart

From [examples/endpoint_setup.agni](examples/endpoint_setup.agni):

```agni
module main;

import quic;
import std::io;
import std::net::addr as net;
import std::string::StringView;
import std::time::duration::Duration;

fn setup() fails quic::QuicError {
    let names: StringView[1] = ["127.0.0.1"];
    let identity = try quic::Identity::self_signed(&names[..], Duration::from_secs(86400));
    let cert_hash = identity.cert_hash();

    let alpn: StringView[1] = ["my-proto"];
    let server_cfg = try quic::ServerConfig::new(move identity, &alpn[..]);
    let client_cfg = try quic::ClientConfig::new(
        quic::Trust::pinned_one(cert_hash),
        &alpn[..]
    );

    let server = try quic::Endpoint::server(
        net::SocketAddr::v4(127, 0, 0, 1, 0),
        move server_cfg
    );
    let client = try quic::Endpoint::client(
        net::SocketAddr::v4(127, 0, 0, 1, 0),
        move client_cfg
    );
    let _addr = try server.local_addr();
    discard move client;
    return ok();
}

fn main(): i32 {
    return match setup() {
        ok() => 0,
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    };
}
```

## Features

- Sans-I/O `Engine` for deterministic packet processing, stream/datagram multiplexing, timers, and connection migration.
- UDP-backed `Endpoint` with `Poller` integration, async `Endpoint::next()` (`NextEvent`), and multi-core `split` sharding via `ShardRouter`.
- `Identity`, `Trust`, `ServerConfig`, and `ClientConfig` with ALPN negotiation and `with_key_exchange` / `with_peer_signature` policy setters (`std::net::tls_policy`).
- `TransportLimits` for connection, stream, flow-control, timeout, datagram, and Retry token settings (`retry_threshold`, `always_retry`).
- `ConnStats` snapshots of RTT, congestion window, bytes in flight, and packet/byte counters.

## Common Patterns

### Inspecting default limits, stream IDs, and transmit buffers

From [examples/transport_types.agni](examples/transport_types.agni):

```agni
let limits = quic::TransportLimits::default();
let sid = quic::StreamId::from_raw(4);
let tx = quic::Transmit::new();
let ok_vals = limits.max_connections == 1024 && sid.is_bidi() &&
    sid.is_client_initiated() && tx.payload.is_empty();
```

## API Summary

| Symbol | Purpose |
| --- | --- |
| `Endpoint` | UDP endpoint: `server`, `client`, `bind`, `local_addr`, `engine`, `pump*`, `register`, `next`, `split`, `demux*`, `handshake_info`, `conn_stats` |
| `Engine` | Sans-I/O state machine: `server`, `client`, `connect`, `handle_datagram`, `poll_transmit`, `poll_event`, `next_timeout`, `open_*_stream`, `read`, `write`, `reset_stream`, `stop_sending`, `*_datagram`, `migrate`, `close`, `split`, `router` |
| `ShardRouter` | Stateless CID-based datagram router (`single`, `count`, `route`, `first_flight_key`) |
| `Identity` / `Trust` | TLS 1.3 keypair/cert (`self_signed`, `from_der`, `from_pem`, `cert_hash`) and peer trust policy |
| `ServerConfig` / `ClientConfig` | TLS + ALPN config and `with_key_exchange` / `with_peer_signature` policy setters |
| `TransportLimits` / `Transmit` / `ConnStats` | Limits, outbound datagram batch, and connection stats |
| `ConnId` / `StreamId` / `Event` / `CloseReason` | Handles and lifecycle/stream/datagram events (`incoming.address_validated` reports Retry validation) |
| `QuicError` / `ErrorKind` | Structured errors (`kind`, `code`, `description`) |

## Notes for Consumers

- `Event::incoming.address_validated` is `true` only when the server verified a Retry token before accepting the Initial packet. Set `TransportLimits.always_retry = true` when you want Retry validation on every unproven Initial packet.
- Strict TLS policies (`.require_hybrid`, `.require_ml_dsa`) disable session tickets/0-RTT and reject non-conforming peers with `ErrorKind::policy_mismatch` before delivering `connected`/`incoming` or stream/datagram events.
- `Identity` scrubs its private key buffer on drop, but callers remain responsible for protecting key material in memory, on disk, and in transit.
- Consumers must configure trust roots/pinning, `TransportLimits`, Retry thresholds, OS socket buffers, rate limiting, and application-level authentication/authorization for their deployment and threat model. Self-signed certificates in examples are for local testing only.

## License

MIT — see [LICENSE](LICENSE).
