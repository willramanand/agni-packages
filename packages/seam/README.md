# seam

Cross-platform desktop application framework for Windows (D3D12/Vulkan + Win32) and Linux (Wayland/XCB over Vulkan), built on `veyl`, `rhift`, `loom`, and `validate`.

## Install

```sh
agni add seam
```

```toml
[dependencies]
seam = "0.10.1"
```

For local checkout development when sibling directories share a parent:

```toml
[dependencies]
seam = { path = "../agni-packages/packages/seam" }
```

## Quickstart

Minimal desktop window with shell navigation, routing, and a command shortcut ([`examples/quickstart.agni`](examples/quickstart.agni)):

```agni
module main;

import seam;
import std::io;
import std::string::String;

fn main(): i32 {
    var shell = seam::AppShellSpec::new("Seam Quickstart", "/", "Home");
    shell.add_nav(seam::NavItem::new("home", "Home", "/", null));

    let builder = seam::AppBuilder::new("dev.example.quickstart", "Seam Quickstart")
        .window(960, 640)
        .theme_preset(.agni, .system)
        .backend(.auto)
        .shell(move shell)
        .route_view(
            "/",
            "Home",
            fn(_r: &seam::RouteMatch): String => String::from(
                "<text id=\"hello\">Hello Seam</text>"
            ),
        )
        .command_intent(
            seam::CommandSpec::new(
                "view.theme",
                "Toggle Theme",
                "View",
                seam::KeyChord::primary('T'),
            ),
            fn(): seam::CommandAction => seam::CommandAction::toggle_theme,
        );

    match (move builder).run() {
        ok() => {
            return 0;
        },
        err(e) => {
            discard io::eprintln($"Seam desktop host failed: {e.message.view()}");
            return 1;
        },
    }
}
```

## Features

| Module | Responsibilities | Key Types & Functions |
| --- | --- | --- |
| [`host`](src/host.agni) | GPU/headless `veyl` + `rhift` runtime, `.uix` compile & hot-reload, frame timing, a11y snapshots | `SeamHost`, `SeamInputEvent`, `SeamKeyPress`, `UixFileWatcher`, `run_desktop_loop` |
| [`theme`](src/theme.agni) | Built-in presets (`agni`, `lumen`, `material`, `fluent`), OS dark-mode probe, `--seam-*` CSS emission | `SeamTheme`, `ThemeMode`, `ThemePreset`, `ThemePalette` |
| [`window`](src/window.agni) | Geometry, DPI/frame metrics, backend preference (`auto`, `d3d12`, `vulkan`, `headless`), Win11 backdrop | `WindowConfig`, `WindowMetrics`, `BackendPreference`, `BackdropStyle` |
| [`platform`](src/platform.agni) | OS paths (`AppDirs`), clipboard helpers, URL scheme validation (`validate_open_url`), dark-mode probe | `PlatformServices`, `AppDirs`, `HeadlessPlatform`, `validate_open_url` |
| [`router`](src/router.agni) | Static/typed/wildcard segments, percent-decoded query strings, route guards, bounded history | `Router`, `RouteMatch`, `RouteMeta`, `GuardDecision`, `RouteGuardContext` |
| [`state`](src/state.agni) | `Mutex`-guarded reactive state with revisions, dirty flag, subscriber IDs, batching, undo/redo | `StateStore<T>`, `Signal<T>`, `SubscriptionId`, `UndoStack<T>` |
| [`commands`](src/commands.agni) | Cross-platform shortcuts (`primary` = `Ctrl`), `CommandAction` intents, fuzzy palette search | `CommandRegistry`, `CommandSpec`, `CommandAction`, `KeyChord`, `Modifiers` |
| [`storage`](src/storage.agni) | Atomic JSON settings via `write_atomic_durable`, `@serial` `save<T>`/`load<T>`, migration, byte caps | `SettingsStore`, `SettingsOptions`, `MigrationFn` |
| [`tasks`](src/tasks.agni) | Worker threads with cancellation context, `NaN`-safe progress clamping, non-blocking UI drain | `TaskBridge`, `TaskContext`, `TaskCompletion`, `TaskProgress`, `TaskId` |
| [`notifications`](src/notifications.agni) | Bounded toast queue with monotonic ms TTL expiry, FIFO alert/confirm/prompt dialog queue | `ToastQueue`, `Toast`, `ToastTone`, `DialogQueue`, `DialogRequest`, `DialogResult` |
| [`shell`](src/shell.agni) | `.uix` builders with `escape_uix_text`/`escape_uix_attr` helpers, split workspace, forms, settings rows | `AppShellSpec`, `NavItem`, `SplitWorkspaceSpec`, `FormSpec`, `SettingsSectionSpec` |
| [`app`](src/app.agni) | App orchestrator, `loom` DI integration, unified frame loop, deterministic headless test harness | `AppBuilder`, `SeamApp`, `SeamTestHarness`, `CloseVetoFn` |

## Responsibility & Checks

`seam` provides helper routines such as `escape_uix_text`, `escape_uix_attr`, `validate_open_url`, byte-capped `SettingsStore` writes via `write_atomic_durable`, and `Mutex`-wrapped `StateStore<T>`. It does **not** guarantee immunity to XSS/markup injection, absolute crash durability, deadlock freedom, OS window/process isolation, or safety of untrusted inputs. Consumers are responsible for validating dynamic markup and untrusted inputs, enforcing URL/navigation allowlists, managing lock ordering and callback lifetimes, securing settings file permissions, and configuring the host OS/GPU environment.

## Samples

| Sample | Purpose | Verify |
| --- | --- | --- |
| [`examples/quickstart.agni`](examples/quickstart.agni) | Minimal desktop window, route & shortcut | `agni check --offline` |
| [`examples/notes_app/src/main.agni`](examples/notes_app/src/main.agni) | Multi-view Notes app with state, routing, commands, settings & `--smoke` mode | `agni build --manifest-path examples/notes_app/agni.toml` |

Run `notes_app` in headless smoke mode or as a native window:

```powershell
agni fetch --manifest-path examples/notes_app/agni.toml
agni build --manifest-path examples/notes_app/agni.toml
.\examples\notes_app\.agni\build\dev\notes_app.exe --smoke
.\examples\notes_app\.agni\build\dev\notes_app.exe
```

## Headless Testing

`SeamTestHarness` embeds `veyl::EmbeddedHost<rhift::Null>` with `MockTextBackend` for deterministic CI checks without a GPU or display server:

```powershell
agni test --manifest-path agni.toml --test-jobs 4
agni check --target linux-x64 --manifest-path agni.toml
```

## License

MIT
