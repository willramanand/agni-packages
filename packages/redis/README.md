# redis

Pure-Agni Redis client supporting RESP2 & RESP3, pipelining, `MULTI`/`EXEC`/`WATCH` transactions, Pub/Sub, TLS (`rediss://`), `std::context` cancellation, `std::diag` observability, and thread-safe connection pooling.

## Features

- **RESP2 & RESP3 codec** — Binary-safe streaming buffered decoder and encoder supporting all RESP2 and RESP3 types (`+`, `-`, `:`, `$`, `*`, `_`, `#`, `,`, `(`, `!`, `=`, `%`, `~`, `>`, `|` attributes) with configurable `max_depth`, `max_bulk_bytes`, and `max_collection_len` safety limits.
- **URL & TLS configuration** — `RedisConfig::from_url("redis://user:pass@host:6379/2")` and `rediss://` over `std::net::tls`, `HELLO 3` negotiation with automatic RESP2 fallback, ACL `AUTH`, `SELECT`, and `CLIENT SETNAME`.
- **Typed commands** — KV (`get`, `set`, `set_ex`, `set_nx_px`, `mget`, `mset`, `del`, `exists`, `expire`, `ttl`, `pttl`, `incr`, `incr_by`, `decr`), Hash (`hget`, `hset`, `hdel`, `hgetall`, `hexists`), List (`lpush`, `rpush`, `lpop`, `rpop`, `lrange`, `llen`), Set (`sadd`, `srem`, `smembers`, `sismember`, `scard`), Sorted Set (`zadd`, `zrem`, `zrange`, `zscore`, `zcard`), Lua (`eval`, `evalsha`), `scan`, `publish`, and raw `cmd`.
- **Pipelining & Transactions** — `Pipeline` batches commands into a single flush and reads ordered replies (`exec` / `exec_results`), plus `multi`, `exec_tx`, `discard_tx`, `watch`, `unwatch`.
- **Pub/Sub** — Dedicated `PubSub` stream (`subscribe`, `unsubscribe`, `psubscribe`, `punsubscribe`, `next_event`, `next_message`) supporting both RESP2 arrays and RESP3 `>` push frames with `std::context` cancellation.
- **Connection Pool** — Bounded `RedisPool` with RAII `PooledRedis` guards, health checks, broken-connection eviction, `std::context` wait cancellation, and `std::diag` metrics/spans.

## Credential ownership

`RedisConfig.password` holds an optional `std::memory::secret::SecretString`. Constructors still accept borrowed text. When upgrading direct field access, use `.matches(expected)` for comparison or `.expose()` for a short-lived text borrow. Usernames remain ordinary strings. Cloning a configuration creates an independent password owner.

The client preallocates the full handshake command before writing a password. It wipes the command on success, failure and RESP2 fallback. Configured handshake errors preserve recognized status codes, with a generic message so a server echo does not reach the error detail or command span. The password is redacted when formatted and wiped on drop.

Callers own input URLs and any copies they make. URL parsing can use ordinary temporary strings. Raw commands, pipeline arguments and transport buffers are outside the configuration owner's control.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add redis
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
redis = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
redis = { path = "../agni-packages/packages/redis" }
```

### Basic KV, Pipeline, and Lua

```agni
import redis;
import std::string::StringView;

fn demo() fails redis::RedisError {
    var client = try redis::RedisClient::connect_url("redis://127.0.0.1:6379/0");
    try client.set_ex("session:42", "active", 300);

    if let val = try client.get("session:42") {
        assert(val == "active", "session active");
    }

    // Batched pipeline in one TCP flush
    var pipe = client.pipeline();
    pipe.set("counter:a", "10");
    pipe.incr("counter:a");
    pipe.get("counter:a");
    let replies = try pipe.exec();
    assert(replies.len() == 3, "3 pipeline replies");

    // Lua script
    let keys: StringView[1] = ["counter:a"];
    let args: StringView[1] = ["5"];
    discard try client.eval("return redis.call('INCRBY', KEYS[1], ARGV[1])", &keys[..], &args[..]);
    return ok();
}
```

### Connection Pool & Pub/Sub

```agni
import redis;
import std::context::Context;
import std::string::StringView;
import std::time::duration::Duration;

fn pool_and_pubsub() fails redis::RedisError {
    let pool = try redis::RedisPool::connect_url(
        "redis://127.0.0.1:6379/0",
        redis::PoolConfig::default()
    );
    {
        var conn = try pool.acquire();
        try conn.set("greeting", "hello");
    }

    var sub = try redis::PubSub::connect_url("redis://127.0.0.1:6379/0");
    let channels: StringView[1] = ["events"];
    try sub.subscribe(&channels[..]);

    let ctx = Context::timeout(Duration::from_secs(2));
    let msg = try sub.next_message_with_context(&ctx);
    let _text = msg.payload_str();
    pool.close();
    return ok();
}
```

### Post-Quantum TLS Policy

Configure `tls::ClientConfig.with_key_exchange(...)` / `.with_peer_signature(...)` on `RedisConfig.tls` (propagated through sync/async connections, `PubSub`, and `Pool`). Under strict policies (`.require_hybrid`, `.require_ml_dsa`), plaintext `redis://` URLs (`use_tls = false`) fail validation (`RedisErrorKind::invalid_argument`) before opening a socket.
