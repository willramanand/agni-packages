# knot

JOSE / JWS / JWT signing and verification, JWK / JWKS caching, OAuth 2.0 + PKCE (`S256`), and OpenID Connect client helpers for Agni.

## Install

```sh
agni add knot
```

Or pin in `agni.toml`:

```toml
[dependencies]
knot = "0.10.2"
```

## Quickstart

From [examples/jwt_roundtrip.agni](examples/jwt_roundtrip.agni):

```agni
module main;

import knot::JwtClaims;
import knot::JwtSigner;
import knot::JwtVerifier;
import knot::JwtVerifyOptions;
import knot::KnotError;
import std::io;
import std::json::typed as jtyped;
import std::string::String;
import std::time::duration::Duration;

struct TenantClaims: jtyped::Decode {
    pub sub: String;
    pub tenant: String;
    pub exp: i64;
}

fn roundtrip() fails KnotError {
    let secret = "0123456789abcdef0123456789abcdef".bytes();
    let signer = try JwtSigner::hs256("k1", secret);

    let claims = JwtClaims::new("user-42")
        .with_issuer("https://auth.example")
        .with_audience("api")
        .with_role("admin")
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
    let custom = try verified.decode<TenantClaims>();
    assert(custom.sub == "user-42" && custom.tenant == "acme", "claims");
    return ok();
}

fn main(): i32 {
    return match roundtrip() {
        ok() => 0,
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    };
}
```

## Features

- JWT / JWS signing (`HS256`, `HS384`, `HS512`, `EdDSA`, `ML-DSA-44/65/87`) and verification (also `ES256`, `RS256/384/512`) with explicit algorithm allowlists and claim checks (`exp`, `nbf`, `iss`, `aud`, `sub`, clock skew).
- Distinct `VerifiedJwt` (with typed `decode<T>()`) and `UnverifiedJwt` (`decode_unverified`) types.
- `Jwks` / `JwksCache` with `RwLock` lookups, cooldown-limited remote refresh (`JwksCache::remote`), `with_max_stale` fallback, issuer/algorithm allowlists, and parsing of public JWKs including RFC 9964 `kty: "AKP"` ML-DSA keys (rejects `oct`, `use: "enc"`, `alg: "none"`, and `priv`).
- OAuth 2.0 + PKCE (`S256`) helpers (`PkceChallenge`, `random_state`, `random_nonce`, `verify_state`, `build_authorization_url`, `TokenRequest`, `TokenResponse`).
- OpenID Connect discovery parsing (`OidcDiscovery`) and `OidcIdTokenVerifier` (`nonce`, `azp`, `at_hash`; `compute_at_hash` returns `unsupported` for ML-DSA).
- `std::memory::secret::SecretString` ownership on PKCE verifiers, OAuth client secrets, authorization codes, refresh tokens, parsed token fields, and `TokenRequest::to_form_body()`.

## Common Patterns

### OAuth 2.0 authorization URL and token request

From [examples/oauth2_pkce.agni](examples/oauth2_pkce.agni):

```agni
let cfg = OAuth2Config::new(
    "client-123",
    "https://idp.example/authorize",
    "https://idp.example/token"
).with_redirect_uri("https://app.example/callback");

let pkce = try PkceChallenge::generate();
let state = try random_state();
let nonce = try random_nonce();

let auth_req = AuthorizationUrlRequest::new(state.view())
    .with_nonce(nonce.view())
    .with_pkce(&pkce)
    .with_scope("openid");
let auth_url = try build_authorization_url(&cfg, &auth_req);

assert(verify_state(state.view(), state.view()), "state");
let token_req = TokenRequest::authorization_code(
    &cfg,
    "received-code",
    pkce.verifier.expose()
);
let form_body = try token_req.to_form_body();
```

## API Summary

| Area | Key Symbols |
| --- | --- |
| JWT / JWS | `JwtClaims`, `JwtSigner`, `JwtVerifier`, `JwtVerifyOptions`, `VerifiedJwt`, `UnverifiedJwt`, `decode_unverified`, `SigningKey`, `VerifyKey`, `JwsAlg` |
| JWKS | `Jwks`, `JwksCache`, `JwkEntry`, `parse_jwk`, `MAX_JWKS_BYTES`, `MAX_JWKS_KEYS` |
| OAuth 2.0 / PKCE | `PkceChallenge`, `random_state`, `random_nonce`, `verify_state`, `verify_pkce_s256`, `OAuth2Config`, `AuthorizationUrlRequest`, `build_authorization_url`, `TokenRequest`, `TokenResponse`, `OAuth2ErrorResponse` |
| OIDC | `OidcDiscovery`, `OidcIdTokenVerifier`, `compute_at_hash`, `verify_at_hash` |
| Errors | `KnotError`, `KnotErrorKind` |

## Notes for Consumers

- `SecretString` redacts formatting as `SecretString(redacted)` and wipes its own buffer on drop, but calling `.expose()` / `.expose_bytes()` or copying into ordinary strings bypasses redaction. JSON parsing and HTTP transports may retain temporary copies.
- You are responsible for TLS verification when fetching JWKS or calling token endpoints, configuring explicit algorithm/issuer/audience allowlists, storing/rotating keys, verifying `state` and `nonce` per session, and validating application authorization rules on decoded claims.
- Never use `decode_unverified` to make trust or authorization decisions.

## License

MIT — see [LICENSE](LICENSE).
