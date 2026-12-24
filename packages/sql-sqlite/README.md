# sql-sqlite

Embedded SQLite 3.54.1 database driver for Agni, implementing the `std::sql` connection, statement, cursor, transaction, and pooling contracts with a vendored SQLite build.

Use `sql-sqlite` for local/embedded persistence, single-binary apps, edge/desktop storage, or fast in-memory SQL test databases.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add sql-sqlite
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
sql-sqlite = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
sql-sqlite = { path = "../agni-packages/packages/sql-sqlite" }
```

Import as `sql_sqlite` in Agni source files.

## Quick Start

### Direct `SqliteConn` (in-memory or file)

```agni
module main;

import sql_sqlite;
import std::collection::array_list::ArrayList;
import std::sql::error::SqlError;
import std::sql::value::SqlParam;
import std::string::String;

struct Item {
    pub id: i64;
    pub name: String;
}

fn run() fails SqlError {
    var conn = try sql_sqlite::SqliteConn::open_memory();
    var empty = ArrayList<SqlParam>::new();

    discard try conn.exec(
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
        empty.as_slice()
    );

    var params = ArrayList<SqlParam>::new();
    params.push(SqlParam::of_i64(1));
    params.push(SqlParam::of_text("alpha"));
    discard try conn.exec(
        "INSERT INTO items (id, name) VALUES (?, ?)",
        params.as_slice()
    );

    let items = try conn.query_as<Item>("SELECT id, name FROM items", empty.as_slice());
    discard items;
    return ok();
}
```

### `std::sql::Connection` & Connection Pool with WAL

```agni
import sql_sqlite;
import std::sql::error::SqlError;
import std::sql::pool::PoolConfig;
import std::time::duration::Duration;

fn open_app_db() fails SqlError {
    var opts = sql_sqlite::SqliteOptions::default();
    opts.wal = true;
    opts.synchronous = sql_sqlite::SqliteSync::normal;
    opts.busy_timeout = Duration::from_millis(5000);

    let conn = try sql_sqlite::open_with("app.db", &opts);
    discard conn;

    let pool = try sql_sqlite::open_pool("app.db", PoolConfig::default());
    discard pool;
    return ok();
}
```

## API Quick Reference

### Top-Level Functions (`std::sql::Connection` & `Pool`)

| Function | Purpose |
|---|---|
| `sql_sqlite::open(path)` | Opens/creates a file-backed `std::sql::conn::Connection` |
| `sql_sqlite::open_with(path, &opts)` | Opens/creates a `Connection` with custom `SqliteOptions` |
| `sql_sqlite::open_readonly(path)` | Opens an existing database file read-only |
| `sql_sqlite::open_memory()` / `open_memory_with(&opts)` | Opens an isolated `:memory:` `Connection` |
| `sql_sqlite::open_pool(path, cfg)` | Opens a thread-safe `std::sql::pool::Pool` for a file database |
| `sql_sqlite::open_memory_pool(cfg)` | Opens a single-connection pool over a shared `:memory:` database |
| `sql_sqlite::sqlite_version()` | Returns vendored SQLite version string (e.g. `"3.54.1"`) |

### Native Types & Methods

| Type | Key Members |
|---|---|
| `SqliteOptions` | `default()`, `read_only`, `busy_timeout`, `foreign_keys`, `wal`, `synchronous`, `cache_size_kib`, `mmap_size`, `stmt_cache_size` |
| `SqliteSync` | `.off`, `.normal`, `.full`, `.extra` |
| `SqliteConn` | `open`, `open_with`, `open_readonly`, `open_memory`, `open_memory_with`, `exec`, `exec_args`, `query_rows`, `query_as<T>`, `query_opt_as<T>`, `query_one_as<T>`, `scalar<T>`, `scalar_opt<T>`, `prepare`, `begin_tx`, `begin_deferred_tx`, `begin_tx_with`, `commit_tx`, `rollback_tx`, `last_insert_rowid`, `set_query_timeout`, `set_context`, `clear_context` |
| `SqliteStmt` | `exec`, `exec_args`, `query_rows`, `query_as<T>`, `query_opt_as<T>`, `query_one_as<T>`, `scalar<T>`, `scalar_opt<T>`, `cursor` |
| `SqliteRows` / `SqliteRowRef` | Streaming row cursor: `next()`, `next_ref()`, `next_as<T>()`, zero-copy `text(idx)` / `bytes(idx)` / `get<T>(idx)` / `decode<T>()` |
| `SqliteConnector` | `WireConnect` factory (`SqliteConnector::file`, `SqliteConnector::memory`) |
| Errors | All fallible operations return `std::sql::error::SqlError` |

For a lookup that can miss, migrate `query_one_as<T>` to `query_opt_as<T>` on
connections and prepared statements. Apply the same change to `_args`. An empty
result now returns `not_found` from `query_one_as` and `null` from `query_opt_as`.
Both reject duplicate rows. A record with a SQL NULL column counts as a row.

## License

MIT — see [LICENSE](LICENSE).
