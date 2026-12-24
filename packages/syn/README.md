# syn

Cross-platform secrets for Agni: one API over OS credential stores (Windows Credential Manager, Linux Secret Service via `libsecret-1` with `GCancellable`) and read-only mounted secret directories (systemd credentials, Docker / Kubernetes secrets).

Design reference: [docs/architecture/syn.md](docs/architecture/syn.md).

## Capabilities

- **OS credential stores (`Store`)** — Windows Credential Manager (`advapi32`) and Linux Secret Service (`libsecret-1` loaded via `std::dylib` with `org.agni.syn` schema and non-interactive lock preflight). macOS native Keychain currently returns `ErrorKind.unavailable` (macOS targets compile/type-check in CI).
- **Mounted secret directories (`DirectorySource`)** — Read-only file source with leaf-name validation, `regular_only` opens, canonical containment checks (supporting Kubernetes `..data` atomic symlink swaps), and `directory_within(path, root)` for sibling-linked mounts.
- **Unified `Source` interface** — Both `Store` and `DirectorySource` implement `syn::Source`, enabling shared helpers (`syn::require`, `syn::require_text`, and `*_with_context` variants).
- **Zero-leak secret types** — Re-exports `SecretBytes` and `SecretString` from `std::memory::secret` (move-only, redacted `$"{secret}"` formatting, constant-time `.matches()` / `==`, `std::memory::secure_zero` wipe on drop).
- **Deterministic test double** — `syn::open_memory(namespace)` provides an in-process store for headless unit tests without touching the OS keyring.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add syn
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
syn = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
syn = { path = "../agni-packages/packages/syn" }
```

## Examples

### OS Credential Store (`open`, `probe`, `get_text`, `Source`)

```agni
import syn;

fn demo(): i32 fails syn::Error {
    let store = try syn::open("com.vortex.launcher");
    try store.probe();                                   // verify daemon / logon availability once

    let key = try syn::key_for("registry.agnilang.org", "Alice");
    let k = key.view();
    try store.put(k, "token".bytes());

    if let token = try store.get_text(k) {
        discard token.expose();                          // StringView; `$"{token}"` prints SecretString(redacted)
    }

    // Shared Source interface works identically over Store and DirectorySource
    let required = try syn::require_text(&store, k);
    discard required.expose();

    discard try store.remove(k);
    return ok(0);
}
```

For GUI apps where an OS unlock prompt is acceptable, pass `Interaction.allow` via `syn::open_with`:

```agni
import syn;

fn open_interactive(): syn::Store fails syn::Error {
    let opts = syn::StoreOptions { interaction: .allow, provider: .native };
    return syn::open_with("com.vortex.launcher", &opts);
}
```

### Mounted Secret Directory (`DirectorySource`)

```agni
import syn;

fn read_server_secret(dir_path: StringView) fails syn::Error {
    let src = try syn::directory(dir_path);
    var token = try src.require("registration-token");
    discard syn::strip_final_newline(&mut token);        // strips one trailing \n or \r\n and wipes removed bytes
    discard token.expose();
    return ok();
}
```

### Headless Testing (`open_memory`)

```agni
import syn;

fn test_in_memory() fails syn::Error {
    let store = try syn::open_memory("com.example.app");
    try store.put("api/token", "dev-secret".bytes());
    let tok = try store.require_text("api/token");
    assert(tok.matches("dev-secret"), "roundtrip");
    return ok();
}
```

## Rules & Limits

- **Namespace**: lowercase reverse-DNS (`com.vortex.launcher`, 3..=128 bytes).
- **Key**: lowercase segments `[a-z0-9._@+:-]+` joined by `/` (1..=256 bytes); build canonical keys from arbitrary account names via `syn::key_for(scope, account)` or `syn::encode_key_segment(raw)`.
- **Value cap**: `0..=2560` bytes (`syn::MAX_VALUE_LEN`) on every OS for `Store`; `0..=65536` bytes (`syn::DIRECTORY_MAX_LEN`) for `DirectorySource`.

## API Quick Reference

| Type / Function | Key Methods / Purpose |
| --- | --- |
| `Store` (impl `Source`) | `syn::open(ns)`, `syn::open_with(ns, &opts)`, `syn::open_memory(ns)`; `probe()`, `get(k)`, `get_text(k)`, `require(k)`, `require_text(k)`, `put(k, bytes)`, `remove(k)`, `namespace()`, `interaction()`, plus `*_with_context(&ctx, ...)` |
| `StoreOptions` | `interaction: Interaction` (`.never` / `.allow`), `provider: Provider` (`.native` / `.memory`) |
| `DirectorySource` (impl `Source`) | `syn::directory(path)`, `syn::directory_within(path, root)`; `path()`, `get(name)`, `get_text(name)`, `require(name)`, `require_text(name)`, plus `*_with_context(&ctx, ...)` |
| `Source` helpers | `syn::require(&src, k)`, `syn::require_text(&src, k)`, `syn::require_with_context`, `syn::require_text_with_context` |
| Names & secrets | `key_for(scope, account)`, `encode_key_segment(raw)`, `validate_namespace`, `validate_key`, `validate_leaf`, `strip_final_newline(&mut SecretBytes)`, `SecretBytes`, `SecretString` |
| Error type | `syn::Error` (`kind: syn::ErrorKind`, `code: i64`, `description()`) |

### Post-Quantum Key Custody (Seed-Only PKCS#8)

`syn` keeps zero cryptographic dependencies. Store ML-KEM-512/768/1024 and ML-DSA-44/65/87 private keys as RFC 9935 / RFC 9881 seed-form PKCS#8 DER bytes (`SecretBytes`) via `Store.put` / `Store.require` (86 B for ML-KEM, 54 B for ML-DSA), and rotate key versions without exposing expanded private keys or unredacted `String` buffers.

## Checks

```text
agni test                                   # inline tests + tests/*.agni
python tools/check.py --agni PATH/agni     # all 6 target profiles + tests/reject compile-fail + agni test
```

## License

MIT
