# syn

Cross-platform credential store and read-only mounted secret directory API for Agni, supporting Windows Credential Manager, Linux Secret Service (`libsecret-1`), and mounted secret files.

Design notes: [docs/architecture/syn.md](docs/architecture/syn.md).

## Install

```sh
agni add syn
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
syn = "0.10.2"
```

## Quickstart

Validated in [tests/readme_example.agni](tests/readme_example.agni) (uses the in-memory double; swap `open_memory` for `open` to use the OS store):

```agni
module main;

import std::io;
import syn;

fn demo(): i32 fails syn::Error {
    let store = try syn::open_memory("com.vortex.launcher");
    try store.probe();
    let key = try syn::key_for("registry.agnilang.org", "Alice");
    let k = key.view();
    try store.put(k, "token".bytes());
    if let token = try store.get_text(k) {
        if (!token.matches("token")) {
            return ok(1);
        }
    }
    let required = try syn::require_text(&store, k);
    if (!required.matches("token")) {
        return ok(2);
    }
    if (!try store.remove(k)) {
        return ok(3);
    }
    return ok(0);
}

fn main(): i32 {
    return match demo() {
        ok(v) => v,
        err(e) => {
            discard io::eprintln($"failed: {e}");
            return 1;
        },
    };
}
```

## Features

- **OS credential stores (`Store`)**: Windows Credential Manager (`advapi32`) and Linux Secret Service (`libsecret-1` via `std::dylib` with `org.agni.syn` schema). macOS native Keychain currently returns `ErrorKind.unavailable`.
- **Mounted secret directories (`DirectorySource`)**: read-only file reads with leaf-name validation, `regular_only` opens, canonical containment checks (including Kubernetes `..data` symlink swaps), and `directory_within(path, root)` for sibling-linked mounts.
- **Unified `Source` interface**: both `Store` and `DirectorySource` implement `syn::Source` for shared `syn::require`, `syn::require_text`, and `*_with_context` helpers.
- **Secret wrapper types**: re-exports `SecretBytes` and `SecretString` from `std::memory::secret` (move-only, redacted `$"{secret}"` formatting, `.matches()`, and `std::memory::secure_zero` called on drop).
- **In-memory test double**: `syn::open_memory(namespace)` stores entries in process memory without touching the OS keyring.

## Common Patterns

Runnable sample packages live in [examples/cli](examples/cli/src/main.agni), [examples/launcher](examples/launcher/src/main.agni), and [examples/server](examples/server/src/main.agni).

### Interactive OS Store (GUI Apps)

```agni
import syn;

fn open_interactive(): syn::Store fails syn::Error {
    let opts = syn::StoreOptions { interaction: .allow, provider: .native };
    return syn::open_with("com.vortex.launcher", &opts);
}
```

### Mounted Secret Directory

```agni
import syn;

fn read_server_secret(dir_path: StringView) fails syn::Error {
    let src = try syn::directory(dir_path);
    let token = syn::strip_final_newline(try syn::require(&src, "registration-token"));
    discard token.expose();
    return ok();
}
```

## Input Rules & Limits

- **Namespace**: lowercase reverse-DNS (`com.vortex.launcher`, `3..=128` bytes).
- **Key**: lowercase segments `[a-z0-9._@+:-]+` joined by `/` (`1..=256` bytes); normalize arbitrary account names with `syn::key_for(scope, account)` or `syn::encode_key_segment(raw)`.
- **Value size caps**: `0..=2560` bytes (`syn::MAX_VALUE_LEN`) for `Store`; `0..=65536` bytes (`syn::DIRECTORY_MAX_LEN`) for `DirectorySource`.

## Scope & Caller Responsibilities

`syn` provides a thin API over OS credential stores and mounted secret files with no cryptographic dependencies. It does not guarantee end-to-end secrecy against OS/session compromise, privileged processes, swap/core dumps, memory scraping, or unsafe copies made after calling `.expose()`. `SecretBytes` and `SecretString` only redact formatting and call `secure_zero` on drop within their own buffers. Callers are responsible for OS/user/session and filesystem mount permissions, key/credential lifecycle and rotation, choosing `Interaction` policy, avoiding leaking or logging exposed values, validating secret formats (such as key encodings), and assessing suitability for their own threat model.

## Checks

```sh
agni test
python tools/check.py --agni PATH/agni
```

## License

MIT — see [LICENSE](LICENSE).
