# quic

QUIC v1 (RFC 9000 / 9001 / 9221) transport engine and UDP endpoint for Agni, powered by vendored `ngtcp2` and `aws-lc` (TLS 1.3).

Provides both:
- **Sans-I/O `Engine`**: deterministic packet processing, stream/datagram multiplexing, timers, and connection migration with zero socket assumptions.
- **UDP `Endpoint`**: ready-to-use client/server socket loop with `Poller` integration, async `Endpoint::next()` (`task::Operation`), and multi-core `split` sharding via `ShardRouter`.

Use `quic` to build custom QUIC protocols, multiplexed RPC/game transports, or as the transport foundation for `http3`.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add quic
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
quic = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
quic = { path = "../agni-packages/packages/quic" }
```

## Quick Start

### Server & Client Config with Self-Signed TLS 1.3 + Certificate Pinning

```agni
module main;

import quic;
import std::net::addr as net;
import std::string::StringView;
import std::time::duration::Duration;

fn setup_endpoints() fails quic::QuicError {
    let names: StringView[1] = ["127.0.0.1"];
    let identity = try quic::Identity::self_signed(&names[..], Duration::from_secs(86400));
    let cert_hash = identity.cert_hash();

    let alpn: StringView[1] = ["my-proto"];
    let server_cfg = try quic::ServerConfig::new(move identity, &alpn[..]);
    let client_cfg = try quic::ClientConfig::new(quic::Trust::pinned_one(cert_hash), &alpn[..]);

    var server = try quic::Endpoint::server(net::SocketAddr::v4(127, 0, 0, 1, 0), move server_cfg);
    var client = try quic::Endpoint::client(net::SocketAddr::v4(127, 0, 0, 1, 0), move client_cfg);

    let server_addr = try server.local_addr();
    discard server_addr;
    discard client;
    return ok();
}
```

### Transport Limits, Stream IDs, and Transmit Buffers

```agni
import quic;

fn inspect_types(): bool {
    let limits = quic::TransportLimits::default();
    let sid = quic::StreamId::from_raw(4);
    let tx = quic::Transmit::new();
    return limits.max_connections == 1024
        && sid.is_bidi()
        && sid.is_client_initiated()
        && tx.payload.is_empty();
}
```

## API Quick Reference

### Transport & Socket Layer

| Symbol | Purpose |
|---|---|
| `Endpoint` | UDP-backed QUIC endpoint: `server`, `client`, `bind`, `local_addr`, `engine`, `conn_stats`, `stream_acked_bytes`, `pump`, `pump_once`, `pump_with`, `pump_with_limit`, `register`, `next` (async `NextEvent`), `split`, `demux`, `demux_ctx` |
| `Engine` | Sans-I/O QUIC state machine: `server`, `client`, `connect`, `handle_datagram`, `poll_transmit`, `poll_event`, `next_timeout`, `conn_stats`, `open_bidi_stream`, `open_uni_stream`, `read`, `write`, `stream_queued_bytes`, `stream_acked_bytes`, `stream_finished`, `reset_stream`, `stop_sending`, `send_datagram`, `recv_datagram`, `migrate`, `close`, `split`, `router` |
| `ShardRouter` | Stateless CID-based datagram router (`single`, `count`, `route`, `first_flight_key`) |
| `NextEvent` / `NextOutcome` | Async `task::Operation` returned by `Endpoint::next()` |
| `Transmit` | Outbound UDP datagram / GSO-coalesced batch (`to`, `ecn`, `segment_size`, `payload`) |
| `TransportLimits` | Connection, stream, flow-control, idle/handshake timeout, datagram, and Retry limits (`retry_threshold`, `always_retry`; defaults via `TransportLimits::default()`) |

### TLS 1.3 & Identifiers

| Symbol | Purpose |
|---|---|
| `Identity` | P-256 TLS 1.3 keypair + X.509 cert (`self_signed`, `from_der`, `from_pem`, `cert_hash`, `cert_der`, `cert_pem`, `key_der`, `key_pem`); scrubs private key on drop |
| `Trust` | Certificate verification policy (e.g. `Trust::pinned_one(sha256)`) |
| `ServerConfig` / `ClientConfig` | TLS + ALPN configuration (`ServerConfig::new`, `ClientConfig::new`) |
| `ConnId` / `StreamId` | Generation-tagged connection handle and RFC 9000 stream ID (`from_raw`, `is_bidi`, `is_uni`, `is_client_initiated`, `is_server_initiated`) |
| `ConnStats` | Zero-allocation snapshot of RTT, congestion window, bytes in flight, and packet/byte counters (`smoothed_rtt`, `latest_rtt`, `min_rtt`, `rtt_variance`, `congestion_window`, `bytes_in_flight`, `packets_lost`, `packets_sent`, `bytes_sent`, `packets_received`, `bytes_received`, `bytes_lost`) |
| `Event` / `CloseReason` | Connection lifecycle & stream/datagram events (`connected`, `incoming { conn, remote, address_validated }`, `stream_opened`, `readable`, `writable`, `stream_acked`, `stream_reset`, `stop_sending`, `datagram`, `datagram_sent`, `datagram_acked`, `datagram_lost`, `closed`) |
| `QuicError` / `ErrorKind` | Error struct (`kind`, `code`, `new`, `with_code`, `from_io`, `description`) |

### Post-Quantum Hybrid Key Exchange & ML-DSA Peer Authentication

`ClientConfig` and `ServerConfig` expose `with_key_exchange(std::net::tls_policy::KeyExchangePolicy)` and `with_peer_signature(std::net::tls_policy::PeerSignaturePolicy)`. Strict modes (`.require_hybrid`, `.require_ml_dsa`) disable session tickets/0-RTT, enforce the shared `std::net::tls_policy::evaluate_handshake_policy` gate before delivering `Event::connected`/`Event::incoming` or any stream/datagram events, and close rejected peers with `ErrorKind::policy_mismatch`. Inspect negotiated handshake metadata via `Engine.handshake_info(conn)` / `Endpoint.handshake_info(conn)`.

### Retry & Half-Open Connection Accounting

- `Event::incoming.address_validated` is `true` only when the server verified a Retry token before accepting the Initial packet, and `false` when accepted directly below `retry_threshold`.
- `TransportLimits.always_retry = true` requires a valid Retry token on every unproven Initial packet (even when `retry_threshold == 0` and across every `Engine::split` shard).
- Pre-handshake server slots that enter closing/draining state stay counted in half-open accounting until retired, and are freed as soon as no `CONNECTION_CLOSE` packet remains queued so failed handshakes cannot bypass `retry_threshold` or hold `max_connections` slots for 3×PTO (RFC 9000 §10.2).

## License

MIT — see [LICENSE](LICENSE).
