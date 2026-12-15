# ProjectThoth requirements: fit review (2026-12-09)

Input: `projectthoth-requirements.md`. Read-only review vs std + package designs; lead re-checked the RESETCONNECTION
and SQL error-mapping claims in code. Rule: library / std / compiler change only for general gaps users expect; the
rest = app pattern. Nothing here is scheduled (user: no reorder).
Owner remap: SQL core (tx, pool, errors, streaming) = std::sql → `mssql` driver package at the split; warp = query
builder only.

## Gaps that affect every user (report upstream)
- **mssql / std tds: session state leaks between pool borrowers.** TDS RESETCONNECTION bit never set
  (`std/sql/tds/packet.agni:155` `write_message` takes `reset_conn`, no caller; all callers use `write_message_bytes`);
  `reset_for_reuse` only rolls back. `SET LOCK_TIMEOUT`, `#temp`, `CONTEXT_INFO` carry to the next borrower. Fix:
  RESETCONNECTION on first request after checkout (SqlClient), `TdsConfig.session_init` re-run after connect + reset
  (HikariCP `connectionInitSql`, sqlx `after_connect`), `TxOptions.lock_timeout`, test asserts `@@OPTIONS`.
- std::sql errors: `diag_to_sql` (`tds/conn.agni:249`) keeps number only, drops state / class / proc / line; 1222 lock
  timeout maps to `.timeout` = client query timeout, and `is_retryable` counts it → `SqlError.native` + `lock_timeout`
  cause + `sql::retry(policy, f)`.
- std::sql: no `Rows.next_result_set`; no `PoolConfig.default_query_timeout`; `Rows` is a `ref struct` → can't feed a
  streamed HTTP response (needs owned cursor or handler-writes-body); password is static → `password_provider`.
- mssql: Windows integrated auth (SSPI Negotiate / Kerberos; GSSAPI via dylib on Linux), ~600-1000 lines, needs a DC
  VM for live tests (tiberius `winauth` precedent). TVP param type later (OPENJSON covers id lists now).
- std::http: no SSE and no push streaming (h1 sleep-polls one thread per stream, h2 re-polls on read timeout) → `sse`
  module on G1.1 wake hooks with bounded queue; client disconnect should cancel the request ctx (revisit C14); h2
  buffers full request bodies; conditional write side (If-Match / 412 / 428 / `etag_from_version`); `__Host-` cookie
  helper; Fetch-Metadata CSRF primitive (Go 1.25 `CrossOriginProtection`).
- TLS: PKCS#12 identity (G3.1); Windows cert store + non-exportable CNG key callback.
- std::crypto: RSA-PSS verify, RSA + P-256 signing (knot, fake IdP, private_key_jwt).
- weft: precompressed static sidecars + `Vary`; D10 OpenAPI carries capability tags; D11 `SessionStore` iface; D12
  no-PII access log.
- knot: no design yet (order step 6). OIDC client (discover / begin / complete), validator (iss, aud, skew, nonce,
  tenant), JWKS cache (kid, rate-limited refresh, last-known-good), alg pinned per key, `jose::Validator` standalone,
  typed errors, `FakeIssuer` for tests.
- syn: provisioning CLI `syn put` (no-echo, needs G4.1 term), Windows rebuild doc.
- Language: panics abort (spec :574), no per-request isolation → document supervisor / restart pattern.

## Already there (Thoth can rely on)
Typed binds incl. decimal(38,s) as text `Decimal` (arithmetic = G1.3; interim scaled i128), decode by name + position,
`Tx` rollback on drop + snapshot isolation, streaming cursors, error numbers 1205 / 1222 / 2601 / 2627 / 547 / 3960, TLS
to SQL (strict, pin, CA), SQL login, `ServerLimits` bounds, JSON depth limits, ALPN h2 + h1, `ReloadableTls`, SPA
fallback + immutable static, security-header middleware, problem+json, `run_service(&Context)` + event log + drain,
SQL `FakeServer` + SQL Server 2022 compose (`MSSQL_PID=Standard`), `SecretBytes`, syn directory source with service ACL.

## App's job / better route (proposals to Thoth)
- Id lists: `IN (SELECT value FROM OPENJSON(@ids) WITH (value bigint '$'))`, one nvarchar(max) param.
- Two pools = right (bulkhead); distinct `application_name` each; sizes / timeouts = app config.
- Session SETs: don't issue per request; driver `session_init` (once fixed) with ARITHABORT ON,
  CONCAT_NULL_YIELDS_NULL ON, NUMERIC_ROUNDABORT OFF (fODBC login already sets ANSI_DEFAULTS).
- Contract: weft OpenAPI 3.1 = single source; TS + Zod via an existing generator (orval / hey-api zod); drift gate =
  diff committed spec. Capability → `x-required-capability`.
- CSRF: Fetch Metadata (`Sec-Fetch-Site`, `Origin` fallback) + required custom header on `/api` + `SameSite=Lax`
  `__Host-` cookie; no tokens, no double-submit.
- Sessions: opaque 256-bit random id, server-side; weft `SessionStore` iface, SQL store in the app; no signed /
  encrypted cookies.
- Secrets: syn ACL'd directory (not DPAPI / Credential Manager: Cred Man fails for service accounts); certs → cert
  store later; overlap = `<name>.current` + `.previous`; rebuild = reprovision from an offline vault (DPAPI-NG `SID=`
  if at-rest encryption wanted).
- Exports: handler writes to the body writer (or owned cursor), not a producer closure over `Rows`.
- Per-user SSE caps: app counter keyed by `oid` (or a weft partitioned limiter).
- Panic: libraries never panic on untrusted input; `std::crash::install` minidumps; SCM recovery restarts; keep state
  in SQL + SSE `Last-Event-ID` so a restart costs only in-flight requests.
- No runtime DDL; keyset paging in plain SQL; 409 semantics; SCM recovery config (`sc failure`).
