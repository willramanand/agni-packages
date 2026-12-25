# yaml

YAML 1.2 Core Schema parser, emitter, DOM (`Value`), multi-document streams, anchors/aliases/merge keys, configurable parse limits, and `@serial::*` typed `decode`/`encode` for Agni.

## Install

```sh
agni add yaml
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
yaml = "0.10.1"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import std::collection::array_list::ArrayList;
import std::io;
import std::serial;
import std::string::String;
import yaml;

/// Server configuration decoded from YAML.
@serial::DenyUnknown
pub struct ServerConfig: yaml::Decode, yaml::Encode {
    pub host: String;
    pub port: u16 = 8080;
    @serial::Rename { name: "enable-tls" }
    pub tls: bool = false;
    pub workers: u32?;
    @serial::Skip
    pub cached_tag: String;
    pub endpoints: ArrayList<String>;
}

fn run() fails yaml::YamlError {
    let raw = "host: api.internal\nenable-tls: true\nendpoints:\n  - https://10.0.0.1:443\n";
    let cfg = try yaml::decode<ServerConfig>(raw);
    let _dumped = try yaml::encode(&cfg);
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

- **YAML 1.2 Core Schema**: `null`/`~`, `true`/`false`, decimal/`0x`/`0o` integers, floats/`.inf`/`.nan`, single/double-quoted escapes, and literal (`|`) / folded (`>`) block scalars.
- **Structure**: block mappings and sequences, flow `[...]`/`{...}`, comments, multi-document streams (`---`/`...`), anchors (`&a`), aliases (`*a`), and merge keys (`<<: *base`).
- **Configurable `Limits`**: checks `max_depth`, `max_bytes`, `max_nodes`, `max_alias_expansions`, and `max_string_bytes` during parsing and returns `YamlError` when exceeded.
- **Typed serialization**: `yaml::decode<T>`, `yaml::decode_with_limits<T>`, `yaml::encode`, `@serial::*`, and `@yaml::Rename`.

## Common Patterns

Matches [examples/dom_limits.agni](examples/dom_limits.agni):

```agni
var limits = yaml::Limits::default();
limits.max_depth = 32;
limits.max_alias_expansions = 100;

let text = "defaults: &def\n  retries: 3\nprod:\n  <<: *def\n  retries: 5\n";
let doc = try yaml::parse_with_limits(text, limits);
if let prod = doc.get("prod") {
    if let retries = prod.get("retries") {
        let _n = retries.as_i64();
    }
}

let docs = try yaml::parse_all("---\na: 1\n---\nb: 2\n...\n");
let _emitted = try yaml::to_string_all(docs.as_slice());
```

## Scope & Caller Responsibilities

`yaml` enforces the numeric bounds you configure in `Limits` (defaulting to `Limits::default()`) and parses according to the YAML 1.2 Core Schema. Callers are responsible for tuning `Limits` (especially for untrusted network/file input), using `parse_with_limits` or `decode_with_limits` where defaults are too permissive, validating decoded domain values and policy fields, and handling `YamlError`.

## License

MIT — see [LICENSE](LICENSE).
