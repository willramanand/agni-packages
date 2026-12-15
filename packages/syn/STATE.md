# Syn state

Current: M1 (`S4`-`S8`) + M2 (`S9`-`S10` Linux `libsecret` backend via `std::dylib`) complete (2026-12-13).
macOS `.native` -> `unavailable` until M3 (needs macOS host).
Landed 2026-12-13:
- `src/backend/linux/libsecret.agni` (`libsecret-1.so.0` / `libglib-2.0.so.0` / `libgobject-2.0.so.0` via `std::dylib`, lock-state preflight for `.never`/`.allow`, binary `SecretValue`, GLib/DBus/GIO error map) + `Store` wiring.
- `src/diag.agni` + `*_with_context` methods (`std::context::Context` cancellation/deadlines, non-secret `std::diag` metrics/spans).
- `S4` follow-up: `credman.agni` atomic replace test moved from raw `CreateThread` to `std::thread::scope`.
- `S6`: `windows_acl` test in `tests/directory.agni` (inheritance off + explicit grant vs read denial -> `access_denied`).
- `S7`: `examples/{launcher,cli,server}`, `tests/headless.agni`, and `tools/check.py` example + headless server verification.
Remaining manual / external-host checks: S4 elevated S4U logon check, live Linux `gnome-keyring-daemon` / KDE desktop sign-off (`S11`), macOS M3 (`S12`-`S14`).

Gate: `python tools/check.py --agni C:/repos/cairn/build-release/agni.exe` = 6 targets × (`check`, `check --test`)
+ `tests/reject` compile-fail fixtures + `agni test` (27 inline tests + 6 programs; `native_store` writes to the
real Credential Manager in a random `org.agni.syn-test.r<hex>` namespace and removes it).

Key paths:
- Design: `docs/architecture/syn.md` (API §3, names/sizes §5, backends §6, std primitives §10, impl notes §14)
- Roadmap: `ROADMAP.md` (M0 done, M1 Windows + directory = v0.1, M2 Linux, M3 macOS blocked, M4 later)
- Code: `src/{lib,secret,error,name,store}.agni`, `src/backend/memory.agni`, `src/backend/win32/credman.agni`;
  tests `tests/*.agni`, `tests/reject/*.agni`
- Dynamic-load pattern: `../veyl/src/platform/linux/text_f15.agni:224`; link libs: cairn `docs/manual/17-c-interop.md:556`

Decisions (doc §8): 2560 B portable value cap; lowercase names; `Interaction.never` default; `get` → `T?`,
`require` / `require_text` on `Store`, `DirectorySource`, and `Source`; no fallback; `Provider.memory` test double;
libsecret + Security via `std::dylib`, advapi32 linked; macOS file keychain default.

Gotchas:
- Entry module is `module lib;` (toolchain convention); callers `import syn;`.
- `test` blocks that use `@build::test` helpers must be `@build::test` too (tests/*.agni builds the package
  without test-only items).
- Enum `==` needs `impl ops::Eq` + hand-written `eq`; `for (x in arr)` yields `&T`; array literals need `T[N]`.
- Optional non-Copy out of `ok(found)`: use `if let v = &found` (bare `found` hit compiler E9000, doc §14).
- `fails` is a keyword (not a variable name); `match` arms take literals, not named consts; no `T fails E`
  locals; `StringView` arrays cannot be globals or returned from a no-arg fn (E0207 / E0204).
- Per-OS code: `@target::os("windows") { .. }` blocks inside a fn; `Store` dispatches on its `provider` field.
- cairn read-only for this package; std changes go through a separate cairn worktree step with user OK.
- macOS: cairn links host target only → M3 needs a macOS host build.
- Unverified vendor claims listed in doc §12; each mapped to the step that must check it.
