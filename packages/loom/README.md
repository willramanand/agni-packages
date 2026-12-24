# loom

Dependency Injection, layered typed configuration, and graceful application host lifecycle for Agni.

## Capabilities

- **Validated DI container** — `ServiceCollection` / `ServiceProvider` / `ServiceScope` with singleton, scoped (LIFO drop order), and transient lifetimes, `@Inject` / `@InjectOptional` autowiring, `Options<T>`, and build-time detection of missing, duplicate, circular, and captive dependencies.
- **Layered typed configuration** — `ConfigBuilder` merges TOML/JSON files & strings, environment variables (`add_env`), CLI flags (`add_cli_args` / `add_process_args`), and programmatic overrides into a `ConfigSnapshot` bound via `@Section`, `@Key`, `@DenyUnknown`, `@Required`, native struct defaults, and `Duration` parsing.
- **First-class secret hygiene** — `SecretString` and `SecretBytes` bind directly (and `@Secret` marks raw strings) with automatic redaction (`***`) in `dump_redacted()` and error diagnostics.
- **Graceful `HostBuilder` / `Host`** — Coordinates `HostedService` startup (with automatic rollback on partial failure), signal handling (`Host.run`), bounded shutdown (`set_shutdown_timeout`), `std::diag` lifecycle telemetry, and thread-safe `HealthRegistry` liveness/readiness probes.

## Quickstart

From your project directory, install from the Agni registry.

```sh
agni add loom
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
loom = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
loom = { path = "../agni-packages/packages/loom" }
```

## Examples

### Dependency Injection (`ServiceCollection`, `get`/`shared`/`create`, `@Inject`)

```agni
import loom;
import loom::LoomError;
import std::string::String;
import std::sync::arc::AtomicShared;

struct AppSettings {
    pub env: String;
}

struct RequestTracker {
    pub id: i64;
}

struct GreeterService {
    @loom::Inject
    pub settings: loom::Options<AppSettings>;

    @loom::InjectOptional
    pub tracker: AtomicShared<RequestTracker>?;
}

fn di_demo() fails LoomError {
    var sc = loom::ServiceCollection::new();
    sc.add_singleton<AppSettings>(AppSettings { env: String::from("prod") });
    sc.add_scoped_with(fn(_s: &mut loom::ServiceScope): RequestTracker {
        return RequestTracker { id: 42 };
    });
    sc.add_autowired_transient<GreeterService>();

    let sp = try (move sc).build();

    // Singleton borrow (`get`) and shared handle (`shared`)
    let settings = try sp.get<AppSettings>();
    assert(settings.env == "prod", "singleton settings");

    // Transient creation (`create`)
    let svc = try sp.create<GreeterService>();
    assert(svc.settings.get().env == "prod", "autowired Options<T>");

    // Scoped resolution (reused inside scope, dropped in LIFO order on scope exit)
    {
        var scope = sp.create_scope();
        let req = try scope.get<RequestTracker>();
        let req_arc = try scope.shared<RequestTracker>();
        assert(req.id == req_arc.get().id, "same scoped instance");
    }
    return ok();
}
```

### Layered Configuration (`ConfigBuilder`, Native Defaults, `SecretString`)

```agni
import loom;
import loom::LoomError;
import std::memory::secret::SecretString;
import std::string::String;
import std::time::duration::Duration;

@loom::Section { name: "api" }
@loom::DenyUnknown
struct ApiConfig {
    @loom::DefaultStr { value: "127.0.0.1" }
    pub host: String;

    // Native Agni field defaults work directly
    pub port: u16 = 8080;
    pub tls: bool = false;

    @loom::DefaultStr { value: "5s" }
    pub timeout: Duration;

    // SecretString is required by type and auto-redacted in dump_redacted()
    pub api_key: SecretString;
}

fn load_config() fails LoomError {
    var cb = loom::ConfigBuilder::new();
    cb.register_secrets<ApiConfig>()
        .add_optional_toml_file("config.toml")
        .add_toml_str("[api]\napi_key = \"super-secret-value\"\n", "defaults.toml")
        .add_env("APP_")
        .add_process_args();

    let snap = try cb.build();
    let cfg = try snap.bind<ApiConfig>();
    assert(cfg.port == 8080, "native default port");
    assert(cfg.timeout.as_secs() == 5, "parsed duration");
    assert(cfg.api_key.matches("super-secret-value"), "secret bound");

    // Safe for startup logs: secrets are replaced with ***
    let redacted = snap.dump_redacted();
    assert(!redacted.view().contains("super-secret-value"), "never leaks secret");
    return ok();
}
```

### Application Host & Health Probes (`HostBuilder` + `HealthRegistry`)

```agni
import loom;
import loom::LoomError;
import std::context::Context;
import std::time::duration::Duration;

fn run_host() fails LoomError {
    var hb = loom::HostBuilder::named("orders-api");
    hb.add_optional_toml_file("config.toml")
        .add_env("ORDERS_")
        .configure<ApiConfig>()
        .set_shutdown_timeout(Duration::from_secs(10));

    hb.health().register_fn(
        "alive",
        .liveness,
        Duration::from_millis(200),
        fn(_ctx: &Context): loom::HealthCheckResult {
            return loom::HealthCheckResult::healthy();
        }
    );

    hb.add_lifecycle(
        "worker",
        fn(sp: &loom::ServiceProvider, _ctx: &Context): void fails LoomError {
            let _cfg = try sp.get<ApiConfig>();
            return ok();
        },
        fn(_ctx: &Context): void fails LoomError {
            return ok();
        }
    );

    var host = try hb.build();
    assert(host.check_liveness().is_ok(), "liveness probe");
    // In production: `try host.run();` (waits for OS shutdown signal, drains health, stops services in reverse order)
    try host.start(&Context::none());
    try host.stop();
    return ok();
}
```

## API Quick Reference

| Type / Annotation | Key Methods / Purpose |
| --- | --- |
| `ServiceCollection` | `new()`, `add_singleton<T>`, `add_singleton_with`, `add_shared<T>`, `add_scoped`, `add_scoped_with`, `add_transient_fn`, `add_transient_with`, `add_autowired_singleton<T>`, `add_autowired_scoped<T>`, `add_autowired_transient<T>`, `add_dep<A, B>`, `build() -> ServiceProvider` |
| `ServiceProvider` / `ServiceScope` | `get<T>()`, `try_get<T>()`, `shared<T>()`, `try_shared<T>()`, `create<T>()`, `create_scope()`; `Options<T>` (`.get()`) |
| DI annotations | `@Inject`, `@InjectOptional`, `@InjectField` |
| `ConfigBuilder` / `ConfigSnapshot` | `new()`, `add_toml_file`/`add_optional_toml_file`/`add_toml_str`, `add_json_file`/`add_optional_json_file`/`add_json_str`, `add_env(prefix)`, `add_cli_args`/`add_process_args`, `set_str`/`set_int`/`set_bool`/`set_float`, `mark_secret`, `register_secrets<T>`, `build() -> ConfigSnapshot`; `bind<T>()`, `get(path)`, `dump_redacted()` |
| Config annotations | `@Section { name }`, `@Key { name }`, `@DenyUnknown`, `@Required`, `@Secret`, `@DefaultStr`, `@DefaultInt`, `@DefaultBool`, `@DefaultFloat` |
| `HostBuilder` / `Host` | `new()`, `named(name)`, `config()`, `services()`, `health()`, `configure<T>()`, `add_hosted`, `add_hosted_service_with`, `add_hosted_with`, `add_lifecycle`, `set_shutdown_timeout`, `set_signal_handlers`, `build() -> Host`; `start(&ctx)`, `stop()`, `run()`, `run_until(&ctx)`, `check_liveness()`, `check_readiness()` |
| `HealthRegistry` | `new()`, `register`, `register_fn`, `check_liveness()`, `check_readiness()`, `check_all()`, `mark_draining()`, `clear_draining()`, `is_draining()`; `HealthCheckResult::healthy()` / `.degraded(...)` / `.unhealthy(...)` |
| Error type | `LoomError` (`kind: LoomErrorKind`, `path: String`, `detail: String`, `description()`) |

### Post-Quantum Policy Configuration

`loom` keeps zero cryptographic dependencies. Typed configuration sections can bind TLS policy values (`provider_default`, `prefer_hybrid`, `require_hybrid`, `require_ml_dsa`) from TOML/JSON/env/CLI layers and redact `@Secret` passphrases in `dump_redacted()` and validation errors.

## License

MIT
