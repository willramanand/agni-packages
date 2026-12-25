# jobs

Scoped worker-pool and cooperative parallel job execution for Agni.

## Install

```sh
agni add jobs
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
jobs = "0.10.2"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import jobs;

fn main(): i32 {
    // Shared lazy-initialized pool (one worker per processor).
    let sum: i32 = jobs::scope(fn(s: &jobs::Scope): i32 {
        let h1 = s.start(fn(): i32 {
            return 20;
        });
        let h2 = s.start(fn(): i32 {
            return 22;
        });
        return (move h1).join() + (move h2).join();
    });
    if (sum != 42) {
        return 1;
    }

    // Private pool (0 workers is valid: waiting threads run queued jobs).
    let pool = jobs::Pool::new(2);
    let result: i32 = pool.scope(fn(s: &jobs::Scope): i32 {
        let h = s.start(fn(): i32 {
            return 7 * 6;
        });
        return (move h).join();
    });
    return if (result == 42) { 0 } else { 1 };
}
```

## Features

- **Scoped execution**: `jobs::scope` and `Pool.scope` wait for all jobs started inside the scope before returning; borrows captured by jobs are checked under the compiler's scope rules.
- **Cooperative waiting**: `Handle.join` and scope exit execute queued jobs on the waiting thread while waiting, allowing nested scopes and zero-worker pools to make progress without stalling on queue capacity.
- **Shared or private pools**: `jobs::scope` uses a lazy-initialized shared pool (`available_parallelism` workers); `Pool::new(n)` creates a private pool whose workers stop and join on drop.
- **Async integration**: `Handle<R>` implements `task::Operation` via `.poll(cx)`. Dropping a handle detaches it while the enclosing scope still waits for completion and drops an unclaimed result.

## Common Patterns

| Symbol | Purpose |
|---|---|
| `jobs::scope<R, F>(f)` | Runs `f(&Scope)` on the shared lazy pool and waits for spawned jobs |
| `jobs::Pool::new(workers: usize): Pool` | Creates a private pool (`0` runs work cooperatively on waiters) |
| `Pool.workers(): usize` | Returns the configured worker count |
| `Pool.scope<R, F>(f)` | Runs `f(&Scope)` on this pool and waits for spawned jobs |
| `Scope.start(closure): Handle<R>` | Queues a job on the enclosing scope |
| `Handle.join(): R` | Waits (cooperatively helping) and returns `R` |

## Scope & Caller Responsibilities

`jobs` is intended for short CPU-bound parallel fan-out using a single mutex-protected shared queue. Callers are responsible for avoiding long-blocking I/O or FFI calls inside pool jobs (use dedicated `std::thread` threads instead), bounding submitted job count and memory usage, ensuring job closures do not deadlock on external locks or channels, and handling allocation or OS thread creation failures (which currently abort/panic).

## License

MIT — see [LICENSE](LICENSE).
