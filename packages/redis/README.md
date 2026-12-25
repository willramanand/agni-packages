# redis

Pure-Agni Redis client implementing RESP2/RESP3 framing, pipelining, transactions, Pub/Sub, TLS (`rediss://`), and bounded connection pooling.

## Install

```sh
agni add redis
```

Or add to `agni.toml`:

```toml
[dependencies]
redis = "0.10.2"
```

## Quickstart

Encode Redis commands and decode RESP2/RESP3 replies with explicit frame limits ([examples/resp_codec.agni](examples/resp_codec.agni)):

```agni
module main;

import redis;
import std::collection::array_list::ArrayList;
import std::string::StringView;

fn main() fails redis::RedisError {
    var wire = ArrayList<u8>::new();
    let cmd: StringView[3] = ["SET", "session:42", "active"];
    redis::encode_str_command(&cmd[..], &mut wire);

    let limits = redis::RespLimits::default();
    let pong = try redis::decode_from_slice("+PONG\r\n".bytes(), limits);
    if let text = pong.as_str() {
        assert(text == "PONG");
    } else {
        assert(false, "expected PONG string");
    }

    let map = try redis::decode_from_slice(
        "%2\r\n$4\r\nrole\r\n$6\r\nmaster\r\n$5\r\nproto\r\n:3\r\n".bytes(),
        limits
    );
    if let proto = map.map_get("proto") {
        if let version = proto.as_i64() {
            assert(version == 3);
        } else {
            assert(false, "expected integer proto");
        }
    } else {
        assert(false, "missing proto key");
    }

    let decoded_cmd = try redis::decode_from_slice(wire.as_slice(), limits);
    if let items = decoded_cmd.as_array() {
        assert(items.len() == 3);
    } else {
        assert(false, "expected command array");
    }
    return ok();
}
```

## Features

- **RESP2 & RESP3 codec** — Streaming reader and encoder for `+`, `-`, `:`, `$`, `*`, `_`, `#`, `,`, `(`, `!`, `=`, `%`, `~`, `>`, and `|` frames with configurable `max_depth`, `max_bulk_bytes`, and `max_collection_len`.
- **URL & TLS configuration** — `RedisConfig::from_url` for `redis://` and `rediss://`, `HELLO 3` negotiation with RESP2 fallback, ACL `AUTH`, `SELECT`, `CLIENT SETNAME`, and TLS policy options.
- **Typed commands** — KV, Hash, List, Set, Sorted Set, Lua (`eval`, `evalsha`), `scan`, `publish`, and raw `cmd` / `cmd_bytes`.
- **Pipelining & transactions** — `Pipeline` batches commands into a single flush (`exec`, `exec_results`); `multi`, `exec_tx`, `discard_tx`, `watch`, and `unwatch`.
- **Pub/Sub** — Dedicated `PubSub` stream for RESP2 arrays and RESP3 push frames with `std::context::Context` cancellation.
- **Bounded pooling** — `RedisPool` with RAII `PooledRedis` guards, health checks, broken-connection eviction, wait cancellation, and `std::diag` telemetry.

## Common Patterns

### URL Configuration

See [examples/config_url.agni](examples/config_url.agni) for full runnable config validation:

```agni
let cfg = (try redis::RedisConfig::from_url("rediss://app:secret@127.0.0.1:6379/2"))
    .with_client_name("orders-service")
    .with_prefer_resp3(true);
try cfg.validate();
```

### Live Client, Pipeline, and Pool

```agni
var client = try redis::RedisClient::connect_url("redis://127.0.0.1:6379/0");
try client.set_ex("session:42", "active", 300);

var pipe = client.pipeline();
pipe.set("counter:a", "10");
pipe.incr("counter:a");
pipe.get("counter:a");
let replies = try pipe.exec();

let pool = try redis::RedisPool::connect_url(
    "redis://127.0.0.1:6379/0",
    redis::PoolConfig::default()
);
var conn = try pool.acquire();
try conn.set("greeting", "hello");
```

### Credentials & TLS Options

- `RedisConfig.password` stores an optional `std::memory::secret::SecretString` (redacted on formatting, cleared on drop); constructors still accept borrowed text. Callers own input URLs, raw commands, pipeline arguments, and transport buffers.
- Handshake errors keep recognized status codes and replace server-echoed text with a generic message.
- When `tls::ClientConfig` specifies `.require_hybrid` or `.require_ml_dsa`, plaintext `redis://` URLs return `RedisErrorKind::invalid_argument` during validation before opening a socket.
- Authentication, authorization, command/key validation, TLS configuration, and secret handling remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
