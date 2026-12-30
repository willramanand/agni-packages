# Weft Controller API Migration Guide (Pre-1.0 Breaking Change)

This guide covers migrating from the removed original (`Bindable` / `FromParam`) and explicit `_v2` controller APIs to the single canonical unversioned Weft controller surface. No compatibility switches, forwarding aliases, or unified auto-detection remain.

> Historical architecture notes under `docs/architecture/` (`weft.md`, `m1-app-model.md`, `m2-mvc-ergonomics.md`, `m3-platform.md`) describe earlier additive milestones and are **superseded** by this breaking cutover.

## 1. Old `Bindable` record -> `BindFromRequest`

**Before:**
```agni
struct GetItemIn: ctrl::Bindable {
    @ctrl::Path
    pub id: i64;
    @ctrl::Query
    pub tag: String;
    @ctrl::Header { name: "X-Trace" }
    pub trace: String?;
}
fn GetItemIn::default_input(): Self {
    return GetItemIn { id: 0, tag: String::from("none"), trace: null };
}
```

**After:**
```agni
struct GetItemIn: binding::BindFromRequest {
    @binding::FromRoute
    pub id: i64;
    @binding::FromQuery
    @wcfg::DefaultStr { value: "none" }
    pub tag: String;
    @binding::FromHeaderAs { name: "X-Trace" }
    pub trace: String?;
}
```

## 2. Explicit `v2` host/free registration -> unversioned names

**Before:**
```agni
hb.add_controller_v2<ItemsController>();
hb.add_scoped_controller_v2<OrdersController>();
hb.add_controller_v2_in<ItemsController>(&api_v1);
hb.add_scoped_controller_v2_in<OrdersController>(&api_v1);
ctrl::register_v2(&mut app, &items)?;
ctrl::register_v2_with(&mut app, &items, enrich)?;
ctrl::register_v2_scoped<OrdersController>(&mut app)?;
ctrl::register_v2_scoped_with<OrdersController>(&mut app, enrich)?;
```

**After:**
```agni
hb.add_controller<ItemsController>();
hb.add_scoped_controller<OrdersController>();
hb.add_controller_in<ItemsController>(&api_v1);
hb.add_scoped_controller_in<OrdersController>(&api_v1);
try ctrl::register(&mut app, &items);
try ctrl::register_with(&mut app, &items, enrich);
try ctrl::register_scoped<OrdersController>(&mut app);
try ctrl::register_scoped_with<OrdersController>(&mut app, enrich);
```

## 3. Unmarked input / `EmptyInput` -> omit argument or wrap in `JsonBody<T>`

**Before:**
```agni
@ctrl::Post { path: "/" }
pub fn TodoController.create(
    _ctx: &mut RequestContext,
    _q: ctrl::EmptyInput,
    body: CreateTodoDto
): ctrl::Created<Todo> fails TodoError {
    let todo = try self.svc.get().create(move body);
    return ok(ctrl::Created::new(todo.location.view(), move todo));
}
```

**After:**
```agni
@ctrl::Post { path: "/" }
pub fn TodoController.create(
    _ctx: &mut RequestContext,
    body: binding::JsonBody<CreateTodoDto>
): ctrl::Created<Todo> fails TodoError {
    let todo = try self.svc.get().create((move body).into_inner());
    return ok(ctrl::Created::new(todo.location.view(), move todo));
}
```

For no-input endpoints, omit the input parameter completely (`fn Ctrl.health(_ctx: &mut RequestContext): Response` or `@ctrl::NoCtx fn Ctrl.ping(): Response`).

## 4. Custom scalar field (`FromParam` 422) -> `BindField::parse_field`

**Before:**
```agni
impl ctrl::FromParam for CustomId {
    fn Self::from_param(raw: StringView): Self fails ctrl::HttpProblem {
        if (!raw.starts_with("usr_")) {
            return err(ctrl::HttpProblem::with_detail(422, "Invalid ID", "expected usr_ prefix"));
        }
        return ok(CustomId { raw: String::from(raw) });
    }
}
```

**After:**
```agni
CustomId impl binding::BindField;

pub fn CustomId::parse_single(raw: StringView): Self fails String {
    if (!raw.starts_with("usr_")) { return err(String::from("expected usr_ prefix")); }
    return ok(CustomId { raw: String::from(raw) });
}

pub fn CustomId::parse_field(_field: StringView, raw: StringView): Self fails binding::FieldParseError {
    if (!raw.starts_with("usr_")) {
        return err(binding::FieldParseError::validation {
            code: String::from("custom_id_prefix"),
            message: String::from("expected usr_ prefix"),
        });
    }
    return ok(CustomId { raw: String::from(raw) });
}
```

Malformed primitive scalars (e.g. `limit=abc`) still return HTTP `400`; `FieldParseError::validation` preserves deliberate HTTP `422`.

## 5. Manual `mount` / `mount_json` / `mount_ctx`

**Before:**
```agni
ctrl::mount(&mut app, &c, EndpointSpec::from_method(.get, "/{id}"), handler)?;
```

**After:**
Manual `mount`, `mount_json`, `mount_json_body`, and `mount_ctx` route through the same canonical endpoint plan, inheriting controller `@auth::*` when `spec.meta` does not override auth, precompiling `@Pattern` rules on `mount_json`, and enforcing bidirectional route-capture coverage:
```agni
try ctrl::mount(&mut app, &c, EndpointSpec::from_method(.get, "/{id}"), handler);
try ctrl::mount_json(&mut app, &c, EndpointSpec::from_method(.post, "/{id}"), json_handler);
try ctrl::mount_ctx(&mut app, &c, EndpointSpec::from_method(.get, "/raw"), raw_handler);
```

## 6. Controller groups & reverse links (`Created::at`)

**Before:**
```agni
var v1 = ctrl::ControllerGroup::new("/api/v1");
v1.register_v2(&mut app, &items)?;
```

**After:**
```agni
var v1 = ctrl::ControllerGroup::new("/api/v1");
v1.with_instance_key("v1");
try v1.register(&mut app, &items);
// FnMut enrichment callback (mutable state allowed):
var count: usize = 0;
try v1.register_with(
    &mut app,
    &items,
    fn [&mut count](_name: StringView, spec: ctrl::EndpointSpec): ctrl::EndpointSpec fails ConfigError {
        count += 1;
        return ok(spec);
    }
);
// Inside action:
return ok(ctrl::Created::at(
    links::LinkTarget::new(links::RouteHandle::of<ItemsController>("get")).path("id", &item.id),
    move item
));
```

Double-mounted controllers resolve relative `Location` headers automatically using the active request's `link.instance_key` tag.

## 7. Typed domain errors (`IntoHttpError` -> `ErrorAdviceRegistry`)

**Before:**
```agni
// Relied on implicit IntoHttpError auto-conversion inside legacy controller dispatch.
```

**After:**
Register typed advice explicitly on `HostBuilder` (or `App`), with explicit `OutcomeDesc` metadata for OpenAPI strict export, while keeping unexpected `5xx` errors redacted in production. Duplicate `on_error<E>` registrations fail closed unless explicitly replaced via `replace<E>`:
```agni
// 1. Explicit 418 mapping + static OutcomeDesc for OpenAPI parity:
hb.on_error<LegacyErr>(fn(_err: &LegacyErr, _ctx: &RequestContext): ProblemDetails {
    return ProblemDetails::new(418, "I'm a teapot")
        .with_code("legacy.teapot")
        .with_detail("explicitly mapped via typed advice");
})
.advice().describe_error<LegacyErr>(
    advice::OutcomeDesc::problem(418, "legacy.teapot", "I'm a teapot")
);

// 2. Explicit 409 override (e.g. conflict policy host):
hb.advice().replace<LegacyErr>(fn(_err: &LegacyErr, _ctx: &RequestContext): ProblemDetails {
    return ProblemDetails::new(409, "Conflict")
        .with_code("legacy.conflict")
        .with_detail("overridden mapping");
});
```

`advice::IntoHttpError` and `HttpProblem` remain supported for standalone response construction.

## 8. Async service & endpoint execution

**Before:**
Sync-only `hb.get` or blocking inside a request handler.

**After:**
Use native async registration (`app.get_async`, `app.post_async`, `AsyncFilter`, `AsyncMiddleware`) with `RequestBudget` deadlines and `acquire_cancellable`. Test native async routes via `TestRequestBuilder.send_async()` / `send_async_with_context(&ctx)` (calling `App.dispatch_async*` directly). Sync-only `App.dispatch` on an async route fails explicitly with a diagnostic directing callers to `dispatch_async` / `handle_async` (no hidden `block_on`):
```agni
struct SlowAction: async_frame::AsyncAction {}

async fn SlowAction.handle(
    ex: &mut std::http::server::Exchange,
    _frame: &mut async_frame::AsyncRequestFrame
): Response {
    let budget = budget::RequestBudget::new(
        (*ex).context(),
        Duration::from_millis(500),
        Duration::from_millis(50),
        budget::BudgetClock::system()
    );
    discard budget;
    await std::task::yield_now();
    return Response::text(200, "ok");
}

app.get_async("/slow", SlowAction {});
// In async test:
let resp = await cli.get("/slow").send_async();
```

Note: `agni 0.19.0` does not yet support function-pointer reflection of `async fn` methods (`E0901`), and `http3::serve*` rejects async routes explicitly until per-request async H3 context lands.

## 9. Host configuring credentials without `early_settings`

**Before:**
```agni
let snap = hb.config().build()?; // preliminary snapshot hack
let key = snap.bind_validated<AuthSettings>()?.api_key;
hb.add_api_key_auth(ApiKeyAuth::new().add_key(key.expose(), ...));
```

**After:**
```agni
hb.configure_validated<AuthSettings>();
hb.declare_api_key_auth("ApiKey", "X-API-Key"); // offline inspect metadata
hb.after_config<AuthSettings>(
    fn(cfg: &AuthSettings, reg: &mut ConfigRegistrar): void fails ConfigError {
        let keys = ApiKeyAuth::new().add_key(
            cfg.api_key.expose(),
            Principal::new("client", "ApiKey").with_role("writer")
        );
        reg.add_api_key_auth(move keys);
        return ok();
    }
);
```

Each `@Section` binds and validates **once**, callbacks run in registration order after **all** sections validate, `SecretString` is borrowed without cloning, and `hb.inspect_plan()` skips secrets, `after_config`, DB pools, and sockets.

## Observable Behavioral Changes

- Invalid request payloads now return HTTP `422` RFC 9457 `ProblemDetails` across direct, grouped, and host registrations (legacy `register` previously returned `400`).
- Validation diagnostics emit declared wire aliases (e.g. `item_id`, `X-N`, `addresses[2].postalCode`) rather than internal struct field names.
- Query-only validation rules (e.g. `GET /api/v1/todos/?page=0`) now emit `422` in generated OpenAPI 3.1 contracts alongside runtime behavior.
- `ErrorAdviceRegistry.dispatch_raw` redacts `5xx` responses in production by default unless explicitly opted out (intentional public `503` overload responses from `admission.agni` preserve `admission.overloaded`).
- `HostBuilder.allow_hosts` / `AllowedHostsConfig` enforces strict DNS-rebinding protection (rejects raw control/CR/LF bytes, non-IPv6 `:port` patterns, invalid RFC labels, and spoofed suffixes before global rate limit/auth/DI).
- `ValidatorRegistry` installs onto `App` via `HostBuilder.add_validator<T>` with exact-once single-dispatch (`explicit > InstalledValidators > reflected`).
- Controller `@UseRateLimit`, `@ReplaceRateLimit`, `@UseAdmission`, and `@AdmissionClassAttr` stamp `limit.*` tags directly in `controller_plan.agni` (and fail closed with `.policy_violation` on bare `App` lacking the corresponding filter).
- Built-in middleware (`trusted_proxies`, `ops`, `allowed_hosts`, `global_rl`, `async_auth`, `cookie_session_refresh`) are all async-route compatible (`prepend_dual_middleware` / `prepend_split_middleware`).
- `PatchBody<P>` enforces bounded JSON nesting depth unconditionally (even when `reject_duplicates == false`), and `.json_partial` rejects `application/merge-patch+json` with HTTP `415`.
- `tests/fixtures/openapi_golden.json` locks canonical pretty OpenAPI 3.1 output with byte-identical and `openapi_diff` regression checks (`tests/w06_golden_and_async_testkit.agni`).
