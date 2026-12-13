# Veyl

Independent native desktop UI engine + language-agnostic framework.
- **Engine (`src/`, Crux):** Crux-native retained UI engine using **Rhift** (`../rhift`, D3D12 + Vulkan) for GPU
  rendering, own Crux-native Flex+Grid layout, DirectWrite-first (portable F15 text stack later), and engine-owned
  accessibility (F16). Windows first-class; clean platform seams for Linux (P6) and macOS (P7).
- **Framework (F1–F17, binding):** Razor-flavored `.uix` markup, small typed expression language, compile-time
  reactivity, validated `.uib` bytecode bundles + hot reload, CSS subset + typed design tokens, keyed/virtual list
  models, native behavior primitives + plugins, engine-drawn controls, and a single versioned C ABI (`veyl_get_api`)
  with generated typed host veneers (first **C**, **C++17**, and **Crux**; extensible to C#, Rust, Python, Zig).
- **Design & status:** `docs/architecture/veyl-design.md` (G0), `docs/architecture/framework-direction.md`,
  `docs/framework-contract-draft.md`, `ROADMAP.md`, `STATE.md` (keep `<= 40` lines).
- **Archived C3 history:** Git tag `c3-final` is reference only (behaviors, workbench scenarios, results JSON,
  perf baselines preserved at `docs/prototype-idle-baseline.json`).

## Toolchain & Boundaries
- **Crux compiler (Windows, user refreshes):** `C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/cruxc.exe`.
- **Crux docs (read-only):** `C:/repos/cairn/docs/Crux_Language_Spec.md`, `C:/repos/cairn/docs/manual/`,
  `C:/repos/cairn/docs/std-index.md`.
- **Rhift (read-only):** `../rhift`.
- **Hard rule:** NEVER edit `C:/repos/cairn` or `../rhift`.
- **Friction log:** `docs/crux-friction.md` (`P-001..`). Log every Crux gap/workaround with `// TEMP WORKAROUND P-0NN`.
  Fallback rule: fix belongs in Crux/compiler/std first; fallback design only if proven unfeasible, with written case
  (evidence, cost, loss) and explicit user approval — never silently.

## Workflow & Quality
- Keep raw OS / COM / Rhift ABI private; expose safe Crux APIs internally and the versioned, never-abort C ABI
  (`veyl_get_api`) externally.
- Keep runtime safety/bounds/lifetime checks enabled in optimized builds. Never claim unexecuted platform, IME, AT, or
  performance qualification as passed.
- Preserve Apache-2.0 / MIT / third-party attribution when adapting algorithms (e.g., Zed GPUI, Eric Lengyel Slug).
- Focused conventional commits, no attribution trailers. Push only with user OK.
- Rewrite `STATE.md` (`<= 40` lines) after each milestone/merge.
- Use established tools directly: `pwsh` (PowerShell 7),
  `C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/cruxc.exe`, and
  `C:/Users/willr/AppData/Local/Programs/Python/Python313/python.exe`.
