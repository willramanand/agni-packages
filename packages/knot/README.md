# knot

JOSE / JWS / JWT signing & verification, rotated JWK / JWKS caching, OAuth 2.0 + PKCE (S256), and OpenID Connect (OIDC) client primitives for Agni.

## Capabilities

- **Hardened JWT / JWS (`RFC 7519`, `RFC 8725`)** — Sign (`HS256`, `HS384`, `HS512`, `EdDSA`) and verify (`HS*`, `EdDSA`, `ES256`, `RS256`/`RS384`/`RS512`) with explicit algorithm allowlists, `exp`/`nbf`/`iss`/`aud`/`sub` enforcement, clock-skew tolerance, and `alg: "none"` rejection.
- **Typed custom claims** — `VerifiedJwt::decode<T>()` decodes verified JWT payload bytes directly into any `std::json::typed::Decode` struct; unverified tokens use a distinct `UnverifiedJwt` type.
- **Thread-safe rotated `JwksCache`** — Concurrent `RwLock` lookups, single-flight remote refresh (`JwksCache::remote`) with cooldown rate-limiting, `with_max_stale` outage fallback, and strict rejection of symmetric `oct` / `use: "enc"` / `alg: "none"` JWKs.
- **OAuth 2.0 + PKCE (`RFC 6749`, `RFC 7636`)** — OS-random PKCE `S256` challenges, CSRF `state`/`nonce` helpers, hardened authorization URL construction, and form-encoded `TokenRequest` / `TokenResponse` parsing.
- **OpenID Connect 1.0** — HTTPS-enforced `OidcDiscovery` parsing and `OidcIdTokenVerifier` with `nonce`, `azp`, and `at_hash` verification.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add knot
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
knot = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
knot = { path = "../agni-packages/packages/knot" }
```

## Examples

### Sign & Verify JWTs (`JwtSigner` + `JwtVerifier`)

```agni
import knot::JwtClaims;
import knot::JwtSigner;
import knot::JwtVerifier;
import knot::JwtVerifyOptions;
import knot::KnotError;
import std::time::duration::Duration;

fn jwt_roundtrip() fails KnotError {
    let secret = "0123456789abcdef0123456789abcdef".bytes(); // >= 32 bytes for HS256
    let signer = try JwtSigner::hs256("k1", secret);

    let claims = JwtClaims::new("user-42")
        .with_issuer("https://auth.example")
        .with_audience("api")
        .with_role("admin")
        .with_scope("read")
        .with_claim("tenant", "acme");

    let token = try signer.sign(&claims, Duration::from_secs(900));

    let verifier = try JwtVerifier::new(
        JwtVerifyOptions::new()
            .with_key("k1", signer.verify_key())
            .with_issuer("https://auth.example")
            .with_audience("api")
            .with_clock_skew(Duration::from_secs(30))
    );

    let verified = try verifier.verify(token.view());
    assert(verified.claims.subject == "user-42", "subject");
    assert(verified.claims.has_role("admin"), "role");
    return ok();
}
```

### Typed Custom Claims (`VerifiedJwt::decode<T>()`)

```agni
import knot::JwtVerifier;
import knot::KnotError;
import std::json::typed as jtyped;
import std::string::String;
import std::string::StringView;

struct TenantClaims: jtyped::Decode {
    pub sub: String;
    pub tenant: String;
    pub exp: i64;
}

fn read_tenant(verifier: &JwtVerifier, token: StringView): TenantClaims fails KnotError {
    let verified = try verifier.verify(token);
    return verified.decode<TenantClaims>();
}
```

### Rotated Remote JWKS Cache (`JwksCache::remote`)

```agni
import knot::JwksCache;
import knot::JwtVerifier;
import knot::JwtVerifyOptions;
import knot::KnotError;
import std::string::String;
import std::time::duration::Duration;

fn build_jwks_verifier(): JwtVerifier fails KnotError {
    let cache = JwksCache::remote(
        Duration::from_secs(300), // TTL
        Duration::from_secs(30),  // refresh cooldown on unknown kid
        fn(): Result<String, KnotError> {
            // Fetch JWKS JSON from your IdP's jwks_uri over HTTPS
            return ok(String::from("{\"keys\":[...]}"));
        }
    ).with_max_stale(Duration::from_secs(600));

    return JwtVerifier::new(
        JwtVerifyOptions::new()
            .allow_alg(.eddsa)
            .allow_alg(.rs256)
            .with_jwks_cache(cache)
            .with_issuer("https://idp.example")
            .with_audience("my-api")
    );
}
```

### OAuth 2.0 + PKCE (S256) & OIDC

```agni
import knot::AuthorizationUrlRequest;
import knot::JwtVerifyOptions;
import knot::KnotError;
import knot::OidcDiscovery;
import knot::OidcIdTokenVerifier;
import knot::PkceChallenge;
import knot::TokenRequest;
import knot::TokenResponse;
import knot::build_authorization_url;
import knot::random_nonce;
import knot::random_state;
import knot::verify_state;
import std::string::StringView;

fn oauth2_oidc_flow(discovery_json: StringView) fails KnotError {
    let disc = try OidcDiscovery::from_json_for_issuer(discovery_json, "https://idp.example");
    let cfg = disc.to_oauth2_config("client-123", null, "https://app.example/callback");

    let pkce = try PkceChallenge::generate();
    let state = try random_state();
    let nonce = try random_nonce();

    let auth_req = AuthorizationUrlRequest::new(state.view())
        .with_nonce(nonce.view())
        .with_pkce(&pkce)
        .with_scope("openid")
        .with_scope("profile");
    let _authorize_url = try build_authorization_url(&cfg, &auth_req);

    // On callback: verify state in constant time, then build the token exchange form body
    assert(verify_state(state.view(), state.view()), "CSRF state matches");
    let token_req = TokenRequest::authorization_code(&cfg, "received-code", pkce.verifier.expose());
    let _form_body = try token_req.to_form_body();

    // Parse token endpoint JSON response
    let _resp = try TokenResponse::from_json(
        "{\"access_token\":\"at\",\"token_type\":\"Bearer\",\"expires_in\":3600,\"id_token\":\"...\"}"
    );

    // Verify the OIDC ID token (enforces iss, aud == client_id, exp, sub, iat, azp, nonce, at_hash)
    let _id_verifier = try OidcIdTokenVerifier::new(
        JwtVerifyOptions::new().allow_alg(.rs256), // attach keys or with_jwks_cache(...)
        "https://idp.example",
        "client-123"
    );
    return ok();
}
```

## OAuth token ownership

Knot uses `std::memory::secret::SecretString` for the PKCE verifier, OAuth client secret, authorization code, token request verifier and refresh token, and access, refresh and ID tokens in parsed responses. `TokenRequest::to_form_body()` also returns a `SecretString`. The public client ID, endpoint URLs, scope, token type and PKCE challenge remain ordinary strings.

When upgrading, replace `.view()` on those secret fields with a short-lived `.expose()` borrow. Use `.matches(expected)` for a comparison or `.expose_bytes()` when sending the encoded body. Keep the owner alive for the duration of the borrow. Existing constructors still accept borrowed text. A token request owns an independent copy of the client secret and can outlive its configuration.

Formatting a secret yields `SecretString(redacted)`. Dropping or explicitly wiping the owner clears its allocation. The form encoder reads borrowed fields, reserves the final encoded size and moves the result directly into the secret owner. The caller remains responsible for input text and for any copies made by its HTTP transport. JSON parsing can use temporary ordinary strings, and exposing a secret to logging or copying it into an ordinary string bypasses redaction.

## API Quick Reference

| Type / Function | Key Methods / Purpose |
| --- | --- |
| `JwtClaims` | `new(sub)`, `with_issuer`, `with_audience`, `with_token_id`, `with_nonce`, `with_at_hash`, `with_authorized_party`, `with_role`, `with_scope`, `with_claim`, `with_issued_at`, `with_not_before`, `with_expires_at`, `has_role`, `has_scope`, `has_audience`, `claim` |
| `JwtSigner` | `new(SigningKey)`, `hs256`/`hs384`/`hs512(kid, secret)`, `ed25519(kid, key)`, `ml_dsa(kid, key)`, `verify_key()`, `sign(&claims, ttl)`, `sign_at(&claims, iat, exp, nbf)` |
| `JwtVerifyOptions` / `JwtVerifier` | `JwtVerifyOptions::new()`, `with_key`, `allow_alg`, `with_issuer`, `with_audience`, `with_clock_skew`, `with_jwks_cache`, `with_key_resolver`, `with_require_exp`, `with_require_sub`; `JwtVerifier::new(opts)`, `verify(tok)`, `verify_at(tok, now)` |
| `VerifiedJwt` / `UnverifiedJwt` | `VerifiedJwt.claims`, `VerifiedJwt::decode<T>()`; `decode_unverified(tok)` (non-authoritative inspection only) |
| `SigningKey` / `VerifyKey` / `JwsAlg` | `SigningKey::hs256`/`hs384`/`hs512`/`ed25519`/`ml_dsa`; `VerifyKey::hs*`/`ed25519`/`p256`/`rsa`/`ml_dsa`; `JwsAlg` (`hs256`, `hs384`, `hs512`, `eddsa`, `es256`, `rs256`, `rs384`, `rs512`, `ml_dsa_44`, `ml_dsa_65`, `ml_dsa_87`) |
| `Jwks` / `JwksCache` | `Jwks::from_json(json)`, `find(kid, alg)`, `to_key_entries()`, `parse_jwk(json)` (incl. RFC 9964 `kty: "AKP"` ML-DSA public keys, rejecting `priv` and computing §6 canonical thumbprints); `JwksCache::new(ttl, cooldown)`, `JwksCache::remote(ttl, cooldown, fetcher)`, `with_max_stale(dur)`, `update`, `update_from_json`, `resolve`, `resolve_at`, `lookup_at`, `lookup_cached` |
| OAuth 2.0 + PKCE | `PkceChallenge::generate()`, `from_verifier(v)`, `verify_pkce_s256`, `random_state()`, `random_nonce()`, `verify_state`, `OAuth2Config`, `AuthorizationUrlRequest`, `build_authorization_url`, `TokenRequest` (`authorization_code`, `refresh`, `client_credentials`, `to_form_body`), `TokenResponse::from_json`, `OAuth2ErrorResponse` |
| OIDC | `OidcDiscovery::from_json`, `from_json_for_issuer`, `to_oauth2_config`, `supports_signing_alg`; `OidcIdTokenVerifier::new(opts, iss, client_id)`, `verify`, `verify_at`; `compute_at_hash`, `verify_at_hash` |
| Error type | `KnotError` (`kind: KnotErrorKind`, `detail: String`, `description()`, `is_token_rejection()`) |

### Post-Quantum JWS / JWT & RFC 9964 AKP JWKS

- Supports FIPS 204 ML-DSA JOSE algorithms `ML-DSA-44`, `ML-DSA-65`, and `ML-DSA-87` (`JwsAlg::{ml_dsa_44, ml_dsa_65, ml_dsa_87}`).
- `Jwks::from_json` and `parse_jwk` accept RFC 9964 Asymmetric Key Pair (`"kty": "AKP"`) public keys with explicit `"alg"` and base64url `"pub"`, reject any JWK carrying `"priv"`, enforce `MAX_JWKS_BYTES` / `MAX_JWKS_KEYS`, and compute canonical RFC 9964 §6 JWK thumbprints (`{"alg":...,"kty":"AKP","pub":...}`).
- `JwksCache` supports issuer/algorithm allow-lists (`with_allowed_algs`, `resolve_for_issuer_at`) that fail closed before remote fetches. `compute_at_hash` explicitly rejects ML-DSA (`unsupported`) because OIDC `at_hash` is not standardized for ML-DSA.

## License

MIT
