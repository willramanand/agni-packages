# std API migration log

Every std API change from the weft / sql split / std gap sweep work, with what replaces it. Consumers to migrate:
vortex-crux, ProjectThoth, veyl, rhift (and anything else on cairn std). Non-blocking: consumers migrate on their own
schedule.

Status: **planned** = designed, not built · **branch** = built on an unmerged branch · **main** = on cairn main
(no tag yet). Additive changes (new APIs, nothing to migrate) are not listed.

Rule for builders: any commit that removes / renames / changes a public std API adds a row here in the same change.

## 1. HTTP framework → `weft` package (weft M0, design `packages/weft/docs/architecture/weft.md` §2)

Add dep `weft = { path = ".../agni-packages/packages/weft" }` in `agni.toml`. Same names and signatures unless noted.

| Old | New | Status |
|---|---|---|
| `std::http::App`, `RouteTemplate`, `RouteMeta`, `Next`, `MiddlewareFn`, `PipelineStage`, `PipelineOutcome`, `ConfigError`, `ConfigErrorKind` | `weft::App`, `weft::RouteTemplate`, … (same names) | main (`87e8a2307`, E2/E3) |
| `std::http::RequestContext` | `weft::RequestContext` | main (`87e8a2307`, E2/E3) |
| `RequestContext` is a plain struct | now a `ref struct`: use as local / `&mut` param only; cannot store in a struct field, static, or boxed closure | main (E1) |
| `std::http::controller` (annotations `@controller::Get{..}` etc., `Json`, `Created`, `NoContent`, `HttpProblem`, `IntoResponse`, `ControllerGroup`, `register*`) | `weft::controller` (annotation form unchanged, `controller` now = `weft::controller`) | main (`87e8a2307`, E3) |
| `std::http::middleware::{CorsConfig, apply_cors, SecurityHeadersConfig, apply_security_headers}` | `weft::middleware::*` | main (`87e8a2307`, E3) |
| `std::http::static_files::{StaticConfig, StaticDir, StaticAssets}` | `weft::static_files::*` | main (`87e8a2307`, E3) |
| `std::http::static_files::mime_for_path` | `std::http::types::mime_for_path` (stays in std, re-exported from `std::http`) | main (`87e8a2307`, E3) |
| `App.serve*`, `try_serve*`, `serve_tls*`, `serve_tls_reloadable`, `serve_listener` | same methods on `weft::App` | main (`87e8a2307`, E3) |
| `std::http::h3::serve(app, …)`, `serve_with_drain`, `serve_endpoint*` taking `AtomicShared<App>` | `weft::h3::serve*` (same signatures); std h3 keeps closure-handler `serve_handler*` | main (`87e8a2307`, E3) |
| `std::http::ShutdownToken` | `std::http::server::ShutdownToken` (re-exported from `std::http`); later replaced by `std::context` (§4) | main (E1) |
| `std::http::is_valid_header_name` / `_value` were `pub(std)` | now `pub` (additive) | main (E1) |
| `ctx.body_was_read` (pub mutable field of `RequestContext`) | `ctx.body_was_read()` (read-only accessor; field gone) | main (E1) |
| `App.emit_server_event(kind, remote_addr, detail, status_code)` | `App.emit_server_event(&ServerEvent)` (build with `ServerEvent.of(..)`); same shape on `ExchangeHandler` / `Server` | main (E1) |

Low-level users with no framework: `std::http::server::Server.new(|ex: &mut Exchange| -> Response { .. })` gives the
transport (keep-alive, TLS, h2, limits, shutdown) without `App`.

## 2. SQL drivers → packages (design `docs/architecture/sql-split.md` §3.4a, §2)

Add deps as needed: `pg`, `mysql`, `mssql` (drivers), `sqlnative` (URL preset), `warp` (table helpers).

| Old | New | Status |
|---|---|---|
| `sql::Connection.connect_pg(&cfg)` / `connect_mysql` / `connect_tds` | `sql::Connection.connect(&cfg)` (config implements `sql::Connect`) | planned |
| `AsyncConnection.connect_pg/mysql/tds(&cfg)` | `sql::AsyncConnection.connect(&cfg)` | planned |
| `Pool.connect_mysql(&cfg, p)`, `Pool.connect_{pg,mysql,tds}_async(&cfg, p)` | `sql::Pool.connect(&cfg, p)` / `sql::Pool.connect_async(&cfg, p)` | planned |
| `conn.as_pg()` / `as_mysql()` / `as_tds()` | `conn.driver_mut<pg::PgConn>()` (`MySqlConn`, `TdsConn`) | planned |
| `Connection.connect(url)`, `AsyncConnection.connect(url)`, `Pool.connect(url, p)`, `Pool.connect_async(url, p)` | `Connection.connect_url(url, &sqlnative::drivers())` (+ async / pool forms) | planned |
| `std::sql::pg::X`, `std::sql::async_sql::pg` | `pg::X`, `pg::async_pg` | planned |
| `std::sql::mysql::X`, `std::sql::async_sql::mysql` | `mysql::X`, `mysql::async_mysql` | planned |
| `std::sql::tds::X`, `std::sql::async_sql::tds` (`TdsConn`, `TdsConfig` names kept) | `mssql::X`, `mssql::async_tds` | planned |
| `std::sql::table` (`select`, …) | `warp::table` / `warp::select` | planned |
| `@sql::Table`, `PrimaryKey`, `AutoIncrement`, `DenyExtraColumns`, `Connection.find`, `insert_many*` | unchanged (stay in std) | — |
| `net::tls::ClientContext.new_sql`, `connect_sql`, `new_session_sql` (were `pub(std)`) | `with_trust`, `connect_verify`, `new_session_verify` (pub) | planned |
| SQLite, ODBC, `Connection`/`Tx`/`Pool` core API | unchanged | — |

## 3. Std additions with no migration (FYI)

`memory::secure_zero`, `OpenOptions.regular_only`, `File.final_path`, `File.metadata`, `std::http::conditional`,
`std::http::server`, `std::encoding::{base32, pem, escape}` (`17719fe2d`), `std::encoding::csv` (`aeb5a7aee`), `std::encoding::toml` (`5646664c9`), `std::encoding::xml` (`0aa9ff22b`), `std::archive::{tar, zip}` + `std::hash::crc32` + `std::compress::gzip::raw_deflate_*` (`836d7249b`), `std::term` (`78f7ea2ef`), `std::uuid` + `std::math::decimal` + `random::OsRng impl Rng` (`1df480a1a`), `std::math::big` (`53e9f5712`), `std::diag` (`c3bec060b`), `std::time::{clock, civil, zone}` (`c1a1f298d`), `std::crypto::x509` (`b724568d2`), `std::net::dns` (`e8d6495a0`), `std::http::websocket` (`d546cf216`), `std::net::smtp` (`9c636dbd9`) — main. New modules from the gap sweep (G1–G4) land here as they ship.

## 4. Shared-vocabulary changes (G1.1 rows: design `docs/architecture/std-context.md` §8)

| Old | New | Status |
|---|---|---|
| `http::ShutdownToken.new/clone/shutdown/is_shutdown` | `context::CancelSource.new()`, `.canceller()`, `.cancel()`, `ctx.is_done()` | landed (cairn main `aa2e0e121`, steps 3.1–3.4; `ShutdownToken` deleted) |
| `ShutdownToken.active_connections/wait_drained` | removed (private `Drain`); `serve_with_drain` still returns `bool` | landed (cairn main `aa2e0e121`, steps 3.1–3.4; `ShutdownToken` deleted) |
| `serve*(server, listener, &tok)`, `serve_conn_with_shutdown`, `serve_h2_conn_with_shutdown`, `Server.serve*` | same names, `ctx: &Context` param; `_with_shutdown` twins merged into `serve_conn` / `serve_h2_conn` (`App.serve*` and `h3::serve*` too) | landed (cairn main `42ad27cc1`, steps 3.1–3.2) |
| `http::Exchange.into_parts(): (Request, BodySource)`, `Exchange.from_parts(req, body)` | `into_parts(): (Request, BodySource, Context)`; `from_parts(req, body, ctx: Context)` (pass `Context.none()` if none). Frameworks thread ctx into their request type (weft: `RequestContext.context()`, audit A2, done) | branch, rebased on main, pending merge (cairn `std/a0-ctx-duration-secret`, `3def52670`; head `3309d33a8`) |
| — | new (additive, same A0 branch): `service::run_service_with` / `run_service_or_console_with` (closure main that may borrow the host; fn-pointer forms delegate), `service::ServiceOptions` (`stop_wait_hint`, `preshutdown_timeout`) + `run_service_with_options` (STOP_PENDING checkpoints advance while the main drains; preshutdown accepted when set), `service::set_preshutdown_timeout`, `process::id()`, `std::os::systemd` (`notify`, `notify_ready/stopping/watchdog`, `watchdog_interval`) | branch (cairn `std/a0-ctx-duration-secret`, `3cf109366`, `5f547b081`, `29193118e`, `3309d33a8`) |
| `sys::posix` abstract unix datagram name of 107 bytes | sends (was refused as too long); past 107 fails `ENAMETOOLONG` (was `EINVAL`) | branch (cairn `std/a0-ctx-duration-secret`, `656fc37b7`) |
| `os::windows::ServiceStopToken` (`is_stopped/request_stop/wait/wait_timeout/on_stop`), `run_service(fn(&ServiceStopToken))` | `fn(&Context)`; `is_done / Canceller.cancel / wait(null) / wait(t) / on_done(f).detach()`. Console mode (`run_service_or_console`): fails `.os_error` while a `SignalListener` / `SignalCancel` is active (was: ran without the Ctrl-C hook); a Ctrl-C arriving while an earlier one is unconsumed goes to the default handler (force-quit) | landed (cairn main `a1912cbde`, step 1.4) |
| — | new `os::signal::cancel_on(signals, canceller): SignalCancel fails io::Error` (re-exported from `std::os`); shares the one process signal slot with `SignalListener` (2nd → `already_exists`) | landed (cairn main `a1912cbde`, step 1.4) |
| `net::wait::{Waiter, Interrupter}` | `net::wait::wait(sock, interest, &ctx)` + `CancelSource` (old types now `pub(std)`, sql only, gone at the split) | landed (cairn main, step 1.2) |
| `net::wait::WaitOutcome` (`ready / timed_out / interrupted`) | `os::wait::WaitOutcome` (`ready / timed_out / cancelled`), re-exported as `net::wait::WaitOutcome`; `.interrupted` → `.cancelled` | landed (cairn main, step 1.2) |
| `TcpStream.connect_timeout/connect_addrs_timeout/connect_host_timeout`, `connect`, `connect_host` | `TcpStream.connect(&ctx, addr)`, `connect_addrs(&ctx, addrs)`, `connect_host(&ctx, host, port)`; timeout = `&Context.timeout(d)`, no timeout = `&Context.none()`; deadline error is now kind `timed_out` code 0 (was the OS ETIMEDOUT / WSAETIMEDOUT code) | landed (cairn main `92c895f61`, step 2.1) |
| `UnixStream.connect(_addr)(_timeout)` | `UnixStream.connect(&ctx, path)`, `connect_addr(&ctx, &addr)` | landed (cairn main `92c895f61`, step 2.1) |
| `AsyncTcpStream.connect(_timeout/_addrs_timeout/_host_timeout)` | `AsyncTcpStream.connect(&ctx, ..)` / `connect_addrs` / `connect_host` | landed (cairn main `ba8bc5bca`, step 2.3) |
| `TcpListener/UdpSocket.wait_readable(timeout): bool` | `wait_readable(&ctx): os::wait::WaitOutcome` (`TcpStream`/`UnixStream` also gain `set_context(&ctx)` / `clear_context()`, additive) | landed (cairn main `eb5be360a`, step 2.2) |
| `http::Client.send/get/post_bytes/post_json(..)` | first param `ctx: &Context`; `total_timeout` kept (min with ctx); `H3Client` also takes `&Context` | landed (cairn main `cad419ed6`, step 3.3) |
| exhaustive `match` on `io::ErrorKind` / `HttpErrorKind` | add `.cancelled` arm | landed (cairn main `cad419ed6`, steps 1.1 / 3.3) |
| `sql::SqlCancel`, `cancel_handle()` | `Canceller` / `&Context` (after split) | planned (G1.1 `std::context`) |
| vx `running: AtomicShared<Atomic<bool>>`, veyl `core::clock::{Instant, DurationNs, Clock}` | `CancelSource` / `Context`; `time::{Instant, Duration, Clock}` (M) | planned (G1.1 `std::context`) |
| raw `*_ns` timeout ints (e.g. `sql` `set_timeout_ns`) | `time::Duration` | planned (G1.0) |
| `sql::types::Uuid` | `std::uuid::Uuid` (sql re-exports during transition; `Uuid.to_text` -> `Uuid.to_string()`) | landed (cairn main `1df480a1a`, G1.3) |
| `sql::types::Decimal` | `std::math::decimal::Decimal` | landed (cairn main `1df480a1a`, G1.3) |
| `sql` `Secret` | std `SecretBytes` (syn S17) | planned |

## 5. G1.0 audit changes (design `docs/architecture/std-vocabulary.md`; IDs = its rows; all planned)

| ID | Old | New |
|---|---|---|
| V1 | cancel / stop tokens | see §4 `std::context` rows (design `docs/architecture/std-context.md`) |
| V2/N5/N10 | `set_timeout_ns`, `*_timeout_ms(i32)`, `query_timeout_secs`, `max_age_secs: u64`, `connect_timeout` vs `connect_*_timeout` twins | `timeout: Duration?` (relative) / `deadline: Instant?` (absolute); one fn with `timeout` param |
| V3 | `os::wait::WaitResult`, bool-returning waits | `os::wait::WaitOutcome{ready, timed_out, cancelled}` |
| V4 | `net::wait::Interest`, `task::poll::READABLE/WRITABLE`, `task::SOCKET_*` u32 | `io::Interest` + `Flags<Interest>` |
| V5 | `raw_socket(): usize`, `WaitHandle.as_raw` | `os::AsRawHandle.raw_handle(): os::RawHandle` |
| V6 | `sql::Uuid` (parse fails SqlError) | `std::uuid::Uuid` (v4 / v7, own parse error) |
| V7 | `sql::Decimal` | `std::math::decimal::Decimal` |
| V8 | `sql::{Date, Time, Timestamp, ZonedStamp}`, `DateTime.utc_offset_secs: i32` | `time::{Date, TimeOfDay, LocalDateTime, UtcOffset}`, `DateTime` uses `UtcOffset` |
| V9 | `SetCookie.expires(StringView)`, `max_age(i64)`, `http_date_now_string` | `expires(SystemTime)`, `max_age(Duration)`, `time::httpdate::{format, parse}` |
| V10 | `Metadata.modified_sec / modified_nsec` | `Metadata.modified(): SystemTime` |
| V11 | `sql::wire::Secret`, `crypto::x25519::Secret`, `crypto::cleanse` | `memory::SecretBytes`, `x25519::StaticSecret`, `memory::secure_zero` |
| V12 | `net::quic::tls::{Identity, Trust, ServerConfig, ClientConfig}` | `net::tls::*` (h3 client gains CA / system trust) |
| V13 | `TlsSession.protocol_version(): StringView` | returns `tls::ProtocolVersion` |
| V14 | pg `sslrootcert/sslcert/sslkey` paths, mysql / mssql `ssl_*_pem` | `tls: tls::ClientConfig?` on each driver config |
| V15 | `P256PublicKey`, `RsaPublicKey`, `verify_* : bool fails` | `<alg>::VerifyingKey / SigningKey`; verify `fails Error.bad_signature` only; pub `from_pem` |
| V16 | `hmac::Algorithm`, `rsa::OaepHash`, `RsaSigHash`; Blake3 `finish_xof(&Self)` | `crypto::HashAlg`; `crypto::Digest` iface; xof takes `&mut Self` |
| V17/E2 | gzip one-shot `max_out: usize`; lz4 / zstd own level types; `CompressConfig.enable_*` bools | `compress::{Encoder, Decoder, Level, Limits}`; streaming gzip; `CompressConfig.codecs` list |
| V18 | `PgCopyOut.next_chunk`, `TlsSession.read/write`, `BodyStream` / multipart `read_chunk`, `net::async_tcp::{AsyncRead, AsyncWrite}` | `io::Read / Write` impls; `io::{AsyncRead, AsyncWrite}` |
| V19 | `http::client::ParsedUrl`, `QueryParam`, sql url `Param` | `net::url::{Url, QueryPair}` |
| V20 | `Request.remote_addr: String`, `ServerEvent.remote_addr: String` | `net::SocketAddr?` |
| V21 | `Pool.sqlite(StringView)`, `UnixAddr` / log file paths as `StringView` | `PathLike` |
| V23 | `TlsError.io_kind`, parse fns failing `SqlError` | full `io::Error` cause; per-type parse errors; `string::Parse` impls (addr, Url, Uuid, Decimal, DateTime) |
| V24 | `AsyncIoResult<T>`, `AsyncTlsResult<T>`, `sql::AsyncOp / AsyncResultOp` | `Result<T, E>`; `task::BoxOp<T>` |
| V25/N6 | ad-hoc `next()` on Rows / Watcher / SignalListener (sync vs async names mixed) | `iter::TryIterator`, `task::Stream`; async methods `_async` suffix |
| V26/P2 | `log::LoggerSink` enum, `RotatingSink` | `log::{Handler, Record, Value}`; rotation → package |
| V27/N2/N9/N11 | `read_file(path, alloc)`, `new_in`/`using` dups, options `.new()`, `ascii::to_lower` free fn, `fs::debounce::WatchEvent` | `using` default + `_in` suffix; options `.default()`; `u8` methods; `fs::watch::WatchEvent` |
| V28/N7 | `to_text()`, `ClientResponse.http_version: String` | `fmt::Display` + `to_string()`; `http::Version` |
| E1 | `Connection.open_sqlite*`, `connect_odbc*`, `Pool.sqlite / odbc` | `SqliteConfig` / `OdbcConfig` via `sql::Connection.connect(&cfg)` |
| E4 | `random::os::fill` (panics), `generate()` with hidden RNG | `random::OsRng impl Rng`, `try_fill fails`; `generate(&mut rng)` |
| E5/P9 | `Client` hard-wired TCP + DNS, closed `RedirectPolicy` | `net::Dialer`, `net::dns::Resolver`, `Client.with_dialer`, `RedirectPolicy.custom` |
| P1/P4/P7 | `std::validate`, `std::dylib::reload`, maybe `std::jobs` | packages (validate → weft) |

## 6. Behaviour changes (same API)

| API | Old behaviour | New behaviour | Status |
|---|---|---|---|
| `PathView.starts_with` / `strip_prefix` (and `Path` forms) on Windows-style paths | verbatim prefix ≠ plain prefix: `\\?\C:\a\b` does not start with `C:\a`, `\\?\UNC\srv\shr\x` not with `\\srv\shr` | verbatim drive / UNC prefix matches its plain form, both directions (drive letter case ignored); drive-relative `C:a` never matches `\\?\C:`; a verbatim server / share holding `/` never matches; a verbatim side holding `..` never matches the plain form (`normalize` leaves verbatim paths as they are, so `\\?\C:\root\..\x` must not pass a `C:\root` check); `Path` `==` stays bytewise. Check is lexical: containment = compare `fs::canonical` of both sides. Migrate: drop own `\\?\` stripping done only so containment checks pass (long `canonical` / `final_path` results come back verbatim) | branch (cairn `fix/path-verbatim-prefix-eq`) |
| Language / compiler: subslice views (`xs[..]`, `xs[a..b]`, `q.v[..]`, the `for (x in xs)` view) in the borrow checker | a read through a view did not count as a use of its base, so the base's loans could be dropped early. A copy read through the view then carried no loans, and the rest of the body went unchecked: `if let v = found` (non-`Copy` optional) in a `for` gave E9000 "unchecked resource copy", and real moves and overwrites after that point were accepted | a view borrows its base's root local like `&xs` does (D769 referents). Reads through it keep the base's loans live: overwriting a borrowed source while a view can still reach it → E0202; moving a value from before the loop out on each iteration → E0203; the `if let` case → E0205. A view of a field (`q.v[..]`) keeps the loans of the whole root local `q` live, `q.w`'s included, the same as `&q.v`. Migrate: code that compiled only because checking had stopped now reports real errors; fix those (`if let v = &found`, a fresh value per iteration, end the view before the overwrite) | branch (cairn `fix/f3-iflet-move-loop`) |
| `std::sql` TDS pool reuse (`TdsConn` / `AsyncTdsConn` via `Pool`) | pooled TDS connections kept prior session state (`#temp`, `LOCK_TIMEOUT`, `CONTEXT_INFO`, `SESSION_CONTEXT`, `USE db`), prepared statements, and NULL parameter type cache across borrowers | pool return sets `needs_reset`; the next `SQLBatch`/`RPC`/`TransactionManager` request sets `STATUS_RESETCONNECTION` on packet 0 only (`D-TR-1`: always on, no opt-out knob), resets mirrored `current_db`/`collation` to login values (using `effective_collation()` in reset-carrying RPCs), and drains `stmt_cache` + `null_type_cache` (`D-TR-2`: per-borrow statement re-prepare cost). Consumers should stop relying on leftover session-scoped state across pool borrows | main (`898cc170f`) |

## 7. C interop (CI.3, design cairn `docs/architecture/dylib-interop-gaps.md`)

| Change | Breaks | Migrate | Status |
|---|---|---|---|
| `std::dylib::DylibErrorKind` gains `abi_mismatch` (from `Library.require_abi`) | an exhaustive `match` on the kind without a `_` arm | add an `.abi_mismatch` arm (only `require_abi` produces it) | main (`d0ce360a1`) |
| `std::dylib::DylibError` gains `pub expected: u32` and `pub found: u32` (set for `abi_mismatch`, 0 otherwise) | a `DylibError { .. }` struct literal | add `expected: 0, found: 0`; hand-rolled ABI version checks can become `try lib.require_abi("x_abi_version", X_ABI)` | main (`d0ce360a1`) |
