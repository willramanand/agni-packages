# skein

Auto-escaped HTML & text template engine for Agni with template inheritance (`extends`/`block`/`super()`), partials (`include`), built-in & custom filters, resource limits, JSON input, and zero-boilerplate `std::meta` struct binding.

## Installation

From your project directory, install from the Agni registry.

```sh
agni add skein
```

To select the release shown here, use the following in `agni.toml` instead.

```toml
[dependencies]
skein = "0.10.0"
```

## Features

- **HTML XSS Auto-Escaping**: enabled automatically for `.html`/`.htm`/`.xml`/`.svg`/`.xhtml` templates and `render_html` (`&`, `<`, `>`, `"`, `'`), disabled for plain text (`render_text` / `.txt`). Use `| safe` for trusted HTML or `| json` for script-safe `<script>` embedding.
- **Template Composition**: pre-compiled templates (`Engine.add_template`, `Engine.load_dir`), multi-level `{% extends "base.html" %}`, `{% block name %}...{% endblock %}` with `{{ super() }}`, and `{% include "partial.html" %}` with cycle detection.
- **Control Flow & Expressions**: `{{ expr }}`, whitespace trim (`{{-`, `-}}`, `{%-`, `-%}`, `{#-`, `-#}`), `{# comments #}`, `{% raw %}...{% endraw %}`, dot/index lookups (`user.name`, `items[0]`), arithmetic/comparison/`in`/`not in`/`and`/`or`, `{% if %}`/`{% elif %}`/`{% else %}`/`{% endif %}`, `{% for x in xs %}` (`loop.index`, `loop.index0`, `loop.first`, `loop.last`, `loop.length`, `{% else %}`), `{% set k = expr %}`.
- **Filters**: `upper`, `lower`, `trim`, `escape`, `safe`, `default`, `length`, `join`, `replace`, `truncate`, `url_encode`, `json` (script-safe JSON escaping), `abs`, plus custom filters via `engine.add_filter(...)`.
- **Context Binding**: fluent `Context.new().set_str(...)`, `Context.from_json(json_str)`, and `std::meta` struct binding (`Context.from_struct(&s)`, `to_value(&s)`, plus `impl skein::ToValue` for arbitrarily nested derived structs).
- **Safety Limits**: `RenderLimits` enforces `max_depth`, `max_output_bytes`, `max_loop_iterations`, `max_include_depth`, and `max_extends_depth`; structured `SkeinError` reports `kind`, `template`, `line`, `col`, and `message`.

## Quickstart

```agni
import skein::Context;
import skein::render_html;
import std::io;

fn main() {
    let ctx = Context.new()
        .set_str("title", "Welcome <script>")
        .set_str("badge", "<b>Verified</b>");

    match render_html("<h1>{{ title }}</h1> {{ badge | safe }}", &ctx) {
        ok(html) => io::println(html.view()),
        err(e) => io::println(e.description()),
    }
}
```

## Template Inheritance & Partials

```agni
import skein::Context;
import skein::Engine;

var engine = Engine.new();
try engine.add_template(
    "base.html",
    "<html><title>{% block title %}App{% endblock %}</title><body>{% block body %}{% endblock %}</body></html>"
);
try engine.add_template("partials/nav.html", "<nav>{{ brand }}</nav>");
try engine.add_template(
    "home.html",
    "{% extends \"base.html\" %}{% block title %}Home - {{ super() }}{% endblock %}{% block body %}{% include \"partials/nav.html\" %}{% for item in items %}<span>{{ loop.index }}. {{ item | upper }}</span>{% endfor %}{% endblock %}"
);
let html = try engine.render("home.html", &ctx);
```

## Binding Agni Structs (`std::meta`) & JSON

```agni
import skein::Context;
import skein::render_html;
import std::collection::array_list::ArrayList;
import std::string::String;

struct UserPage {
    pub username: String;
    pub admin: bool;
    pub roles: ArrayList<String>;
}

let page = UserPage { username: String.from("alice"), admin: true, roles: ... };
let ctx = Context.from_struct(&page);
let out = try render_html("{{ username }}{% if admin %} (admin){% endif %}", &ctx);

// Or parse JSON directly:
let json_ctx = try Context.from_json("{\"user\":{\"name\":\"bob\"},\"tags\":[\"a\",\"b\"]}");
```
