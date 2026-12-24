# sql-odbc

Dynamic ODBC 3.8 SQL driver bridge for Agni implementing the `std::sql` connection, statement, cursor, transaction, and pooling contracts. Loads the OS ODBC driver manager at runtime (`odbc32.dll` on Windows, `libodbc.so.2`/`libodbc.so` on Linux, `libodbc.2.dylib` on macOS) via `std::dylib` with zero compile-time ODBC link dependencies.

Use `sql-odbc` to connect to SQL Server, PostgreSQL, MySQL, MariaDB, or any enterprise database that provides an ODBC 3.8 driver.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add sql-odbc
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
sql-odbc = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
sql-odbc = { path = "../agni-packages/packages/sql-odbc" }
```

Import as `sql_odbc` in Agni source files.

## Quick Start

```agni
module main;

import sql_odbc;
import std::sql::dialect::Dialect;
import std::sql::error::SqlError;
import std::sql::pool::PoolConfig;

fn connect_odbc() fails SqlError {
    if (!sql_odbc::is_odbc_available()) {
        return ok();
    }

    // Auto-detect SQL dialect from SQL_DBMS_NAME:
    let conn = try sql_odbc::connect_auto(
        "Driver={PostgreSQL Unicode};Server=127.0.0.1;Port=5432;Database=appdb;Uid=app;Pwd=secret;"
    );
    discard conn;

    // Or specify Dialect explicitly and open a connection pool:
    let pool = try sql_odbc::open_pool(
        "Driver={ODBC Driver 18 for SQL Server};Server=127.0.0.1,1433;Database=master;Uid=sa;Pwd=secret;",
        Dialect::mssql,
        PoolConfig::default()
    );
    discard pool;
    return ok();
}
```

### Wide-String & Dialect Utilities

```agni
import sql_odbc;
import std::sql::dialect::Dialect;

fn check_helpers(): bool {
    let wide = match sql_odbc::encode_wide("SELECT 1") {
        ok(w) => move w,
        err(_) => { return false; },
    };
    let text = match sql_odbc::decode_wide(wide.as_slice()) {
        ok(s) => move s,
        err(_) => { return false; },
    };
    if let d = sql_odbc::dialect_from_dbms_name("PostgreSQL") {
        return text.view() == "SELECT 1" && d == Dialect::postgres;
    }
    return false;
}
```

## API Quick Reference

### Top-Level Functions

| Symbol | Purpose |
|---|---|
| `sql_odbc::is_odbc_available(): bool` | Checks (once per process) whether the OS ODBC 3.8 driver manager is loadable |
| `sql_odbc::connect(conn_str, dialect)` | Opens a `std::sql::conn::Connection` with an explicit `Dialect` |
| `sql_odbc::connect_auto(conn_str)` | Opens a `Connection`, inferring `Dialect` from `SQL_DBMS_NAME` |
| `sql_odbc::open_pool(conn_str, dialect, cfg)` | Opens a `std::sql::pool::Pool` with an explicit `Dialect` |
| `sql_odbc::open_pool_auto(conn_str, cfg)` | Opens a `Pool` with automatic dialect detection |
| `sql_odbc::dialect_from_dbms_name(name)` | Maps `SQL_DBMS_NAME` (e.g. `"PostgreSQL"`, `"Microsoft SQL Server"`, `"MySQL"`, `"MariaDB"`, `"SQLite"`) to `Dialect?` |
| `sql_odbc::encode_wide(text)` / `decode_wide(units)` | UTF-8 ↔ UTF-16 (`SQLWCHAR`) conversion with NUL and surrogate validation |
| `sql_odbc::stmt_cache_allowed(lifetime, mode)` | Reports whether prepared statement caching is safe for the current transaction state |

### Native Types

| Type | Key Members |
|---|---|
| `OdbcConn` | `connect`, `connect_auto`, `dialect`, `dbms_name`, `exec`, `query_rows`, `query_as<T>`, `prepare`, `begin_tx`, `begin_tx_with`, `commit_tx`, `rollback_tx`, `in_transaction`, `is_broken`, `set_query_timeout`, `set_context`, `clear_context` |
| `OdbcStmt` / `OdbcRows` | Prepared statement (`exec`, `query_rows`, `query_as<T>`, `cursor`) and streaming row cursor (`next`, `next_as<T>`) |
| `OdbcConnector` | `WireConnect` factory (`OdbcConnector::with_dialect`, `OdbcConnector::auto`) |
| Errors | All fallible operations return `std::sql::error::SqlError` (`driver_unavailable`, `odbc_error`, etc.) |

## License

MIT — see [LICENSE](LICENSE).

## Prepared statement cache policy

The two arguments to `stmt_cache_allowed` name separate decisions. Migrate the old
`dies_at_tx_end` flag to `.transaction` for true or `.connection` for false. Migrate
`in_tx` to `.explicit_tx` for true or `.autocommit` for false.

```agni
assert(!sql_odbc::stmt_cache_allowed(.transaction, .autocommit));
assert(sql_odbc::stmt_cache_allowed(.transaction, .explicit_tx));
```

A driver that cannot report both commit and rollback behavior is treated as
transaction-scoped. In that mode, the connection clears cached statements when
the transaction ends. Failed statements are never reused.

### Post-Quantum TLS Policy Note

`sql-odbc` delegates TLS transport to the external OS ODBC driver manager and native driver, so Agni cannot enforce or observe negotiated key-exchange groups or peer handshake signatures. `check_tls_policy(KeyExchangePolicy, PeerSignaturePolicy)` and `connect_with_tls_policy(...)` explicitly fail closed (`SqlErrorKind::invalid_argument`, `"unsupported: ..."`) when `.require_hybrid` or `.require_ml_dsa` is requested.
