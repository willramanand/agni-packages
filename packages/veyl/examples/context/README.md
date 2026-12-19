# Scoped language and direction

Run `agni test context_scene --offline --locked -j 1 --test-jobs 1` from the Veyl package. The runnable example in [localization.agni](../../src/framework/localization.agni) mounts [Inbox.uix](Inbox.uix) with a real `SceneHost`. Follow `inbox_messages`, `LanguageBindings.refresh` and `context_scene_live_locale` together.

## Scope and lifetime

Declare providers in the native host, using the same typed registry for each consumer. A qualified key consists of at least two dot-separated ASCII identifiers. Here the panel overrides its page's language.

```agni
let page = scene.reference("page").expect("mounted page");
let panel = scene.reference("panel").expect("mounted panel");
let field = scene.reference("draft").expect("mounted input");
var locales = try Context<Locale>.new(&scene);
discard try locales.provide(&scene, page, "mail.Locale", .en);
discard try locales.provide(&scene, panel, "mail.Locale", .de);
let language = try locales.read(&scene, field, "mail.Locale", null);
assert(language.value == Locale.de);
```

Use `Context<T>` for copyable values such as locale, theme ID or density. Keep larger data with its owner and provide a typed ID. A consumer first checks its own node and then walks ancestors, independent of registration order. Removing a provider exposes the next ancestor. A null fallback requires a provider. An explicit fallback returns revision zero when no provider matches. An invalid or inaccessible reference always returns an error, even with a fallback.

Each publication creates a new revision. On an application change, compare the revision for each consumer and key against its last successful read in this registry. Start with an absent revision if using a fallback. Refresh any affected message arguments too. Group the changed fields with `SceneHost.apply_state_batch` and remember revisions only after it succeeds. Repeated reads register no callbacks. Drop the registry when its mount ends and reacquire references and providers after reload. Remove temporary providers explicitly while their anchors are still available. A recycled node cannot inherit an old override, and the next publication prunes dead nodes.

## Messages

```agni
var messages = Catalog.new(.en);
try messages.add(.en, "mail.count", .one, "{count} message");
try messages.add(.en, "mail.count", .other, "{count} messages");
try messages.add(.en, "mail.title", .named, "Inbox for {name}");
let heading = try messages.named(.en, "mail.title", "Ada");
let summary = try messages.count(.de, "mail.count", 12345);
assert(summary == "12.345 messages");
```

Use `.plain` with `text`, `.named` with `named` and a cardinal category with `count`. A key has the same argument shape in every language. Braces are reserved for the indicated placeholder. A named translation requires `{name}`. A count translation may omit `{count}`, for example to say “No messages”. Substitution uses the argument literally.

The built-in catalog covers English, German and Arabic with unsigned integer counts. It tries the requested language's plural category and then its `.other` form, repeats that search in the fallback language, and finally displays the key. Digits and grouping follow the requested locale. Hosts needing other locales, dates or decimal rules can format the same string fields themselves.

## Live direction

The example uses a stable tab list and `class:rtl={rtl}` to select `flex-direction: row-reverse`. Layout and horizontal arrow traversal share this direction. Toggling the class updates the existing nodes. The focused tab, current selection and unsent text remain intact. Keep IDs stable and translate labels and accessibility text separately. Apply direction explicitly to containers that mirror. A locale update does not reverse every row in a scene.
