# sql-odbc

Dynamic ODBC 3.8 bridge for Agni implementing `std::sql` connections, statements, cursors, transactions, and pooling by loading the OS driver manager at runtime via `std::dylib`.

## Install

```sh
agni add sql-odbc
```

Or add to `agni.toml`:

```toml
[dependencies]
sql-odbc = "0.10.2"
```

Import as `sql_odbc` in Agni source files.

## Quickstart

Check driver availability, map DBMS names, round-trip UTF-16 text, and inspect cache/TLS policies ([examples/quickstart.agni](examples/quickstart.agni)):

```agni
module main;

import sql_odbc;
import std::sql::dialect::Dialect;
import std::sql::error::SqlError;

fn main() fails SqlError {
    let _available = sql_odbc::is_odbc_available();

    if let d = sql_odbc::dialect_from_dbms_name("PostgreSQL") {
        assert(d == Dialect::postgres);
    } else {
        assert(false, "expected postgres dialect");
    }
    if let d = sql_odbc::dialect_from_dbms_name("Microsoft SQL Server") {
        assert(d == Dialect::mssql);
    } else {
        assert(false, "expected mssql dialect");
    }

    let wide = try sql_odbc::encode_wide("SELECT 1");
    let text = try sql_odbc::decode_wide(wide.as_slice());
    assert(text.view() == "SELECT 1");

    assert(!sql_odbc::stmt_cache_allowed(.transaction, .autocommit));
    assert(sql_odbc::stmt_cache_allowed(.transaction, .explicit_tx));

    try sql_odbc::check_tls_policy(.provider_default, .provider_default);
    return ok();
}
```

## Features

- **Zero link-time ODBC dependency** — Loads `odbc32.dll` (Windows), `libodbc.so.2`/`libodbc.so` (Linux), or `libodbc.2.dylib` (macOS) once per process.
- **`std::sql` integration** — `connect`, `connect_auto`, `open_pool`, `open_pool_auto`, `OdbcConn`, `OdbcStmt`, `OdbcRows`, and `OdbcConnector`.
- **Dialect detection** — `dialect_from_dbms_name` maps `SQL_DBMS_NAME` values (PostgreSQL, SQL Server, MySQL, MariaDB, SQLite) to `std::sql::dialect::Dialect`.
- **Wide-string codec** — `encode_wide` and `decode_wide` convert UTF-8 and UTF-16 (`SQLWCHAR`) with NUL and surrogate checks.
- **Prepared statement cache policy** — `stmt_cache_allowed(lifetime, mode)` checks whether cached statements can be reused across transaction boundaries (`StatementLifetime::{transaction, connection}`, `TransactionMode::{autocommit, explicit_tx}`).

## Common Patterns

### Connecting & Pooling

```agni
let conn = try sql_odbc::connect_auto(
    "Driver={PostgreSQL Unicode};Server=127.0.0.1;Port=5432;Database=appdb;Uid=app;Pwd=secret;"
);
let pool = try sql_odbc::open_pool(
    "Driver={ODBC Driver 18 for SQL Server};Server=127.0.0.1,1433;Database=master;Uid=sa;Pwd=secret;",
    Dialect::mssql,
    PoolConfig::default()
);
```

### Driver & TLS Scope

- `sql-odbc` delegates TLS transport and authentication to the external OS ODBC driver manager and native driver; Agni cannot enforce or observe negotiated key-exchange groups or handshake signatures.
- `check_tls_policy` and `connect_with_tls_policy` return `SqlErrorKind::invalid_argument` (`"unsupported: ..."`) when `.require_hybrid` or `.require_ml_dsa` is requested.
- Drivers that cannot report both commit and rollback cursor behavior are treated as `.transaction`-scoped; failed statements are not reused.
- Connection-string handling, credentials, query parameterization, driver patching, and access control remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
