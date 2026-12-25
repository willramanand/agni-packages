# loom

Dependency Injection, layered typed configuration, and application host lifecycle helpers for Agni.

## Install

```sh
agni add loom
```

Or pin in `agni.toml`:

```toml
[dependencies]
loom = "0.10.1"
```

## Quickstart

From [examples/config_and_di.agni](examples/config_and_di.agni):

```agni
module main;

import loom::LoomError;
import loom;
import std::io;
import std::memory::secret::SecretString;
import std::string::String;
import std::time::duration::Duration;

@loom::Section { name: "api" }
@loom::DenyUnknown
struct ApiConfig {
    @loom::DefaultStr { value: "127.0.0.1" }
    pub host: String;
    pub port: u16 = 8080;
    @loom::DefaultStr { value: "5s" }
    pub timeout: Duration;
    pub api_key: SecretString;
}

struct Greeter {
    @loom::Inject
    pub cfg: loom::Options<ApiConfig>;
}

fn run() fails LoomError {
    var cb = loom::ConfigBuilder::new();
    cb.register_secrets<ApiConfig>().add_toml_str(
        "[api]\napi_key = \"demo-secret\"\n",
        "defaults.toml"
    );
    let snap = try cb.build();
    let cfg = try snap.bind<ApiConfig>();

    var sc = loom::ServiceCollection::new();
    sc.add_singleton<ApiConfig>(move cfg);
    sc.add_autowired_transient<Greeter>();

    let sp = try (move sc).build();
    let greeter = try sp.create<Greeter>();
    assert(greeter.cfg.get().port == 8080, "port");
    assert(!snap.dump_redacted().view().contains("demo-secret"), "redacted");
    return ok();
}

fn main(): i32 {
    return match run() {
        ok() => 0,
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    };
}
```

## Features

- `ServiceCollection` / `ServiceProvider` / `ServiceScope` with singleton, scoped (LIFO drop order), and transient lifetimes, `@Inject` / `@InjectOptional` autowiring, `Options<T>`, and build-time graph checks for missing, duplicate, circular, and captive dependencies.
- `ConfigBuilder` merging TOML/JSON files and strings, env vars (`add_env`), CLI flags (`add_cli_args` / `add_process_args`), and programmatic overrides into `ConfigSnapshot`.
- Binding via `@Section`, `@Key`, `@DenyUnknown`, `@Required`, native struct defaults, and `Duration` parsing (`parse_duration_text`).
- `SecretString` / `SecretBytes` binding and `@Secret` field registration for redaction in `dump_redacted()`.
- `HostBuilder` / `Host` coordinating `HostedService` startup (with rollback of started services on failure), signal handling (`Host.run`), bounded shutdown timeout, `std::diag` lifecycle telemetry, and `HealthRegistry` probes.

## Common Patterns

### Host lifecycle and health probes

From [examples/host_lifecycle.agni](examples/host_lifecycle.agni):

```agni
var hb = loom::HostBuilder::named("orders-api");
hb.configure<AppConfig>().set_shutdown_timeout(Duration::from_secs(10));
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
        let _cfg = try sp.get<AppConfig>();
        return ok();
    },
    fn(_ctx: &Context): void fails LoomError {
        return ok();
    }
);

var host = try hb.build();
assert(host.check_liveness().is_ok(), "liveness");
try host.start(&Context::none());
try host.stop();
```

## API Summary

| Area | Key Symbols |
| --- | --- |
| DI | `ServiceCollection`, `ServiceProvider`, `ServiceScope`, `Options<T>`, `@Inject`, `@InjectOptional`, `@InjectField`, `Lifetime` |
| Config | `ConfigBuilder`, `ConfigSnapshot`, `ConfigDecode`, `parse_duration_text`, `@Section`, `@Key`, `@DenyUnknown`, `@Required`, `@Secret`, `@DefaultStr`/`Int`/`Bool`/`Float` |
| Host & Health | `HostBuilder`, `Host`, `HostedService`, `HealthRegistry`, `HealthCheckResult`, `HealthKind`, `HealthStatus` |
| Errors | `LoomError`, `LoomErrorKind` |

## Notes for Consumers

- Call `register_secrets<T>()` (or `mark_secret(...)`) before building a snapshot when relying on `dump_redacted()` to redact registered keys.
- `dump_redacted()` only covers keys registered as secrets; raw config sources, unredacted `get(path)` values, custom structs, logs, and error messages produced by application code remain the consumer's responsibility to scrub.
- `loom` has no cryptographic dependencies and does not enforce TLS, authentication, or access control; validate loaded configuration values (including ranges, origins, and policy enums) for your environment.

## License

MIT — see [LICENSE](LICENSE).
