# warp

Typed SQL toolkit, micro-ORM, dialect-aware query builder, transactions, migrations, and telemetry for Agni.

## Capabilities

- **Typed row mapping & `Repo<T>`** — Reflects `@Table`, `@PrimaryKey`, `@AutoIncrement`, and `@Column` metadata on `meta::Record` structs for zero-boilerplate CRUD (`find`, `find_by_id`, `all`, `count`, `insert`, `insert_auto`, `delete_by_id`, `query`, `opt`, `one`).
- **Fluent dialect-aware builders** — `Select<T>`, `Insert<T>`, `Update<T>`, and `Delete<T>` generate parameterized SQL across SQLite, PostgreSQL, MySQL, and MSSQL with deferred validation and mutation guards (unfiltered `UPDATE`/`DELETE` require `.exec_all()`).
- **RAII transactions** — `with_tx`, `with_tx_iso`, and `with_tx_opts` commit on `ok` and automatically roll back on error.
- **Checksum-verified migrations** — `Migrator` tracks applied versions (with `applied_at` UTC timestamps and optional `applied_by`) in `_warp_migrations` (configurable), normalizes CRLF/CR to LF before SHA-256 hashing, splits multi-statement SQL safely (including dialect-aware MSSQL `GO` batches), supports strict-ledger mode (`with_strict_ledger`), readiness checks (`is_current`), optional dialect advisory locks (`with_advisory_lock`), and `rollback_last`.
- **Built-in `std::diag` telemetry** — `WarpTelemetry.wrap(&mut conn)` produces `Traced<E>` and `TracedTx` wrappers that emit client spans (`db.system`, `db.operation`, `db.rows`) and metrics (`warp.db.queries`, `warp.db.errors`, `warp.db.tx`, `warp.db.migrations_applied`, `warp.db.query_duration`).

## Quickstart

Add `warp` and a SQL driver (such as `sql_sqlite`) to `agni.toml`:

```toml
[dependencies]
warp = { path = "../warp" }
sql_sqlite = { path = "../sql-sqlite" }
```

## Examples

### Model & `Repo<T>`

```agni
import sql_sqlite;
import std::sql::error::SqlError;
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

fn demo() fails SqlError {
    var conn = try sql_sqlite::open_memory();
    let empty: warp::SqlParam[0] = [];
    try warp::exec(
        &mut conn,
        "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, email_addr TEXT NOT NULL, active INTEGER NOT NULL)",
        &empty[..]
    );

    let users = warp::Repo<User>.new();
    let new_user = User { id: 0, email: String.from("ada@example.com"), active: true };
    let id = try users.insert_auto(&mut conn, &new_user);

    if let found = try users.find_by_id(&mut conn, id) {
        assert(found.email == "ada@example.com", "email matches");
    }
    let total = try users.count(&mut conn);
    assert(total == 1, "one user");
    return ok();
}
```

### Fluent `Select`, `Insert`, `Update`, `Delete`

Field names resolve against either the struct field name or its `@Column` override; unknown fields are caught at `.to_sql(...)` / execution time.

```agni
import std::sql::conn::Connection;
import std::sql::error::SqlError;
import warp;

fn query_and_mutate(conn: &mut Connection) fails SqlError {
    // INSERT
    try warp::Insert<User>.new()
        .set("email", "grace@example.com")
        .set("active", true)
        .exec(conn);

    // SELECT with filters, ordering, and dialect-aware pagination
    let active_users = try warp::Select<User>.new()
        .where_eq("active", true)
        .where_like("email", "%@example.com")
        .order_by("id", .desc)
        .limit(20)
        .offset(0)
        .all(conn);

    let has_grace = try warp::Select<User>.new()
        .where_eq("email", "grace@example.com")
        .exists(conn);

    // Guarded UPDATE (fails with SqlErrorKind.unfiltered_update without WHERE; use .exec_all() to opt in)
    try warp::Update<User>.new()
        .set("active", false)
        .where_eq("email", "grace@example.com")
        .exec(conn);

    // Guarded DELETE (fails with SqlErrorKind.unfiltered_delete without WHERE; use .exec_all() to opt in)
    try warp::Delete<User>.new()
        .where_eq("active", false)
        .exec(conn);

    return ok();
}
```

### Transactions (`with_tx`)

```agni
import std::sql::conn::Connection;
import std::sql::conn::Tx;
import std::sql::error::SqlError;
import std::string::String;
import warp;

fn transfer(conn: &mut Connection) fails SqlError {
    let users = warp::Repo<User>.new();
    let created_id = try warp::with_tx(
        conn,
        fn(tx: &mut Tx): Result<i64, SqlError> {
            let u = User { id: 0, email: String.from("linus@example.com"), active: true };
            return users.insert_auto(tx, &u);
        }
    );
    assert(created_id > 0, "committed id");
    return ok();
}
```

Use `warp::with_tx_iso(conn, .serializable, ...)` or `warp::with_tx_opts(conn, &opts, ...)` for custom isolation levels or read-only transactions.

### Schema Migrations (`Migrator`)

```agni
import std::sql::conn::Connection;
import std::sql::error::SqlError;
import warp;

fn run_migrations(conn: &mut Connection) fails SqlError {
    var migrator = warp::Migrator.new() // tracks history in "_warp_migrations"
        .with_strict_ledger(true)       // fail closed if DB has unknown applied versions
        .with_applied_by("deploy-ci")   // record actor in applied_by column
        .with_advisory_lock(true)       // acquire dialect advisory lock (sp_getapplock / pg_advisory_lock / GET_LOCK)
        .with_lock_name("app_migrations");

    try migrator.add(
        warp::Migration.new(
            1,
            "create_users",
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email_addr TEXT NOT NULL, active INTEGER NOT NULL);"
        )
    );
    try migrator.add(
        warp::Migration.reversible(
            2,
            "seed_admin",
            "INSERT INTO users (id, email_addr, active) VALUES (1, 'admin@example.com', 1);",
            "DELETE FROM users WHERE id = 1;"
        )
    );

    if (!(try migrator.is_current(conn))) {
        let applied = try migrator.migrate_up(conn);
        assert(applied == 2, "two migrations applied");
    }

    // Inspect status (.pending, .applied, .checksum_mismatch)
    let statuses = try migrator.status(conn);
    assert(statuses.len() == 2, "two status entries");

    // Roll back the highest applied version using its down_sql
    let _rolled_back = try migrator.rollback_last(conn);
    return ok();
}
```

### Tracing & Metrics (`WarpTelemetry` & `Traced<E>`)

```agni
import std::sql::conn::Connection;
import std::sql::error::SqlError;
import warp;

fn traced_queries(conn: &mut Connection) fails SqlError {
    let tel = warp::WarpTelemetry.with_name("billing-service");
    {
        var db = tel.wrap(conn); // Traced<Connection> implements SqlExecutor
        let _rows = try warp::Select<User>.new().where_eq("active", true).all(&mut db);
    }

    // Traced transaction: both the transaction and inner queries emit spans & metrics
    let _count = try tel.with_tx(
        conn,
        fn(tx: &mut warp::TracedTx): Result<u64, SqlError> {
            return warp::Select<User>.new().count(tx);
        }
    );
    return ok();
}
```

## API Quick Reference

| Type / Function | Key Methods / Purpose |
| --- | --- |
| `Repo<T>` | `new()`, `select()`, `insert_builder()`, `update_builder()`, `delete_builder()`, `find(conn, key)`, `find_by_id(conn, id)`, `all(conn)`, `count(conn)`, `insert(conn, &val)`, `insert_auto(conn, &val)`, `delete_by_id(conn, id)`, `query(...)`, `opt(...)`, `one(...)` |
| `Select<T>` | `new()`, `where_eq`/`ne`/`lt`/`lte`/`gt`/`gte`/`like`/`in`/`is_null`/`not_null`, `order_by(field, dir)`, `limit(n)`, `offset(n)`, `to_sql(dialect)`, `to_count_sql(dialect)`, `to_exists_sql(dialect)`, `all(conn)`, `opt(conn)`, `one(conn)`, `count(conn)`, `exists(conn)` |
| `Insert<T>` | `new()`, `set(field, val)`, `to_sql(dialect)`, `exec(conn)` |
| `Update<T>` | `new()`, `set(field, val)`, `where_*`, `to_sql(dialect)`, `to_sql_all(dialect)`, `exec(conn)`, `exec_all(conn)` |
| `Delete<T>` | `new()`, `where_*`, `to_sql(dialect)`, `to_sql_all(dialect)`, `exec(conn)`, `exec_all(conn)` |
| Query helpers | `exec`, `exec_stmt`, `query_as`, `query_stmt`, `query_opt`, `query_one`, `insert`, `insert_auto`, `insert_sql`, `find`, `find_i64`, `table_name`, `primary_key_column`, `resolve_column` |
| Transactions | `with_tx(conn, f)`, `with_tx_iso(conn, iso, f)`, `with_tx_opts(conn, &opts, f)` |
| `Migrator` / `Migration` | `Migrator.new()`, `Migrator.with_table(name)`, `with_strict_ledger(bool)`, `with_applied_by(actor)`, `with_advisory_lock(bool)`, `with_lock_name(name)`, `add(m)`, `ensure_table(conn)`, `applied(conn)`, `is_current(db)`, `status(conn)`, `migrate_up(conn)`, `migrate(&mut traced)`, `rollback_last(conn)`; `Migration.new(...)`, `Migration.reversible(...)`; `split_sql_statements_for_dialect(dialect, sql)`, `advisory_lock_sql`, `advisory_unlock_sql` |
| `WarpTelemetry` | `new()`, `with_name(name)`, `wrap(&mut conn) -> Traced<E>`, `with_tx`, `with_tx_iso`, `with_tx_opts` (yields `&mut TracedTx`) |
| Error type | `SqlError` (re-exported from `std::sql::error::SqlError`; inspect `err.kind`, `err.column`, `err.description()`) |

## License

MIT
