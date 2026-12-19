# VeryaOS Lumen Design System (`lumen.*`)

Reusable `.uix` implementation of the **VeryaOS Lumen** specification ([docs/reference/veryaos/](../../docs/reference/veryaos/README.md)), built on Veyl's multi-file component and token system.

## Themes

| Theme Name | Selector | Description |
| --- | --- | --- |
| `default` | `:root` | Lagoon Light (`#0B7A70` accent, `#E3EAE9` desktop, `#FFFFFF` raised Tint, `24px` Frost / `36px` Clear Glass) |
| `dark` | `[data-theme="dark"]` | Lagoon Dark (`#3FD0BC` accent, `#0B1113` desktop, `#1F2729` raised Tint, deep glass edges) |
| `lite` | `[data-theme="lite"]` | Reduced-transparency solid surfaces (`--lm-blur-pane: 0px`, `--lm-blur-float: 0px`) |

Switch themes at runtime via `comp.set_theme_by_name("dark", 0, &mut store)` (and set `renderer.cfg.reduce_transparency = true` for `lite`).

## Typed controls

Declare a `lumen` package path to this directory in `veyl.json`. Pass rows from the host and keep each tab's ID stable when sorting or renaming it.

```uix
@ui 2
@component example.Pages
@import lumen::{Tabs, Button}
@import lumen::types::{Tab, TabVariant, ButtonVariant}
@prop pages: list<Tab>
@state selected: i64?
@event navigate(id: i64)
@event refresh()

<column>
  <Tabs tabs={pages} bind:selected={selected} variant={TabVariant.pill}
        label="Pages" on:select={emit navigate(event.id)} />
  <Button label="Refresh" variant={ButtonVariant.primary} on:press={emit refresh()} />
</column>
```

`Tab` has an `id: i64` and a `label: string`. Each group has one Tab stop. Arrows, Home and End move focus. Enter and Space select the focused item and emit its ID. The tab count follows the input list. The default button content displays its label. Keep the label as the accessible name when projecting custom content.

During the UIX 2 migration, `LmTabs` keeps the old two-to-four positional API for callers such as the fixed package showcase. `LmButton` accepts legacy string variants and uses secondary styling for unknown values. Both adapters share rendering with the new controls. They are supported for the UIX 1 compatibility period. For new callers use `Tabs` and `Button` with the typed variants below. [System Monitor](../../examples/samples/system_monitor/README.md) shows both.

## Components

| Component | `@component` | Key Props & Events |
| --- | --- | --- |
| `LumenTokens.uix` | `lumen.Tokens` | Global `--lm-*` design tokens (`:root`, `dark`, `lite`) |
| `Button.uix` | `lumen.Button` | `label`, `variant: ButtonVariant` (secondary, primary, ghost, danger), `disabled`, default content, `on:press` |
| `Tabs.uix` | `lumen.Tabs` | `tabs: list<Tab>`, `bind:selected`, `variant: TabVariant` (line, pill), `label`, `on:select(id)` |
| `LmButton.uix` | `lumen.LmButton` | `label`, `variant` (`secondary` \| `primary` \| `ghost` \| `danger`), `disabled`, `on:press` |
| `LmToggle.uix` | `lumen.LmToggle` | `label`, `checked`, `disabled`, `on:toggled` |
| `LmCheckbox.uix` | `lumen.LmCheckbox` | `label`, `checked`, `indeterminate`, `disabled`, `on:toggled` |
| `LmTextField.uix` | `lumen.LmTextField` | `label`, `helper`, `error`, `@slot default` (put `<text-input class="lm-input-native" .../>` inside) |
| `LmSlider.uix` | `lumen.LmSlider` | `label`, `value_text`, `fill_px` (`0..200`), `disabled`, `on:step_down`, `on:step_up` |
| `LmProgress.uix` | `lumen.LmProgress` | `label`, `value_text`, `fill_px` (`0..240`), `tone` (`accent` \| `good` \| `warn` \| `danger`) |
| `LmTabs.uix` | `lumen.LmTabs` | `active` (`0..3`), `variant` (`line` \| `pill`), `count` (`2..4`), `tab0..tab3`, `on:select0..3` |
| `LmCard.uix` | `lumen.LmCard` | `title`, `subtitle`, `frost`, `selected`, `@slot default` |
| `LmBadge.uix` | `lumen.LmBadge` | `label`, `tone` (`neutral` \| `accent` \| `good` \| `warn` \| `danger`) |
| `LmBanner.uix` | `lumen.LmBanner` | `title`, `body`, `tone` (`info` \| `good` \| `warn` \| `danger`), `dismissible`, `on:dismiss` |
| `LmDialog.uix` | `lumen.LmDialog` | `open`, `title`, `confirm_label`, `cancel_label`, `danger`, `@slot default`, `on:confirm`, `on:cancel` |
| `LmNavItem.uix` | `lumen.LmNavItem` | `label`, `badge`, `active`, `on:select` |
