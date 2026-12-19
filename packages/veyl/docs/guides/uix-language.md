# `.uix` Language & Reactivity Reference

`.uix` is Veyl's Razor-flavored declarative UI format. The compiler (`src/uix/parser.agni` and `src/uix/compiler.agni`) validates markup, types, CSS, and accessibility at compile time and emits deterministic `.uib` bytecode.

---

## 1. File Structure & Directives

The file header selects its grammar. An explicit `@ui 1` or `@ui 2` takes precedence over the project edition. Without either, the compiler uses edition 1. Place a single header before declarations. The grammar version is independent of the runtime ABI.

### Edition 2

```uix
@ui 2
@component demo.Counter
@state count = 0
@derived ready = count > 0
@event changed(value: i64)
<column>
    <button on:click={count += 1; emit changed(count)}>Add</button>
    @if (ready) { <text>Count {count}</text> }
</column>
```

Give public props and event parameters explicit types, as in `@prop title: string`. Use a literal to initialize local state. A null value requires an annotation such as `@state caption: string? = null`. A derived value takes its type from its expression. Put expressions and handlers in braces and use `bind:value={name}` for native input. Text accepts email addresses directly. Double braces produce literal braces. An unescaped closing brace at the top level of a control-flow body ends that body.

Compare [edition 1](../../tests/data/events/fixed/Parent.uix) and [edition 2](../../tests/data/events/modern/Parent.uix) for the same imported event. The field name is part of the contract.

### Shared types and constants

Place shared types in a module with no template or mutable state. Use explicit signed 32-bit tags. Keep published tag meanings stable and reserve a removed tag when revising the contract. A host transports a member as a checked 64-bit integer.

```uix
@ui 2
@module demo.types

@enum Role { guest = -7, editor = 2, owner = 20 }
@record User { id: i64; email: string?; role: Role }
@const default_limit: i64 = 50
```

With a path import, write `@import "./Types.uix" as types`, `@state role: types.Role = .guest`, and `@state page_size = types.default_limit`. A project that owns the `demo` namespace can select symbols using `@import demo::types::{Role, User}`. Keep declarations dotted. The import resolver checks the owning manifest and declared dependencies.

Use `Role.editor` where the expression determines its own type. Use `.editor` where exactly one enum is expected. A quoted child prop such as `role="editor"` checks the spelling against its declared enum. Numeric expressions cannot replace a member. Two types with equal tag sets have different identities. See the [working role example](../../tests/data/events/roles/Parent.uix).

A missing `string?` differs from an empty string. Compare with `null` or supply a fallback of the same underlying type using `email ?? "No address"`. A field that expects a required value rejects an optional input without an explicit fallback.

### Selecting package exports

[Settings](../../examples/samples/settings_app/veyl.json) uses this complete manifest. Paths resolve from the directory containing `veyl.json`.

```json
{
  "uiVersion": 2,
  "components": ["SettingsApp.uix"],
  "packages": { "fluent": "../../../design_systems/fluent" }
}
```

The [Fluent package](../../design_systems/fluent/veyl.json) maps `Tabs` to `Tabs.uix` and `types` to `Types.uix` in its `exports` table. The screen imports the control and its row type separately.

```uix
@component sample.SettingsApp
@import fluent::{Tabs}
@import fluent::types::{Tab}
@prop tabs: list<Tab>
@state section: i64? = 0
<Tabs label="Settings pages" tabs={tabs} bind:selected={section} />
```

The selected value is a row ID. It survives a reorder. For a source tree with inferred names, set `namespace` and `sourceRoot` and list the component patterns relative to the project. A file with an explicit edition keeps it when a dependency sets a different default.

### Reviewing a migration

Run these commands in a project with the old sources committed or backed up. Preview shows edits and diagnostics without writing files. Resolve missing dependency declarations in the consuming manifest before applying the migration.

```sh
veyl migrate veyl.json --to 2 --check
veyl migrate veyl.json --to 2 --write
veyl migrate veyl.json --to 2 --check
```

The last preview should report zero changes. Keep the local `.veyl-migration` receipt private. To restore the previous sources use `veyl migrate veyl.json --rollback`. Keep the corresponding previously built bundle and runtime available as a pair. Check the restored project with its original toolchain. Rollback refuses to overwrite unrelated edits.

### Formatting a source or package

`veyl fmt veyl.json --check --json` previews parser-owned whitespace changes. A pending change returns exit code 1 with `ok` true. Use `--write` to apply them. A single `.uix` path restricts the edit to that file. The formatter preserves literal text, CSS, expressions and comments and checks a second formatting pass. Mountable projects must also produce the same bundle. Use `migrate` separately to change editions.

### Edition 1

Keep the header for clarity when mixing files from different projects.

```uix
@ui 1
@component app.ProfileCard

@import "Tokens.uix" as Tokens
@import "Badge.uix" as Badge
@import plugin "custom.Chart" as Chart

@prop string title = "Profile"
@prop bool compact = false
@state i64 count = 0
@state string query = ""
@derived string summary = title + " (" + str(count) + ")"
@slot default
@event saved(i64 count)

<column class="card">
  ...
</column>

<style>
  ...
</style>
```

### Directive Summary

| Directive | Purpose | Notes |
| --- | --- | --- |
| `@ui 1` | Format version header | Required (`UI1001` if missing). |
| `@component <ns.Name>` | Qualified component name | Required (`UI1002` if missing; unique per project `UI2002`). |
| `@import "<path>" [as Alias]` | Import another `.uix` component | Resolved via `veyl.json` / `compile_uix_project`. Default alias is the last segment of the target `@component` name. |
| `@import plugin "<name>" [as Alias]` | Declare a host `SITE_PLUGIN` node | Bound at runtime via `BehaviorPluginRegistry` / C ABI `plugin_register`. |
| `@prop <type> <name> [= expr]` | Input property passed by parent | Read-only inside handlers (`UI2201`). Omit `= expr` to make the prop required (`UI3202`). |
| `@state <type> <name> = expr` | Mutable reactive state | Mutated by handlers (`on:click`, `@bind:value`, or host setter APIs). |
| `@derived <type> <name> = expr` | Pure computed value | Re-evaluated lazily only when its tracked dependencies change; read-only. |
| `@slot [name]` | Insertion point for projected child content | Parents project children directly or via `<fill slot="name">...</fill>`. |
| `@event name([type arg, ...])` | Component output event | Emitted in handlers with `emit name(...)`; handled by parents with `on:name="..."`. |

### Supported Slot Types

- `bool`, `i64`, `f64`, `string`
- Optional forms: `bool?`, `i64?`, `f64?`, `string?` (with `null` literal and `??` / `has(x)`)
- Collection types: `list`, `model` (keyed lists / virtualized models driven by host or records)

---

### Named rows shared by components

Use a [type module](../../tests/data/events/keyed/Types.uix) to give a keyed list one row definition. Both the parent and child import the same module. A module contributes declarations to the bundle and has no mounted instance. A list prop takes a direct slot expression. Its key comes from the child loop and must refer to a non-optional scalar field.

```uix
@ui 1
@component demo.Tabs
@import "./Types.uix" as types
@prop list<types.Tab> tabs
@event select(i64 id)
<row>
    @foreach (tab in tabs key tab.id) {
        <button on:click="emit select(tab.id)"><text>@tab.label</text></button>
    }
</row>
```

The [parent](../../tests/data/events/keyed/Parent.uix) passes its list and uses `event.id` to track selection across reorder. Row identity follows the key even if labels repeat.

## 2. Built-in Elements

| Tag | Role / Runtime Element | Accessibility & Notes |
| --- | --- | --- |
| `<box>` | Generic flex/grid container | Default `ELEM_BOX`. |
| `<row>` | Horizontal container | Sets `flex-direction: row` by default. |
| `<column>` | Vertical container | Sets `flex-direction: column` by default. |
| `<text>` | Text node (`ELEM_TEXT`) | Supports static text and `@expr` / `@(expr)` interpolation. |
| `<button>` | Interactive button (`ELEM_BUTTON`) | Pointer cursor, focusable, emits `on:click`. Requires text child or `aria-label` (`UI3301`). |
| `<text-input>` | Single-line editable text (`ELEM_TEXT_INPUT`) | Supports `@bind:value`, `placeholder`, `aria-label` (`UI3301`), clipboard, IME. |
| `<textarea>` | Multi-line editable text (`ELEM_TEXTAREA`) | Supports `@bind:value`, `placeholder`, `aria-label` (`UI3301`), wheel scroll. |
| `<slider>` | Range slider (`ELEM_SLIDER`) | Supports `@bind:value` on an `f64` `@state`, `min`, `max`, `step`, `aria-label` (`UI3301`). |
| `<virtual-list>` | Virtualized scrolling list (`ELEM_VIRTUAL_LIST`) | Pairs with `@foreach` / `model` slots and `<list-item>`. |
| `<list-item>` | List row (`ELEM_LIST_ITEM`) | Selectable/focusable item inside lists. |
| `<svg>` | Vector icon (`ELEM_SVG`) | Inline `<path>`, `<circle>`, `<rect>`, `<line>`, `<polyline>`, `<polygon>`, `viewBox`, `stroke-width`, `fill`. Needs `aria-label` or `aria-hidden="true"` (`UI3303`). |
| `<img>` / `<image>` | Raster/animated image (`ELEM_IMAGE`) | `src="asset_name"` (registered on `SceneHost.register_image_bytes`), `object-fit`. Needs `alt` or `aria-label` or `aria-hidden="true"` (`UI3303`). |
| `<slot>` / `<fill>` | Content projection | Inside a child component, `<slot/>` or `<slot name="header"/>` receives parent content or `<fill slot="header">`. |

---

## 3. Control Flow & Interpolation

- **Text interpolation:** `<text>@label</text>` or `<text>Total: @(count + 1)</text>`. Inside element text, `@` always begins an interpolation (avoid bare `@` in literal UI copy).
- **Comments:** `@* single or multi-line comment *@`.
- **Conditionals:** (Note: `else` has **no** `@` prefix)

```uix
@if (is_ready) {
  <text>Ready</text>
} else {
  <text>Loading...</text>
}
```

- **Keyed iteration:**

```uix
@foreach (item in items; key = item.id) {
  <list-item aria-label="@item.name">
    <text>@item.name</text>
  </list-item>
}
```

`@foreach` requires a scalar `key = ...` path (`UI3101`) so DOM/scene nodes reconcile in place without losing focus or state.

---

## 4. Bindings & Component Composition

### Dynamic Attributes & Styles
- **Child props:** `<LmButton label="@btn_title" variant="primary" disabled="@is_busy" />`
- **Class toggles:** `class:is-active="active == 0"` (expression must evaluate to `bool`).
- **Numeric inline styles:** `style:width="fill_px"` (expression must be `i64` or `f64`). Supported properties: `width`, `height`, `min-width`, `min-height`, `max-width`, `max-height`, `top`, `right`, `bottom`, `left`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `opacity`, `gap`, `padding`, `border-radius`, `border-width`, `font-size`, `font-weight`, `shadow-blur`, `backdrop-blur`, `backdrop-saturate`, `flex-grow`, `flex-shrink`.
- **Dynamic `aria-label`:** `aria-label="@label"` accepts any `string` expression.

### Two-way binding in edition 2

Declare a writable component input with `@bindable value: string`. A parent can supply a state slot or forward a writable input of exactly the same type. When the declaration includes a default, omitting the binding gives the child its own local value. Without a default the binding is required, including when the type is optional. Ordinary props stay read-only.

```uix
@ui 2
@component demo.Field
@prop label: string
@bindable value: string = ""

<text-input aria-label={label} bind:value={value} />
```

A parent with `@state title = ""` uses `<Field label="Title" bind:value={title} />`. The [forwarding example](../../tests/data/events/binding/) passes an edit through three children. The runtime stages the owner and its dependents together and publishes events after the interaction succeeds. `UI2301` identifies a duplicate input, one-way assignment to a bindable, computed target, type mismatch or read-only target. Bind editable collections through keyed events and host updates.

During composition, the scene host queues the latest competing single-field write until commit, cancellation or blur. The setter reports no immediate change. Add `bind(reject)` after the state initializer for an explicit `edit_active` error. A mixed batch that would have to queue part of its changes fails as a unit.

### Named actions and projected content

A private action such as `@fn reset() { title = "" }` can be used in `on:click={reset}`. The compiler checks the typed parameter list against the event, including its order. [Named and inline actions](../../tests/data/events/named/) share the same instructions. Actions support assignments, bounded branches and emissions. They cannot recurse or call other handlers.

Declare a required row template with `@slot required row(item: types.User)`. Inside a repeated row invoke `<slot name="row" item={user} />`. The caller supplies `<fill slot="row" let:item><text>{item.label}</text></fill>`. Other names in the fill resolve in the caller. A slot can wrap fallback content. Ordinary children fill the default slot. See the [scoped row test](../../tests/uix_projection.agni) for keyed movement, accessible labels and removal.

### Edition 1 field wrappers
`@bind:value="slot_name"` works directly on native `<text-input>`, `<textarea>`, and `<slider>` elements bound to a `@state` slot when the underlying native field owns the edit.

For styled design-system field wrappers (`LmTextField`, `MdTextField`, `FlInput`), project the native `<text-input>` through `<slot/>`:

```uix
<FlInput label="Hostname" error="@host_err">
  <text-input class="fl-input-native" @bind:value="host_name" placeholder="DESKTOP-01" aria-label="Hostname" />
</FlInput>
```

---

## 5. Events, Key Contexts, Overlays & Drag-and-Drop

In an imported component handler, read the fields declared by its event. For example, a child declaring `@event select(i64 id)` can be used as follows.

```uix
<SelectItem id="42" label="Display" on:select="selected = event.id; emit navigated(selected)" />
```

Here `selected` is an `i64` state slot. The emission reads the assignment made earlier in the same handler. Field names are local to that subscription. An unknown field is a compile error. The [two-component example](../../tests/data/events/fixed/) includes the parent and child. An explicit child `id` prop takes precedence over a wrapper identifier.

- **Handlers:** `on:click="count = count + 1; emit changed(count)"`
  - Handler statements support assignment to `@state` slots, `emit event(...)`, and `if (...) { ... } else { ... }`.
- **Key contexts & chord actions:**
  - Attach `key-context="editor"` on a container and `on:action.save="emit save()"` to handle keymap-dispatched actions bubbling from focused descendants.
- **Anchored overlays & dismissal:**
  - Give a trigger `id="menu-btn"` and an overlay `anchor="menu-btn" placement="bottom-start" top-layer="true" dismiss-on-outside-click="true" on:dismiss="open = false"`.
  - Supported `placement` values: `bottom-start` (default), `bottom-end`, `top-start`, `top-end`, `right-start`, `left-start`.
  - `top-layer="true"` renders and hit-tests above clipping ancestors.
- **Drag and drop:**
  - Drag source: `draggable="true" drag-mime="text/plain"`.
  - Drop target: `drop-accept="text/plain" on:drop="dropped = true"`.

---

## 6. Expressions & Built-in Functions

Expressions are total (bounded, no loops or arbitrary recursion). String literals use double quotes (`"..."`; inside double-quoted attributes like `on:click="..."`, compute formatted strings in `@derived` slots):

- **Operators:** `+`, `-`, `*`, `/`, `%`, `==`, `!=`, `<`, `<=`, `>`, `>=`, `!`, `&&`, `||`, `??` (null-coalesce), `cond ? a : b`
  - `+` concatenates `string + string` or adds matching numeric types (`i64` or `f64`). Convert numbers with `str(...)`.
- **Conversions:** `str(x)`, `i64(x)`, `f64(x)`, `has(opt)`
- **Math:** `abs(x)`, `min(a, b)`, `max(a, b)`, `clamp(x, lo, hi)`, `round(f)`, `floor(f)`, `ceil(f)`
- **Strings / Lists:** `len(s_or_list)`, `empty(s_or_list)`, `trim(s)`, `contains(s, sub)`, `starts_with(s, pre)`, `ends_with(s, suf)`

---

## Request state and recovery

The [Search example](../../examples/resources/README.md) models idle, pending, success, empty and failure as enum members. Use a separate resource per query stream. The host owns execution and submits an explicit result and count. A superseded or cancelled result leaves the current screen unchanged. Scope a recoverable error to the panel that needs fallback content. Retain diagnostics in the host and use an explicit retry action.

## 7. Common Compiler Diagnostics

| Code | Meaning |
| --- | --- |
| `UI1001` / `UI1002` | Invalid or misplaced edition header, component declaration or type module |
| `UI1020` / `UI2020` | Unresolved or cyclic `@import` |
| `UI2101` / `UI2102` / `UI2104` | Type mismatch, unknown identifier/slot, or illegal optional operand |
| `UI2201` / `UI2301` | Assignment to a read-only slot or invalid two-way binding target |
| `UI3101` | `@foreach` missing scalar `key = ...` |
| `UI3201` / `UI3202` | Unknown or missing required `@prop` / `@event` on child component |
| `UI3301` / `UI3303` | Interactive element or image/SVG missing accessible name / `aria-hidden` |
| `UI4101` / `UI4102` | Unsupported CSS property/value or forbidden selector (`#id`, `*`, `:not`, `::`, `!important`) |
