# s3

Pure-Agni S3, Cloudflare R2, and MinIO object storage client with AWS Signature Version 4 signing, presigned URLs, multipart uploads, retries, and `std::context` cancellation.

## Install

```sh
agni add s3
```

Or add to `agni.toml`:

```toml
[dependencies]
s3 = "0.10.2"
```

## Quickstart

Resolve a target URL, sign a request with AWS SigV4, and build a presigned GET URL ([examples/sigv4_presign.agni](examples/sigv4_presign.agni)):

```agni
module main;

import s3;
import std::http::types::Headers;
import std::http::types::QueryParam;
import std::slice;

fn main() fails s3::S3Error {
    let cfg = s3::S3Config::aws("us-east-1", "AKIAIOSFODNN7EXAMPLE", "SECRETKEY");
    let target = try s3::resolve_target(&cfg, "assets", "reports/q1.json");
    let url = s3::build_target_url(&target, slice::empty<QueryParam>());
    assert(url.view() == "https://assets.s3.us-east-1.amazonaws.com/reports/q1.json");

    let ts = s3::SigV4Timestamp::parse("20260115T120000Z") ?? s3::SigV4Timestamp::now();
    let creds = s3::SigV4Credentials {
        access_key: "AKIAIOSFODNN7EXAMPLE",
        secret_key: "SECRETKEY",
        session_token: null,
        region: "us-east-1",
        service: "s3",
    };
    let empty_sha = s3::sha256_hex(slice::empty<u8>());
    var headers = Headers::new();
    discard headers.set("Host", target.host_header.view());
    let req = s3::SignRequest {
        method: "GET",
        raw_path: target.raw_path.view(),
        payload_sha256: empty_sha.view(),
    };
    let signed = try s3::sign_request(
        &req,
        slice::empty<QueryParam>(),
        &mut headers,
        &creds,
        &ts
    );
    assert(signed.signature.len() == 64);

    let presign = s3::PresignRequest {
        scheme: target.scheme.view(),
        host_header: target.host_header.view(),
        method: "GET",
        raw_path: target.raw_path.view(),
        expires_secs: 900,
    };
    let presigned = try s3::presign_url_at(
        &presign,
        slice::empty<QueryParam>(),
        null,
        &creds,
        &ts
    );
    assert(presigned.view().contains("X-Amz-Signature="));
    return ok();
}
```

## Features

- **AWS SigV4 (`AWS4-HMAC-SHA256`)** — RFC 3986 encoding, canonical query/header sorting, SHA-256 payload hashing (or `UNSIGNED-PAYLOAD`), optional `x-amz-security-token`, and presigned GET/PUT URLs (`1..=604800` seconds).
- **Provider presets & env loader** — `S3Config::aws`, `S3Config::r2`, `S3Config::minio`, `S3Config::custom`, and `S3Client::from_env`.
- **Buckets, objects & multipart** — `list_buckets`, `create_bucket`, `delete_bucket`, `head_bucket`, `put_object`, `get_object`, `head_object`, `delete_object`, `delete_objects`, `copy_object`, `list_objects_v2`, multipart APIs, and `put_multipart`.
- **Retries, cancellation & telemetry** — Exponential backoff with jitter on `429`/`500`/`502`/`503`/`504` and transient I/O errors, `_ctx` variants taking `std::context::Context`, XML `<Error>` parsing (`S3Error`), and `std::diag` spans/metrics.

## Common Patterns

### Request Options & XML Encoding

See [examples/options_and_xml.agni](examples/options_and_xml.agni):

```agni
let put_opts = s3::PutObjectOptions::new()
    .with_content_type("application/json")
    .with_cache_control("max-age=3600")
    .with_metadata("service", "billing");
let get_opts = s3::GetObjectOptions::new().with_byte_range(0, 1023);
let list_opts = s3::ListObjectsV2Options::new()
    .with_prefix("invoices/")
    .with_delimiter("/")
    .with_max_keys(100);
```

### Live Client Operations

```agni
let client = try s3::S3Client::new(
    s3::S3Config::minio("http://127.0.0.1:9000", "minioadmin", "minioadmin")
);
try client.create_bucket("assets");
discard try client.put_object("assets", "hello.txt", "Hello S3!".bytes(), "text/plain");
let obj = try client.get_object("assets", "hello.txt");
let url = try client.presign_get("assets", "hello.txt", 900);
```

### Credentials & TLS Options

- `S3Config.secret_key` and `S3Config.session_token` use `std::memory::secret::SecretString` (redacted when formatted, cleared on drop). Signing clears intermediate signing keys inside `sign_request`; callers of `derive_signing_key` own and must clear the returned 32-byte key.
- Signed headers, presigned URLs, caller inputs, and environment variables are outside `S3Config`'s storage lifetime.
- `S3Client::with_tls(config, tls::ClientConfig)` forwards TLS policy options; strict policies reject `http://` endpoints before opening a connection.
- IAM policies, bucket/object access control, input validation, and key lifecycle remain the consumer's responsibility.

## License

MIT — see [LICENSE](LICENSE).
