# sql-wire

Pure-Agni wire-protocol SQL drivers for **PostgreSQL**, **MySQL**, and **Microsoft SQL Server (TDS)** — supporting both synchronous (`std::sql::conn::Connection` / `Pool`) and asynchronous (`AsyncPgConn`, `AsyncMySqlConn`, `AsyncTdsConn`) execution with TLS, authentication, and URL-based routing.

Use `sql-wire` when connecting to network SQL servers without installing native client libraries (`libpq`, `libmysqlclient`, or ODBC drivers).

The driver keeps credentials as bytes, including non-UTF-8 input. Moving a
buffer into a secret transfers its entire allocation. Explicit wipe and drop
clear the spare capacity too. Callers remain responsible for any earlier copies.

## Client identification

PostgreSQL now defaults to `application_name=agni`. SQL Server reports
`agni` as the LOGIN7 application and workstation and `AgniTDS` as the
client library. MySQL sends `_client_name=agni` when the server negotiates
connection attributes. These values were `crux` and `CruxTDS` in earlier builds.

Update monitoring filters that group connections by these names. Explicit
PostgreSQL `application_name` and SQL Server `app` and `wsid` options still
take precedence. An empty SQL Server workstation uses the default.

Nested batches reserve the internal savepoint name `agni_batch_sp`
(previously `crux_batch_sp`). Avoid using this name for application
savepoints. Update both the Agni standard library and native drivers
when matching statements in database traces.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add sql-wire
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
sql-wire = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
sql-wire = { path = "../agni-packages/packages/sql-wire" }
```

Import as `sql_wire` in Agni source files.

## Quick Start

### Connect by URL (PostgreSQL, MySQL, SQL Server)

```agni
module main;

import sql_wire;
import std::sql::error::SqlError;
import std::sql::pool::PoolConfig;

fn connect_examples() fails SqlError {
    // Supports postgres://, postgresql://, mysql://, and sqlserver://
    let conn = try sql_wire::connect(
        "postgres://appuser:secret@127.0.0.1:5432/appdb?sslmode=disable"
    );
    discard conn;

    let pool = try sql_wire::open_pool(
        "mysql://root:pass@127.0.0.1:3306/appdb",
        PoolConfig.default()
    );
    discard pool;
    return ok();
}
```

### Parse & Validate Driver Configs

```agni
module main;

import sql_wire;
import std::sql::error::SqlError;

fn parse_configs() fails SqlError {
    let pg = try sql_wire::PgConfig.from_url(
        "postgres://appuser:secret@127.0.0.1:5432/appdb?sslmode=require"
    );
    try pg.validate();

    let tds = try sql_wire::TdsConfig.from_url(
        "sqlserver://sa:StrongPass@127.0.0.1:1433/master"
    );
    discard tds;

    // Passwordless Windows Integrated Auth (Win32 SSPI Negotiate: Kerberos + NTLM fallback)
    // Uses current Windows logon / Windows Service / gMSA token with TLS Extended Protection.
    // Supply user+password with IntegratedSecurity/Trusted_Connection to use cross-platform NTLMv2.
    let sspi = try sql_wire::TdsConfig.from_url(
        "Server=sql01.corp.local,1433;Database=AppDb;Trusted_Connection=yes"
    );
    discard sspi;
    return ok();
}
```

### SQL Server Authentication Modes (`TdsAuth`)

| Mode | Trigger | Notes |
|---|---|---|
| `TdsAuth.sql` | Default (`user` + `password`) | Standard SQL login |
| `TdsAuth.sspi_windows` | `Trusted_Connection=yes\|true`, `IntegratedSecurity=true\|SSPI`, or `auth=sspi\|integrated` with **empty** `user` & `password` | Windows-only (`secur32.dll` `Negotiate`), supports multi-round `0xED` challenges, `server-spn`/`spn` override (default `MSSQLSvc/<host>:<port\|instance>`), and RFC 5929 `tls-server-end-point` channel bindings |
| `TdsAuth.ntlm` | Same flags with **non-empty** `user` (`DOMAIN\user`) or `auth=ntlm` | Cross-platform clean-room NTLMv2 |
| `TdsAuth.fedauth` | `auth=fedauth` + `access-token` | Bearer token over active TLS |

## API Quick Reference

### URL Entrypoints

| Symbol | Purpose |
|---|---|
| `sql_wire::connect(url)` | Opens a synchronous `std::sql::conn::Connection` for `postgres://`, `postgresql://`, `mysql://`, or `sqlserver://` |
| `sql_wire::open_pool(url, cfg)` | Opens a synchronous `std::sql::pool::Pool` for any supported URL scheme |

### PostgreSQL (`pg`)

| Symbol | Purpose |
|---|---|
| `PgConfig` / `PgConn` | Sync PostgreSQL v3 wire config (`from_url`, `validate`) and connection |
| `AsyncPgConn` / `AsyncPgConnector` | Async PostgreSQL connection and `AsyncWireConnect` factory |
| `SslMode` / `SslNegotiation` / `ChannelBinding` | TLS mode, direct/ALPN negotiation, and SCRAM channel binding options |
| `PgCopyIn` / `PgCopyOut` / `PgNotification` | Streaming `COPY` handles and `LISTEN`/`NOTIFY` payloads |

### MySQL (`mysql`)

| Symbol | Purpose |
|---|---|
| `MySqlConfig` / `MySqlConn` | Sync MySQL wire protocol config and connection |
| `AsyncMySqlConn` / `AsyncMySqlConnector` | Async MySQL connection and `AsyncWireConnect` factory |
| `MySqlSslMode` | TLS verification policy for MySQL connections |

### Microsoft SQL Server (`tds`)

| Symbol | Purpose |
|---|---|
| `TdsConfig` / `TdsConn` | Sync TDS 7.4+ config (`from_url`) and connection (SQL auth, NTLM, bulk copy) |
| `AsyncTdsConn` / `AsyncTdsConnector` | Async TDS connection and `AsyncWireConnect` factory |
| `TdsEncrypt` | TDS encryption negotiation mode |

> **Test-only pool toggle:** `TdsConfig.reset_connection_on_reuse` defaults to `true` so pooled connections always send `STATUS_RESETCONNECTION` (`0x08`) on reuse.
> Call `cfg.with_reset_connection_on_reuse(false)` only in tests against mock TDS servers that do not support session reset.

All fallible operations return `std::sql::error::SqlError`.

### Post-Quantum TLS Policy

`PgConfig`, `MySqlConfig`, and `TdsConfig` expose `with_key_exchange(KeyExchangePolicy)` and `with_peer_signature(PeerSignaturePolicy)` across sync and async connectors. Under strict policies (`.require_hybrid`, `.require_ml_dsa`), plaintext/disabled/preferred SSL modes (including loopback / `[::1]` implicit defaults) fail closed before transmitting credentials.

## License

MIT — see [LICENSE](LICENSE).
