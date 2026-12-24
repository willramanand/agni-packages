# spool

Durable SQL-backed background job queues, retries with exponential backoff and jitter, UTC cron scheduling, stale-lease recovery, and dead-letter queue management for Agni.

## Features

- **Durable multi-dialect SQL store (`SqlSpoolStore`)** — Built on `warp` (`Migrator`, `with_tx`, typed queries) and `std::sql::pool::Pool` with dialect-aware schemas and atomic claiming across SQLite, PostgreSQL (`FOR UPDATE SKIP LOCKED`), MSSQL (`UPDLOCK, READPAST, ROWLOCK` + filtered unique index), and MySQL.
- **Atomic leases & stale recovery** — Claimed jobs receive a `locked_until_ms` lease tied to `worker_id`, automatic background lease heartbeats while running, and automatic recovery of expired leases (re-queued or dead-lettered if `max_attempts` was reached).
- **Retries & dead-letter queue** — Failed attempts transition to `pending` with configurable exponential backoff + jitter (`RetryPolicy`), moving to `spool_dead_letters` after `max_attempts` (or via `fail_permanently`), with one-call `replay_dead_letter`.
- **Idempotency & priority scheduling** — Per-queue `idempotency_key` deduplication enforced atomically by unique indexes, descending `priority` ordering, and delayed `run_at_ms` execution.
- **5-field UTC cron scheduler (`CronExpr`)** — Supports `min hour dom mon dow`, ranges (`1-5`), steps (`*/5`, `10-30/5`), lists (`1,15,30`), month/weekday aliases (`JAN`, `MON`), POSIX DOM/DOW union semantics, and macros (`@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly`).
- **Typed worker runtime (`Spool`)** — Register raw or `std::json::Decode` typed handlers, run synchronous `run_once`/`drain` or multi-threaded `start`/`run` pools with graceful `std::context` shutdown and `std::diag` spans/metrics.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add spool
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
spool = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
spool = { path = "../agni-packages/packages/spool" }
```

### Enqueue, Schedule, and Process Jobs

```agni
import spool;
import std::context::CancelSource;
import std::json;
import std::string::String;
import std::string::StringView;
import std::time::duration::Duration;

struct WelcomeEmail impl json::Decode, json::Encode {
    pub to: String;
    pub user_id: i64;
}

fn demo() fails spool::SpoolError {
    var sp = try spool::Spool.open_sqlite("app_jobs.db");

    // Typed JSON handler
    sp.typed<WelcomeEmail>().register(
        "send_welcome",
        fn(ctx: &spool::JobContext, msg: WelcomeEmail): Result<void, String> {
            if (ctx.is_cancelled()) {
                return err(String.from("shutting down"));
            }
            // Deliver email to msg.to ...
            return ok();
        }
    );

    // Raw payload handler for recurring cron job
    sp.register(
        "cleanup",
        fn(_ctx: &spool::JobContext, _payload: StringView): Result<void, String> {
            return ok();
        }
    );

    // Enqueue typed job
    let email = WelcomeEmail { to: String.from("ada@example.com"), user_id: 42 };
    discard try sp.enqueue_json("send_welcome", &email);

    // Enqueue with idempotency key, priority, and delay
    let opts = spool::EnqueueOptions.default()
        .with_priority(10)
        .with_delay(Duration.from_secs(5))
        .with_idempotency_key("welcome-user-42");
    discard try sp.enqueue_with("send_welcome", "{\"to\":\"ada@example.com\",\"user_id\":42}", move opts);

    // Register a recurring UTC cron schedule
    discard try sp.schedule("cleanup", "*/15 * * * *", "{}");

    // Run worker pool with graceful shutdown via std::context
    let src = CancelSource.new();
    let ctx = src.context();
    var handle = try sp.start(&ctx);

    // ... later on shutdown:
    src.cancel();
    handle.join();
    sp.close();
    return ok();
}
```

### Dead-Letter Replay

```agni
let dead = try sp.dead_letters(50);
if (!dead.is_empty()) {
    let replayed_job = try sp.replay(dead[0].id.view());
}
```
