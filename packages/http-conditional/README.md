# http-conditional

HTTP conditional-request, byte-range, and traversal-safe static-path helpers for Agni: `ETag` generation, RFC 9110 `If-None-Match` weak matching, single-span `Range` parsing with `304`/`206`/`416` response helpers, and safe request path parsing/joining.

Use `http-conditional` in static file servers, asset/blob handlers, or API endpoints that support HTTP caching and partial content downloads.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add http-conditional
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
http-conditional = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
http-conditional = { path = "../agni-packages/packages/http-conditional" }
```

Import as `http_conditional` in Agni source files.

## Quick Start

```agni
module main;

import http_conditional;
import std::http::message::Request;
import std::http::message::Response;
import std::http::types::Status;

fn serve_blob(req: &Request, payload: Slice<u8>): Response {
    let etag = http_conditional::etag_from_bytes(payload);
    if (http_conditional::if_none_match_matches(req, etag.view())) {
        return http_conditional::not_modified_response(etag.view(), "public, max-age=60", true);
    }

    let total = payload.len() as u64;
    match http_conditional::parse_range_header(req, total) {
        .unsatisfiable => {
            return http_conditional::range_not_satisfiable_response(total);
        },
        .span { start, end } => {
            var resp = Response::bytes(
                Status::from_code(206),
                payload[(start as usize)..((end as usize) + 1)]
            );
            let cr = http_conditional::content_range_span(start, end, total);
            discard resp.headers.set("Content-Range", cr.view());
            discard resp.headers.set("Accept-Ranges", "bytes");
            discard resp.headers.set("ETag", etag.view());
            return move resp;
        },
        .none => {},
        .malformed => {},
    }

    var resp = Response::bytes(Status::ok, payload);
    discard resp.headers.set("Accept-Ranges", "bytes");
    discard resp.headers.set("ETag", etag.view());
    return move resp;
}
```

### Traversal-Safe Static Path Resolution

```agni
import http_conditional;
import std::http::message::Request;

fn resolve_asset(req: &Request) {
    if let safe = http_conditional::parse_safe_path(req) {
        let joined = http_conditional::safe_join("public", &safe);
        discard joined;
        // If following symlinks, also check canonicalized bytes with:
        // http_conditional::is_strictly_inside(canon_file, canon_root)
    }
}
```

## API Quick Reference

| Symbol | Purpose |
|---|---|
| `etag_from_bytes(bytes): String` | Strong quoted `ETag` from length + FNV-1a 64 hash |
| `etag_from_stat(size, sec, nsec): String` | Strong quoted `ETag` from file size and modification timestamp |
| `if_none_match_matches(req, server_etag): bool` | RFC 9110 weak comparison against `If-None-Match` (`*` or tag list) |
| `ByteRange` | Enum: `.none`, `.malformed`, `.unsatisfiable`, `.span { start, end }` |
| `parse_range_header(req, total): ByteRange` | Parses a single `Range: bytes=...` header against `total` bytes |
| `content_range_span(start, end, total): String` | Formats `bytes <start>-<end>/<total>` for `206` responses |
| `content_range_unsatisfied(total): String` | Formats `bytes */<total>` for `416` responses |
| `not_modified_response(etag, cache_control, enable_etag): Response` | Builds a `304 Not Modified` response with optional `ETag` and `Cache-Control` |
| `range_not_satisfiable_response(total): Response` | Builds a `416 Range Not Satisfiable` response with `Content-Range` and `Accept-Ranges` |
| `SafePath` | Parsed path (`segments`, `clean_url`, `trailing_slash`, `last_has_dot`) |
| `parse_safe_path(req): SafePath?` | Rejects NUL, `\`, `:`, encoded `/`, `..`, bad `%` escapes, and invalid UTF-8 |
| `safe_join(root, path): Path` | Joins validated `SafePath` segments under `root` |
| `is_strictly_inside(canon_file, canon_root): bool` | Component-boundary containment check (OS-aware case/separator handling on Windows) |
| `validate_relative_name(name): bool` | Validates a `/`-separated relative name with no empty/`..`/NUL/`\`/`:` segments |

## License

MIT — see [LICENSE](LICENSE).
