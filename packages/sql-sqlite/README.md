# sql-sqlite

Embedded SQLite 3.54.1 driver for Agni implementing `std::sql` connections, statements, cursors, transactions, and pooling with a vendored SQLite build.

## Install

```sh
agni add sql-sqlite
```

Or add to `agni.toml`:

```toml
[dependencies]
sql-sqlite = "0.10.1"
```

Import as `sql_sqlite` in Agni source files.

## Quickstart

Open an in-memory SQLite database, run parameterized SQL, and decode typed records ([examples/quickstart.agni](examples/quickstart.agni)):

```agni
module main;

import sql_sqlite;
import std::slice;
import std::sql::error::SqlError;
import std::sql::value::SqlParam;
import std::string::String;

struct Item {
    pub id: i64;
    pub name: String;
}

fn main() fails SqlError {
    var conn = try sql_sqlite::SqliteConn::open_memory();
    try conn.exec(
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
        slice::empty<SqlParam>()
    );

    let insert_params: SqlParam[2] = [SqlParam::of_i64(1), SqlParam::of_text("alpha")];
    discard try conn.exec(
        "INSERT INTO items (id, name) VALUES (?, ?)",
        &insert_params[..]
    );

    let items = try conn.query_as<Item>(
        "SELECT id, name FROM items",
        slice::empty<SqlParam>()
    );
    assert(items.len() == 1);
    assert(items[0].name == "alpha");

    let lookup: SqlParam[1] = [SqlParam::of_i64(999)];
    let missing = try conn.query_opt_as<Item>(
        "SELECT id, name FROM items WHERE id = ?",
        &lookup[..]
    );
    assert(missing == null);
    return ok();
}
```

## Features

- **Vendored SQLite 3.54.1** — `sql_sqlite::sqlite_version()` reports the bundled build with no external library requirement.
- **`std::sql` integration** — `open`, `open_with`, `open_readonly`, `open_memory`, `open_memory_with`, `open_pool`, `open_memory_pool`, and `SqliteConnector`.
- **Direct connection API** — `SqliteConn`, prepared `SqliteStmt`, streaming `SqliteRows` / `SqliteRowRef`, typed `query_as<T>`, `query_opt_as<T>`, `query_one_as<T>`, `scalar<T>`, `scalar_opt<T>`, and explicit transactions.
- **Configurable PRAGMAs** — `SqliteOptions` exposes `read_only`, `busy_timeout`, `foreign_keys`, `wal`, `synchronous` (`SqliteSync`), `cache_size_kib`, `mmap_size`, and `stmt_cache_size`.
- **Timeouts & cancellation** — `set_query_timeout` and `set_context` interrupt active queries via SQLite's progress handler.

## Common Patterns

### WAL & Connection Pool

See [examples/wal_and_pool.agni](examples/wal_and_pool.agni):

```agni
var opts = sql_sqlite::SqliteOptions::default();
opts.wal = true;
opts.synchronous = sql_sqlite::SqliteSync::normal;
opts.busy_timeout = Duration::from_millis(5000);

let conn = try sql_sqlite::open_with("app.db", &opts);
let pool = try sql_sqlite::open_pool("app.db", PoolConfig::default());
```

### Cardinality & Operational Scope

- Use `query_opt_as<T>` for lookups that can return zero rows (`null` on empty) and `query_one_as<T>` for required rows (`not_found` on empty); both return an error on multiple rows. A row containing a SQL `NULL` column counts as a row.
- Durability, locking, and crash behavior follow SQLite's configured `journal_mode`, `synchronous` level, and filesystem semantics.
- Query parameterization, file permissions, backups, and access control remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
