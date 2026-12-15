# Opinionated-layer audit (2026-12-09)

Rule: compiler, std and first-party libs hold general building blocks; choices the app should own stay overridable or
move to a package / the app. Read-only audit; lead spot-checked signal slot, SQLite WAL default, SIGPIPE, fault env.
Already planned elsewhere (not repeated): std http framework code → weft (`packages/weft/docs/architecture/weft.md:36-44`);
`validate`, log rotation, `dylib/reload`, `jobs` → std-vocabulary.md §6 P1-P9; `table.agni` → warp (sql-split.md §6).
Not scheduled. No roadmap change without the user.

| where | what | sev | general alternative |
|---|---|---|---|
| cairn `std/os/signal.agni:64,124,144` | one process signal slot; 2nd `SignalListener` / `cancel_on` → `already_exists` (D1.4-1) | overridable | fan-out registry, N subscribers per signal; before weft D1 |
| cairn `std/http/server.agni:559` | transport 4xx always problem+json with internal detail, no hook | overridable | `Server.with_error_responder(..)`, default stays |
| cairn `std/http/h2.agni:1100,1136-1150` | process-wide h2 handler pool max(64, 8×CPU); `workers` is h1 only | overridable | `ServerLimits.h2_workers` or app-supplied pool; drop the global |
| cairn `std/http/h2.agni:1454-1456` | h2 MAX_CONCURRENT_STREAMS from h1 `max_requests_per_conn` | overridable | separate h2 stream / window fields |
| cairn `std/http/client.agni:40` | `MAX_POOL_CONNS = 64` fixed | overridable | `ClientConfig.max_pool_conns` |
| cairn `std/http/server.agni:2011` | body min-rate grace 5 s fixed | overridable (low) | `ServerLimits` field |
| cairn `std/http/static_files.agni:38-39` | buffer / stream cutoffs const | doc | fields on weft StaticConfig when moved |
| cairn `std/sql/pool.agni:77` vs `sqlite.agni:204-211` | Pool default `sqlite_wal: true` (persists in the db file) while `open_sqlite` default false; Pool can't take `SqliteOptions` | overridable | WAL off by default; `Pool.sqlite_with(path, SqliteOptions, PoolConfig)` |
| cairn `std/sql/conn.agni:627-640,1763-1769`, `value.agni:87-103` | `@Table` / `find` / `insert_many` ORM convention on core connection | move-out | reopen sql-split §6: mapping → warp; std keeps bulk-copy primitive |
| cairn `std/sql/async_sql/pg.agni:108`, `tds.agni:108` | cancel drain 5 s const | overridable (low) | per-conn config / ctx deadline |
| cairn `std/log/json_logger.agni:154,267-341` | only logger = fixed-key JSON, closed sink enum | move-out | planned vocab 2.6 `log::Handler`; weft D12 must take a Handler |
| cairn `runtime/args.c:38-40` | importing `std::io` ignores SIGPIPE process-wide, no opt-out | overridable | opt-out attr / manifest key (Rust `unix_sigpipe`) |
| cairn `src/crux.hpp:2808` | 1 MiB by-value type cap (E0002) for an assumed 8 MiB stack | overridable | derive from configured stack size |
| cairn `src/project_main.cpp:3656`, `project.cpp:2052,2067` | `tests/` + `examples/` dir names fixed | overridable (low) | `[test] dir` key |
| cairn `runtime/panic.c:584-592` | `CRUX_INTERNAL_RUNTIME_FAULT=try-alloc` read in release binaries | move-out | test builds only |
| cairn `runtime/panic.c:628-668`, spec `@runtime::allocate` | global heap = malloc; spec hook unimplemented | overridable | implement hook or document gap |
| weft.md:104 D1 | Host owns signal-driven shutdown | overridable | Host takes a Canceller; signal hookup opt-in |
| weft.md:106 D3 | fixed config chain json → env → args | overridable | `ConfigSource` iface; chain = default builder |
| weft.md:114 D11 | JWS check planned in std crypto | move-out | std = HMAC / sig primitives; JWS in knot |
| weft.md:115 D12 | fixed `/health` path; request log tied to JsonLogger | overridable | configurable path; `log::Handler` |
| rhift `src/hal/budgeted.agni:83-87` (+ profiled, traced) | memory budget / counters are process statics | overridable | per-device-wrapper state |
| rhift `src/hal/d3d12/state.agni:67-71` | descriptor heap sizes const | overridable | `DeviceDesc` fields |
| veyl `src/render/rhift_swapchain.agni:141,156` | 2 buffers + fifo fixed; sRGB fallback silently swaps format | overridable | `RendererConfig` present mode / count / strict format |
| veyl contract draft :105-110 vs `src/abi/types.agni:114-116` | promised per-app eval ceilings not wired | overridable | budget fields on `VeylAppDesc` |
| veyl `win32_host.agni:274-281`, `desktop_host.agni:236`, `rhift_resources.agni:81` | font, 16 MiB image cache, 10 s GPU wait const | overridable (low) | host / renderer config |
| syn.md:282,578 D2 | reverse-DNS lowercase namespace required | doc | note, or raw-name read escape |

Bug found on the side: veyl `src/abi/runtime.agni:728` `c_app_pump` ignores `timeout_ms`.

Top 5: (1) signal fan-out before weft D1; (2) http error-responder hook + drop h2 global pool; (3) SQLite pool WAL
default off + options; (4) reopen sql-split §6 (ORM mapping → warp); (5) weft D3 / D11 / D12 design fixes before build.
