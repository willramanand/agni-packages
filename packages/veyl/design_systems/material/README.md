# Material Design 3 Design System (`material.*`)

Reusable `.uix` implementation of Google's **Material Design 3 (Material You)** specification, covering the complete 27-component M3 desktop/web vocabulary, tonal surface container hierarchy, shape scale, elevation, and interaction state layers.

## Spec Coverage & Notes

- **Color System:** Full M3 semantic roles (`primary`, `on-primary`, `primary-container`, `secondary`, `tertiary`, `error`, `surface`, `surface-container-lowest`..`highest`, `outline`, `outline-variant`, `inverse-surface`, and disabled state container/content roles).
- **Themes (`set_theme_by_name`):**
  - `default` (`:root`): M3 Baseline Purple Light (`#6750A4`)
  - `dark` (`[data-theme="dark"]`): M3 Baseline Purple Dark (`#D0BCFF`)
  - `teal` (`[data-theme="teal"]`): M3 Tonal Teal Light (`#006A6A`)
  - `teal-dark` (`[data-theme="teal-dark"]`): M3 Tonal Teal Dark (`#80D5D4`)
- **State Layers & Motion:** Hover (`+8%` state tint), focus-visible (`2px` primary ring), and pressed (`+12%` state tint) use Veyl `:hover`/`:active`/`:focus-visible` transitions. *(Note: pointer-origin radial ink ripples are not a built-in engine shader primitive, so Material buttons/chips use uniform M3 state-layer tinting instead.)*
- **Typography:** Uses Veyl's font stack (`Segoe UI Variable` / `Geist` / `Roboto` fallback).

## UIX 2 field and action controls

The field owns its input by default. Set `bind:value` and the field supplies its label, placeholder, validation status, and description to the native editor.

```uix
<MdTextField label="Search tasks" bind:value={search} placeholder="Filter by keyword..." />
<MdChip label="Completed" selected={show_done} on:change={show_done = event.selected} />
<MdCheckbox label="Publish" checked={ready} on:change={ready = event.checked} />
```

A projected child in the default slot of `MdTextField` or `MdSearchBar` replaces the built-in editor. Existing projected inputs remain supported and retain their own binding and labels. New callers can remove the projected child and bind the field directly. A checkbox emits `change(checked: bool)` followed by the legacy `toggled()`. A chip emits `change(selected: bool)` followed by `toggle()`. Subscribe to one of the two forms per action. Disabled controls reject activation. A dialog accepts `confirm_disabled` and guards confirm and cancel while closed.

These source adapters have no scheduled removal. Rebuild bundles and regenerate external bindings after the public signatures change. The [unchanged UIX 1 Tasks project](../../tests/data/tasks_v1/) exercises the previous contract. The [current Tasks sample](../../examples/samples/tasks_app/) uses the typed controls.

## Complete Component Set (27 Package Modules + Showcase)

| Component | `@component` | Spec Notes & Props |
| --- | --- | --- |
| `MaterialTokens.uix` | `material.Tokens` | M3 color roles, shape radii (`xs=4`, `sm=8`, `md=12`, `lg=16`, `xl=28`, `full=999`), state & disabled tokens |
| `MdButton.uix` | `material.MdButton` | `40px` pill buttons: `variant` = `filled` \| `tonal` \| `outlined` \| `text` \| `elevated`, `icon`, `disabled` |
| `MdIconButton.uix` | `material.MdIconButton` | `40×40px` circle buttons: `variant` = `standard` \| `filled` \| `tonal` \| `outlined`, `selected`, `disabled` |
| `MdFab.uix` | `material.MdFab` | `small` (40px, r=12) \| `medium` (56px, r=16) \| `large` (96px, r=28) or extended FAB (`label`), `tone` = `primary` \| `surface` \| `secondary` \| `tertiary` |
| `MdSegmentedButton.uix` | `material.MdSegmentedButton` | `40px` pill segmented control with `1px` outline dividers and leading checkmarks (`active`, `count`, `seg0..seg3`) |
| `MdChip.uix` | `material.MdChip` | `32px` height, `8px` radius; `variant` = `filter` \| `assist` \| `input` \| `suggestion`, `elevated`, `dismissible` |
| `MdSwitch.uix` | `material.MdSwitch` | `52×32px` track, `2px` outline + `16px` thumb off -> primary fill + `24px` thumb with check SVG on |
| `MdCheckbox.uix` | `material.MdCheckbox` | `18×18px` `2px`-radius box with `checked`, `indeterminate`, `error`, and `disabled` states |
| `MdRadio.uix` | `material.MdRadio` | `20×20px` outer ring + `10px` inner dot, `selected`, `disabled` |
| `MdTextField.uix` | `material.MdTextField` | `variant` = `outlined` \| `filled` (bottom-only indicator), `@slot default` wrapping `<text-input class="md-input-native" .../>`, supporting & error text |
| `MdSearchBar.uix` | `material.MdSearchBar` | `48px` full-pill `surface-container-high` bar with search icon, `@slot default` wrapping `<text-input class="md-search-native" .../>`, optional clear button |
| `MdSlider.uix` | `material.MdSlider` | 2024 expressive `14px` rounded track + `4×30px` pill handle + end stop dot + `inverse-surface` readout pill |
| `MdProgress.uix` | `material.MdProgress` | `variant` = `linear` (determinate/indeterminate with stop dot) \| `circular` (`32px` animated SVG spinner) |
| `MdTopAppBar.uix` | `material.MdTopAppBar` | `small` \| `center` top bar (`surface` or `surface-container` when `scrolled`), optional menu nav button + trailing action `@slot default` |
| `MdTabs.uix` | `material.MdTabs` | Primary (`3px` rounded indicator) & Secondary (`2px`) tabs supporting up to 6 tabs (`tab0..tab5`, `on:select0..5`) |
| `MdNavRailItem.uix` | `material.MdNavRailItem` | Navigation Rail item (`56×32px` pill `secondary-container` active indicator + SVG icon + error badge pill) |
| `MdNavBarItem.uix` | `material.MdNavBarItem` | Bottom Navigation Bar destination item (`64×32px` pill indicator + SVG icon + badge) |
| `MdNavDrawerItem.uix` | `material.MdNavDrawerItem` | Navigation Drawer `48px` full-pill active item with trailing counter |
| `MdBadge.uix` | `material.MdBadge` | `6×6px` small dot (`label=""`) or `16px` pill counter (`tone` = `error` \| `primary` \| `tertiary`) |
| `MdDivider.uix` | `material.MdDivider` | `1px` `outline-variant` horizontal or `vertical` divider with optional `inset` margins |
| `MdListItem.uix` | `material.MdListItem` | 1-line/2-line M3 list row with leading avatar, supporting text, trailing value, selection, and optional bottom divider |
| `MdCard.uix` | `material.MdCard` | `12px` radius cards: `variant` = `elevated` \| `filled` \| `outlined`, direct `@slot default` layout |
| `MdDialog.uix` | `material.MdDialog` | `28px` radius Basic Dialog with optional centered hero `icon`, `surface-container-high` fill, right-aligned actions |
| `MdSnackbar.uix` | `material.MdSnackbar` | `inverse-surface` / `inverse-on-surface`, `4px` radius, optional `floating` overlay mode + action & dismiss |
| `MdMenu.uix` | `material.MdMenu` | `surface-container` menu (`44px` rows, keyboard shortcut column, divider, danger action) |
| `MdTooltip.uix` | `material.MdTooltip` | `variant` = `plain` (`4px` `inverse-surface`) \| `rich` (`12px` `surface-container` with title, body & action) |
| `MdSideSheet.uix` | `material.MdSideSheet` | `340px` end-edge modal Side Sheet (`surface-container-low`, scrim, `top-layer="true"`, close + Escape dismiss) |
