# Weft state

Current: M0-M3 done. M3 (2026-12-11) = D11 auth, D12 ops, WebSocket helpers, D10 OpenAPI + `/docs`,
`samples/todo_api` as M3 showcase (API-key writes, spec + docs, health / metrics, `/ws/todos` feed).
Gate `tools/check.py` green (6 targets x2, reject fixtures, weft + todo_api tests). Manual sign-off
checklist: ROADMAP "M3 sign-off" (user runs it).

Next:
1. Phase A audit fixes (ROADMAP "A", `docs/audit-2026-12-11.md` #n): A1, A2, A6 (`knot`), A8 (`enable_cors`), A9 (`loom`) done. Next A3 -> A5.
2. Then wait: D14 async handlers start only after std G5.A (async v2) + G5.1 (reworked std server) land.
   No `block_on` stopgap.

Open follow-ups: ROADMAP "M3 follow-ups", "A2 follow-ups" (+ std rows G0.6, G2.6, G3.5, G3.6 in repo ROADMAP).

Key paths:
- Designs: `docs/architecture/weft.md` (M0), `m2-mvc-ergonomics.md`, `m3-platform.md` (§8 impl notes)
- Gate: `python tools/check.py --clynx C:/repos/cairn/build-release/clynx` (tests run unless `--no-test`)
- Sample: `samples/todo_api` (`clynx run` / `clynx test` there)
- cairn std http: `C:/repos/cairn/stdlib/std/http/`; cairn main: never touch, worktrees only.

Gotchas:
- `clynx check --test` does not compile `tests/*.cx`; `clynx test` does.
- Known runner timing flakes (pass alone): ws_cancel, ws_tls_h2, https_hardening, m3_ops hung-check, h1_shards.
- `clynx test` fail-fast, alphabetical: a flake stops later tests/*.cx rebuilding -> stale exes.
- No std-path override in clynx (stdlib baked in at build): test against a cairn branch with that worktree's
  own `build-release/clynx.exe` + `CRUX_INTERNAL_VENDOR_ROOT=C:/repos/cairn/build-release/vendor-stage`.

Decisions: name `weft`, annotations `@weft::X`, manifest `clynx.toml`. New designs additive.
