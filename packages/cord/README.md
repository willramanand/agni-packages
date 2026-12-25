# cord

CLI argument builder, `@meta`-driven typed struct parser, shell completion generator, and `std::term` TUI widgets for Agni.

## Install

```sh
agni add cord
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
cord = "0.10.1"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import cord::App;
import cord::Arg;
import cord::Command;
import cord::CordError;
import std::io;
import std::string::StringView;

fn handle_error(e: CordError): i32 {
    if (e.is_clean_exit()) {
        discard io::println(e.output.view());
        return 0;
    }
    discard io::eprintln(e.description());
    return e.exit_code;
}

fn main(): i32 {
    let env_vals: StringView[3] = ["dev", "staging", "prod"];
    let serve = Command::new("serve")
        .about_text("Start the HTTP server")
        .arg(Arg::option("port").short_char('p').default_val("8080").help_text("Port to bind"))
        .arg(Arg::option("env").possible_vals(&env_vals[..]).default_val("dev"))
        .arg(Arg::positional("host").default_val("127.0.0.1"));

    let app = App::new("mysvc")
        .version_str("0.1.0")
        .about_text("Service manager")
        .arg(Arg::flag("verbose").short_char('v').repeatable().global_arg())
        .subcommand(move serve);

    let m = match app.parse_argv() {
        ok(matches) => move matches,
        err(e) => {
            return handle_error(move e);
        },
    };
    let sub = if let s = m.subcommand() { s } else { return 0; };
    if (sub.command_name() == "serve") {
        let host = sub.get_string("host") ?? "127.0.0.1";
        let port = sub.get_string("port") ?? "8080";
        discard io::println($"listening on {host}:{port}");
    }
    return 0;
}
```

## Features

- **CLI builder (`App` / `Command` / `Arg`)**: nested subcommands, global flags, clustered short flags (`-abc`, `-abp8080`, `-vvv`), long options (`--port 8080`, `--port=8080`), `--no-<flag>` negation, `--` end-of-options, repeatable args, env/default fallbacks, `possible_vals`, typed `Matches` getters, and Levenshtein suggestions.
- **Typed `@meta` parsing (`@cord::*`, `parse` / `parse_args`)**: annotate structs with `@Cli`, `@Flag`, `@Long`, `@Short`, `@Env`, `@Help`, `@Positional`, `@Values`, `@Default`, and `@Required`.
- **Auto-help & version**: `-h` / `--help`, `help <subcommand>`, and `-V` / `--version` with `std::term` color detection (`NO_COLOR` / non-TTY fallback).
- **Shell completions**: `generate_completions(&cmd, Shell::bash | .zsh | .fish | .powershell)`.
- **TUI widgets**: clipped `Buffer` with ANSI cell-diff output (`diff_to_string`), `Panel`, `Table`, `ProgressBar`, `Spinner`, and `SelectList`.

## Common Patterns

### Typed `@meta` Struct

Matches [examples/meta_cli.agni](examples/meta_cli.agni):

```agni
@cord::Cli { name: "deploy", version: "1.0.0", about: "Deploy release artifacts" }
struct DeployArgs {
    @cord::Positional
    @cord::Help { text: "Artifact archive path" }
    pub artifact: String;

    @cord::Values { list: "dev|staging|prod" }
    @cord::Default { value: "staging" }
    @cord::Short { ch: 'e' }
    pub target: String;

    @cord::Env { name: "DEPLOY_TOKEN" }
    pub token: String?;

    @cord::Flag
    @cord::Short { ch: 'n' }
    pub dry_run: bool = false;
}
```

### Shell Completions & Help Rendering

`Command::render_help`, `cord::render_help`, and `generate_completions` return `String fails CordError`:

```agni
import cord::Shell;
import cord::generate_completions;

let bash_script = try generate_completions(&app, Shell::bash);
let zsh_script = try generate_completions(&app, Shell::zsh);
let fish_script = try generate_completions(&app, Shell::fish);
let ps_script = try generate_completions(&app, Shell::powershell);
```

### Flag Resolution & Spelling Rules

- Precedence: explicit CLI argument > nonempty env var > configured default.
- Boolean grammar: `true`, `false`, `1`, `0`, and ASCII case-insensitive `yes`/`no`. Any other winning value returns `invalid_value`.
- `matches.contains(id)` reports whether a value resolved; `matches.occurrences(id)` counts CLI mentions only (including `--no-<flag>` and `-vvv`).
- Typed `ArrayList<String>` fields start empty on omission; a nonempty env var or default supplies one item, and explicit CLI entries replace the fallback in order.
- A child command overrides a global by declaring the same internal ID. Conflicting effective spellings fail with `invalid_usage`. Use `.no_negate()` to claim `--no-<flag>` separately.

## Scope & Caller Responsibilities

`cord` parses command-line tokens, environment fallbacks, and renders terminal output without cryptographic dependencies. Callers are responsible for validating parsed values against domain rules (paths, ports, URLs, permissions), treating CLI flags and env vars as untrusted input, avoiding sensitive secrets in command-line arguments where process lists expose them, and handling `CordError` cleanly.

## License

MIT — see [LICENSE](LICENSE).
