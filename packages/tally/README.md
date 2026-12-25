# tally

OpenTelemetry (OTLP/HTTP JSON) and Prometheus (`0.0.4`) exporter for `std::diag` metrics and traces in Agni.

## Install

```sh
agni add tally
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
tally = "0.10.1"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import std::diag::metric::Meter;
import std::diag::trace::Tracer;
import std::diag::value::Tag;
import std::io;
import tally;

fn run() fails tally::TallyError {
    var tel = try tally::Builder::new()
        .service("checkout-api", "1.0.0")
        .prometheus()
        .otlp("http://127.0.0.1:4318")
        .bearer_token("otlp-secret")
        .build();

    let meter = Meter::new("checkout", "1.0.0");
    let tracer = Tracer::new("checkout", "1.0.0");
    let reqs = meter.counter("http.server.requests", "1", "Total HTTP requests");
    let latency = meter.histogram("http.server.duration", "s", "Request duration");
    let tags: Tag[2] = [Tag::str("method", "POST"), Tag::i64("status", 200)];
    {
        var span = tracer.start_span_with_tags("POST /checkout", null, .server, &tags[..]);
        reqs.inc(&tags[..]);
        latency.record(0.042, &tags[..]);
        span.set_ok();
        (move span).end();
    }

    let _prom_text = tel.render_prometheus();
    let _report = try tel.flush();
    tel.shutdown();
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

- **`std::diag` collector (`Collector`)**: captures `Counter`, `CounterF64`, `Gauge`, `GaugeF64`, `Histogram`, and `SpanRecord` events, canonicalizes tag ordering, supports custom histogram buckets, and enforces `max_series_per_metric` and `max_pending_spans` bounds.
- **Prometheus exposition `0.0.4` (`PrometheusExporter`)**: sanitizes metric/label names, escapes label values, renders `# HELP`/`# TYPE` and cumulative histogram `_bucket`/`_sum`/`_count` lines, and offers `response()`, `handle_exchange()`, and `http_server()` helpers.
- **OTLP/HTTP JSON (`OtlpExporter` / `OtlpConfig`)**: encodes `/v1/traces` and `/v1/metrics` JSON payloads, supports custom headers, bearer tokens, resource attributes, timeouts, batch sizes, `std::context::Context` cancellation, and re-queueing spans on transient HTTP errors.
- **TLS configuration**: `Builder.tls(tls::ClientConfig)`, `OtlpExporter::with_tls(...)`, and `OtlpExporter::from_collector_with_tls(...)` pass caller TLS configuration to the HTTP client (rejecting `http://` endpoints under strict policies).

## Common Patterns

### Prometheus Scrape Endpoint

Matches [examples/prometheus.agni](examples/prometheus.agni):

```agni
let prom = tally::PrometheusExporter::new();
let _guard = prom.attach();

let meter = Meter::new("api", "1.0.0");
let hits = meter.counter("api.hits", "1", "Total API hits");
let tags: Tag[1] = [Tag::str("route", "/health")];
hits.inc(&tags[..]);

let text = prom.render();
discard io::println(text.view());
```

### Standalone OTLP Exporter

```agni
let cfg = tally::OtlpConfig::new("http://127.0.0.1:4318")
    .with_service("worker", "0.2.0")
    .with_header("x-api-key", "my-key")
    .with_timeout(Duration::from_secs(5))
    .with_max_batch_size(256);

let otlp = try tally::OtlpExporter::new(move cfg);
let _guard = otlp.attach();
let report = try otlp.flush();
```

## Scope & Caller Responsibilities

`tally` collects and exports metrics/spans using the configuration you supply. Callers are responsible for configuring TLS and authentication for OTLP endpoints (avoiding plaintext `http://` with bearer tokens across untrusted networks), restricting access to `/metrics`, scrubbing sensitive/high-cardinality values from span attributes and tags, sizing `max_series_per_metric` and `max_pending_spans`, and handling export failures.

## License

MIT — see [LICENSE](LICENSE).
