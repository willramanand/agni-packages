# Microsoft Fluent 2 Design System (`fluent.*`)

Reusable `.uix` implementation of **Microsoft Fluent 2**, featuring the full 30-component desktop/web control set, `32px` standard desktop density, Neutral & Compound Brand color ramps, hairline bottom bevels, Acrylic/Mica blur panes, and Windows High Contrast support.

## Spec Coverage & Notes

- **Themes (`set_theme_by_name`):**
  - `default` (`:root`): Fluent 2 Light (`#0F6CBD` Brand & Compound Brand, `#FFFFFF`/`#FAFAFA`/`#F5F5F5` Neutral layers, `#D1D1D1` strokes, `#242424` foreground)
  - `dark` (`[data-theme="dark"]`): Fluent 2 Dark (`#115EA3` Brand button fill, `#479EF5` Compound Brand active controls with `#141414` foreground, `#292929`/`#1F1F1F`/`#141414` Neutral layers)
  - `high-contrast` (`[data-theme="high-contrast"]`): Windows High Contrast (`#000000` canvas, `#FFFFFF` text, `#1AEBFF` highlight/brand, `#FFFF00` focus/selected, `0px` blur)
- **Materials:** Sidebar NavigationView and floating panes use Kawase `backdrop-filter: blur(var(--fl-blur-mica))` over translucent neutral tints. *(Live OS DWM Mica compositing behind transparent HWNDs requires a desktop Win32 session via `set_window_backdrop`; in-window panes provide matching visual Acrylic/Mica tokens across both Windows and Linux.)*

## UIX 2 components

Import controls from the `fluent` package. The [Settings example](../../examples/samples/settings_app/SettingsApp.uix) combines typed tab rows with a sidebar. A shared `section` ID owns selection. The [gallery](FluentShowcase.uix) also demonstrates declarative static tabs with `TabBar` and `TabItem`.

```uix
@ui 2
@component demo.Workspace
@import fluent::{Input, Slider, Switch, Tabs}
@import fluent::types::{Tab}
@prop pages: list<Tab>
@state selected: i64?
@state name = ""
@state sounds = true
@state brightness = 80.0
@event changed(id: i64)
<column>
    <Tabs tabs={pages} bind:selected={selected} on:select={emit changed(event.id)} />
    <Input label="Name" bind:value={name} />
    <Switch label="Sounds" bind:checked={sounds} />
    <Slider label="Brightness" min={0.0} max={100.0} step={5.0}
            suffix="%" show_value buttons bind:value={brightness} />
</column>
```

`Tab` has `id: i64`, `label: string` and `disabled: bool`. Keep each ID unique and stable across edits. `Tabs` supports an empty list, repeated labels, disabled entries and keyboard selection. `Button` accepts a label or projected content. `Card` and `Dialog` take projected content. Use `bind:open` for dialogs. `Checkbox` supports `bind:checked`.

## Existing projects

UIX 1 imports can retain the original `Fl` names. Keep the adapters while migrating to UIX 2. No removal date is scheduled. Existing `FlTabList` maps its numbered inputs and events to shared tab items. Replace it with `Tabs` for data-driven content. Replace `FlButton` with `Button`, `FlInput` plus projected native markup with `Input`, and `FlSlider` plus host calculations with `Slider`. The latter handles formatting, range, increments and proportional fill. Rebuild the project and matching host wrappers together.

## Original component names

| Component | `@component` | Spec Notes & Props |
| --- | --- | --- |
| `FluentTokens.uix` | `fluent.Tokens` | Fluent 2 Light, Dark, and High Contrast tokens including `--fl-compound-brand-*` and `--fl-presence-*` |
| `FlButton.uix` | `fluent.FlButton` | `appearance` = `secondary` \| `primary` \| `outline` \| `subtle` \| `transparent` \| `danger`; `size` = `small` (24px) \| `medium` (32px) \| `large` (40px); `shape` = `rounded` \| `circular` \| `square` |
| `FlToggleButton.uix` | `fluent.FlToggleButton` | Pressed-state toggle button across `secondary`, `primary`, `outline`, `subtle` |
| `FlCompoundButton.uix` | `fluent.FlCompoundButton` | Rich two-line action button (`label` + `secondary` description) |
| `FlSwitch.uix` | `fluent.FlSwitch` | `40×20px` pill track (`1px` accessible stroke off -> Compound Brand fill on) |
| `FlCheckbox.uix` | `fluent.FlCheckbox` | `16×16px` box with `checked`, `indeterminate`, `shape` (`square` \| `circular`), and `disabled` states |
| `FlRadio.uix` | `fluent.FlRadio` | `16×16px` circle + `8px` Compound Brand dot |
| `FlInput.uix` | `fluent.FlInput` | `32px` container; `appearance` = `outline` \| `filled-darker` \| `filled-lighter` \| `underline` with `2px` Compound Brand bottom focus stroke |
| `FlTextarea.uix` | `fluent.FlTextarea` | Multi-line `@slot default` wrapper for `<textarea class="fl-textarea-native" .../>` |
| `FlSpinButton.uix` | `fluent.FlSpinButton` | `32px` numeric stepper with inline `-` / `+` buttons and hairline divider |
| `FlDropdown.uix` | `fluent.FlDropdown` | `32px` trigger + anchored floating option list with selected checkmark |
| `FlSlider.uix` | `fluent.FlSlider` | `4px` rail + Compound Brand fill + `20px` circular thumb with `10px` inner dot |
| `FlProgressBar.uix` | `fluent.FlProgressBar` | `thickness` = `medium` (2px) \| `large` (4px); `intent` = `brand` \| `success` \| `warning` \| `error` |
| `FlSpinner.uix` | `fluent.FlSpinner` | Animated SVG arc spinner (`tiny` 16px, `small` 20px, `medium` 24px, `large` 36px) |
| `FlTabList.uix` | `fluent.FlTabList` | `appearance` = `transparent` \| `subtle`; `3px` Compound Brand indicator (`tab0..tab5`, `on:select0..5`) |
| `FlNavItem.uix` | `fluent.FlNavItem` | WinUI NavigationView item with `3×16px` left Compound Brand pill, SVG icon, and badge |
| `FlBreadcrumb.uix` | `fluent.FlBreadcrumb` | Chevron-delimited path navigation (`count`, `item0..item3`, `on:select0..2`) |
| `FlAccordion.uix` | `fluent.FlAccordion` | Expandable/collapsible disclosure header + `@slot default` content |
| `FlDivider.uix` | `fluent.FlDivider` | `1px` `default` \| `subtle` \| `strong` \| `brand` divider with optional centered label |
| `FlCard.uix` | `fluent.FlCard` | `8px` radius cards: `appearance` = `filled` \| `filled-alternative` \| `outline` \| `subtle`, `selected` |
| `FlMessageBar.uix` | `fluent.FlMessageBar` | SVG status icon + `intent` = `info` \| `success` \| `warning` \| `error`, `dismissible` |
| `FlBadge.uix` | `fluent.FlBadge` | `appearance` = `filled` \| `tint` \| `outline` \| `ghost`; `color` = `brand` \| `success` \| `warning` \| `danger` \| `informative` \| `important` \| `subtle`; `size`; `shape` |
| `FlTag.uix` | `fluent.FlTag` | `filled` \| `outline` \| `brand` tag with `selected` and `dismissible` close button |
| `FlAvatar.uix` | `fluent.FlAvatar` | `24/32/40/48px` circular/square initials avatar with Presence status dot (`available`, `busy`, `away`, `offline`, `oof`) |
| `FlPersona.uix` | `fluent.FlPersona` | Avatar + primary name, secondary role, tertiary status line |
| `FlMenu.uix` | `fluent.FlMenu` | `224px` context/dropdown menu (`32px` items, shortcut text, separator, danger item) |
| `FlPopover.uix` | `fluent.FlPopover` | Elevated popover card surface (`Bg1`, `Stroke1`, `4px` radius, `@slot default`) |
| `FlTooltip.uix` | `fluent.FlTooltip` | `normal` or `inverted` tooltip pill with optional keyboard shortcut chip |
| `FlToast.uix` | `fluent.FlToast` | Intent notification card with optional `floating` overlay mode, action button, and dismiss |
| `FlDialog.uix` | `fluent.FlDialog` | `8px` radius modal (`shadow64`, `24px` padding, scrim, `top-layer="true"`) |
