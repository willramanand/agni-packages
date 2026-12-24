# warp

Typed SQL toolkit, micro-ORM, dialect-aware query builder, transactions, migrations, and telemetry for Agni.

## Capabilities

- **Typed row mapping & `Repo<T>`** — Reflects `@Table`, `@PrimaryKey`, `@AutoIncrement`, and `@Column` metadata on `meta::Record` structs for zero-boilerplate CRUD (`find`, `find_by_id`, `all`, `count`, `insert`, `insert_auto`, `delete_by_id`, `query`, `opt`, `one`).
- **Fluent dialect-aware builders** — `Select<T>`, `Insert<T>`, `Update<T>`, and `Delete<T>` generate parameterized SQL across SQLite, PostgreSQL, MySQL, and MSSQL with deferred validation and mutation guards (unfiltered `UPDATE`/`DELETE` require `.exec_all()`).
- **RAII transactions** — `with_tx`, `with_tx_iso`, and `with_tx_opts` commit on `ok` and automatically roll back on error.
- **Checksum-verified migrations** — `Migrator` tracks applied versions (with `applied_at` UTC timestamps and optional `applied_by`) in `_warp_migrations` (configurable), normalizes CRLF/CR to LF before SHA-256 hashing, splits multi-statement SQL safely (including dialect-aware MSSQL `GO` batches), supports strict-ledger mode (`with_strict_ledger`), readiness checks (`is_current`), optional dialect advisory locks (`with_advisory_lock`), and `rollback_last`.
- **Built-in `std::diag` telemetry** — `WarpTelemetry.wrap(&mut conn)` produces `Traced<E>` and `TracedTx` wrappers that emit client spans (`db.system`, `db.operation`, `db.rows`) and metrics (`warp.db.queries`, `warp.db.errors`, `warp.db.tx`, `warp.db.migrations_applied`, `warp.db.query_duration`).

## Quickstart

From your project directory, install from the Agni registry. This example uses the SQLite driver, imported as `sql_sqlite`.

```sh
agni add warp
agni add sql-sqlite
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
warp = "0.10.1"
sql-sqlite = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
warp = { path = "../agni-packages/packages/warp" }
sql_sqlite = { path = "../agni-packages/packages/sql-sqlite" }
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

    let users = warp::Repo<User>::new();
    let new_user = User { id: 0, email: String::from("ada@example.com"), active: true };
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

`where_eq` and `where_ne` accept present optionals. An absent optional, an explicit
`SqlParam::null_param()` or any encoder that produces SQL `NULL` records an
`invalid_argument` error on the supplied field. Use `where_is_null("owner")`
or `where_not_null("owner")` to test for a missing or present owner. These
predicates consume no placeholder. A failed comparison stops rendering and
execution, including `exec_all`, so a write cannot silently target more rows.
Assignments such as `set("owner", absent)` can still store SQL `NULL`.

Builders accept a struct field name or its `@Column` override. Unknown names fail with `unknown_field`.
If the same name would select two different columns, rendering or executing the builder fails with
`invalid_argument`. For example, with `legacy` mapped to `code` and `code` mapped to `current_code`,
use `legacy` or `current_code` explicitly. The ambiguous spelling `code` fails in either declaration
order. Matches that identify the same column are valid. Typed `Repo::delete_by_id` uses the declared
primary key directly.

```agni
import std::sql::conn::Connection;
import std::sql::error::SqlError;
import warp;

fn query_and_mutate(conn: &mut Connection) fails SqlError {
    // INSERT
    try warp::Insert<User>::new()
        .set("email", "grace@example.com")
        .set("active", true)
        .exec(conn);

    // SELECT with filters, ordering, and dialect-aware pagination
    let active_users = try warp::Select<User>::new()
        .where_eq("active", true)
        .where_like("email", "%@example.com")
        .order_by("id", .desc)
        .limit(20)
        .offset(0)
        .all(conn);

    let has_grace = try warp::Select<User>::new()
        .where_eq("email", "grace@example.com")
        .exists(conn);

    // Guarded UPDATE (fails with SqlErrorKind::unfiltered_update without WHERE; use .exec_all() to opt in)
    try warp::Update<User>::new()
        .set("active", false)
        .where_eq("email", "grace@example.com")
        .exec(conn);

    // Guarded DELETE (fails with SqlErrorKind::unfiltered_delete without WHERE; use .exec_all() to opt in)
    try warp::Delete<User>::new()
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
    let users = warp::Repo<User>::new();
    let created_id = try warp::with_tx(
        conn,
        fn(tx: &mut Tx): Result<i64, SqlError> {
            let u = User { id: 0, email: String::from("linus@example.com"), active: true };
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
    var migrator = warp::Migrator::new() // tracks history in "_warp_migrations"
        .with_strict_ledger(true)       // fail closed if DB has unknown applied versions
        .with_applied_by("deploy-ci")   // record actor in applied_by column
        .with_advisory_lock(true)       // acquire dialect advisory lock (sp_getapplock / pg_advisory_lock / GET_LOCK)
        .with_lock_name("app_migrations");

    try migrator.add(
        warp::Migration::new(
            1,
            "create_users",
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email_addr TEXT NOT NULL, active INTEGER NOT NULL);"
        )
    );
    try migrator.add(
        warp::Migration::reversible(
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
    let tel = warp::WarpTelemetry::with_name("billing-service");
    {
        var db = tel.wrap(conn); // Traced<Connection> implements SqlExecutor
        let _rows = try warp::Select<User>::new().where_eq("active", true).all(&mut db);
    }

    // Traced transaction: both the transaction and inner queries emit spans & metrics
    let _count = try tel.with_tx(
        conn,
        fn(tx: &mut warp::TracedTx): Result<u64, SqlError> {
            return warp::Select<User>::new().count_matches(tx);
        }
    );
    return ok();
}
```

## API Quick Reference

| Type / Function | Key Methods / Purpose |
| --- | --- |
| `Repo<T>` | `new()`, `select()`, `insert_builder()`, `update_builder()`, `delete_builder()`, `find(conn, key)`, `find_by_id(conn, id)`, `all(conn)`, `count(conn)`, `insert(conn, &val)`, `insert_auto(conn, &val)`, `delete_by_id(conn, id)`, `query(...)`, `opt(...)`, `one(...)` |
| `Select<T>` | `new()`, `where_eq`/`ne`/`lt`/`lte`/`gt`/`gte`/`like`/`in`/`is_null`/`not_null`, `order_by(field, dir)`, `limit(n)`, `offset(n)`, `to_sql(dialect)`, `to_count_sql(dialect)`, `to_exists_sql(dialect)`, `all(conn)`, `opt(conn)`, `one(conn)`, `count_matches(conn)`, `has_matches(conn)` |
| `Insert<T>` | `new()`, `set(field, val)`, `to_sql(dialect)`, `exec(conn)` |
| `Update<T>` | `new()`, `set(field, val)`, `where_*`, `to_sql(dialect)`, `to_sql_all(dialect)`, `exec(conn)`, `exec_all(conn)` |
| `Delete<T>` | `new()`, `where_*`, `to_sql(dialect)`, `to_sql_all(dialect)`, `exec(conn)`, `exec_all(conn)` |
| Query helpers | `exec`, `exec_stmt`, `query_as`, `query_stmt`, `query_opt`, `query_one`, `insert`, `insert_auto`, `insert_sql`, `find`, `find_i64`, `table_name`, `primary_key_column`, `resolve_column` |
| Transactions | `with_tx(conn, f)`, `with_tx_iso(conn, iso, f)`, `with_tx_opts(conn, &opts, f)` |
| `Migrator` / `Migration` | `Migrator::new()`, `Migrator::with_table(name)`, `with_strict_ledger(bool)`, `with_applied_by(actor)`, `with_advisory_lock(bool)`, `with_lock_name(name)`, `add(m)`, `ensure_table(conn)`, `applied(conn)`, `is_current(db)`, `status(conn)`, `migrate_up(conn)`, `migrate(&mut traced)`, `rollback_last(conn)`; `Migration::new(...)`, `Migration::reversible(...)`; `split_sql_statements_for_dialect(dialect, sql)`, `advisory_lock_sql`, `advisory_unlock_sql` |
| `WarpTelemetry` | `new()`, `with_name(name)`, `wrap(&mut conn) -> Traced<E>`, `with_tx`, `with_tx_iso`, `with_tx_opts` (yields `&mut TracedTx`) |
| Error type | `SqlError` (re-exported from `std::sql::error::SqlError`; inspect `err.kind`, `err.column`, `err.description()`) |

Warp keeps its existing cardinality rules. Use `.opt()` or `query_opt` for a
lookup that can miss and `.one()` or `query_one` for a required record. Both
reject a second row. When dropping down to a synchronous standard-library
statement, use the same names. Older optional statement calls must migrate
from `query_one` to `query_opt`.

## Table names

`@warp::Table { schema: "main", name: "items" }` selects `"main"."items"` on SQLite. `@warp::Table { name: "main.items" }` instead selects a single table named `"main.items"`. Omitting the schema or setting it to the empty string leaves the name unqualified. Each component is quoted separately for the selected dialect.
`table_name<T>()` returns only the literal name. For both components use `Table::of<T>()` and render with `append_quoted`.

## Filter totals and pages

`Select::count_matches` and `Select::has_matches` apply the filters and ignore order, limit and offset. For example, a query with three matches and an offset of 100 returns an empty page, a count of three and a positive existence check. A zero limit also leaves the totals alone. Check `rows.is_empty()` for the page you already fetched. Each terminal runs only its own query.

Migrate `Select::count(conn)` to `Select::count_matches(conn)` and `Select::exists(conn)` to `Select::has_matches(conn)`. Keep `Repo::count(conn)` for the whole table. Borrowed SQL inspection still uses `to_count_sql` and `to_exists_sql`. SQL Server requires an order for a page with an offset.

## Inspecting and executing queries

Borrowed inspection with `to_sql` produces an independent statement. You can inspect more than once and still execute the builder. Execution consumes the encoded values. SET assignments come first in the statement, followed by filters in call order and then dialect-specific pagination arguments. Reassigning a column replaces its value in place.

## Transactions with domain errors

Use `Connection::transaction_typed(callback)` when a write can fail with a domain error. A callback can return its own enum and declare `database wraps SqlError` to propagate query failures. Return a conflict as an error so the runner rolls back. A success value commits. A pooled caller can use `lease.conn().transaction_typed(callback)`.

A failure distinguishes begin, callback and commit. Inspect any rollback error before considering another attempt. A lost commit response can mean the write succeeded. Publish effects after success and do not replay an uncertain commit. Keep `with_tx` for SQL-only callbacks. See [typed transactions](tests/typed_tx.agni) for a rejected change, retry policy, failed cleanup and a pooled version check.

For reads, [batch projection](tests/batch_projection.agni) uses a single executor for permissions and two ordered child queries for all teams in a nonempty scope. A single team uses its authorized ID directly. Multiple teams share two queries joined to the authorized scope. For paginated results, restrict both child queries to the team IDs on the selected page so the ordered merge visits the same parents. Consuming the rows transfers strings into the response.

## License

MIT
