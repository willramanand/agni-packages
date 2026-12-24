# s3

Pure-Agni S3, Cloudflare R2, and MinIO object storage client with AWS Signature Version 4 (`AWS4-HMAC-SHA256`), presigned URLs, multipart uploads, exponential-backoff retries, `std::context` cancellation, and `std::diag` instrumentation.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add s3
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
s3 = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
s3 = { path = "../agni-packages/packages/s3" }
```

## Quick Start

### AWS S3, Cloudflare R2, and MinIO

```agni
module main;

import std::string::String;
import s3;

fn main() fails s3::S3Error {
    // AWS S3 (virtual-hosted-style)
    let aws_client = try s3::S3Client.new(
        s3::S3Config.aws("us-east-1", "AKIA...", "SECRET...")
    );
    discard move aws_client;

    // Cloudflare R2 (region "auto")
    let r2_client = try s3::S3Client.new(
        s3::S3Config.r2("my-account-id", "R2_AK...", "R2_SECRET...")
    );
    discard move r2_client;

    // MinIO / local S3-compatible endpoint (path-style)
    let minio = try s3::S3Client.new(
        s3::S3Config.minio("http://127.0.0.1:9000", "minioadmin", "minioadmin")
    );

    try minio.create_bucket("assets");
    discard try minio.put_object("assets", "hello.txt", "Hello S3!".bytes(), "text/plain");

    let obj = try minio.get_object("assets", "hello.txt");
    let text = obj.text_lossy();
    discard move text;
    return ok();
}
```

### Environment Configuration (`from_env`)

Reads `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, optional `AWS_SESSION_TOKEN`, `AWS_REGION` / `AWS_DEFAULT_REGION`, `AWS_ENDPOINT_URL` / `S3_ENDPOINT_URL`, and `S3_FORCE_PATH_STYLE`:

```agni
let client = try s3::S3Client.from_env();
```

### Byte Ranges, Metadata, Listing, and Batch Delete

```agni
// Upload with custom x-amz-meta-* metadata and conditional If-None-Match
let put_opts = s3::PutObjectOptions.new()
    .with_content_type("application/json")
    .with_cache_control("max-age=3600")
    .with_if_none_match("*")
    .with_metadata("service", "billing");
discard try client.put_object_with("assets", "data/item.json", "{\"ok\":true}".bytes(), &put_opts);

// Partial byte-range download
let range_opts = s3::GetObjectOptions.new().with_byte_range(0, 3);
let head_bytes = try client.get_object_with("assets", "data/item.json", &range_opts);
discard move head_bytes;

// Paginated ListObjectsV2
let page = try client.list_objects_v2(
    "assets",
    &s3::ListObjectsV2Options.new().with_prefix("data/").with_delimiter("/").with_max_keys(100)
);
discard move page;

// Batch delete up to 1000 keys
let keys: StringView[1] = ["data/item.json"];
let deleted = try client.delete_objects("assets", &keys[..]);
discard move deleted;
```

### Multipart Uploads & Presigned URLs

```agni
// Automatic chunked multipart upload (aborts automatically if any part fails)
let res = try client.put_multipart(
    "assets",
    "archive.bin",
    payload_bytes,
    "application/octet-stream",
    s3::MIN_MULTIPART_PART_SIZE
);
discard move res;

// Presigned GET / PUT URLs (expiry 1..=604800 seconds)
let download_url = try client.presign_get("assets", "archive.bin", 900);
let upload_url = try client.presign_put("assets", "incoming.bin", 900);
discard move download_url;
discard move upload_url;
```

## Features

- **AWS SigV4 (`AWS4-HMAC-SHA256`)**: RFC 3986 URI encoding, canonical query/header sorting, SHA-256 payload hashing (or `UNSIGNED-PAYLOAD`), `x-amz-security-token`, key cleansing via `std::crypto::cleanse`, and presigned URLs (`presign_get`, `presign_put`).
- **Buckets, Objects & Multipart**: `list_buckets`, `create_bucket`, `delete_bucket`, `head_bucket`, `put_object`, `get_object` (with `Range` and conditionals), `head_object`, `delete_object`, `delete_objects`, `copy_object`, `list_objects_v2`, `create_multipart_upload`, `upload_part`, `complete_multipart_upload`, `abort_multipart_upload`, and `put_multipart`.
- **Resilience & Observability**: Exponential backoff + jitter retries on `429`/`500`/`502`/`503`/`504`/transient I/O errors, `std::context::Context` cancellation on all operations and backoff waits, structured XML `<Error>` parsing (`S3Error`), and `std::diag` metrics/traces.

## Credential ownership

`S3Config.secret_key` and the optional `S3Config.session_token` use `std::memory::secret::SecretString`. Constructors still take borrowed text. The access key ID remains an ordinary string. Configuration clones own independent secret buffers, while cloned clients share their existing client state.

When upgrading direct field access, use `.expose()` for a short-lived text borrow or `.matches(expected)` for comparisons. Formatting either secret is redacted. Dropping or wiping the owner clears its storage. The environment loader transfers owned secret text into the configuration. The original environment and caller inputs remain outside the configuration's control.

Signing borrows configuration secrets and clears each intermediate signing key after use, including on provider errors. Callers of the low-level `derive_signing_key` function own the returned 32-byte key and must clear it after use. Treat signed requests, session headers and presigned URLs as sensitive. Their serialized copies are ordinary transport data outside the configuration owner's lifetime.

### Post-Quantum TLS Policy

Construct `S3Client` with `S3Client::with_tls(config, tls::ClientConfig)` to apply `KeyExchangePolicy` and `PeerSignaturePolicy` on the underlying HTTP client. Under strict policies, `http://` endpoints fail closed before opening a connection.

## License

MIT — see [LICENSE](LICENSE).
