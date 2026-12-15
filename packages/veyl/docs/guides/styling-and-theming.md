# Styling, Layout & Theming Reference

Veyl uses a deterministic, strictly validated CSS subset compiled straight into `.uib` style programs (`src/uix/compiler.agni`).

---

## 1. Selectors & Rules (and What Is Rejected)

### Supported Selectors
- **Tag selectors:** `button`, `row`, `column`, `text`
- **Class selectors:** `.card`, `.btn.is-primary`
- **Comma-separated lists:** `.btn, .chip`
- **Pseudo-classes:** `:hover`, `:active`, `:focus`, `:focus-visible`, `:focus-within`, `:disabled`
- **Theme token blocks:** `:root` (maps to theme `"default"`) and `[data-theme="name"]`

### Rejected / Unsupported Selectors
- `#id`, `*`, `:not(...)`, `::before` / `::after`, descendant combinators (`.parent .child`), and `!important` (`UI4102`).
- Prefer explicit class names and `class:is-*` toggles on elements instead of descendant combinators.

### Multi-File `<style>` Scoping
When compiling a `veyl.json` project via `compile_uix_project`:
- `:root` and `[data-theme="..."]` custom properties (`--token: value`) are merged into a **project-wide** `ThemeTable`.
- Base rules in other files (`.fl-input-native { ... }`) are shared as `shared_rules`, **except** `transition` declarations and `@container` queries, which only inspect the component's **own** `<style>` block (`emit_trans_blocks`, `emit_cond_blocks`).
- **Best practice for reusable libraries:** Put tokens in `<System>Tokens.uix`, keep each component's CSS rules inside that component's own `<style>` block, and namespace every class and token (e.g. `lm-` / `--lm-*`, `md-` / `--md-*`, `fl-` / `--fl-*`).

---

## 2. Values, Units & Gotchas

- **Colors:**
  - `#RRGGBB`, `#RRGGBBAA` (e.g. `#0b7a70`, `#0b7a70cc`)
  - `rgb(r, g, b)` and `rgba(r, g, b, a)`
  - `transparent`
  - `var(--color-token)` or `var(--color-token, #fallback)`
  - *Avoid 3-digit hex (`#fff`) and CSS named colors (`white`, `red`) — they fail `UI4101`.*
- **Lengths:**
  - `px`, `em` (`1em = 14px`), or unitless numbers (`font-weight`, `line-height`, `opacity`, `flex-grow`, `flex-shrink`, `z-index`).
  - `calc(...)`, `min(...)`, `max(...)`, `clamp(...)`, `vw`, `vh` are supported on `width`, `height`, `min-width`, and `max-width` (e.g. `width: 100vw;`, `width: calc(100% - 24px);`).
  - *Avoid bare percentages (`width: 100%`) outside `calc(...)` — use `flex-grow: 1`, `align-items: stretch`, `100vw`, or `calc(100% - 0px)`.*

---

## 3. Supported CSS Properties

### Layout & Box Model
- `display`: `flex` (default), `block`, `grid`, `none`
- `flex-direction`: `row`, `column`
- `flex-wrap`: `nowrap`, `wrap`, `wrap-reverse`
- `flex-grow`, `flex-shrink`
- `justify-content`: `flex-start` / `start`, `center`, `flex-end` / `end`, `space-between`, `space-around`, `space-evenly`
- `align-items`: `stretch`, `flex-start` / `start`, `center`, `flex-end` / `end`, `baseline`
- `gap`
- `grid-template-columns`: e.g. `repeat(3, 1fr)`, `repeat(auto-fit, minmax(220px, 1fr))`
- `container-type`: `inline-size` / `size` (enables `@container (min-width: Npx) { ... }`)
- `width`, `height`, `min-width`, `min-height`, `max-width`, `max-height`
- `padding` (1–4 values), `padding-top`, `padding-right`, `padding-bottom`, `padding-left`
- `margin` (1–4 values), `margin-top`, `margin-right`, `margin-bottom`, `margin-left`
- `position`: `relative`, `absolute`, `fixed`, `sticky`
- `top`, `right`, `bottom`, `left`, `z-index`
- `overflow`: `visible`, `hidden`, `clip`, `scroll`, `auto` (overlay scrollbars + thumb drag + wheel)

### Visuals, Glass, Shadows & Gradients
- `background-color`, `color`, `opacity`
- `border` / `border-top` / `border-right` / `border-bottom` / `border-left`: `none` or `<width> solid|dashed <color>`
- `border-width`, `border-top-width`, `border-right-width`, `border-bottom-width`, `border-left-width`, `border-color`, `border-style` (`dashed`), `border-radius`
- `outline`: `none` or `<width> solid <color>`, `outline-color`, `outline-width`, `outline-offset`
- `box-shadow`: `none` or up to 2 comma-separated layers of `[inset] <dx> <dy> <blur> [<spread>] <color>` (also individual `shadow-blur`, `shadow-offset-x`, `shadow-offset-y`, `shadow-spread`, `shadow-color`)
- `backdrop-filter`: `blur(Npx) [saturate(S)]` (or `backdrop-blur`, `backdrop-saturate`)
- `mix-blend-mode`: `multiply`, `screen`, `overlay`, `darken`, `lighten`, `color-dodge`, `color-burn`, `hard-light`, `soft-light`, `difference`, `exclusion`
- `background-image` (multi-stop linear/radial gradients), plus `gradient-end-color`, `gradient-angle`, `gradient-radial`
- `clip-path`, `object-fit` (`fill`, `contain`, `cover`)

### Typography & Interaction
- `font-family` (literal or `var(--font-token)`), `font-size`, `font-weight`, `font-style` (`normal`, `italic`, `oblique`), `font-variant-numeric` (`tabular-nums`)
- `line-height`, `letter-spacing`, `text-align` (`left`, `center`, `right` / `end`)
- `cursor`: `default`, `pointer`, `text`, `not-allowed`, `grab`, `grabbing`, `ew-resize`, `ns-resize`
- `pointer-events`: `auto`, `none`

### Motion (`transition`, `@keyframes`) & Utility Classes
- `transition`: `[all | background-color | background | color | border-color | opacity | transform] <ms|s> [linear | ease | ease-in | ease-out | ease-in-out | spring]`
- `transform`: `none` or `translateX(...)`, `translateY(...)`, `translate(x, y)`, `scale(...)`, `rotate(Ndeg)`
- `@keyframes`: e.g. `@keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }` with `animation: spin 900ms linear infinite;`
- Built-in utility classes on any element: `hidden`, `row`, `col`, `gap-N` (`N * 4px`), `p-N` (`N * 4px`).

---

## 4. Design Tokens & Runtime Theme Switching

Define tokens in `:root` and `[data-theme="..."]`:

```css
:root {
  --bg: #f4f6f6;
  --ink: #111a1c;
}
[data-theme="dark"] {
  --bg: #161c1e;
  --ink: #edf3f3;
}
[data-theme="lite"] {
  --blur-pane: 0px;
}
```

At runtime, switch themes in $O(1)$ without recompiling `.uib`:

```agni
discard scene.comp.set_theme_by_name("dark", 0, &mut scene.store);
scene.needs_paint = true;
```

For reduced-transparency modes (`lite` or `high-contrast`), also set `renderer.cfg.reduce_transparency = true;` so Kawase backdrop blur passes are skipped.
