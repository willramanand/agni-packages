# `weft_cli`

Standalone developer CLI for Weft.

`agni 0.19.0` does not provide `agni new --template`, `agni run --watch`, or `agni <plugin>` subcommand delegation (confirmed in Wave 0 baseline `env_info.txt`), so Weft ships `weft_cli` as a package-owned executable.

## Commands

| Command | Status | Exit Codes |
| --- | --- | --- |
| `weft_cli new <dir>` | Implemented (atomic starter creation) | `0` ok, `2` error |
| `weft_cli openapi --output <out> --input <in>` | Implemented (JSON validate + atomic replace) | `0` ok, `1` invalid JSON, `2` I/O/usage |
| `weft_cli openapi --check <want> --input <got>` | Implemented (byte equality check) | `0` match, `1` drift, `2` I/O/usage |
| `weft_cli routes [--json]` | Scaffolded (awaits Wave 3 W12 metadata-only inspection harness) | `2` until wired |
| `weft_cli openapi --diff <prev.json>` | Scaffolded (awaits Wave 3 W06 `openapi_diff`) | `2` until wired |
| `weft_cli client --input <api.json> --output-dir <dir>` | Scaffolded (awaits Wave 4 W13 codegen) | `2` until wired |
| `weft_cli watch [--dir <dir>]` | Scaffolded (awaits Wave 3 W12 watch supervisor) | `2` until wired |

Machine output goes to `stdout`; human diagnostics go to `stderr`.
