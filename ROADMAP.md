# Agni ecosystem roadmap (std gaps + first-party packages)

The [Agni API implementation roadmap](https://github.com/willramanand/agni/blob/main/docs/architecture/agni-api-cleanup-roadmap.md) coordinates library and first-party package changes. Use its work IDs for regressions, migrations and verification.

## First-party API and source review

See the [source migration guide](docs/first-party-migrations.md) for the affected calls in Rhift, Spool, Veyl, Seam, Weft and SQL ODBC. The [policy checks](docs/package-policy.md) cover profile discovery, formatting, lint and the repository-wide comparison. Compiler checks use the pinned source revision. Registry publication and version selection remain separate.

## Project policy and formatting

- [x] P1. Inventory all 50 tracked first-party manifests, including examples, tools and native bindings. Require the same first-party profile beside each manifest. Review generated formatter inputs by exact path.
- [x] P2. Check the inventory in package CI. Keep local lint settings out of registry archives and release decisions. Verify that adding policy files alone preserves archive bytes.
- [x] P3. Provide a [full local check](docs/package-policy.md) with a policy-aware Agni binary. Verify the effective settings, check formatting without rewriting files and lint every project with its tests.
- [x] P4. Build a matching Linux Veyl SDK from the selected package sources. Require the full check in the resolver job before publishing. Keep the existing lock and platform checks.
- [x] P5. Pin the policy-aware compiler for the native Linux SDK and full resolver check.
- [ ] P6. Verify the selected release tree on Linux before publishing.

Gap scan 2026-12-08 against Go / .NET standard libraries plus ecosystem. Rule: **std** gets unopinionated building blocks
(batteries included, no forced route); **packages** get app-shaping frameworks, big protocol clients, codegen stacks.
Per-package detail lives in `packages/<name>/ROADMAP.md`. Each item needs a design doc before it is built.

Verified absent in std (grep 2026-12-08): time zones, general cancellation context, public x509, archive (tar/zip),
csv / xml / toml / yaml, websocket, big integers, templating, terminal API, metrics / tracing, smtp, jwt / oauth,
protobuf / msgpack / cbor. `Uuid` + `Decimal` exist only inside `std::sql::types`. Toolchain: local-path deps only, no
registry (`cairn/docs/manual/02-toolchain.md:214`).

## L — language + compiler (active since 2026-12-11)

Start with the [language handoff](https://github.com/willramanand/crux/blob/main/docs/architecture/language-handoff.md)
for phase goals, decision boundaries and exit checks. Each checkbox below has the same ID as its detailed
roadmap row. The initial review publication is outside the eight phase counts.

- [x] Publish the seven review documents and eight evidence notes in cairn `23ef6691c`. The review builds
      on the external assessment of `16a3fbaf5`. See `cairn/docs/architecture/language-review-summary.md`,
      `language-simplification-roadmap.md` for task details and gates, and `language-decision-ledger.md` for decisions.
      Probe and appendix IDs refer to the eight notes in `cairn/docs/architecture/lang-review/`.

**Approved direction.** Use one C++ frontend, support breaking changes with migration guidance, keep one
async HTTP server in std and defer self-hosting. On 2026-12-12 the user approved soundness fixes first
(LD-008–010), narrow shared reborrows, moves of returned owned bindings and fields, contextual closure typing, package-local
receiver inference and effect replay with clean and warm builds in agreement. Borrowed generics and lending
callables are approved for prototyping. Follow the dated ledger for scope. Other proposed mechanisms,
diagnostic numbers and specification text still require review.

**Decision status.** All twelve decisions LD-030–041 were resolved on 2026-12-12. The checkboxes below
track implementation. Prototype, measurement and deferral decisions retain their stated limits.

**Order.** L-DX.2 shipped early under revised LD-031. Phase 1 is active. Finish structured
diagnostics (L3.3) before using compiler edits for automatic migrations (L11.2).
G2.7 (`feat/g2.7-p1-deferred-assert`), weft and the std gap sweep stay paused during the language phase.

**Review.** Run up to three builder lanes in separate worktrees. An independent reviewer checks each
change. A fresh verifier checks review fixes that touch networking, persistence, security or threading.
The lead decides open questions, merges by fast-forward and pushes.

**Checks.** Write a design note before multi-file changes. Show each regression on the old compiler,
then build and run affected tests. Update the manual, feature inventory and approved spec text together.
Apply G0.10 and L11 from the first break. Compare cold, warm and edited
outputs, diagnostics and reachable instances for every cache change. Run full Windows and Linux suites at
phase boundaries. Use matched quiet hosts for timings. Budget at most 1% added edit time on synthetic
Vortex for new inference or checking unless a task specifies another limit.

### Phase 0 — Correctness and baselines

**All 22 Phase 0 items are complete** at cairn
[`87ffbf68d`](https://github.com/willramanand/crux/commit/87ffbf68db1af5cc7dadad92185ea1c6c8692ddf).
See the [detailed roadmap](https://github.com/willramanand/crux/blob/main/docs/architecture/language-simplification-roadmap.md)
for design notes and the [migration guide](https://github.com/willramanand/crux/blob/main/docs/migration/language.md) for source changes.

The TLS test waits for server acceptance, the Unix socket test checks EOF after write shutdown
with both streams open, and the DNS test waits for UDP dispatch before timing cancellation.
Whether a Windows read can race with shutdown remains a separate question.

At [`cfa524890`](https://github.com/willramanand/crux/actions/runs/49005577683), both hosted Linux jobs passed.
Full CTest runs excluded the `debugger-ext` and `perf-target` labels. Both hosts skipped
`editor-grammars` and `perf-gate-timed`. Windows passed 203 tests with zero failures in 2,822.65 s.
Ubuntu passed 197 tests with one failure in 2,854.18 s. A 1.62-second clock correction on WSL
exposed a fixed sleep in the library cache test. The unchanged test passed three isolated reruns
and the full `project-tool-1` shard passed on retry. Only `tests/test_project.py` changed in
`87ffbf68d`. The test now waits for the archive to reach the required age. All three
`project-tool` shards and `work-dirs` passed on Windows in 185.76 s and on Ubuntu in 56.20 s.

- [x] L0.4 Retired the Agni frontend, bootstrap, `--frontend` and comparison tools in cairn `8747b17a8`.
      Verified archive tag `frontend-cx-final` at `16a3fbaf5`. The original 550 cases matched.
      Of 841 additional package and Vortex files, 18 exposed stale `closure_outer` names. Parser fix and
      regression shipped in `6258f654e`. C++ syntax and receiver tests (L-OWN.2) cover two-phase autoref, view-only loans,
      E0202 on overlap, the pg `conn.agni` call, cross-module views and edits that widen or narrow a callee's view.
      Clean Release builds of `cruxc` and `crux` took 77.18 s before and 36.67 s after (one sample each).
      Windows CTest recorded 171 passes, 26 failures and 2 skips. Every failure reproduced on the baseline
      or passed on retry.
- [x] L0.4a Frontend follow-up. Cairn `3aa975caf` covers temporary shared borrows, `char` equality and ordering,
      and closure scope in sealed methods from `aff30bc0b`. The parser test passed. All three focused
      cases passed on both fast and LLVM backends.
- [x] L0.1 Windows Release at cairn `888abafd9` passed 200 tests with zero failures. Only `editor-grammars`
      and `perf-gate-timed` skipped. Both df5b shards and `doc-examples-std` passed. Baseline fixes include
      deterministic debug outputs (`56b7f15e7`) and the SMTP aggregate `match` return correction (`aa3462387`).
- [x] L0.1a Windows follow-up. Windows Release at `4007a0887` passed 203 tests in 2,711.58 s with zero failures
      and two skips. The run included `bench-builds` after the cleanup fix (`ae11a674c`) and HTTP
      shutdown after the readiness fix (`2978543d4`). Windows Release at `3bf981d8c` and `ed14cdf4b`
      also passed 203 tests each with zero failures and two skips.
- [x] L0.2 Native Linux at `961fa087e` passed 198 tests with zero failures. Only `editor-grammars` and
      `perf-gate-timed` skipped. Linux stages eleven vendors offline with platform-specific SQLite
      imports and Linux c-ares configuration.
- [x] L0.3 Each push builds Linux x64 Release and runs Fast on Clang 23.1.6 and 23.1.7. Both passed
      at [`448385111`](https://github.com/willramanand/crux/actions/runs/48969460891) and
      [`ad5d0efea`](https://github.com/willramanand/crux/actions/runs/48972791712). Both exposed SQL
      failures at [`27862a816`](https://github.com/willramanand/crux/actions/runs/48975371436).
      After fixes `6397d308d` and `4007a0887`, both versions passed at
      [`317aa0c70`](https://github.com/willramanand/crux/actions/runs/48980956421) and
      [`90106e600`](https://github.com/willramanand/crux/actions/runs/48982594368). Both passed again
      at [`43455a6f0`](https://github.com/willramanand/crux/actions/runs/48997609625) after
      `a6891d999` restored the E0102 link to Conversions. Add macOS later.
- [x] L1.1 Cairn `233be4ff5` covers the 378 previously missed Windows build inputs. Ninja audits check
      both tools against the build graph and dependency records. Compiler edits changed the ID and a std
      comment left it unchanged. Through `2db395c74` the driver verifies the selected compiler and the
      daemon rejects requests from another build. Targeted Windows Release and Linux Debug tests passed
      for matching pairs and equal-size, equal-timestamp swaps at the same path, including a forced
      shared socket. Separate quiet Windows trials at `90106e600` took 73.448 s for a clean build,
      7.020 s for one source edit and 0.055 s unchanged. See `docs/architecture/build-identity.md`
      in cairn `9615599fa`.
- [x] L1.3 Cairn `8d34b17e7` made the diagnostic registry authoritative. Lint, code splits and fixtures
      through `05fae0052` distinguish generic admission, builtin arity, ambiguous borrow origins, unsupported
      partial moves and formatter refusals. The scan fell from 62 internal references to zero.
- [x] L10.0 Through `0942fa32c`, async operations derive Transfer and Share from signatures and check retained
      slots. E0863 covers invalid handoff and E0865 reports bad slots at suspension. `@task::no_share`
      preserves Transfer checks. Rhift `809023cf` marks five frame loops `@task::local`.
- [x] L10.0b Through `8e8acdc7e`, cancellation requires rollback for live linear values before polling
      and at each suspension. Tests check exactly one rollback and storage limits after frame layout.
- [x] L10.0b-list List cleanup through `f64dcaa6d` destroys initialized slots in place. Forced instance rechecking
      now passes for `ArrayList.drop_range_and_free`.
- [x] DF.4b Ordinary checking rejects abandoned `<linear T>` values in generic bodies (`98aae0a4e`).
- [x] L10.0b-result Hidden `Result` checks through `3a5f42aab` report E0301 at the offending `Holder<T>.finish` call.
      See L3.7 for associated type projections.
- [x] L-OWN.1 (L3.4) Cairn `4c2ca1c68` includes generic scope and snapshot fixes. df5b and p07 pass.
      The probe snapshot grew 15.2%. Median wall time rose 1.41% in the first seven quiet parallel
      edit pairs. The next 21 pairs had a median wall time ratio of 0.9935.
      All 28 together met the 1% budget with median wall and CPU ratios of 0.9958 and 1.0015
      (`9615599fa`).
- [x] LC2 (part of L9.1) Declaration checks cover the reserved std root, literals, builtins, task
      and interface roles, reflection bounds and descriptors (`a494b880d`), ranges and flags
      (`848d49cd0`), `Bencher`, `Vec3A` and `Mat3` (`e970f8df0`), architecture and SIMD
      (`9c1f0809f`), reflection wrappers and fast math (`fc1ba0672`). Tests cover untrusted
      lookalikes, aliases, re-exports and snapshot parity. LC5 and LC7 cover the remaining
      contract and library checks.
- [x] LC1a Cairn `c8f442d79` visits each shared marker obligation once per query. Depth-24 p06 dropped
      from 6.36 CPU seconds to under 0.3. Verdicts matched on 193 inputs and both std targets.
- [x] L10.11a The reactor timer heap through `4932f0084` preserves Windows wakes during mixed waits.
      Focused Windows and Linux tests completed 1,000 concurrent deadlines and 10,000 sleeps.
      Raw Windows wait handles remain capped. Custom reactors need `register_timer` and `waker`.
- [x] L3.7 (includes L-DX.5) Earlier fixes covered terminating matches, s09, lookup and s19. New fixes
      cover callable `fails`, `own` type arguments, closure results and E0414 through `6e83b5346`,
      wildcard matches and nested cleanup through `a7c75b8cd`, and forced `iter::count` and
      `PgConn.copy_in` loan checks through `053946363`. The checker follows projected results
      through nested wrappers (`3bf981d8c`). Nested associated types now resolve for `null`
      in normal and forced builds (`99daae13f`). Diagnostics through `119c5bbdd` explain deferred
      field loans and identify a single callback whose inferred `void` result would occupy a field in
      the returned struct. Typed SQL decoders reject hidden fields with E0835 (`2c20516f7`).
      Imported constants can receive method calls (V-024, `e52dec6f8`). Shared references to
      borrowed records keep their loans across generic wrappers (`b5d1e9a68`). The s26 regression
      passes with explicit `&*` reborrows. Its original variant still needs L-DX.1. Direct calls
      through `&&I` work (`43455a6f0`). Tests cover target-specific ABI imports and E0611 for
      conflicting `bind` declarations (`3246ccd95`). Nested generic bodies and composite fields
      reject `void` storage with E0102 in normal and forced checks, builds and warm imports
      (`7aae9c7b4`). The checker identifies the callback by its result slot. In s06, `ops::Order`
      supplies `Eq<Self>`. Each conditional specialization checks its own equality operands
      after substitution (`e99359f8d`). Snapshot v13 stores each conformance with its conditions
      and rejects v12. Changes to a public operand invalidate callers.
- [x] L6.3 Cairn `b7fa908a1` selects ABI imports by target, checks interface `@fails` tags and documents
      public APIs without changing visibility. `doc-examples-std` passed natively on Windows `888abafd9`
      and Linux `993d1b926`.
- [x] L3.5 Cairn `0390834d3` sets the SysV variadic register count. All 73 cold phase6a units used fast_x64
      on Linux without loading LLVM.
- [x] L-DX.10 Cairn `f71f36773` added 27 scenarios and 22 variants. Keep all 49 fixtures and update exit
      and diagnostic expectations with each fix. s09 now lowers on both backends and s19 accepts a
      handled fallible task.
- [x] L4.1 Object counters through `74cc9e17a` distinguish reused bytes, digest hits and streamed bytes.
      One-body 10k edits had 20 hits and zero streamed bytes on both hosts. Summary metrics through
      `7ce0eabbe` explain the first blocking effect in `--explain-cache` and cover all seven A6 probes.
      Counters through `19354c40d` split checked bodies, borrow runs, requested and new instances,
      and partition keys by std and user code. Cairn `9615599fa` records quiet Windows and Linux
      baselines for development and resident profiles on 1,500 synthetic Vortex modules.
      Adding a specialization raised the instance count from 5,825 to 5,826. Restoring the source
      returned it to 5,825. This edit and the one-body edit each required about 98% of cold borrow work.

### Phase 1 — Contracts, capabilities and migration

The full Ubuntu Release run at `5e467e721` passed 203 tests with two
skips. Windows Release at `134ee0b30` passed 207 with two skips and one
failure. Both skipped `editor-grammars` and `perf-gate-timed`. The Windows
reactor test in `conformance-2` returned 45 instead of 44. After the
test fix at `b08bb5cee`, Windows passed 11 targeted tests at `4cd9dd800`,
including the failed shard. Both [hosted Linux Fast jobs](https://github.com/willramanand/crux/actions/runs/49033410288)
passed at `d34ae592e`. The Windows suite at `dfcd50a04` passed
`conformance-2` and is still running. Cairn `be9f323e6` passed 22 smoke
tests and the performance gate before publication. [Hosted Linux Fast](https://github.com/willramanand/crux/actions/runs/49038810862)
passed on Clang 23.1.6 and 23.1.7 at that revision. Repeat the full
suites after integration.

- [x] L6.7 Cairn `da9038380` evaluates implicit returns and the rejected last-use proposal.
      The [Windows F4 trial](https://github.com/willramanand/crux/blob/main/docs/architecture/inference-principle-evaluation.md)
      at `917ea7839` matched work counts and met the 5% borrow-heavy time budget. Contention and spread left
      the 1% edit budget unresolved. Repeat the paired edits on a quiet host. After user approval, add the
      Complexity and Inference Principle, criteria F1–F8 and the Inference-Publication Rule to
      the spec.
- [ ] L11.1 The [migration guide](https://github.com/willramanand/crux/blob/main/docs/migration/language.md)
      covers Phase 0 ownership and callback changes through `76359aa13` and capability schema 2.0
      through `3e7c965b4`. It also covers closure return origins and checks after calls with empty borrow
      sources. Through `43c61ddb9`, the checker distinguishes the selected field from a mutable sibling.
      Record each break with its ID, revision, reason, old and new examples,
      search patterns, rewrite, diagnostic and verification.
- [x] L3.3 Through cairn `dcb6ccf7b`, optional JSON 1.2 reports support compiler suggestions
      for consuming arguments. Editors can show loan origins and offer the suggested `move`
      for review. Both shared reborrow cases now pass. Ubuntu at `5e467e721` matched all 300 fast
      seeds. The slow model had 27 disagreements in 20,000 seeds, four imprecise and 23
      over-strict. Neither tier had an unsound acceptance.
      The [A7 replay](https://github.com/willramanand/crux/blob/main/docs/architecture/diagnostics-a7.md)
      passed `--require-complete` on Windows (`4cd9dd800`) and Ubuntu (`5e467e721`).
      Both `check` and `build` reported the same 17 errors across 16 programs. All 17 met the
      criteria. The p02 move needs review and leaves a separate error. Only the p14 import
      is mechanical. It still requires review because other modules can define the same name.
      Through `bd2f9c660`, rich output and explicit `--diagnostic-style=plain` show origins
      and advice. Editor hover and `agni explain` share tested examples for E0202, E0901
      and E0902. Windows review confirmed unchanged short output and JSON 1.1 on all 16
      programs. At `5e467e721`, editor actions for E0101, E0110, E0111 and E0412 use typed subjects
      from the checker. Through `7280c87c8`, E0301, E0830 and E0601 also use checker facts.
      Independent review applied 27 edits and rechecked each without errors, including
      `try` edits that preserve precedence. At `153726149` the
      [report comparison](https://github.com/willramanand/crux/blob/main/docs/architecture/structured-diagnostics.md#comparing-reports-across-commands)
      passed 39 cases across direct, cached, daemon and project commands. Editing and restoring
      an imported file also passed. The daemon served 328 requests. Examples reached all ten
      required codes and 36 of 113 named rules. At `bd7ca773f`, E0102 uses compiler facts
      and offers edits for review. All 66 edits across 36 token-boundary cases rechecked
      cleanly, as did 33 controls and 99 additional alternatives. A separate legacy run
      exposed two invalid returned borrows and a second mismatched operand after edits.
      Coverage is now 36 of 115 rules. Add comparisons for `result.constructor` and
      `type.mismatch`. Cover the remaining rules and producers. Verify JSON and editor
      actions per code.
- [x] L11.2 Use L3.3 fixes in `agni fix --migrate <id|all>`. Show a diff by default. Test every mechanical
      rewrite and point judgment calls to the guide.
- [ ] L11.3 Write `docs/migration/AGENT-BRIEF.md` with a self-contained checklist for pinning the toolchain,
      applying fixes in order, building, resolving remaining guide IDs, testing and reporting gaps. Try it on one package.
- [x] L6.2 Through cairn `113217fe9`, the manual runner checks marked limitations against
      `expect-error`. Corrections cover `i128`, `ArrayList` transfer, return origins, defaults,
      destructors, README support claims, stage tables and encoding. Windows passed all 34 new
      examples. Ubuntu passed 508 of 515 examples with seven existing exclusions. A chapter 12
      link broke the hosted site build at `3e7c965b4`. After the fix the site passed locally
      on Windows and Ubuntu.
- [x] L2.3 (L6.1) Cairn `4e752f1ad` and `405cd3e72` use [features.toml](https://github.com/willramanand/crux/blob/main/features.toml)
      to map features to compiler stages, snapshots, LSP, diagnostics and tests. The inventory
      generates capability reports in schema 2.0 and the README and spec tables. Edition, compiler
      version, target, minimum version and status are distinct. `gen fn` remains experimental
      (LD-030). Windows and Ubuntu each passed 110 positive cases and 77 exact diagnostic checks.
- [x] L6.5 At cairn `da4baaec1`, the [decision index](https://github.com/willramanand/crux/blob/main/docs/ledger.md)
      resolves all 1,120 cited IDs among 1,123 entries. The [history](https://github.com/willramanand/crux/blob/main/docs/history.md)
      pins 62 original documents. All 80 architecture documents state their status and review
      revision. Offline Fast tests found no broken Markdown links or unresolved decisions.
- [x] L6.6 Standardize user-facing names on Agni across binaries, environment, cache paths, schemas and
      messages. Document prior aliases and test output.
- [x] LC1 Copy and cleanup share storage rules at `880ca36bd`. At `a45eba9c5` the
      [signature solver](https://github.com/willramanand/crux/blob/main/docs/architecture/capability-derivation.md#settling-signatures)
      settles nominal traits by strongly connected component. In isolation the solver
      matched all 682 Windows Release reports. The integrated revision preserved all 682
      verdicts. One JSON 1.2 report gained the intended E0830 safety information. All 28
      focused reports matched. Five CTests and 24 compiler, editor and project tests passed.
      At `23763f138` the checker also settles instances created in bodies. This corrects a
      false Copy decision and a missed destructor call. All 16 failing cases now pass.
      Before rebase the isolated patch matched all 682 reports. Eight integrated Release
      CTests passed. Recheck recursive Copy bounds and nested arrays in signatures after
      traits settle. Finish structural proofs and generic formulas. Serialize capabilities
      and compare hydrated results with clean builds.
      Require unchanged verdicts and linear work on p06.
- [x] LC3 Add `impl not X` and diagnose redundant unsafe assertions. Migrate phantom fields, correct MySql
      safety docs and show explicit opt-outs in E0863.
- [x] LC4a After LC3, audit unsafe containers, erased owners and handoffs for escapes, drop order, affinity
      and bounds. Require negative and positive owner tests and exact drop counts before L-OWN.5/6 or L-DX.6.
- [x] LC6 Publish Copy and Plain only through checked opt-in assertions (LD-041). Keep private inference,
      allow conditional generic assertions and reject unsafe overrides. Test private field changes and
      declaration errors. Preview migration changes to avoid publishing accidental guarantees.
- [x] L7.12 Consolidate `pub(std)` into `pub(pkg)`, move inline hints to `@codegen`, free unused reserved
      words and resolve intrinsic language items without imports. Test each migration.

### Phase 2 — Ownership and borrowing

- [x] L-OWN.3 (L3.1) Reborrow mutable places through mutable fields. Keep E0202 on overlap and remove
      workarounds including weft `WsSession`.
- [x] L-OWN.4 (L3.2) Keep temporary owners alive through the full expression, including rvalue field access.
      Test destructor order. Reject escaping views with E0902 and suggest binding the owner.
- [x] L-DX.1 Permit `&mut T` to reborrow as `&T` only at known non-generic expected types. Reject writes during the loan.
- [x] L-DX.2 Cairn `343007053` implemented revised LD-031 (2026-12-12) early. Returning a
      noncopyable owned local, by-value parameter or owned field, including a field of by-value
      `self`, moves it implicitly wherever the explicit move is legal. Arrow results, built-in `ok` and `err`
      payloads and selected `if` and `match` values follow the same rule. Explicit moves remain
      valid. Ordinary call arguments keep their usual checks. All 49 checks across 27 scenarios passed.
      The borrow checker comparison found no unexpected differences across 831
      programs. Both Linux jobs passed at
      [`ed14cdf4b`](https://github.com/willramanand/crux/actions/runs/48989856034).
- [x] L-OWN.5 After L-OWN.1 and LC4a, infer borrowing per instance. Retain `ref` on public types with
      literal loans, test escapes and merge duplicate reader types.
- [x] L-OWN.6 After LC4a and L-OWN.5, prototype borrowed generic arguments with `Owned` at escapes
      (LD-017). Prove loans cannot escape and limit additional L4.1 Vortex borrow work to 5%.
      Changing the default or retiring `<ref T>` and `ref type` requires separate approval.
- [x] L-OWN.7 Lint and fix redundant `from` clauses before inferring the union of borrowed inputs.
      Test narrower explicit origins and caller diagnostics.
- [x] L-DX.7 Make exclusive iteration yield mutable loans and add iterator defaults after L-OWN.6.
- [x] L-DX.8 Resolve methods through the receiver's defining module after L7.12. Test ambiguity.
- [x] L7.2 Limit `Deref` and `DerefMut` to receivers and fields. Own methods win. Lint shadowing, show
      steps in hover and never acquire a lock implicitly.

### Phase 3 — Incremental checking and builds

A private edit in synthetic Vortex repeated 98.1% of cold borrow work. First halve edit time and borrow work,
then target subsecond edits. Verify every step against clean builds on Vortex, classic and `incremental_fuzz`.

- [x] L4.2 Record and replay body effects including instance requests, supplied facts and registry writes.
      For each effect kind, compare clean and warm outputs, diagnostics and requested instances (LD-011).
      Reject corrupt records. Target at least 1,400 summarized units and at most 30% of cold borrow work.
- [x] L4.2b Cache partition and instance placement by unit effects. Cut partition time to 20% of baseline.
- [x] L4.3 After L4.2 and L-OWN.1, cache instance verdicts by template, substitution, layouts, implementations,
      constants and receiver/result dependencies. Verify progressively from simple generics to closures and async.
- [x] L4.4 Separate declaration, layout, exported loan and inline fingerprints. Recheck only affected callers.
- [x] L-OWN.8 (rest of L-OWN.2) After L4.4, separate automatic receiver loans from explicit loans.
      Infer views within packages. Require explicit external contracts for narrower views (LD-018).
      Test caller invalidation, package boundaries, fix-its, API diffs and hovers.
- [x] L4.5 Avoid rebuilding whole manifests and JSON on edits. On the million-line case, measure no-op
      bytes and peak memory with one worker, four workers and the default count.
- [x] L4.6 Trace the SQL UUID snapshot miss. Async support already shipped in v4 (`4a071d4a9`,
      `e866aef8b`, tests `c331e48d2`). Keep strict rejection of incomplete snapshots.
      Require warm hits for eligible SQL imports and identical diagnostics and behavior with snapshots off.
- [x] L4.7 Complete cross-package inlining A4–A7 before SQL split phase B. Preserve producer fingerprints
      and compare clean and edited builds for correctness and speed.
- [ ] L4.8 Profile optimized private edits (400 ms target) and linking on idle Windows, including 1,570
      objects. Compare full and no debug info on LLVM before changing defaults.
- [x] L4.9 Extend checked snapshots to packages after L4.2–4.4 and L-OWN.8. Validate each hydrated field.
- [x] L4.10 Parallelize body checking with `BodyResult`. Verify identical output at one and many workers under TSan.
- [x] L1.4 Generate `--emit-deps` from the no-op manifest after L1.1. Cover every opened input.
- [x] L0.4-daemon Daemon follow-up to L0.4. Restore warm parsed AST reuse lost with the retired codec. Measure reparsing
      first, then test a bounded C++ codec for complete round trips, invalidation and safe rejection of malformed data.

### Phase 4 — Callables and cleanup

- [x] L7.3 After L3.7, infer closure parameters from immediate context only. Without context, require
      typed parameters and infer the result from the expression (LD-032). Never infer from later calls
      or silently assume `void`. Test missing context, generic results and reordered calls.
- [x] L7.8 Proposed separately from closure typing. Infer captures from body moves and owning contexts.
      Reject mutation of inferred copies.
- [x] L7.4 Replace `erase_borrowed_once` with scoped `&mut FnOnce`. Test zero, one and two calls,
      caller cleanup and cross-thread scope limits.
- [x] L-DX.4 Support capture-free `own Fn` with a null environment and zero allocations.
- [x] L7.9 Support generic function values, generic C exports outside headers and `ffi::callback`. Verify the C ABI.
- [x] L7.10 Support `fails` in callable types, lint excess bounds and redundant `ref`, then update std call sites.
- [x] L7.7 Check and run `defer` at each exit. Reject escaping control flow and suspension. Test exit-time values.
- [x] L7.11 Restrict `consume self;` to the type's module. Skip only the outer drop, clean fields once
      and reject incomplete linear fields.
- [x] L-DX.3 Derive Eq, Hash and Order through opt-in `const for` defaults. Test missing field capabilities.
- [x] L-DX.6 After LC4a, test owned interface values and `std::any` downcasts for single drop and Transfer safety.
- [x] LD-035 (D4.6) Make `BufWriter` linear. On failure, `finish` must return the writer and unwritten tail.
      Provide explicit `abort`. Prevent implicit retries on error, cancellation or drop. Test short writes
      and flush failures. Document durability separately from completion.
- [x] L7.6 Teach callback lifetimes, allocation and dispatch. Back the design §8 cleanup matrix with traces.
      Show views, result origins, capabilities, captures, allocations and suspension lifetimes in LSP hovers.

### Phase 5 — Import cost and std consolidation

- [x] L5.0 Emit per-function COMDAT sections in fast_x64 and discard unused sections. Target a `Uuid.nil()`
      O0 executable under 250 KB with valid PDB lines and no bcrypt import.
- [x] L5.1a Import leaf modules inside std, split `crypto::kdf` and lint facade imports. Target at most
      25 modules for direct UUID use.
- [x] L5.1b Derive vendor demand from reachable calls and explicit initialization or link requirements.
      Bound `@link::library` names and counts. Verify pure re-exports need no archives and real calls still link.
- [x] L5.2 Index re-exports after L5.1a and the L4.6 SQL investigation. Keep SQL UUID imports within two
      modules of direct use and preserve coherence.
- [x] L5.3 Load declarations first and bodies only for reached std modules. A5 traced excess UUID lowering
      to transitive imports, whole-unit retention and shared code sections.
- [x] L5.4 Generate allocation, panic, blocking and thread contracts in docs and hover. Test `--check-conventions`.
      Document `new T` as explicit allocation and `T.new()` as a constructor call. Flag hidden allocation (LD-040).
- [x] L5.5 Align fallible, allocator, duration, iterator, error and encoder names. Test guide rewrites.
- [x] L7.1 Implement Eq, Order and Hash for `StringView` and equality with `String`. Remove duplicate helpers.
- [x] L7.5 Give `Result` sealed std methods and typed cause-preserving adapters including `map_err`.
      Keep `wraps` exact. LD-016 proposes avoiding an allocating `context(msg)`.
- [x] LD-033 After L1.1, add opt-in debug error-return traces. Test propagation. With tracing disabled,
      require the same generated code, storage and ABI as a trace-free build.
- [x] LD-034 Defer let-else until Result adapters ship. Compare nested match counts before and after L7.5.
      Require a diverging else branch and unchanged cleanup in any proposal.
- [x] LD-039 Defer borrowed errors. Require provenance proofs and negative escape tests across `try`,
      wrapping, temporaries and async suspension.
- [x] L5.6 After L7.1 and L7.5, unify streams, buffering and flushing. Remove duplicate cancellation,
      result, conversion and parsing helpers. Test round trips.
- [x] LC5 (rest of L9.1) After LC1 and LC2, replace name checks with sealed contracts for regions, fresh loans,
      `NoDrop`, stable storage, scope, foreign symbols and `Unique<T>`. Document each recognition site,
      implementation and positive and negative tests. Exercise user-defined pools and arena invariants.
- [x] L5.7 Keep HTTP and general primitives, including the SQL interface and pool, in std (LD-038).
      Coordinate with the SQL split and L5.1b to move database drivers including SQLite and ODBC, SMTP
      and policy helpers to first-party packages.
      Test migration and target coverage. Measure QUIC/H3 import and link costs after L5.1b before deciding placement.

### Phase 6 — Async and concurrency

Use cairn's `docs/architecture/async.md` (`901bb62d2`) with the revised order below. Phase 0 covers L10.0,
L10.0b and L10.11a. L10.6 splits into library helpers after L10.0 and borrowing children after frame pinning.
G5.1 follows L10 when std work resumes.

The Phase 6 sequence in the detailed roadmap guides scheduling. The Deps column, phase gates,
dated ledger and async safety requirements remain mandatory. Pinning and frame cleanup must
precede borrowing children. L10.7 needs L10.6a, L10.6b and L10.6c. L10.8 needs L7.7, L10.5 and L10.7.

- [x] L10.1 Diagnose unsupported async forms with E0901 and give recursion guidance.
- [x] L10.2 Park `block_on` by default. Offer explicit spin and custom parking. In the 500 ms p11 wait,
      require at most three polls and near-zero CPU time on the waiting thread. Record both measurements.
      Test stale wakes under ASan and freestanding linkage. Migrate rhift.
- [x] L10.3 In parallel with L10.2, migrate `task::Context` to `task::Cx` and split waker support.
- [x] L10.4 Track `pin` and `fixed` through moves, swaps, replacement, projections and cancellation.
      Audit std holders and safe slot spawning. Require a proof sketch and at least 25 cases covering both
      accepted programs and E0211 rejections.
- [x] L10.5 After pinning and L7.7, lift E0209. Guarantee frame drop order, test synchronous `defer` across
      suspension under ASan and measure the removal of async SQL locks and atomic wrappers.
- [x] L10.6a (L-DX.9) Add safe `join`, `join3`, `select` and `Either` after L10.0. Keep repeated borrowed
      `select` restricted until address stability and progress are proven across cancellation, loss and repoll
      (LD-036). Test the losing borrow and a repeatedly ready peer.
- [x] L10.6b After L10.5, add `async let` children within the frame. Test loan conflicts, drops at
      every state and allocation counts.
- [x] L10.6c After L10.5, add groups, operation paths and the local ready queue. Test cross-thread wakes under TSan.
- [x] L10.7 Propagate cancellation through `Cx.scope`, root and leaf operations, deadlines, shields and checkpoints.
      Trace cancellation before polling, at each suspension, after partial moves, during `try` and after completion.
- [x] L10.8 Shield `defer await` within an executor grace period. Test TLS close notification, synchronous
      fallback on abrupt drop or timeout, and exactly one release.
- [x] L10.9 Reject guards and thread-affine tokens across suspension with `@task::not_across_await` and E0923.
- [x] L10.10 Prototype lending Fn with operations tied to the borrowed environment and reject overlapping
      mutable calls. Test reuse after the loan ends. Consider AsyncFn only for demonstrated gaps (LD-037).
      Async interface methods, async closures, explicitly boxed recursion, async main and streams remain proposed.
      Keep generators experimental until streams can share their implementation. Compare frame layouts and
      cleanup at each suspension (LD-030).
- [x] L10.11 (L10.11b–d) Move blocking work and DNS off polling threads. Test channel and job wakeups, bounded
      executor ticks and freestanding builds without a reactor.

### Phase 7 — Validation and hardening

- [x] LC4 (L9.2 and L9.4) After LC4a and LC5, audit 173 unsafe opt-ins and 1,798 unsafe blocks by invariant.
      Enforce SAFETY tags. Recheck containers with non-transferable elements, shared allocators and cross-thread drops.
- [x] LC7 Remove remaining special cases for hooks, linking, const construction, derivation and tests.
      Require zero remaining category D name checks.
- [x] LC8 After LC3 and LC4, mark thread-affine types explicitly. Test conditional Transfer for `InteriorMut`
      without structural Share. Reject `MainThread` handoff.
- [x] L9.3 Test bounds, overflow, shifts, alignment and cleanup on fast x64 and debug and optimized LLVM.
      Report backend fallbacks separately.
- [x] L9.5 Show `--deny-panic-from` and a fallible C wrapper in a buildable manual example.
- [x] L6.4 Track LSP document versions and analysis generations, version performance counters, pin the
      toolchain and repair dead links. Require 20 stable runs.
- [x] L8.1 Check test programs with `check --target T --test` and lint `tests/`. Fix `slice::eq` inference,
      u8 ASCII imports, long-line formatting and lockfile line endings. Verify repeatability.
- [x] L8.2 Measure redundant `discard` use before adding a lint. Test silenced names.
- [x] L8.3 Round-trip pointer type arguments through fmt-cx twice without drift.
- [x] L11.4 Validate the agent pack on agni-packages, veyl, rhift and vortex-crux in order. Build and test each. (agni-packages `c67bdf34`, cairn `108e786aa`)
      Repair guide and fix-it gaps before continuing. Include ProjectThoth only if requested.
      Then inventory and migrate all Agni packages before resuming framework or library work under Order.

**Long term.** L-SH revisits a single deliberate Agni port from `frontend-cx-final` after the specification
is stable and L is complete. Reconsider async destructors only with G5.1 evidence after L10.8. Splitting
`panic.c` remains a low-priority backlog item.

## G0 — Toolchain (cairn) — biggest unlock

- [x] G0.1 Git deps, CPM-style (user 2026-12-08: "like CMake CPM — name the git package + commit / tag / revision in
      agni.toml, it pulls + links"). **Exists today** (`cairn/docs/manual/10-modules.md:291`, `src/git_source.cpp`):
      `{ git, rev = <full 40-hex> }`, shared cache, checksum in lock, `--offline` / `--locked`, hardened fetch (no
      hooks / filters / global config), lock `subdir` rows. **Add:**
      - `tag = "v1.2.0"`, `branch = "main"`, short `rev` → manifest keeps the human ref; lock pins resolved full
        commit + checksum. `--locked` refuses if a tag now points elsewhere; `agni update` re-resolves + warns on a
        moved tag. Branch = always re-resolved by `update` only, never by a plain build.
      - Monorepo pick: `package = "weft"` (find member by name in the repo's workspace) or `subdir = "packages/weft"`
        → `weft = { git = "https://github.com/willramanand/agni-packages", tag = "weft-v0.1.0" }`.
      - `version = "^1.2"` with `git` → highest semver tag matching (CPM `VERSION`); conflicts across the graph →
        one resolution or a clear error naming both requirers.
      - `agni add weft --git URL --tag T` / `--branch` / `--rev`.
      - Docs + manual §10 rewritten; tests incl. moved-tag, offline, monorepo member, private ssh.
      Registry (G0.2) reuses the same resolver later.
- [x] G0.2 Registry service + `agni publish` (index, checksums, yank) — live at `https://pkg.agnilang.org` (`cairn` `108e786aa`). **Hosting decided (user 2026-12-08): Cloudflare
      — Worker (API, TypeScript) + R2 (immutable package archives, content-addressed, served via custom domain / CDN,
      Worker off the download path) + D1 (SQLite: packages, versions, checksums, owners, yanks, hashed API tokens).**
      Sparse index (Cargo-style, one file per package) generated into R2 on publish. Auth: GitHub OAuth → scoped
      tokens. Publish checks: manifest + name rules, size caps, checksum, immutable versions, rate limit. Lock stores
      checksum → registry compromise can't swap a pinned version. Reuses G0.1 resolver. Domain (user 2026-12-08): subdomain
      of `willram.dev` for now (default `pkg.agnilang.org`; index + archives `static.pkg.agnilang.org` or path split
      decided in design). Registry URL configurable in agni (default registry = config value, not hardcoded) →
      later move to own domain = config change + redirect. Needs from user at build time: `wrangler login`
      (interactive); deploy = confirm first. Design doc before build.
- [x] G0.3 Automatic C header interop (`@import_c("header.h")` / `import c "header.h" as alias`) (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (user 2026-12-13):
      Parse C headers via libclang (or bundled clang AST dump) into deterministic cached Agni `extern "C"` modules
      (`.agni/cimport/<hash>.agni`), configured via `agni.toml` `[c-interop]` (`include_dirs`, `defines`, `libs`,
      `pkg_config`). Tier 1 covers functions, structs, unions, enums, typedefs, and simple `#define` constants;
      raw calls stay `unsafe` behind thin safe facades. Migrate stdlib C-FFI bindings (`aws-lc`, `sqlite3`, `nghttp2`,
      `ngtcp2`, `llhttp`, `zlib`, etc.) and `agni-packages` C-FFI bindings (`rhift`, `veyl`, `syn`, etc.) over to
      this approach. Update manual/FFI docs to mark `@import_c` as the preferred/recommended method while keeping
      manual `extern "C"` documented as the escape hatch. Design doc (`docs/architecture/c-import.md`) before build.

- [ ] G0.4 → moved to L0.3 (language + compiler phase).
- [ ] G0.6 → moved to L-OWN.3 (formerly L3.1).
- [ ] G0.7 → moved to L7.1 (language + compiler phase).
- [ ] G0.8 → moved to L8.2 (language + compiler phase).
- [ ] G0.9 → moved to L7.2 (language + compiler phase).
- [x] G0.10 (catch-up done 2026-12-11: cairn `6bed21aa1`, packages `951e39aa`; rule stays) Migrate-on-change (user 2026-12-11, standing rule): every change that sets a new style / API ships with a
      sweep of agni-packages + cairn main (std, tests, examples, manual) for old-style usage; brief lists the grep,
      reviewer checks it is empty. Catch-up sweep first (next free lane): private copies of std StringView helpers
      (`eq_sv`, `eq_ascii_icase`, `trim_sv`, `to_lower_ascii`) → `eq_ignore_ascii_case` / `trim_ascii` /
      `starts_with_ignore_ascii_case`; hand-rolled percent-decode → std `percent_decode`; needless `discard` on
      non-fallible calls; unused params not `_`-prefixed. Later rows (G0.7–G0.9) carry their own sweep.
- [ ] G0.11 → moved to L7.4 (language + compiler phase).
- [ ] G0.12 → moved to L8.3 (language + compiler phase).
- [ ] G0.13 → moved to L0.2 (language + compiler phase).
- [x] G0.14 `Duration` ops (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (found A0 verify): `saturating_add`, `min` / `max`, integer divide / multiply → weft
      watchdog + service `duration_ms_u32` hand-roll today. Sweep both repos after.
- [ ] G0.15 → moved to L-OWN.4 (formerly L3.2).
- [x] G0.16 ASCII / slice std gaps (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (G0.10 sweep kept private copies for these): `Slice<u8>` ASCII-icase eq,
      `contains_ignore_ascii_case`, `Slice.contains` / `ArrayList.contains`, `String.push_byte`, public
      `ascii::hex_value(u8): u8?`, u8 `is_ascii_upper` / `is_ascii_lower`; OWS trim (space / tab only, RFC 9110)
      beside `trim_ascii`. Then delete the kept copies (cairn std ~11 `hex_val` copies, weft / syn keeps).
- [ ] G0.17 → moved to L8.1 (language + compiler phase).
- [ ] G0.19 → moved to L7.3 (language + compiler phase).
- [ ] G0.18 cairn std call-form `discard` sweep (863 left, mostly FFI status returns) → audit each: deliberate
      ignore stays, needless goes; all 6 targets checked.

## G1 — std: cross-cutting foundations

- [x] G1.0 Vocabulary audit (first, before any lane designs): list every concept std models more than once
      (cancel / stop tokens, raw `*_ns` integers vs `Duration`, cert / key types, uuid / decimal, byte sinks not on
      `io::Writer`, ...). Output = one canonical type per concept + migration list. Every lane design uses it.
- [x] G1.1 `std::context`: ONE cancellation + deadline type for all of std, the way `io::Reader` / `io::Writer` are
      shared. It replaces `http::ShutdownToken`, `sql::SqlCancel`, `os::windows::ServiceStopToken` (and the timeout
      knobs) everywhere; nothing keeps a private token. (Go `context`, .NET `CancellationToken`.) (Phases 1–3 landed `aa2e0e121`; sql Phase 4 waits for sql split.)
- [x] G1.2 `std::time::zone`: IANA tzdata (embedded snapshot + system db), `ZonedDateTime`, offsets, RFC 3339 / 9557
      parse + format, DST-correct arithmetic. (`c1a1f298d`)
- [x] G1.3 Lift `Uuid` (v4 / v7 generate, parse) → `std::uuid`, `Decimal` (arithmetic, rounding) → `std::math::decimal`;
      sql re-exports. Do before the sql split. (`1df480a1a`)
- [x] G1.4 `std::math::big`: `BigInt` / `BigUint` (+ rational later). Also serves rsa, sql numeric. (`53e9f5712`)
- [x] G1.5 `std::diag`: vendor-neutral metrics (counter / gauge / histogram) + tracing spans / activity, no-op default,
      listener interface (.NET `System.Diagnostics` model). Exporters = package. (`c3bec060b`)

## G2 — std: formats + data

- [x] G2.1 `std::encoding::csv` (RFC 4180 streaming reader / writer, typed rows via `meta`). (`aeb5a7aee`)
- [x] G2.2 `std::encoding::xml` (streaming pull reader, writer, escaping; no DTD fetch, entity bound = trust boundary). (`0aa9ff22b`)
- [x] G2.3 `std::encoding::toml` (the manifest format; typed decode like `json::typed`). (`5646664c9`)
- [x] G2.4 `std::encoding::{base32, pem}`; html / xml escape primitives. (`17719fe2d`)
- [x] G2.5 `std::archive::{tar, zip}` (reader / writer, zip-slip + bomb bounds, uses compress). (`836d7249b`)
- [x] G2.6 `std::encoding::escape::escape_js_string` (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (found weft M3 S4): JS string-literal escape safe inside an inline
      HTML `<script>` (`\`, quotes, `<` `>` `&`, C0 + DEL, U+2028 / U+2029 -> `\uXXXX`; UTF-8 kept). weft carries
      `openapi::js_string_escape` until then; swap it for the std call + drop the local copy.
- [x] G2.7 Data-format pass (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) — design done: cairn `docs/architecture/data-formats.md` (10 steps phase a, §10;
      follow-ups phase b, §13). Step 2 (P1 compiler: deferred `static_assert` + generic const fn) in progress.
      (user 2026-12-11: json top-level, toml / xml / csv under `encoding` = history accident —
      json landed 11-28, `encoding` made 12-06 for byte codecs, later formats copied it). Design doc first (cairn
      `docs/architecture/data-formats.md`). Decided (user OK 2026-12-11, shared annotations included). Slot: right
      after G0.10 catch-up sweep, before warp / loom grow more format users:
      1. Layout: structured formats top-level peers → `std::json`, `std::toml`, `std::xml`, `std::csv`.
         `std::encoding` = byte / text codecs only (base64, base32, hex, pem, escape / percent).
      2. One typed-mapping vocabulary: shared `@serial::{Skip, Default, Rename, DenyUnknown}` across formats;
         format-only annotations stay per format (`@json::SkipIfNull`, `@csv::Column`, `@xml::Attribute`).
         Today `Skip` / `Default` / `DenyUnknown` exist 3× (`@json::`, `@toml::`, `@csv::`). New format (std or
         pkg: yaml, msgpack, shuttle protobuf) = read shared set via `meta` + add own. Rules: format-specific beats
         shared (`@serial::Rename("a")` + `@json::Rename("b")` → json `b`, rest `a`); each format declares the
         shared ones it supports → unsupported use = compile error, never silently ignored.
      3. Same API shape per format: `Reader` / `Writer` / DOM (`Document` or `Value`, one name) / `decode<T>` /
         `encode<T>`, one error shape (kind + line / col), one `Limits` struct for untrusted input (depth, size,
         count). Gap: xml has no typed mapping → add.
      4. Sweep both repos (~24 files import `encoding::{toml,xml,csv}`, 37 import `std::json`) + migration rows;
         no aliases left behind (no consumers frozen).

## G3 — std: net + security

- [x] G3.1 `std::crypto::x509`: parse, chain verify, CSR, self-signed generate (aws-lc). Unblocks mTLS, ACME, dev certs. (`b724568d2`)
- [x] G3.2 `std::http::websocket` (RFC 6455 client + server upgrade on `std::http::server` Exchange; RFC 8441 over h2). (`d546cf216`)
- [x] G3.3 `std::net::dns`: resolver for SRV / TXT / MX / CAA, system config, timeouts (beyond `resolve_host`). (`e8d6495a0`)
- [x] G3.4 `std::net::smtp` client (STARTTLS, AUTH) + MIME message builder. (`9c636dbd9`) L5.7 moves SMTP to a package.
- [x] G3.5 WebSocket graceful close after cancel (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (found weft M3 S3): H1 read-timeout / cancel kills socket; needs
      half-close + cancel-safe reads (G5.1). On HTTP/1.1 (TCP + TLS) a cancelled read fires
      `stream_abort_hook` (`std/net/tcp.agni`: `CancelIoEx` + `shutdown(SD_BOTH)` / `SHUT_RDWR`) → write half gone, server
      can't send Close(1001) on shutdown; peer sees EOF. H2 upgraded streams only wake waiters → fine. Fix: keep the
      write half of an upgraded stream open after a cancelled read, or std server sends Close(1001) itself. Then flip
      `STD_H1_CANCEL_KEEPS_WRITE_HALF` in `packages/weft/tests/m3_ws.agni`. Blocks weft todo_api server-push feed (pull
      until then).
- [x] G3.6 `std::http::message::Request` exposes scheme / is-secure (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) (found weft M3 S3): std drops `:scheme` and has no
      TLS flag, so weft's WS same-origin check can't tell `http` from `https` per request (falls back to
      "every listener TLS" → https/wss Origins only). Per-request flag → exact RFC 6454 tuple compare, mixed hosts too.

## G4 — std: terminal

- [x] G4.1 `std::term`: is_terminal, size, raw mode, ANSI / VT styles, Windows console VT enable. TUI framework = pkg. (`78f7ea2ef`)

## G5 — std: async serving (user 2026-12-11: real std fix right after weft M3, no stopgap)

- [x] G5.0 Async std snapshots shipped in snapshot format v4. See L4.6 for the SQL follow-up.
- [ ] G5.A → moved to L10 (language + compiler phase).
- [x] G5.1 `std::http` server rework (`cairn` `108e786aa`, `agni-packages` `c67bdf34`) → ONE async-native server (user 2026-12-11: no consumers yet → replace, never two
      impls). Design doc first (cairn `docs/architecture/http-async-server.md`). Every transport (h1 plain + TLS, h2,
      h3, websocket) runs on per-core shards: one `LocalExecutor` per shard over its reactor (futures need no `Send`).
      One handler interface (async); a plain fn handler = ready future. Blocking work → `task::spawn_blocking`; the
      existing slow-runner handoff stays as safety net (shard core moves to a spare thread if a poll blocks).
      Async body read / write, `task::spawn_local`, `std::context` at every await, Exchange keeps ctx (supersedes A0
      #1). Old thread / sync transport deleted. Work-stealing MT executor only if benches show idle cores. Gate:
      quiet-window bench new vs current server (plaintext, json, ~50 ms DB-bound @ ~10k conns: threads, RSS, p99) →
      no regression on CPU-bound paths, win on IO-bound; full http test suite ported; Linux + Windows. Weft D14 ports
      onto it (weft = only user). Server = one impl (industry norm: Kestrel, hyper, Go net/http). Client = keep BOTH
      blocking `Client` + new async client (industry-expected pair: scripts / CLIs vs servers), sharing one
      sans-IO protocol core.

## H — repo housekeeping

- [x] H1 Removed archived C3 trees (user 2026-12-11): `packages/veyl` C3 archive (2315 files) +
      `packages/rhift` C3 archive (216 files, 6.4 MB). History kept: tag `c3-final` (b29d893d, in master
      history; pushed to origin 2026-12-11). Migrated live data into packages:
      rhift `shaders/dependencies.json` (`tools/shaders/src/compiler.agni` Slang / DXC / SPIRV-Tools pins) and veyl
      `docs/prototype-idle-baseline.json` (`tools/bench_baselines.py`). Repointed
      docs (README, ROADMAP, STATE, AGENTS, design docs) to tag `c3-final` with zero broken paths.

## P — first-party packages (this repo)

| Pkg | Scope | Status |
| --- | --- | --- |
| weft | web framework (MVC, DI, config, auth, OpenAPI, async WS) | shipped (`packages/weft`) |
| syn | secret storage | shipped (`packages/syn`) |
| warp + sql-wire / sql-sqlite / sql-odbc / sql-table | sql framework (Typed SQL Toolkit + Micro-ORM + Migrations) + drivers | shipped (`packages/warp`, `sql-*`) |
| smtp + http-conditional + quic + http3 + validate + jobs | network, email, validation, and worker utilities | shipped (`packages/*`) |
| rhift + veyl | GPU HAL + native desktop UI engine | shipped (`packages/rhift`, `veyl`) |
| knot | auth tokens: JOSE / JWT, OAuth2 + OIDC client | shipped (`packages/knot`) |
| loom | DI + config + host lifecycle | shipped (`packages/loom`) |
| tally | OpenTelemetry (OTLP/HTTP) & Prometheus exporters for `std::diag` | shipped (`packages/tally`) |
| spool | durable background jobs: queues, retries, cron schedules, DLQ | shipped (`packages/spool`) |
| redis | pure-Agni RESP2/RESP3 client, pipelines, transactions, Pub/Sub, pool | shipped (`packages/redis`) |
| s3 | AWS SigV4 S3 / R2 / MinIO object storage client + presigned URLs + multipart | shipped (`packages/s3`) |
| cord | CLI framework (subcommands, `@meta` parsing, completions) + TUI widgets on `std::term` | shipped (`packages/cord`) |
| yaml | YAML 1.2 Core Schema parser/emitter + `@serial::*` typed `decode<T>`/`encode<T>` | shipped (`packages/yaml`) |
| skein | auto-escaped HTML + text templating (inheritance, partials, filters) | shipped (`packages/skein`) |
| seam | cross-platform desktop app framework for Windows & Linux on `veyl` + `rhift` | shipped (`packages/seam`) |
| shuttle | gRPC + protobuf: `protoc` plugin / `meta` codegen, h2 transport | — |
| clients (remaining) | nats, kafka, amqp — one pkg each | — |
| i18n | locale data (CLDR), number / date / plural formatting, message catalogs | — |
| image | png / jpeg / webp / gif codecs (lift veyl png / qoi) | — |

## Order (updated 2026-12-12)

0. **L — language + compiler phase.** Work through the ledger and language plan first. Then migrate
   all Agni packages before resuming framework and library work below.

1. ~~Finish weft M0 + syn M1~~ → **paused (user 2026-12-09): rest of weft + syn moves after the std sweep (step 3).**
   Done so far: weft E1, syn M0 + S4 + S5 (merged, pushed). Compiler bug fixes found along the way continue anytime.
2. **Standard library gap sweep (G1–G4).** Follow the three-lane limit and review process above.
   Keep the two work streams below separate where they share signatures. Rebase each branch on cairn
   main before merging and regenerate `docs/std-index.md` instead of merging the index by hand.
   - **Lane 1 — runtime + net / security** (everything that touches net / IO signatures, so `std::context` threading
     never races another lane): G1.1 context → G2.4 pem → G3.1 x509 → G3.2 websocket → G3.3 dns → G3.4 smtp →
     G1.5 diag → G1.4 big → G4.1 term.
   - **Lane 2 — formats + types + toolchain** (no net, disjoint files): G2.4 base32 / escapes → G1.3 uuid / decimal →
     G2.1 csv → G1.2 time zones → G2.3 toml → G0.1 versioned git deps + semver + lock (user 2026-12-08: in the sweep;
     cairn toolchain code) → G2.2 xml → G2.5 archive.
   - G1.1 lands the token type first, then threads through std net / http in the sweep (weft E2–E4 paused → no
     http conflict; weft moves the context-ready code later). std::sql threading waits for the sql split (step 4).
   - **Before lane 2 forks:** cairn F2 (Linux build) + F3 (E9000 ICE) fixed; cairn main pushed. G1.0 audit +
     G1.1 context *type* (phase 1) landed. Lane 2 formats need no context and may start once those hold.
   - **Merges serialized** (one lane at a time, rebase first, regenerate std-index). **Perf A/B serialized** in a quiet
     window, never during parallel lane builds; only quiet-window numbers count.
   - Consumers (vortex-crux, ProjectThoth, veyl, rhift) migrate via `docs/std-migration.md`; breaking changes fine
     (user 2026-12-08: language + std in infancy).
   - **G0.3 cross-package inlining (continued in L4.7, no regressions):** measure whether non-generic hot fns (e.g. sql
     `ColReader`) inline across package boundaries. If not → compiler change (e.g. cross-package inline summaries /
     `@inline` bodies exported in package metadata). Constraint: no language-feature break, no build-time slowdown
     (measure clean + incremental build times A/B). Must land before sql split phase B.
     Measured: dep callees >192 B not inlined (std gets 700 B) → 793 B loop helper 1.34x slower cross-unit;
     `--lto=thin` is really full LTO (3.4x clean). Plan = copy model v2, cairn `docs/architecture/xpkg-inline.md`
     (A1-A7). A1-A3 merged (dep budget parked 192); L4.7 requires quiet-host measurements for C1 / C3 decisions.
   - **G0.5 async std snapshots** shipped in cairn `4a071d4a9` with tests in `c331e48d2`.
     L4.6 tracks the remaining SQL miss and strict snapshot checks.
3. **Resume weft + syn on the post-sweep std:** weft M0 E2–E4 (skeleton + move, E3, E4) → rest of weft; syn S6–S8
   (v0.1) → M2+. Built against new std types from the start (context, diag, x509, toml, ...) → less to migrate.
4. Split warp and database drivers into packages. Keep the SQL interface and pool in std (L5.7).
   Thread `std::context` through SQL. G0 toolchain separately.
   - **Then knot (user 2026-12-11):** once warp completes, build `knot` next and move weft `auth.agni` JWT / JOSE into
     it (weft depends on knot).
5. **M — consumer migration (user 2026-12-09): after the G1–G4 sweep + std reworks (vocabulary, context, sql split)
   land, bring every consumer to the new designs + standards.** One crew step per repo / package, own worktree.
   - Scope: vortex-crux, veyl, rhift, and every package in this repo (weft, syn, warp + drivers, any later pkg).
     ProjectThoth not in scope unless the user adds it.
   - Each step: apply every `docs/std-migration.md` row that touches the repo; swap module-local stand-ins for the
     canonical std type (shared vocabulary rule: context, reader / writer, duration, uuid, decimal, certificate, term,
     diag, ...); adopt new std modules where the repo hand-rolls them (csv / toml / base32 / pem / x509 / dns / term);
     deps via G0.1 git deps + lock; design-bar check (fails / try, linear + drop, `ref struct`, `meta` decode).
   - Gate per repo: its own build + test gate green on Windows + Linux; perf A/B vs pre-migration on its hot paths
     (no regression; vortex-crux frame time, veyl render / text, rhift + sql benches); user-visible repos get a live
     run (vortex-crux game boot, veyl sample app).
   - Order: packages in this repo first (closest to std), then veyl → rhift → vortex-crux (biggest, last).
   - Done = migration doc rows each marked applied per consumer; leftover gaps found → new G rows, not local
     workarounds.
6. New packages (skein, knot, shuttle, ...).

**Shared vocabulary rule (user 2026-12-08):** one common concept = one std type used everywhere (context, reader /
writer, duration, uuid, certificate, ...). No module-local stand-ins; packages (weft, syn, sql drivers) take the std
type too.

**Design bar, every item:** idiomatic Agni (fails / try, linear + drop for resources, `ref struct` borrows,
`meta`-driven typed decode where it fits), easy default path in a few lines, cross-platform (Windows + Linux tested;
macOS designed + coded behind cfg, tested once user has a Mac), measured perf (bench vs baseline / reference impl in
design doc).
