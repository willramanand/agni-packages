# Agni Syn — design

Status: architecture reference (initial draft 2026-12-08; M1 Windows + DirectorySource and M2 Linux `libsecret` implemented; macOS M3 pending). Package `packages/syn`, import name `syn`,
versioned on its own (not std).

Repo refs: `cairn/` = `C:/repos/cairn` (compiler + std, read-only). Spec = `cairn/docs/Crux_Language_Spec.md`.

## 1. Problem

Three callers need secrets without plaintext files and without per-app native glue:

| # | Caller | Needs |
|---|---|---|
| W1 | Desktop app (Vortex launcher) | save refresh token in user's OS store; read after restart; delete on sign-out |
| W2 | CLI (Agni package manager) | many registries/accounts; unattended CI must never prompt or hang |
| W3 | Dedicated server under a service identity | read operator-provisioned registration token from systemd creds / container mount / protected dir; same code everywhere |
| W4 | Server self-generated identity key | evaluated in §9; not v1 |

Non-goals v1: cloud vaults (Vault, AWS/Azure/GCP SM), custom encrypted-file formats, non-exportable keys
(TPM, Secure Enclave, PKCS#11), key enumeration, roaming/sync control, plaintext fallback of any kind.

## 2. Repo findings that shape the design

| Fact | Where | Consequence |
|---|---|---|
| A type with a destructor is never copyable; no user copy ctor; `.clone()` only if defined | Spec §5 "Copy and move" (line 202-204) | `SecretBytes` with `drop fn` is move-only for free; Syn defines no `clone` |
| Format holes accept only `std::fmt::Describe` named types (else E0102) | Spec §10 bullet "Formatting" (line ~593); `cairn/stdlib/std/fmt.agni:28` | Redaction = one `description()`; no other formatter path exists |
| External `meta::fields<T>()` sees only `pub` fields unless `@meta::fields("all")` | Spec §13 line 1012 | private byte field invisible to reflection-derived encoders (JSON, log) |
| `write_volatile` is never merged, split or elided | Spec §15 Raw memory rule 6 (line 1515-1517) | non-elidable wipe is expressible in Agni today |
| `Cleansing<A>` allocator wipes via volatile stores + `atomic::compiler_fence(.seq_cst)`; helper `cleanse_ptr` is **private** | `cairn/stdlib/std/memory/cleansing.agni:53-63` | std has the mechanism but no public safe wipe in the core layer → std primitive S-P1 (§10) |
| `std::crypto::cleanse` exists but calls AWS-LC `OPENSSL_cleanse` | `cairn/stdlib/std/crypto.agni:29-40` | using it drags AWS-LC into every Syn user → avoid |
| Precedent secret type: `std::sql::wire::secret::Secret` (ArrayList<u8>, cleanse on drop, `Describe` → `Secret(redacted)`, `expose(): Slice<u8>`, `wipe`, `from_list`) — "driver-internal, not re-exported" | `cairn/stdlib/std/sql/wire/secret.agni:1-82`; used as `PgConfig.password: Secret` `sql/pg/conn.agni:145` | Syn copies its shape; propose promoting it to public std (§10) |
| `x25519::Secret` keeps bytes inline: "moving may leave prior stack/register copies" | `cairn/stdlib/std/crypto/x25519.agni:65-67` | `SecretBytes` keeps bytes on the heap → a move copies a pointer, not the secret |
| Error style: `struct io::Error { kind, code }` + `ErrorKind` enum; error enums may `wraps` | `cairn/stdlib/std/io/error.agni:9`; Spec §8 line 506 | `syn::Error { kind, code }`, same shape |
| `T? fails E` is an established signature | `cairn/stdlib/std/env.agni:51` `var_os(): OsString? fails io::Error` | `get(): SecretBytes? fails Error` is idiomatic |
| `x.ok_or(e)` turns `T?` into `T fails E` | Spec §8 line 518 | `require` is sugar; kept only for the directory source (§8 D4) |
| Platform split by `@target::os(..)` before `module` + gated `import`s; fields cannot be gated (E0122) | Spec §16 Build conditions rule 5 (line 1680-1688); veyl `src/lib.agni:143-162`, `src/platform/linux/text_f15.agni:1-2` | one backend module per OS, each exporting the same private type name `Backend` |
| System lib link: manifest `[target.windows-x64] libraries = ["advapi32"]` (bare names only) | `cairn/docs/manual/17-c-interop.md:556-572`; `cairn/src/project.cpp:819` | Windows backend links advapi32 statically |
| `std::dylib::Library.open` bare name → system dirs only; Linux refuses unsafe `LD_LIBRARY_PATH`; absent lib → `DylibError.missing` | manual 17 lines 574-612 | Linux/macOS backends load at run time → missing libsecret = `unavailable`, not a link failure; veyl does the same for fontconfig/harfbuzz (`text_f15.agni:224-226`) and libdbus (`platform/linux/atspi.agni:521`) |
| macOS: profiles exist, but only the host target links; no macOS host build yet | `cairn/docs/manual/12-targets.md:219-226`; Spec §14 ObjC "None of this is claimed before macOS execution tests" | macOS backend = type-check + objects only until cairn gets a macOS host; roadmap M3 blocked |
| `std::fs`: `OpenOptions` = read/write/append/truncate/create/create_new only (`create_new` already refuses a symlink); no `File.metadata()`, no final-path query, no non-blocking/regular-only open, no mode at create, no no-replace rename; `write_atomic` = temp + rename-over; `io::Error.code` is `i32` | `cairn/stdlib/std/fs.agni:38-53, 104-265, 309, 486-505`; `io/error.agni:58-63` | directory source needs std primitives S-P2..S-P4; identity key (W4) needs S-P5, S-P6 (§10) |
| `ClientRequest.bearer_auth(token: StringView)` builds a plain `String "Bearer <token>"` | `cairn/stdlib/std/http/client.agni:141-147` | the HTTP layer keeps an un-wiped copy; Syn cannot clear it (§4.5) |
| Manifest name `agni.toml`; `crux.toml` still read | `cairn/src/lsp/workspace.cpp:85` | new package uses `agni.toml` |

## 3. Recommended v1 API by workflow

### W1 launcher

```agni
import syn;
import syn::Interaction;
import syn::StoreOptions;

fn save_session(token: Slice<u8>) fails syn::Error {
    // GUI: an unlock prompt (Linux locked keyring, macOS keychain) is acceptable here.
    var store = try syn::open_with("com.vortex.launcher", &StoreOptions { interaction: .allow, .. });
    try store.put("primary/refresh-token", token);
    return ok();
}

fn restore_session(store: &syn::Store): Session? fails syn::Error {
    if let saved = try store.get("primary/refresh-token") {
        return ok(try Session.refresh(saved.expose()));   // Slice<u8>, no String made by Syn
    }
    return ok(null);                                      // confirmed absent → show sign-in
}

fn sign_out(store: &syn::Store) fails syn::Error {
    discard try store.remove("primary/refresh-token");     // false = was already gone; retry-safe
    return ok();
}
```

### W2 CLI

```agni
import std::string::utf8;
import syn;
import syn::ErrorKind;

// Default interaction is `.never`: no call can open a dialog or wait for a user.
fn registry_token(store: &syn::Store, registry: StringView, account: StringView): syn::SecretBytes? fails CliError {
    var key = String.from(registry);       // key = "<registry-host>/<account>", e.g. "pkg.agnilang.org/alice"
    key.push_str("/");
    key.push_str(account);
    match store.get(key.view()) {
        ok(found) => { return ok(move found); },
        err(e) => {
            return match e.kind {
                .locked => err(CliError.keyring_locked),        // print: unlock keyring or set AGNI_TOKEN
                .unavailable => err(CliError.no_keyring),       // print: headless; use env / --token-file
                _ => err(CliError.store { cause: e }),
            };
        },
    }
}

fn publish(req: ClientRequest, token: &syn::SecretBytes): Response fails CliError {
    let text = try utf8::view(token.expose());     // StringView borrowing the secret bytes: no copy by Syn
    let r = try req.bearer_auth(text);              // std copies into its header String (see §4.5)
    return r.send();
}
```

`let store = try syn::open("org.agni.pkg");` opens with `.never`. CI without a keyring gets `unavailable`
from the first operation in < 1 s; the CLI then uses its env / file token path. Syn never falls back itself.

### W3 dedicated server

```agni
import syn;

fn start(config: &Config) fails StartError {
    // systemd:  ExecStart=/usr/bin/vortex-server --credentials-dir=%d   (LoadCredential=registration-token:...)
    // docker:   --credentials-dir=/run/secrets        k8s: secret volume mounted at /var/run/vortex
    // windows:  --credentials-dir=C:\ProgramData\Vortex\credentials (ACL: NT SERVICE\VortexServer read)
    let source = try syn::directory(config.credentials_dir.view());
    let token = try source.require("registration-token");     // missing → ErrorKind.missing, fatal at boot
    try directory_client.register(&server_info, token.expose());
    if let motd_key = try source.get("telemetry-key") {        // optional credential
        telemetry.enable(motd_key.expose());
    }
    return ok();
}
```

Same binary, same call, every deployment: only the path differs, and the operator supplies it.

### Public surface (whole v1)

```agni
module syn;

pub fn open(namespace: StringView): Store fails Error;                       // interaction .never
pub fn open_with(namespace: StringView, options: &StoreOptions): Store fails Error;
pub fn directory<ref P: PathLike>(path: P): DirectorySource fails Error;
pub fn directory_within<ref P: PathLike, ref Q: PathLike>(path: P, root: Q): DirectorySource fails Error;
pub const MAX_VALUE_LEN: usize = 2560;

pub struct StoreOptions { pub interaction: Interaction = .never; pub provider: Provider = .native; }
pub enum Interaction { never, allow }
pub enum Provider { native, memory }                     // memory = in-process test double, never persisted

pub fn Store.get(self: &Self, key: StringView): SecretBytes? fails Error;
pub fn Store.put(self: &Self, key: StringView, value: Slice<u8>) fails Error;
pub fn Store.remove(self: &Self, key: StringView): bool fails Error;      // true = an entry was deleted

pub fn DirectorySource.get(self: &Self, name: StringView): SecretBytes? fails Error;
pub fn DirectorySource.require(self: &Self, name: StringView): SecretBytes fails Error;
pub fn DirectorySource.with_max_len(self: Self, max: usize): Self;       // default 65536, ceiling 16 MiB

pub struct SecretBytes impl fmt::Describe { bytes: ArrayList<u8>; }      // private field
pub fn SecretBytes.from_slice(bytes: Slice<u8>): Self;                   // copies; caller wipes its source
pub fn SecretBytes.expose(self: &Self): Slice<u8> from self;
pub fn SecretBytes.len(self: &Self): usize;
pub fn SecretBytes.is_empty(self: &Self): bool;
pub fn SecretBytes.strip_final_newline(self: &mut Self): bool;           // one "\n" or "\r\n", wiped
pub fn SecretBytes.wipe(self: &mut Self);

pub struct Error impl fmt::Describe { pub kind: ErrorKind; pub code: i64; }
pub enum ErrorKind { invalid_name, too_large, missing, access_denied, locked, canceled,
                     unavailable, unsupported, untrusted, io, native }
```

## 4. Types

### 4.1 `Store`

- Owns the namespace (validated copy) + options + the per-OS `Backend` value (loaded `Library` handles on
  Linux/macOS; nothing on Windows). Not `Copy` (owns `Library`). `&self` methods; the store has no mutable state
  after `open`, so one `Store` may serve many threads once the backends are audited for it (Win32 Cred* and
  SecItem* are thread-safe; libsecret sync calls use a private `GMainContext` per call).
- `open` validates, loads the provider library, resolves symbols. It does **not** contact the daemon and never
  prompts. Library/symbol failure → `unavailable` at `open`; bus / daemon / logon-session failure → first call.
- No `require` on `Store`: every W1/W2 caller treats absence as a normal state (signed out / not logged in).
- Windows lost updates: Credential Manager (measured on Windows 11 Insider build 26300; may be build-specific)
  loses updates when writes / deletes of *different* keys overlap in one logon session. Syn serializes its own
  Cred* calls behind a process-wide lock and verifies: `put` reads back and compares (≤ 3 writes), `remove`
  reads back and deletes again if the entry came back (≤ 3 deletes); past that → `native` (code 0), never a
  silent success. Concurrent writes from **other processes** in the same logon session can still lose or
  resurrect entries; Syn cannot fix cross-process races. Callers doing sign-out should verify (`get` → null)
  and retry or report. Values are never torn.
- `get` contract on Windows: `get` may return null for an existing key while any write happens in the logon
  session — including (measured here) during a same-key replace with no other Syn writer. Cause unconfirmed
  (a cross-process writer, or same-key replace not atomic for readers); the contract is the same either way.

### 4.2 `Provider.memory`

In-process map, dropped with the `Store`, values held as `SecretBytes`. Gives W1/W2 apps a test double without
an interface (§8 D7). It is selected explicitly; `.native` failing never switches to it.

### 4.3 `DirectorySource`

Holds the directory's canonical path (`fs::canonical` at construction; must be a directory, else `io`) and a
canonical containment root: the directory itself (`directory`), or a trusted tree holding it
(`directory_within(path, root)`, for mounts whose entries link into a sibling dir: Docker swarm on Windows,
§6.5; a dir outside the root → `untrusted`). No directory handle: the directory is trusted (§5.4), so a parent
rename is not in the threat model. Read-only by type: no write method.
`get` = confirmed absent (`ENOENT` / `ERROR_FILE_NOT_FOUND`) → `null`; everything else → error. "Confirmed" =
two opens: a Kubernetes `..data` swap can fail one open with `ENOENT` (the walk went through `..data` into the
old `..<ts>` dir while kubelet deleted it), so a first `not_found` (or a file unlinked before `final_path`)
retries once; the second answer stands. Cost: a truly absent name costs two failed opens.
`require` = `get` + `missing`.

### 4.4 `SecretBytes`

```agni
pub struct SecretBytes impl fmt::Describe {
    bytes: ArrayList<u8>;          // private; never grown in place
}

drop fn SecretBytes(self: &mut SecretBytes) {
    // Whole block, spare capacity included: resize_zeroed(capacity) (no realloc), then
    // secure_zero over it (std S-P1, §10). Same path for `wipe`.
    wipe_block(&mut self.bytes);
}

pub fn SecretBytes.description(self: &Self): StringView {
    discard self;
    return "SecretBytes(redacted)";
}
```

What the language enforces (verified):

| Property | Enforced by | Notes |
|---|---|---|
| no implicit copy | destructor ⇒ non-copyable (Spec line 202) | passing by value needs `move` (E0205 otherwise) |
| no duplicate | no `clone` defined | `from_slice(s.expose())` is the only (visible) way |
| redacted formatting | `$"{s}"` only accepts `Describe` (Spec line ~593) | `Describe` returns a fixed string, not the length |
| hidden from reflection | private field (Spec line 1012) | do not add `@meta::fields("all")` |
| no equality | no `ops::Eq` | timing-safe compare needs AWS-LC (`crypto::constant_time_eq`); not in v1 |
| wiped on every exit | `drop fn` runs on return / error / reassignment (Spec §9) | not after abort (panic), kill, power loss (Spec §9) |

Not enforceable: `expose()` returns a `Slice<u8>`; a caller can copy it into a `String`. The API makes that a
visible step. `unsafe` code can read anything.

### 4.5 What Syn can and cannot wipe

Wipe primitive: `std::memory::secure_zero` (S-P1, §10): volatile stores + `compiler_fence(.seq_cst)` — the
`cleansing.agni:53-63` pattern, guaranteed not elided (Spec §15 Raw memory rule 6). Syn calls it; no private copy.

| Memory | Wiped? |
|---|---|
| `SecretBytes` heap buffer up to its capacity (not only `len`), on drop / `wipe`; `strip_final_newline` tail at once | yes |
| Syn-internal staging: Win32 `CREDENTIALW.CredentialBlob` returned by `CredReadW` (wiped before `CredFree`); directory read buffer (read straight into the `SecretBytes` allocation, exact size from `fstat`; a grow = alloc new, copy, wipe old) | yes |
| macOS `CFData` from `SecItemCopyMatching` (immutable, owned by CoreFoundation); `CFData` Syn creates for `put` (created with `CFDataCreateWithBytesNoCopy` over the caller's slice + `kCFAllocatorNull`, so no extra copy) | no / n.a. |
| libsecret `SecretValue` (library-owned, immutable, refcounted; docs promise wiping only for `secret_password_free` / `_wipe`, not `secret_value_unref`) | no (unverified whether libsecret wipes) |
| caller's source buffer (HTTP response holding the token) | no: caller must `wipe` it |
| OS / daemon copies: LSA, `securityd`, gnome-keyring / KWallet, D-Bus messages, kernel page cache of tmpfs/ramfs files | no |
| copies made by downstream APIs (`bearer_auth` header `String`, SQL driver buffers), registers, stack spills, swap, core dumps | no |

No `mlock` in v1: does not stop the other copies above, costs a syscall per secret, and RLIMIT_MEMLOCK makes it
fail unpredictably in containers.

### 4.6 `Error`

`struct Error { kind: ErrorKind; code: i64 }`, `Copy`, `Describe` (kind name + native code). `code` = Win32 error,
`OSStatus`, `GError.code`, `errno`, or 0. No secret, key or path text inside (keys may embed account names; the
caller knows which name it asked for). Mapping per backend: §6 tables.

| Kind | Meaning | Caller action |
|---|---|---|
| `invalid_name` | namespace / key / leaf fails §5.1 / §5.4 | bug |
| `too_large` | value > `MAX_VALUE_LEN` (store) or > cap (directory) | bug / config |
| `missing` | `require` on absent entry | config error at boot |
| `access_denied` | OS refused (ACL, file mode, keychain ACL denied, missing entitlement for that group) | fix deployment |
| `locked` | store/item needs unlock or user approval and interaction is `.never` (or no UI available) | ask user / use other auth |
| `canceled` | user dismissed the prompt (`.allow` only) | stay signed out |
| `unavailable` | provider absent: library missing, no session bus, no Secret Service, no logon session, no keychain | headless path |
| `unsupported` | backend cannot do the request (reserved for options added later, e.g. an M3 data-protection opt-in on a backend without it) | bug / config |
| `untrusted` | directory entry is not a regular file, or resolves outside the directory | fix deployment |
| `io` | other filesystem error (`code` = errno / Win32) | retry / report |
| `native` | other provider error (`code` raw) | report |

## 5. Portable guarantees

### 5.1 Names

| | Namespace | Key |
|---|---|---|
| grammar | reverse-DNS: `[a-z0-9-]+(\.[a-z0-9-]+)+` | segments `[a-z0-9._@+:-]+` joined by `/` |
| length | 3..=128 bytes | 1..=256 bytes |
| rejected | uppercase, `_`, empty label | uppercase, empty segment, leading/trailing `/`, `.` or `..` segment, NUL, non-ASCII |
| examples | `com.vortex.launcher`, `org.agni.pkg` | `primary/refresh-token`, `pkg.agnilang.org/alice@example.com`, `localhost:8080/ci` |

**Case:** Windows `TargetName` "is case-insensitive" (CREDENTIALW docs); Keychain `kSecAttrService/Account` and libsecret
attributes compare exactly. Lowercase-only names make all three agree with no folding rule. Callers lowercase
host names / emails themselves (`invalid_name` tells them).

### 5.2 Native mapping

| Backend | Identity of one entry |
|---|---|
| Windows | `CRED_TYPE_GENERIC`, `TargetName = "<namespace>/<key>"`, `UserName = key`, `Persist = CRED_PERSIST_LOCAL_MACHINE`, `Comment = "agni-syn/1"` |
| macOS | `kSecClassGenericPassword`, `kSecAttrService = namespace`, `kSecAttrAccount = key`, `kSecAttrLabel = "<namespace>/<key>"` |
| Linux | schema `org.agni.syn` (flags `NONE`), attributes `namespace`, `key`; label `"<namespace>/<key>"`; collection = `default` alias |

`LOCAL_MACHINE` not `ENTERPRISE`: a token must not roam to other machines with the profile.

### 5.3 Values and sizes

- Arbitrary bytes, length 0..=`MAX_VALUE_LEN` (2560). Embedded `0x00` preserved on every backend (Windows blob is
  a byte array; Keychain `kSecValueData` is `CFData`; libsecret uses the binary `SecretValue` API, never the
  `gchar*` password API, which stops at NUL).
- **2560 is the store contract on every OS.** It is the Windows `CRED_MAX_CREDENTIAL_BLOB_SIZE` (5 × 512). Checked
  before any native call. Reason: a launcher tested on Linux must not fail only on Windows users' machines.
- Token sizes in practice: OAuth refresh tokens from Google / GitHub / most IdPs are ≤ ~512 bytes; Entra ID refresh
  tokens are opaque and typically 1–2 KB; JWT access tokens with group claims can pass 2560 — store the refresh
  token and re-mint access tokens, don't store access tokens. Callers that hit the limit get `too_large`
  deterministically. Chunking across several entries is rejected for v1: it breaks single-call replacement (§5.5).
- Directory source has its own bound (default 64 KiB, max 16 MiB via `with_max_len`): it holds PEM keys and cert
  chains, and its threat is a misconfigured mount pointing at a huge file, not a native limit.

### 5.4 Directory leaf names and reads

- Leaf grammar: `[A-Za-z0-9_-][A-Za-z0-9._-]{0,127}` — no separator, cannot start with `.` (so `.`, `..`, `..data`,
  `..2025_01_01...` and dotfiles are unreachable). Case follows the filesystem (exact on Linux; Windows is
  case-insensitive — documented, not normalized).
- Windows-portable on every OS: no trailing `.` (Windows strips it, so `token.` would open `token`; a trailing space
  is already outside the grammar) and no reserved device stem, any case, bare or with an extension: `CON`, `PRN`,
  `AUX`, `NUL`, `COM0`-`COM9`, `LPT0`-`LPT9` (`nul.txt`, `Com1.log`). The stem is the leaf up to its first `.`.
  Reason: Win32 maps these names to devices in every directory, so `get("CON")` would open the console and can block;
  a leaf accepted on Linux must also be safe on Windows. Near-misses (`console`, `com10`, `x.nul`) stay valid.
- Trust: the **directory is trusted** (the deployment created it); the **lookup name is not** (it may come from
  config). Containment therefore comes from the leaf grammar, plus a check on the *opened* handle, all with std
  primitives (§10):
  ```agni
  var opts = OpenOptions.new();
  opts.read = true;
  opts.regular_only = true;                          // S-P2: FIFO / device / dir fail, open never blocks
  var file = try File.open_with(self.dir.view().join(leaf), &opts);
  let real = try file.final_path();                  // S-P3: path of the opened object
  if (!real.view().starts_with(self.root.view())) {  // component-wise; root = dir unless directory_within
      return err(Error { kind: .untrusted, code: 0 });
  }
  let size = (try file.metadata()).size;             // S-P4: exact-capacity buffer, cap check
  ```
  Checking the opened object (not the name) leaves no check/use race. Relative symlinks inside the directory
  (Kubernetes `token -> ..data/token`, `..data -> ..<timestamp>`) pass; absolute links out of it fail `untrusted`.
  No `O_NOFOLLOW`: it would reject the k8s layout, and `openat2(RESOLVE_BENEATH)` is Linux ≥ 5.6 only
  ([openat2(2)](https://man7.org/linux/man-pages/man2/openat2.2.html)).
  Windows long paths: `final_path` of a file past 260 bytes comes back `\\?\C:\...` while the root may be plain;
  std `starts_with` treats the two as one prefix (cairn `fix/path-verbatim-prefix-eq`); until that is on the
  toolchain Syn also compares both sides with `\\?\` dropped (`plain_form`, `directory.agni`).
- Hard links: a hard link in the directory to a file elsewhere passes containment (`final_path` names the
  link's own path). Inside the trust model: creating one needs write access to the directory, which only the
  deployment has (a writer can plant any file there anyway).
- Bytes are returned exactly: no trimming, no encoding check, CRLF kept. `strip_final_newline()` is an explicit,
  in-place opt-in for operator-typed files (`echo token > file`).
- One `get` = one open + read to EOF on one handle → one version of the file. Size cap enforced while reading
  (read up to cap + 1).

### 5.5 Replacement, races, retries

| Case | Windows | macOS | Linux (Secret Service) |
|---|---|---|---|
| `put` new or existing | one `CredWriteW` (create-or-overwrite by TargetName) | `SecItemUpdate`; on `errSecItemNotFound` → `SecItemAdd`; on `errSecDuplicateItem` → `SecItemUpdate` once | one `secret_service_store_sync`-equivalent `CreateItem(replace=true)` |
| two processes `put` same key | last writer wins, whole value | last writer wins | last writer wins (daemon serializes) |
| `put` fails | old value intact (single call) | old value intact (update is one call; add only when absent) | old value intact (daemon replaces only on success) |
| interrupted, retried | idempotent | idempotent | idempotent |
| `remove` missing | `ERROR_NOT_FOUND` → `ok(false)` | `errSecItemNotFound` → `ok(false)` | nothing cleared → `ok(false)` |

Syn never deletes before writing. Readers never see a partial value on any backend (each stores whole values).

**`create_if_absent` is not offered.** Atomic only on macOS (`SecItemAdd` → `errSecDuplicateItem`); `CredWriteW`
has no create-only mode, and Secret Service `replace=false` creates a duplicate item instead of failing. A
contract that holds on one of three backends is not portable. Filesystem create-only (`O_EXCL` / `CREATE_NEW`)
belongs to W4 (§9).

## 6. Backends

### 6.1 Platform matrix

| | Windows desktop | macOS (file keychain) | macOS (data protection) | Linux desktop | Directory source |
|---|---|---|---|---|---|
| storage | Credential Manager, user vault, DPAPI-protected by logon | `login.keychain-db` | iCloud-style data-protection keychain (local) | Secret Service daemon (gnome-keyring, KWallet, KeePassXC) `default` collection | files in operator dir (ramfs systemd, tmpfs k8s / swarm-Linux) |
| access identity | current user logon session | current user + item ACL (creating app's code identity) | access group from signed entitlement | any client on the user's session bus | file owner / mode / ACL; service user or service SID |
| deps | `advapi32` (linked) | `Security`, `CoreFoundation` (dlopen) | same + signing + entitlement | `libsecret-1.so.0`, `libglib-2.0.so.0`, `libgobject-2.0.so.0` (dlopen), session bus, daemon | none (libc / kernel32) |
| prompts | never | ACL "allow access" dialog for a different code identity; unlock dialog if locked | none for own group (unless `kSecAttrAccessControl` is set; Syn never sets it) | unlock prompt if collection locked; create-collection prompt if none | never |
| `.never` | no-op | fail instead of dialog → `locked` | n.a. → no dialog possible | preflight lock state, never call prompting paths → `locked` | n.a. |
| limits | blob 2560 B; no logon session for some service accounts → `unavailable` | unsigned CLI rebuilt = new identity → dialog each build; headless SSH: keychain often locked | needs signing + provisioning; unusable for unsigned CLI (`errSecMissingEntitlement`) | no isolation between same-user apps; no bus in CI/cron/ssh/containers | rotation per deployment (§7.2) |

### 6.2 Windows — Credential Manager

`CredWriteW(&CREDENTIALW{ Type=CRED_TYPE_GENERIC, TargetName, CredentialBlobSize, CredentialBlob, Persist }, 0)`,
`CredReadW(target, CRED_TYPE_GENERIC, 0, &out)` + copy + wipe blob + `CredFree`, `CredDeleteW(target, CRED_TYPE_GENERIC, 0)`.
UTF-16 names via `std::string::utf16` (as `std::os::windows::eventlog` does, `eventlog.agni:55-70`) (S4: see §14 —
ASCII names are widened byte by byte instead).

| Win32 result | Syn |
|---|---|
| `ERROR_NOT_FOUND` (1168) | `get` → `null`, `remove` → `false` |
| `ERROR_NO_SUCH_LOGON_SESSION` (1312) | `unavailable` ("Network logon sessions do not have an associated credential set"; also seen for some service accounts — unverified on MS Learn) |
| `ERROR_ACCESS_DENIED` (5) | `access_denied` |
| `ERROR_INVALID_PARAMETER`, `ERROR_BAD_USERNAME`, `ERROR_INVALID_FLAGS` | `native` (Syn validated first; indicates a Syn bug). Observed: an unknown `CredWriteW` flag bit returns 87, not `ERROR_INVALID_FLAGS` (S4) |

Scope: the credential set of "the logon session of the current token" (CredReadW docs). `CredWriteW` with an
existing TargetName+Type "replaces the existing one"; atomicity is not documented. S4 measured (Windows 11
Insider build 26300; may be build-specific): same-key replace vs a concurrent reader is never torn, never an
error, and a failed write keeps the old value; absent reads seen, cause unconfirmed (§4.1, §12). Overlapping
writes / deletes of **different** keys in one logon session lose updates: `CredDeleteW` returns TRUE and the entry
comes back, `CredWriteW` returns TRUE and the value is lost, `CredReadW` misses an existing key. Syn's
answer (§4.1): one process-wide lock around its Cred* calls + read-back verification in `put` / `remove`
(bounded, then `native`). Other processes in the same logon session can still race; Syn cannot fix that, so
callers doing sign-out should verify (§14). Security: protected against other users. **Not** protected against
other processes running as the same user — Microsoft documents no per-application ACL on generic credentials;
S4 confirmed an unrelated same-user process (PowerShell P/Invoke) reads a Syn entry's blob in clear (Syn claims
no isolation). TargetName, UserName, Comment and write time are visible to same-user processes, `cmdkey /list`
and Control Panel.

Docs: [CredWriteW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew),
[CredReadW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw),
[CredDeleteW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-creddeletew),
[CREDENTIALW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw).

### 6.3 macOS — Security.framework

Calls: `SecItemCopyMatching` (`kSecReturnData`, `kSecMatchLimitOne`), `SecItemUpdate`, `SecItemAdd`,
`SecItemDelete`, dictionaries built through CoreFoundation (`CFDictionaryCreate`, `CFStringCreateWithBytes`,
`CFDataCreateWithBytesNoCopy`). Loaded with `Library.open("/System/Library/Frameworks/Security.framework/Security")`
(absolute path; manual 17 line 612 lists system frameworks as a search root) — no ObjC runtime needed.

Two keychains. v1 uses the file keychain only; the data-protection opt-in is not in the v1 API (§13, §14) and
lands in M3 as an additive `StoreOptions` field with default `false`, once a macOS host can exercise it:

| | File keychain (default) | Data protection keychain (opt-in) |
|---|---|---|
| who can use it | any executable, signed or not | signed app whose entitlement lists the access group (`keychain-access-groups` / app ID prefix); missing → `errSecMissingEntitlement` (-34018) → `access_denied` |
| isolation | per-item ACL: creator's code identity has silent access; other apps trigger "allow access" dialog | enforced by access group: other teams' apps cannot see the item at all |
| W1 signed launcher | works; prompts if binary re-signed under a new identity | **recommended** |
| W2 unsigned / ad-hoc CLI | works; ACL trusts the creating binary's identity → a rebuild/upgrade likely prompts again (unverified on Apple pages; S13 checks) | unusable (no provisioning profile for CLIs, TN3137) |
| prompts | unlock (locked keychain, e.g. SSH session), ACL confirm | none (Syn sets no access control) |

TN3137: SecItem "defaults to targeting the file-based keychain"; the data protection keychain "is only available
in a user login context … You can't use it, for example, from a launchd daemon"; access groups "must be authorized
by a provisioning profile … not for command-line tools". This fixes D9 (file keychain default) and means W3 on
macOS uses the directory source, not the keychain.

`.never` — no documented flag is confirmed to stop the file-keychain *ACL "allow access"* dialog:
- `kSecUseAuthenticationUIFail` → `errSecInteractionNotAllowed` "if user authentication is needed", but Apple
  lists it as macOS 10.11–11.0 (deprecated) and a forum report says it does not work for passwords on Monterey.
- `LAContext.interactionNotAllowed` (via `kSecUseAuthenticationContext`) covers LocalAuthentication prompts;
  nothing says it covers keychain ACL dialogs.
- `SecKeychainSetUserInteractionAllowed(false)` documents suppressing "Unlock Keychain" dialogs (returns
  `errSecInteractionRequired`); deprecated, process-global.
Plan: set all three (the global one toggled around each Syn call under a Syn-wide lock, restored after).
Acceptance S13 must show no dialog for (a) locked keychain over SSH and (b) rebuilt unsigned binary; if (b) still
prompts, `.never` on macOS is documented as "unlock prompts suppressed, ACL prompts not", and `Store.get` from
an unsigned CLI is flagged in the CLI docs. Open item §12 Q4.

| OSStatus | Syn |
|---|---|
| `errSecItemNotFound` | `null` / `false` |
| `errSecInteractionNotAllowed`, `errSecInteractionRequired` | `locked` |
| `errSecUserCanceled` | `canceled` |
| `errSecAuthFailed` | `access_denied` |
| `errSecMissingEntitlement` | `access_denied` (access group not in entitlements) |
| `errSecNoSuchKeychain` | `unavailable` |
| other (incl. `errSecNotAvailable`, which means "no trust results", not "no keychain") | `native` |

Numeric values come from `SecBase.h` at implementation time (not confirmed on the doc pages).

Visible metadata: service, account, label, dates are readable by same-user apps (file keychain:
`SecItemCopyMatching` with `kSecReturnAttributes` needs no ACL approval; the secret data does).

Docs: [SecItemAdd](https://developer.apple.com/documentation/security/secitemadd(_:_:)),
[TN3137 On Mac keychain APIs and implementations](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains),
[kSecUseDataProtectionKeychain](https://developer.apple.com/documentation/security/ksecusedataprotectionkeychain),
[keychain-access-groups](https://developer.apple.com/documentation/bundleresources/entitlements/keychain-access-groups),
[LAContext.interactionNotAllowed](https://developer.apple.com/documentation/localauthentication/lacontext/interactionnotallowed),
[kSecUseAuthenticationUIFail](https://developer.apple.com/documentation/security/ksecuseauthenticationuifail),
[SecKeychainSetUserInteractionAllowed](https://developer.apple.com/documentation/security/seckeychainsetuserinteractionallowed(_:)),
[errSecMissingEntitlement](https://developer.apple.com/documentation/security/errsecmissingentitlement),
forum report on UIFail: <https://developer.apple.com/forums/thread/859082>.

### 6.4 Linux — Secret Service via libsecret

Packaging: no link-time dependency. `Library.open("libsecret-1.so.0")` (+ glib/gobject for `g_error_free`,
`g_hash_table_*`, `g_object_unref`). Distros: `libsecret-1-0` (Debian/Ubuntu), `libsecret` (Fedora/Arch), installed
by default on GNOME/KDE desktops, usually absent on servers and slim containers. Missing → `unavailable` at `open`.
Rejected: linking `-lsecret-1` (a missing lib would stop *every* Syn user, including W3 servers that never touch
the store, from starting) and speaking D-Bus directly (re-implements session encryption + prompts; ~3x code).

Calls, binary-safe (binary password API exists since 0.19): `secret_service_get_sync(SECRET_SERVICE_OPEN_SESSION)`;
lookup by `secret_service_search_sync(schema, attrs, SECRET_SEARCH_NONE)` (never `SECRET_SEARCH_UNLOCK` = 4,
"Unlock locked items while searching") → `secret_item_get_locked` → if locked: `.never` → `locked`, `.allow` →
`secret_service_unlock_sync` (may prompt) → `secret_item_load_secret_sync` → `secret_value_get(&len)` → copy →
`secret_value_unref`; store by `secret_collection_for_alias_sync("default")` → `secret_collection_get_locked`
check → `secret_service_store_sync` (same attributes "update existing item") with
`secret_value_new(bytes, len, "application/octet-stream")`; clear by `secret_service_clear_sync` (docs: removes
*unlocked* matches → a locked match is reported as `locked`, not as removed). Every call "may block
indefinitely" per libsecret docs → Syn runs them on the caller's thread; GUI apps call from a worker thread.

| Condition | Detection | Syn |
|---|---|---|
| lib absent | `DylibError.missing` | `unavailable` (`open`) |
| no session bus (CI, cron, ssh, containers) | `G_IO_ERROR` / `G_DBUS_ERROR` from `secret_service_get_sync` | `unavailable` |
| no Secret Service owner / activation fails | `G_DBUS_ERROR_SERVICE_UNKNOWN` | `unavailable` |
| default collection locked, `.never` | `secret_collection_get_locked` / `secret_item_get_locked` | `locked`, no prompt issued |
| no default collection, `.never` | alias lookup returns `NULL` (creating one prompts) | `locked` |
| prompt dismissed (`.allow`) | `SECRET_ERROR` / `G_IO_ERROR_CANCELLED` | `canceled` |
| item not found | empty search result | `null` / `false` |

`.never` guarantee: Syn issues no `Unlock`, never passes `SECRET_SEARCH_UNLOCK`, and checks lock state before
`CreateItem`. libsecret docs do not state whether the sync store path prompts on a locked collection, hence the
preflight. Residual race: a collection that locks between check and write can make the daemon return a prompt
that libsecret's sync API then runs. Accepted (an unlocked keyring would have to lock mid-call on an unattended
machine); documented. S10 verifies with `dbus-monitor` that no `Prompt` call happens under `.never`.

Security: Secret Service has **no per-application isolation** (the spec defines none; Syn claims none): any
process of the same user on the session bus can search and read any unlocked item, including Syn's. Item
attributes and labels are searchable metadata, readable without unlocking secrets. Transport encryption (session
from `OPEN_SESSION`) only protects against bus snooping.

Docs: [libsecret API](https://gnome.pages.gitlab.gnome.org/libsecret/),
[Secret Service API spec](https://specifications.freedesktop.org/secret-service-spec/latest/).

### 6.5 Directory source — deployments

| Deployment | Provisioned by | Readable by | Replaced by | Path reaches server | Rotation seen |
|---|---|---|---|---|---|
| systemd `LoadCredential=` / `LoadCredentialEncrypted=` / `ImportCredential=` (not `SetCredential=` for secrets: docs say non-sensitive only) | operator (unit file, `systemd-creds encrypt`, TPM2 / host key) | "restricted to the service's user"; read-only, non-swappable ramfs | operator edits source + restarts; "immutable during the service runtime" | `$CREDENTIALS_DIRECTORY`, or specifier `%d` ("Credentials directory") in the unit | on service restart only |
| Kubernetes secret volume | cluster operator (Secret object, ≤ 1 MiB) | container (mode from `defaultMode`); kubelet keeps data in tmpfs | `kubectl apply`; kubelet rewrites files via its atomic writer (`..data` symlink swap — upstream `atomic_writer.go`, not on the docs page) | mount path in pod spec → flag | next `get`, "eventually consistent": kubelet sync period + cache delay; **never** for `subPath` mounts; immutable Secrets never change |
| Docker swarm secrets | operator (`docker secret create`, ≤ 500 KB, cannot be updated) | Linux: `/run/secrets/<name>`, in-memory fs; Windows: `C:\ProgramData\Docker\secrets`, **clear text on the container's root disk**; default readable by all in container | new secret name + `service update --secret-rm/--secret-add` (task restart) | Linux: `/run/secrets` → `syn::directory`. Windows: entries are symlinks into `C:\ProgramData\Docker\internal\secrets` (docs: "an implementation detail which should not be relied upon"), outside the dir → plain `directory` fails every `get` `untrusted`; use `syn::directory_within("C:\ProgramData\Docker\secrets", "C:\ProgramData\Docker")` | on restart |
| Docker Compose secrets | operator (`file:` source on host) | bind-mounted single file at `/run/secrets/<name>` | host file; a host-side rename-replace is not seen (bind mount pins the inode) | `/run/secrets` | on container recreate |
| Linux protected dir | operator / config mgmt | service user (`0700` dir, `0400` files, owner = service user) | operator, by atomic rename into place | config flag | next `get` |
| Windows protected dir | operator / installer | ACL: `SYSTEM`, `Administrators`, `NT SERVICE\<svc>` read; inheritance off | operator, by atomic rename (`MoveFileEx REPLACE_EXISTING`) | config flag | next `get` |

Syn caches nothing: callers that want rotation call `get` again (e.g. on re-registration). Editors that rewrite a
file in place can be observed mid-write; the doc tells operators to replace by rename. Syn does not check file
modes (k8s `0644` inside a private container is fine); a mode policy is a deployment concern.

Docs: [systemd credentials](https://systemd.io/CREDENTIALS/),
[systemd.exec Credentials](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html#Credentials),
[Kubernetes Secrets](https://kubernetes.io/docs/concepts/configuration/secret/),
[systemd.unit specifiers](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html),
[Docker swarm secrets](https://docs.docker.com/engine/swarm/secrets/),
[Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/),
[SERVICE_SID_INFO](https://learn.microsoft.com/windows/win32/api/winsvc/ns-winsvc-service_sid_info),
[service accounts](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/manage/understand-service-accounts).
Windows service: give the service an unrestricted service SID (`sc sidtype <svc> unrestricted`, effective next
start), then grant `NT SERVICE\<svc>` read on the directory with inheritance disabled; this works for virtual
accounts and LocalService alike, so no Credential Manager (and no logon-session vault) is needed for W3.

## 7. Package layout

```
packages/syn/
  agni.toml                 [package] name = "syn"; [target.windows-x64|arm64] libraries = ["advapi32"]
  README.md  ROADMAP.md  STATE.md  LICENSE
  docs/architecture/syn.md
  src/lib.agni                 module syn: open, open_with, directory, re-exports
  src/secret.agni              SecretBytes (wipe = std::memory::secure_zero)
  src/error.agni               Error, ErrorKind
  src/name.agni                namespace / key / leaf validation
  src/store.agni               Store, StoreOptions, Interaction, Provider
  src/directory.agni           DirectorySource (portable half: cap, grammar)
  src/backend/memory.agni
  src/backend/win32/credman.agni      @target::os("windows") — extern C CredWriteW/CredReadW/CredDeleteW/CredFree
  src/backend/macos/keychain.agni     @target::os("macos")   — dylib Security + CoreFoundation
  src/backend/linux/libsecret.agni    @target::os("linux")   — dylib libsecret/glib/gobject
  (directory source is portable code over std::fs S-P2..S-P4: no per-OS file)
  tests/  (secret.agni, names.agni, memory_store.agni, native_store.agni, directory.agni, headless.agni; fn main(): i32)
  examples/launcher  examples/cli  examples/server
```

Each `backend/<os>/*.agni` declares the same private `Backend` type; `store.agni` imports it under the matching
`@target`, as veyl `lib.agni:143-162` does for its platform modules (S4: see §14 — the stateless Windows backend
has no `Backend` type; `Store` dispatches on its `provider` field). All raw `extern C` / symbol tables stay private
to their backend file (veyl AGENTS rule: raw OS ABI private).

## 8. Decision record

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Store values capped at 2560 B on every OS | write-once portability; Windows hard limit | per-backend limits (Linux-tested apps break on Windows); chunking (loses single-call replace) |
| D2 | Lowercase-ASCII names, reverse-DNS namespace | removes case divergence (Win insensitive vs Mac/Linux exact) | case folding (Unicode rules, surprises) |
| D3 | `Interaction.never` is the default; GUI opts into `.allow` per store | a hang in CI is worse than an error in a GUI | default allow (W2 hangs); per-call flag (noise on every call) |
| D4 | `get` → `T?` everywhere; `require` only on `DirectorySource` | absence is normal for W1/W2, fatal for W3 required creds; `require` saves `try (try s.get(n)).ok_or(..)` and gives a uniform `missing` | `require` on Store (no caller) |
| D5 | No silent fallback, ever (native → memory/file/env) | spec; a fallback hides where a secret lives | auto plaintext file (forbidden) |
| D6 | Directory source trusts the dir, not the name; verifies the opened handle (std S-P2..S-P4) | k8s `..data` symlinks must work; untrusted names must not escape | `O_NOFOLLOW` (breaks k8s); `openat2 RESOLVE_BENEATH` (Linux ≥ 5.6 only); private `extern C` in Syn (duplicates std::sys, 2 OS files) |
| D7 | No provider interface; `Provider.memory` instead | only consumer need is test doubles; `&I`-only dyn (no owned trait objects) would force callers to hold a borrowed provider next to its owner | `interface SecretStore` |
| D8 | Linux + macOS backends loaded with `std::dylib`; Windows linked | servers/CLIs start without desktop libs; matches veyl practice | hard link to libsecret / frameworks |
| D9 | macOS default = file keychain; data protection opt-in | only one works for unsigned CLIs; no automatic switching (would split items between two keychains) | auto-detect entitlement |
| D10 | Heap-backed `SecretBytes`, own type in v1, wiped by std `secure_zero` | moves copy a pointer; AWS-LC-free wipe | reuse `std::sql::wire::secret::Secret` now (driver-internal, pulls AWS-LC via `crypto::cleanse`); promote to std later (§10 S-P7) |
| D11 | No `create_if_absent`, no enumeration, no identity key in v1 | not atomic on 2 of 3 backends; no workflow needs listing; W4 needs std fs additions | — |

## 9. W4 — server-generated identity key (deferred to M4)

Needs: a writable, durable, private location owned by the service identity (systemd `StateDirectory=` →
`/var/lib/<svc>` 0700; Windows `%ProgramData%\<app>` ACL'd to the service SID; container persistent volume — not
a secret mount, those are read-only and tmpfs).

Creation must be atomic and must not race a second instance:
1. generate key; create `dir/.<name>.<random>.tmp` with `OpenOptions { write, create_new, mode: 0o600 }`
   (S-P5; `O_CREAT|O_EXCL` refuses symlinks; Windows `CREATE_NEW` inherits the dir ACL); write; `sync_all`.
2. publish without replace: `fs::rename_noreplace(tmp, final)` (S-P6) → `already_exists` means another
   instance won: remove ours, read theirs.
3. `fs::sync_dir(dir)` (exists, `fs.agni:465`).

Missing-vs-first-start cannot be inferred from the key directory alone (wiping it removes any marker too). The
caller states intent: `identity::load_or_create(dir, name, .first_start)` for an explicit `server init` /
first-boot path, `identity::load(dir, name)` for normal start → missing = `missing`, **never** regenerate (a
silent new identity breaks registration and looks like impersonation). An external record (registration in the
directory service, DB row with the public-key fingerprint) is what lets the server know it should already have a key.

Why not v1: needs S-P5 + S-P6 (today `create_new` gives `0666 & ~umask` — often world-readable — and
`fs::rename` always replaces, `fs.agni:38-53, 309`); W1–W3 don't need it.

## 10. Package boundaries — std primitives Syn needs

Syn is designed assuming S-P1..S-P4 land in cairn std before M1 (small, separate cairn steps, user-approved).
None is secret-specific except S-P1; each is useful to any std user.

**S-P1 `std::memory::secure_zero`** — v1, needed by `SecretBytes`.
```agni
// std/memory/cleansing.agni, re-exported from std::memory (core layer: no allocator, no AWS-LC)
pub fn secure_zero(bytes: SliceMut<u8>);
```
Sets every byte to 0; the stores are never elided, merged into a later write, or moved after the return (Spec
§15 Raw memory rule 6 + `compiler_fence(.seq_cst)`). Empty slice = no-op. Not atomic, no inter-thread ordering.
Impl, all targets: the existing `cleanse_ptr` loop (`cleansing.agni:53-63`), widened to aligned `u64` volatile
stores for the middle of the slice (each still one access, rule 6). Rejected per-OS calls: `SecureZeroMemory` is
an inline header function, not a linkable symbol; `explicit_bzero` is glibc ≥ 2.25 / BSD only; `memset_s` needs
Annex K (`__STDC_WANT_LIB_EXT1__`) on macOS. One Agni loop = same guarantee everywhere, no libc dependency.
`Cleansing.free/realloc` and `std::sql::wire::secret::Secret` then call it (drops AWS-LC from the SQL secret path).

**S-P2 `OpenOptions.regular_only: bool`** (`std/fs.agni`) — v1, directory source.
Open succeeds only on a regular file; never blocks on a FIFO. Other kinds fail `is_a_directory` (dir) or
`invalid_input` (FIFO, socket, device), `code` 0. POSIX: `open(.., O_NONBLOCK)` → `fstat` → not `S_ISREG` → close +
fail → else clear `O_NONBLOCK` with `fcntl(F_SETFL)`. Windows: `CreateFileW` → `GetFileType == FILE_TYPE_DISK` and
`GetFileInformationByHandle` without `FILE_ATTRIBUTE_DIRECTORY`. Symlinks are followed (that is the point).

**S-P3 `File.final_path(self: &Self): Path fails io::Error`** — v1, containment check.
Absolute, symlink-free path of the opened object. Linux `readlink("/proc/self/fd/N")` (no `/proc` → `not_found`,
documented; Syn maps to `untrusted` with the code, never skips the check); macOS `fcntl(F_GETPATH)`; Windows
`GetFinalPathNameByHandleW(FILE_NAME_NORMALIZED | VOLUME_NAME_DOS)` with the `\\?\` prefix stripped to match
`fs::canonical`. A file unlinked after open (Linux readlink appends " (deleted)") → `not_found`. Syn retries the
whole `get` once on that: kubelet may delete the old `..<timestamp>` dir between our open and the check.

**S-P4 `File.metadata(self: &Self): Metadata fails io::Error`** — v1, exact-size read + cap.
Same `Metadata` as `fs::metadata` (`fs.agni:607`) from the handle: POSIX `fstat`, Windows
`GetFileInformationByHandle` (already bound privately at `sys/windows.agni:87`).

**S-P5 `OpenOptions.mode: u32`** (default `0o666`) — W4 only. POSIX permission bits passed to `open(O_CREAT)`
(umask still applies); ignored on Windows (inherits dir ACL, documented).

**S-P6 `fs::rename_noreplace<ref P, ref Q>(from: P, to: Q) fails io::Error`** — W4 only.
Atomic rename that fails `already_exists` if `to` exists. Linux `renameat2(RENAME_NOREPLACE)` (3.15 / glibc 2.28;
fs support varies) with fallback `link(from, to)` + `unlink(from)` on `EINVAL`/`ENOSYS`; macOS
`renamex_np(RENAME_EXCL)`; Windows `MoveFileExW` without `MOVEFILE_REPLACE_EXISTING`
([renameat2(2)](https://man7.org/linux/man-pages/man2/renameat2.2.html), [linkat(2)](https://man7.org/linux/man-pages/man2/linkat.2.html)).

Not needed (checked): `O_NOFOLLOW` / no-follow open (would break k8s mounts; `create_new` already refuses
symlinks per `fs.agni:49-51` and [open(2)](https://man7.org/linux/man-pages/man2/open.2.html)); `openat` / dir handles
(directory is trusted); `mlock` (§4.5).

Later / outside Syn:

| Item | Home | Status |
|---|---|---|
| S-P7 public `SecretBytes` in std (merge with `std::sql::wire::secret::Secret`) | std | after Syn v0.1 proves the API; then `PgConfig.password` takes Syn output with no copy and Syn re-exports |
| S-P8 secret-aware HTTP header (`bearer_auth` without plain `String`) | std::http | follow-up |
| native store backends, name rules, directory source | Syn | v1 |
| cloud vaults, encrypted-file store, TPM / Secure Enclave keys, enumeration | later packages / Syn v2 | no workflow needs them |

## 11. Security review checklist (per step)

Bound every size at the boundary (names ≤ limits before UTF-16 conversion; values ≤ 2560 before `CredWriteW`;
directory reads ≤ cap + 1); every native buffer wiped + freed on every exit (including error paths); no secret,
key or path in `Error`; `Library.open` by bare soname / absolute framework path only; no `unsafe` outside
`backend/`; fuzz name validators; test each mitigation (§ROADMAP acceptance lines).

## 12. Verification plan and open questions

Tests per ROADMAP acceptance lines: native round trips (0, 1, 2560 B, all byte values, embedded zeros), missing
vs locked vs unavailable, `.never` with locked stores (Linux container with a locked gnome-keyring; macOS SSH),
replacement failure keeps old value, retry after kill between calls, headless startup for W3 in systemd VM /
Docker / kind / Windows service. Wipe check: one O2 build + disassembly grep that the volatile store loop remains.

Resolved (user 2026-12-08, all per recommendation):
- Q1 2560 B cap on every OS (D1). No per-OS override in v1.
- Q2 S-P1..S-P4 land in cairn as one std step before Syn M1. S-P7 (`SecretBytes` in std) after Syn v0.1 (M4).
- Q3 v0.1 ships without Linux Secret Service (Windows store + directory source); M2 follows.
- Q4 Still open: needs a macOS host; settled in S13.
- Q5 Accepted, documented: unsigned macOS CLI may re-prompt after upgrade under `.allow`, gets `locked` under `.never`.

Claims not confirmed on vendor pages (verify in the named step):
- ~~same-user processes can read Windows generic credentials~~ confirmed on Windows 11 build 26300 (§6.2, §14)
- `CredWriteW` replace atomicity (S4): no torn values for one key on Insider build 26300; absent reads open
  (next item). **New finding**:
  overlapping writes / deletes of different keys in one logon session lose updates (deletes undone, writes
  lost) — Syn locks + verifies in-process, cannot fix cross-process races (§4.1, §6.2, §14). May be
  build-specific: recheck on a release build
- Same-key replace vs a concurrent reader, no other Syn writer: absent reads still seen on this machine (7 of
  10 `agni test` runs, 1 of 6 inline-only runs); the verifier's probe measured 0 absent in ~17k reads. Cause
  unconfirmed (cross-process writer in the logon session, or same-key non-atomicity); `get` may return null
  for an existing key while any write happens (§4.1). Investigate on a quiet machine with
  `SYN_TEST_STRICT_REPLACE=1`
- `ERROR_NO_SUCH_LOGON_SESSION` for service accounts beyond network logons (S4): **still unverified** — needs an
  elevated run (S4U task / service); registering an S4U task as a standard user is `Access is denied`
- file-keychain ACL re-prompt after rebuilding an unsigned binary; which flag suppresses it; SSH-session
  keychain behaviour; OSStatus numeric values (S12, S13)
- libsecret sync store prompting on a locked collection; `SecretValue` wiping; soname `libsecret-1.so.0`
  (Fedora package list, not GNOME docs); error domains for "no session bus" (S9, S10)
- Kubernetes `..data` symlink swap (upstream source, not docs) and `defaultMode` (S5)
- systemd `%d` resolved inside `ExecStart=` (specifier table lists `%d`, ExecStart page not checked) (S7)

## 13. Smallest shippable version

**v0.1 = `SecretBytes` + `Error` + `Store` (Windows Credential Manager + `Provider.memory`) + `DirectorySource`
(portable, on std S-P1..S-P4).** That serves W3 on every OS and W1/W2 on Windows; Linux (M2) and macOS (M3, blocked on
cairn macOS host) follow without API change. Removed from v1, with reasons:

- `Store.backend()` (and the public `Backend` enum) — dropped (Error already says why); add only if the CLI needs
  it for diagnostics.
- `StoreOptions.macos_data_protection` — dropped: can't be exercised until M3; add then (additive field with default).
- `DirectorySource.with_max_len` — default 64 KiB covers tokens and PEM; add on first real need.
- `SecretBytes.strip_final_newline` — kept: without it every W3 caller re-implements it with a copy.
- `Provider.memory` — kept: the cheapest way for W1/W2 to test sign-in/out logic in headless CI.
- provider interface, `create_if_absent`, enumeration, identity keys, cloud vaults — out (D7, D11, §9).

## 14. Implementation notes

M0 (S0–S3, 2026-12-08):
- Entry module is `module lib;` (toolchain convention, `agni new --lib`); callers still `import syn;`.
  Files per §7: `secret.agni`, `error.agni`, `name.agni`, `store.agni`, `backend/memory.agni`.
- `Error.description()` = fixed kind text (`"syn: locked"`): `Describe` returns a borrowed `StringView`, so a
  `Copy` error cannot format its `code` into it. `code` stays a public field.
- `ErrorKind`, `Interaction`, `Provider` implement `ops::Eq` (enums need a hand-written `eq`).
- Extra public items: `validate_namespace` / `validate_key` / `validate_leaf`, `NAMESPACE_MIN_LEN` / `_MAX_LEN`,
  `KEY_MAX_LEN`, `LEAF_MAX_LEN`, `Store.namespace()`, `Store.interaction()`, `Error.of(kind)`.
  `SecretBytes.from_list` is `pub(pkg)` (backends read straight into the list).
- `StoreOptions.macos_data_protection`, `Store.backend()` and the public `Backend` enum dropped per §13 (review
  fix: no v1 surface that cannot be exercised; both are additive later). `.native` → `unavailable` until M1 lands
  a backend.
- Memory store: `Mutex<Map<String, SecretBytes>>`; `get` returns a copy, replaced / removed values wipe on drop
  (inline test in `backend/memory.agni` with the `pub(pkg)` test-only `FreeSpy` / `filled` from `secret.agni`).
- Language-enforced (tested): not `Copy` (`let b = a;` → E0205, `T: Copy` bound → E0102), no `==` (E0102),
  no `clone` (E0100), private field unreachable (E0111), `meta::fields` from another package sees 0 fields,
  `$"{s}"` prints `SecretBytes(redacted)`. Drop / reassignment wipe proven with a spying allocator that reads
  the block at `free`; `wipe` / `strip_final_newline` proven by raw-pointer reads (inline tests, `secret.agni`).
- Drop / `wipe` zero the whole capacity, not only `len()`: S4/S5 staging buffers (and `truncate`) can leave old
  bytes in spare capacity. Reached soundly with `ArrayList.resize_zeroed(capacity)` (never reallocates) then
  `secure_zero`, so `from_list` needs no `capacity == len` precondition. Tested with a stale 48-byte tail
  (spy at `free` + raw-pointer read); both tests fail on the old len-only wipe.
- Leaf grammar tightened beyond §5.4's original regex (review fix): Windows device stems (`CON`, `nul.txt`,
  `COM0-9`, `LPT0-9`, any case) and a trailing `.` are rejected on every OS. `tests/names.agni` covers them plus
  near-misses; the leaf list fails (exit 301) on the old validator. S5 acceptance: `get("CON")` must not block.
- Compile-fail fixtures: `tests/reject/*.agni` (`// expect-error: E####`), run by `tools/check.py` with all
  six `--target` checks and `agni test`.
- Compiler issue seen (cairn): `if let v = found` with `found: SecretBytes?` bound by `ok(found)` should be
  E0205 (needs `move` / `&found`) and is in a plain function, but inside nested `for` loops over arrays it
  reached lowering as E9000 "unchecked resource copy reached lowering". Tests use `if let v = &found`.

S4 Windows Credential Manager (2026-12-08):
- `src/backend/win32/credman.agni` (`@target::os("windows")`): private `c struct CredentialW` (x64/ARM64 layout pinned
  by `static_assert`: 80 B, blob at 40, UserName at 72) + `extern C` Cred* / `GetLastError`. `advapi32` via
  `[target.windows-x64|arm64] libraries` in `agni.toml` (lock digest changed with it).
- No private `Backend` type (deviation from §7): the Windows backend is stateless, so `Store` keeps a `provider`
  field and dispatches with `@target::os("windows") { .. }` blocks; other targets fall through to `unavailable`
  (never constructed: `open_with` refuses `.native` there). Revisit when M2 needs per-store `Library` state.
- Names widened byte-by-byte to UTF-16 instead of `std::string::utf16`: validated names are lowercase ASCII, so
  the widening is exact and has no failure path. Names are not secret: not wiped.
- `put` points `CredentialBlob` at the caller's slice (no staging copy, nothing to wipe). `get`: `take_blob`
  checks `CredentialBlobSize` against 2560 before touching the bytes (over → `too_large`, reported block still
  wiped, no copy), copies into an exact-capacity `SecretBytes`, wipes the LSA block with `secure_zero`, then
  `CredFree` runs on every path (`take_blob` returns `SecretBytes?`, never fails or panics on input). NULL blob
  with size > 0 → `native`.
- Error map (`map_win32`, inline test): 1312 → `unavailable`, 5 → `access_denied`, rest → `native` + raw code.
  `ERROR_NOT_FOUND` is handled before it (`get` null, `remove` false).
- Vendor checks on Windows 11 build 26300: an unknown `CredWriteW` flag bit gives 87 (`ERROR_INVALID_PARAMETER`),
  not the documented `ERROR_INVALID_FLAGS`; `Persist = 0` gives 87; both leave the old value readable. A
  PowerShell P/Invoke `CredReadW` (other process, same user) read a Syn blob in clear plus UserName / Comment /
  Persist = 2 — no per-app isolation, as §6.2 says.
- Lost updates (verifier, Insider build 26300): `agni test` runs test blocks in parallel, so the three live
  inline tests (failed write, identity, replace) overlapped on different keys. Credential Manager then lost
  updates: `remove` TRUE and the entry came back, `put` ok and the value lost, `get` null for an existing key.
  Overlap explained the `remove` → false right after a successful `get`, and was first suspected for the
  absent reads in the replace test (one run: 495 of ~6,000 reads). After serializing, the replace test still
  saw absent reads (7 of 10 runs); the verifier's probe saw 0 in ~17k reads. Cause unconfirmed (§4.1, §12).
  Fixes: live tests `@test::serial`; replace test asserts zero absent reads only under
  `SYN_TEST_STRICT_REPLACE=1` (below); live tests assert `get` → null after `remove`; `credman` wraps every Cred* call in a process-wide
  `Once<Mutex<u8>>` lock; `put` reads back + compares length and bytes (≤ 3 writes), `remove` reads back +
  deletes again (≤ 3 deletes), then `native` code 0. Cross-process races stay possible (§4.1).
- Replace test: 300 alternating 2560 B / 7 B writes vs a reader thread that reads until the writer is done
  (both values must be seen); the first version (fixed 300 reads) finished long before the writer and barely
  overlapped. Its threads call the unlocked `write_raw` / `read_unlocked`: through `put` / `get` the
  process lock serializes them and the reader never overlaps a write (measured: overlap assert fails).
  Asserted: no failed write, no torn value, no error, both values seen. Absent reads are printed
  (`syn replace test: absent reads = N`) and asserted zero only with `SYN_TEST_STRICT_REPLACE=1` (lead
  decision: after serial tests, 7 of 10 runs still saw absent reads here).
- Probe parity: `write_raw` writes `Type = CRED_TYPE_GENERIC`, `Persist = CRED_PERSIST_LOCAL_MACHINE`,
  `CredWriteW` flags 0 — the same Type / Persist the verifier's C# probe used (per its report; the probe source
  in `C:/repos/tmp/s4v` was deleted, so its flags / Comment / UserName could not be compared). Syn also sets
  `Comment = "agni-syn/1"` and `UserName = key`, no attributes, no alias.
- TODO: move the replace test back to `std::thread` (out of raw `CreateThread`) once the cairn thread E0102
  bug below is fixed (tracked by the F3 builder).
- Not verified: `ERROR_NO_SUCH_LOGON_SESSION` under a service / S4U logon (§12): needs elevation. Manual check:
  register an S4U scheduled task (elevated) running a program that does `put` + `remove`; expect `unavailable`
  and no hang. ROADMAP S4 second acceptance line stays open for that run.
- Tests: inline (`credman.agni`: map, blob copy + wipe, oversize refused + wiped, NULL blob, failed write keeps
  old value, raw identity read-back per §5.2) and `tests/native_store.agni` (random namespace
  `org.agni.syn-test.r<hex>`, every key removed + confirmed absent at the end). Wipe and cap guards shown to
  fail on mutated code (wipe line removed → "source wiped" fails; cap check removed → "oversize blob refused"
  fails). Unicode names are outside §5.1 → `invalid_name` (keys and namespace), tested.
- The `.native` → `unavailable` assertion moved from `tests/memory_store.agni` to `tests/native_store.agni`'s
  posix branch.
- Review fixes: success of `CredWriteW` / `CredDeleteW` is decided by the `BOOL` (`write_outcome` /
  `delete_outcome`), so FALSE with `GetLastError() == 0` is `native` code 0, not success (unit test fails on the
  old last-error logic). `credman::put` refuses > 2560 B itself (`too_large`, no `u32` truncation).
  `native_store` sweeps `org.agni.syn-test.*` entries older than 10 min (`CredEnumerateW`, count capped at
  100k) before its run; younger entries may be a concurrent run's. Manual: `cmdkey /delete:<target>`.
- Toolchain bug (cairn `build-release/agni.exe` of 2026-12-08 19:52): any `std::thread::start` / `scope`
  closure in this package's tests fails to compile with `thread.agni:243:35` (or `:526:35` for `scope`) `E0102
  internal: a bounded &F as &Fn in a generic instance got std::thread::$closure0$env<R, F>` — reproduced with a
  6-line `thread::start(fn [move x](): u64 { ... })` test; `agni clean` / fresh cache dir do not help;
  `--no-incremental` gets past it but then `tests/memory_store.agni` hits `E9000 internal error: negative local
  symbol in borrow checking` (also with the newer `build/agni.exe`). So the replacement test lives in
  `credman.agni`'s inline tests and starts its two threads with raw `CreateThread` (`export C fn` bodies that only
  count, never panic). Move it back to `std::thread` once cairn fixes the bug.

S5 `DirectorySource` (2026-12-08):
- `src/directory.agni`, portable (no per-OS file). `directory(path)` = `fs::canonical` + `fs::metadata` is-dir
  (else `io`, code 0; a missing path → `io` with the OS code). `get(name)`: `leaf_ok` (§5.4) before any file
  system call → open `regular_only` → `File.final_path` component-wise `starts_with` the canonical dir →
  `File.metadata` (`is_file`, size ≤ cap) → bounded read. `require` = `get` + `missing` (the brief's
  "not_found" is `ErrorKind.missing`).
- Error map: open `not_found` → `null` (a dangling link too); `is_a_directory` / `invalid_input` (FIFO,
  socket, device) → `untrusted`; `permission_denied` → `access_denied`; rest → `io`; `code` = OS code.
  `final_path` `not_found` (file unlinked after open: kubelet deleting the old `..<ts>` dir; or no `/proc`)
  → the whole `get` is retried once, a second miss fails `untrusted` with the code (check never skipped).
- Read: straight into the `SecretBytes` allocation (`pub(pkg)` `with_capacity` / `fill` / `grow_to` in
  `secret.agni`). Capacity = handle size + 1 (not exactly the size, §4.5): the end-of-file read then needs no
  grow. A file that grew since `metadata` grows the block (×2, capped at cap + 1); `grow_to` wipes the old
  block before freeing it. At cap + 1 bytes → `too_large`; the partial buffer is wiped on drop. No staging
  buffer exists outside `SecretBytes`.
- No automatic newline strip (§5.4: bytes returned exactly; the brief's "strip one final newline" is the
  existing opt-in `SecretBytes.strip_final_newline`, which wipes the stripped bytes). Tested via `get`.
- Cap fixed at 64 KiB (`with_max_len` stays out per §13). Extra public items: `DIRECTORY_MAX_LEN`,
  `DirectorySource.path()` (canonical dir view, diagnostics).
- Tests `tests/directory.agni` (fresh temp dir; exit code = failing check): exact bytes (NUL, CRLF, 0xFF),
  empty file = present + empty, rewrite seen on next `get`, missing → `null` / `missing`, cap ok / cap + 1
  `too_large`, `strip_final_newline` LF + CRLF, 21 bad names (`..data`, `.hidden`, `a/b`, `a\b`, `C:token`,
  `CON`, `nul.txt`, `Com1.log`, `token.`, ..) → `invalid_name` with the target files present (on POSIX real
  files named `CON` / `nul.txt` / `token.` exist and are still refused), near misses valid; subdir →
  `untrusted`; POSIX FIFO (`/usr/bin/mkfifo`) → `untrusted`, no hang; absolute link out, relative `../` link
  out, file link through a dir link out → `untrusted`; k8s `name -> ..data/name`, `..data -> ..ts` accepted;
  POSIX `..swap` rotation race: a `/bin/sh` child does 1000 kubelet-style swaps (new `..v<i>`, symlink +
  `mv -T` over `..swap`, `rm -rf` old) while ≥ 10k `get`s run, every read = one whole version.
- Ran: windows-x64 (host, symlinks available: Developer Mode) and linux-x64 (WSL Ubuntu, cairn main built
  in a scratch copy) — gate PASS on both. macOS: code path is the same portable code over std
  (`F_GETPATH`), untested; the swap race uses GNU `mv -T` and would need a BSD variant there.
- Fail-on-old-code (mutation, each alone): no leaf check → exit 60; old leaf validator without device stems
  → 60; no containment → 91; no `regular_only` + no `is_file` → 81; no `regular_only` alone → Linux FIFO
  test hangs (killed at timeout); no cap (×1000) → 43; `grow_to` without wipe → secret inline test fails;
  no unlink retry → Linux swap race exit 124. Both OSes except the POSIX-only FIFO / race rows.
- Compiler issues seen (cairn): a by-value non-`Copy` `Path` parameter borrowed (`&dir`) in a test helper
  → E9000 "missing local in borrow checking" (windows-x64); `thread::start` closure capturing a `Path` in a
  test program → E0102 "a bounded `&F` as `&Fn` in a generic instance" (linux-x64). Tests avoid both (the
  race writer is a child process). Gate gap: `agni check --test --target T` does not type-check
  `tests/*.agni`, so POSIX-only test code is only compiled by a Linux `agni test`.
- Not tested here: Windows junctions (std has no junction constructor; a junction can only be a
  directory, which `regular_only` already refuses); Windows `CON` open behaviour itself (never reached).
- Review fixes (2026-12-08):
  - Open `not_found` also retries once (k8s `..data` swap: the walk through `..data` into the old `..<ts>`
    dir can `ENOENT` as kubelet deletes it → a false `null`). One `again` flag covers both misses
    (`read_twice`); §4.3.
  - Windows long paths: std `canonical` / `final_path` drop `\\?\` only under 260 bytes, so a 300-byte file
    under a 200-byte dir came back verbatim and failed `starts_with` against the plain root. Real fix in std:
    cairn branch `fix/path-verbatim-prefix-eq` (`prefix_eq` treats `\\?\C:` ≡ `C:`, `\\?\UNC\s\h` ≡ `\\s\h`;
    `docs/std-migration.md` §6). Interim here: `contained()` also compares both sides through `plain_form`
    (drop `\\?\`; left as is if it holds `/`); remove once the toolchain has the std fix. Test `long_path`.
  - `read_bounded(r, size_hint, cap)` (`pub(pkg)`, + `read_bounded_in` with an allocator) holds the read
    loop; `grow_to` keeps the secret's allocator. A final `len > cap` check follows the loop (defensive: the
    loop already stops at cap + 1). Inline tests with a `Trickle` reader: hint 0 + cap + 1 → `too_large`;
    hint 0 + cap → exact; hint 3 + 100 bytes → exact, 6 frees through a spy allocator, all zero.
  - `directory_within(path, root)`: containment against a canonical root that must hold the dir (else
    `untrusted`). Docker docs confirm Windows swarm secrets are symlinks into
    `C:\ProgramData\Docker\internal\secrets` (§6.5 row). Test `within`: link into a sibling dir under the
    root accepted, refused by plain `directory`, link out of the root refused, root not holding the dir
    refused.
  - Hard links: §5.4 line (inside the trust model). Tests added: relative dir path (`set_current_dir`),
    dir path that is itself a symlink (`path()` = the real dir). A host that cannot create symlinks now
    fails (89) unless `SYN_TEST_ALLOW_NO_SYMLINK=1`.
  - Mutation evidence (windows-x64, each alone): containment → 91; `plain_form` off → 153 (long path);
    check against `dir` instead of `root` → 135; `directory_within` ctor check off → 139; read loop clamp at
    cap → inline "cap + 1" test; `>=` cap → inline "exactly cap" test; both `too_large` checks off → inline
    "cap + 1"; `grow_to` without wipe → inline "hint 3" + secret test; symlinks unavailable → 89, with the env
    var → 0 with a `skip:` line. Earlier rows unchanged (60, 60, 81, 43). Retry: the POSIX race test hits
    the window only by chance (the earlier "exit 124" was one such run; 8 + 8 Linux re-runs with each retry
    removed passed), so the retry is now a seam: `read_twice<A: Attempt>` + `open_failed` /
    `final_path_failed` classifiers, inline tests with a scripted `Attempt`. No `again` on open
    `not_found` / on `final_path` `not_found` / no second attempt after ok / after err → each fails its
    inline test.
