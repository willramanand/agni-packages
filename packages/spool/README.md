# spool

SQL-backed background job queues, retry scheduling, UTC cron expressions, lease recovery, and dead-letter management for Agni.

## Install

```sh
agni add spool
```

Or add to `agni.toml`:

```toml
[dependencies]
spool = "0.10.1"
```

## Quickstart

Open an in-memory queue, register a typed JSON handler, enqueue a job, and drain it ([examples/enqueue_and_drain.agni](examples/enqueue_and_drain.agni)):

```agni
module main;

import spool;
import std::json;
import std::string::String;
import std::time::duration::Duration;

struct WelcomeEmail: json::Decode, json::Encode {
    pub to: String;
    pub user_id: i64;
}

fn main() fails spool::SpoolError {
    var sp = try spool::Spool::open_memory();

    sp.typed<WelcomeEmail>().register(
        "send_welcome",
        fn(ctx: &spool::JobContext, msg: WelcomeEmail): Result<void, String> {
            if (ctx.is_cancelled()) {
                return err(String::from("cancelled"));
            }
            discard move msg;
            return ok();
        }
    );

    let email = WelcomeEmail { to: String::from("ada@example.com"), user_id: 42 };
    let opts = spool::EnqueueOptions::default()
        .with_priority(10)
        .with_delay(Duration::from_millis(0))
        .with_idempotency_key("welcome-42");
    discard try sp.enqueue_json_with("send_welcome", &email, move opts);

    let processed = try sp.drain(10);
    assert(processed == 1);

    let stats = try sp.stats();
    assert(stats.completed == 1);
    sp.close();
    return ok();
}
```

## Features

- **Multi-dialect SQL store (`SqlSpoolStore`)** — Built on `warp` and `std::sql::pool::Pool` with dialect-specific schema and claim SQL for SQLite, PostgreSQL (`FOR UPDATE SKIP LOCKED`), MSSQL (`UPDLOCK, READPAST, ROWLOCK`), and MySQL.
- **Leases & stale recovery** — Assigns `locked_until_ms` leases tied to `worker_id`, runs background heartbeats, and re-queues or dead-letters expired leases.
- **Retries & dead-letter queue** — Exponential backoff with jitter (`RetryPolicy`), dead-letter storage after `max_attempts` or `fail_permanently`, and `replay` / `replay_dead_letter`.
- **Priority, delays & deduplication** — Descending `priority`, delayed `run_at_ms`, and unique-index checks for `idempotency_key` within a queue.
- **5-field UTC cron (`CronExpr`)** — Ranges, steps, lists, month/weekday aliases, POSIX DOM/DOW union semantics, and `@hourly`/`@daily`/`@weekly`/`@monthly`/`@yearly` macros.
- **Worker runtime (`Spool`)** — Raw or `std::json::Decode` handlers with synchronous `run_once`/`drain`, threaded `start`/`run`, `std::context` shutdown, and `std::diag` spans/metrics.

## Common Patterns

### UTC Cron Parsing

See [examples/cron_schedule.agni](examples/cron_schedule.agni):

```agni
let every_15 = try spool::CronExpr::parse("*/15 * * * *");
if let next = every_15.next_after(now) {
    // next UTC fire timestamp
}
```

### Dead-Letter Replay

```agni
let dead = try sp.dead_letters(50);
if (!dead.is_empty()) {
    let replayed = try sp.replay(dead[0].id.view());
    discard move replayed;
}
```

### Operational Scope

- Durability, transaction isolation, lock behavior, and crash recovery depend on the configured SQL database engine and settings (e.g., SQLite journal/sync mode, replication, backups).
- Job handlers run caller code with whatever payload data was enqueued; authorization, payload validation, handler idempotency, and retry/DLQ policies remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
