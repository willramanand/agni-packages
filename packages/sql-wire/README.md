# sql-wire

Pure-Agni wire-protocol SQL drivers for PostgreSQL, MySQL, and Microsoft SQL Server (TDS) with sync (`std::sql::conn::Connection` / `Pool`) and async connectors, TLS options, and URL parsing.

## Install

```sh
agni add sql-wire
```

Or add to `agni.toml`:

```toml
[dependencies]
sql-wire = "0.10.1"
```

Import as `sql_wire` in Agni source files.

## Quickstart

Parse and validate PostgreSQL, MySQL, and SQL Server connection configs offline ([examples/quickstart.agni](examples/quickstart.agni)):

```agni
module main;

import sql_wire;
import std::sql::error::SqlError;

fn main() fails SqlError {
    let pg = try sql_wire::PgConfig::from_url(
        "postgres://appuser:secret@127.0.0.1:5432/appdb?sslmode=require"
    );
    try pg.validate();
    assert(pg.host.view() == "127.0.0.1");
    assert(pg.port == 5432);

    let mysql = try sql_wire::MySqlConfig::from_url(
        "mysql://appuser:secret@127.0.0.1:3306/appdb"
    );
    assert(mysql.port == 3306);

    let tds = try sql_wire::TdsConfig::from_url(
        "Server=sql01.corp.local,1433;Database=AppDb;Trusted_Connection=yes"
    );
    assert(tds.port == 1433);
    assert(tds.database.view() == "AppDb");
    return ok();
}
```

## Features

- **No native client library needed** — Implements PostgreSQL v3, MySQL, and TDS 7.4+ wire protocols in Agni.
- **URL entrypoints** — `sql_wire::connect(url)` and `sql_wire::open_pool(url, cfg)` route `postgres://`, `postgresql://`, `mysql://`, and `sqlserver://` URLs.
- **Sync & async drivers** — `PgConn`/`AsyncPgConn`, `MySqlConn`/`AsyncMySqlConn`, `TdsConn`/`AsyncTdsConn`, and corresponding connector factories.
- **PostgreSQL extras** — `SslMode`, `SslNegotiation`, SCRAM `ChannelBinding`, `PgCopyIn`/`PgCopyOut`, and `PgNotification`.
- **SQL Server auth modes (`TdsAuth`)** — `sql`, `sspi_windows` (Windows `secur32.dll` Negotiate with empty credentials), `ntlm` (cross-platform NTLMv2), and `fedauth` (bearer token over TLS).
- **Client identification** — Defaults to `application_name=agni` (PostgreSQL), `app`/`wsid=agni` and `AgniTDS` (SQL Server), and `_client_name=agni` (MySQL); explicit options override these defaults. Nested batches use savepoint name `agni_batch_sp`.

## Common Patterns

### Connecting by URL

```agni
let conn = try sql_wire::connect(
    "postgres://appuser:secret@127.0.0.1:5432/appdb?sslmode=disable"
);
let pool = try sql_wire::open_pool(
    "mysql://root:pass@127.0.0.1:3306/appdb",
    PoolConfig::default()
);
```

### Credentials & TLS Options

- Drivers store credential bytes directly and clear the owned buffer (including spare capacity) on wipe or drop; earlier caller copies remain outside driver control.
- `PgConfig`, `MySqlConfig`, and `TdsConfig` expose `with_key_exchange(KeyExchangePolicy)` and `with_peer_signature(PeerSignaturePolicy)`. When `.require_hybrid` or `.require_ml_dsa` is set, plaintext/disabled/preferred SSL modes (and unverified hostname settings where checked) return an error before sending credentials.
- `TdsConfig.reset_connection_on_reuse` defaults to `true` (sends `STATUS_RESETCONNECTION` on pool reuse); set `false` only against mock servers that omit reset support.
- TLS certificate verification settings, database authorization, secret lifecycle prior to config construction, and query parameterization remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
