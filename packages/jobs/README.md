# jobs

Scoped worker-pool and structured parallel job execution for Agni.

`jobs::scope` and `Pool.scope` guarantee that every job spawned inside a scope finishes before the scope returns, enabling safe borrowing of outer stack data under compiler-checked scope rules. Waiting threads (`Handle.join` or scope exit) cooperatively execute queued jobs while waiting, preventing deadlocks even with nested scopes or zero-worker pools.

Use `jobs` for short CPU-bound parallel fan-out (graphics command recording, layout, parsing, hashing). For long-blocking I/O or FFI calls, prefer dedicated OS threads (`std::thread`).

## Installation

From your project directory, install from the Agni registry.

```sh
agni add jobs
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
jobs = "0.3.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
jobs = { path = "../agni-packages/packages/jobs" }
```

## Quick Start

```agni
module main;

import jobs;

fn main(): i32 {
    // Shared lazy-initialized pool (one worker per processor)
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

    // Private pool with an explicit worker count (0 is valid: caller runs jobs cooperatively)
    let pool = jobs::Pool.new(2);
    let result: i32 = pool.scope(fn(s: &jobs::Scope): i32 {
        let h = s.start(fn(): i32 {
            return 7 * 6;
        });
        return (move h).join();
    });
    return if (result == 42) { 0 } else { 1 };
}
```

## API Quick Reference

| Symbol | Purpose |
|---|---|
| `jobs::scope<R, F>(f)` | Runs `f(&Scope)` on the shared lazy pool (`available_parallelism` workers) and waits for all spawned jobs |
| `jobs::Pool` | Private thread pool (`impl Share`); stops and joins all workers on drop |
| `Pool.new(workers: usize): Pool` | Creates a pool with `workers` background threads (`0` runs work cooperatively on waiters) |
| `Pool.workers(self: &Self): usize` | Returns the configured worker count |
| `Pool.scope<R, F>(self: &Self, f)` | Runs `f(&Scope)` on this pool and waits for all spawned jobs |
| `jobs::Scope` | Scope token passed to `scope` callbacks; `s.start(closure)` queues a job and returns `Handle<R>` |
| `jobs::Handle<R>` | Job completion handle (`impl task::Operation`); `.join()` blocks (cooperatively helping) and returns `R`, `.poll(cx)` supports async awaiting, dropping detaches while the enclosing scope still waits |

## License

MIT — see [LICENSE](LICENSE).
