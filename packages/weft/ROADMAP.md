# Weft roadmap

Historical milestone notes (M0–M3) superseded by the W00–W15 architecture overhaul (`docs/migration-guide.md`).

## Completed (M0–M3 & W00–W13)
- [x] M0–M3: extraction from `std::http`, host/DI/config, filters/advice/binding/negotiate/testkit, auth (`knot`), ops, WS, OpenAPI 3.1 + `/docs`
- [x] W00: reproducible baseline gate, behavioral replay capture, build/startup/dispatch/memory baseline, async feasibility probes (`agni 0.19.0`)
- [x] W01: removed legacy `Bindable`/`FromParam`/`EmptyInput`/unified/`_v2` APIs; promoted canonical unversioned names; 28 reject fixtures + 6 compiling twins
- [x] W02: modular `controller_{plan,invoke,discover,export}.agni`, all action shapes, atomic batch commit, `EndpointExportView`, zero stack-slot captures
- [x] W03: single-source `FieldWireSpec`, wire-aliased nested validation, `DuplicatePolicy`, `ValidatorRegistry`, typed `AppExtractor`/`ExtractorRegistry`/`ExtractorCache`
- [x] W04: `after_config<T>`, restricted `ConfigRegistrar`, single bind/section, `todo_api` `early_settings` removed, root-only DI captive check, offline `inspect_plan()`
- [x] W05: `OutcomeDesc`, `WEFT_*` `Diagnostic`, duplicate-advice rejection + `replace*`, success/error trace propagation, TestKit path/absence/op-ID/Location/`ManualClock`/redaction
- [x] W06: single-source OpenAPI 3.1 (query-only `422`, advice join, `limit.*` `429`/`503`, `free_form` vs `unresolved`, canonical sorting, strict mode), `openapi_diff` (`0`/`1`/`3`)
- [x] W07: `RouteHandle`/`LinkRegistry`/`Created::at` (double-mount safe, RFC 3986, traversal reject), per-group OpenAPI export, 3-state `PatchField<T>` + RFC 7396, strict RFC 9110 `EntityTag`/`IfMatch` (`428`/`412`/`409`)
- [x] W08: `AsyncRequestFrame`, `AsyncFilter`/`AsyncMiddleware`, zero-preread H2 async routes, explicit H3+async rejection, live H1/H2 tests
- [x] W09: `RequestBudget` monotonic deadlines (`ManualClock`), `acquire_cancellable`, bounded abandoned-worker gate, `OpsFrameState` unwind, bounded-label stage timings
- [x] W10: opt-in token-bucket `rate_limit.agni` (`429`) + bounded FIFO `admission.agni` (`503` + `Retry-After`), anti-spoof principal/trusted-proxy partitioning, `.stream` permits
- [x] W11: UTF-8 `sse.agni` (`Last-Event-ID`, bounded queue, heartbeat, drop cancel) + streaming `StagedUploadFile` / `copy_part_to_sink`
- [x] W12: standalone `tools/weft_cli` (`new`, `routes`, `openapi`, `watch`), real listening `examples/hello_server.agni`
- [x] W13: deterministic OpenAPI 3.1 Agni client generator (zero Weft dep, keyword/doc escaping, manifest guard) + `EndpointExportRegistry.to_json()` Alloy contract

## Wave 4 (Wave 4A complete; Wave 4B finishing)
- [x] Enterprise gap closure: `HostBuilder.allow_hosts` / `AllowedHostsConfig`, `ValidatorRegistry` / `HostBuilder.add_validator<T>`, controller `@UseRateLimit`/`@ReplaceRateLimit`/`@UseAdmission`/`@AdmissionClassAttr`, `record_route_export_view`, async-compatible `trusted_proxies` / `cookie_session_refresh` / `install_async_auth_middleware`, bounded JSON nesting + strict `.json_partial` 415 separation
- [x] Async TestKit (`TestRequestBuilder.send_async` / `send_async_with_context` + `TestClient.app()`) & machine-generated OpenAPI 3.1 golden fixture (`tests/fixtures/openapi_golden.json`)
- [x] Standalone external consumer (`w15_consumer`) + change exercise & migration guide (`docs/migration-guide.md`)
- [x] Release benchmarks P04–P09 (async isolation, 1,000 cancellations, 50/500 MiB uploads, 1,000 SSE subs, offline 100/500 export/diff/codegen, observability off/on)
- [ ] W14.1: integrated `contacts_api` avatar upload + `If-Match` 412, W13.1 live generated-client run, W12.3 watch stress sign-off, P01–P03 vs W00 baseline

## Open Upstream / Follow-Up Gaps
- [ ] `agni 0.19.0`: `async fn` method reflection (`E0901`) — blocks annotation-based async controller discovery
- [ ] `agni 0.19.0`: async `ResponseBody` wake mechanism (`ChunkPoll::pending` uses 1 ms poll) + H2 write backpressure (`h2_conn_write_data`)
- [ ] `agni 0.19.0`: async HTTP/3 handler API with per-request `Context` (H3 currently sync-only & buffered)
- [ ] `agni 0.19.0`: async streaming `MultipartReader` (stdlib reader is sync `io::Read`)
- [ ] `agni 0.19.0`: `agni new --template`, `agni run --watch`, `agni <subcommand>` delegation, `--build-dir` CLI flag (`E0005`)
- [ ] Static files over `MAX_PATH` (260 chars) on Windows (`\\?\` prefix containment mismatch)
- [ ] Range planner -> `std::http::conditional` multi-range planner
- [ ] Optional remote async SQL driver integration test (e.g. Postgres via `sql-wire`)
- [ ] D13 Views & D15 TypeScript/Zod client codegen backend
