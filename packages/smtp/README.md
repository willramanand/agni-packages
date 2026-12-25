# smtp

Cancellable pure-Agni SMTP/SMTPS client (RFC 5321, `STARTTLS`, `AUTH`, `8BITMIME`, `SMTPUTF8`, `SIZE`) and RFC 5322 / MIME message builder with attachments and inline assets.

## Install

```sh
agni add smtp
```

Or pin in `agni.toml`:

```toml
[dependencies]
smtp = "0.10.2"
```

## Quickstart

From [examples/build_and_send.agni](examples/build_and_send.agni):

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
        .subject("Welcome")
        .text("Hi Alice, your account is ready.")
        .html("<p>Hi Alice, your account is <b>ready</b>.</p>")
        .build();

    let creds = try smtp::Credentials::password("smtp-user", "smtp-secret");
    let cfg = smtp::SmtpConfig::new("mail.example.com", smtp::DEFAULT_SUBMISSION_PORT)
        .with_credentials(move creds);

    try smtp::send(ctx, &cfg, &msg);
    return ok();
}

fn main(): i32 {
    let _send = send_welcome;
    return 0;
}
```

## Features

- One-shot `smtp::send(ctx, &cfg, &msg)` and persistent `SmtpClient` (`connect`, `send`, `noop`, `rset`, `quit`) with `Context` cancellation.
- `SmtpConfig` for `TlsMode` (implicit SMTPS, `STARTTLS`), `Credentials` (password, `XOAUTH2`), `EHLO` domain, and phase timeouts.
- `Message::builder()` supporting `from`, `sender`, `to`, `cc`, `bcc`, `reply_to`, `subject`, `text`, `html`, `attach` (regular and inline CID), custom headers, `date`, and `message_id`.
- Wire helpers: `DotStuffer`, `dot_stuff`, `dot_stuffed_wire_len`, `parse_reply_line`, `parse_reply_lines`, and `parse_ehlo_capabilities`.
- Structured `SmtpError` (`kind`, `reply_code`, `enhanced_code`, `io_error`, `detail`, `description`). Authentication failures retain reply/enhanced codes and omit free-form server text from error details.

## Common Patterns

### Sending a batch over one SMTP session

From [examples/batch_client.agni](examples/batch_client.agni):

```agni
fn send_batch(
    ctx: &Context,
    cfg: &smtp::SmtpConfig,
    msgs: Slice<smtp::Message>
) fails smtp::SmtpError {
    var client = try smtp::SmtpClient::connect(ctx, cfg.host.view(), cfg.port, cfg);
    for (msg in msgs) {
        try client.send(ctx, msg);
    }
    try client.quit(ctx);
    return ok();
}
```

## API Summary

| Area | Key Symbols |
| --- | --- |
| Client | `send`, `SmtpClient`, `SmtpConfig`, `TlsMode`, `Credentials`, `AuthMechanism`, `hmac_md5` |
| MIME | `Message`, `MessageBuilder`, `Address`, `Attachment` |
| Protocol | `DotStuffer`, `dot_stuff`, `dot_stuffed_wire_len`, `ReplyLine`, `SmtpReply`, `ServerCapabilities`, `parse_reply_line`, `parse_reply_lines`, `parse_ehlo_capabilities` |
| Constants | `DEFAULT_SMTP_PORT` (25), `DEFAULT_SUBMISSION_PORT` (587), `DEFAULT_SMTPS_PORT` (465), `DEFAULT_*_TIMEOUT_SECS`, `MAX_*` caps |
| Errors | `SmtpError`, `SmtpErrorKind` |

## Notes for Consumers

- `XOAUTH2` clears the client's raw copy after encoding and the encoded command after use, but the caller owns the original token and TLS/server storage are separate.
- Configure `tls::ClientConfig` (including trust roots and any `with_key_exchange` / `with_peer_signature` policy) on `SmtpConfig.tls`. Under `.require_hybrid` or `.require_ml_dsa`, `.plaintext` and `.starttls_opportunistic` fail closed before connecting; use implicit TLS or `.starttls_required`.
- Consumers are responsible for managing credentials, disabling `allow_insecure_auth` unless intended, validating/sanitizing HTML and attachment content from untrusted input, configuring timeouts/size limits, and enforcing SMTP relay policy for their environment.

## License

MIT — see [LICENSE](LICENSE).
