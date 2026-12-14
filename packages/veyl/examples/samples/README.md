# Veyl Sample Applications (`examples/samples/`)

Runnable, multi-file `.uix` and Crux starter applications demonstrating Veyl's design systems, reactive bindings, layout primitives, and desktop host integration.

| Sample | Design System | Highlights | Verify |
| --- | --- | --- | --- |
| [settings_app](settings_app/SettingsApp.uix) | Fluent 2 | Master-detail Settings UI, `FlNavItem`, `FlInput` + `@bind:value`, `FlSlider`, `key-context` + `on:action.reset`, `FlDialog` | `veyl check examples/samples/settings_app/veyl.json` |
| [tasks_app](tasks_app/TasksApp.uix) | Material Design 3 | Navigation Rail, `MdChip` filters, interactive checklist, `<textarea>` notes, `MdFab` + `MdDialog`, undo `MdSnackbar` | `veyl check examples/samples/tasks_app/veyl.json` |
| [system_monitor](system_monitor/SystemMonitor.uix) | VeryaOS Lumen | Frosted sidebar, `@container (min-width: 640px)` KPI grid, `OVERFLOW_AUTO` log console, `LmTabs`, `LmBanner`, `LmDialog` | `veyl check examples/samples/system_monitor/veyl.json` |
| [hello_crux](hello_crux/README.md) | Standalone `.uix` | Minimal runnable Clynx desktop window (`SceneHost` + `Win32DesktopHost<D3d12>` / `LinuxDesktopHost<Vulkan>`, theme toggle, idle loop) | `clynx check --offline --manifest-path examples/samples/hello_crux/clynx.toml` |
