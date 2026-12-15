# std::sql split: design

Status: draft for review (2026-12-08). Nothing moved. Precedent + rules: `packages/weft/docs/architecture/weft.md` §1-2.

## 1. Problem

`std::sql` = 71,083 lines (cairn `stdlib/std/sql*`). Two kinds mixed:
- **core + seam**: `Connection`/`Tx`/`Pool`/`Async*` API, value model, errors, cancel, SQLite, ODBC, driver seam.
- **vendor drivers**: PostgreSQL, MySQL, SQL Server wire protocols (46k lines) + one policy module (`table.agni`).

Goal: batteries-included std that never forces a route. Std holds the API and the seam; each driver is its own
first-party package (pick what you link, as in Go/.NET). Rules (user 2026-12-08): pure move, zero behaviour
change, nothing lost; user change = add dep + change imports. Small std primitives allowed.
**Hard limit (checked):** Crux has no extension methods. Spec `docs/Crux_Language_Spec.md:683`: "reopening a
foreign type elsewhere … extension methods is not supported". So 17 driver-named methods on std types can't
stay as methods → call-site rename (§3.4). Nothing else changes for users.

## 2. Split

| Home | Files | Lines |
|---|---|---|
| **std** core | sql.agni, dialect, control, error, types, value, conn, pool, async_sql, testing | 14,316 |
| **std** seam | wire/{driver,conn,transport,buf,url,cache,sqltext,boxed,secret}, async_sql/driver | 4,082 |
| **std** backends | sqlite (vendored, `sys::vendor`), odbc (`std::dylib`) | 4,663 |
| **pkg `pg`** | sql/pg/{auth,codec,conn,proto} 12,439 + async_sql/pg.agni 4,182 + `TcpSslExchangeOp` (async_sql/driver.agni:719-835, PG-only) | ~16.7k |
| **pkg `mysql`** | sql/mysql/{auth,codec,compress,conn,packet,proto} 9,312 + async_sql/mysql.agni 3,100 | 12,412 |
| **pkg `mssql`** | sql/tds/* (10 files) 13,830 + async_sql/tds.agni 4,307 | 18,137 |
| **pkg `sqlnative`** | URL dispatch (wire/conn.agni:25-57, async_sql.agni:1211-1236, pool.agni:465-612 url parts) + re-export of all 3 | ~0.3k |
| **pkg `warp`** | table.agni | 852 |

Std keeps 23,061 lines (32%). Module map: `std::sql::pg::X` → `pg::X`, `std::sql::async_sql::pg` → `pg::async_pg`.
Same for mysql. `std::sql::tds::X` → `mssql::X` (type names `TdsConn`/`TdsConfig` unchanged). `std::sql::table` → `warp::table`.
Each package `src/lib.agni` re-exports what `std/sql.agni` used to (`pg::PgConfig`, `warp::select`, …).
No driver imports another driver (checked: each driver imports only `std::*` + itself) → deps: pg/mysql/mssql/warp → std;
sqlnative → pg + mysql + mssql.

## 3. Coupling: every std→driver edge + its cut

### 3.1 Edge list (complete; `grep std::sql::(pg|mysql|tds)` outside drivers)
| Site | Edge |
|---|---|
| conn.agni:15-31 | imports PgConn/PgConfig/MySqlConn/MySqlConfig/TdsConn/TdsConfig/`*_DRIVER_TAG` |
| conn.agni:148-152 | `Connection.connect(url)` → `wire::connector_for_url` |
| conn.agni:161-230 | `connect_pg` / `as_pg` / `connect_mysql` / `as_mysql` / `connect_tds` / `as_tds` |
| wire/conn.agni:7-9, 25-57 | `connector_for_url`: scheme `postgres[ql]`/`mysql`/`sqlserver` → driver `connector_from_url` (76-81 `not_built` = dead code) |
| async_sql.agni:19-28, 1145-1236 | `AsyncConnection.connect(url)` (also takes the ADO `Server=…` string async-only; preserve), `connect_pg/mysql/tds`, `connect_for_pool_owned_async` |
| pool.agni:22-25, 429-612 | `Pool.connect(url)`, `connect_mysql`, `connect_{pg,mysql,tds}_async`, `connect_async(url)`, boxed thunks 444-469 |
| sql.agni:45-58 | facade re-exports of 14 driver types |

**No edge** in: `Backend` enum (conn.agni:64-69 = sqlite/odbc/`wire{WireConn}`; already erased), value, error, types,
control, dialect, pool's `PoolBackend` (pool.agni:118-127 erased), bulk insert (conn.agni:1866-1897 via
`WireDriver.bulk_copy_*`), testing. Not edges but kept: `error.agni:267 native_cause(.mysql/.mssql)` and `Dialect.postgres/mysql/mssql`.
Both stay because ODBC uses them (error.agni:341-370). `wire/url.agni:31-37 Scheme` is a closed enum naming the 3 servers.
It's grammar only (no dependency) → stays (follow-up F3).

### 3.2 Cuts (std primitives, behaviour-preserving)
- **Connection**: `from_wire` pub(std)→pub (conn.agni:155). New `pub fn Connection.wire_mut(): &mut WireConn?`.
- **Pool**: `from_connector` pub(std)→pub (pool.agni:615; == `connect_mysql` body 438-441, verified).
  New `pub interface AsyncConnect { fn connect(&Self): AsyncResultOp<AsyncConnection>; }` + erased `pub struct AsyncConnector`
  (= today's private `OpaqueAsyncConnector`, pool.agni:99-105, given a typed constructor). New
  `pub fn Pool.from_async_connector(ac, sync: WireConnector?, cfg): AsyncResultOp<Pool>` = first connect +
  `finish_boxed_async_pool`. Std's own typed/url async pools are rerouted through it first (phase A), so the moved code stays the same.
- **AsyncConnection**: `from_wire` private→pub (async_sql.agni:1141). `erase_op` / `into_result_op` (175, 204) → pub.
- **Downcast (security fix, required before publishing)**: today `as_pg` trusts `driver_ref().driver_tag() == 1`
  (wire/driver.agni:155, 466-471; async_sql/driver.agni:478-483). Once `WireDriver` is pub, any driver can return 1 → `as_pg`
  transmutes a foreign block to `PgConn` = memory unsafety from safe code. Cut: `WireConn.new<D>` /
  `AsyncWireConn.new<D>` record `reflect::type_id<D>()` (already used, driver.agni:703).
  `pub fn WireConn.downcast_mut<D: WireDriver>(): &mut D?` checks the stored id. `driver_tag` requirement stays (unused) → no conformer churn.
- **No registry**: Go-style `sql.Register` needs a global; Crux bans safe mutable globals (spec:1139). URL dispatch
  moves verbatim to `sqlnative` (which knows all 3). Same A6 profile as today (`connect(url)` linked all 3).

### 3.3 Package-side replacements (same bodies, moved)
`pg::connect(&cfg)` = conn.agni:161-164 · `pg::as_pg(&mut Connection)` = 167-176 via `downcast_mut` · `pg::connect_async(&cfg)`
= async_sql.agni:1191 · `pg::pool_async(&cfg, pcfg)` = pool.agni:530-548. Same for mysql (+ `mysql::pool` = pool.agni:438) and mssql.
`sqlnative::{connect, connect_async, pool, pool_async}(url…)` = conn.agni:148 / async_sql.agni:1186+1211 / pool.agni:429 / 591-612.
Order kept: sync connector parsed before first async connect (pool.agni:592).

### 3.4a Entry points: std interfaces, not package free fns (DECIDED 2026-12-08, supersedes §3.3 / §3.4 shape)

Free fns per package were a workaround for no-extension-methods. The right shape (.NET `DbConnection` /
`DbProviderFactory`, Go `driver.Connector` + `sql.OpenDB`): std owns the entry points, drivers implement std
interfaces. Same call shape for first-party and third-party drivers; one place to learn.

```agni
// std::sql
pub interface Connect      { fn connect(self: &Self): Connection fails SqlError; }
pub interface AsyncConnect { fn connect_async(self: &Self): AsyncResultOp<AsyncConnection>; }
pub fn Connection.connect<C: Connect>(cfg: &C): Connection fails SqlError
pub fn AsyncConnection.connect<C: AsyncConnect>(cfg: &C): AsyncResultOp<AsyncConnection>
pub fn Pool.connect<C: Connect + Share>(cfg: &C, pool: PoolConfig): Pool fails SqlError
pub fn Pool.connect_async<C: AsyncConnect + Connect + Share>(cfg: &C, pool: PoolConfig): AsyncResultOp<Pool>
pub fn Connection.driver_mut<D: WireDriver>(self: &mut Self): &mut D?       // TypeId-checked (§3.2)
pub struct Drivers  // explicit URL-scheme table, a value (no global); `Drivers.new().with(&pg::URL)...`
pub fn Connection.connect_url(url: StringView, drivers: &Drivers): Connection fails SqlError  (+ async / pool)

// user code
let conn = try sql::Connection.connect(&pg::PgConfig { host: "db", .. });
let pg = conn.driver_mut<pg::PgConn>();
let conn2 = try sql::Connection.connect_url(url, &sqlnative::drivers());
```

`PgConfig` / `MySqlConfig` / `TdsConfig` implement `Connect` + `AsyncConnect` in their packages. `Drivers` = F2
promoted into the split; `sqlnative` shrinks to a `drivers()` preset + re-exports. Exact generic bounds / `Drivers`
storage (`own Fn` per scheme) settled in A2; if the compiler blocks a bound, report it as a compiler gap, don't
fall back silently. Shared vocabulary rule: cancellation in these signatures uses `std::context` once G1.1 lands.

### 3.4 User rename table (17; mechanical, script in sqlnative README) — SUPERSEDED by §3.4a
New mapping: `connect_pg(&p)` / `connect_mysql` / `connect_tds` → `Connection.connect(&p)`; `as_pg()` →
`driver_mut<PgConn>()`; `connect(url)` → `connect_url(url, &sqlnative::drivers())`; pools likewise. Old table kept
for the migration script.
| old | new |
|---|---|
| `Connection.connect(url)` / `AsyncConnection.connect(url)` | `sqlnative::connect(url)` / `sqlnative::connect_async(url)` |
| `Pool.connect(url,c)` / `Pool.connect_async(url,c)` | `sqlnative::pool(url,c)` / `sqlnative::pool_async(url,c)` |
| `Connection.connect_pg(&p)` / `.as_pg()` | `pg::connect(&p)` / `pg::as_pg(&mut conn)` |
| `AsyncConnection.connect_pg(&p)` / `Pool.connect_pg_async(&p,c)` | `pg::connect_async(&p)` / `pg::pool_async(&p,c)` |
| `…_mysql` (5: connect, as, connect async, `Pool.connect_mysql`, pool async) | `mysql::{connect, as_mysql, connect_async, pool, pool_async}` |
| `…_tds` (4) | `mssql::{connect, as_tds, connect_async, pool_async}` |
Everything else (`PgConn` methods, `PgCopyIn`, `MySqlConfig`, `compress::enable_zstd`, `@sql::Table`…) = import change only.

## 4. Seam publication (Q2: can an outside package implement the drivers today? No: whole seam is pub(std))

Drivers use only `pub` std outside `std::sql` (crypto::{legacy,rsa,kdf,hmac,saslprep,sha2}, compress::{gzip,zstd},
net::{tcp,unix,wait,async_tcp,async_tls}, random::os, memory::{core,Cleansing}, reflect). They have no `std::sys` /
vendor / extern; mysql zlib/zstd go through public `std::compress`, AWS-LC through public `crypto` / `net::tls`. Exceptions → flip to `pub`:
- **net/tls.agni**: `ClientConfig.without_hostname_check` 949, `without_cert_verify` 957 (insecure knob, like Go's
  `InsecureSkipVerify`), `ClientContext.new_sql` 1592, `connect_sql` 1621, `new_session_sql` 1643.
  Open call (default): rename the 3 `_sql` fns to `with_trust` / `connect_verify` / `new_session_verify`. Std callers updated.
- **wire/driver.agni**: `WireArgs`(+len, bind_all), `BatchOp`, `BatchResult`, `WireDriver`, `WireConn`(+new, driver,
  driver_ref, downcast_mut), `WireConnect`, `WireConnector`(+new, connect), `WireStmt`, `WireRows`, `WireRowRef`(+methods), `read_row`.
- **wire/transport.agni** (17): `WireStream`, `StreamBox`, `Transport`(+of_stream, of_unix, read, write_some, flush, write_all,
  has_buffered_input), `UnixWireStream`.
- **async_sql/driver.agni** (~35 of 51): `AsyncStream`, `AsyncStreamBox`, `AsyncTransport`(+poll_*, clear_watches, read,
  has_buffered_input), `async_transport_into_tcp`, `AsyncWakeSlot`(+arm/disarm/was_cancelled), `async_wire_wake`,
  `AsyncDriver`, `AsyncWireConn`(+new/driver/driver_ref), `AsyncUnitBox`, `AsyncIoPair`, `AsyncIo{Recv,Send}{Op,Reply}`,
  `async_io_{recv,send}_into_io`. `TcpSslExchangeOp`/`TcpSslReply` move to pg (only user: pg.agni:41, 636).
- **value.agni**: `RowHeader`(+new, len, name) 699-723, `Row.with_header` 751, `Row.push_value` 759, `COL_*` 989-999,
  `ColReader` 1004, `typed_cell_value` 1075, `SqlCol.of_reader` 1116, `ParamSink` 1203, `IsolationLevel.sql_name` 68,
  `decode_row_take` 1930 (warp).
- **types.agni**: `ZonedStamp` 376, `parse_zoned` 421. **error.agni**: `SqlError.server` 382.
- **control.agni**: `QueryControl` 54 + `new`/`set_timeout_ns`/`timeout_limit_ns`/`cancel_was_sent`/`begin_wire_call`/`end_wire_call`,
  `WireWakeFn` 50, `duration_ns` 100, `SqlCancel.of` 265. SQLite/ODBC hooks stay pub(std).
- **Stay pub(std)**: `wire/boxed.agni` (`release_boxed(raw)` = safe fn freeing any pointer → unsound if public). mysql
  (packet.agni:18-22, 406-419) gets a private copy (43 lines, public `memory::core` only).
- **Driver-internal pub(std)** (pg 9, mysql 20, tds 7) → `pub(pkg)`. Items the umbrella calls (`connector_from_url` ×3,
  `MySqlConnector`) → `pub`.
~100 flips total. Open call (default std): transport / async-IO helpers could live in a shared `sqlwire` package instead.
Default std: FakeServer uses `Transport` (testing.agni:54, 347), and third-party drivers reuse them.

## 5. Facade `std/sql.agni`
Drop 45-58 (driver types) + 81-98 (table helpers). Keep the rest (errors, types, value incl. `Table`/`PrimaryKey`/
`AutoIncrement`/`DenyExtraColumns`, sqlite, odbc, `Async*`, `Connection`…, `Pool`…). Module doc 1-4 reworded
(no "native drivers"; point to packages).

## 6. table.agni → warp (Q5)
Deps: `conn::{Connection,SqlExecutor,Tx}`, `value::*`, `decode_row_take` (pub(std) → pub), `Dialect.quote_ident` (pub). No driver.
The annotations **stay in std**: `Table`/`PrimaryKey`/`AutoIncrement` are read by `Connection.find` (conn.agni:572-640) and
`insert_many` (conn.agni:1596-1781). `DenyExtraColumns` is read by `decode_row` (value.agni:1833, 2018). `@sql::Table` user code unchanged.
Open call (default move): warp leaves `Connection.find` / `insert_many*` in std. They're methods (no extension
methods), and `insert_many` is the bulk-COPY mechanism. Overlap `warp::find` vs `Connection.find` noted, not fixed.

## 7. SQLite + ODBC stay (Q6)
Both are wired into std, not just used by it: `Backend` arms in every Connection method (conn.agni:64-69, 249-405), `PoolBackend`
(pool.agni:118-121), control hooks (control.agni:22-31, 124-186, 236), causes (error.agni:178, 341). SQLite uses
`std::sys::vendor::sqlite` (sqlite.agni:37), which packages can't reach. Extracting = new erased seam + behaviour risk (in-place
binds conn.agni:451, `last_insert_rowid`, busy timeout). Neither forces a route: SQLite = always-there embedded DB
(Python-style battery), ODBC = OS-level generic access via `std::dylib`. Keep both.

## 8. Policy scan (Q7)
Only `table.agni` decides app shape (query-builder idiom). Rest = mechanism: pool (Go/ADO ship one), `PoolConfig.default`
(pool.agni:72-83, plain numbers), `SqlBatch`, `bind_named`, `escape_like`, `decode_row`, `insert_returning_id`, `FakeServer`
(like `std::memory::testing`). Nothing else moves.

## 9. Tests, benches, docs (Q4)
81 SQL tests in `tests/test_compiler.py` (55304-60667). All build with both frontends (cxx + agni). Live = needs
`tests/sql_servers/docker-compose.yml`, skips otherwise (`tests/sql_backends.py`).
| Home | Tests | Live |
|---|---|---|
| pg (10) | wire_pg_{proto,auth,codec,fuzz_seeds}, batch_unit, pg_copy_notify_unit, pg_link_size, pg_live_auth_and_tls, pg_live_driver, t3_pg_arrays_ranges | 3 |
| mysql (11) | mysql_{proto,auth,codec,conn,fuzz_seeds,compress,link_size,compress_link_size,live_auth,compress_live}, t3_mysql_batch_live | 3 |
| mssql (9) | tds_{proto,auth_tls,codec,conn,fuzz_seeds,live}, t3_tds_ntlm_fedauth_browser, async_tds, async_tds_live | 2 |
| sqlnative (12) | conformance_{pg,mysql,mariadb,tds}_native, conformance_native_skip, diff_{postgres,mysql,mssql}, batch_live, bulk_notify_live, async_pg_mysql, unix_url | 10 |
| warp (1 + parts) | dialect_golden (fixture `sql_dialect/` uses `table::`) + table parts of sqlite_and_table, prepared_cursor_pool_savepoint, encode_decode_ranges, decode_take_columns | 0 |
| std (38) | sqlite/odbc/FakeServer/core; split: link_size, async_link_size, wire_fake §11 (URL routing → sqlnative) | ODBC ones |
Non-live driver tests use in-process byte scripts / scripted TCP, not FakeServer. FakeServer: wire_fake, pool_lifecycle_and_recovery,
query_args_and_transaction_closure (stay). Fixtures `tests/fixtures/sql_wire/*` (31) + `fuzz/sql_{pg,mysql,tds}` import only `pub` driver
items → move with imports rewritten. `sql_conformance/{conformance,diff}.agni`: std copy keeps sqlite/ODBC paths. sqlnative copy
swaps `sql::Connection.connect`/`sql::Pool.connect` (conformance.agni:66, 79) for `sqlnative::*`. Assertions identical.
A6 link-size: std negative controls stay. Positive control rewritten (TLS via `std::net::tls`, since std can't reach drivers). Per-package
controls in packages. `tests/sql_servers/` + `sql_backends.py` + `scripts/sql_{servers,wire_tap}.py`: cairn keeps (ODBC conformance needs
containers). Copy to `packages/sqlnative/tests/servers/`. Benches: `benchmarks/sql_remote/` (native vs ODBC vs Go/Rust) → sqlnative. `benchmarks/sql/`
stays. Docs: `docs/architecture/sql-native-drivers.md` (369) → sqlnative. Cairn gets a short `sql-driver-seam.md` (§3-4 here + pointer).
`sql-design-review.md`/`sql-perf.md`: pointer lines. `docs/std-index.md` regen (`scripts/gen_std_index.py`). No `@example` in moved files.
Coordination: weft moves `prepared_cursor_pool_savepoint` too (weft.md:83) → one owner per step, rebase between.

## 10. Rollout (each step green alone; cairn work on a branch in a worktree)
Phase A: cairn, no public removal
- **A1 [O]** Baseline + downcast fix. Record full old pass list. TypeId in `WireConn`/`AsyncWireConn`, `downcast_mut`, as_* rewired.
  Probe test: user module defining `fn Connection.x` → error code recorded. `reflect::type_id` distinct across packages.
  Check: new guard (toy driver tag=1 → `as_pg` null; shown non-null on old code), pg_driver_live / mysql_conn / tds_conn green.
- **A2 [O]** Publish seam (§4) + new primitives (§3.2). Std async pools rerouted via `AsyncConnector`. TLS renames.
  Check: sql suite pass list unchanged; link-size A6 tests unchanged; `cruxc check` stdlib; std-index check. **Security review #1.**
- **A3 [O]** External-driver proof: test program outside std with toy `WireDriver` + `AsyncDriver` → `Connection.from_wire`,
  `Pool.from_connector`, `Pool.from_async_connector`, `downcast_mut`. Check: green both frontends.
Phase B: packages, against A-cairn
- **B1 [S]** Skeletons ×5 (`agni.toml`, `src/lib.agni`, README/ROADMAP/STATE) + runner (both frontends, skip-on-no-server, servers copy).
  Check: each builds; runner runs a trivial test.
- **B2 [S]** pg: copy + import rewrite (map §2) + pub(std)→pub(pkg)/pub + TcpSslExchangeOp + §3.3 fns. Port 10 tests + seeds. Check: 7 unit green, 3 live green with servers up.
- **B3 [S]** mysql: same + private boxed copy, 11 tests. **B4 [S]** mssql: same, 9 tests.
- **B5 [O]** sqlnative: dispatch moved verbatim, conformance/diff copies, 12 tests + split parts, link-size per package, bench.
  Check: native conformance green; link-size controls; `sql_remote` A/B vs cairn baseline within noise.
- **B6 [S]** warp: table.agni + facade + tests. Check: `sql_dialect/expected.txt` byte-identical.
Phase C: cairn removal
- **C1 [S]** Delete drivers, table.agni, 17 methods, `connector_for_url`, facade lines. Trim split tests, regen std-index.
  Check: cairn pass list = baseline − moved names; package suites green on C-cairn; counts add up. **Security review #2.**
- **C2 [S]** Docs (§9), agni-packages README table, migration table + rewrite script in sqlnative README. Check: test_doc_links, doc-examples-std green.

## 11. Format bump + security
No format bump: wire protocols, build cache, lock format untouched. API break = C1 only (std::sql driver names gone);
packages start 0.1.0. Security review #1 (A2): erased-ownership invariants now reachable from user code (WireConn / WireConnector /
StreamBox / AsyncWireConn take `D: … + Transfer`). Check: downcast id test, `boxed.agni` still pub(std), TLS knobs doc'd
"insecure" + test that default contexts still verify. Review #2 (C1): diff of pub surface (std + packages) = §4 list exactly.
Bounds unchanged (`MAX_URL_LEN`/`MAX_URL_PARAMS` url.agni:26-28, buf limits, fuzz seeds pass).

## 12. Verification
Step gates per §10. Done when: old pass list == union of new pass lists (cairn + 5 packages); live set run once with
`sql_servers.py up` (pg, mysql, mariadb, mssql); `sql_remote` bench within noise of pre-move (same machine, A/B); link-size
negatives hold per package; `agni check` clean on stdlib + packages.

## 13. Risks
- Call-site renames (17) break "imports only". Unavoidable (spec:683). Mitigation: rewrite script + table.
- Cross-package inlining / generics perf (hot `ColReader` paths now cross a package boundary) → A/B bench in B5; stop if regressed.
- Package runner must build both frontends, else coverage silently halves.
- Conformance program duplicated (2,043 lines) → drift until F1.
- Compose / certs duplicated in 2 repos → drift. Open call below.
- `reflect::type_id` uniqueness across separately built packages: assumed, probed in A1.
- Weft extraction touches the same test file and cairn branch → serialize C1 with weft step 3.

## 14. Open calls (default taken)
1. ~~Free fns in packages~~ → DECIDED: std interfaces + generic std entry points + `Drivers` value (§3.4a).
2. Umbrella name `sqlnative`; driver package `mssql` (module root) holding `Tds*` types.
3. TLS `_sql` fns renamed neutral (§4) vs kept.
4. Seam transport helpers in std (public) vs `sqlwire` package → std.
5. Move `table.agni` only; `Connection.find`/`insert_many` stay.
6. Servers compose copied into agni-packages vs referenced from cairn → copied.

## 15. Additive follow-ups (after C2)
- F1 `std::sql::testing::conformance`: conformance suite as a library run against any driver (dedupes §9 copy;
  third-party drivers prove parity).
- F2 explicit `SqlDrivers` value in std (`Connection.connect_using(url, &drivers)`, pool variants): URL dispatch for any
  driver, no globals; sqlnative becomes a preset.
- F3 `url::parse_url_any` (open scheme + caller default port) for non-built-in drivers.
- F4 `pg::pool` / `mssql::pool` sync typed pools (gap today: only `Pool.connect_mysql`, pool.agni:438).
- F5 Retire the `driver_tag` requirement once TypeId downcast is the only path.

## 16. File map
packages/{pg,mysql,mssql}/  agni.toml  src/lib.agni (facade + §3.3 fns)  src/<moved modules>  tests/  tests/fuzz/
packages/sqlnative/  src/lib.agni (url dispatch + re-exports)  tests/ (conformance, diff, servers/)  benchmarks/sql_remote/  docs/architecture/
packages/warp/  src/lib.agni  src/table.agni  tests/
cairn: stdlib/std/sql/** (cuts §3.2, flips §4), tests/test_compiler.py, docs/architecture/sql-driver-seam.md
