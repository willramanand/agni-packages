# G1.0 — std vocabulary + API-shape audit

Status: plan. Scope: cairn `stdlib/std` (paths below relative to it). E1 = branch `weft/e1-std-server`
(worktree `C:/repos/cairn/.claude/worktrees/weft-e1`). Split = `docs/architecture/sql-split.md`.
Counts = grep hits: std / tests / packages.

## 1. Problem

Goal: Go/.NET-style batteries std, never forces route. Audit found:
- same concept → 2-4 std types (tokens, secrets, civil time, TLS config, url, wait outcome, interest)
- impls hard-wired, no std seam (compress, log sinks, http dialer, sqlite/odbc entry)
- naming/ctor drift
- app policy in std
Std not frozen → breaks OK when worth it. Split A2 about to *publish* several dup types → fix those first.

## 2. Approach

- Rule 1: one concept = one std type, home in lowest sensible module; others alias → delete.
- Rule 2: std owns interface; impls plug in (Rng, Reactor, Connect already do this; extend pattern).
- Rule 3: list naming drift, fix while touching; no module redesign.
- Rule 4: policy → package.
- Order: pre-split seam fixes (Phase 1) → runtime (2) → types/formats (3) → net/security (4) → sql follow-up (5).
- Each step = one session, build + touched tests + one new test per change.

## 3. Findings — rule 1 (shared vocabulary)

Break: H = >50 call sites or public pkg surface, M = 10-50, L = <10 / additive.

| ID | Concept | Sites (file:line) | Canonical type + home | Migration | Break | Lane |
|---|---|---|---|---|---|---|
| V1 | cancel/stop token | superseded → `docs/architecture/std-context.md` (§2 audit, §4 design, §8 migration rows) | `std::context::{Context, CancelSource, Canceller}`; `io::ErrorKind.cancelled` | see std-context.md | H | A |
| V2 | timeout/deadline shape | pub(std) `sql/control.agni:100 duration_ns`, 114 `set_timeout_ns`, 124 `set_sqlite_timeout_ns`, 57 `timeout_ns` (28 sites); `odbc.agni:543 query_timeout_secs: usize`; `conn.agni:249 set_busy_timeout_ms(i32)`; `sqlite.agni:580`, `:189 busy_timeout_ms`; `pool.agni:56 sqlite_busy_timeout_ms`; `h3.agni:104 alt_svc_value(max_age_secs: u64)`; `cookie.agni:272 max_age(i64)`; `async_tcp.agni:572 deadline: Instant?`; `net/wait.agni:590`; `quic/engine.agni:2650 next_timeout(): Instant?`; `mysql/conn.agni:204 connect_timeout: Duration?` vs pg 156 / tds login 148 `Duration` | relative = `Duration?` named `timeout`; absolute = `Instant?` named `deadline`; no raw-int time in pub API | *_ns 28; busy_ms ~8; timeout variants 68/17 | M | B |
| V3 | wait outcome | `os/wait.agni:13 WaitResult{signalled,timeout}`; `net/wait.agni:~38 WaitOutcome{ready,timed_out,interrupted}`; bool: wait_drained, wait_timeout, `tcp.agni:1301`, `udp.agni:1583 wait_readable` | `os::wait::WaitOutcome{ready,timed_out,interrupted}` | ~15 | M | A |
| V4 | IO interest | `net/wait.agni:26 enum Interest`; `task/poll.agni:19-21 READABLE/WRITABLE: u32`; `task.agni:135-137 SOCKET_*: u32` | `io::Interest` enum + `Flags<Interest>` (flags.agni) | ~20 | M | A |
| V5 | raw OS handle | `raw_socket(): usize` ×8: tcp 1137/1839, udp 956, unix 570/799, async_tcp 334/969, quic endpoint 610; `os/wait.agni:63/69 as_raw`; `fs::File` none | `os::AsRawHandle` iface (`raw_handle(): os::RawHandle`) | 10 | L | A |
| V6 | UUID | `sql/types.agni:669 Uuid` (parse 689 fails SqlError, to_text 740, no gen); `os/windows/com.agni:44 Guid` (ABI, keep) | `std::uuid::Uuid` + v4/v7 + `Parse` + `Guid` from/to | 78/24 | H | B (G1.3) |
| V7 | decimal | `sql/types.agni:437 Decimal` (parse fails SqlError) | `math::decimal::Decimal` + `Parse` | 87/60 | H | B (G1.3) |
| V8 | civil time | `sql/types.agni` Date 118, Time 206, Timestamp 322, pub(std) ZonedStamp 376 (offset_secs i32 379), parse_zoned 421; `time/system.agni` DateTime 294 (`utc_offset_secs: i32` 310), TimeParseError 456 | `time::{Date, TimeOfDay, LocalDateTime, UtcOffset}`; DateTime = offset form; sql keeps `pub type` aliases 1 phase | Timestamp 89/40/12 pkg | H | B (G1.3+G1.2) |
| V9 | HTTP date | pub(std) `http/message.agni:571 format_imf_fixdate`, 707 `http_date_now_string` (10 sites); `cookie.agni:279 expires(StringView)`; E1 `conditional.agni` has no date parse | `time::httpdate::{format, parse}` on SystemTime; `SetCookie.expires(SystemTime)`, `max_age(Duration)` | 10 + cookie ~6 | M | B |
| V10 | file mtime | `fs.agni:715-717 modified_sec: i64 / modified_nsec: u32` (`modified()` exists 721) | drop fields, keep `modified(): SystemTime` | 17 | M | B |
| V11 | secret bytes + wipe | `sql/wire/secret.agni:20 Secret` (eq via `crypto::constant_time_eq`); pkg `syn/src/secret.agni:32 SecretBytes`; `crypto/x25519.agni:68 Secret` = name clash (priv key); wipe twice: `crypto.agni:30 cleanse` (aws-lc, ~153) vs `memory/cleansing.agni:63 secure_zero` (3) | `memory::SecretBytes` (pure-cx constant-time eq, secure_zero on drop); one wipe = `memory::secure_zero`, `crypto::cleanse` forwards; x25519 → `StaticSecret` | Secret 113/33; syn ~all secret sites; x25519 ~10 | H | B (pre-A2) |
| V12 | TLS config dup | `net/tls.agni` Identity 484, Trust 811 (system/ca_pem/pinned), ServerConfig 858, ClientConfig 913; `net/quic/tls.agni` Identity 45, Trust 573 (**pinned only** → h3 client can't use CA/system trust), ServerConfig 585 (positional new), ClientConfig 622; users h3.agni:115/123/2480/2558 | `net::tls::*` only; quic takes `tls::ServerConfig/ClientConfig` | 5/24 | M | D |
| V13 | TLS session surface | `tls.agni:2140 protocol_version(): StringView` (enum `ProtocolVersion` 71 exists); pub(std) `without_hostname_check` 949, `without_cert_verify` 957, `new_sql` 1592, `connect_sql` 1621, `new_session_sql` 1643 | return enum; `_sql` fns → generic names (`ClientConfig.session_over(stream)`) before split publishes them | ~10 | L | D |
| V14 | SQL driver TLS config | pg `sslrootcert/sslcert/sslkey: String` paths pg/conn.agni:149-153; mysql `ssl_ca_pem/ssl_cert_pem: String?`, `ssl_key_pem: Secret?` mysql/conn.agni:188-194; tds same tds/login.agni:136-140 | each config field `tls: tls::ClientConfig?` (Trust + Identity) | per driver ~10 | M | D (split B) |
| V15 | crypto key naming + verify shape | `ecdsa.agni:74 P256PublicKey`, `rsa.agni:112 RsaPublicKey`, ed25519 `VerifyingKey/SigningKey`, x25519 `PublicKey/Secret`; ed25519.verify `fails Error`, `ecdsa.agni:398 verify_es256` + `rsa.agni:372 verify_pkcs1v15` → `bool fails Error`; private PEM parse rsa 131, ecdsa 214 | sign algs: `<mod>::VerifyingKey/SigningKey`; KEX: `PublicKey/StaticSecret`; verify = `fails Error.bad_signature` only; pub `from_pem` | ~40 | M | D |
| V16 | digest family | sha2/sha3/blake2/blake3/legacy share shape `new/update/reset/finish(): u8[N]` + `impl Write`, no iface; `hmac.agni:17 Algorithm` (used hkdf.agni:7, kdf 319); `rsa.agni:23 OaepHash`, 31 `RsaSigHash` (19); `hmac.agni:146 finish(out) fails`; Blake3 `finish_xof(&Self)` vs Shake `(&mut Self)` | `crypto::Digest` iface (`update`, `reset`, `output_len`, `finish_into(&mut Slice<u8>)`) + `crypto::HashAlg` enum shared by hmac/hkdf/pbkdf2/rsa; xof = `&mut Self` | ~60 | M | D |
| V17 | compressor | no codec iface; gzip.agni 239/246/251/258 one-shot only, `max_out: usize` not `Limits` (10/4); lz4 `Level` enum 24, `decompress(src,dst)` 220 **no limits**, Stream 243/389, Frame 650/911; zstd level i32, Encoder/Decoder 187/385, Frame 581/837; `compress::Limits.new()` error.agni:41 | `compress::{Encoder, Decoder}` iface (impl io::Write/Read) + `compress::Level` + `Limits` on every decode; streaming gzip/deflate | ~40 | M | C |
| V18 | byte source/sink off io traits | `PgCopyIn.write_data` 5029, `PgCopyOut.next_chunk(): ArrayList<u8>?` 5333; `tls.agni:1970/2018 TlsSession.read/write` no impl; `quic/engine.agni:2857/2749` (quic::Error); `http/message.agni:331 ChunkProducer`, 339 ResponseBody; `client.agni:98/191 body: ArrayList<u8>` (no stream); `router.agni:785 BodyStream`, `multipart.agni:1188` dup `read_chunk fails HttpError`; `async_tcp.agni:34/43 AsyncRead/AsyncWrite` live in net; ArrayList<u8> not io::Write | impl `io::Read/Write`; `io::{AsyncRead, AsyncWrite}`; drop `read_chunk` dups; client body `io::Read` option | ~50 | M | A (+D tls/quic) |
| V19 | URL + query pair | `net/url.agni:84 Url`, 19 UrlError, 71 QueryPair; `http/client.agni:224 ParsedUrl` + 330 parse_url (private), 102 `url: String`; `sql/wire/url.agni` Scheme 31, UrlError 50, Param 104, ConnParams 112, parse_url 371, parse_ado 575; `http/types.agni:677 Uri` (request-target, OK), 423 QueryParam | `net::url::{Url, QueryPair}`; client stores `Url`; sql url parse reuses `Url` for `scheme://`; ado stays | QueryParam\|QueryPair 54 | M | D |
| V20 | peer address as string | `http/message.agni:110 Request.remote_addr: String`; `http/events.agni:51 ServerEvent.remote_addr: String`; E1 `server.agni:454-469 emit_server_event(.., remote_addr: StringView, ..)` | `net::SocketAddr?` | ~25 | M | D |
| V21 | path as StringView | `pool.agni:391 Pool.sqlite(path: StringView)`; `json_logger.agni:299 to_rotating_file`; `unix.agni:84/96 UnixAddr`, 404 bind, 606/652 connect | `PathLike` (as `conn.agni:102`, fs, watch, dylib) | ~12 | L | standalone |
| V22 | private helper dups | hex_val ×8: http/types 430, json/reader 80, net/addr 354, net/url 125, regex 229, sql/types 674, sql/wire/url 201, pg/codec 1267; hex_nibble ×3: static_files 275, pg/conn 977, tds/login 320; icase ×7: client 244, h2 145, h3 153, compress 61, static_files 46, types.agni:15 (pub(std)), sql/wire/url 152 | `string::ascii::{hex_val, hex_digit}`; `StringView.eq_ignore_ascii_case` (string.agni:896) | icase 93; hex ~30 | none | standalone |
| V23 | error vocabulary | io cause kept: `compress/error.agni:11 io{error}`, crypto `entropy{error}`; kind-only: `TlsError.io_kind` tls.agni:138, `HttpErrorKind.io` types.agni:216, quic `ErrorKind.io`, `SqlErrorKind.io_error`; parse fails SqlError (Uuid/Decimal/Date); `client.agni:2328 Client.new() fails TlsError`; no `Parse` on addr.agni:160/436/627/789 (`parse<T: Text>`), Url, Uuid, Decimal, DateTime; SqlCause timeout/cancelled vs io::ErrorKind (no cancelled) | wrap full `io::Error` as cause everywhere; own parse error per type; `string::Parse` impls; `io::ErrorKind.cancelled` | ~40 | M | standalone/B |
| V24 | async result + erased op | `async_tcp.agni:26 AsyncIoResult<T>` (122/20); `async_tls.agni:75 AsyncTlsResult<T>` (11/8); `sql/async_sql.agni:143 AsyncOp<T>`, 183 `AsyncResultOp<T>` (106/21); `task/timer.agni:33 Sleep.poll → Poll<io::Error?>` | `Result<T, E>`; `task::BoxOp<T>` | ~290 | H | A |
| V25 | fallible / async iteration | Rows.next conn.agni:2251, SqliteRows 1433, OdbcRows 2024 (`Row? fails SqlError`); AsyncRows.next async_sql.agni:3230; `watch.agni:660 next(timeout)` sync vs 835 `changed()` async; SignalListener `next()` 308 async vs `wait()` 236 / `next_timeout` 217 / `try_next` 160 sync; json Reader.next 794; only json Members/Items impl iter::Iterator | `iter::TryIterator` (`next(): T? fails E`) + `task::Stream` (poll_next) | ~30 | M | A |
| V26 | logger | `log/json_logger.agni:251 enum LoggerSink{stderr,stdout,file}` closed; 183 RotatingSink; 267 JsonLogger; field string-only 60; Level 24; nothing in std imports log | `log::{Level, Record, Value, Handler}` iface; JsonLogger = one Handler | log tests + pkgs | M | A (G1.5) |
| V27 | allocator param | `fs.agni:373 read_file(path, allocator)` beside 385 `read_bytes(path)`; `command.agni:521 output(self, allocator)`; `SmallList.new_in` 82 dup `using` 97; `FrozenX.empty_in`; `utf16.agni:333 to_wide_nul(bytes, alloc)` | `using` default + `_in(.., alloc)` suffix form | ~10 | L | standalone |
| V28 | text out | `to_text` (sql types ×4) vs `to_string` (net/addr 214/614/727/927, bstr) vs `as_str` (×7) vs `format_rfc3339/format_iso_date`; `fmt::Describe` → StringView only | `fmt::Display` (write into buffer) + `to_string()` default; `as_str` only for borrowed views | ~20 | L | standalone |

OK, no change: quic ConnId/StreamId, ThreadId, TypeId (distinct); `hash::Hasher` (hash.agni:25, u64 table hash ≠ Digest); Guid ABI; http `Uri` (request-target ≠ Url); test.agni Bencher `*_ns` (C ABI).

## 4. Findings — rule 2 (std-owned entry points)

| ID | Area | Sites | Fix (std iface) | Migration | Break | Lane |
|---|---|---|---|---|---|---|
| E1 | sql sqlite/odbc | `conn.agni:95-125 open_sqlite*` ×5, 132 `connect_odbc`, 139 `connect_odbc_auto`; `pool.agni:391/400/407/417`; `conn.agni:15/29 *_DRIVER_TAG`; 64 `enum Backend{sqlite,odbc,wire}` | `SqliteConfig/OdbcConfig impl Connect` via split `Drivers`; delete Backend enum + tags | ~40 | H | split follow-up |
| E2 | compress | `http/compress.agni:18 CompressConfig` bools `enable_zstd/gzip/deflate`, hard imports 8-9 | `CompressConfig.codecs: ArrayList<own …>` over V17 iface | ~10 | M | C |
| E3 | log sinks | V26 | `log::Handler` | — | — | A |
| E4 | random | `random/os` `fill` panics; ed25519 `SigningKey.generate`, x25519 `generate` declare `fails`; no `OsRng impl Rng` (`rng.agni` iface good) | `random::OsRng impl Rng`; `try_fill fails`; generate takes `&mut R: Rng` | ~15 | M | D |
| E5 | http client transport | `client.agni:2291 Client`; 2452 direct `TcpStream.connect_host_timeout`; `tcp.agni:863 resolve_host` hard-wired | `net::Dialer` iface + `net::dns::Resolver` iface; Client.with_dialer | ~5 | L | D |
| E6 | decode seam | json `typed.agni:199/390 Decode/Encode`; `value.agni:969/1184 SqlDecode/SqlEncode`; `controller.agni:620 FromParam`, 163 Bindable; `string.agni:1103 Parse` | shared text seam = `Parse` + `fmt::Display` (V28); SqlDecode/FromParam blanket over it | ~10 | L | standalone |
| E7 | event loop | http/h3/quic loops on `task::poll::Poller` direct; async net/sql on `task::Reactor` (iface, good) | keep (open call OC11) | 0 | none | — |
| OK | — | `task::Reactor`, `random::Rng`, fs::watch `is_polling` (watch.agni:66), split `Connect` | — | — | — | — |

## 5. Findings — rule 3 (naming / ctor drift; list only)

| ID | Drift | Sites | Rule |
|---|---|---|---|
| N1 | open vs connect vs bare | `Connection.open_sqlite` vs `Pool.sqlite`; `connect_odbc` vs `Pool.odbc` | file/db = `open`, net = `connect` (dies with E1) |
| N2 | options ctor | `.default()` majority; `.new()`: lz4 FrameOptions, compress Limits, fs OpenOptions, json Options, WatchOptions; no zero-arg: PgConfig, CrashConfig, ScryptParams, ServerConfig | options = `.default()`; required-arg configs = `new(required..)` |
| N3 | builder vs positional | tls ServerConfig consuming `with_alpn` 882 / `with_min_version` 899; quic ServerConfig `new(identity, alpn)` 585; CompressConfig bool fields | consuming `with_*` (fixed by V12/E2) |
| N4 | fails type | Uuid/Decimal/Date parse → SqlError; `Client.new()` → TlsError; generate fails vs fill panics | V23/E4 |
| N5 | timeout twins | tcp `connect_timeout` 1578, `connect_addrs_timeout` 1592, `connect_host_timeout` 1602; unix 652/658; `SignalListener.next_timeout` 217; `ServiceStopToken.wait_timeout` | one fn, `timeout: Duration?` param (V2) |
| N6 | sync/async same name | Watcher `next` sync / `changed` async; SignalListener `next` async / `wait` sync | OC7 |
| N7 | stringly enums | `ClientResponse.http_version: String`; `TlsSession.protocol_version` StringView | `http::Version`, `tls::ProtocolVersion` |
| N8 | error type names | module `Error` (compress, crypto, json, quic, saslprep) vs prefixed (HttpError, TlsError, SqlError, DylibError, RegexError, UrlError ×2, HexError, Base64Error) | OC5 (leave) |
| N9 | ascii dup API | `string/ascii.agni:33 to_lower` free fn + 77 `u8.to_ascii_lowercase` | methods; free fns deprecate |
| N10 | config field naming | `MySqlConfig.connect_timeout: Duration?` vs pg/tds `Duration` | `Duration?` |
| N11 | misplaced type | `fs/debounce.agni:21 WatchEvent` | move to fs/watch |

## 6. Findings — rule 4 (policy in std)

| ID | Item | Why policy | Fix | Lane |
|---|---|---|---|---|
| P1 | `validate.agni` (607 ln) | only importer `http/controller.agni` (→ weft) | move with controller to weft (or `valid` pkg) | weft |
| P2 | log rotation `RotatingSink` json_logger.agni:183 | retention policy | package handler; std keeps stderr/stdout/file | A |
| P3 | `crash.agni` CrashConfig keep_last | retention | OC10 keep | — |
| P4 | `dylib/reload.agni` hot-reload | dev workflow | package | standalone |
| P5 | `sql::testing` FakeServer | test harness for wire drivers | moves with split per sql-split plan | split |
| P6 | `os::windows::service` | OS binding | OC8 keep; stop token → V1 | — |
| P7 | `jobs` | scheduling/retry policy candidate | verify scope at step 5.3; move if policy | standalone |
| P8 | `math/linalg` | domain lib | OC9 keep | — |
| P9 | `client.agni:43 RedirectPolicy` closed enum | forces route | add `custom{own Fn}` arm | D |
| ref | router b–f, controller, middleware, static_files (minus primitives), App.serve*, h3 serve(app) | already moving | per weft.md | weft |

## 7. Conflicts

| With | Item | Risk | Default action |
|---|---|---|---|
| E1 | `server.agni:454-469 ExchangeHandler.emit_server_event(self, kind, remote_addr: StringView, detail, status_code)` new pub iface (41 uses in server.agni, 1 router.agni) | V20/G1.5 later breaks fresh iface | **fix on branch pre-merge** (step 0): `emit_server_event(self, event: &ServerEvent)`; field type change lands in 4.6 |
| E1 | ShutdownToken moved to `server.agni:600` | V1 renames later | none now; 2.5 after E3 |
| E1 | `Service` iface (server.agni:479), h3 import h3.agni:22 | none | — |
| E1 | `conditional.agni` | needs http date parse later (V9) | 3.1 adds `time::httpdate::parse` |
| Split A2 | publishes `set_timeout_ns`, `duration_ns`, `ZonedStamp`, `parse_zoned`, `Secret`, `_sql` tls fns, `SqlCancel.of` | packages depend on dup types → second break | Phase 1 lands before A2: V2 sql seam, V11, V8, V6/V7, V13 renames, V1 type |
| Split B | driver configs (pg/mysql/tds) | V14 | do V14 inside split B steps, not after |
| Split C | sqlite/odbc still enum-dispatched | E1 | Phase 5 = new split follow-up (append to sql-split §15) |
| ROADMAP | G1.1 threading waits E3 + split | V1 type needed by A2 | OC2: land token *type* early; threading stays G1.1 |

## 8. File map

| Phase | New | Changed (main) |
|---|---|---|
| 0 | — | E1: `http/server.agni`, `router.agni`, `h2.agni`, `h3.agni` emit sites |
| 1 | `memory/secret.agni`, `time/civil.agni`, `uuid.agni`, `math/decimal.agni`, `context.agni` | `string/ascii.agni`, 15 helper-dup files, `sql/{types,control,conn,sqlite,pool,odbc}.agni`, `sql/wire/secret.agni`, `crypto/x25519.agni`, `crypto.agni`, `io.agni`, `os/windows/service.agni`, `net/addr.agni`, `net/url.agni`; pkg syn `secret.agni` |
| 2 | `io/async.agni`, `task/box_op.agni`, `iter/try.agni`, `log/handler.agni` | `net/async_tcp.agni`, `net/async_tls.agni`, `sql/async_sql.agni`, `net/wait.agni`, `os/wait.agni`, `task/poll.agni`, `task.agni`, `http/server.agni`, `log/json_logger.agni`, `net/tls.agni`, `fs/watch.agni`, `os/signal.agni` |
| 3 | `time/httpdate.agni`, `compress/codec.agni`, `fmt` Display | `fs.agni`, `http/{cookie,message,compress,h3,client}.agni`, `compress/{gzip,lz4,zstd,error}.agni`, alloc outliers |
| 4 | `net/dial.agni`, `net/dns` Resolver | `net/quic/tls.agni` (delete), `h3.agni`, `crypto/*`, `random/*`, `http/client.agni`, `sql/wire/url.agni`, `http/{message,events}.agni`, `unix.agni` |
| 5 | — | sqlite/odbc drivers, `sql/conn.agni`, `sql/pool.agni`; moves P1/P2/P4/P7 |

## 9. Steps

Cap 8/phase → 5 phases. Phase 0-1 = this doc's commit scope; 2-5 = follow-up phases, re-check sites at
phase start (counts drift).

### Phase 0 — E1 branch (before E1 merge)
0.1 [S] `emit_server_event(self, event: &ServerEvent)`; update 41+1 callers. Check: E1 http tests green.

### Phase 1 — pre-split seam (lane B, before split A2)
1.1 [S] V22: pub `string::ascii::{hex_val, hex_digit}`, replace 11 copies; icase copies → `eq_ignore_ascii_case`; delete pub(std) `eq_ascii_icase`. Check: http/json/net/sql/regex tests; gate `rg "fn hex_val" std` = 1.
1.2 [O] V11: `memory::SecretBytes` (move sql Secret, pure constant-time eq, secure_zero drop); `crypto::cleanse` → forwards; x25519 `StaticSecret`; syn re-exports std type. Check: drop-wipe test, eq len-mismatch + equal/unequal tests; syn tests. **Security review.**
1.3 [O] V8: `time::{Date, TimeOfDay, LocalDateTime, UtcOffset}`; DateTime offset → UtcOffset; ZonedStamp/parse_zoned → DateTime + `time::parse_rfc3339`; sql `pub type` aliases. Check: sql + time tests; round-trip test per type.
1.4 [S] V6/V7: `std::uuid::Uuid` (+v4 via Rng, v7 via SystemTime, Guid conv); `math::decimal::Decimal`; sql aliases. Check: RFC 9562 vectors; decimal parse tests.
1.5 [S] V2 sql: `QueryControl.set_timeout(Duration?)`, delete `*_ns`; `busy_timeout: Duration` (conn 249, sqlite 189/580, pool 56); N10 mysql. Check: sql tests; gate `rg "_ns\b|_ms\(" std/sql` = 0 pub.
1.6 [S] V23 parse: `Parse` impls Ipv4Addr/IpAddr/SocketAddr/Url/Uuid/Decimal/Date/DateTime, own error types; `io::ErrorKind.cancelled`. Check: one parse test per type.
1.7 [O] V1 type: `std::context::Cancel`; SqlCancel = wrapper (`of` stays pub(std)); ServiceStopToken built on it. No threading through APIs. Check: cross-thread cancel + wait(timeout) test. **Security review** (cross-thread).
1.8 [S] V13: rename `_sql` tls fns generic; `protocol_version()` → enum. Check: tls + sql tls tests.

### Phase 2 — runtime (lane A, after E1 merge; 2.5 after E3)
2.1 [O] V24: `io::{AsyncRead,AsyncWrite}`; AsyncIoResult/AsyncTlsResult → Result; `task::BoxOp`. Check: async tests; gate type names = 0.
2.2 [S] V3/V4: `io::Interest` + `Flags`; `os::wait::WaitOutcome`; bool waits → outcome. Check: wait/poll tests.
2.3 [S] V5: `os::AsRawHandle` on 8 sockets + WaitHandle + File. Check: build + 1 test.
2.4 [O] V25 + N6: `iter::TryIterator`, `task::Stream`; Rows/SqliteRows/OdbcRows/json Reader/Watcher/SignalListener conform. Check: for-loop test per type.
2.5 [O] V1 http: ShutdownToken → `context::Cancel` + `http::server::Drain`. Check: graceful-shutdown test.
2.6 [O] V26/P2: `log::Handler/Record/Value`; JsonLogger = handler; rotation → package. Check: golden JSON line test byte-identical to old output.
2.7 [S] V18: TlsSession/quic stream impl io traits; drop `read_chunk` dups; `ArrayList<u8> impl io::Write`. PgCopy* → package if split done. Check: io tests.

### Phase 3 — types + formats (lanes B/C)
3.1 [S] V9/V10: `time::httpdate`; cookie `expires(SystemTime)`, `max_age(Duration)`; alt_svc Duration; drop Metadata int fields. Check: RFC 9110 date vectors; fs tests.
3.2 [O] V17: `compress::{Encoder,Decoder,Level,Limits}`; streaming gzip/deflate; lz4 decompress limits. Check: round-trip + bomb test per codec (lz4 bomb test fails on old code). **Security review.**
3.3 [S] E2: CompressConfig codec list. Check: http compress tests.
3.4 [S] V27 + N2 + N9 + N11. Check: build + touched tests.
3.5 [O] V28 + N7: `fmt::Display`; `to_text` → `to_string`; `http::Version`. Check: tests.

### Phase 4 — net + security (lane D)
4.1 [O] V12: delete `quic/tls.agni` types; h3/quic take `net::tls` configs. Check: h3 tests + new h3-client CA-trust test (fails on old code). **Security review.**
4.2 [O] V16: `crypto::Digest` + `HashAlg`; hmac/hkdf/pbkdf2/rsa use it; xof `&mut`. Check: KAT vectors.
4.3 [O] V15 + E4: key names, verify shape, pub from_pem, `OsRng impl Rng`, `try_fill`. Check: crypto tests; fill-failure path test. **Security review.**
4.4 [O] V19: client on `Url`; one QueryPair; sql url reuse. Check: url fuzz corpus + client tests. **Security review** (untrusted parse).
4.5 [O] E5 + P9: `net::Dialer`, `dns::Resolver`, `RedirectPolicy.custom`. Check: client test with fake dialer.
4.6 [S] V20: remote_addr → `SocketAddr?`. Check: http tests.
4.7 [S] V21: PathLike params. Check: build + unix/pool tests.

### Phase 5 — sql follow-up + moves (after split C)
5.1 [O] E1: sqlite/odbc `impl Connect`; delete open_sqlite*/connect_odbc*/Pool.sqlite/odbc, tags, Backend. Check: sql tests via Drivers.
5.2 [O] P1/P4/P7 moves (verify jobs scope first). Check: packages build; std grep no importer.

V14 runs inside split B steps (not here).

## 10. Verification

- Per step: build + touched tests + listed new test; <5 min gate.
- Phase end: full std suite + packages build (weft, syn, sql pkgs) + grep gates (`AsyncIoResult`, `quic::tls::Trust`, `fn hex_val`, pub `_ns`) = 0.
- Regression guards shown failing on old code: lz4 bomb (3.2), h3 CA trust (4.1), golden log line (2.6).
- Format guards: golden JSON log line; sql wire tests unchanged.

## 11. Bump + security

- Format bump: **none**. No on-disk/wire format changes; JSON log line pinned by golden test (2.6).
- API: breaking std changes per phase → changelog entry; packages (syn, weft, sql pkgs) minor bump at the phase that breaks them (1.2 syn; 1.3-1.5 sql pkgs; 2.5/4.6 weft).
- Security review: 1.2 SecretBytes, 1.7 cross-thread cancel, 3.2 decompress limits, 4.1 TLS merge (quic trust widens), 4.3 random/keys, 4.4 url parse; plus the split's A2 review now covers the published SecretBytes/time/Url types.

## 12. Open calls (default taken)

| # | Call | Default |
|---|---|---|
| OC1 | rename DateTime → OffsetDateTime | keep `DateTime` |
| OC2 | land `context::Cancel` type before G1.1 | yes, type only (1.7) |
| OC3 | uuid home | `std::uuid` |
| OC4 | decimal home | `math::decimal` |
| OC5 | unify error type names | leave names; fix parse errors + io cause only |
| OC6 | `ArrayList<u8> impl io::Write` | yes |
| OC7 | sync/async on mixed types | sync = plain name; async = `_async` suffix (Watcher, SignalListener) |
| OC8 | `os::windows::service` in std | keep |
| OC9 | `math/linalg` in std | keep |
| OC10 | crash keep_last | keep |
| OC11 | server loops on Poller not Reactor | keep (own threads, perf) |
| OC12 | sign-key names | `VerifyingKey/SigningKey` |
| OC13 | verify shape | `fails` only, no bool |
| OC14 | carry full io::Error as cause | yes (TlsError.io_kind → io{error}) |
| OC15 | E1 emit_server_event fix pre-merge | yes (step 0.1) |
