# smtp

Cancellable pure-Agni SMTP/SMTPS client (RFC 5321, RFC 3207 `STARTTLS`, RFC 4954 `AUTH`, RFC 6152 `8BITMIME`, RFC 6531 `SMTPUTF8`, RFC 1870 `SIZE`) and RFC 5322 / MIME message builder with attachments and inline assets.

Use `smtp` for sending transactional emails, alerts, or MIME messages with full `Context` cancellation, TLS enforcement, and structured `SmtpError` diagnostics.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add smtp
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
smtp = "0.10.1"
```

For local development only, use path dependencies if your project and the `agni-packages` checkout are sibling directories.

```toml
[dependencies]
smtp = { path = "../agni-packages/packages/smtp" }
```

## Quick Start

### Build a MIME Message & Send via `smtp::send`

```agni
module main;

import smtp;
import std::context::Context;

fn send_welcome(ctx: &Context) fails smtp::SmtpError {
    let from = try smtp::Address::with_name("Acme App", "noreply@example.com");
    let to = try smtp::Address::parse("Alice <alice@example.com>");

    let msg = try smtp::Message::builder()
        .from(move from)
        .to(move to)
        .subject("Welcome to Acme")
        .text("Hi Alice, your account is ready.")
        .html("<p>Hi Alice, your account is <b>ready</b>.</p>")
        .build();

    let creds = try smtp::Credentials::password("smtp-user", "smtp-secret");
    let cfg = smtp::SmtpConfig::new("mail.example.com", smtp::DEFAULT_SUBMISSION_PORT)
        .with_credentials(move creds);

    try smtp::send(ctx, &cfg, &msg);
    return ok();
}
```

### Reuse a Persistent Session (`SmtpClient`)

```agni
import smtp;
import std::context::Context;

fn send_batch(ctx: &Context, cfg: &smtp::SmtpConfig, msgs: Slice<smtp::Message>) fails smtp::SmtpError {
    var client = try smtp::SmtpClient::connect(ctx, cfg.host.view(), cfg.port, cfg);
    var i: usize = 0;
    while (i < msgs.len()) {
        try client.send(ctx, &msgs[i]);
        i += 1;
    }
    try client.quit(ctx);
    return ok();
}
```

## API Quick Reference

### Client & Configuration

| Symbol | Purpose |
|---|---|
| `smtp::send(ctx, cfg, msg)` | One-shot connect, authenticate, send, and quit |
| `SmtpConfig` | Connection settings: `new(host, port)`, `default()`, `with_tls(tls_cfg, mode)`, `with_credentials(creds)`, `with_ehlo_domain(domain)`, `with_timeouts(connect, cmd, data)`, `with_allow_insecure_auth`, `with_allow_helo_fallback` |
| `SmtpClient` | Reusable SMTP session: `connect`, `send`, `noop`, `rset`, `quit`, `is_tls`, `is_authenticated`, `is_closed`, `server_max_size` |
| `TlsMode` | TLS negotiation mode (implicit SMTPS, `STARTTLS`, etc.) |
| `Credentials` / `AuthMechanism` | `Credentials::password(user, pass)`, `Credentials::xoauth2(user, token)`, `with_mechanism`, `validate`, `hmac_md5` |

### MIME Message Builder

| Symbol | Purpose |
|---|---|
| `Message` / `MessageBuilder` | `Message::builder()` with `.from`, `.sender`, `.to`, `.cc`, `.bcc`, `.reply_to`, `.subject`, `.text`, `.html`, `.attach`, `.header`, `.date`, `.message_id`, `.build()`; accessors `envelope_from`, `envelope_recipients`, `raw_bytes`, `needs_8bitmime`, `needs_smtputf8` |
| `Address` | `Address::new(email)`, `Address::with_name(name, email)`, `Address::parse(raw)`, `validate()` |
| `Attachment` | `Attachment::new(filename, content_type, data)`, `Attachment::new_inline(filename, content_type, content_id, data)`, `validate()` |

### Wire Protocol, Limits & Errors

| Symbol | Purpose |
|---|---|
| `DotStuffer` / `dot_stuff` / `dot_stuffed_wire_len` | RFC 5321 transparency dot-stuffing for `DATA` bodies |
| `ReplyLine` / `SmtpReply` / `ServerCapabilities` | `parse_reply_line`, `parse_reply_lines`, `parse_ehlo_capabilities` |
| Constants | `DEFAULT_SMTP_PORT` (25), `DEFAULT_SUBMISSION_PORT` (587), `DEFAULT_SMTPS_PORT` (465), `DEFAULT_*_TIMEOUT_SECS`, `MAX_*` safety caps |
| `SmtpError` / `SmtpErrorKind` | Structured errors (`kind`, `reply_code`, `enhanced_code`, `io_error`, `detail`, `description`) |

An XOAUTH2 command reserves the complete input before copying a token. The
client clears the raw input after encoding and the encoded command after use.
The caller owns the original token. TLS and server storage are separate.

Authentication failures now retain the reply code and enhanced status while
omitting the server's free-form text from error details and descriptions.
Use the structured codes to classify these failures.

### Post-Quantum TLS Policy

Configure `tls::ClientConfig.with_key_exchange(...)` / `.with_peer_signature(...)` on `SmtpConfig.tls`. Under strict policies (`.require_hybrid`, `.require_ml_dsa`), `.plaintext` and `.starttls_opportunistic` modes fail closed before connecting; use implicit TLS or `.starttls_required`.

## License

MIT — see [LICENSE](LICENSE).
