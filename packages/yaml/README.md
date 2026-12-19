# yaml

YAML 1.2 Core Schema parser, emitter, DOM (`Value`), multi-document stream support, anchors/aliases/merge keys with alias-bomb protection, and `@serial::*` typed `decode<T>` / `encode<T>` for Agni.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add yaml
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
yaml = "0.5.0"
```

## Features

- **YAML 1.2 Core Schema**: `null`/`~`, `true`/`false` (no YAML 1.1 `yes`/`no`/`on`/`off` surprises), decimal/`0x`/`0o` integers, floats/`.inf`/`.nan`, single/double-quoted escapes (`\uXXXX`/`\UXXXXXXXX`), literal (`|`, `|-`, `|+`) and folded (`>`, `>-`, `>+`) block scalars with chomping and indent indicators.
- **Full Structural Support**: nested block mappings & sequences, compact `- key: val` and `- - item`, flow `[...]` & `{...}`, comments, multi-document streams (`---` / `...`), anchors (`&a`), aliases (`*a`), and merge keys (`<<: *base` / `<<: [*a, *b]`).
- **Trust-Boundary `Limits`**: `max_depth`, `max_bytes`, `max_nodes`, `max_alias_expansions`, and `max_string_bytes` prevent billion-laughs alias bombs and deeply nested payloads.
- **Typed Serialization (`@serial::*` & `@yaml::Rename`)**: 1-line `yaml::decode<T>(text)` / `yaml::encode(&val)` matching `std::toml` and `std::json`.

## Quickstart: Typed Struct Decode / Encode

```agni
import yaml;
import std::collection::array_list::ArrayList;
import std::serial;
import std::string::String;

@serial::DenyUnknown
pub struct ServerConfig impl yaml::Decode, yaml::Encode {
    pub host: String;
    pub port: u16 = 8080;
    @serial::Rename { name: "enable-tls" }
    pub tls: bool = false;
    pub workers: u32?;
    @serial::Skip
    pub cached_tag: String;
    pub endpoints: ArrayList<String>;
}

fn load_config() fails yaml::YamlError {
    let raw = "host: api.internal\nenable-tls: true\nendpoints:\n  - https://10.0.0.1:443\n  - https://10.0.0.2:443\n";
    let cfg = try yaml::decode<ServerConfig>(raw);
    let dumped = try yaml::encode(&cfg);
    discard dumped;
    return ok();
}
```

## DOM, Anchors, Multi-Doc, & Strict Limits

```agni
import yaml;
import std::collection::array_list::ArrayList;

fn dom_examples() fails yaml::YamlError {
    let text = "defaults: &def\n  retries: 3\n  timeout_ms: 500\nprod:\n  <<: *def\n  retries: 5\n";
    let doc = try yaml::parse(text);
    if let prod = doc.get("prod") {
        if let retries = prod.get("retries") {
            let _n = retries.as_i64();
        }
    }

    // Multi-document stream
    let docs = try yaml::parse_all("---\na: 1\n---\nb: 2\n...\n");
    let emitted = try yaml::to_string_all(docs.as_slice());
    discard emitted;

    // Strict Limits defending against alias bombs / deep nesting
    var lim = yaml::Limits.default();
    lim.max_alias_expansions = 100;
    let bounded = try yaml::parse_with_limits(text, lim);
    discard bounded;
    return ok();
}
```
