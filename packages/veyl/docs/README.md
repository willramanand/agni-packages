# Veyl Documentation

Welcome to **Veyl**, an independent native desktop UI engine and language-agnostic UI framework written in **Clynx** and rendered on GPU via **Rhift** (D3D12 + Vulkan).

## Author Guides

Start here when building applications or reusable UI components with Veyl:

1. [Getting Started](guides/getting-started.md) — Toolchain setup, `veyl` CLI (`check`, `build`, `inspect`, `watch`, `bindgen`, `lsp`), hot reload, `F12` DevTools Inspector, and running your first Clynx desktop window.
2. [`.uix` Language & Reactivity](guides/uix-language.md) — Directives (`@ui 1`, `@component`, `@state`, `@prop`, `@derived`, `@event`, `@slot`, `@import`, `@import plugin`), elements, `@if`/`else`, `@foreach`, `@bind:value`, `class:*`/`style:*`, key contexts, drag-and-drop, overlays, expressions, and compiler diagnostics.
3. [Styling, Layout & Theming](guides/styling-and-theming.md) — Supported CSS properties, Flexbox & Grid layout, `calc()`/`vw`/`vh`, `@container` queries, `:hover`/`:active`/`:focus-visible`/`:focus-within`/`:disabled`, transitions & `@keyframes`, Kawase blur, shadows, gradients, and `:root` / `[data-theme]` design tokens.
4. [Controls, Behaviors & Accessibility](guides/controls-and-accessibility.md) — The 14 primitive headless controls, 8 enterprise controls, F11 behavior primitives & plugins, and compile-time + OS accessibility (Win32 UIA & Linux AT-SPI2).
5. [Design Systems](guides/design-systems.md) — Authoring and consuming reusable `.uix` design-system packages plus specs for **Lumen**, **Material Design 3**, and **Fluent 2** (`design_systems/`).
6. [Host & ABI Integration](guides/host-integration.md) — Embedding Veyl in **Clynx** (`SceneHost`, `Win32DesktopHost`, `LinuxDesktopHost`) and external **C11 / C++17 / C#** hosts (`veyl_get_api`, `.meta.json`, `veyl bindgen`, `veyl_post`).

## Samples & Design Systems

- [Reusable Design Systems (`design_systems/`)](../design_systems/README.md) — `lumen`, `material`, and `fluent` packages.
- [Sample Apps (`examples/samples/`)](../examples/samples/README.md) — `settings_app`, `tasks_app`, `system_monitor`, and `hello_crux`.
- [Live GPU Showcase (`tools/veyl-showcase`)](../tools/veyl-showcase/src/main.cx) — Interactive Windows/Linux showcase covering Lumen, Ember & Ash, Material 3, and Fluent 2.

## Architecture & Engineering References

- [G0 Architecture Design](architecture/veyl-design.md) — Core architectural decisions (`D1`–`D10`).
- [Framework Direction (`F1`–`F17`)](architecture/framework-direction.md) — Design goals, reactivity, styling, behaviors, and tooling.
- [`.uix` Language Spec](architecture/framework-language.md) and [Examples](architecture/framework-language-examples.md).
- [`.uib` Bundle Spec](architecture/framework-bundle.md) and [ABI Spec](architecture/framework-abi.md).
- [Accessibility Spec](architecture/accessibility.md).
- [Performance Baselines (`P4.3`)](perf-baselines-p4.json).
