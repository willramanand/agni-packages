# Controls, Behaviors & Accessibility

Veyl separates **visual design** (styled `.uix` components) from **stateful behavior and accessibility semantics** (`src/controls/`, `src/behavior/`, `src/a11y/`).

---

## 1. Headless Control State Machines (`src/controls/`)

Veyl ships 14 primitive controls and 8 enterprise controls implemented in pure Crux with deterministic state, keyboard navigation, and accessibility bindings.

### 14 Primitive Controls (`src/controls/primitives.agni`)
- `ButtonControl` — push and toggle buttons
- `CheckboxControl` — checked / unchecked / indeterminate (`CheckState`)
- `SwitchControl` — boolean switch
- `RadioGroupControl` — roving-focus radio group (`Orientation`)
- `SliderControl` — bounded range (`min`, `max`, `step`)
- `NumberStepperControl` — numeric increment/decrement with clamp
- `TabsControl` — roving tab selection with optional manual activation
- `DisclosureControl` — expandable/collapsible section
- `MenuControl` — menu items (`ControlMenuItem`) + anchored `PopoverConfig`
- `DialogControl` — modal/non-modal dialog with danger flag
- `ToastQueueControl` — timed/dismissible notification queue (`ToastItem`)
- `ProgressControl` — determinate/indeterminate progress (`ControlTone`)
- `TableControl` — virtualized row selection & scrolling
- `TextFieldControl` — label + validation + edit state tied to a `NodeId`

### 8 Enterprise Controls (`src/controls/enterprise.agni`)
- `DataGridControl` — sortable columns (`DataGridColumn`, `SortDir`), virtual rows, selection
- `TreeViewControl` — hierarchical expand/collapse (`TreeNodeEntry`)
- `ComboboxControl` — filterable dropdown with optional custom entry
- `DatePickerControl` — calendar grid & `DateVal` selection
- `ColorPickerControl` — RGBA channel & swatch editing
- `SplitPaneControl` — draggable divider ratio (`Orientation`, `total_px`)
- `DockTabsControl` — reorderable/closable dockable tabs (`DockTab`, `DockDropZone`)
- `ContextMenuControl` — right-click contextual menu (`ContextMenuItem`)

---

## 2. Behavior Primitives & Plugins (`src/behavior/`)

- `TextInputBehavior` (`src/behavior/text_input.agni`) — wraps `EditController` with placeholder, single/multi-line, clipboard, and IME composition.
- `ScrollState` & `VirtualListBehavior` (`src/behavior/scroll.agni`) — viewport clamping, wheel deltas, overscan window calculation.
- `FocusScopeBehavior`, `PopoverBehavior`, `TooltipBehavior` (`src/behavior/overlay.agni`) — focus trapping, anchored placement flip/clamp, hover/focus delay.
- `DragDropManager` (`src/behavior/dnd.agni`) — MIME negotiation and pointer drag thresholds.
- `BehaviorPluginRegistry` (`src/behavior/plugin.agni`) — hosts custom Crux (`BehaviorPlugin`) or C ABI (`CBehaviorPluginDesc`) behaviors bound to `@import plugin` / `SITE_PLUGIN` tags.

---

## 3. Accessibility Pipeline (Compile-Time + OS Bridges)

Veyl enforces accessibility early and maps the committed tree to native platform accessibility APIs:

1. **Compile-time checks (`veyl check`):**
   - `<button>` without a text child, `<text-input>`, `<textarea>`, and `<slider>` MUST have `aria-label="..."` or `aria-labelledby="..."` (`UI3301`).
   - `<img>`, `<image>`, `<svg>`, and `<icon>` MUST have `aria-label`, `alt` (on images), or `aria-hidden="true"` (`UI3303`).
2. **Inspecting the accessibility tree:**
   ```powershell
   veyl inspect app.uib --a11y
   ```
   Outputs the deterministic `a11y-dump/1` snapshot with roles, names, bounds, and live states.
3. **Platform bridges:**
   - **Windows (`src/platform/win32/uia.agni`):** Pure-Crux COM UIA provider (`IRawElementProviderSimple`, `Fragment`, `FragmentRoot`, `Invoke`, `Toggle`, `Value`, `Text`, `TextRange`) with F16 A10 IME composition write guard.
   - **Linux (`src/platform/linux/atspi.agni`):** D-Bus AT-SPI2 adapter (`AtspiAdapter`) wired into `LinuxDesktopHost`.
4. **Qualification note:** Cross-process automated probes (`tests/uia/uia_slice.cpp`, `tests/linux/atspi_probe.c`) pass; human screen-reader qualification (Narrator, NVDA, Orca) remains pending.
