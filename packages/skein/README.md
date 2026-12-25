# skein

HTML and text template engine for Agni with template inheritance, partials, filters, JSON/struct context binding, and configurable render limits.

## Install

```sh
agni add skein
```

Or add the release explicitly in `agni.toml`:

```toml
[dependencies]
skein = "0.10.1"
```

## Quickstart

Matches [examples/quickstart.agni](examples/quickstart.agni):

```agni
module main;

import skein::Context;
import skein::render_html;
import std::io;

fn main(): i32 {
    let ctx = Context::new()
        .set_str("title", "Welcome <script>")
        .set_str("badge", "<b>Verified</b>");

    match render_html("<h1>{{ title }}</h1> {{ badge | safe }}", &ctx) {
        ok(html) => {
            discard io::println(html.view());
            return 0;
        },
        err(e) => {
            discard io::eprintln(e.description());
            return 1;
        },
    }
}
```

## Features

- **Escaping modes**: `render_html` and `.html`/`.htm`/`.xml`/`.svg`/`.xhtml` templates escape `&`, `<`, `>`, `"`, and `'` in interpolated values; `render_text` and `.txt` leave output unescaped. `| safe` bypasses escaping for caller-vetted markup; `| json` emits JSON-escaped output.
- **Composition**: pre-compiled templates (`Engine.add_template`, `Engine.load_dir`), `{% extends %}`, `{% block %}` with `{{ super() }}`, and `{% include %}` with cycle detection.
- **Syntax & filters**: `{{ expr }}`, whitespace trim (`{{-`, `-}}`, `{%-`, `-%}`, `{#-`, `-#}`), comments, `{% raw %}`, dot/index lookup, `if`/`elif`/`else`, `for` (`loop.index`, `index0`, `first`, `last`, `length`), `{% set %}`, built-in filters (`upper`, `lower`, `trim`, `escape`, `safe`, `default`, `length`, `join`, `replace`, `truncate`, `url_encode`, `json`, `abs`), and custom filters via `engine.add_filter(...)`.
- **Context binding**: `Context::new()`, `Context::from_json(json_str)`, `Context::from_struct(&s)`, `to_value(&s)`, and `ToValue` for nested structs.
- **Resource limits**: `RenderLimits` checks `max_depth`, `max_output_bytes`, `max_loop_iterations`, `max_include_depth`, and `max_extends_depth`; `SkeinError` reports `kind`, `template`, `line`, `col`, and `message`.

## Common Patterns

### Inheritance & Partials

Matches [examples/inheritance.agni](examples/inheritance.agni):

```agni
var engine = Engine::new();
try engine.add_template(
    "base.html",
    "<title>{% block title %}App{% endblock %}</title><main>{% block body %}{% endblock %}</main>"
);
try engine.add_template("nav.html", "<nav>{{ brand }}</nav>");
try engine.add_template(
    "home.html",
    "{% extends \"base.html\" %}{% block title %}Home - {{ super() }}{% endblock %}{% block body %}{% include \"nav.html\" %}<p>Hello {{ user }}</p>{% endblock %}"
);
let ctx = Context::new().set_str("brand", "Agni").set_str("user", "<ada>");
let html = try engine.render("home.html", &ctx);
```

### Struct & JSON Context

```agni
let ctx = Context::from_struct(&page);
let out = try render_html("{{ username }}{% if admin %} (admin){% endif %}", &ctx);

let json_ctx = try Context::from_json("{\"user\":{\"name\":\"bob\"}}");
```

## Scope & Caller Responsibilities

HTML escaping only escapes `&`, `<`, `>`, `"`, and `'` for normal HTML text/quoted-attribute positions. Callers are responsible for trusting template sources, avoiding `| safe` on untrusted data, validating URLs/schemes/CSS/JS contexts and Content Security Policy separately, sizing `RenderLimits` for untrusted inputs or concurrency, and verifying output for their threat model.

## License

MIT — see [LICENSE](LICENSE).
