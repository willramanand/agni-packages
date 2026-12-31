# weft

HTTP/1.1, HTTP/2, HTTP/3, WebSocket, and SSE web framework for Agni, built on `knot`, `loom`, `validate`, `http3`, `quic`, and `http-conditional`.

## Install

```sh
agni add weft
```

Or pin in `agni.toml`:

```toml
[dependencies]
weft = "0.12.1"
```

## Quickstart

From [examples/hello_server.agni](examples/hello_server.agni) (listens on `127.0.0.1:8080`, override with `WEFT_ADDR`):

```agni
module main;

import std::env;
import std::http::message::Response;
import std::io;
import std::string::String;
import weft;

fn build_host(): weft::HostBuilder {
    var hb = weft::Host::builder();
    hb.get(
        "/",
        fn(_ctx: &mut weft::RequestContext): Response {
            return Response::text(200, "hello, weft");
        }
    );
    return hb;
}

fn main(): i32 {
    var hb = build_host();
    hb.bind_http("127.0.0.1:8080");
    var host = match hb.build() {
        ok(h) => move h,
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    };
    match host.run_until_signal() {
        ok() => { return 0; },
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    }
}
```

## Developer CLI (`weft_cli`)

Because `agni 0.19.0` does not provide `agni new --template`, `agni run --watch`, or `agni <plugin>` delegation, Weft ships a standalone package-owned CLI under [tools/weft_cli](tools/weft_cli/README.md):

- `weft_cli new <dir> [--name <pkg>] [--weft-path <path>]` — runnable, tested, offline-inspectable starter (`--inspect` skips secrets/sockets/DB).
- `weft_cli routes [--json] --input <routes.json>` — Alloy/tooling route & policy inspection (`schema_version: 1`).
- `weft_cli openapi --output <out> --input <in>` / `--check` / `--diff <prev>` — canonical check & compatibility classifier (exit codes `0` compatible, `1` breaking/drift, `2` usage/error, `3` indeterminate).
- `weft_cli client --input <api.json> --output-dir <dir>` — deterministic zero-Weft-dependency Agni client codegen.
- `weft_cli watch [--dir <dir>] [--agni <path>] [--run-exe <path>]` — content-hashed debounce rebuild loop preserving last-good child process on compile errors.

## Features

- **Single canonical controller & binding API** (no legacy `Bindable`/`FromParam`/`EmptyInput`/`_v2` aliases; see [docs/migration-guide.md](docs/migration-guide.md)): modular endpoint plans (`EndpointExportRegistry.to_json()`), typed extractor graph (`AppExtractor`, `ExtractorRegistry`), bidirectional route capture validation, wire-aliased nested validation (`addresses[2].postalCode`), `ValidatorRegistry` cross-module hooks, and `DuplicatePolicy`.
- **Safe PATCH, preconditions & reverse links:** 3-state `PatchField<T>` (`missing`/`null_val`/`value`), `@NonClearable`, RFC 7396 merge patch, strict RFC 9110 `EntityTag` + `IfMatch` (`428`/`412`/`409`), `RouteHandle` / `LinkRegistry` / `Created::at` (double-mount safe, RFC 3986 per-segment encoding, traversal rejection).
- **Host lifecycle & security:** single-bind `after_config<T>` with restricted `ConfigRegistrar` (zero `SecretString` cloning), offline `inspect_plan()`, root-only captive-dependency DI checks, fail-closed auth (`knot` JWT/JWKS, API key, Basic, AEAD cookie + CSRF), DNS-rebinding `Host` allowlist (`allow_hosts`), named opt-in token-bucket rate limiting (`429`) & bounded FIFO concurrency admission (`503` + `Retry-After`).
- **Native async, budgets, SSE & bounded uploads:** `AsyncRequestFrame`, `AsyncFilter` / `AsyncMiddleware`, zero-preread H2 async routes (explicit H3+async build guard), `RequestBudget` monotonic deadlines with `ManualClock` & `acquire_cancellable`, `OpsFrameState` bounded-label stage timings, UTF-8 `text/event-stream` (`sse.agni`), and streaming `StagedUploadFile` sinks.
- **OpenAPI 3.1 contract & TestKit:** single-source canonical byte-identical JSON export (query-only `422`, advice descriptor join, `limit.*` `429`/`503`, `free_form` vs `unresolved`, strict mode, per-group export, golden fixture `tests/fixtures/openapi_golden.json`), `openapi_diff`, and dual-mode (`in_memory` + `live_http`) `TestServer` with native async `send_async` / `send_async_with_context`, nested path, absence, problem code, op-ID, documented-response, `Location` follow-up, `ManualClock`, and header-redacting assertions.

## Reference Samples

- [samples/contacts_api](samples/contacts_api/README.md) — Target reference app (`GET/POST/GET-id/PATCH-id/DELETE-id`, `PatchField<T>` + `If-Match`, `Created::at`, SSE events, bounded avatar upload, opt-in rate limiting, in-memory + migrated SQLite 3.54.1 contract parity).
- [samples/todo_api](samples/todo_api/README.md) — Multi-file showcase (config via `after_config<T>`, DI, filters, advice, API-key auth, OpenAPI + `/docs`, ops, WebSocket change feed).

## API Summary

| Area | Key Symbols |
| --- | --- |
| Host & Lifecycle | `Host::builder()`, `configure`, `configure_validated`, `after_config<T>`, `ConfigRegistrar`, `declare_*_auth`, `inspect_plan()`, `allow_hosts`, `add_validator<T>`, `add_controller<C>()`, `add_scoped_controller<C>()`, `add_controller_in<C>(&group)`, `add_scoped_controller_in<C>(&group)`, `bind_http`, `bind_https`, `bind_h3`, `build()`, `run_until_signal()` |
| Controllers, Binding & Extractors | `@Controller`, `@Get`/`@Post`/`@Put`/`@Patch`/`@Delete`, `@NoCtx`, `binding::BindFromRequest`, `binding::BindField`, `binding::Route<T>`, `binding::JsonBody<T>`, `FieldParseError`, `DuplicatePolicy`, `ValidatorRegistry`, `AppExtractor`, `ExtractorRegistry`, `EndpointExportRegistry`, `endpoint_export_json`, `record_route_export_view`, `ctrl::Json<T>`, `ctrl::Created<T>` (`Created::at`), `ctrl::NoContent` |
| PATCH, Preconditions & Links | `PatchField<T>`, `PatchBody<P>`, `@NonClearable`, `EntityTag`, `IfMatch`, `parse_if_match`, `evaluate_if_match`, `business_conflict`, `RouteHandle`, `LinkTarget`, `LinkRegistry`, `LocationPolicy` |
| Auth, Rate Limits & Admission | `JwtVerifyConfig`, `ApiKeyAuth`, `BasicAuth`, `CookieSessionManager`, `AuthRegistry`, `@AllowAnonymous`, `@RequirePolicy`, `@RequireRole`, `RateLimitPolicy`, `@UseRateLimit`, `@ReplaceRateLimit`, `AdmissionPolicy`, `@UseAdmission`, `@AdmissionClassAttr` |
| Async, Budgets, SSE & Uploads | `AsyncRequestFrame`, `AsyncFilter`, `AsyncMiddlewareFn`, `get_async`/`post_async`, `RequestBudget`, `BudgetClock`, `acquire_cancellable`, `SseEvent`, `sse_channel`, `sse_response`, `StagedUploadFile`, `copy_part_to_sink`, `upload_capabilities` |
| Outcomes, OpenAPI & TestKit | `ErrorAdviceRegistry`, `OutcomeDesc`, `Diagnostic`, `ProblemDetails`, `OpenApiConfig`, `openapi_document_for_prefix`, `openapi_diff::diff_openapi_json`, `TestServer`, `TestClient`, `TestResponse` |

## Migration & Security Notes

- **Breaking controller migration:** See [docs/migration-guide.md](docs/migration-guide.md) and [docs/first-party-migrations.md](https://github.com/willramanand/agni-packages/blob/master/docs/first-party-migrations.md) for all 9 before/after examples and the full replacement table.
- **Security responsibilities:** Applications must configure and verify auth requirements on sensitive routes (e.g. `/metrics`, admin APIs), `allow_hosts`, trusted proxy CIDRs, CORS origins, secret custody/rotation, upload/body limits, TLS policies, and production error redaction.

## License

MIT — see [LICENSE](LICENSE).
