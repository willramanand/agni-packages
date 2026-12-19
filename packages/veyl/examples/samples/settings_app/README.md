# Settings

[SettingsApp.uix](SettingsApp.uix) binds the sidebar and tabs to one selection, keeps field markup inside Fluent components, and handles reset with one bounded action. The [Agni host](src/main.agni) supplies four keyed page records. It pumps once, reads the mounted pages and initial selection, and exits. This is a repeatable host check. To run a persistent desktop session use the [desktop host](../../../docs/guides/host-integration.md#1-agni-native-desktop-host-scenehost--platform-host) and drive the event loop from the application.

Set `AGNI_VEYL_SDK` to the absolute path of the extracted [Veyl SDK](../../../docs/guides/standalone-sdk.md). From this directory run the following commands.

```sh
agni check --offline --locked
agni run --offline --locked
```

For a standalone UIX client, use `veyl build veyl.json -o build/settings.uib --meta-dir build/meta`. Pass records with `id`, `label` and `disabled` to the `tabs` prop. The four initial IDs select System, Display, Personalize and Alerts in order from zero.
