# Framework direction: native markup + C ABI (no JavaScript)

Decision record, user 2026-11-13. Supersedes the Svelte authoring, optional QuickJS and script sections of
[framework-contract-draft.md](../framework-contract-draft.md) and the Svelte/QuickJS paragraph of
[product-direction.md](../product-direction.md). The rest of the contract draft (ABI negotiation, ownership, store,
transactions, bundle/VM validation, keyed patches, reload, first-slice tests, budgets) stays the working base.

## Goals

- Native performance, lightweight, cross-platform (Windows first; platform seams kept).
- Language agnostic: engine reached only through a versioned C ABI. App authors never write C3 unless C3 is their
  host language.
- Web-like DX without JavaScript: markup, styles, components, hot reload, inspector, error overlay, LSP.

## Decisions

| # | Decision |
|---|---|
| F1 | No JavaScript and no general script engine. QuickJS removed from the plan. |
| F2 | A source header (`@ui 1` or `@ui 2`) overrides the project edition. Headerless sources outside a versioned project use UIX 1. UIX 2 uses name-first declarations, braced expressions, quoted strings, explicit `bind:`, named slots and keyed `@foreach`. Keep grammar selection independent of the ABI and bytecode versions. |
| F3 | Bindings remain pure expressions over checked values. A private UIX 2 `@fn` is a bounded event action. It permits typed parameters, assignments, checked compound assignments, conditionals and queued events. The compiler rejects recursion, action-to-action calls, loops, async work, I/O and calls from expressions. Handlers read staged writes. Validation precedes publication of state and events. |
| F4 | App logic = host-language code-behind. Only property changes, list-model edits and events cross the ABI; no per-frame FFI calls. |
| F5 | Reactivity resolved at compile time: static dependency graph per binding; a property change re-evaluates only dependent bindings (contract draft "Store, dependencies and retained patches"). |
| F6 | Two execution modes, one semantics: dev = validated bytecode bundle interpreted by engine (hot reload, state kept when slot names/types match); release = same bundle. AOT lowering only if profiling shows VM cost matters (QML precedent: AOT paid off in startup, not frame rate); bytecode stays the reference and AOT must pass the same tests. |
| F7 | The C headers define the runtime contract. Checked component metadata generates C11, C++17, Agni and C# clients. A standalone SDK contains the generator and native runtime. An optional Agni project step generates bindings and can project selected public model fields into portable schemas. Handlers and expressions have the same semantics in every host. |
| F8 | Styling = component-scoped CSS subset + utility classes. Both compile to the same typed native style tables. CSS subset: classes, compound classes, bounded descendant selectors, hover/active/focus/focus-visible/disabled variants, deterministic source order, no `!important`. Typed design tokens (color, length, font, material, motion) are first-class and theme-swappable, so Lumen and Ember & Ash stay distinct design systems over one engine. Utility classes are a built-in shorthand vocabulary (spacing, flex/grid, typography, color via tokens), resolved at compile time. Publish a CSS support table; unsupported selectors/properties are compile errors. |
| F9 | Lists cross the ABI as models with keyed diff edits (insert/remove/move/update ranges), virtualized rows pulled lazily; never whole-list copies per change. |
| F10 | Engine = C3 fork of GPUI at f0d896f2, own direction; framework uses only engine public API (E-L). |
| F11 | Behavior sharing: engine ships a small set of native behavior primitives usable from markup in every host language — text input/editor, scroll area, virtual list, popover/overlay, focus trap/scope, drag source/target, tooltip. Third-party components with behavior ship as plugins over the same C ABI (plugin = metadata + native implementation registered under a qualified name), so no host-language community has to rebuild widgets. No styled widget catalog (design systems own appearance). |
| F12 | Two-way binding rules (`@bind`): engine owns the edit buffer during interaction; host writes during an active edit or IME composition are queued and applied after commit/blur (or rejected with a diagnostic, per binding policy); engine never re-emits a change event for a value the host just set (echo suppression by revision); caret/selection preserved when the committed value is unchanged. Spec'd in FW-B, tested in FW-F. |
| F13 | A parent supplies a `@prop`. A component owns `@state` and computes read-only `@derived` values. An explicitly supplied `@bindable` forwards a mutable target of matching type to its owner. An omitted binding needs a local default. Invalid and read-only writes fail without publishing any part of a transaction. |
| F15 | Same look everywhere (user 2026-11-13): engine draws every control itself through wgpu; no platform widgets, no per-OS default style. Fonts: app bundles its UI fonts (Latin UI identical everywhere); fallback order = engine-owned bundled chain → system fonts for uncovered scripts (CJK/emoji/etc., as Chromium does; never tofu); strict bundled-only mode opt-in (user 2026-11-13, revises "system fallback off"). Platform-native only where the OS requires it or users expect it: IME, accessibility, file dialogs, notifications, clipboard/drag data; native menu bar opt-in. Custom window chrome available on every OS. Text: Chromium model (see Risks). Cross-platform golden-image tests once a second OS exists. |
| F16 | Accessibility is engine-owned (user 2026-11-13): engine draws every control, so the engine builds and exposes its own accessibility tree (UI Automation on Windows; AccessKit-style tree, per-OS adapter behind a platform seam). FW-B markup gives every element role, accessible name/label, state (checked/expanded/disabled/selected), value, and focus order; missing name on an interactive element = compile diagnostic. Phased (user 2026-11-13): hooks now, adapter later. Now: (a) a11y attributes + `UI33xx` diagnostics in markup (FW-B); (b) stable node ids + role/name/state fields on engine elements (shared with keyed patches/inspector); (c) a11y actions (invoke, focus, set value, toggle, expand, scroll-into-view) dispatched through the same event path as pointer/keyboard. Later: UIA provider + text pattern = engine E-A11Y1/2 (G-W); slice probe + AT checks = FW-A11Y after FW-F; both block FW-I and public release; never reported passed before run. Design doc `docs/architecture/accessibility.md` pins hooks (b)/(c) now; UIA sections are reference for E-A11Y1/2 and FW-A11Y. |
| F17 | Text input = largest engine surface (user 2026-11-13): port GPUI/Zed editor-side input handling (selection, word/grapheme movement, undo grouping, bidi caret, IME composition) as close to pinned upstream as possible; no redesign. FW-F `@bind` text input has IME composition as a hard slice requirement; UIA text pattern moves to engine E-A11Y2 (G-W; accepted risk: some local rework in text-input code). |
| F14 | ABI is generic and component-agnostic (mount, set/get slot, events, batches, list models). Compiler emits per-component metadata JSON + schema hash; generators build typed veneers from it. Mount/reload pass the schema hash; mismatch → `SCHEMA_MISMATCH` naming the slot, never a crash. |

## Authoring and host integration

The [language guide](../guides/uix-language.md) describes both editions. The [Settings project](../../examples/samples/settings_app/SettingsApp.uix) has one selected section. Its tabs forward that selection through a bindable property. The same project runs with [generated Agni props](../../examples/samples/settings_app/src/main.agni). The [portable user example](../../examples/sdk/user/README.md) demonstrates a producer and separate C++ and C# consumers.

## Toolchain

Use `veyl check` for standalone UIX validation. Use `veyl build` to publish the bundle, source metadata and requested bindings together. `veyl migrate` previews or applies syntax changes. `veyl fmt` checks formatting before publication. `veyl lsp` serves editor requests. Opted-in Agni projects run the same generator through `agni check`, `agni build` or `agni run`. See [host integration](../guides/host-integration.md).

## Roadmap slots (framework track; FW-D after G-F, FW-I after G-W)

Early start (user 2026-11-13): FW-C compiler front end and the FW-E binding generator touch no GPUI core files, so
FW-C starts after FW-B + E-L, FW-E after FW-B + E-A design, in the research lane or a free build lane, in parallel with the Windows gate.
This tests the language, static dependency graph (F5) and generated bindings early. FW-D waits for G-F.

1. FW-A host surface over engine ABI (E-A, `engine-abi.md`: handles, ownership, threading, strings/slices, callbacks, errors, versioning).
   Security review. Inputs: contract draft §C ABI + precedent research (Slint, QML, XAML/Blazor, Sciter, cimgui).
2. FW-B markup + expression language spec, CSS subset/utility table, token schema, accessibility attributes (F16).
   Then `docs/architecture/accessibility.md` (research lane).
3. FW-C compiler front end (parse, type check, dependency graph) + bytecode bundle writer.
4. FW-D engine runtime: bundle validation, VM, store, keyed patches over GPUI elements.
5. FW-E C header + generated C3 module + generated C++ wrappers.
6. FW-F vertical slice: counter, `@bind` text input (F12 rules incl. IME composition), conditional, 10k-row
   host-pulled virtual keyed list, theme-token switch, one plugin-registered behavior (F11); driven from C3 and from
   C++. Dev tooling in the slice: compiler diagnostics with source ranges, in-window error overlay, minimal LSP
   (diagnostics + completion from component interfaces/tokens). Gates: binding-evaluation counters prove
   dependent-only updates; FFI crossings per scroll frame; startup, private/working-set/GPU memory and idle wake
   budgets measured and gate-blocking.
7. FW-G dev loop: hot reload, inspector (tree, styles, layout boxes, binding counters), CLI scaffold, LSP go-to-def.
7b. FW-A11Y: slice a11y: UIA probe on slice, inspector pane, Q14-Q16.
   Blocks FW-I and any public release (with E-A11Y1/2).
8. FW-H AOT lowering — only if FW-F/FW-G profiling shows VM cost; same tests.
9. FW-I design proofs: Lumen and Ember & Ash screens on their own tokens/fonts/assets.

## Risks

- Expression language growth → F3 limits are a spec rule; additions need a decision entry.
- ABI cost on lists → F9 model/diff API designed and measured in the slice, not later.
- Per-language generators → keep generators thin over one interface description.
- Memory: engine idle footprint is the dominant cost (fonts, atlas, swapchain); slice budgets are blocking.
- F15 text = Chromium model, Electron-level sameness (user 2026-11-13): identical shaping, positions and line breaks
  on every OS; glyph rasterization stays native per OS (looks native-crisp, not pixel-identical). Stack: HarfBuzz-class
  shaper on every OS (replaces DirectWrite shaping on Windows), ICU line breaking (already portable:
  `native/text` `icu_segmenter`, `src/text/linebreak.c3`), bundled fonts + engine-owned fallback chain, native
  rasterizer per OS (DirectWrite / CoreText / FreeType) into the existing atlas. Design doc `text-stack.md` and the
  Windows shaping swap land before second-OS work; swap proves the portable path on Windows first. Once shaping is
  portable, glyph-position/line-break golden tests (positions, not pixels) run on Linux CI too, before any second-OS
  port, so cross-OS sameness is checked early.
- Accessibility (F16): engine-drawn controls are invisible to screen readers unless the engine builds the tree;
  retrofitting later touches every control → roles/names in FW-B, ids/fields/action path now, UIA adapter in E-A11Y1/2.
- Upstream drift accepted (fork); adopt on merit; no drift tracking.
- C3 churn: C3 is pre-1.0; generated C3 bindings tie hosts to a compiler version. Pin c3c per release; CI builds the
  generated C3 bindings against the pinned compiler and flags drift on compiler bumps.
- New language = tooling burden; diagnostics/LSP/overlay land with the slice, not after.
- Hot reload covers markup only; host code-behind changes need a rebuild (documented, as in Blazor).
- Overlap with Slint: differentiators = stable public C ABI, GPUI text/rendering, design-system fidelity
  (materials, backdrop blur, distinct token sets), owned stack. Decide our runtime/compiler license early.
