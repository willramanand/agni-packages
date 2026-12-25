<p align="center">
  <img src="docs/assets/agni-logo.png" alt="Agni logo" width="128">
</p>

# Agni Packages

First-party libraries and frameworks for the **Agni** programming language, licensed under MIT and published via the sparse Agni package registry at [`https://pkg.agnilang.org`](https://pkg.agnilang.org).

See the [changelog](CHANGELOG.md) for version changes and [release operations](docs/releases.md) for CI and registry publication.

Use `agni` for both packages and standalone source files. Run `agni check` in a package
or `agni check path/to/main.agni` for a file. The Syn, Weft, Validate and lockfile checks
select the executable via `--agni`, then `AGNI_BIN`, then `AGNI`, and finally `agni` on `PATH`.

## Packages

| Package | Docs | Description |
|---|---|---|
| **weft** | [`packages/weft/README.md`](packages/weft/README.md) | Batteries-included async HTTP/1.1, HTTP/2, HTTP/3, and WebSocket web framework (controllers, typed DTO binding, CORS/ops/auth middleware, OpenAPI, DI, health probes). |
| **warp** | [`packages/warp/README.md`](packages/warp/README.md) | Typed SQL toolkit, dialect-aware query builders, migrations, `Repo<T>`, `Traced<E>` telemetry, and transactions. |
| **knot** | [`packages/knot/README.md`](packages/knot/README.md) | Authentication & token library (JOSE/JWS/JWT sign & verify, `JwksCache`, OAuth2, OIDC). |
| **loom** | [`packages/loom/README.md`](packages/loom/README.md) | Dependency injection container, layered configuration binding (`std::toml`/`std::json`, native defaults, `SecretString`), and `HostBuilder` lifecycle/health probes. |
| **syn** | [`packages/syn/README.md`](packages/syn/README.md) | Cross-platform OS credential storage (Windows Credential Manager, Linux Secret Service via `libsecret` + `GCancellable`), read-only directory secret source, and wiped `SecretBytes`/`SecretString`. |
| **rhift** | [`packages/rhift/README.md`](packages/rhift/README.md) | Thin, zero-overhead GPU hardware abstraction layer (Direct3D 12, Vulkan 1.3, headless `Validated<Null>`), render graph, and C11 ABI (`rhift_capi`). |
| **veyl** | [`packages/veyl/README.md`](packages/veyl/README.md) | Native desktop and embedded UI engine (UIX declarative compiler, flexbox/grid layout, accessibility tree, text shaping, Rhift GPU renderer). |
| **validate** | [`packages/validate/README.md`](packages/validate/README.md) | Declarative `@validate::*` field/struct validation annotations and RFC 7807 Problem Details JSON formatting. |
| **sql-sqlite** | [`packages/sql-sqlite/README.md`](packages/sql-sqlite/README.md) | Embedded SQLite database driver implementing the `std::sql` connection/driver contract. |
| **sql-wire** | [`packages/sql-wire/README.md`](packages/sql-wire/README.md) | Pure-Agni wire-protocol SQL drivers for PostgreSQL, MySQL, and Microsoft SQL Server (sync & async). |
| **sql-odbc** | [`packages/sql-odbc/README.md`](packages/sql-odbc/README.md) | ODBC SQL driver bridge implementing `std::sql`. |
| **sql-table** | [`packages/sql-table/README.md`](packages/sql-table/README.md) | Tabular SQL result helpers and shared table types. |
| **jobs** | [`packages/jobs/README.md`](packages/jobs/README.md) | Cooperative worker pool and job scheduling utilities (shared by `rhift` and apps). |
| **quic** | [`packages/quic/README.md`](packages/quic/README.md) | QUIC transport engine and endpoint built over `ngtcp2` + `aws-lc`. |
| **http3** | [`packages/http3/README.md`](packages/http3/README.md) | RFC 9114 HTTP/3 multiplexed server and client with QPACK static-table compression over `quic`. |
| **http-conditional** | [`packages/http-conditional/README.md`](packages/http-conditional/README.md) | HTTP conditional request (`ETag`, `If-None-Match`, `If-Modified-Since`) evaluation helpers. |
| **smtp** | [`packages/smtp/README.md`](packages/smtp/README.md) | SMTP client (`STARTTLS`, `AUTH`) and RFC 5322 / MIME message builder. |
| **tally** | [`packages/tally/README.md`](packages/tally/README.md) | OpenTelemetry (OTLP/HTTP JSON) and Prometheus (`0.0.4`) telemetry exporters for `std::diag` metrics and tracing spans. |
| **spool** | [`packages/spool/README.md`](packages/spool/README.md) | Durable background job queue, retries with exponential backoff, cron schedules, stale-lease recovery, and dead-letter queue over `warp` / `std::sql`. |
| **redis** | [`packages/redis/README.md`](packages/redis/README.md) | Pure-Agni RESP2/RESP3 Redis client with TLS, typed commands, pipelining, transactions, Pub/Sub, and bounded connection pooling. |
| **s3** | [`packages/s3/README.md`](packages/s3/README.md) | AWS SigV4 S3 / Cloudflare R2 / MinIO object storage client (bucket & object ops, multipart uploads, presigned URLs, retries). |
| **cord** | [`packages/cord/README.md`](packages/cord/README.md) | CLI framework (subcommands, `@meta` typed arg parsing, auto-help, bash/zsh/fish/PowerShell completions) and `std::term` TUI widgets. |
| **yaml** | [`packages/yaml/README.md`](packages/yaml/README.md) | YAML 1.2 Core Schema parser, emitter, DOM `Value`, multi-document streams, anchors/aliases, and `@serial::*` typed `decode<T>`/`encode<T>`. |
| **skein** | [`packages/skein/README.md`](packages/skein/README.md) | Auto-escaped HTML and text template engine with inheritance (`extends`/`block`/`super()`), partials, filters, `std::meta` struct binding, and render limits. |
| **seam** | [`packages/seam/README.md`](packages/seam/README.md) | Cross-platform desktop application framework for Windows (D3D12/Vulkan) and Linux (Vulkan) built on `veyl` and `rhift` (unified `SeamApp`, routing, reactive state/undo, command palette, crash-safe settings, background task bridge, interactive UIX shell, headless testing). |

## Quickstart

Add any published package from [`https://pkg.agnilang.org`](https://pkg.agnilang.org) with `agni`:

~~~text
agni new my-app
cd my-app
agni add weft@0.10.2
agni check
agni test
agni build
~~~

Or reference a local checkout from this monorepo in `agni.toml`:

~~~toml
[dependencies]
syn = { path = "../agni-packages/packages/syn" }
~~~

Sibling path dependencies across `packages/` (for example `weft` -> `knot`, `loom`, `warp` -> `sql-sqlite`, `veyl` -> `rhift`) keep the monorepo layout self-contained for local development.

## History

Each package retains its full pre-monorepo commit history under `packages/<name>/`. See [`ROADMAP.md`](ROADMAP.md) for toolchain and package milestone tracking.

## License

MIT — see [LICENSE](LICENSE) and each package's `LICENSE` file. Third-party attributions are listed per package (for example [`packages/veyl/THIRD_PARTY_NOTICES.md`](packages/veyl/THIRD_PARTY_NOTICES.md)).
