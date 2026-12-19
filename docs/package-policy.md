# Package policy

Each first-party Agni project keeps `agni-lint.toml` beside its own `agni.toml`. A single file at the repository root cannot govern the independent projects in this checkout. Each file starts with the same setting.

```toml
profile = "first-party"
```

The first-party profile inherits strict build and formatting checks. It treats unused explicit imports (`import.unused`), needless discards (`discard.needless`) and redundant return moves (`move.redundant-return`) as errors. The optional direct-recursion and explicit-unsafe-block restrictions are off. Redundant conversions, unused private declarations and unexplained error discards warn. The 17 idiom checks inherit the pinned compiler’s default levels. Literal boolean conditions in if statements and simple identical return branches are errors. The remaining seven first-party checks provide review guidance for scalar locals, borrows, boolean parameters, list reservations and string clones. The common policy permits no project-specific rule overrides. Mandatory compiler checks always apply.

Generated files have one additional setting. The QUIC project declares its vendor binding in `packages/quic/agni-lint.toml`.

```toml
profile = "first-party"
generated = ["src/vendor/ngtcp2.agni"]
```

The [reviewed inventory](../scripts/package_policy.toml) lists all 22 generated paths across seven projects. The formatter check leaves them to their generators. They remain in the project graph for linting. The inventory rejects unknown paths, duplicates, wrong owners and missing generator headers. Changing a generator or its outputs still requires its own reproducibility checks.

## Run the checks

Use Python 3.11 or newer at the checkout root. The static CI job runs these checks alongside the release and lock checks.

```sh
python -IB scripts/test_package_policy.py
python -IB scripts/check_package_policy.py --inventory
```

For the full check, use a policy-aware Agni executable and a native Veyl SDK. The SDK must contain its matching compiler version marker, UIX SDK 2 interface, host CLI, runtime and Agni bindings. Install it under `veyl-sdk` beside the compiler's `bin` directory or set `AGNI_VEYL_SDK` to its absolute path. The settings and system monitor examples require the native SDK phase.

```sh
python -IB scripts/check_package_policy.py --agni /absolute/path/to/agni
```

During a local migration, append `--working-tree` to either check to include pending policy files. The check reports these files and still requires identical content and complete coverage. Stage new manifests and sources before checking. CI requires tracked policy files.

The full command performs three checks in order.

1. Run `agni lint --policy --json` inside every project and verify the effective owner, profile, build checks, formatter defaults and rule levels. Inspect each listed generated source by name as well.
2. Run `agni fmt --check --format json @LIST` on all authored package sources, including test fixtures. Match the reported paths to the requested list. A nested formatter override, missing result or proposed edit fails the check.
3. Run `agni lint --test --offline --locked --no-daemon -j 1 --format json` inside each project. The Seam notes example intentionally has no committed lock, so the check prepares its lock with `agni fetch --offline` in a disposable copy of the tracked packages. Check the Windows-only Veyl GPU benchmark with `--target windows-x64`. Use the native target elsewhere. Require a successful compiler report for the package and every direct `tests/*.agni` program.

The 50 projects have 197 direct test programs. The check covers the entry graph and its unit-test declarations, plus these programs on the selected target. It does not execute tests, inspect every target branch or treat nested rejection fixtures and standalone helper files as independent lint entry points. The formatter inventory covers all tracked package sources apart from the 22 generated paths. The two SQL runtime benchmark sources under `benchmarks/sql_runtime` have no package manifest and are reported separately.

## Reproduce the Linux resolver check

The resolver builds the pinned compiler and stages its verified AWS-LC archives for the Veyl CLI's SHA-2 dependency. The [workflow](../.github/workflows/publish.yml) uses the pinned LLVM tools and the Agni repository's `scripts/vendor_c.py`. An installed compiler with the same native libraries also works. Use CMake 3.21 or newer and GNU tar. The SDK producer requires a new output path and builds the native CLI and runtime offline from this checkout.

```sh
set -euo pipefail
export AGNI_BIN=/absolute/path/to/agni
work=$(mktemp -d)
export AGNI_HOME="$work/home" AGNI_PACKAGES_DIR="$PWD/packages"
cmake -DAGNI="$AGNI_BIN" -DOUTPUT="$work/sdk" -P packages/veyl/tools/sdk/build.cmake
export AGNI_VEYL_SDK="$work/sdk/work/veyl-sdk"
(cd "$AGNI_VEYL_SDK" && sha256sum --check --strict --quiet SHA256SUMS)
python -IB scripts/check_package_policy.py --agni "$AGNI_BIN"
python -IB scripts/check_package_docs.py --agni "$AGNI_BIN"
```

The documentation check builds a temporary site for every public package, including both Rhift bindings. It requires the landing page, item index and search data, checks unique HTML IDs and follows local links to their destination pages and anchors. It makes no external requests.

The full check runs on pull requests and pushes even when no release is scheduled. If version selection changes the tree, the resolver builds the SDK and checks that selected tree before preparing publication artifacts. SDK production, checksum, compiler and coverage failures block the job. CI also rejects any tracked modifications or additional unignored package files, including changed generated sources and new lockfiles.

## Source review

Read the [first-party migration guide](first-party-migrations.md) before updating callers of the affected APIs.

Run the pinned compiler checkout’s audit from this repository. Stage new sources first so the Git inventory includes them.

```sh
python -IB ../agni/scripts/audit_first_party.py --scope packages --enforce --limits scripts/first_party_limits.json --json "quality-packages.json"
```

CI saves the complete inventory, including inactive platform code. Any undocumented public declaration, missing safety justification or unexplained empty error arm detected by the source scanner blocks the resolver. Review apparent enums, duplicates and expensive loops at their call sites before refactoring. Keep the effective rule list synchronized with the pinned compiler.

The [review limits](../scripts/first_party_limits.json) cap each structural finding count and, for size measures, the sum and largest observation. Unlisted metrics start at zero. Review the full report for movement within those totals. Lower the limits as issues are resolved. Explain any proposed increase alongside the affected code.

The resolver checks every project and test compiler report. It deduplicates the same source location across reports for that project and checks each file and diagnostic code separately. Only reviewed numeric conversions (W0925) and independent collection allocations (W0967) have nonzero limits. All diagnostics remain visible to the compiler. New files begin with no allowance. The Linux job also runs the headless AT-SPI and Wayland ABI tests against the matching SDK.

The resolver renders all public documentation and checks relative links, anchors and page identity. Pass `--warnings PATH` to `scripts/check_package_docs.py` to save the package compiler warnings. The `package-doc-warnings` artifact counts each source location and message once, including field documentation and `@fails` coverage. Any package documentation warning fails the resolver after the report is written. The source audit runs independently.

## Review and release

Update the inventory together with any new or removed project, direct program count, target exception or generated path. Review the diff alongside the related sources. The static check cannot certify a lint or formatting pass. Keep the compiler pin on a published revision that supports `lint --policy --json`. Require both static and resolver checks, including the independent lock and target checks.

The publisher removes `agni-lint.toml` at every depth, including nested examples and bindings. A policy-only edit does not schedule a package version bump. Consumers select their own policy. To restore a previous standard, revert the corresponding policy and inventory changes together and run both checks again. Policy edits alone require no lock refresh.
