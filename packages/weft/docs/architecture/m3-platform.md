> **Superseded (historical M3 record):** Earlier additive OpenAPI/auth/controller notes below are superseded by [`../migration-guide.md`](../migration-guide.md).

# Weft M3 — Platform Architecture (D10 OpenAPI 3.1 + D11 Auth + D12 Ops + WebSocket Helpers)

Design specification for Milestone 3 (**Platform**) of `packages/weft`, building directly on M0 (`router`, `controller`), M1 (`config`, `di`, `host`), and M2 (`filter`, `advice`, `binding`, `negotiate`, `testkit`).

**Target Audience & Constraints**:
- All public APIs, signatures, and invariants are written in **pure Agni** (no macros, no `const if`, no overlapping generic `impl`, no `Type.implements<Trait>()`).
- Cryptographic, observability, and WebSocket primitives map strictly to verified `cairn` stdlib modules (`std::crypto`, `std::encoding::base64`, `std::diag`, `std::log`, `std::http::websocket`, `std::json::writer`, `std::context`, `std::time`).
- **E0806 reflection safety**: Any compile-time `const for` over `meta::fields<T>()` with a `<F: Trait>` bound enforces `Trait` on *every* field of `T`. Wherever mixed fields can coexist (`@FromServices`, `@FromPrincipal`, `@FromMultipart`, `Response`), M3 either uses unbounded `const for (f in meta::fields<T>())` with annotation/type-identity dispatch or isolates `Trait`-bounded schema walks to pure data DTOs.

---

## 1. Architecture Overview & Module Map

### 1.1 Deliverables & File Ownership

| Module / Pillar | File(s) | Responsibility | Verified Stdlib / M2 Dependencies |
|---|---|---|---|
| **D11 — Auth** | `src/auth.agni` | `Principal`, `AuthScheme`, `JwtVerifier`/`JwtSigner` (`HS*`/`EdDSA`/`ES256`/`RS*`), `ApiKeyAuth`, `BasicAuth`, `CookieSessionManager` + CSRF, `@AllowAnonymous`/`@Authorize`/`@RequireRole`/`@RequirePolicy`/`@RequireScope`/`@FromPrincipal`, `AuthFilter` (`401`/`403` RFC 9457) | `std::crypto::{hmac,ed25519,ecdsa,rsa,aead,password,constant_time_eq,cleanse}`, `std::encoding::base64`, `std::time::SystemTime`, `std::random::os`, `std::http::cookie`, `weft::{advice,filter,router}` |
| **D12 — Ops** | `src/ops.agni` | `OpsMiddleware` (W3C `traceparent` + `X-Request-Id` span propagation, `std::diag::metric`, redacted `JsonLogger` access log), `PrometheusMetricStore` (`/metrics`), `HealthRegistry` (`/health/live`, `/health/ready` with shutdown drain awareness & bounded `Context` timeouts) | `std::diag::{metric,trace,listener,value}`, `std::log::JsonLogger`, `std::context::Context`, `std::time::{Instant,Duration}`, `weft::{router,advice,di}` |
| **WebSocket Helpers** | `src/ws.agni` | `WsRouteConfig`, `WsSession`, `WsSessionError`, `WsHandshakeInfo`, `ws_route` bridging `App.ws` (`H1 GET` + `H2 RFC 8441 CONNECT`) with `Principal`, path/query params, scoped DI (`create`/`shared`), JSON frame helpers, D12 metrics, and `1001` graceful close on host shutdown | `std::http::websocket::{server,conn,error}`, `std::json::typed`, `std::context::Context`, `weft::{router,auth,di,ops,advice}` |
| **D10 — OpenAPI 3.1** | `src/openapi.agni` | `OpenApiDoc`, `OpenApiRegistry`, `OpenApiField`, `OpenApiSchema`, `SchemaRegistry` (`$ref` + cycle detection), `@Summary`/`@Description`/`@OpenApiTag`/`@Deprecated`/`@OperationId`/`@HideFromDocs`, controller/binding/validation/auth metadata collector, `/openapi.json` + hardened `/docs` UI endpoints, deterministic JSON output | `std::json::writer::Writer`, `std::meta`, `std::reflect::{type_id,type_name}`, `std::validate::*`, `weft::{router,binding,auth,negotiate}` |
| **Wiring** | `src/{binding,controller,host,router,lib}.agni` | `@FromPrincipal` in `binding.agni`; auth/openapi metadata collection in `controller.agni` (`register_unified*`); fluent `HostBuilder` builders in `host.agni`; WS route meta variant in `router.agni`; re-exports in `lib.agni` | Existing M0–M2 modules |
| **Reference App & Tests** | `samples/todo_api/` + `tests/m3_*.agni` | End-to-end showcase (JWT + cookie session auth, `/openapi.json`, `/health/*`, `/metrics`, live `/ws/todos`) + dedicated unit/integration suites | `weft::testkit`, `std::http::{client,websocket}` |

### 1.2 Acyclic Module Import DAG

```
router (leaf)
  ├── advice, filter, config
  │     └── di (config, router)
  ├── auth (router, advice, filter)
  ├── negotiate (router, advice)
  ├── binding (router, advice, di, negotiate, config, auth)
  ├── ops (router, advice, filter, di, auth)
  ├── ws (router, advice, auth, di, ops)
  ├── controller (router, advice, binding, filter, auth, openapi)
  └── host (config, di, router, advice, filter, negotiate, auth, ops, ws, openapi, controller, h3)
```

> [!NOTE]
> `openapi` imports `router`, `advice`, `binding`, `auth`, `negotiate`, and `filter` (never `controller` or `host`), while `controller` pushes discovered endpoint schemas into `OpenApiRegistry` stored on `App.app_extensions` during mount. This keeps the dependency graph strictly acyclic.

### 1.3 Updated M3 Request & WebSocket Pipeline

```
Client Request (HTTP/1.1, HTTPS, H2, H3)
  │
  ▼
[Transport + Host Shutdown Context]
  │
  ▼
[Stage 0 — Global Onion Middleware]
  ├─ OpsMiddleware (outermost via prepend_middleware):
  │    - Parse/validate W3C traceparent & X-Request-Id (reject CR/LF/CTL)
  │    - Start std::diag::trace::Span (SpanKind.server), attach SpanContext to ctx
  │    - Increment http_server_active_requests Gauge
  ├─ DiScopeMiddleware (attaches ServiceScope per request)
  └─ CorsMiddleware / SecurityHeadersMiddleware / Custom middlewares
  │
  ▼
[Router Match] ── unmatched ──► 404 / 405 RFC 9457 ProblemDetails
  │  (Builtin endpoints mounted at build(): /health/live, /health/ready,
  │   optional /metrics, optional /openapi.json & /docs)
  ▼
[Route Middleware + Stage 1 PreAuth Policies (body NOT read)]
  │
  ▼
[Stage 2 — FilterPhase.authorization (body NOT read)]
  └─ AuthFilter (D11):
       - @AllowAnonymous? -> pass (optionally parse Principal if configured)
       - Verify Bearer JWT / API Key / Basic / Encrypted Cookie Session
       - Store Principal extension on RequestContext
       - Evaluate @Authorize / @RequireRole / @RequireScope / @RequirePolicy
       - Reject -> 401 (with WWW-Authenticate) or 403 ProblemDetails
  │
  ▼
[Branch on Route Kind]
  ├─ Standard HTTP Action:
  │    [Stage 2.5 Resource Filters] ─► [Stage 3 D6 Binding (+ @FromPrincipal) & Validation]
  │      ─► [Stage 4 Action Filters & Controller/Handler] ─► [D8 Negotiate / D5 Advice]
  │
  └─ WebSocket Route (App.ws GET / H2 CONNECT + WsRouteConfig):
       - Snapshot WsHandshakeInfo (path/query/Principal/SpanContext/TraceId) & scoped DI
       - Upgrade via std::http::websocket::server::upgrade_or_reject
       - Run WsHandler(&mut WsSession, &Context) until peer close or host shutdown -> close(1001)
  │
  ▼
[Stage 5 — Route + App AfterHooks & Ops Finalization]
  └─ Record http.server.request.duration (seconds, OTel semconv; matched route template)
  └─ Decrement http_server_active_requests, set SpanStatus, end Span
  └─ Emit redacted JSON access log via std::log::JsonLogger
```

---

## 2. D11 — Authentication & Authorization (`weft::auth`)

### 2.1 Core Identity & Context Extensions (`src/auth.agni`)

```agni
module auth;

/// Single verified JWT or identity claim stored on `Principal`.
pub struct AuthClaim impl unsafe Share, unsafe Transfer {
    pub key: String;
    pub value: String;
}

/// Verified caller identity attached to `RequestContext` by `AuthFilter` or custom auth middleware.
///
/// SAFETY: All fields are owned `String` / `ArrayList` scalars.
pub struct Principal impl unsafe Share, unsafe Transfer {
    pub subject: String;
    pub scheme: String;              // e.g. "Bearer", "ApiKey", "Basic", "Cookie"
    pub token_id: String?;           // JWT "jti" or session ID
    pub issuer: String?;             // JWT "iss"
    pub audiences: ArrayList<String>;
    pub roles: ArrayList<String>;
    pub scopes: ArrayList<String>;
    pub claims: ArrayList<AuthClaim>;
    pub issued_at: i64?;
    pub expires_at: i64?;
}

pub fn Principal.new(subject: StringView, scheme: StringView): Self;
pub fn Principal.with_role(self: Self, role: StringView): Self;
pub fn Principal.with_scope(self: Self, scope: StringView): Self;
pub fn Principal.with_claim(self: Self, key: StringView, value: StringView): Self;
pub fn Principal.has_role(self: &Self, role: StringView): bool;
pub fn Principal.has_any_role(self: &Self, roles: Slice<StringView>): bool;
pub fn Principal.has_scope(self: &Self, scope: StringView): bool;
pub fn Principal.claim(self: &Self, key: StringView): StringView? from self;
```

**`RequestContext` Helpers** (free functions in `weft::auth` backed by `ctx.set<Principal>` / `ctx.get<Principal>` — no foreign inherent methods on `router::RequestContext`):
```agni
pub fn set_principal(ctx: &mut RequestContext, p: Principal);
pub fn principal(ctx: &RequestContext): &Principal? from ctx;
pub fn require_principal(ctx: &RequestContext): &Principal fails AuthError from ctx;
```

**`@FromPrincipal` Field Binding (`binding.agni` integration)**:
```agni
@meta::annotation("field")
pub struct FromPrincipal {}
```
- Supported field types inside `Input: BindFromRequest` / `meta::Record` structs: `Principal` (fails with `401 Unauthorized` `ProblemDetails` if unauthenticated) and `Principal?` (`null` if anonymous route or no principal attached).
- `Principal` clones into the input struct cleanly (owning `subject`, `roles`, `claims`, etc.) so `&RequestContext` borrow is released immediately before the handler runs.
- Excluded from D10 OpenAPI parameter inspection (`f.has<FromPrincipal>()` skipped in `openapi.agni`), avoiding both doc noise and `E0806`.

### 2.2 Declarative Annotations & Route Metadata

Every annotation follows Agni's singular `annotation<A>()` rule (`struct` + `fn` targets):

```agni
/// Exempts a controller or specific action from class/global `@Authorize` requirements.
/// Action-level `@AllowAnonymous` overrides controller-level `@Authorize` / `@RequireRole`.
@meta::annotation("struct", "fn")
pub struct AllowAnonymous {}

/// Requires an authenticated `Principal`, optionally restricting to named auth scheme(s)
/// (comma-separated, e.g. `"Bearer,Cookie"`, or `""` for any registered scheme).
@meta::annotation("struct", "fn")
pub ref struct Authorize {
    pub schemes: StringView;
}

/// Requires caller `Principal` to hold a role (or comma-separated list where ALL are required).
@meta::annotation("struct", "fn")
pub ref struct RequireRole {
    pub roles: StringView;
}

/// Requires caller `Principal` to hold ANY of the comma-separated roles.
@meta::annotation("struct", "fn")
pub ref struct RequireAnyRole {
    pub roles: StringView;
}

/// Requires caller `Principal` to hold ALL comma-separated OAuth2/JWT scopes.
@meta::annotation("struct", "fn")
pub ref struct RequireScope {
    pub scopes: StringView;
}

/// Evaluates a named registered authorization policy (e.g. `"todo.owner"` or `"mfa_verified"`).
@meta::annotation("struct", "fn")
pub ref struct RequirePolicy {
    pub name: StringView;
}
```

- `controller.agni` reads auth annotations from both controller struct `C` and method `m` (plus `ControllerGroup` group-level auth defaults) and normalizes them into structured route tag entries:
  - **Conflict Rule (Fail-Fast D7)**: Combining `@AllowAnonymous` with ANY `@Authorize` / `@RequireRole` / `@RequireAnyRole` / `@RequireScope` / `@RequirePolicy` on the **same target** (same controller struct `C`, or same action method `m`) is an ambiguity error rejected at `HostBuilder.build()` / `validate_routes()` with `ConfigError(.policy_violation, ...)`. (Action-level `@AllowAnonymous` on `m` overriding controller-level `@Authorize` on `C` remains valid across distinct targets.)
  - Normalized tags:
    - `auth.anonymous = "true"` (when `@AllowAnonymous` applies cleanly)
    - `auth.required = "true"`
    - `auth.schemes = "Bearer,..."`
    - `auth.roles_all = "..."`, `auth.roles_any = "..."`, `auth.scopes = "..."`, `auth.policy = "..."`
    - `auth.conflict = "<reason>"` (captured when same-target conflict detected, rejected by `validate_routes()`)
- Functional/closure routes attach the exact same requirements via free functions in `weft::auth`:
```agni
pub fn allow_anonymous(meta: &mut RouteMeta);
pub fn require_auth(meta: &mut RouteMeta, schemes: StringView);
pub fn require_role(meta: &mut RouteMeta, role: StringView);
pub fn require_any_role(meta: &mut RouteMeta, roles: StringView);
pub fn require_scope(meta: &mut RouteMeta, scopes: StringView);
pub fn require_policy(meta: &mut RouteMeta, policy: StringView);
```

### 2.3 Error Classification (`AuthError` + RFC 9457 Mapping)

```agni
pub enum AuthErrorKind: u8 impl Eq, fmt::Describe {
    missing_credentials = 0,
    invalid_token = 1,
    expired_token = 2,
    not_yet_valid = 3,
    unsupported_algorithm = 4,
    unknown_key_id = 5,
    invalid_signature = 6,
    invalid_issuer = 7,
    invalid_audience = 8,
    token_too_large = 9,
    insufficient_role = 10,
    insufficient_scope = 11,
    policy_denied = 12,
    csrf_mismatch = 13,
    session_tampered = 14,
}

pub struct AuthError impl fmt::Describe, unsafe Share, unsafe Transfer {
    pub kind: AuthErrorKind;
    pub status: u16;           // 401 or 403
    pub challenge: String;     // RFC 9110 WWW-Authenticate value when 401 (e.g. Bearer error="invalid_token")
    pub detail: String;        // safe external message (never leaks key material or expected signature)
}
```

- **HTTP / ProblemDetails Invariants**:
  - Authentication failures (`401 Unauthorized`) emit `Content-Type: application/problem+json` AND header `WWW-Authenticate` (e.g. `Bearer realm="weft", error="invalid_token"` or `Basic realm="..."`).
  - Authorization failures (`403 Forbidden`) emit `ProblemDetails` with `403`, never leak secret claim expectations or internal policy predicates.
  - Pre-registered automatically in `HostBuilder.build()` (`host.agni`) onto `advice_reg` (keeping `advice.agni` acyclic and independent of `auth.agni`), so handlers calling `auth::require_principal(ctx)` propagate `AuthError` into clean RFC 9457 responses with `WWW-Authenticate` automatically.

### 2.4 JWT (JWS) Verification & Signing (`JwtVerifier` / `JwtSigner`)

Strictly built on verified `std::crypto` primitives (`hmac`, `ed25519`, `ecdsa`, `rsa`, `constant_time_eq`, `cleanse`) and `std::encoding::base64::{encode_url_nopad, decode_url_nopad}`:

```agni
/// Supported JWS signature algorithms matching `std::crypto` capabilities.
/// Note: `alg: "none"` is NEVER represented and is unconditionally rejected.
pub enum JwsAlg: u8 impl Eq, fmt::Describe {
    hs256 = 0,   // std::crypto::hmac::Algorithm.sha256 (Sign + Verify)
    hs384 = 1,   // std::crypto::hmac::Algorithm.sha384 (Sign + Verify)
    hs512 = 2,   // std::crypto::hmac::Algorithm.sha512 (Sign + Verify)
    eddsa = 3,   // std::crypto::ed25519 (Sign + Verify)
    es256 = 4,   // std::crypto::ecdsa::P256PublicKey.verify_es256 (Verify-only)
    rs256 = 5,   // std::crypto::rsa::RsaPublicKey.verify_pkcs1v15(.sha256) (Verify-only)
    rs384 = 6,   // std::crypto::rsa::RsaPublicKey.verify_pkcs1v15(.sha384) (Verify-only)
    rs512 = 7,   // std::crypto::rsa::RsaPublicKey.verify_pkcs1v15(.sha512) (Verify-only)
}
```

> [!IMPORTANT]
> **Stdlib Verification Note**: `std::crypto::ecdsa` and `std::crypto::rsa` provide asymmetric **verification** (`P256PublicKey.verify_es256` with raw 64-byte IEEE P1363 `r||s`, `RsaPublicKey.verify_pkcs1v15`) with no asymmetric private-key signing API yet. Therefore `JwtVerifier` supports all 8 algorithms (`HS*`, `EdDSA`, `ES256`, `RS*`), while `JwtSigner` supports `HS256`, `HS384`, `HS512`, and `EdDSA` (`ed25519::SigningKey`).

```agni
/// Verifying key entry bound to an algorithm and optional JWS header `kid`.
/// Keys drop sensitive HMAC material through `std::crypto::cleanse`.
pub enum JwtVerifyKey impl unsafe Share, unsafe Transfer {
    hmac { alg: JwsAlg, secret: ArrayList<u8> },
    ed25519 { key: ed25519::VerifyingKey },
    p256 { key: ecdsa::P256PublicKey },
    rsa { alg: JwsAlg, key: rsa::RsaPublicKey },
}

pub struct JwtKeyEntry impl unsafe Share, unsafe Transfer {
    pub kid: String?;
    pub key: JwtVerifyKey;
}

pub type JwtKeyResolverFn = own Fn(StringView?, JwsAlg): JwtVerifyKey?;

pub struct JwtVerifyConfig impl unsafe Share, unsafe Transfer {
    pub allowed_algs: ArrayList<JwsAlg>;   // non-empty mandatory allowlist
    pub keys: ArrayList<JwtKeyEntry>;
    key_resolver: JwtKeyResolverFn?;       // optional kid/JWKS callback constrained Share+Transfer on setter
    pub expected_issuer: String?;
    pub expected_audience: String?;
    pub allow_unvalidated_audience: bool;  // default false: `aud` with no expected_audience -> reject
    pub clock_skew: Duration;              // default 60s
    pub require_exp: bool;                 // default true (fail-closed against immortal tokens)
    pub max_token_bytes: usize;            // default 16384
    pub role_claim: String;                // default "roles" (accepts JSON array of strings or CSV/single string)
    pub scope_claim: String;               // default "scope" (space-delimited RFC 8693 or JSON array)
}

pub struct JwtVerifier impl AuthScheme, unsafe Share, unsafe Transfer { ... }

pub fn JwtVerifyConfig.with_key_resolver<F: Fn(StringView?, JwsAlg): JwtVerifyKey? + Share + Transfer>(
    self: Self, resolver: F
): Self;
pub fn JwtVerifier.new(cfg: JwtVerifyConfig): Self fails ConfigError;
pub fn JwtVerifier.verify(self: &Self, token: StringView): Principal fails AuthError;
```

**`JwtVerifier.verify` Security Invariants**:
1. **Minimum HMAC Key Length Enforcement (`JwtVerifier.new` & `JwtSigner`)**:
   - Reject weak symmetric secrets at construction time with `ConfigError`: `< 32` bytes for `hs256`, `< 48` bytes for `hs384`, `< 64` bytes for `hs512`.
2. **Size & Format Guard**: Reject `token.byte_len() > max_token_bytes` (`token_too_large`) before Base64 decoding; split strictly into 3 `.`-separated ASCII segments.
3. **Algorithm Allowlist Before Key Use**: Decode JWS protected header with strict RFC 4648 `decode_url_nopad`; parse JSON; reject missing `alg`, `alg == "none"` (case-insensitive), `crit` header extensions (unsupported critical headers per RFC 7515 §4.1.11 must be rejected), or any `alg` absent from `allowed_algs`.
4. **Key Selection (`kid` & Dynamic Resolver)**:
   - Filter static `keys` for matching `alg` (and `kid` if present, preventing key-confusion where an RSA/EC public key is treated as HMAC secret).
   - If no static match exists and `key_resolver` is configured, invoke `resolver(kid_opt, alg)` and enforce that returned `JwtVerifyKey` algorithm matches `alg` (plus HMAC minimum length).
   - Unknown `kid` -> `.unknown_key_id`.
5. **Signature Verification (`header_b64.payload_b64`)**:
   - `hs256`/`hs384`/`hs512`: `hmac::verify_mac(...)` (constant-time).
   - `eddsa`: 64-byte `ed25519::Signature.from_bytes` -> `key.verify(...)`.
   - `es256`: 64-byte raw `r || s` -> `key.verify_es256(signing_input, &sig64)` (`P256PublicKey.verify_es256` converts fixed-width JWS `r || s` to DER internally).
   - `rs256`/`rs384`/`rs512`: `key.verify_pkcs1v15(hash_alg, signing_input, sig_bytes)`.
6. **Overflow-Safe Claims Validation**:
   - Require JSON object payload.
   - Use checked `i128` arithmetic for clock-skew adjustments (`let now = SystemTime.now().unix_secs() as i128; let skew = clock_skew.as_secs() as i128;` -> `now - skew < (exp as i128)` / `now + skew >= (nbf as i128)`) so extreme near-`I64_MAX`/`I64_MIN` token claims or large skews never wrap!
   - `exp` / `nbf` are integer NumericDates only: a fractional value (`1700000000.5`, allowed by RFC 7519 §2) is unsupported and fails closed (`.invalid_token`), never truncated.
   - If `require_exp`: `"exp"` must exist as finite integer and satisfy `now - skew < (exp as i128)` (else `.expired_token`).
   - If `"nbf"` present: require `now + skew >= (nbf as i128)` (else `.not_yet_valid`).
   - If `expected_issuer != null`: `"iss"` must equal expected value.
   - If `expected_audience != null`: `"aud"` (string or array of strings) must contain expected audience.
   - **Audience decision (S1 fix round)**: if `expected_audience == null` and the token carries `"aud"`, reject `.invalid_audience` (RFC 7519 §4.1.3: a recipient that does not identify with a value in `aud` must reject; RFC 8725 §3.9; matches ASP.NET `ValidateAudience = true`). Tokens without `aud` still pass. `JwtVerifyConfig.with_allow_unvalidated_audience(true)` is the explicit opt-out for deployments that check audience elsewhere; it never weakens a configured `expected_audience`.
   - Extract `sub`, `jti`, `roles`, `scopes`, and scalar custom claims into `Principal`.

**`JwtSigner`** (for token issuance endpoints & deterministic auth tests):
```agni
pub enum JwtSigningKey impl unsafe Share, unsafe Transfer {
    hmac { alg: JwsAlg, secret: ArrayList<u8> },
    ed25519 { key: ed25519::SigningKey },
}

pub struct JwtSigner impl unsafe Share, unsafe Transfer { ... }

pub fn JwtSigner.hs256(kid: StringView?, secret: Slice<u8>): Self fails ConfigError;
pub fn JwtSigner.hs384(kid: StringView?, secret: Slice<u8>): Self fails ConfigError;
pub fn JwtSigner.hs512(kid: StringView?, secret: Slice<u8>): Self fails ConfigError;
pub fn JwtSigner.ed25519(kid: StringView?, key: ed25519::SigningKey): Self;
pub fn JwtSigner.sign(self: &Self, claims: &Principal, ttl: Duration): String fails AuthError;
```

### 2.5 API Key, HTTP Basic & AEAD Cookie Sessions (`ApiKeyAuth`, `BasicAuth`, `CookieSessionManager`)

1. **`ApiKeyAuth` (`AuthScheme`)**:
   - Extracts from configurable header (`X-API-Key` default; optionally accepts `Authorization: ApiKey <k>`). Query-string extraction (`?api_key=`) is **disabled by default** (`allow_query_param: bool = false`) to avoid leaking keys in access logs and `Referer` headers.
   - Supports static pre-shared keys (stored as `HMAC-SHA256(pepper, key)` digests or `constant_time_eq` normalized check across all entries to avoid early-exit timing leaks) OR a lookup callback constrained at registration via `<F: Fn(StringView): Principal? + Share + Transfer>` (alias: `pub type ApiKeyLookupFn = own Fn(StringView): Principal?;` with NO trait bounds on alias).
2. **`BasicAuth` (`AuthScheme`)**:
   - Parses `Authorization: Basic <base64>` via `base64::decode`, splits on first `:` (validates UTF-8, rejects NUL/CTL), and invokes user verifier callback constrained via `<F: Fn(StringView, Slice<u8>): Principal? + Share + Transfer>` (alias: `pub type BasicAuthVerifyFn = own Fn(StringView, Slice<u8>): Principal?;`) where implementations verify passwords via `std::crypto::password::verify(pw_bytes, phc_hash, caps)` (Argon2id PHC) + `std::crypto::cleanse`.
   - Emits `WWW-Authenticate: Basic realm="<realm>", charset="UTF-8"` on `401`.
   - `BasicAuth.new(realm, verifier): BasicAuth fails ConfigError`: an empty realm or one containing `"`, `\`, or a control byte is rejected (it is emitted inside a quoted-string).
3. **`CookieSessionManager` (`AuthScheme` + Session Issuer)**:
   - Encrypted, authenticated stateless cookie sessions using `std::crypto::aead`:
     - Default cipher: `aead::Algorithm.xchacha20_poly1305` (24-byte CSPRNG nonce via `os::fill`, safe against random nonce collisions across restarts) or `aes_256_gcm`.
     - **Pre-Decode Size Cap (`max_cookie_bytes: usize = 4096`)**: Reject cookie values exceeding `max_cookie_bytes` **before** Base64URL decode or AEAD decryption (prevents CPU/memory DoS on giant cookies).
     - Wire cookie value format (RFC 6265 cookie-octet safe): `v1.<kid_b64u>.<nonce_b64u>.<ciphertext_and_tag_b64u>` (only URL-safe Base64 + `.`).
     - **Key Rotation (`keyring`)**: Primary active encryption key + ordered previous decryption keys keyed by `kid`; AAD binds `"weft.sess.v1:" + cookie_name` so a ciphertext from another cookie name or version cannot be replayed across cookies.
     - **Session Expiration & Rolling Refresh**: Inner JSON/binary payload carries `sub`, `roles`, `scopes`, `claims`, `iat`, `exp`, `csrf_token` (32 random bytes Base64URL-encoded). Expired payloads reject even if AEAD tag is valid! When `rolling_refresh: bool` is enabled and remaining TTL is within `refresh_threshold: Duration`, authentication marks `ctx` for refresh and the installed session middleware stamps a freshly sealed `Set-Cookie` (new nonce + extended `exp`) onto the outgoing `Response`!
     - **`SetCookie` Hardening Invariants**: Sets `HttpOnly = true`, `Path = "/"`, `SameSite = .lax` (configurable `.strict`), `Max-Age = ttl.as_secs()`, and `Secure = true` **by default** (`allow_insecure_http: bool` must be explicitly enabled in local/HTTP test setups!).
     - **`clear_session(resp: &mut Response)`**: Emits `Set-Cookie` with empty value and `Max-Age=0` for logout.
     - **CSRF Protection**: Validates session-bound `X-CSRF-Token` header against `principal.claim("csrf")` using `std::crypto::constant_time_eq` on every method except the safe allowlist (`GET`, `HEAD`, `OPTIONS`; `Method` cannot tell `TRACE` from other extension methods, so `.other` is protected too) whenever the principal came from a `"Cookie"` scheme, including `@AllowAnonymous` routes under `optional_auth_on_anonymous` (never penalizes stateless `Bearer` / `ApiKey` API calls!). The CSRF switch and header name live only on `AuthRegistry` (`csrf_enabled`, `csrf_header`); `CookieSessionConfig` has no CSRF fields.
     - **Plaintext check**: decrypted payload bytes are UTF-8 validated (`String.from_utf8`) before JSON parsing; invalid -> `.session_tampered`.

### 2.6 `AuthRegistry` & `AuthFilter` (`ActionFilter` + D7 Startup Validation)

```agni
pub enum AuthResult {
    authenticated { principal: Principal },
    absent,                         // credentials for this scheme not present on request
    invalid { error: AuthError },   // credentials present for this scheme, verification failed
}

pub interface AuthScheme {
    fn scheme_name(self: &Self): StringView;
    fn challenge_header(self: &Self): StringView;
    fn authenticate(self: &Self, ctx: &RequestContext): AuthResult;
}

pub type AuthPolicyFn = own Fn(&Principal, &RequestContext): bool;

pub struct AuthRegistry impl unsafe Share, unsafe Transfer {
    schemes: ArrayList<RegisteredScheme>;
    policies: Map<String, AuthPolicyFn>;
    default_scheme: String?;
    require_auth_by_default: bool;   // false by default; true = fail-closed fallback policy
}
```

**`AuthFilter` (`ActionFilter` at `FilterPhase.authorization`, `order = -1000`)**:
1. Registered on `App` via `App.set_extension<AuthRegistry>(...)` and added globally by `HostBuilder.enable_auth(...)` (runs before resource filters, Stage 3 body read, and Stage 4 actions).
2. **Scheme Resolution**:
   - If route metadata has `auth.anonymous == "true"`: allow immediately (optionally run passive authentication if `try_authenticate_anonymous == true` without rejecting invalid/missing tokens? Safer default: skip auth on `@AllowAnonymous` unless explicitly configured `optional_auth`).
   - Otherwise, determine candidate schemes: `auth.schemes` from `@Authorize` (or `default_scheme`, or all registered schemes in registration order).
   - For each candidate scheme (as implemented, S1 fix round):
     - **First success wins**: the first `.authenticated { p }` in candidate order -> `ctx.set_principal(move p)`. Invalid credentials for one scheme do not stop later schemes (a request with a bad cookie and a valid Bearer authenticates via Bearer).
     - If no scheme authenticates and at least one returned `.invalid { err }` -> `401` with the first recorded error.
     - If all schemes return `.absent` and route requires auth (explicit `@Authorize`/`@Require*` OR `require_auth_by_default`) -> return `401 Unauthorized` `ProblemDetails` with `WWW-Authenticate`.
   - **No registry (hand-wired `App`)**: an explicit `@Authorize`/`@Require*` route with `AuthFilter` installed but no `AuthRegistry` extension fails closed with `500` `ProblemDetails`. `HostBuilder` without auth does not install a registry: it registers D7 checks against an empty one, so auth-annotated routes fail the build; controller mounts also reject them (no `AuthFilter`).
   - **Registry ⇒ filter (S1 fix round 2)**: every path that yields a registry wires exactly one global `AuthFilter` (`FilterRegistry.ensure_global`, deduped by `FilterEntry.filter_type`): `install_auth_registry` / `install_shared_auth_registry` add it (creating the `FilterRegistry` when absent); `HostBuilder.build` adds it whenever an `AuthRegistry` / `InstalledAuthRegistry` extension exists (incl. one set via `hb.app()`; `install_shared_auth_registry` stores the shared registry as `InstalledAuthRegistry`); `install_filter_registry` keeps **all** typed globals (any `ActionFilter` type, not only `AuthFilter`) of the registry it replaces when the new one lacks that type (accepted semantics; closure entries are not kept). A raw `app.set_extension(FilterRegistry...)` bypasses this merge; the handler gate below still fails closed. Controller mount: explicit-auth route whose plan lacks `AuthFilter` -> `ConfigError` (`.policy_violation`); routes with it get internal tag `auth.filter`; D7 (non-empty registry or `require_auth_by_default`) rejects any route flagged `uses_filter_pipeline` without it (controller mounted before the registry, or a closure with a hand-set flag). WS / closure routes run via the global runner, which reads the live `FilterRegistry`; when that registry lost `AuthFilter` the handler gate below returns `500`.
   - **Unsupported: raw `AtomicShared<AuthRegistry>` extension (S1 fix round 5)**: nothing reads it (no `AuthFilter` is wired, the gate does not see it, nothing is enforced). `HostBuilder.build` rejects it with `ConfigError` (`.policy_violation`, "use auth::install_shared_auth_registry") unless it is the very registry installed (`ptr_eq`); it also rejects a plain `AuthRegistry` extension next to an installed one (`AuthFilter` enforces only the installed one). `install_shared_auth_registry` / `install_auth_registry` run the same check (`auth::check_auth_registry_extensions`) and record a failure via `App.add_config_error` -> `validate_routes()` / `serve` fail. A **bare `App`** that only sets a raw `AtomicShared<AuthRegistry>` (no install call, no `HostBuilder`) is **not protected and not detected**: use `install_shared_auth_registry`. Follow-up idea: `set_extension` reflection that detects `AtomicShared<T>` with `@router::AuthGate` `T` (needs std reflection of generic arguments).
   - **Handler auth gate (S1 fix rounds 3-4)**: `AuthFilter` calls `ctx.mark_auth_ran()` first thing on every route it sees (anonymous and no-auth routes too). Before any route handler runs, `RequestContext.auth_gate()` requires that mark when **(a)** the dispatching `App` has an auth registry extension (any extension type annotated `@router::AuthGate`: `AuthRegistry`, `InstalledAuthRegistry`; looked up per request, so a raw `set_extension(AuthRegistry)` counts) -> every matched route, incl. `require_auth_by_default` routes without `auth.*` tags; or **(b)** no registry and the route's tags demand auth, read as plain strings (`auth.required` / `schemes` / `roles_all` / `roles_any` / `scopes` / `policy` / `conflict`, unless `auth.anonymous=true`). Missing mark -> `500` `ProblemDetails` (detail names the missing `AuthFilter`). Ops `/health/*` and `@AllowAnonymous` routes stay `200` because `AuthFilter` still runs and marks them. Call sites: `Next.run` direct path (no global runner), the global runner's direct paths (no `FilterRegistry` / no globals), and the filtered-pipeline action target (`call_action_phase`, shared by closure and controller routes). Routes flagged `uses_filter_pipeline` skip the runner, so `Next.run` requires the mount tag `auth.filter` on them under (a) or (b) (a closure with a hand-set flag gets `500`). Covers bare-App closures from `auth::require_*`, `ws_route(..require_auth())` and a raw `FilterRegistry` replacement. Custom auth middleware that enforces the tags itself may call `mark_auth_ran()`. Known non-blocker: `App.dispatch_ctx` is `pub`; reusing one `RequestContext` to dispatch into a nested `App` carries over `auth_ran` and the principal from the outer dispatch (the nested gate then passes on the outer app's enforcement).
   - **Reserved tags**: route tag keys with the `auth.` prefix (any case) belong to the auth annotations / `auth::skip_csrf`. `@Tags` entries with that prefix are a `ConfigError` (`.invalid_route`) at registration; `EndpointSpec.with_tag` with that prefix marks the route `auth.conflict` (D7 `ConfigError`, `500` if run). `auth::skip_csrf` is the only way to set `auth.no_csrf`.
3. **Authorization Evaluation**:
   - Check `@RequireRole` (all listed roles required), `@RequireAnyRole`, `@RequireScope`, and `@RequirePolicy` (`policies.get_str(name)`). Missing/failing -> `403 Forbidden` `ProblemDetails`.
   - If authenticated via `Cookie` scheme and CSRF middleware/check enabled on unsafe method -> verify `X-CSRF-Token` via `constant_time_eq`, fail `403` `.csrf_mismatch`.
4. **D7 Fail-Fast Startup Check (`app.add_route_check`)**:
   - During `HostBuilder.build()` / `app.validate_routes()`, inspect every route's `RouteMeta`:
     - Verify any `@RequirePolicy { name }` exists in `AuthRegistry.policies`!
     - Verify any `@Authorize { schemes }` scheme names exist in `AuthRegistry.schemes`!
     - Verify at least one scheme is registered if any route requires authentication!
   - Missing policy/scheme aborts startup before binding sockets (`ConfigErrorKind.invalid_route`).

---

## 3. D12 — Observability, Metrics & Health Checks (`weft::ops`)

### 3.1 `OpsConfig` & `OpsMiddleware` (`std::diag::trace` + `std::diag::metric` + `std::log::JsonLogger`)

```agni
pub struct OpsConfig impl unsafe Share, unsafe Transfer {
    pub service_name: String;                // e.g. "todo-api"
    pub service_version: String;             // e.g. "0.3.0"
    pub trace_requests: bool;                // default true
    pub trust_incoming_traceparent: bool;    // default true
    pub emit_traceparent_header: bool;       // default true
    pub request_id_header: String;           // default "X-Request-Id"
    pub log_requests: bool;                  // default true
    pub log_min_level: log::Level;           // default .info
    pub metrics_enabled: bool;               // default true
    pub expose_metrics_endpoint: bool;       // default false (explicit opt-in)
    pub metrics_path: String;                // default "/metrics"
    pub metrics_require_auth: bool;          // default false (opt-in @Authorize protection)
    pub max_metric_series: usize;            // default 4096 cardinality cap
    pub expose_health_endpoints: bool;       // default true
    pub live_path: String;                   // default "/health/live"
    pub ready_path: String;                  // default "/health/ready"
    pub expose_health_details: bool;         // false in prod (status only), true in dev/test
    pub degraded_returns_503: bool;          // default false (200 unless unhealthy)
    pub redacted_headers: ArrayList<String>; // defaults: authorization, cookie, set-cookie, x-api-key, proxy-authorization
}
```

**Request Trace & Span Propagation**:
```agni
/// Returns the active W3C `SpanContext` stored on `ctx` by `OpsMiddleware`, if any.
pub fn span_context(ctx: &RequestContext): &trace::SpanContext? from ctx;
```
1. **Incoming Context**:
   - If `trust_incoming_traceparent`, read `ctx.req.header("traceparent")` and parse via `trace::SpanContext.parse_traceparent(...)` (rejects malformed/uppercase/all-zero IDs safely).
   - Start `Span` via `Tracer.start_span_with_tags(span_name, &parent_opt, SpanKind.server, &tags)` (`parent` parameter before `kind`) where `span_name` is low-cardinality `"<METHOD> <route_template>"`.
     - Note: in `std::diag::trace`, `Tracer.start_span` takes the span name at start, whereas `route_pattern` becomes known inside `dispatch_ctx` right before middleware runs! Look at `router.agni#L1798`: `dispatch_ctx` sets `ctx.route_pattern` **before** calling `next.run(ctx)`! That means Stage 0 `OpsMiddleware` ALREADY sees `ctx.route_pattern` (or empty if unmatched)! Zero two-phase name hack needed!
   - Populate `ctx.trace_id`: prefer sanitized `X-Request-Id` if provided and valid; otherwise set `ctx.trace_id = span.context().trace_id.to_hex()` (so `ProblemDetails.traceId` and JSON logs correlate directly with distributed traces!).
2. **Response Headers & Span Finalization**:
   - Stamp `X-Request-Id` on `resp.headers` (always sanitized ASCII `1..=128` printable bytes).
   - If `emit_traceparent_header` and `span.context().is_valid()`, stamp `traceparent: span.context().format_traceparent()`. Server span keeps parent trace id, mints own span id, flags masked to `TRACE_FLAG_SAMPLED` (unknown caller bits never echoed).
   - Record tags: `http.request.method`, `http.route` (matched `route_pattern` or `"_unmatched"`), `http.response.status_code`.
   - Set `SpanStatus`: `>= 500` -> `span.set_error("server error")`, `< 500` -> `span.set_ok()`; `span.end()`.
3. **Structured JSON Request Logging (`std::log::JsonLogger`)**:
   - Emits one JSON line per completed request with fields:
     - `method`, `route` (`ctx.route_pattern` or `"_unmatched"`), `status`, `duration_ms`, `trace_id`, `span_id`, `remote_addr`, `handler_ran`, and `subject` (only if `ctx.principal()` present).
   - **Redaction Invariant**: NEVER logs raw URL query strings (could carry `?token=`/`?api_key=`), raw request/response bodies, `Authorization`, `Cookie`, `Set-Cookie`, or `X-API-Key`. Sensitive headers passed to any diagnostic dump are masked `[REDACTED]`.
   - Level selection: `5xx` -> `logger.error(...)`, `4xx` -> `logger.warn(...)`, `< 400` -> `logger.info(...)` (health endpoints can log at `Level.debug` to keep prod logs clean!).

### 3.2 Built-in Metrics & Prometheus Exposition (`PrometheusMetricStore`)

**Instruments (`Meter.new("weft.http.server", cfg.service_version.view())`)**:
- `http.server.request.duration` (unit `s`, OTel semconv; exposed as `http_server_request_duration_seconds`): `Histogram` with tags `http.request.method`, `http.route`, `http.response.status_code` (Prometheus label names `http_request_method`, `http_route`, `http_response_status_code`). Request count = histogram `_count` (no separate counter, per semconv).
- `http.server.active_requests` (unit `{request}`): `Atomic<i64>` in `OpsMetrics` = only state (`inc` on entry, `dec` unconditionally on exit). Gauge published at scrape time: `/metrics` handler calls `OpsMetrics.observe_gauges()` (`load(.acquire)` -> `Gauge.set`) right before render. Per-request `set` removed -> concurrent requests cannot publish stale count last.
- `http_server_ws_active_connections`: same pattern (`ws_opened` / `ws_closed` touch atomic only; scrape publishes).

**Cardinality & Bounded Memory Invariants**:
1. **Route Label Rule**: NEVER tag metrics with `ctx.req.uri.path`. Always use `ctx.route_pattern` when matched or `"_unmatched"` when unmatched (`404`).
2. **Method Label Rule**: Normalize `Method.other` -> `"_OTHER"` (semconv) so arbitrary HTTP methods cannot blow up label cardinality.
3. **`PrometheusMetricStore` (`impl MetricListener, unsafe Share, unsafe Transfer`)**:
   - Registered optionally via `diag::register_metric_listener_shared(store.clone())`, returning a `ListenerGuard` held inside a host-owned `LifecycleHook` state (`Mutex<ListenerGuard?>`); `on_stop` drops the `ListenerGuard` by assigning `*slot = null` to cleanly unregister the listener before `Host` teardown (never call `.detach()`!).
   - Enforces `max_metric_series` (`4096` default): once unique `(name, label_key)` entries hit the cap, new unexpected label sets roll into one per-family overflow series `otel_metric_overflow="true"` (OTel SDK convention) rather than allocating unbounded memory. Lookup = `Map` index per family under `RwLock` (read-lock fast path for existing series; atomics for values), not linear scan under a global lock.
   - Histogram buckets: unit `s` -> semconv `[0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10, +Inf]`; unit `ms` -> `[1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, +Inf]`; any other unit -> OTel default `[0, 5, 10, 25, 50, 75, 100, 250, 500, 750, 1000, 2500, 5000, 7500, 10000, +Inf]`. Integral bounds render without `.0`.
   - `render_prometheus(&self): String` escapes Prometheus label values (`\`, `"`, `\n`), writes deterministic sorted `# HELP` / `# TYPE` / sample lines.
   - Label names sanitized to `[a-zA-Z0-9_]`; two tag keys colliding after sanitizing -> first wins, later dropped (no duplicate label = no invalid exposition).
   - NaN observations ignored for `f64` counters + histogram `_sum` (one NaN would poison series forever); NaN still lands in `+Inf` bucket / `_count`.
   - Store concurrency: series index under `RwLock`, values atomic; covered by multi-thread hammer test (same series + new series, exact totals).
   - Exposed at `OpsConfig.metrics_path` (`"/metrics"`, `GET`) when `expose_metrics_endpoint == true` with `Content-Type: text/plain; version=0.0.4; charset=utf-8` (and honors `metrics_require_auth` via `RouteMeta.require_auth` when enabled!).

### 3.3 Health Checks (`HealthRegistry`, `/health/live`, `/health/ready`)

```agni
pub enum HealthStatus: u8 impl Eq, fmt::Describe {
    healthy = 0,
    degraded = 1,
    unhealthy = 2,
}

pub enum HealthKind: u8 impl Eq {
    liveness = 0,
    readiness = 1,
    both = 2,
}

pub struct HealthCheckResult impl unsafe Share, unsafe Transfer {
    pub status: HealthStatus;
    pub detail: String;
    pub duration_ms: u64;
}

pub interface HealthCheck {
    fn name(self: &Self): StringView;
    fn kind(self: &Self): HealthKind { return .readiness; }
    fn timeout(self: &Self): Duration { return Duration.from_secs(2); }
    fn check(self: &Self, ctx: &Context): HealthCheckResult;
}

pub struct HealthRegistry impl unsafe Share, unsafe Transfer { ... }

pub fn HealthRegistry.new(): Self;
pub fn HealthRegistry.add_check<C: HealthCheck + Share + Transfer>(self: &mut Self, chk: C);
pub fn HealthRegistry.add_ready_fn<F: Fn(&Context): HealthCheckResult + Share + Transfer>(
    self: &mut Self, name: StringView, timeout: Duration, f: F
);
pub fn HealthRegistry.add_live_fn<F: Fn(&Context): HealthCheckResult + Share + Transfer>(
    self: &mut Self, name: StringView, timeout: Duration, f: F
);
pub fn HealthRegistry.mark_draining(self: &Self);   // atomic flag flipped on Host shutdown
pub fn HealthRegistry.is_draining(self: &Self): bool;
pub fn HealthRegistry.evaluate_live(self: &Self, parent_ctx: &Context): HealthReport;
pub fn HealthRegistry.evaluate_ready(self: &Self, parent_ctx: &Context): HealthReport;
```

**Health Evaluation & Drain Invariants**:
1. **Shutdown / Drain Readiness Flip (`ctx.on_done`)**: `Host` attaches a `ctx.on_done(...)` callback at listener start inside `Host.run` / `Host.run_listeners_core` that flips `HealthRegistry.mark_draining()` immediately when shutdown begins (BEFORE `App.serve_with_drain` finishes draining), so `/health/ready` immediately returns `503 Service Unavailable` (`{ "status": "unhealthy" }`) throughout the entire graceful drain window while `/health/live` remains `200 OK` until process teardown. (`on_stop` runs post-drain and is too late for K8s drain readiness!)
2. **Deadlines, Single-Flight Runner & TTL Cache** (audit #7): each stale check runs on a detached `weft-health` thread under `Context.timeout(check.timeout())`; the probe waits on the run's done signal for `min(check timeout, remaining max_probe_budget)` and reports `.unhealthy` (`"check timed out"`) on a miss, so a check that ignores its `Context` never pins the request worker. Runs are single-flight per check (a hung check holds one thread, later probes join it; run records `started_at`, joiner waits only remaining part of original deadline, joiner of run already past its timeout answers `"check timed out"` at once) and the checks of one probe run in parallel. Finished results are reused for `OpsConfig.health_cache_ttl` / `HealthRegistry.set_cache_ttl` (default `1s`, zero = always run). Probe handlers bound the probe with `rc.context().with_timeout(max_probe_budget)` (A2): the request `Context` (server shutdown) ends the wait early with `"probe cancelled"`, the run itself keeps going for later probes.
3. **Drain Grace** (audit #8): `HostBuilder.with_drain_grace(d)` (default `0`) keeps listeners accepting and serving for `d` after the run context is done while readiness already returns `503`; then the listener scope is cancelled and `with_drain_timeout` applies. `TestServer.begin_shutdown()` starts shutdown without joining. Kubernetes: set `terminationGracePeriodSeconds` >= `drain_grace` + `drain_timeout` (plus preStop time), else kubelet SIGKILLs mid-drain.
   - **Request Context** (audit #6, A2): `App.handle` keeps the serving `Context` from std `Exchange.into_parts` (cairn A0); `RequestContext.context()` hands it to handlers, filters, controller actions (via `&mut RequestContext`) and health probes, so they see server shutdown and deadlines. In-memory dispatch: `App.dispatch` = `Context.none()`, `App.dispatch_with_context(req, ctx)` for tests / embedding.
   - **OS service** (audit #26, A2; ASP.NET `UseWindowsService` / `UseSystemd` parity): `Host.run_as_service(name)` runs under the Windows SCM via std `service::run_service_with_options` (SCM stop / shutdown / preshutdown cancels the run context -> drain grace + drain timeout -> stop hooks -> `SERVICE_STOPPED`; `ServiceOptions.stop_wait_hint` and `preshutdown_timeout` = `Host.stop_budget()` = grace + drain + stop-hook budget (drain) + 2 s, std advances the `STOP_PENDING` checkpoint until the main returns, ASP.NET `RequestAdditionalTime` parity); outside the SCM (console, Linux, macOS) it is `run_until_signal`. `Host.run` always speaks systemd `sd_notify` (std `std::os::systemd`, no-op without `NOTIFY_SOCKET`): `READY=1` after start hooks (listeners bound at build), `STOPPING=1` when the run context ends, `WATCHDOG=1` every `WatchdogSec / 2` (at least 1 ms) from a `weft-sd-watchdog` thread. Unit: `Type=notify`, `NotifyAccess=main`, optional `WatchdogSec=`; set `TimeoutStopSec` >= drain grace + 2 x drain timeout + 2 s.
4. **Trusted Proxies** (audit #27, `src/proxy.agni`): opt-in `HostBuilder.with_trusted_proxies(TrustedProxyConfig)` installs an outermost middleware. Only when the transport peer is inside a trusted CIDR is a forwarding header read.
   - **One header source**: `TrustedProxyConfig.header: ForwardedHeader` = `.x_forwarded_for` (default) or `.forwarded` (RFC 7239, opt-in). Exactly that header read, never other one, never preference / fallback between them (attacker could inject whichever header the proxy does not strip). Multiple header lines of chosen name concatenated in order.
   - **Walk**: right to left; header lines split into element byte ranges up front (no allocation per element), each element parsed only when reached; at most `max_hops` (32) elements examined. Trusted hops skipped, first untrusted hop = client. Unknown / obfuscated / malformed element = unknown hop -> walk stops, client = last trusted hop. `Forwarded` element without `for=`, with duplicate `for=`, or with broken quoted-string in any parameter = malformed.
   - **`Forwarded` parsing**: one strict RFC 7239 / 9110 tokenizer (`scan_forwarded_element`) both splits elements and finds `for=`, so split + parse never disagree. Grammar: `element = [pair] *(OWS ";" OWS [pair])`, `pair = token "=" (token / quoted-string)`, keys + token values `tchar` only (no OWS around `=`), `quoted-string = DQUOTE *(qdtext / quoted-pair) DQUOTE` (no bare `"` inside), after a value only OWS then `;` / `,` / end. `,` / `;` inside quoted-string not separators. Error recovery: error outside quotes in element with no `"` -> that element malformed, resync at next `,` (`nonsense, for=x` still works); error inside quoted-string or any `"` in element -> rest of line = one malformed element (dangling client quote could otherwise swallow the element a proxy appended to same line -> spoof). Walk stops at it -> client never chooses result. Guarded by exhaustive table: every <= 4-byte mix of `"` `\` `,` `;` `=` SP `a` `6` before proxy-appended elements -> result in {peer, trusted hop, appended IP}. `[v6]` node must be followed by end or `:port` (1-5 digits); junk after `]` = malformed. Unquoted `for=` values must be tokens: `for=1.2.3.4:80` (`:` not tchar) = malformed, RFC requires quoting.
   - **CIDRs**: IPv4-mapped network (`::ffff:a.b.c.d/n`) normalized to v4 (`n - 96`) at parse time, since mapped peers compare as v4; mapped prefix < 96 rejected (`ConfigError`).
   - Only client IP applied: `ctx.req.remote_addr` becomes client IP; transport peer stays in `PeerAddr` extension. `proto=` / `host=` (and `X-Forwarded-Proto` / `-Host`) NOT applied: scheme / host stay from transport + `Host` header.
5. **Installed Logger** (audit #25): `install_ops_with_logger` publishes its logger as the `OpsLogger` app extension; access log and WebSocket open/close lines use it (`HostBuilder.with_logger` to override the stderr default).
6. **Production Detail Redaction**: When `OpsConfig.expose_health_details == false` (prod default), the JSON body contains only top-level `status` (`"healthy" | "degraded" | "unhealthy"`) and aggregate latency, omitting internal dependency names/errors; when `true`, includes per-check `{ "name", "status", "duration_ms", "detail" }`. Always sets `Cache-Control: no-store`.
7. **Endpoints**: Registered as `@AllowAnonymous` routes (unless overridden by `OpsConfig`), exempt from rate/body checks, using `std::json::writer::Writer`.

### 3.4 Ops Follow-ups (open)

- **std gap: no `UpDownCounter` in `std::diag::metric`** -> active request / WS counts kept as weft-side atomics + `Gauge` published at scrape (`observe_gauges`). Only `/metrics` scrape path publishes; other `MetricListener`s see value only as fresh as last scrape. Once std grows `UpDownCounter` (`add(+1/-1)` per event, listener sums) -> switch, drop `observe_gauges`.
- **semconv attrs missing on `http.server.request.duration`**: `url.scheme` (needs trusted scheme source; `proto=` not applied yet) and `error.type` (status class / exception type on 5xx). Add both with bounded values.
- **`proto=` / `host=` from trusted proxies**: not applied (client IP only). If added: same single-header rule + same right-to-left trust walk, never mixed with client-IP source.

---

## 4. WebSocket Route Helpers (`weft::ws`, `src/ws.agni`)

`App.ws` (`src/router.agni#L1575`) already registers matching `GET` (HTTP/1.1 `Upgrade: websocket`) and `CONNECT` (HTTP/2 RFC 8441 `:protocol: websocket`) routes. `src/ws.agni` provides the high-level `weft` ergonomics, DI scope lifecycle, D11 auth bridge, D12 observability, and graceful shutdown close semantics on top of `std::http::websocket::server` (`WsServerConfig`, `upgrade`, `upgrade_or_reject`).

### 4.1 Types & Pre-Upgrade State Bridging (`WsHandshakeInfo` + `WsSession`)

Because `RequestContext` is a non-storable `ref struct` tied to the dispatch stack frame while `std::http::websocket::server::upgrade` invokes `FnMut(&mut WebSocket, &Context): void + Share + Transfer` on the upgraded transport stream, `ws.agni` bridges all request context cleanly into an owned snapshot + optional scoped DI scope **before** returning `Response.upgrade(...)`:

```agni
module ws;

/// Owned request metadata captured during HTTP dispatch prior to protocol switch.
///
/// SAFETY: Contains only owned `String` / `ArrayList` / `Principal` / `SpanContext` scalars.
pub struct WsHandshakeInfo impl unsafe Share, unsafe Transfer {
    pub route_pattern: String;
    pub remote_addr: String;
    pub trace_id: String;
    pub span_context: trace::SpanContext?;
    pub path_params: ArrayList<QueryParam>;
    pub query_params: ArrayList<QueryParam>;
    pub principal: Principal?;
}

pub fn WsHandshakeInfo.path_param(self: &Self, name: StringView): StringView? from self;
pub fn WsHandshakeInfo.query_param(self: &Self, name: StringView): StringView? from self;
pub fn WsHandshakeInfo.require_principal(self: &Self): &Principal fails AuthError from self;

/// Per-connection WebSocket session passed to `weft` WS route handlers.
/// Holds the active `WebSocket`, captured handshake metadata, and optional DI `ServiceScope`.
pub ref struct WsSession {
    conn: &mut websocket::conn::WebSocket;
    info: &WsHandshakeInfo;
    scope: di::ServiceScope?;
}

pub fn WsSession.handshake(self: &Self): &WsHandshakeInfo from self;
pub fn WsSession.principal(self: &Self): &Principal? from self;
pub fn WsSession.path_param(self: &Self, name: StringView): StringView? from self;
pub fn WsSession.query_param(self: &Self, name: StringView): StringView? from self;
pub fn WsSession.subprotocol(self: &Self): StringView? from self;
pub fn WsSession.is_closed(self: &Self): bool;
pub fn WsSession.received_close(self: &Self): &websocket::conn::CloseFrame? from self;

/// Explicit error union for `WsSession` operations separating transport/protocol `WsError` from JSON errors.
pub enum WsSessionError impl fmt::Describe, unsafe Share, unsafe Transfer {
    ws { inner: websocket::error::WsError },
    json { detail: String },
}

/// Resolves scoped/singleton DI services on this WebSocket connection (mirroring `di::ServiceScope`).
pub fn WsSession.create<T>(self: &Self): T fails ConfigError;
pub fn WsSession.shared<T>(self: &Self): AtomicShared<T> fails ConfigError;
pub fn WsSession.try_resolve<T>(self: &Self): &T fails ConfigError from self;

/// Context-aware framing & typed JSON helpers delegating to `std::http::websocket::conn::WebSocket`.
pub fn WsSession.recv(self: &mut Self, ctx: &Context): websocket::conn::Message? fails WsSessionError;
pub fn WsSession.recv_idle(self: &mut Self, ctx: &Context, idle: Duration): websocket::conn::Message? fails WsSessionError;
pub fn WsSession.send_text(self: &mut Self, ctx: &Context, text: StringView) fails WsSessionError;
pub fn WsSession.send_binary(self: &mut Self, ctx: &Context, data: Slice<u8>) fails WsSessionError;
pub fn WsSession.send_json<T: json::typed::Encode>(self: &mut Self, ctx: &Context, value: &T) fails WsSessionError;
pub fn WsSession.recv_json<T: json::typed::Decode>(self: &mut Self, ctx: &Context): T? fails WsSessionError;
pub fn WsSession.ping(self: &mut Self, ctx: &Context, payload: Slice<u8>) fails WsSessionError;
pub fn WsSession.pong(self: &mut Self, ctx: &Context, payload: Slice<u8>) fails WsSessionError;
pub fn WsSession.close(self: &mut Self, ctx: &Context, code: u16, reason: StringView) fails WsSessionError;
```

**Borrows, not raw pointers (S3, audit #25)**: `WsSession` holds `conn: &mut WebSocket` and `info: &WsHandshakeInfo` borrowed from the upgrade callback frame; no `unsafe` remains in `src/ws.agni`. Compiler note: calling a `&mut` method directly through a `&mut` field of a `&mut Self` ref struct (`self.conn.read_message(ctx)`) fails with `E0902: reference liveness could not be established`; an explicit reborrow (`let conn = &mut *self.conn; conn.read_message(ctx)`) compiles. Field writes (`self.conn.n += 1`) are fine. Tracked as roadmap row G0.6 (cairn borrowck), not a blocker.

### 4.2 `WsRouteConfig` & Route Registration

```agni
/// `Fn`, not `FnMut`: one handler instance serves every concurrent connection of the route
/// (shared via `AtomicShared`), so it cannot take `&mut self`. Per-connection state lives in
/// handler locals or the session's DI scope; shared mutable state needs `Atomic` / `Mutex`.
pub type WsRouteHandlerFn = own Fn(&mut WsSession, &Context): void;

/// Route-level configuration for WebSocket endpoints (`App.ws_with` / `HostBuilder.ws*`).
pub struct WsRouteConfig impl unsafe Share, unsafe Transfer {
    pub ws: websocket::server::WsServerConfig;   // subprotocols, allowed_origins (weft allowlist, see 4.3), frame/message caps
    pub any_origin: bool;                        // allow_any_origin(): skip the Origin check (CSWSH opt-out)
    pub ambient_auth_ack: bool;                  // ack: any-origin / allowlisted null OK under cookie / Basic auth
    pub secure_origin_required: bool;            // same-origin only for https/wss Origins (auto when all listeners TLS)
    pub origin_required: bool;                   // require_origin_header(): reject requests without Origin
    pub allow_anonymous: bool;                   // default true if auth disabled; false when require_auth set
    pub required_schemes: String;                // optional comma-separated auth schemes
    pub required_roles: String;                  // optional comma-separated roles
    pub required_policy: String;                 // optional D11 policy name
    pub close_on_shutdown: bool;                 // default true: sends Close(1001, "server shutting down") when ctx cancels
    pub shutdown_close_grace: Duration;          // default 2s bounded close handshake
    pub summary: String;                         // optional D10 OpenAPI summary
}

pub fn WsRouteConfig.new(): Self;
pub fn WsRouteConfig.with_subprotocol(self: Self, proto: StringView): Self fails WsError;
pub fn WsRouteConfig.with_allowed_origin(self: Self, origin: StringView): Self fails WsError; // adds to same-origin
pub fn WsRouteConfig.allow_any_origin(self: Self): Self;
pub fn WsRouteConfig.allow_any_origin_with_ambient_auth(self: Self): Self;
pub fn WsRouteConfig.ack_ambient_auth_cross_origin(self: Self): Self;
pub fn WsRouteConfig.require_secure_origin(self: Self): Self;
pub fn WsRouteConfig.require_origin_header(self: Self): Self;
pub fn WsRouteConfig.with_max_frame_bytes(self: Self, n: usize): Self;
pub fn WsRouteConfig.with_max_message_bytes(self: Self, n: usize): Self;
pub fn WsRouteConfig.require_auth(self: Self): Self;
pub fn WsRouteConfig.require_role(self: Self, roles: StringView): Self;
pub fn WsRouteConfig.require_policy(self: Self, policy: StringView): Self;
pub fn WsRouteConfig.allow_anonymous(self: Self, allow: bool): Self;
```

**Registration APIs (`ws.agni` & `host.agni`, no foreign inherent methods on `router::App`)**:
```agni
pub fn ws_route<F: Fn(&mut WsSession, &Context): void + Share + Transfer>(
    app: &mut App,
    pattern: StringView,
    cfg: WsRouteConfig,
    handler: F
) fails ConfigError;

pub fn HostBuilder.ws<F: Fn(&mut WsSession, &Context): void + Share + Transfer>(
    self: &mut Self,
    pattern: StringView,
    handler: F
): &mut Self from self;

pub fn HostBuilder.ws_with<F: Fn(&mut WsSession, &Context): void + Share + Transfer>(
    self: &mut Self,
    pattern: StringView,
    cfg: WsRouteConfig,
    handler: F
): &mut Self from self;
```

**`App.ws_route` Execution & Safety Invariants**:
1. **D11 Auth Before `101` Upgrade**: Attaches `RouteMeta` tags (`auth.*`, `openapi.*`) and mounts both `.get` and `.connect` routes via `app.route_with_meta(...)` (instead of bare `app.route`, so `global_filter_runner` -> `AuthFilter` executes **before** handshake validation!). Missing credentials reject with `401` / `403` `ProblemDetails`, never returning `101 Switching Protocols`.
2. **DI Scope Lifecycle**: When registering via `HostBuilder.ws*`, captures the `ServiceProvider` clone (`sp.clone()`). Upon upgrade, calls `sp.create_scope()` to create a dedicated connection-lifetime `ServiceScope` for `WsSession`, dropped cleanly when the WS handler exits (note: HTTP dispatch's short-lived `DiScopeHandle` drops separately when HTTP `dispatch_ctx` unwinds!).
3. **Graceful Shutdown Close**: After `handler(&mut session, ctx)` returns, if `ctx.is_done()` and `!ws.is_closed()` and `cfg.close_on_shutdown`: sends `ws.close(&Context.timeout(cfg.shutdown_close_grace), 1001, "server shutting down")`. **std gap (S3)**: delivered over HTTP/2 only. On HTTP/1.1 (TCP and TLS) the cancelled read fires `std::net`'s stream abort hook (`stream_abort_hook`: `CancelIoEx` + `shutdown(SD_BOTH)` / `shutdown(fd, SHUT_RDWR)`), so the write half is gone before weft can send Close; the peer sees EOF. H2 upgraded streams only wake waiters on cancel, so Close(1001) arrives. Std follow-up (roadmap G3.5): keep the write half of an upgraded stream open after a cancelled read (or let the server send Close(1001) itself). `tests/m3_ws.agni` asserts 1001 over H2 and prompt session end over H1; the H1 1001 check is gated by `STD_H1_CANCEL_KEEPS_WRITE_HALF`.
4. **D12 Observability**: Increments `http_server_ws_active_connections` on entering the upgrade callback, decrements on exit (including early error), logs session open/close events (route, `trace_id`, close code, bytes/reason sanitized, no payload contents), and links an internal `Span` (`parent = &info.span_context`)!
5. **`Router.agni` Minor Fix**: Allow `App.ws` / `App.ws_route` to share one `RouteMeta` helper and enforce `App.validate_routes()` error capture identically to `.route_with_meta`.

### 4.3 Origin Policy (CSWSH, S3 audit #2)

Browsers attach cookies to cross-site WebSocket handshakes, so a cookie-authenticated WS route without an Origin check is open to cross-site WebSocket hijacking. weft owns the decision in `dispatch_ws_upgrade` and rejects with `403` ProblemDetails **before** `101`; std receives an empty `allowed_origins` (its exact-match list would reject same-origin and Origin-less clients).

| Request | Default | Knob |
|---|---|---|
| `Origin` same as `Host` (RFC 6454 tuple: host case-insensitive, port defaulted from the Origin scheme) | allow | `require_secure_origin()`: https/wss Origins only (auto when every `HostBuilder` listener is TLS) |
| no `Origin` (non-browser client) | allow | `require_origin_header()` -> 403 |
| `Origin: null` | 403 | allowlist `"null"` explicitly (any-origin under ambient auth, see below) |
| cross-origin | 403 | `with_allowed_origin("https://app.example")` (additive to same-origin) |
| malformed / multiple `Origin` or multiple `Host` | 403 | - |
| anything | allow | `allow_any_origin()` |

- Allowlist entries are normalized at build (`scheme://host[:port]`, default port dropped, host lowercased); `*` is a `ConfigError` pointing at `allow_any_origin()`; non-origin strings are a `ConfigError`.
- **Ambient credentials**: cookie sessions and HTTP Basic (browsers replay cached Basic credentials) ride along on cross-site handshakes. `allow_any_origin()` **or an allowlisted `"null"`** (sent by every sandboxed iframe, `data:` / `file:` page, so equivalent to any-origin) on a route while such a scheme is registered -> `ConfigError(.policy_violation)` at `build()` / `validate_routes()` (either registration order). Acks: `allow_any_origin_with_ambient_auth()` / `ack_ambient_auth_cross_origin()` (for the `null` entry). **Warning:** never allowlist `null` on a cookie / Basic route without a second CSRF defense in the WS protocol. Route meta tags: `auth::WS_ANY_ORIGIN_TAG` (`any` / `null`), `auth::WS_AMBIENT_AUTH_ACK_TAG`; check lives in `auth::validate_auth_route` (`AuthRegistry.has_ambient_credential_scheme`). Ambient = `AuthSchemeInfo.ambient` (explicit flag, S4 follow-up) or kind `cookie` / `basic`; built-in cookie sessions + Basic set `ambient: true`, built-in JWT + API-key schemes set `ambient: false`. The `AuthScheme.security_info` default (kind `.bearer`) sets `ambient: true` (fail closed, review S2): weft cannot know how a custom scheme's credential travels, so one that does not override `security_info` is treated as browser-replayed (Negotiate / NTLM, client certs, its own cookie). A custom header-token scheme that the browser never attaches on its own overrides `security_info` and states `ambient: false`.
- **Scheme limitation (not harmless)**: std's `Request` drops `:scheme` and carries no is-secure flag, so by default same-origin compares host + port only (the Origin scheme supplies the Host's default port). A network attacker who injects a page into `http://victim` (plaintext, e.g. via a captive portal / MITM) gets Origin `http://victim`; with a portless `Host: victim` on the TLS listener the default port follows the Origin scheme, so the check passes, and the browser sends `Secure` cookies on the `wss://` handshake -> session hijack. Mitigation: `require_secure_origin()` counts only `https` / `wss` Origins as same-origin; `HostBuilder.build()` enforces it on every WebSocket route of the App when every listener is TLS (HTTPS / HTTP/3): per route for `hb.ws*`, and App-wide via the `ws::WsHostOriginPolicy` extension read by `dispatch_ws_upgrade`, so routes mounted with `ws::ws_route(hb.app(), ...)` are covered too (S4 follow-up). Bare `App.serve_tls*` users and mixed HTTP + HTTPS hosts must set it themselves (mixed hosts: per route, only where plaintext clients are not expected). Std follow-up (roadmap G3.6): per-request scheme / is-secure for an exact tuple compare.
- **DNS rebinding**: same-origin trusts the `Host` header, which an attacker controls after rebinding their domain to the server's IP; the Origin then matches the attacker's own `Host`. Harmless for cookie / Basic CSWSH (the browser sends credentials for the attacker's host, not the victim's), but it reaches unauthenticated / IP-trusted WS routes (localhost dev servers, intranet). Future item: `HostBuilder` allowed-hosts list (reject unknown `Host` before routing, like ASP.NET `AllowedHosts`).
- H2: `:authority` is copied into `Host` by std, so the same check covers RFC 8441 upgrades.

---

## 5. D10 — OpenAPI 3.1 Schema Generation & Docs UI (`weft::openapi`)

### 5.1 Metadata Annotations (`src/openapi.agni`)

```agni
@meta::annotation("struct", "fn")
pub ref struct OpenApiTag {
    pub name: StringView;
    pub description: StringView;
}

@meta::annotation("fn")
pub ref struct Summary {
    pub text: StringView;
}

@meta::annotation("fn")
pub ref struct Description {
    pub text: StringView;
}

@meta::annotation("fn")
pub struct Deprecated {}

@meta::annotation("fn")
pub ref struct OperationId {
    pub id: StringView;
}

/// Excludes a controller struct or endpoint method from the generated OpenAPI document.
@meta::annotation("struct", "fn")
pub struct HideFromDocs {}

/// Declares an explicit additional HTTP status response schema description in docs.
@meta::annotation("fn")
pub ref struct ResponseDoc {
    pub status: u16;
    pub description: StringView;
    pub media_type: StringView;
}
```

### 5.2 Core Types & `OpenApiSchema` Interface

```agni
/// JSON Schema 2020-12 / OpenAPI 3.1 schema node.
pub struct SchemaNode impl unsafe Share, unsafe Transfer { ... }

/// Cycle-safe schema registry building `components.schemas` (`$defs`).
pub struct SchemaRegistry impl unsafe Share, unsafe Transfer {
    schemas: ArrayList<(String, SchemaNode)>;
    name_by_type: Map<TypeId, String>;
    in_progress: ArrayList<TypeId>;     // recursion guard -> emits {"$ref": "#/components/schemas/<Name>"} immediately!
}

/// Field-level schema extraction trait so `Option<T>`, `ArrayList<T>`, primitives, and DTOs unwrap cleanly.
pub interface OpenApiField {
    fn openapi_schema(reg: &mut SchemaRegistry): SchemaNode;
    fn openapi_nullable(): bool { return false; }
}

/// Explicit schema customization interface for user DTOs (`MyDto impl OpenApiSchema;` or `reg.register_record<MyDto>()`).
pub interface OpenApiSchema {
    fn schema_name(): StringView;
    fn build_schema(reg: &mut SchemaRegistry): SchemaNode;
}

/// Derives short schema name from `std::reflect::type_name<T>()` (splitting after last `"::"`), disambiguated in `SchemaRegistry`.
pub fn default_record_schema<T: meta::Record>(reg: &mut SchemaRegistry): SchemaNode;
```

**How `SchemaRegistry` Prevents Both `E0806` and Infinite Recursion**:
1. **Composable Field Unwrapping & `E0806` Safety**:
   - All built-in scalars (`bool`, `i8..i64`, `isize`, `u8..u64`, `usize`, `f32`, `f64`, `String`, `StringView`), `Option<T: OpenApiField>` (unwraps `T` recursively and appends `"null"` type or `"oneOf": [schema, {"type": "null"}]`), and `ArrayList<T: OpenApiField>` (emits `{"type": "array", "items": T.openapi_schema(reg)}`) implement `OpenApiField`.
   - `JsonBody<T: OpenApiField>`, DTO structs (`D: meta::Record + OpenApiSchema`), and non-body server helpers (`AtomicShared<T>`, `ServiceRef<T>`, `MultipartForm`, `Principal` which are skipped on input structs via `f.has<FromServices>()` / `f.has<FromPrincipal>()` / `f.has<FromMultipart>()`) ensure no accidental `E0806` failures.
   - Maps M2 `@Required` + `!F.openapi_nullable()` fields into JSON Schema `"required": [...]`.
2. **Validation Constraint Mapping**:
   - `@Length { min, max }` / `@TrimmedLength { min, max }` -> `"minLength"`, `"maxLength"`.
   - `@NonBlank` -> `"minLength": 1, "pattern": ".*\\S.*"`.
   - `@Range { min, max }` / `@FloatRange { min, max }` -> `"minimum"`, `"maximum"`.
   - `@Positive` -> OpenAPI 3.1 numeric `"exclusiveMinimum": 0`.
   - `@OneOf { values }` (`"low|medium|high"`) -> `"enum": ["low", "medium", "high"]`.
   - `@Email` -> `"format": "email"`.
   - `@Pattern { regex }` -> `"pattern": "<regex>"`.
   - `@DefaultStr` / `@DefaultInt` / `@DefaultFloat` / `@DefaultBool` -> `"default": ...`.
3. **Cycle Safety (`in_progress: ArrayList<TypeId>`)**:
   - Before traversing `T`'s fields, `register_named_schema(type_id<T>(), name)` inserts `tid` into `in_progress`. Any self-referential or mutually recursive field referencing `tid` stops immediately and returns `SchemaNode.ref_schema(name)` (`"$ref": "#/components/schemas/<Name>"`), then `tid` is popped when `build_schema` completes.
   - Colliding short type names from distinct modules (`a::Item` vs `b::Item`) disambiguate cleanly using module-qualified name suffix (`Item_2` or `a_Item`).

### 5.3 Route & Controller Discovery (`OpenApiRegistry`)

```agni
pub enum DocsUi: u8 impl Eq {
    none = 0,
    builtin_html = 1,     // self-contained CSP-safe HTML/CSS/JS interactive explorer (zero CDN/network needed)
    swagger_cdn = 2,      // Swagger UI HTML pointing to configurable swagger-ui-dist URL
    scalar_cdn = 3,       // Scalar API Reference HTML pointing to configurable CDN URL
}

pub struct OpenApiConfig impl unsafe Share, unsafe Transfer {
    pub enabled: bool;              // default true
    pub title: String;              // default "Weft API"
    pub version: String;            // default "1.0.0"
    pub description: String;
    pub spec_path: String;          // default "/openapi.json"
    pub docs_path: String?;         // default null (disabled by default; opt-in e.g. "/docs")
    pub docs_ui: DocsUi;            // default .builtin_html when docs_path != null
    pub cdn_url: String;            // configurable Swagger/Scalar asset URL when using CDN modes
    pub cdn_js_integrity: String;   // SRI pin for the CDN script (with_cdn_integrity)
    pub cdn_css_integrity: String;  // SRI pin for swagger-ui.css (Scalar: unused)
    pub cdn_allow_unpinned: bool;   // allow_unpinned_cdn(): explicit opt-out of SRI
    pub pretty_json: bool;          // default true
    pub include_untagged_routes: bool; // include closure routes registered via App.get/post/ws
    pub require_auth: bool;         // protect /openapi.json and /docs behind AuthFilter when true
    pub servers: ArrayList<OpenApiServer>;
}
```

**`/docs` XSS & Origin Security Invariants** (S4, audit #9):
- HTML text / attributes: `std::encoding::escape::escape_attr` (lossless; UTF-8 passes through — the old local escaper mapped non-ASCII to `?`).
- `<script>` string literals: `openapi::js_string_escape` — `\` -> `\\`; `'` -> `\u0027`, `"` -> `\u0022`, `<` -> `\u003C`, `>` -> `\u003E`, `&` -> `\u0026`; bytes < 0x20 and 0x7F -> `\u00XX`; U+2028 / U+2029 -> `\u2028` / `\u2029`; other UTF-8 kept. No `</script>` breakout, no line-terminator break. (No std JS-string escape yet — std gap, repo ROADMAP G2.6 `std::encoding::escape::escape_js_string`.)
- Inline code pinned by CSP hash, never `'unsafe-inline'` for script: builtin explorer `script-src 'sha256-..'; style-src 'sha256-..'`; Swagger `script-src <cdn origin> 'sha256-..'` (style keeps `'unsafe-inline'`, Swagger UI injects styles). All modes add `base-uri 'none'; form-action 'none'; frame-ancestors 'none'`. Hash = `sha256` + base64 of the exact inline body (`csp_hash_source`).
- Validates `cdn_url` when `docs_ui` is `.swagger_cdn` or `.scalar_cdn`: MUST start with `"https://"` and contain no whitespace/quotes/control chars, failing fast with `ConfigError` at `HostBuilder.build()`.
- CDN assets pinned by Subresource Integrity (review S1): `OpenApiConfig.with_cdn_integrity(js, css)` -> `integrity="sha384-..." crossorigin="anonymous"` on the CDN `<script>` (and Swagger's `<link rel=stylesheet>`). SRI metadata = space-separated `sha256-` / `sha384-` / `sha512-` + base64 tokens, validated (anything else -> `ConfigError(.config_validation)`). A CDN `docs_ui` without pins (Swagger: js + css; Scalar: js) -> `ConfigError` at build unless `allow_unpinned_cdn()` (explicit: a compromised CDN then runs script on the docs origin). No pinned defaults: weft ships no default `cdn_url` / version, so the app pins the exact versioned file it names (`openssl dgst -sha384 -binary f.js | openssl base64 -A`). `builtin_html` needs no CDN (default, recommended).
- Emits strict security headers on `/docs`: `Content-Security-Policy` (`default-src 'none'; connect-src 'self'; script-src ...; style-src ...`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

**`/openapi.json` serving** (S4, audit #15): spec built once at mount (after every route is registered, `HostBuilder.build` step 6.3), held as `SpecPayload { json, etag }` (strong ETag = `std::http::conditional::etag_from_bytes`: quoted body length + FNV-1a 64 hash, hex; a cache validator, not a security digest). Per request: `If-None-Match` match -> `304` (empty body); else `200 application/json`, `ETag`, `Cache-Control: no-cache`, `X-Content-Type-Options: nosniff`. One memcpy per request: `ResponseBody` has no shared-bytes variant (std gap). Routes added after mount are not in the spec (none can be: build is the last registration point). Bare `App` (no `HostBuilder`): call `openapi::mount_openapi_endpoints(&mut app)` after the last route **and** after the auth registry install (`auth::install_auth_registry` / `install_shared_auth_registry`); routes or schemes added later are missing from the frozen spec / `securitySchemes`. Both endpoints carry `openapi.hide`; `allow_anonymous` unless `OpenApiConfig.require_auth` -> served under `require_auth_by_default` (tested).

**Automatic Capture During Controller & Route Registration**:
1. **`Input` Parameter Extraction (`binding.agni` + `controller.agni` acyclic handoff)**:
   - Shared controller parameter annotations (`@Path`, `@PathAs`, `@Query`, `@QueryAs`, `@Header`, `@Body`) live in `binding.agni` and are `pub import`ed in `controller.agni` (100% backward-compatible with `weft::controller::Path` etc.) so `openapi.agni` NEVER imports `controller.agni`!
   - `collect_input_openapi<Input: meta::Record>` skips `f.has<FromServices>()` and `f.has<FromPrincipal>()` (server-side only!), and inspects `@FromRoute`/`@Path`, `@FromQuery`/`@Query`, `@FromHeader`/`@Header`, `@FromCookie*`, `@FromForm*`, `@FromMultipart`, and `@FromBody` cleanly.
   - Notice: `collect_input_openapi` inspects `Input` via unbounded `const for` (skipping `@FromServices` / `@FromPrincipal`) so arbitrary DI/principal fields never emit schema noise or hit `E0806`.
2. **Action Body & Return Mapping (`controller.agni` integration)**:
   - For 4-arg controller methods `(self, ctx, input, body)`, automatically records `B: meta::Record + Decode` as `"application/json"` `requestBody` (`required: true`) and promotes its schema into `components.schemas`.
   - Return type `R` describes itself statically (S4, audit #24; `src/describe.agni`): `IntoResponse.describe_response(out: &mut ResponseShapes)` / `IntoActionResult.describe_action_result(out)` — defaulted static interface methods (default: untyped `200 OK`), called as `R.describe_*` from controller registration (`describe_res<R>` / `describe_act<R>`). A defaulted method, not a separate `DescribeResponse` bound: no specialization / impl query, an unmet `const for` bound is a hard E0806, so an extra bound would break every user `IntoResponse` type. User types override the method to document themselves. Built-ins:
     - `NoContent` -> `204` (no content).
     - `Created<T>` -> `201` + `Location` header + `application/json` typed `T`.
     - `Json<T>` -> `200` `application/json` typed `T`.
     - `Negotiated<T>` -> `200` (`application/json` typed via `Negotiable.openapi_json_type()` — `NegotiatedJson<T>` returns `type_id<T>`, others `null` -> `{}`; `text/plain`; `text/html`) + `406` problem. Runtime status (`with_status` / `created`) is not static: document with `@ResponseDoc`.
     - `Result<T, E>` -> `T`'s responses + `default` `application/problem+json` `$ref ProblemDetails`.
     - `String` / `StringView` -> `200 text/plain` string; `ProblemDetails` -> `default` problem; `Response` -> untyped `200`.
   - Shapes carry `TypeId`s, resolved at document build (`SchemaRegistry.schema_for_type_id`): built-in scalar table, else registered record alias (`$ref`, nullable / array wrappers), else `{}`. Response-only DTOs: `HostBuilder.openapi_register_record<T>()` (no impl query -> cannot auto-register a `Json<T>`'s `T`; request DTOs / bodies are registered automatically). No `reflect::type_name` parsing for responses; the remaining type-name fallback is input fields typed `Option` / `ArrayList` / `JsonBody` of an unregistered record (degrades to `{}` / `object`).
   - Merge: explicit `@ResponseDoc` wins per status; binding failures add `400` (operation has params or body) and `422` (body) problems; `401` / `403` from security; responses sorted by status key (`default` last).
3. **Security Scheme Auto-Wiring**:
   - Reads `AuthSchemeInfo` from the registry `AuthFilter` enforces (`InstalledAuthRegistry` under `HostBuilder`, else a plain `AuthRegistry` extension — S4 fix: hosted apps used to emit no security at all) -> `components.securitySchemes`: `.bearer` -> `http bearer` (+ `bearerFormat`), `.basic` -> `http basic`, `.api_key_header` / `.api_key_query` / `.cookie` -> `apiKey` `in: header|query|cookie`. Keys: `bearerAuth` / `apiKeyAuth` / `basicAuth` / `cookieAuth` for default names, else the scheme name; collisions get `_2`, `_3`.
   - `ApiKeyAuth.with_query_param(true, ..)` still documents only the header form (one `AuthSchemeInfo` per scheme; header-or-query needs two OR'd schemes) — follow-up. Custom schemes can report `.api_key_query`.
   - Reads `auth.*` metadata from each route -> emits per-operation `"security"` (omitted for `@AllowAnonymous`; one requirement per scheme, or per `@Authorize { schemes }` entry) and `401` / `403` (roles / scopes / policy) `ProblemDetails` responses.
   - Document validity: `openapi: 3.1.0`, `jsonSchemaDialect: https://spec.openapis.org/oas/3.1/dialect/base`, catch-all `{*rest}` -> `{rest}` path keys, deterministic bytes (ops / schemas / tags / responses sorted).
4. **Manual / Functional Route & Build-Time Support (`weft::openapi` free function)**:
   - `openapi::openapi_document(app: &App): OpenApiDoc?` + `OpenApiDoc.to_json(self: &Self, pretty: bool): String` allow snapshot/golden testing in `tests/` and CLI export without starting a socket!
   - `@HideFromDocs` excludes ops/metrics/internal routes automatically when desired (`OpsConfig` endpoints can be included or hidden cleanly via `OpenApiConfig`).

---

## 6. `HostBuilder`, `App`, `Binding`, & `Controller` Integration Plan

### 6.1 Fluent `HostBuilder` API Additions (`src/host.agni`)

```agni
// D11 Auth
pub fn HostBuilder.enable_auth(self: &mut Self, reg: AuthRegistry): &mut Self from self;
pub fn HostBuilder.add_jwt_auth(self: &mut Self, cfg: JwtVerifyConfig): &mut Self from self;
pub fn HostBuilder.add_api_key_auth(self: &mut Self, auth: ApiKeyAuth): &mut Self from self;
pub fn HostBuilder.add_basic_auth(self: &mut Self, auth: BasicAuth): &mut Self from self;
pub fn HostBuilder.add_cookie_session(self: &mut Self, mgr: CookieSessionManager): &mut Self from self;
pub fn HostBuilder.add_auth_policy<F: Fn(&Principal, &RequestContext): bool + Share + Transfer>(
    self: &mut Self, name: StringView, policy: F
): &mut Self from self;

// D12 Ops
pub fn HostBuilder.enable_ops(self: &mut Self, cfg: OpsConfig): &mut Self from self;
pub fn HostBuilder.add_health_check<C: HealthCheck + Share + Transfer>(self: &mut Self, chk: C): &mut Self from self;
pub fn HostBuilder.add_ready_check<F: Fn(&Context): HealthCheckResult + Share + Transfer>(
    self: &mut Self, name: StringView, timeout: Duration, f: F
): &mut Self from self;
pub fn HostBuilder.add_live_check<F: Fn(&Context): HealthCheckResult + Share + Transfer>(
    self: &mut Self, name: StringView, timeout: Duration, f: F
): &mut Self from self;

// D10 OpenAPI
pub fn HostBuilder.enable_openapi(self: &mut Self, cfg: OpenApiConfig): &mut Self from self;
pub fn HostBuilder.openapi_register_schema<T: meta::Record + OpenApiSchema>(self: &mut Self): &mut Self from self;

// WebSocket
pub fn HostBuilder.ws<F: Fn(&mut WsSession, &Context): void + Share + Transfer>(
    self: &mut Self, pattern: StringView, handler: F
): &mut Self from self;
pub fn HostBuilder.ws_with<F: Fn(&mut WsSession, &Context): void + Share + Transfer>(
    self: &mut Self, pattern: StringView, cfg: WsRouteConfig, handler: F
): &mut Self from self;
```

### 6.2 `HostBuilder.build()` Exact Ordering Invariants (`src/host.agni`)

1. Snapshot config & build `ServiceProvider` (including `HealthRegistry`, `AuthRegistry`, `OpsConfig`, `PrometheusMetricStore`, `CookieSessionManager` / `JwtSigner` singletons if configured so controllers can inject them via `@Inject`!).
2. Install `ErrorAdviceRegistry` (with `AuthError`, `WsError` pre-registered), `FilterRegistry` (adding `AuthFilter` automatically if `AuthRegistry` enabled!), and `CodecRegistry`.
3. Install `OpsMiddleware` via `app.prepend_middleware(...)` (guaranteeing outermost trace span, request ID, active-request gauge, and JSON access log wrap `404`s, `401`s, `422`s, and `500`s alike!) and attach `ListenerGuard` lifecycle hook to detach metrics cleanly on `Host` stop.
4. Initialize `OpenApiRegistry` extension on `App` before controller mounters run so `controller::register_unified*` pushes every discovered endpoint directly into it.
5. Mount controllers, WS routes, Ops endpoints (`/health/live`, `/health/ready`, optional `/metrics`), and OpenAPI endpoints (`/openapi.json`, optional `/docs`).
6. Run `app.validate_routes()` (D7 fail-fast: checks route syntax, `@Pattern` regexes, duplicate routes, `@RequirePolicy` existence, and auth scheme validity).
7. Bind TCP / TLS / QUIC listeners synchronously; register pre-drain hook on shutdown so `/health/ready` flips `503` while in-flight requests drain.

---

## 7. `samples/todo_api/` Showcase & Verification Plan

### 7.1 `samples/todo_api/` M3 Enhancements

| File | M3 Addition |
|---|---|
| `src/config.agni` | Add `jwt_secret: String` (`@Secret`), `cookie_key_hex: String` (`@Secret`), `ops_metrics: bool` to `TodoSettings` |
| `src/auth_setup.agni` | Replace M2 stub token check with real `JwtVerifier` (`HS256`) + `JwtSigner` + `CookieSessionManager` (`XChaCha20-Poly1305`) + `todo.writer` policy |
| `src/controller.agni` | Annotate with `@OpenApiTag`, `@Summary`, `@Description`, `@Authorize`, `@RequireRole` / `@RequirePolicy`, `@AllowAnonymous` on `POST /api/v1/session/login` issuing signed JWT + encrypted `HttpOnly` cookie + CSRF token |
| `src/ops_setup.agni` | Add `TodoRepoHealthCheck` (`HealthCheck` verifying repo lock/state under `Context` timeout) + enable `OpsConfig` (`/health/live`, `/health/ready`, `/metrics`) |
| `src/ws_events.agni` | Add `/ws/todos` `WsRouteConfig` route broadcasting/echoing live todo notifications (`@RequireRole("reader")` / query/header bearer token) |
| `tests/todo_api_test.agni` | Extend `TestServer` suite to verify real JWT (`401`/`403`/`200` + expired/tampered/`alg:none`), AEAD cookie session + CSRF rejection, `/openapi.json` 3.1 schema snapshot, `/health/live` + `/health/ready` (`200` -> `503` on simulated failure/drain), `/metrics` Prometheus counter/histogram output, `traceparent` echo, and live WebSocket loopback handshake + message exchange + clean close |

### 7.2 Incremental Implementation Slices & Acceptance Gates

1. **S1 (`src/auth.agni` + `binding.agni` `@FromPrincipal` + `tests/m3_auth_test.agni`)**:
   - `Principal`, `AuthError`, `JwtVerifier` (`HS*`/`EdDSA`/`ES256`/`RS*`), `JwtSigner`, `ApiKeyAuth`, `BasicAuth`, `CookieSessionManager` + CSRF, `@AllowAnonymous`/`@Authorize`/`@Require*`, `AuthFilter`, D7 policy/scheme check.
   - Tests: RFC 7515/7519 vectors, `alg:none` rejection, key-confusion rejection, expired/nbf skew, `kid` rotation, AEAD cookie tamper + wrong-cookie AAD transplant rejection, `401` `WWW-Authenticate` + `403` `ProblemDetails` without body read, D7 unknown-policy failure.
2. **S2 (`src/ops.agni` + `src/proxy.agni` + `host.agni` drain grace + `tests/m3_ops.agni`)**:
   - `OpsMiddleware`, `SpanContext.parse_traceparent`/`format_traceparent`, `JsonLogger` access log redaction, `PrometheusMetricStore` (`MetricListener` + series cap + bucket histograms), `HealthRegistry` (`/health/live`, `/health/ready` + timeout + drain).
   - Tests: `traceparent` propagation + invalid header sanitization, route-template metric label invariance (`404` -> `"_unmatched"`, `/todos/1` -> `"/api/v1/todos/{id}"`), sensitive header redaction, `503` on unhealthy/draining readiness & timeout check cancellation; hung ctx-ignoring check bounded, single-flight + TTL cache, series cap overflow, exposition grammar, `drain_grace` live window, trusted-proxy hop walk.
3. **S3 (`src/ws.agni` + `router.agni` WS meta + `tests/m3_ws_test.agni`)**:
   - `WsSession`, `WsHandshakeInfo`, `WsRouteConfig`, `App.ws_route`, D11 auth gate pre-upgrade, DI `ServiceScope` per WS session, `1001` shutdown close, D12 active-connection gauge.
   - Tests: HTTP/1.1 + H2 CONNECT upgrade, path/query/principal access, `401`/`403` rejection before `101`, JSON frame round-trip, graceful host shutdown triggers `Close(1001)`.
4. **S4 (`src/openapi.agni` + `tests/m3_openapi_test.agni`)**:
   - Annotations, `OpenApiSchema`, cycle-safe `SchemaRegistry` (`$ref`), validation/binding/auth extraction, `OpenApiDoc.to_json`, `/openapi.json`, `/docs`.
   - Tests: OpenAPI 3.1.0 validity, `@Length`/`@Range`/`@Positive`/`@OneOf`/`@Pattern` schema output, recursive struct `$ref` termination, `@FromServices`/`@FromPrincipal`/`@HideFromDocs` omission, `@AllowAnonymous` vs `@Authorize` security emission, deterministic output across runs.
   - Done (`tests/m3_openapi.agni`): above + securitySchemes for bearer JWT / apiKey header / apiKey query (custom scheme) / basic / cookie session, typed response shapes (audit #24), `/openapi.json` + `/docs` anonymous under `require_auth_by_default`, lossless docs escaping + `</script>` injection + CSP hashes (audit #9), prebuilt spec bytes + ETag / 304 (audit #15). Same slice: S3 follow-ups — App-wide WS secure origin on TLS-only hosts, `AuthSchemeInfo.ambient` (§4.3). Review 1: router precedence is order-independent (static > `{param}` > `{*wildcard}` per segment, same-shape same-method -> `ConfigError(.ambiguous_route)`; M2 doc §1.2), so controller fixtures keep natural static siblings (`/items/hello`, `/items/secret` beside `/items/{id}`).
5. **S5 (`src/controller.agni` + `src/host.agni` + `src/lib.agni` + `samples/todo_api/`)**:
   - Full `HostBuilder` wiring, `todo_api` M3 showcase, and `python packages/weft/tools/check.py` (compile check across targets + full `crux test` green).

### 7.3 Failure Modes & Edge-Case Checklist

| Scenario | Required M3 Behavior |
|---|---|
| JWT with `"alg": "none"` or RSA public key sent as HS256 | Rejected immediately (`401` `.unsupported_algorithm` / `.invalid_signature`) before claim parsing |
| Route has `@RequirePolicy("missing")` | Fails fast at `HostBuilder.build()` (`ConfigError`), never binds port |
| Cookie-authenticated `POST` without valid `X-CSRF-Token` | Rejected `403` `.csrf_mismatch`; `Bearer`-authenticated `POST` unaffected |
| Request bursts to 10k distinct 404 paths (`/x/1..10000`) | All share metric label `route="_unmatched"` (bounded memory, 1 series) |
| Slow dependency hangs readiness check beyond `timeout` | Cancelled via `Context.with_timeout`, readiness returns `503` (`unhealthy`) |
| `Host` enters graceful shutdown drain | `/health/ready` flips `503` immediately; active WS sessions receive `Close(1001)` |
| Recursive DTO (`struct Tree { children: ArrayList<Tree> }`) in OpenAPI | `SchemaRegistry.in_progress` emits `"$ref": "#/components/schemas/Tree"` without stack overflow |
| Input struct mixes `@FromQuery` + `@FromServices` + `@FromPrincipal` | Compiles cleanly with zero `E0806`; OpenAPI emits only query parameter |
| Docs title holds `</script>` / non-ASCII | HTML / JS-escaped losslessly; inline script pinned by CSP sha256, no `'unsafe-inline'` script |
| `require_auth_by_default` with OpenAPI enabled | `/openapi.json` + `/docs` stay anonymous `200` unless `OpenApiConfig.require_auth` |

---

## 8. Implementation Notes (M3 done, 2026-12-11)

### 8.1 What shipped

| Slice | Code | Tests |
|---|---|---|
| S1 D11 auth | `src/auth.agni` (Principal, AuthError, JwtVerifier / JwtSigner, ApiKeyAuth, BasicAuth, CookieSessionManager + CSRF, AuthRegistry, AuthFilter, handler auth gate, D7 checks), `binding.agni` `@FromPrincipal`, `host.agni` `add_*_auth` | `tests/m3_auth.agni` |
| S2 D12 ops | `src/ops.agni` (OpsMiddleware, PrometheusMetricStore, HealthRegistry single-flight + TTL), `src/proxy.agni` (trusted proxies), `host.agni` drain grace / logger | `tests/m3_ops.agni` |
| S3 WebSocket | `src/ws.agni` (WsSession borrows, WsRouteConfig, origin policy, DI scope per session, 1001 close), `router.agni` WS meta | `tests/m3_ws.agni` |
| S4 D10 OpenAPI | `src/openapi.agni`, `src/describe.agni` (typed response shapes), `router.agni` precedence | `tests/m3_openapi.agni`, `tests/route_precedence.agni` |
| S5 showcase | `samples/todo_api` (below) | `samples/todo_api/tests/todo_api_test.agni` |

**S5 `samples/todo_api`** (kept minimal, not the full §7.1 plan): one `ApiKeyAuth` scheme, key principal holds role
`writer`, `@auth::RequireRole { roles: "writer" }` on every write, reads anonymous (no auth tags,
`require_auth_by_default` off); `OpsConfig.with_service` + `expose_metrics_endpoint` + one `repo` readiness check;
`OpenApiConfig` + `/docs` (`builtin_html`, no CDN); `hb.ws_with("/ws/todos", ...)` with the default same-origin
policy. The M2 hand-rolled `AuthFilter` (hardcoded bearer tokens + a client-settable `todo_role` cookie, i.e. anyone
could log in as writer) and the `/session` endpoint are gone.
- **API key from config**: `auth.api_key` (`AuthSettings`, `@Secret`, `@Length { min: 16 }`, no default). `ApiKeyAuth`
  is built at configure time, so `configure_host` reads the key from an early `hb.config().build()` snapshot; config
  layers must be added first (`add_config_sources` in `main`, `override_toml` / `override_env` in tests). Missing /
  short key -> no key registered and `build()` fails on `AuthSettings` validation (tested). `config.toml` carries a
  marked demo key for the loopback listener; env `TODO_AUTH__API_KEY` overrides it (tested via `override_env`).
  Same snapshot reads `todo.access_log` (default on) -> `OpsConfig.log_requests`; tests set it off.
  `/metrics` stays anonymous (loopback demo; production -> `metrics_require_auth`).
- **Change feed is pull, not push**: each client text frame gets a `ChangeBatch { cursor, events }` of changes
  since the previous reply (`ChangeFeed`, bounded to 256 events). Push needs a read that can time out without
  killing the connection; on HTTP/1.1 a cancelled / timed-out read fires std's stream abort hook (same std gap as
  §4.2 item 3, roadmap G3.5), so the session only reads without a deadline.
- Tests: CRUD behind the key (401 without / wrong key, `X-API-Key` + `Authorization: ApiKey`), env key override +
  missing / short key build failure, spec `apiKeyAuth` scheme + security on writes only + 401 / 403 docs, `/docs`
  CSP, health live / ready, `/metrics` route-template labels, WS Origin 403 / 101 in memory, live cross-origin 403 +
  feed round trip.

### 8.2 Deviations from the design above

- **Route precedence** (S4 review): order-independent, most specific wins per segment, static > `{param}` >
  `{*wildcard}`; same-shape same-method routes -> `ConfigError(.ambiguous_route)`. Specificity is compared before
  method, so a more specific `GET` reached by the `HEAD` -> `GET` fallback beats a less specific explicit `HEAD`
  route (M2 doc §1.2, `tests/route_precedence.agni`).
- **Ambient default true**: `AuthScheme.security_info`'s default (custom schemes) sets `ambient: true`, fail closed;
  custom header-token schemes override with `ambient: false` (§4.3).
- **SRI required for CDN docs**: `.swagger_cdn` / `.scalar_cdn` without `with_cdn_integrity` pins fail the build unless
  `allow_unpinned_cdn()`; weft ships no default CDN URL / version; `builtin_html` is the default (§5.3).
- **Empty auth lists rejected**: `auth.schemes` / `roles_all` / `roles_any` / `scopes` / `policy` tags whose CSV is
  empty are a D7 `ConfigError`; at runtime (hand-wired `App`) they fail closed 401 / 403 (§2.6).
- **Handler auth gate + registry ⇒ filter** invariants (S1 fix rounds, §2.6) and **`AuthSchemeInfo.ambient`** are
  additions, not in the original plan.
- **todo_api scope**: no JWT / cookie session / policy in the sample (covered by `tests/m3_*.agni`); pull feed (8.1).

### 8.3 Follow-ups

Tracked in `ROADMAP.md` "M3 follow-ups": bare-`App` raw `AtomicShared<AuthRegistry>` detection, API-key query form in
the spec, std `UpDownCounter`, `url.scheme` / `error.type` metric attrs, trusted-proxy `proto=` / `host=`, allowed-hosts
list (DNS rebinding), server-push feed after std G3.5, shared-bytes `ResponseBody`, std rows G0.6 / G2.6 / G3.5 /
G3.6. Audit phase A (A1-A5) next.
