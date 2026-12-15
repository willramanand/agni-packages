# G1.0 refresh + G1.1 `std::context`: one cancel + deadline type

Status: plan (2026-12-09). Scope: cairn `stdlib/std` (paths relative to it unless prefixed) on main @ 9b5689a8f (E1 merged).
Per-row detail for V1–V28: `docs/architecture/std-vocabulary.md` (refs re-checked on main: all still hold, except
`ShutdownToken`, which moved to `http/server.agni:585`). This doc adds consumer counts, new rows V29–V38 and the full G1.1 design.
Counts = grep hits (std / cairn tests / vortex-crux / veyl / rhift / syn). Builds, copies and bindings dirs are left out.

## 1. Problem

- Cancel/stop: 3 public tokens + 5 private wake mechanisms. Each module rolls its own → none compose. Example: a
  Windows service stop must be bridged to http shutdown by hand (`os/windows/service.agni:141-143` doc comment).
- Server loops find out about shutdown by **polling**: accept `wait_readable(50 ms)` (`http/server.agni:2638`, `:2792`),
  keep-alive peek 25 ms (`:675`), TLS 25 ms (`:1440`), monitor 1 ms (`:2293`, `:2463`), h3 25 ms
  (`http/h3.agni:1849`, `:2195`, `:2337`). Result → an idle server still wakes up ~20-40×/s and shutdown waits up to 50 ms.
- Timeouts come in 3 shapes (`deadline: Instant?` 93, `timeout: Duration` 75, raw ints) plus `_timeout` twin functions.
  Nothing can be cancelled across threads except sql.
- `io::ErrorKind` has no `cancelled` (`io/error.agni:9-54`). Http has only `timeout` (`http/types.agni:226`). Sql has both
  (`sql/error.agni:120-122`).
- Consumers hand-roll their own versions: vortex stop flags, veyl's own `Instant`/`DurationNs`/`Clock`, vortex logger,
  endian codecs, fnv hashes, user dirs.
- Language spec §12 has an open gate ("library representation of cancellation results"). This doc decides it for leaf IO.

## 2. Audit table (G1.0)

Lane per ROADMAP: A runtime, B types+time, C formats, D net+security, M = consumer migration (Order step 5), S = standalone.

| ID | Concept | std sites | Consumers (vx / veyl / rhift / syn) | Canonical type + home | Lane |
|---|---|---|---|---|---|
| V1 | cancel / stop token | `http/server.agni:585 ShutdownToken` (72/24+16 inline); `os/windows/service.agni:144 ServiceStopToken` (23/1); `sql/control.agni:256 SqlCancel` + `cancel_handle` ×12 defs, e.g. `sql/conn.agni:286` (75/27) | vx 22 stop flags: `vortex_server/src/http_tcp.agni:1658,1982,2145`, `console_listener.agni:118,271,305`, `kiln/src/render/session/windowed.agni:970 worker_cont` | `context::{Context, CancelSource, Canceller}` (§4) | A (G1.1); sql after split; vx in M |
| V2 | timeout shape | raw ints: `sql/control.agni:100,114,124` (`*_ns`), `sql/conn.agni:249` + `sql/sqlite.agni:580` (`set_busy_timeout_ms(i32)`), `sqlite.agni:189`, `pool.agni:56`, `http/h3.agni:108 max_age_secs: u64`, **new** `http/middleware.agni:82 max_age_secs: u64?`, `cookie.agni:272 max_age(i64)`; twins: `net/tcp.agni:1578,1592,1602`, `net/unix.agni:652,658`, `net/async_tcp.agni:719,736,803` | veyl → V30 | relative `timeout: Duration?`, absolute `deadline: Instant?`, per-operation → `ctx: &Context`; twins merge into `connect(&ctx, ..)` | B (ints), A (twins) |
| V3 | wait outcome | `os/wait.agni:14 WaitResult`, `net/wait.agni:36 WaitOutcome`; bool waits `net/tcp.agni:1301`, `net/udp.agni:1583`, `http/server.agni:628`, `service.agni:207` | rhift 5 | `os::wait::WaitOutcome{ready, timed_out, interrupted}` (+ `cancelled` arm) | A |
| V4 | IO interest | `net/wait.agni:26`, `task/poll.agni:19,21`, `task.agni:135,137` | 0 | `io::Interest` + `Flags` | A |
| V5 | raw OS handle | `raw_socket` ×8 (tcp 1137/1839, udp 956, unix 570/799, async_tcp 334/969, quic endpoint), `os/wait.agni:63,69` | rhift 57 (`as_raw`) | `os::AsRawHandle` | A |
| V6 | uuid | `sql/types.agni:669` (fails SqlError); `os/windows/com.agni:44 Guid` (ABI, keep) | veyl 40 / rhift 6 = COM Guid (keep) | `std::uuid::Uuid` | B (G1.3) |
| V7 | decimal | `sql/types.agni:437` | 0 | `math::decimal::Decimal` | B (G1.3) |
| V8 | civil time | `sql/types.agni:118,206,322,376`; `time/system.agni:294,310 utc_offset_secs: i32` | vx 9 + `kiln_core/src/core/log.agni:105 WallTime`, `:126-150 wall_time_*` | `time::{Date, TimeOfDay, LocalDateTime, UtcOffset}`, `DateTime` | B |
| V9 | http date | `http/message.agni:571,707`; `http/cookie.agni:272,279` | 0 | `time::httpdate::{format, parse}` | B |
| V10 | file mtime | `fs.agni:715,717` | vx 1 / veyl 4 | `Metadata.modified(): SystemTime` | B |
| V11 | secret bytes | `sql/wire/secret.agni:20`; `crypto/x25519.agni:68` (name clash); `crypto.agni:30` vs `memory/cleansing.agni:63` | syn 107 (`src/secret.agni:32 SecretBytes`) | `memory::SecretBytes`; one wipe fn | B (before split A2) |
| V12 | TLS config dup | `net/tls.agni:484,811,858,913` vs `net/quic/tls.agni:45,573,585,622` | vx 2 (`quic::Identity`) | `net::tls::*` | D |
| V13 | TLS session surface | `net/tls.agni:2140`, `949,957,1592,1621,1643` | 0 | enum return; generic names | D |
| V14 | sql driver TLS | `sql/pg/conn.agni:149-153`, `sql/mysql/conn.agni:188-194`, `sql/tds/login.agni:136-140` | 0 | `tls: tls::ClientConfig?` | D (split B) |
| V15 | keys / certs | `crypto/ecdsa.agni:74,398`, `crypto/rsa.agni:112,372`; no public cert type | vx: PEM via quic Identity | `<alg>::{VerifyingKey, SigningKey}`; G3.1 `x509::Certificate` = only cert type (tls, quic, sql) | D |
| V16 | digest family | `crypto/hmac.agni:17`, `crypto/rsa.agni:23,31` | 0 | `crypto::{Digest, HashAlg}` | D |
| V17 | compressor | gzip / lz4 / zstd, see vocab V17 | vx 8 | `compress::{Encoder, Decoder, Level, Limits}` | C |
| V18 | byte source / sink | `net/tls.agni:1970,2018`; `net/async_tcp.agni:34,43` (AsyncRead/Write live in net); BodyStream / multipart `read_chunk`; `ArrayList<u8>` not `io::Write`; `io/buffered.agni:61 ByteWriter` (vx 43 uses: canonical, keep) | vx uses std | `io::Read`/`Write` impls; `io::{AsyncRead, AsyncWrite}` | A (+D) |
| V19 | url / query | `net/url.agni:84`, `http/client.agni:224`, `sql/wire/url.agni:31-575` | 0 | `net::url::{Url, QueryPair}` | D |
| V20 | peer address as String | `http/message.agni:110`, `http/events.agni:51` | vx `SocketAddr` 293 (ok) | `net::SocketAddr?` | D |
| V21 | path as StringView | std 36 (`sql/pool.agni:391`, `log/json_logger.agni:299`, `net/unix.agni:84,96,404,606,652`) | vx 233 / veyl 14 / rhift 5 | `PathLike` / `PathView` | S + M |
| V22 | private helper dups | hex_val ×8, icase ×7 (vocab V22) | — | `string::ascii` | S |
| V23 | error vocabulary | 38 pub error types; kind-only io cause `net/tls.agni:138`, `http/types.agni:216`; no `cancelled` in io / http | syn 77 `io::ErrorKind` uses (check exhaustive matches) | full `io::Error` cause; `io::ErrorKind.cancelled`, `HttpErrorKind.cancelled` (G1.1) | A/B |
| V24 | async result | `net/async_tcp.agni:26`, `net/async_tls.agni:75`, `sql/async_sql.agni:143,183` | 0 | `Result<T, E>`; `task::BoxOp` | A |
| V25 | fallible / async iteration | Rows `sql/conn.agni:2251`; `fs/watch.agni:660,835`; `os/signal.agni:160,217,236,308` | vx 1 | `iter::TryIterator`, `task::Stream` | A |
| V26 | logger | `log/json_logger.agni:183,251,267` | vx own: `kiln_core/src/core/log.agni:78 LogLevel`, `:346 LogSink`, `vortex_server/src/perf_stats.agni:287 PerfLogSink`; **0 consumers import `std::log`** | `log::{Level, Record, Handler}` + G1.5 `diag` | A |
| V27 | allocator param | `fs.agni:373`, `process/command.agni:521`, SmallList | rhift `allocator.agni:40`, `gpu_alloc.agni:94` (GPU domain, keep) | `AllocRef`; `using` / `_in` | S |
| V28 | text out | `to_text` ×4 vs `to_string` | 0 | `fmt::Display` | S |
| V29 | interruptible wait (new) | `net/wait.agni:400 Interrupter`, `:416 Waiter`; `task/poll.agni:196 PollWaker`; `http/server.agni:2091 MonitorPark`; `sql/async_sql/driver.agni:335 AsyncWakeSlot`; `sql/control.agni:50 WireWakeFn` = 5 wake mechanisms | tests 10 | context hook slab (`task::Waker`) + `net::wait::wait(sock, interest, &ctx)` | A (G1.1) |
| V30 | monotonic clock (new) | `time/instant.agni:17`, `time/duration.agni:14`; no `Clock` interface | veyl own: `src/core/clock.agni` `Instant` (distinct u64), `DurationNs`, `Clock` :83, `FakeClock` :88 (32 sites) | `time::{Instant, Duration}` + new `time::Clock` iface + `time::ManualClock` | B (with G1.2) |
| V31 | binary cursor / endian (new) | `sql/wire/buf.agni:77-262 Reader`; `math.agni:57-157 {from,to}_{le,be}_bytes` | vx `vortex_proto/src/codec.agni:269 ByteWriterLE`, `:358 ByteReaderLE`, `kiln_core/src/util/bytes.agni:13-77`, `vortex_game/src/dev/vislog.agni:731`; endian fn defs vx 77 / veyl 10 / rhift 27 | `encoding::binary::{Reader (ref struct), Writer}`, `fails binary::Error`; sql wire reuses | C |
| V32 | non-crypto hash (new) | only `hash.agni:33 SipHash13`; private `http/conditional.agni:129 fnv1a_64`; no crc32 | fnv defs vx 10 (`kiln_core/src/util/hash.agni`) / veyl 4; veyl `bundle/format.agni:415 crc32_ieee` | `hash::{Fnv1a64 impl Hasher, crc32}` | C |
| V33 | user dirs (new) | `env.agni:194 temp_dir` only | vx 15 LOCALAPPDATA / XDG sites (`kiln_core/src/core/log.agni:251 default_log_dir`); veyl 2 | `env::{home_dir, config_dir, cache_dir, data_dir, state_dir}` | A |
| V34 | polling as cancel (new) | see §1 polls in `http/server.agni` / `http/h3.agni` | vx `vortex_server/src/http_tcp.agni:1448-1569` | hooks wake loops (§4.6) | A (G1.1 phase 3) |
| V35 | blocking waits with no cancel (new) | `sync/mpsc.agni:242 recv`, `process/child.agni:225 Child.wait`, `os/wait.agni:75,85`, `sync/mutex.agni:229` | vx 92 `recv` / `try_recv` | ctx forms (phase 5) | A (follow-up) |
| V36 | DNS cannot be cancelled (new) | `net/tcp.agni:863 resolve_host` (blocking getaddrinfo; `:1597` says so) | 0 | `net::dns::Resolver` takes `&Context` | D (G3.3) |
| V37 | deterministic RNG (new) | `random/rng.agni:6 Rng` | vx `vortex_worldgen/src/dungeon_planner.agni:56`, `open_world/decorators.agni:686`, `structure_gen.agni:953` | keep the algorithms (C++ parity), add `impl random::Rng` | M |
| V38 | app HTTP stack (new) | — | vx own admin HTTP server: `vortex_server/src/http_tcp.agni` (raw WSAPoll / poll) | `http::server::Server` + ctx | M |

OK, no change: `task::Context` (poll context; always written qualified: 149 std / 40 tests, 0 bare imports), `hash::Hasher`,
COM `Guid`, `io::ByteWriter`, `SocketAddr`, rhift GPU allocators, vx app clocks (`kiln/src/platform/clock.agni:21 FrameClock`).

## 3. Canonical types (summary)

| Concept | Type | Module | Phase / lane |
|---|---|---|---|
| cancel + deadline | `Context`, `CancelSource`, `Canceller`, `Reason`, `DoneHook`, `Done` | `std::context` | this doc |
| relative / absolute time | `Duration` / `Instant` (+ `Clock`) | `std::time` | B |
| wait result | `WaitOutcome` | `os::wait` | A |
| interest / raw handle | `io::Interest`, `os::AsRawHandle` | io / os | A |
| ids / numbers | `Uuid`, `Decimal`, `BigInt` | `uuid`, `math::decimal`, `math::big` | B / A |
| civil time | `Date`, `TimeOfDay`, `LocalDateTime`, `UtcOffset`, `DateTime` | `time` | B |
| secret | `SecretBytes` | `memory` | B |
| tls / cert / key | `tls::{Identity, Trust, ServerConfig, ClientConfig}`, `x509::Certificate`, `<alg>::{SigningKey, VerifyingKey}` | net / crypto | D |
| bytes | `io::{Read, Write, AsyncRead, AsyncWrite}`, `ByteWriter`, `encoding::binary` | io / encoding | A / C |
| url / addr / path | `net::url::Url`, `SocketAddr`, `PathLike` | net / path | D / S |
| errors | own error type per module, `io::Error` as cause, `io::ErrorKind.cancelled` | io | A |
| log / metrics | `log::Handler`, `diag::*` | log / diag | A (G1.5) |
| hash | `Hasher`, `Fnv1a64`, `crc32` | `hash` | C |
| dirs | `env::*_dir` | env | A |

## 4. `std::context` design (G1.1)

### 4.1 Model

- Go `context` + .NET `CancellationTokenSource` / `CancellationToken`. Read side `Context` (passed as `&Context`), write side `CancelSource`.
- Cancel is **permanent** (one-shot): no reset, no race on re-arm.
- Deadline lives in the `Context` *value*, not in shared state → narrowing (`with_timeout`) = 0 alloc and shares the parent's state.
- Rule R-ctx: every std op that **starts** blocking work takes `ctx: &Context` as its first non-self parameter (Go style).
  Language has no overloads / default params (spec 111) → no ctx/no-ctx twins; callers pass `&Context.none()`.
  `io::Read`/`Write` keep their signatures → a stream binds a ctx (`set_context`, §4.5).
- Intentionally left out (open calls): value bag, cancel cause.

### 4.2 API sketch (signatures only; bodies elided)

```agni
module std::context;

/// Why a context is done.
pub enum Reason impl Eq { cancelled, deadline_exceeded }
/// `.cancelled` → `io::ErrorKind.cancelled`; `.deadline_exceeded` → `io::ErrorKind.timed_out`.
pub fn Reason.to_io_error(self: Reason): io::Error

/// Read side; pass `&Context` to anything that blocks. Plain value: copies are free unless cancellable.
pub struct Context impl unsafe Share, unsafe Transfer {
    deadline: Instant?;
    state: AtomicShared<State>?;          // null = can never be cancelled
}
pub fn Context.none(): Context                                   // never done; 0 alloc
pub fn Context.timeout(span: Duration): Context                  // none() + deadline now + span
pub fn Context.with_timeout(self: &Self, span: Duration): Context    // min deadline; same state; 0 alloc
pub fn Context.with_deadline(self: &Self, at: Instant): Context
pub fn Context.clone(self: &Self): Context                       // refcount +1 only when cancellable
pub fn Context.deadline(self: &Self): Instant?
pub fn Context.remaining(self: &Self): Duration?                 // null = no deadline; zero once passed
pub fn Context.is_done(self: &Self): bool
pub fn Context.reason(self: &Self): Reason?
pub fn Context.check(self: &Self) fails io::Error                // cancelled / timed_out
pub fn Context.wait(self: &Self, timeout: Duration?): Reason?    // block thread until done / timeout
pub fn Context.on_done<F: FnOnce(Reason): void + Transfer>(self: &Self, f: F): DoneHook
pub fn Context.done(self: &Self): Done from self                 // async: task::Operation, Output = Reason

/// Owns one cancel scope. Drop = cancel + unlink from parent (Go `defer cancel()`).
pub struct CancelSource impl unsafe Share, unsafe Transfer { state: AtomicShared<State>; deadline: Instant?; }
pub fn CancelSource.new(): CancelSource                          // 1 alloc (State)
pub fn CancelSource.child_of(parent: &Context): CancelSource     // done when parent is; keeps parent deadline
pub fn CancelSource.context(self: &Self): Context
pub fn CancelSource.cancel(self: &Self)
pub fn CancelSource.canceller(self: &Self): Canceller
drop fn CancelSource(self: &mut CancelSource)

/// Cancel trigger for other threads (signal listener, service handler). Drop does nothing.
pub struct Canceller impl unsafe Share, unsafe Transfer { state: AtomicShared<State>; }
pub fn Canceller.cancel(self: &Self)
pub fn Canceller.clone(self: &Self): Canceller

/// One registration. Drop deregisters and returns only after a callback running on another thread has
/// finished (no call after drop, like task::Registration D1061). Same thread: no wait.
pub struct DoneHook { state: AtomicShared<State>?; slot: u32; gen: u32; }
pub fn DoneHook.detach(self: Self)                               // keep until fired / state freed
drop fn DoneHook(self: &mut DoneHook)

/// Async wait: cancel → waker in the hook slab; deadline → task::timer::sleep armed on first poll.
pub ref struct Done impl task::Operation { ctx: &Context; timer: timer::Sleep?; hook: DoneHook?; }

// std-internal seam (no alloc):
pub(std) unsafe fn Context.hook_raw(self: &Self, f: fn(usize), data: usize): DoneHook
pub(std) fn Context.hook_waker(self: &Self, w: task::Waker): DoneHook
pub(std) fn Context.wake_socket(self: &Self): usize? fails io::Error   // lazy; null when not cancellable
@target::os("windows")
pub(std) fn Context.wake_event(self: &Self): usize? fails io::Error    // lazy manual-reset event
```

Easy path (few lines):

```agni
let src = CancelSource.new();
let _sig = try signal::cancel_on([Signal.interrupt, Signal.terminate][..], src.canceller());
discard http::server::serve_with_drain(&app, &listener, &src.context(), Duration.from_secs(10));

let resp = try client.get(&Context.timeout(Duration.from_secs(5)), "https://example.com/");
```

### 4.3 State + thread-safety

- `State { done: Atomic<u8>; mu: Mutex<Hooks>; cv: Condvar; wake: WakeObjs (lazy); parent: (AtomicShared<State>, slot)? }`.
- `Hooks` = slab `{gen: u32, hook: Hook}` + free list + `running: (slot, ThreadId)?`.
  `enum Hook { waker{w: task::Waker}, raw{f: fn(usize), data: usize}, call{f: own FnOnce(Reason)}, child{s: AtomicShared<State>} }`.
- `cancel()`:
  1. `done.swap(1, .acq_rel)`; if it was already 1 → return.
  2. Lock → take the hooks → write the wake objects (if created) → `cv.notify_all` → unlock.
  3. Run the hooks outside the lock (the ServiceStopToken pattern, `os/windows/service.agni:173-195`).
     Children are cancelled through an iterative worklist (no recursion depth).
- `is_done()`: `state == null` → skip; else `done.load(.acquire)`; then `deadline <= Instant.now()` only if a deadline is set.
- Parent link: child `State` sits in the parent slab (strong ref); child holds parent + slot.
  The cycle is broken in `drop fn CancelSource` (always runs; `memory::forget` = documented leak).
- Hook generation counters → a stale `DoneHook` never removes a reused slot (no ABA).

### 4.4 Cost (perf budget; zero alloc on hot path)

| Op | `none()` | deadline only | cancellable |
|---|---|---|---|
| create | 0 alloc | 0 alloc + 1 clock read | 1 alloc (`CancelSource.new`, ~100 B) |
| pass `&Context` | 0 | 0 | 0 |
| clone | copy | copy | atomic inc |
| `is_done` | 1 branch | clock read (vDSO / QPC ~15-25 ns) | 1 acquire load (+ clock if deadline) |
| hook register + drop | inert hook | inert hook | mutex + slab slot (alloc only above high-water); `on_done(closure)` boxes 1 |
| blocking socket wait | plain call, as today | poll timeout = remaining | poll on 2 fds; wake fd created once per source |

Targets (step 1.1 bench): `is_done` on `none()` ≤ 1 ns and on cancellable ≤ 2 ns; `with_timeout` ≈ 1 clock read;
hook pair ≤ 60 ns uncontended. Http A/B (step 3.1) req/s and p99 within spread vs `crux-base`.

### 4.5 How blocking OS calls honour it

The wake object belongs to the `State`, is created lazily, and stays readable once cancelled (never drained). So any
number of threads can wait on one ctx, no thread-locals are needed (std has none), and cancelling costs 1 syscall.

| Wait kind | Linux | Windows | macOS (designed, cfg, untested) |
|---|---|---|---|
| socket readiness (connect, accept, keep-alive, sql wire) | `poll([sock, eventfd])` | `WSAPoll([sock, loopback UDP socket connected to itself])`; foreign senders dropped, keep `net/wait.agni:460` test | `poll([sock, pipe])` |
| in-flight stream read / write (`set_context`) | hook → `shutdown(fd, SHUT_RDWR)` | hook → `CancelIoEx((HANDLE)sock, null)` + `shutdown(SD_BOTH)` | `shutdown` |
| `WaitHandle` waits (process, service, timers) | eventfd in poll / epoll | `WaitForMultipleObjects([h, wake_event])` | kqueue `EVFILT_USER` |
| Poller loops (h1 shards, h3) | hook → `PollWaker.wake` | same (IOCP post) | same |
| async leaves | hook → `task::Waker.wake` | same | same |
| `Context.wait` | Condvar | Condvar | Condvar |
| DNS | check ctx before / after `getaddrinfo` | same now; G3.3: `GetAddrInfoExW` + `GetAddrInfoExCancel` | as Linux |

- Deadline → poll timeout = `remaining`, rounded up to whole ms (reuse `net/wait.agni remaining_ms`). Loop on spurious wakes.
- After a wake → `ctx.reason()` decides the outcome. A readable wake fd alone never counts as cancelled.
- Error kind: the op's own error type with kind `cancelled` / `timed_out` (io: new `.cancelled`; http: new `.cancelled`;
  sql: existing `cancelled` / `timeout`). This decides the spec §12 gate for leaf IO; task-scope (`tasks {}`) cancel stays M6.
- Stream binding: `TcpStream.set_context(&mut self, ctx: &Context) fails io::Error` / `clear_context()` stores the `DoneHook`
  inside the stream. `drop fn TcpStream` drops the hook before `closesocket`/`close`, and hook drop waits for a running
  callback → abort can never hit a reused fd. Ctx deadline on a bound stream is checked at op start and enforced through
  `min(read_timeout, remaining)` (pattern already in `http/client.agni:835`). An exact abort at the deadline needs the timer wheel (phase 5).

### 4.6 Relation to async, wakers, reactor

- `Done` = leaf op. Clones `cx.waker()` into the hook slab. Drop = deregister (matches D1061 "cancel = drop").
- Ctx-aware async leaves (`TcpConnectOp`) check `is_done()` before each poll, then register both the socket and `Done`.
  This replaces the leaf's own deadline timer (`net/async_tcp.agni:673-684`).
- `PollWaker` (`task/poll.agni:196`) gains `to_waker(): task::Waker`. Server shard loops register it once per loop, not per conn.
- Reactor interface unchanged in G1.1. Async deadlines keep 1 OS timer per `Done` with a deadline (`task/timer.agni:17`);
  a reactor timer wheel (http-perf §4.13 `task::wheel`) is phase 5, measured.

### 4.7 Threading order (net / http in the sweep; sql waits for the split)

1. `net::wait` over ctx. `Waiter` / `Interrupter` become pub(std) wrappers (sql A5 still uses them), deleted after the split.
2. tcp / unix `connect(&ctx, ..)` replaces 5 sync twins.
3. `TcpListener` / `UdpSocket.wait_readable(&ctx): WaitOutcome`; stream `set_context`.
4. `AsyncTcpStream.connect(&ctx, ..)` replaces 3 async twins.
5. http server h1 / h2: `serve*(.., ctx: &Context, ..)`; `ShutdownToken` → private `Drain` (`active_connections`
   has 0 users outside `http/server.agni`); `_with_shutdown` twins merge; `Exchange.context(): &Context from self`
   = server ctx + handler deadline.
6. router `App.serve*` (moves to weft later) + h3 (`http/h3.agni`, 13 token sites).
7. client: `send` / `get` / `post_*` take `&Context`; deadline = min(ctx, `total_timeout`); transport `set_context`.
8. delete `ShutdownToken` + gates.

Lanes B–D use `&Context` in new net signatures from the day phase 1 merges (dns, websocket dial, smtp dial). Before phase 2
they call old connects with `ctx.remaining()`.

## 5. File map

| Phase | New | Changed |
|---|---|---|
| 0 | — | agni-packages `docs/std-migration.md` §4, `docs/architecture/std-vocabulary.md` (V1 → this doc) |
| 1 | `context.agni`, `context/wake.agni`; `tests/std_os/context/{cancel_wait,hooks,async_done,net_wait}.agni`; `benchmarks/context/ctx_bench.agni` | `io/error.agni`, `net/wait.agni`, `task/poll.agni`, `os/windows/service.agni`, `os/signal.agni`, `tests/test_compiler.py`, `docs/manual/26-async.md`, `docs/std-index.md` (`scripts/gen_std_index.py`) |
| 2 | `tests/std_os/net/{connect_cancel,stream_abort}.agni` | `net/{tcp,unix,udp,async_tcp,wait}.agni`, tests using `connect_*_timeout` (17 tests + 3 inline) |
| 3 | `tests/std_os/http/shutdown_latency.agni`, client cancel test | `http/{server,router,h2,h3,client,types}.agni`, `http.agni`, 10 `tests/std_os/http/*` + 16 inline token uses, `benchmarks/http/crux/server.agni` |

## 6. Steps

Cap 8 per phase. 12 steps total → phases. Phase 0–1 = this doc's commit scope (must land before lanes fork);
phases 2–3 = follow-up phases in lane A (re-check sites at phase start).
`[S]` = builder-sonnet, `[O]` = builder (Opus). Check commands run from the cairn worktree.

### Phase 0
0.1 [S] Save this doc; replace std-migration §4 V1 row with §8 rows; vocab doc V1 row → pointer here.
    Check: `rg "std::context" docs/std-migration.md` ≥ 10 rows.

### Phase 1 — type (lane A, before fork)
1.1 [O] `context.agni`: Context, CancelSource, Canceller, Reason, DoneHook (gen, running handshake), Done skeleton;
    `io::ErrorKind.cancelled` (+ description). Check: `pytest tests/test_compiler.py -k context` →
    tests: deadline math, child cancel cascade (3 levels), source drop cancels + unlinks, hook drop deregisters, hook drop
    waits for a running callback (callback sleeps 50 ms on thread B), callback that drops its own hook (no deadlock),
    cross-thread `cancel` wakes `wait(null)` < 10 ms × 100 runs; `crux bench benchmarks/context` meets the §4.4 targets.
    **Security review** (unsafe Share / Transfer, callback lifetime).
1.2 [O] `context/wake.agni` lazy wake objects (Linux eventfd, Windows connected loopback UDP + manual-reset event, macOS
    pipe / kqueue behind cfg); `net::wait::wait(sock, interest, &ctx): WaitOutcome`; Waiter / Interrupter rebuilt on it,
    made pub(std). Check: `tests/std_os/net/wait.agni` + `wait_only.agni` green; new `net_wait.agni`: cancel wakes poll
    < 10 ms on Windows + Linux; foreign-sender datagram does not end the wait (old diagnostic test kept).
    **Security review** (wake socket).
1.3 [S] async: `Done.poll` (waker hook + deadline Sleep); `PollWaker.to_waker`. Check: `async_done.agni` under
    `OsReactor` + `LocalExecutor`: cancel from another thread readies `Done`; deadline readies it; dropping `Done`
    before cancel → no wake (counter stays 0).
1.4 [S] `os::windows::service`: `run_service` / `run_service_or_console` main fn takes `&Context`; ServiceStopToken
    deleted; `os::signal::cancel_on(signals, Canceller): SignalCancel fails io::Error`. Check:
    `pytest -k "windows_service_api or signal"` adapted; Linux SIGTERM-to-self cancels a ctx < 50 ms.

### Phase 2 — net threading (lane A)
2.1 [O] tcp / unix `connect(&ctx, ..)`, `connect_addrs(&ctx, ..)`, `connect_host(&ctx, ..)`, `UnixStream.connect(&ctx, ..)`;
    twins deleted; DNS checks ctx before / after. Check: `connect_cancel.agni`: cancel during connect to a blackhole
    address (firewall-dropped port, harness-made) returns `cancelled` < 50 ms; ctx deadline → `timed_out`; existing
    connect tests migrated, green.
2.2 [O] `wait_readable(&ctx): WaitOutcome` (tcp listener, udp); `TcpStream` / `UnixStream.set_context` / `clear_context`
    (shutdown on Linux; CancelIoEx + shutdown on Windows). Check: `stream_abort.agni`: thread A blocked in `read`,
    B cancels → A gets `cancelled` < 50 ms on both OSes, 100 runs; stream dropped while bound → no abort hits the reused
    fd (open 1000 sockets after drop, then cancel, all still usable). **Security review.**
2.3 [S] `AsyncTcpStream.connect(&ctx, ..)` (3 twins gone); `TcpConnectOp` uses ctx (`net/async_tcp.agni:560-690`).
    Check: async connect cancel + deadline tests; `pytest -k async_tcp`.

### Phase 3 — http threading (lane A)
3.1 [O] `http/server.agni` h1 / h2: ctx param, private `Drain`, accept + keep-alive + TLS + monitor waits woken by hooks
    (no 25 / 50 ms polls), `Exchange.context()`. Check: `tests/std_os/http/{h1_shards,server_raw,slowloris,tls_slowloris,
    h2_reset_drain,https_hardening}.agni` green; new `shutdown_latency.agni` (idle server, 20 runs, median < 5 ms; fails on
    old code ≥ 25 ms); idle wakeups over 10 s via harness ctx-switch count (old ≈ 200 → new ≤ 5); http A/B
    `python benchmarks/http/run.py --impls crux,crux-base --repeats 5` in quiet window, no regression beyond spread.
    **Security review** (net protocol, drain).
3.2 [O] router `App.serve*` + h3 (`ShutdownToken` → ctx; pump / demux wait woken via endpoint waker hook). Check:
    `h3_goaway`, `h3_shards`, `h3_limits`, `h3_trailers`, `h3_truncated` green; h3 shutdown latency < 10 ms.
3.3 [O] client: `send` / `get` / `post_bytes` / `post_json(&ctx, ..)`; `HttpErrorKind.cancelled`; transport `set_context`.
    Check: cancel mid-body vs slow test server → `cancelled` < 50 ms; `total_timeout` test still green; pooled conn after
    a cancelled request is not reused (closed). **Security review.**
3.4 [S] delete `ShutdownToken`, `http.agni` re-export, Waiter / Interrupter pub; migration rows → branch / main; regen
    std-index; manual. Check: gates `rg "ShutdownToken|ServiceStopToken|connect(_addrs|_host|_addr)?_timeout" stdlib tests docs/manual` = 0.

### Later (listed only)
- Phase 4 (sql-split doc): `SqlCancel` / `cancel_handle` → `Canceller` / `&Context`; `set_query_timeout` stays as default,
  ctx narrows it; `AsyncWakeSlot` / `WireWakeFn` → hooks; `Waiter` deleted.
- Phase 5: `Context.wake_event` (Windows manual-reset event) + macOS kqueue `EVFILT_USER` (moved from 1.2; first
  consumer `WaitHandle.wait(&ctx)`), `mpsc.recv(&ctx)`, `Child.wait(&ctx)`, `WaitHandle.wait(&ctx)`, `jobs` / `thread::Scope` cancel, reactor timer
  wheel for async + stream deadlines (A/B vs per-op OS timers).
- G3.3: cancellable DNS (Windows `GetAddrInfoExCancel`; Linux resolver over sockets).
- M: vx stop flags + `http_tcp.agni` (V1 / V38), veyl clock (V30), consumer rows V21 / V26 / V31–V33 / V37.

## 7. Verification

- Per step: build + touched tests + listed new test, < 5 min gate, Windows + Linux (macOS = cfg code, compile-checked only if a cross target exists).
- Regression guards that must fail on old code: shutdown latency (3.1), stream abort (2.2: old API absent → test written
  against old behaviour = read blocks until timeout), connect cancel (2.1).
- Perf: `crux bench benchmarks/context` (phase 1 numbers in the step commit body); http A/B + idle wakeups (3.1), quiet window only
  (ROADMAP: perf A/B serialized). Baseline = merge-base build (`crux-base`).
- Phase end: full std suite + packages build (syn, weft when it has src) + grep gates (3.4).

## 8. Migration rows (append to `docs/std-migration.md` §4; status planned)

| Old | New |
|---|---|
| `http::ShutdownToken.new/clone/shutdown/is_shutdown` | `context::CancelSource.new()`, `.canceller()`, `.cancel()`, `ctx.is_done()` |
| `ShutdownToken.active_connections/wait_drained` | removed (private `Drain`); `serve_with_drain` still returns `bool` |
| `serve*(server, listener, &tok)`, `serve_conn_with_shutdown`, `serve_h2_conn_with_shutdown`, `Server.serve*` | same names, `ctx: &Context` param; `_with_shutdown` twins merged into `serve_conn` / `serve_h2_conn` |
| `os::windows::ServiceStopToken` (`is_stopped/request_stop/wait/wait_timeout/on_stop`), `run_service(fn(&ServiceStopToken))` | `fn(&Context)`; `is_done / Canceller.cancel / wait(null) / wait(t) / on_done(f).detach()` |
| `net::wait::{Waiter, Interrupter}` | `net::wait::wait(sock, interest, &ctx)` + `CancelSource` |
| `TcpStream.connect_timeout/connect_addrs_timeout/connect_host_timeout`, `connect`, `connect_host` | `TcpStream.connect(&ctx, addr)`, `connect_addrs(&ctx, addrs)`, `connect_host(&ctx, host, port)`; timeout = `&Context.timeout(d)` |
| `UnixStream.connect(_addr)(_timeout)` | `UnixStream.connect(&ctx, path)`, `connect_addr(&ctx, &addr)` |
| `AsyncTcpStream.connect(_timeout/_addrs_timeout/_host_timeout)` | `AsyncTcpStream.connect(&ctx, ..)` / `connect_addrs` / `connect_host` |
| `TcpListener/UdpSocket.wait_readable(timeout): bool` | `wait_readable(&ctx): os::wait::WaitOutcome` |
| `http::Client.send/get/post_bytes/post_json(..)` | first param `ctx: &Context`; `total_timeout` kept (min with ctx) |
| exhaustive `match` on `io::ErrorKind` / `HttpErrorKind` | add `.cancelled` arm |
| `sql::SqlCancel`, `cancel_handle()` | `Canceller` / `&Context` (after split) |
| vx `running: AtomicShared<Atomic<bool>>`, veyl `core::clock::{Instant, DurationNs, Clock}` | `CancelSource` / `Context`; `time::{Instant, Duration, Clock}` (M) |

## 9. Format bump + security

- Format bump: **none**. No on-disk or wire format change; the wake socket is process-local.
- API: breaking std rows above, added in the same commit as each change (builder rule). Packages: syn untouched (no
  net / http); weft starts on ctx; sql packages pick it up in split phase.
- Security review at: 1.1 (unsafe Share, callback lifetime), 1.2 (wake socket accepts only self), 2.2 (abort vs fd
  reuse), 3.1 (server drain / DoS), 3.3 (client conn reuse after cancel).

## 10. Open calls (default taken)

| # | Call | Default |
|---|---|---|
| C1 | name `Context` vs `Cancel` / `Ctx` (vocab OC2 said `Cancel`) | `context::Context`; `task::Context` is always written qualified (0 bare imports) |
| C2 | name of the never-done context | `Context.none()` (not Go's `background()`) |
| C3 | ctx param on every starting op vs no-ctx convenience twins | explicit param, no twins (spec: no overloads / default params) |
| C4 | `CancelSource` drop cancels | yes (Go `defer cancel()`) |
| C5 | `DoneHook` linear vs drop | drop + `detach()` (spec 577: linear only for data-loss steps) |
| C6 | Go-style value bag | no; G1.5 passes spans explicitly |
| C7 | cancel cause (Go `WithCancelCause`) | no; `Reason` only |
| C8 | stream cancel: per-call ctx vs bound | `set_context` (keeps `io::Read`/`Write` as they are) |
| C9 | Windows abort mechanism | `CancelIoEx` + `shutdown`, gated by test 2.2; fallback = readiness-wait path |
| C10 | wake object per thread vs per source | per source, lazy, readable forever (no thread-locals in std) |
| C11 | `Waiter` / `Interrupter` fate | pub(std) until sql split, then delete |
| C12 | DNS cancel now vs G3.3 | G3.3 (lane D); ctx check before / after until then |
| C13 | async deadline: OS timer per op vs wheel | per op now (Windows cap ~63 pending per reactor, §11 1.3); wheel phase 5 lifts it, A/B |
| C14 | per-connection cancel for `Exchange.context()` | no (alloc per conn); server ctx + handler deadline |
| C15 | spec §12 cancellation-representation gate | leaf IO = `cancelled` / `timed_out` kind in the op's error; builder adds one line to spec; task scopes stay M6 |
| C16 | `packages/rhift`, `packages/veyl` differ from `C:/repos/rhift`, `C:/repos/veyl` | audit counted the standalone repos; user picks which copy is canonical before M |
| C17 | `Clock` param in context (testable deadlines) | no; context uses `Instant.now()`; `time::Clock` in lane B for app code |
| C18 | keep `std-vocabulary.md` | yes, as V1–V28 detail; this doc owns V1 / V2-twins / V29–V38 |

## 11. Implementation notes

### Step 1.1 (cairn branch `std/g1-context`, reviewed PASS)

Deviations from §4 / §6, all accepted in review:
- `Context` field is `due`, not `deadline`: fields + methods share one namespace (E0101 vs `deadline()`).
- No `unsafe Share / Transfer` on public types. Only internal `State` opts in; `Context`, `CancelSource`, `Canceller`,
  `DoneHook` infer theirs from it (pinned by a test that moves a `Context` clone + `DoneHook` into `thread::start`).
- Hooks fire on **cancel only**, never on a deadline passing alone. `on_done` on an already-done ctx (incl. passed
  deadline) runs inline with that reason; on an uncancellable ctx it returns an inert hook and drops `f` (Go `AfterFunc`
  on `Background`).
- `Reason.to_io_error`: cancelled → `.cancelled`, deadline_exceeded → `.timed_out`, code 0. No OS error maps to `cancelled`.
- `hook_raw` + `hook_waker` (pub(std)) landed in 1.1, not 1.2. `hook_raw` contract: drop waits for a running call,
  **except** a drop on the canceller thread from inside a hook; there `data` must outlive the call (1.2 builds on this).
- `Context.wait(null)` never returns null: on reaching `due` it returns `reason()` (review fix; guard = 40k near-deadline waits).
- `Done.poll`: first pending poll registers `hook_waker` → cancel wakes the task; deadline wake is still 1.3. Open for
  1.3: re-register when the executor polls with a different waker (`will_wake`).
- Unlink test measures process memory (slab not public); Windows + Linux, skipped on macOS.
- Std-os tests now get `CRUX_TEST_SCALE_PCT` (host load scale) so timing bounds scale; others ignore it.
- Bench (§4.4, median ns, Windows): is_done none 0.82 / cancellable 0.91 / +deadline 17.98 (≈ 1 clock read);
  with_timeout 19.55; clone 8.87; on_done + drop 60.91 (incl. closure box; slab path ≤ this); CancelSource new + drop 68.28.
- Known risks, documented: detached hook capturing a ctx on the same state leaks until cancel (only via `memory::forget`);
  slab never shrinks (bounded by peak live hooks); a callback blocking on the thread dropping its hook deadlocks.

### Step 1.2 (cairn branch `std/g1-context`)

- Landed: `context/wake.agni` lazy socket wake (Windows connected loopback UDP pair, `SO_EXCLUSIVEADDRUSE`; Linux
  eventfd; macOS pipe, compile-only); `net::wait::wait(sock, interest, &ctx)`; `os::wait::WaitOutcome`
  (`.interrupted` → `.cancelled`, migration row in `docs/std-migration.md` §4); Waiter / Interrupter `pub(std)` on
  `CancelSource`.
- **Deferred to phase 5:** `Context.wake_event` (Windows manual-reset event) and macOS kqueue `EVFILT_USER`. No 1.2
  consumer; first one is `WaitHandle.wait(&ctx)`.
- Cancel wake latency, 100 runs (bound 10 ms): Windows mean 138 µs / worst 286 µs; Linux (WSL) mean 30 µs / worst 91 µs.
  Lazy: 1000 idle scopes → 0 new fds / handles; 1000 waited → one each; dropped → 0 left (both OSes).
- Known gaps, documented in code: a failed one-shot Windows cancel send (WSAENOBUFS only) leaves a no-deadline wait
  blocked until its socket is ready; each consumed `Waiter` interrupt makes a new wake object (gone with the sql split).
  The Linux EINTR path is reviewed, not exercised by a test.
- Review round 3: tests create the wake object up front (`diagnostic_wake_signalled`) → no 1 ms race; a missing wake
  port on Windows fails instead of skipping. Send socket also bound to 127.0.0.1 with `SO_EXCLUSIVEADDRUSE`. macOS
  `posix_errno` reads `__error()`.
- **D1.2-7:** pub `net::wait::{DiagnosticWaiter, DiagnosticInterrupter}` (diag family, unstable) forward to the
  `pub(std)` Waiter so `tests/std_os/net/waiter.agni` can pin its guarantees (pending kept, merge, consume → re-block,
  flood = one, re-arm, orphan). Deleted with Waiter in the sql split (C11). Sql wire suites (batch_unit, mysql_conn,
  pg_copy_notify_unit, tds_conn, wire_fake) 5/5 with `CRUX_INTERNAL_VENDOR_ROOT=<main build>/vendor-stage`.

### Step 1.3 (cairn branch `std/g1-context`)

- Landed: `Done` wakes on cancel (waker hook, moved on `will_wake` change) and on the deadline (one `timer::Sleep` under
  an `OsReactor`); under a reactor it also watches the scope's wake object so `run_local` needs no polling slice;
  `PollWaker.to_waker`.
- **Known risk (review):** on Windows an `OsReactor` waits on at most 63 handles (`MAX_WAIT_HANDLES - 1`, `sys/windows.agni`
  `watch_handle`); each pending deadline wait (a `Done` with a deadline or a `timer::Sleep`) takes one. The 64th gets
  no deadline wake: `run_local` finishes it only on cancel; a polling executor still sees `reason()`. Each pending poll
  retries the timer (create + close an OS timer per poll while capped). Documented in the `Done` doc + manual 26-async.
  Linux: one timerfd each, bounded by the fd limit.
- **C13 requirement:** the phase-5 timer wheel must lift the per-reactor deadline-wait cap (many concurrent ctx deadlines
  share one OS timer); A/B the 64+ concurrent deadline case on Windows.
- **Measure in 2.3 / phase 5 A/B:** `Done.watch_cancel` drops and re-registers the wake-object watch on every pending poll
  (2 state-mutex locks, Windows `recvfrom` drain, epoll DEL+ADD / AFD cancel + IOCTL) and `Sleep` re-registers its timer
  per poll. 2.3 polls `Done` per socket event of a ctx-aware leaf, so this is per-I/O cost. If it matters, re-register
  only after the watch fired or the waker changed (needs a fired query on `Registration`, or a `Done`-owned wake flag).
  Also measure the Windows mixed path: a pending deadline `Done` holds a WaitHandle (timer) + a socket watch together →
  every blocking `OsReactor.wait` takes the RegisterWaitForSingleObject / UnregisterWaitEx path (was fast path 1).
- **Known risk (reactor-level, inherited from `timer::Sleep`):** once polled under an `OsReactor`, a `Done` dropped on
  another thread only queues the reactor release while its timer handle / last wake-object ref close at once; if the
  owner thread is blocked in `reactor.wait` then, Windows may wait on a closed (reusable) handle. Rule: drop a polled
  `Done` on its polling thread or while that reactor is not waiting. Code doc line + manual 26 rewrap + test docstring
  = phase-end nit batch. Real fix (deferred close via the reactor) → phase 5 with the wheel.

### Step 1.4 (Phase 1 end; cairn main `a1912cbde`, verifier PASS)

- Landed: `os::windows::service` main fn takes `&Context` (SCM stop/shutdown → `CancelSource.cancel` on the dispatcher
  thread, hooks run there); `ServiceStopToken` deleted (rg = 0). `os::signal::cancel_on(signals, canceller)` →
  `SignalCancel`: POSIX handler = atomics + one non-blocking self-pipe write; a `signal-cancel` watcher thread runs the
  cancel; drop restores the previous disposition and joins the watcher. Phase-end nit batch done.
- Cancel latency: Windows mean 92 / worst 146 µs; Linux ~25 / 42 µs (gate < 50 ms scaled).
- Decisions: **D1.4-1** `cancel_on` shares the single process signal slot with `SignalListener` (2nd → `already_exists`).
  **D1.4-2** Windows hangup-only set → inert `SignalCancel`. **D1.4-3** console mode fails `.os_error` if the hook
  cannot install (old code ran silently without it). **D1.4-4** later signals in the set are swallowed until drop;
  Windows: a Ctrl-C arriving while an earlier one is unconsumed goes to the default handler (force-quit; kept, same as
  `SignalListener`). **D1.4-5** one watcher thread per `cancel_on`; wait error → stop watching; drop blocks while an
  in-flight cancel's hooks run → never drop it from a hook of that scope (self-join). **D1.4-6** tests run with
  `CREATE_NO_WINDOW` on their own console.
- Review fix: the POSIX handler ignored the install mask (any of the 3 signals cancelled); now an atomic mask is checked in
  the handler, with a regression test (SIGINT ignored + `cancel_on([.hangup])` → raise SIGINT → scope not cancelled;
  fails on the old code). The stale-handler race the mask also closes is covered by review only, with no test (like
  the 1.2 EINTR note).
- Security review (9c1c07ecd..a1912cbde), fixed: POSIX handler vs uninstall fd-reuse race (busy counter + atomic swap of
  the write end, close after drain); Windows ctrl handler vs drop closed-handle race (`WIN_BUSY` drain); partial-install
  restore. Both races are covered by review only. Checked OK: wake Share/Transfer, Windows loopback wake pair (127.0.0.1,
  exclusive bind, connected), `drain_foreign` under lock, `SignalCancel` wake handle outlives the join. Accepted: lost
  wake on WSAENOBUFS; cross-thread `Done` drop (1.3, phase 5).
- Phase 1 gate: Windows 19/19 (vendor env); Linux 17 OK + 1 skip (Windows-only service). **Hardening debt:**
  `test_std_sql_pool_waiter_wakes` does not run on Linux: no Linux vendored sqlite (the recipe allow-list rejects
  `unlink` / `utimes`) → fix the vendor recipe in a follow-up.
- Carry (code nits, phase 2 end): `stdlib/std/os.agni:5` doc line is 136 cols; there is no test for the
  `run_service_or_console` `.os_error` path (hold a `SignalListener`, expect `.os_error`).

### Step 2.1 (cairn main `92c895f61`, reviewer PASS)

- Landed: `TcpStream.connect(&ctx, addr)` / `connect_addrs` / `connect_host`, `UnixStream.connect(&ctx, path)` /
  `connect_addr`; sync `_timeout` twins gone (async twins → 2.3). Non-blocking connect + `net::wait::wait(.writable,
  &ctx)` + `SO_ERROR`; `Context.none()` keeps the old blocking body.
- Cancel latency on a black-hole connect (x20): Windows mean 305 µs / worst 389 µs; Linux 70-82 / ≤ 161 µs. A 200 ms
  deadline → `timed_out` at 203 ms (Windows) / 200 ms (Linux).
- Decisions: **D2.1-1** `Context.never_done()` stays `pub(std)`; `none()` → plain blocking connect. **D2.1-2**
  `connect_addrs` gives each attempt a Go-style share (≥ 2 s, never past the deadline) and stops at once on cancel.
  **D2.1-3** tls `ClientContext.connect_tcp` passes `Context.none()` (ctx param later). **D2.1-4** grep gate covers method
  names; sql / http `connect_timeout` config fields stay. **D2.1-5** black hole = loopback listener with backlog 1
  filled by unaccepted connects. **D2.1-6** the unix backlog cancel case is skipped on Windows (WSAENOBUFS at once).
  **D2.1-7** a deadline error is kind `timed_out` with code 0 (was ETIMEDOUT / WSAETIMEDOUT). **D2.1-8**
  `resolve_host` stays ctx-less (G3.3). **D2.1-9** unix EAGAIN retry pauses 2 ms → cancel latency ≤ ~2 ms there.
- Known limits: `getaddrinfo` cannot be interrupted (ctx checked before + after DNS); WSAPoll before Windows 10 2004
  misses a failed connect.
- **Hardening debt (pre-existing, found here):** POSIX `SO_RCVTIMEO` read returns EAGAIN → `would_block` instead of
  `timed_out` (Linux `test_std_net_tcp` exit 49, `http_client` exit 61); Windows `test_std_net_unix` AF_UNIX EOF-read
  flake (WSAETIMEDOUT, ~4-7/60 runs, also on main). Linux sql tests need the Linux vendored sqlite (1.4 debt).
- Carry nit: `tests/std_os/net/connect_cancel.agni:304-308` comment, the localhost case may hit the `::1` attempt, not
  the black hole.

### Step 2.2 (cairn main `eb5be360a`, reviewer + verifier PASS)

- Landed: `TcpListener.wait_readable(&ctx)` / `UdpSocket.wait_readable(&ctx): os::wait::WaitOutcome` (callers in
  `http/server.agni`, `net/quic/endpoint.agni`, `sql/tds/browser.agni`, and `t3_tds_ntlm_fedauth_browser.agni` updated);
  `TcpStream` / `UnixStream.set_context(&ctx)` / `clear_context()` with heap-allocated `AtomicShared<StreamAbort>`
  (move-safe `hook_raw` pointer) and `clear_abort_hook()` dropping/joining `DoneHook` strictly before
  `wsa_closesocket` / `fd_handle` close; Windows `CancelIoEx` (`WSA_FLAG_OVERLAPPED`) + `shutdown(SD_BOTH)`;
  POSIX/macOS `shutdown(SHUT_RDWR)`; bound ctx deadline enforced via `min(timeout, remaining)` and `ctx.check()`.
- Fixed pre-existing POSIX `SO_RCVTIMEO` / `SO_SNDTIMEO` `EAGAIN`/`EWOULDBLOCK` -> `ErrorKind.timed_out` mapping
  (only when `!nonblocking && active_us != 0`, leaving non-blocking `.would_block` intact).
- Verified (`stream_abort.agni` + `verify_probe.agni`): TCP abort x100 mean 52 µs / worst 188 µs (Windows), mean 75 µs /
  worst 160 µs (Linux WSL); Unix abort 57 µs (Windows), 62 µs (Linux); 1000-socket fd-reuse after drop OK;
  `test_net_stream_abort` + 18 Windows net/caller tests PASS; 8 Linux WSL net tests PASS (`test_nc5_net_udp` blocked
  by missing Linux vendored `aws-lc`, 1.4 hardening debt); `--target macos-arm64 --emit-obj` 283 objects OK.
- Review nits (carry): `tests/std_os/net/stream_abort.agni:283,313` (`ms(0)` fallback and comment), optional checked-in
  blocked-write abort test (`peek`/`write` verified via scratch probe).

### Step 2.3 (Phase 2 end; cairn main `ba8bc5bca`, reviewer + verifier PASS)

- Landed: `AsyncTcpStream.connect(&ctx, addr)` / `connect_addrs(&ctx, addrs)` / `connect_host(&ctx, host, port)`
  returning non-borrowing `Operation` leaves (`AsyncConnectOp`, `AsyncConnectAddrsOp`, `AsyncConnectHostOp` —
  cloning `ctx` so callers can pass local/temporary narrowed contexts without E0209 frame borrows); all 3
  `_timeout` twins deleted (`rg` grep gate = 0). `TcpConnectOp` uses `ctx.reason()` + `context::Done` + socket
  registration (no per-op `timer::Sleep`), dropping `sock_reg` and `done` before `PendingConnect` closes its socket.
- Updated `std::sql::async_sql::{mysql,pg,tds}` and `tests/fixtures/sql_async/{tcp_1000_echo,tls_async}`.
- Closed all Phase 2 carry nits: `stdlib/std/os.agni:5` wrapped <= 98 cols; `run_service_or_console` `.os_error` test
  added while holding a `SignalListener`; `connect_cancel.agni` `::1` comment; `stream_abort.agni` `ms(1)` fallback & comment.
- Cancel latency (`async_connect_cancel.agni`, blackhole x20): Windows mean 660 µs / worst 963 µs (200 ms deadline ->
  `timed_out` at 200 ms); Linux WSL mean 110 µs / worst 125 µs (200 ms deadline -> 206 ms). Windows 7/7 (+1 live TDS
  skip), Linux WSL 10/10 PASS, `--target linux-x64` & `macos-arm64` `--emit-obj` 152 objects OK.

### Step 3.1 (cairn main `ec6e99e2a`, reviewer + verifier PASS)

- Landed: `http::server` h1/h2 threaded over `&Context`, private `Drain` + `ConnSlotGuard`, `Exchange.context(): &Context from self`; `_with_shutdown` twins merged into `serve_conn`/`serve_h2_conn`; `ShutdownToken` temporarily retained for `router`/`h3` until Step 3.2/3.4.
- Replaced idle 25/50/1 ms polls across accept, keep-alive, TLS handshake/read, shard monitor, and `H2PollerWait` with `listener.wait_readable(ctx)`, `wait_tcp_ready_or_cancel`, `Condvar`, `PollWaker.to_waker()`, and `H2AsyncDone.waker` (shard_drive expired-deadline drain guards `remaining()` with `!stopping` so graceful drain does not spin `poller.wait(..., 0)`).
- Verified: 23/23 Windows HTTP/h1/h2/h3/poller tests + unscaled `shutdown_latency.exe` (`CRUX_TEST_SCALE_PCT=100`) PASS; `--target windows-x64`/`linux-x64`/`macos-arm64` `cruxc check` PASS. Linux WSL runtime blocked by missing Linux vendor-stage/nghttp2 (1.4 hardening debt). Pending quiet-window `benchmarks/http/run.py` A/B vs `crux-base`.
- Review nits (carry): `serve_one_tls` (`server.agni:1593-1595`) dispatches sequential `serve_h2_conn` without `H2PollerWait`; intermediate commit `f4c4068b` fixed at `d06f68b9b`.

### Step 3.2 (cairn main `42ad27cc1`, reviewer + verifier PASS)

- Landed: `App.serve*` (`http/router.agni`) and all `http/h3.agni` server entry points (`serve*`, `serve_with_drain`,
  `serve_endpoint*`, `serve_handler*`) threaded over `ctx: &Context`; deleted temporary `ShutdownToken.context` /
  `*_with_token` bridges from `http/server.agni` (`ShutdownToken` type retained until Step 3.4).
- Replaced idle 25 ms polling in `http/h3.agni` (`h3_drive`, `serve_h3_pooled`, `serve_h3_sharded`) with
  `Endpoint.pump_with_limit` woken by `ctx.hook_waker(w.to_waker())`, `Endpoint.demux_ctx(&demux_ctx)` woken by
  `demux_cancel.cancel()` on final shard finish, and `seq_cst` Dekker handshake across `H3MonitorPark.sleeping`,
  `busy_since`, and `finished` under unconditional `park.cv.wait`. Client-side `H3Client` polls remain for Step 3.3.
- Verified: 22/22 Windows HTTP/h3/shutdown tests PASS; 27/27 `cruxc check` across `windows-x64`/`linux-x64`/`macos-arm64`
  PASS; direct `shutdown_latency.exe` at `CRUX_TEST_SCALE_PCT=100` and `300` PASS (idle h3 shutdown < 10 ms scaled,
  immediate-cancel Dekker, idle zero-wakeup CPU, expired-deadline drain no-spin). Linux WSL runtime blocked by missing
  Linux vendor-stage/ngtcp2 (1.4 hardening debt).

### Step 3.3 (cairn main `cad419ed6`, reviewer PASS)

- Landed: `http::Client.{send,get,post_bytes,post_json}` and `H3Client` entry points threaded over `ctx: &Context`;
  `HttpErrorKind.cancelled` added; transport streams bound via `set_context` / `clear_context`; effective deadline =
  `min(ctx.deadline, total_timeout)`; `H3Client` idle polling replaced with context-woken wait; cancelled or timed-out
  connections are closed and never returned to the pool (`clear_context()` called before returning healthy conns).
- Verified: 33/33 Windows HTTP/H3/`client_cancel` tests PASS; 33/33 `cruxc check` (`windows-x64`/`linux-x64`/`macos-arm64`)
  PASS; direct `client_cancel.exe` at `CRUX_TEST_SCALE_PCT=100` exit 0 (< 50 ms mid-body cancel, pre-cancel no-connect,
  pool non-reuse on cancel/timeout).

### Step 3.4 (Phase 3 end; cairn main `aa2e0e121`, reviewer PASS)

- Landed: deleted `ShutdownToken`, `ShutdownState`, `Drain.active_connections`, and `http` / `http::router` re-exports;
  migrated `test_std_os_windows_service_api` to `CancelSource`; updated `docs/manual/26-async.md`; regenerated
  `docs/std-index.md` via `scripts/gen_std_index.py`.
- Verified: grep gate (`ShutdownToken|ServiceStopToken|connect(_addrs|_host|_addr)_timeout|\.connect_timeout\(`) = 0;
  `gen_std_index.py --check` PASS; 15/15 cross-target `cruxc check` PASS; 26/26 Windows service/context/net/HTTP tests +
  post-rebase `test_http_client_cancel` / `test_http_shutdown_latency` / `test_std_os_windows_service_api` PASS.
