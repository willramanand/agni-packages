# cord

Zero-friction CLI framework, `@meta`-driven typed argument parser, shell completion generator, and terminal TUI widget toolkit for Agni (`std::term`).

## Installation

From your project directory, install from the Agni registry.

```sh
agni add cord
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
cord = "0.10.0"
```

## Features

- **CLI Builder (`App` / `Command` / `Arg`)**: nested subcommands, global flags, clustered short flags (`-abc`, `-abp8080`, `-vvv`), long options (`--port 8080`, `--port=8080`), `--no-<flag>` negation, `--` end-of-options, positional & repeatable args, environment variable & default fallbacks, discrete `possible_vals`, typed `Matches` getters, and Levenshtein `"did you mean ...?"` suggestions.
- **Typed `@meta` Derive (`@cord::*`, `parse_args<T>` / `parse<T>`)**: reflect directly on any `struct` using `@Cli`, `@Flag`, `@Long`, `@Short`, `@Env`, `@Help`, `@Positional`, `@Values`, `@Default`, and `@Required`.
- **Auto-Help & Auto-Version**: `-h` / `--help`, `help <subcommand>`, and `-V` / `--version` with automatic `std::term` TTY/color detection (`NO_COLOR` / non-TTY plain fallback).
- **Shell Completions**: `generate_completions(&cmd, Shell::bash | .zsh | .fish | .powershell)`.
- **TUI Widgets (`std::term`)**: bounds-clipped `Buffer` with minimal ANSI cell-diff output (`render_diff_to` / `diff_to_string`), `Panel`, `Table`, `ProgressBar`, `Spinner`, and `SelectList`.

### Flag values

Both the builder and typed parser choose an explicit argument first, then a
nonempty environment value, then a configured default. Flags accept `true`,
`false`, `1`, `0`, and ASCII case-insensitive `yes` or `no`. An invalid
winning value returns `invalid_value`, even for a default. Replace any other
fallback spelling with one of these values. Use `get_bool` for the result. When converting a manually parsed option or positional argument to `bool` or `bool?`, `from_matches` applies the same grammar and reports `invalid_value` for unrecognized text.
String access now returns canonical `true` or `false` for all three sources.
Typed positional booleans use the same grammar. Boolean `possible_vals` and
`@cord::Values` restrict the parsed value, so a list containing `true`
accepts `yes` and rejects explicit negation.

## Quickstart (Builder API)

```agni
import cord::App;
import cord::Arg;
import cord::Command;
import std::io;
import std::string::StringView;

fn main() {
    let env_vals: StringView[3] = ["dev", "staging", "prod"];
    let serve = Command::new("serve")
        .about_text("Start the HTTP server")
        .arg(Arg::option("port").short_char('p').default_val("8080").help_text("Port to bind"))
        .arg(Arg::option("env").possible_vals(&env_vals[..]).default_val("dev"))
        .arg(Arg::positional("host").default_val("127.0.0.1"));

    let app = App::new("mysvc")
        .version_str("0.1.0")
        .about_text("Service manager")
        .arg(Arg::flag("verbose").short_char('v').repeatable().global_arg().help_text("Log verbosity"))
        .subcommand(move serve);

    match app.parse_argv() {
        ok(m) => {
            if let sub = m.subcommand() {
                if (sub.command_name() == "serve") {
                    let host = sub.get_string("host") ?? "127.0.0.1";
                    io::println("listening on {host}");
                }
            }
        },
        err(e) => {
            if (e.is_clean_exit()) {
                io::println(e.output.view());
            } else {
                io::println(e.description());
            }
        },
    }
}
```

## Typed `@meta` Derive

```agni
import cord;
import std::string::String;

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
    pub dry_run: bool;
}

fn main() {
    match cord::parse<DeployArgs>("deploy") {
        ok(args) => { /* use args.artifact, args.target, args.token, args.dry_run */ },
        err(e) => { /* handle e.is_clean_exit() or error */ },
    }
}
```

## Presence, repetitions and spelling ownership

`matches.contains("color")` reports a resolved value. `matches.occurrences("color")`
counts only mentions on the command line. A false environment value or default
gives `true` and `0`. An explicit `--no-color` gives `true` and `1`. A cluster
`-vvv` counts three times. A global option keeps its count across subcommands.

A typed `ArrayList<String>` starts empty on omission. A nonempty `@cord::Env`
value wins over `@cord::Default`. Each fallback supplies one item, so `a|b`
remains one string and a configured empty string remains one empty item.
An empty environment variable is unset. Explicit entries replace the entire
fallback in command-line order, including an empty entry like `--tag=`.
Each parse owns a fresh list. Native field initializers must be constant, which
currently excludes `ArrayList<String>::new()` and nonempty list builders.

A child deliberately overrides a global by declaring the **same internal ID**.
For example, a root `Arg::flag("color").global_arg()` can become a local
`Arg::flag("color").long_name("local-color")` on a child. The root's `--color`
then applies before that child only. Sibling scopes may reuse spellings.
Two effective arguments claiming the same long, short or generated negative
spelling fail with `invalid_usage` naming both IDs. To assign `--no-color`
its own meaning, use `Arg::flag("color").no_negate()` alongside
`Arg::flag("literal").long_name("no-color")`.

## Shell Completions

`Command::render_help`, `cord::render_help` and `generate_completions` now
return `String fails CordError`. Use `try` in a function that propagates
`CordError` or handle the result with `match`. Help validates the requested
scope. Completion generation checks every command in the tree before emitting
the script.

```agni
import cord::Shell;
import cord::generate_completions;

let bash_script = try generate_completions(&app, Shell::bash);
let zsh_script = try generate_completions(&app, Shell::zsh);
let fish_script = try generate_completions(&app, Shell::fish);
let ps_script = try generate_completions(&app, Shell::powershell);
```

## TUI Widgets (`std::term`)

```agni
import cord::Alignment;
import cord::BorderStyle;
import cord::Buffer;
import cord::Panel;
import cord::ProgressBar;
import cord::Rect;
import cord::Table;
import std::string::StringView;

var prev = Buffer::new(40, 10);
var next = Buffer::new(40, 10);

let panel = Panel::new().with_title("Status").with_border(BorderStyle::rounded);
let area = Rect::new(0, 0, 40, 8);
panel.render(&mut next, area);

let headers: StringView[2] = ["Service", "Status"];
var table = Table::new(&headers[..]).with_selected_row(0);
let row: StringView[2] = ["api", "healthy"];
table.add_row(&row[..]);
table.render(&mut next, panel.inner_rect(area));

var pb = ProgressBar::new(100).with_label("Sync");
pb.advance(60);
pb.render(&mut next, Rect::new(0, 8, 40, 1));

let ansi_patch = next.diff_to_string(&prev, cord::should_color());
```

### Post-Quantum CLI Policy Flags

`cord` keeps zero cryptographic dependencies. CLI commands can parse typed policy flags (`--tls-kex`, `--tls-peer-sig`) using standard `FlagSpec` choices and validate allowed values without pulling in any crypto archive.

