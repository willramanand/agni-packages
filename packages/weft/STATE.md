# Weft state

Current: W00–W13 + Wave 4A enterprise gap closure (`w03_w07_enterprise_gaps`, `w04_w10_enterprise_gaps`, `w06_golden_and_async_testkit`, `w15_enterprise_gaps`, standalone `w15_consumer`, `P04–P09` release benchmarks) implemented and verified on branch `refactor-weft-controllers` with `agni 0.19.0` (`LLVM 23.1.6`). Wave 4B finalization (`contacts_api` avatar/412, live `watch` stress, live generated client, `P01–P03` vs W00) in progress.

Gate: `python tools/check.py --agni C:/Users/willr/AppData/Local/agni/bin/agni.exe` (6 targets x2, reject control + 28 reject fixtures + 6 compiling twins, embedded assets fixture, `agni test` unit + standalone programs, `samples/todo_api` check/test).

Key paths:
- Migration guide (canonical breaking API): `docs/migration-guide.md` and `../../docs/first-party-migrations.md`
- Historical designs (superseded by W01): `docs/architecture/{weft,m1-app-model,m2-mvc-ergonomics,m3-platform}.md`
- Reference samples: `samples/contacts_api` (in-memory + migrated SQLite 3.54.1), `samples/todo_api` (`after_config<T>`, zero `early_settings`)
- Standalone developer CLI: `tools/weft_cli` (`new`, `routes`, `openapi --output/--check/--diff`, `client`, `watch`)

Known upstream `agni 0.19.0` gaps (documented honestly, tracked outside Weft):
- `async fn` controller method reflection returns `E0901` (explicit async adapters used instead).
- `Response::chunked_transfer` / `ChunkPoll::pending` uses a 1 ms poll loop (`server.agni`), and H2 DATA write ignores backpressure (`h2_conn_write_data`).
- `http3::serve*` is sync-only with no per-request async `Context`; H3+async routes fail explicitly at build/serve.
- `MultipartReader<R: Read>` is sync-only; H2 sync and H3 buffer bodies.
- `agni new` has no `--template`, `agni run` has no `--watch`, and `agni` has no subcommand delegation (`weft_cli` ships standalone).
- `agni build --build-dir` returns `E0005` (use `AGNI_BUILD_DIR` env var).
- `AuthPolicyCtxFn` closures reading `ctx.service`/DI extractors are not yet wired on async routes (`tmp_ctx.app_ptr`/DI remain private to `router.agni`; API-key/header/cookie/role policies run normally via `install_async_auth_middleware`).

Gotchas:
- `agni check --test` does not compile `tests/*.agni`; `agni test` does.
- Known timing flakes (pass alone): `ws_cancel`, `ws_tls_h2`, `https_hardening`, `m3_ops`, `h1_shards`.
- Always use `C:\Users\willr\AppData\Local\agni\bin\agni.exe` (`0.19.0`).

Decisions: Single canonical unversioned controller/binding surface with zero legacy aliases or compatibility switches.
