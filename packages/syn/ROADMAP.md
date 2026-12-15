# Syn roadmap

Design: `docs/architecture/syn.md` (§ refs below). Step gate: build + touched tests (< 5 min).
Security review (doc §11 checklist) at every step that touches native calls, name validation or file reads;
reviewer effort high for those steps.

## M0 — std prerequisites (cairn worktree, user-approved) + core types
- [x] SP cairn std (merged to cairn main 4b4af9f5b, 2026-12-08): S-P1 `memory::secure_zero`, S-P2 `OpenOptions.regular_only`, S-P3 `File.final_path`,
  S-P4 `File.metadata` (doc §10)
  - accept: `secure_zero` O2 disassembly keeps the stores (test fails when the loop is made non-volatile);
    `regular_only` on a FIFO returns `invalid_input` without blocking (1 s watchdog), on a dir `is_a_directory`;
    `final_path` of a file opened through a relative symlink = target's canonical path, equals `fs::canonical` form
    on Windows; `metadata` size/kind match `fs::metadata`; std tests green on windows-x64 + linux-x64
- [x] S0 (2026-12-08) Package skeleton: `agni.toml`, `src/lib.agni`, `README.md`, CI `agni check` for all 6 target profiles (§7)
  - accept: `agni check --target {windows,linux,macos}-{x64,arm64}` clean; empty test passes
- [x] S1 (2026-12-08) `SecretBytes` on `memory::secure_zero` (§4.4, §4.5)
  - accept: not `Copy` (compile-fail test, E0102/E0205); `$"{s}"` prints `SecretBytes(redacted)`; `meta::fields`
    from another module sees 0 fields; `strip_final_newline` wipes removed bytes; embedded `0x00` survives
    `from_slice` → `expose`; drop / `wipe` zero the buffer (test reads it through a raw pointer before free)
- [x] S2 (2026-12-08) `Error` / `ErrorKind` + `Describe`; name validation (namespace, key, leaf) (§4.6, §5.1, §5.4)
  - accept: table-driven tests: every rejected class (empty, uppercase, `..`, `/` edges, NUL, > max len, non-ASCII)
    → `invalid_name`; accepted examples from §5.1 round-trip; fuzz 10k random names never panic
- [x] S3 (2026-12-08) `Provider.memory` store (in-process, test double) (§4.2)
  - accept: put/get/remove/replace semantics identical to §5.5 table; `remove` twice → `false` second time

## M1 — Windows + directory source (first shippable: v0.1)
- [x] S4 (2026-12-08) Windows Credential Manager backend: `CredWriteW` / `CredReadW` / `CredDeleteW`, `advapi32` (§6.2)
  - accept: round trip 0, 1, 2560 bytes; 2561 → `too_large` before any native call; value with embedded zeros
    and all 256 byte values; replace keeps newest; failed write (forced `ERROR_INVALID_PARAMETER`) leaves old
    value readable; `get` missing → `null`; `remove` missing → `ok(false)`; `CredRead` buffer wiped before `CredFree`
  - accept: run under a service with no logon session (`ERROR_NO_SUCH_LOGON_SESSION`) → `unavailable`, no hang
    — **manual, open**: needs elevation (S4U task / service); mapping unit-tested, live run pending (§14 S4)
  - [x] follow-up (2026-12-13): moved the replace test (`credman.agni` inline) back to `std::thread::scope`
- [x] S5 (2026-12-08) `DirectorySource` (portable, on SP): leaf grammar, `regular_only` open, `final_path` containment, bounded read (§5.4, §6.5)
  - accept (linux-x64 + windows-x64): exact bytes (embedded NUL, no trailing newline, CRLF kept); `get` missing →
    `null`, `require` → `missing`; > cap → `too_large`; FIFO / dir → `untrusted`, no hang; absolute symlink out of
    dir → `untrusted`; k8s-style `name -> ..data/name`, `..data -> ..ts` layout accepted; `..data` swap + old dir
    delete during 10k reads → every read equals old or new value, never mixed, no spurious error;
    `..data` / `.x` / `a/b` as lookup names → `invalid_name`; `strip_final_newline` on `"tok\r\n"` → `"tok"`
  - accept (windows-x64): `get("CON")` / `get("nul.txt")` / `get("token.")` → `invalid_name` at once, never block
    (no open of the console / NUL device)
- [x] S6 (2026-12-13) Windows directory ACL check: dir with inheritance off + explicit read grant vs read denial -> `access_denied` (`tests/directory.agni` `windows_acl`)
  - manual, open: virtual `NT SERVICE\<svc>` service run under elevated service install
- [x] S7 (2026-12-13) Examples + headless start + `std::context` / `std::diag`: `examples/launcher`, `examples/cli`, `examples/server`, `tests/headless.agni` (§3)
  - accept: `examples/{launcher,cli,server}` build on `windows-x64`/`linux-x64`; `server` `--credentials-dir` with missing required token exits non-zero with one stderr line naming `registration-token` < 1s (`tools/check.py`); manual external VM/kind cluster checks open
- [x] S8 (2026-12-13) Sign-off v0.1 (`agni test` windows-x64 + `agni check` all 6 profiles)

- [ ] SP-L POSIX run of std primitives. Linux done 2026-12-08 (WSL, throwaway cruxc + 2 local compiler patches,
  see weft ROADMAP F2). macOS left (F_GETPATH, stat layout): required before M3.

## M2 — Linux Secret Service
- [x] S9 (2026-12-13) `libsecret` backend (`src/backend/linux/libsecret.agni`) via `std::dylib` (`libsecret-1.so.0`, `libglib-2.0.so.0`, `libgobject-2.0.so.0`) (§6.4)
  - accept: library absent → `unavailable` at `open`; no session bus → `unavailable`; binary-safe via `secret_value_new` / `secret_value_get`; single-call replace via `secret_service_store_sync`; GLib/DBus/GIO error mapping unit-tested
- [x] S10 (2026-12-13) Interaction policy on Linux: preflighted lock state (`secret_collection_for_alias_sync` + `secret_collection_get_locked` / `secret_item_get_locked`) so `.never` returns `locked` without prompting (`SECRET_SEARCH_NONE`); `.allow` unlocks via `secret_service_unlock_sync` (`canceled` if dismissed)
  - manual, open: live desktop GNOME / KWallet container run with `dbus-monitor` + `gnome-keyring-daemon --unlock`
- [ ] S11 Sign-off v0.2: launcher example on GNOME + KDE (KWallet Secret Service), CLI in headless CI container

## M3 — macOS Keychain (blocked: cairn macOS host link + run, spec §2 M7)
- [ ] S12 Security.framework backend via `std::dylib` (Security + CoreFoundation) (§6.3)
  - accept: file keychain round trip unsigned CLI; data-protection round trip signed app with
    `keychain-access-groups`; missing entitlement → `unavailable` (code -34018); duplicate add race → update
- [ ] S13 `.never` on macOS: SSH session with locked login keychain → `locked`, no dialog; ACL dialog for a
  rebuilt unsigned binary → `locked` under `.never`
- [ ] S14 Sign-off v0.3: all three workflows on all three desktop OSes

## M4 — Later (not v1)
- [ ] S15 Server identity key (`syn::identity`), needs std S-P5 `OpenOptions.mode` + S-P6 `fs::rename_noreplace` (§9, §10)
  - accept: two processes racing first start → both end with the same key; crash mid-create → next start sees
    no key or a complete key; `must_exist` + missing key → `missing`, never regenerates
- [ ] S16 Key enumeration (`Store.keys()`), if a caller needs account pickers
- [x] S17 std S-P7 (`SecretBytes`/`SecretString` in `std::memory::secret`) → Syn re-exports both in `src/lib.agni`
