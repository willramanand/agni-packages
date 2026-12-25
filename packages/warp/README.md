# warp

Typed SQL toolkit, micro-ORM, dialect-aware query builders, transactions, migrations, and `std::diag` telemetry for Agni.

## Install

```sh
agni add warp
agni add sql-sqlite
```

Or add to `agni.toml`:

```toml
[dependencies]
warp = "0.10.2"
sql-sqlite = "0.10.2"
```

## Quickstart

Define a `@warp::Table` record, run CRUD via `Repo<T>`, and query/update with fluent builders ([examples/repo_crud.agni](examples/repo_crud.agni)):

```agni
module main;

import sql_sqlite;
import std::slice;
import std::sql::error::SqlError;
import std::sql::value::SqlParam;
import std::string::String;
import warp;

@warp::Table { name: "users" }
struct User {
    @warp::PrimaryKey
    @warp::AutoIncrement
    pub id: i64;

    @warp::Column { name: "email_addr" }
    pub email: String;

    pub active: bool;
}

fn main() fails SqlError {
    var conn = try sql_sqlite::open_memory();
    try warp::exec(
        &mut conn,
        "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email_addr TEXT NOT NULL, active INTEGER NOT NULL)",
        slice::empty<SqlParam>()
    );

    let users = warp::Repo<User>::new();
    let ada = User { id: 0, email: String::from("ada@example.com"), active: true };
    let id = try users.insert_auto(&mut conn, &ada);

    if let found = try users.find_by_id(&mut conn, id) {
        assert(found.email == "ada@example.com");
    } else {
        assert(false, "expected inserted user");
    }

    let active = try warp::Select<User>::new()
        .where_eq("active", true)
        .order_by("id", .asc)
        .all(&mut conn);
    assert(active.len() == 1);

    discard try warp::Update<User>::new()
        .set("active", false)
        .where_eq("id", id)
        .exec(&mut conn);
    assert(try users.count(&mut conn) == 1);
    return ok();
}
```

## Features

- **`Repo<T>` & record mapping** — Reflects `@Table`, `@PrimaryKey`, `@AutoIncrement`, and `@Column` metadata for `find`, `find_by_id`, `all`, `count`, `insert`, `insert_auto`, `delete_by_id`, `query`, `opt`, and `one`.
- **Fluent dialect builders** — `Select<T>`, `Insert<T>`, `Update<T>`, and `Delete<T>` generate parameterized SQL across SQLite, PostgreSQL, MySQL, and MSSQL; `to_sql` inspects without consuming the builder.
- **Null & ambiguity checks** — `where_eq` / `where_ne` record `invalid_argument` on SQL `NULL` (use `where_is_null` / `where_not_null`). Ambiguous field/column names fail with `invalid_argument`. Unfiltered `Update`/`Delete` require `.exec_all()`.
- **Transactions** — `with_tx`, `with_tx_iso`, and `with_tx_opts` commit on `ok` and attempt rollback on error. For domain errors, use `Connection::transaction_typed` (see [tests/typed_tx.agni](tests/typed_tx.agni)).
- **Migrations (`Migrator`)** — Tracks applied versions and SHA-256 checksums (CRLF/CR normalized to LF) in `_warp_migrations`, supports `with_strict_ledger`, `with_applied_by`, `with_advisory_lock`, `is_current`, `status`, and `rollback_last`.
- **Telemetry (`WarpTelemetry`)** — `wrap(&mut conn)` produces `Traced<E>` and `TracedTx` wrappers emitting `std::diag` spans and query/migration metrics.

## Common Patterns

### Migrations & Transactions

See [examples/tx_and_migrate.agni](examples/tx_and_migrate.agni):

```agni
var migrator = warp::Migrator::new();
try migrator.add(
    warp::Migration::new(1, "create_notes", "CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT NOT NULL);")
);
let applied = try migrator.migrate_up(&mut conn);

let count = try warp::with_tx(
    &mut conn,
    fn(tx: &mut Tx): Result<u64, SqlError> {
        let n = Note { id: 2, body: String::from("in tx") };
        discard try notes.insert(tx, &n);
        return notes.count(tx);
    }
);
```

### Filter Totals vs. Pages & Batch Projection

- `Select::count_matches` and `Select::has_matches` apply filters while ignoring `ORDER BY`, `LIMIT`, and `OFFSET`; `Repo::count` counts the whole table.
- `.opt()` / `query_opt` return `null` on zero rows; `.one()` / `query_one` return `not_found` on zero rows. Both reject multiple rows.
- For batch loading without N+1 queries, see [tests/batch_projection.agni](tests/batch_projection.agni).
- `@warp::Table { schema: "main", name: "items" }` quotes schema and table separately; `@warp::Table { name: "main.items" }` quotes a single identifier.

### Operational & Security Scope

- `warp` provides parameterized query builders, column/null checks, and migration checksum tracking; it does not guarantee freedom from application-level injection in raw SQL (`warp::exec`, `query_as`, migration SQL), nor enforce authorization, retry policy on uncertain commits, or database engine durability. Those remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
