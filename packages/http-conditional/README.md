# http-conditional

HTTP conditional-request, single byte-range, and path-parsing helpers for Agni static file and blob handlers.

## Install

```sh
agni add http-conditional
```

Or pin in `agni.toml`:

```toml
[dependencies]
http-conditional = "0.10.2"
```

Import as `http_conditional` in Agni source files.

## Quickstart

From [examples/etag_and_range.agni](examples/etag_and_range.agni):

```agni
module main;

import http_conditional;
import std::collection::array_list::ArrayList;
import std::http::message::Request;
import std::http::message::Response;
import std::http::types::Method;
import std::io;

fn copy_slice(bytes: Slice<u8>): ArrayList<u8> {
    var out = ArrayList<u8>::with_capacity(bytes.len());
    out.extend_from_slice(bytes);
    return out;
}

fn serve_blob(req: &Request, payload: Slice<u8>): Response {
    let etag = http_conditional::etag_from_bytes(payload);
    if (http_conditional::if_none_match_matches(req, etag.view())) {
        return http_conditional::not_modified_response(
            etag.view(),
            "public, max-age=60",
            true
        );
    }

    let total = payload.len() as u64;
    match http_conditional::parse_range_header(req, total) {
        .unsatisfiable => {
            return http_conditional::range_not_satisfiable_response(total);
        },
        .span { start, end } => {
            let lo = start as usize;
            let hi = (end as usize) + 1;
            var resp = Response::bytes(
                206,
                "application/octet-stream",
                copy_slice(payload[lo..hi])
            );
            let cr = http_conditional::content_range_span(start, end, total);
            discard resp.headers.set("Content-Range", cr.view());
            discard resp.headers.set("Accept-Ranges", "bytes");
            discard resp.headers.set("ETag", etag.view());
            return resp;
        },
        .none => {},
        .malformed => {},
    }

    var resp = Response::bytes(200, "application/octet-stream", copy_slice(payload));
    discard resp.headers.set("Accept-Ranges", "bytes");
    discard resp.headers.set("ETag", etag.view());
    return resp;
}

fn main(): i32 {
    let body = "hello conditional";
    let req = match Request::new(Method::get, "/blob") {
        ok(r) => move r,
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    };
    let resp = serve_blob(&req, body.bytes());
    return if (resp.status.code == 200) { 0 } else { 1 };
}
```

## Features

- `ETag` generation from bytes (length + FNV-1a 64) or file metadata (`size`, `sec`, `nsec`).
- RFC 9110 weak comparison for `If-None-Match` headers (`*` or tag lists).
- Single-span `Range: bytes=...` parsing with `ByteRange` (`none`, `malformed`, `unsatisfiable`, `span`).
- Response builders for `304 Not Modified` and `416 Range Not Satisfiable`, plus `Content-Range` formatters.
- Request path parsing/joining helpers (`parse_safe_path`, `safe_join`, `validate_relative_name`, `is_strictly_inside`).

## Common Patterns

### Path parsing and containment check

From [examples/safe_path.agni](examples/safe_path.agni):

```agni
if let safe = http_conditional::parse_safe_path(&req) {
    let joined = http_conditional::safe_join("public", &safe);
    discard move joined;
}

let valid = http_conditional::validate_relative_name("assets/app.js");
let inside = http_conditional::is_strictly_inside(
    "/srv/public/app.js".bytes(),
    "/srv/public".bytes()
);
```

## API Summary

| Symbol | Purpose |
| --- | --- |
| `etag_from_bytes(bytes)` / `etag_from_stat(size, sec, nsec)` | Format quoted `ETag` strings |
| `if_none_match_matches(req, server_etag)` | Weak `If-None-Match` comparison |
| `parse_range_header(req, total)` | Parse single `Range: bytes=...` into `ByteRange` |
| `content_range_span` / `content_range_unsatisfied` | Format `Content-Range` header values |
| `not_modified_response` / `range_not_satisfiable_response` | Build `304` and `416` responses |
| `parse_safe_path` / `safe_join` / `validate_relative_name` / `is_strictly_inside` | Parse, join, and check relative/canonical path segments |

## Notes for Consumers

- `etag_from_bytes` uses FNV-1a 64 (non-cryptographic); do not rely on it for integrity verification.
- `parse_safe_path` and `safe_join` inspect request text only and do not touch the filesystem. If you follow symlinks, mount untrusted directories, or serve sensitive files, you must canonicalize paths on disk, call `is_strictly_inside` with the canonical root and target, and enforce authorization, OS permissions, and cache headers for your threat model.
- Multi-range requests return `.malformed` so the caller serves the full representation or rejects them according to policy.

## License

MIT — see [LICENSE](LICENSE).
