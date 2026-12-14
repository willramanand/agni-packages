# Syn

Secrets for Clynx programs: one API over the OS credential stores (Windows Credential Manager, Linux
Secret Service via `libsecret-1` with `GCancellable`) plus a read-only `DirectorySource` for mounted
secret directories (systemd credentials, Docker / Kubernetes secrets). Design:
[`docs/architecture/syn.md`](docs/architecture/syn.md).

Status: Windows Credential Manager and Linux `libsecret` (`dev.clynx.syn` schema, D-Bus
non-interactive locking & `GCancellable`) are live; macOS native Keychain returns
`ErrorKind.unavailable` (macOS targets compile/type-check in CI).

```crux
import syn;

fn demo(): i32 fails syn::Error {
    let store = try syn::open("com.vortex.launcher");
    try store.probe();                                   // check daemon / logon availability once
    let key = try syn::key_for("registry.clynx.dev", "Alice");
    let k = key.view();
    try store.put(k, "token".bytes());
    if let token = try store.get_text(k) {
        discard token.expose();                          // StringView; `$"{token}"` prints SecretString(redacted)
    }
    let required = try syn::require_text(&store, k);     // shared Source interface over Store & DirectorySource
    discard required.expose();
    discard try store.remove(k);
    return ok(0);
}
```

For headless unit tests without touching the OS store, use `syn::open_memory("com.example.app")`.

## Rules

- Names: namespace = lowercase reverse-DNS (`com.vortex.launcher`, 3..=128 bytes); key = lowercase
  segments `[a-z0-9._@+:-]+` joined by `/` (1..=256 bytes), or build canonical keys from arbitrary
  account names with `syn::key_for(scope, account)` / `syn::encode_key_segment(raw)`.
- Values: any bytes, 0..=2560 (`syn::MAX_VALUE_LEN`) on every OS; larger is `too_large` before any
  native call. Use `get_text` / `require_text` for UTF-8 secrets (`SecretString`).
- `SecretBytes` and `SecretString` (re-exported from `std::memory::secret`) are move-only, print
  redacted, compare with `==` / `.matches()` in constant time, and wipe their buffers on drop /
  `wipe()` with `std::memory::secure_zero`. Use `syn::strip_final_newline` on operator files.

## Checks

```text
clynx test                                   # inline tests + tests/*.cx
python tools/check.py --clynx PATH/clynx     # all 6 target profiles + tests/reject compile-fail + clynx test
```
