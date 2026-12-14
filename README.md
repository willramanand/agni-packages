<p align="center">
  <img src="docs/assets/clynx-logo.png" alt="Clynx logo" width="128">
</p>

# Clynx Packages

First-party libraries and frameworks for the **Clynx** programming language (`clynx` / `clynxc`), licensed under MIT and published via the sparse Clynx package registry at [`https://pkg.willram.dev`](https://pkg.willram.dev).

## Packages

| Package | Path | Description |
|---|---|---|
| **weft** | [`packages/weft`](packages/weft) | Batteries-included async HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework (controllers, typed DTO binding, CORS/ops/auth middleware, OpenAPI, DI, health probes). |
| **warp** | [`packages/warp`](packages/warp) | Typed SQL toolkit, dialect-aware query builders, migrations, `Repo<T>`, `Traced<E>` telemetry, and transactions. |
| **knot** | [`packages/knot`](packages/knot) | Authentication & token library (JOSE/JWS/JWT sign & verify, `JwksCache`, OAuth2, OIDC). |
| **loom** | [`packages/loom`](packages/loom) | Dependency injection container, layered configuration binding (`std::toml`/`std::json`, native defaults, `SecretString`), and `HostBuilder` lifecycle/health probes. |
| **syn** | [`packages/syn`](packages/syn) | Cross-platform OS credential storage (Windows Credential Manager, Linux Secret Service via `libsecret` + `GCancellable`), read-only directory secret source, and wiped `SecretBytes`/`SecretString`. |
| **rhift** | [`packages/rhift`](packages/rhift) | Thin, zero-overhead GPU hardware abstraction layer (Direct3D 12, Vulkan 1.3, headless `Validated<Null>`), render graph, and C11 ABI (`rhift_capi`). |
| **veyl** | [`packages/veyl`](packages/veyl) | Native desktop and embedded UI engine (UIX declarative compiler, flexbox/grid layout, accessibility tree, text shaping, Rhift GPU renderer). |
| **validate** | [`packages/validate`](packages/validate) | Declarative `@validate::*` field/struct validation annotations and RFC 7807 Problem Details JSON formatting. |
| **sql-sqlite** | [`packages/sql-sqlite`](packages/sql-sqlite) | Embedded SQLite database driver implementing the `std::sql` connection/driver contract. |
| **sql-wire** | [`packages/sql-wire`](packages/sql-wire) | Pure-Clynx wire-protocol SQL drivers for PostgreSQL, MySQL, and Microsoft SQL Server (sync & async). |
| **sql-odbc** | [`packages/sql-odbc`](packages/sql-odbc) | ODBC SQL driver bridge implementing `std::sql`. |
| **sql-table** | [`packages/sql-table`](packages/sql-table) | Tabular SQL result helpers and shared table types. |
| **jobs** | [`packages/jobs`](packages/jobs) | Cooperative worker pool and job scheduling utilities (shared by `rhift` and apps). |
| **quic** | [`packages/quic`](packages/quic) | QUIC transport engine and endpoint built over `ngtcp2` + `aws-lc`. |
| **http3** | [`packages/http3`](packages/http3) | RFC 9114 HTTP/3 multiplexed server and client with QPACK static-table compression over `quic`. |
| **http-conditional** | [`packages/http-conditional`](packages/http-conditional) | HTTP conditional request (`ETag`, `If-None-Match`, `If-Modified-Since`) evaluation helpers. |
| **smtp** | [`packages/smtp`](packages/smtp) | SMTP client (`STARTTLS`, `AUTH`) and RFC 5322 / MIME message builder. |

## Quickstart

Add any published package from [`https://pkg.willram.dev`](https://pkg.willram.dev) with `clynx`:

~~~text
clynx new my-app
cd my-app
clynx add weft@^0.1
clynx check
clynx test
clynx build
~~~

Or reference a local checkout from this monorepo in `clynx.toml`:

~~~toml
[dependencies]
syn = { path = "../clynx-packages/packages/syn" }
~~~

Sibling path dependencies across `packages/` (for example `weft` -> `knot`, `loom`, `warp` -> `sql-sqlite`, `veyl` -> `rhift`) keep the monorepo layout self-contained for local development.

## History

Each package retains its full pre-monorepo commit history under `packages/<name>/`. See [`ROADMAP.md`](ROADMAP.md) for toolchain and package milestone tracking.

## License

MIT — see [LICENSE](LICENSE) and each package's `LICENSE` file. Third-party attributions are listed per package (for example [`packages/veyl/THIRD_PARTY_NOTICES.md`](packages/veyl/THIRD_PARTY_NOTICES.md)).
