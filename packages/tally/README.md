# tally

OpenTelemetry (OTLP/HTTP JSON) and Prometheus (`0.0.4`) exporter for `std::diag` metrics and distributed tracing in Agni.

`tally` implements `std::diag::MetricListener` and `std::diag::TraceListener` to capture counters, gauges, histograms, and spans with zero global thread-local state, bounded cardinality/buffer limits, and RAII listener lifecycles (`CollectorGuard` / `Telemetry`).

## Installation

From your project directory, install from the Agni registry.

```sh
agni add tally
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
tally = "0.10.0"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
tally = { path = "../agni-packages/packages/tally" }
```

## Quick Start

### Zero-Friction Setup (`tally::Builder`)

```agni
module main;

import std::diag::metric::Meter;
import std::diag::trace::Tracer;
import std::diag::value::Tag;
import tally;

fn main() fails tally::TallyError {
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

    // Prometheus text exposition 0.0.4
    let prom_text = tel.render_prometheus();
    discard move prom_text;

    // Push buffered spans (/v1/traces) and metric snapshot (/v1/metrics) via OTLP/HTTP JSON
    let report = try tel.flush();
    discard report;

    tel.shutdown();
    return ok();
}
```

### Prometheus Scrape Endpoint (`PrometheusExporter`)

```agni
module main;

import std::context::Context;
import std::diag::metric::Meter;
import std::diag::value::Tag;
import std::net::addr::SocketAddr;
import std::net::tcp::TcpListener;
import tally;

fn main() {
    let prom = tally::PrometheusExporter::new();
    let _guard = prom.attach();

    let meter = Meter::new("api", "1.0.0");
    let hits = meter.counter("api.hits", "1", "Total API hits");
    let tags: Tag[1] = [Tag::str("route", "/health")];
    hits.inc(&tags[..]);

    // Render directly to string:
    let text = prom.render();
    discard move text;

    // Or serve `/metrics` via std::http::Server:
    let server = prom.http_server();
    // server.serve_listener(&listener, &ctx);
    discard move server;
}
```

### Standalone OTLP/HTTP JSON Exporter (`OtlpExporter`)

```agni
module main;

import std::time::duration::Duration;
import tally;

fn main() fails tally::TallyError {
    let cfg = tally::OtlpConfig::new("http://127.0.0.1:4318")
        .with_service("worker", "0.2.0")
        .with_resource_str("deployment.environment", "production")
        .with_header("x-api-key", "my-key")
        .with_timeout(Duration::from_secs(5))
        .with_max_batch_size(256);

    let otlp = try tally::OtlpExporter::new(move cfg);
    let _guard = otlp.attach();

    // ... emit std::diag metrics and spans ...

    let report = try otlp.flush();
    discard report;
    return ok();
}
```

## Features

- **`std::diag` Listener & Collector (`Collector`)**
  - Captures `Counter`, `CounterF64`, `Gauge`, `GaugeF64`, `Histogram`, and `SpanRecord` (including trace/span/parent IDs, span kind, attributes, events, status, and monotonic-to-Unix-epoch timestamps).
  - Canonicalizes tag sets regardless of tag insertion order.
  - Configurable histogram bucket boundaries (global or per-metric) and bounded cardinality/span caps (`max_series_per_metric`, `max_pending_spans`).
  - Thread-safe (`Mutex` + `AtomicShared`) with RAII `CollectorGuard` cleanup.
- **Prometheus Exposition `0.0.4` (`PrometheusExporter` / `render_prometheus`)**
  - Metric and label name sanitization, `# HELP` and `# TYPE` headers, label value escaping (`\`, `"`, `\n`), `NaN`/`+Inf`/`-Inf` float support, and cumulative `_bucket`, `_sum`, `_count` histogram rendering.
  - Built-in `response()`, `handle_exchange()`, and `http_server()` helpers (`Content-Type: text/plain; version=0.0.4; charset=utf-8`).
- **OTLP/HTTP JSON (`OtlpExporter` / `OtlpConfig`)**
  - Encodes `ExportTraceServiceRequest` (`/v1/traces`) and `ExportMetricsServiceRequest` (`/v1/metrics`) using `std::json::Writer` and pushes over `std::http::Client`.
  - Custom headers / bearer auth, `service.name` + `service.version` + custom resource attributes, span batching, `std::context::Context` cancellation/timeouts, and automatic span re-queueing on transient HTTP failures.
  - `Builder.tls(tls::ClientConfig)`, `OtlpExporter::with_tls(...)`, and `OtlpExporter::from_collector_with_tls(...)` propagate `KeyExchangePolicy` and `PeerSignaturePolicy` to the OTLP HTTP exporter (rejecting `http://` collector endpoints under strict policies).

## License

MIT — see [LICENSE](LICENSE).
