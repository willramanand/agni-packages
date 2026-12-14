# seam

Cross-platform desktop application framework for **Windows** (D3D12 / Vulkan + Win32) and **Linux** (Wayland / XCB over Vulkan), built natively on `veyl`, `rhift`, `loom`, and `validate`.

## Installation

Add `seam` to your `clynx.toml`:

```toml
[dependencies]
seam = { path = "../seam" }
```

Fetch and check your workspace:

```powershell
clynx fetch --manifest-path clynx.toml
clynx check --manifest-path clynx.toml
clynx check --target linux-x64 --manifest-path clynx.toml
```

## Quickstart

Runs natively on Windows (`D3D12` / `Vulkan` via `Win32DesktopHost`) and Linux (`Vulkan` via `LinuxDesktopHost` with Wayland/XCB auto-selection) using one unified `AppBuilder` -> `SeamApp` runtime:

```cx
import seam;
import std::string::String;

fn main() {
    var shell = seam::AppShellSpec.new("Seam Notes", "/", "Home");
    shell.add_nav(seam::NavItem.new("home", "Home", "/", null));

    var builder = seam::AppBuilder.new("dev.example.notes", "Seam Notes")
        .window(1100, 720)
        .theme_preset(.clynx, .system)
        .backend(.auto)
        .shell(move shell)
        .route_view(
            "/",
            "Home",
            fn(_r: &seam::RouteMatch): String {
                return String.from("<text id=\"hello\">Hello Seam</text>");
            },
        )
        .command_intent(
            seam::CommandSpec.new("view.theme", "Toggle Theme", "View", seam::KeyChord.primary('T')),
            fn(): seam::CommandAction => seam::CommandAction.toggle_theme,
        );

    match (move builder).run() {
        ok() => {},
        err(_e) => assert(false, "desktop host failed"),
    };
}
```

## Architecture & Module Reference

| Module | Responsibilities | Key Types & Functions |
| :--- | :--- | :--- |
| `host` | GPU/headless `veyl` + `rhift` runtime, `.uix` compile & live hot-reload, frame timing, a11y tree snapshots | `SeamHost`, `SeamInputEvent`, `SeamKeyPress`, `UixFileWatcher`, `run_desktop_loop` |
| `theme` | Built-in design-system presets (`clynx`, `lumen`, `material`, `fluent`), OS dark-mode detection, `--seam-*` CSS emission | `SeamTheme`, `ThemeMode`, `ThemePreset`, `ThemePalette` |
| `window` | Window geometry, DPI/frame metrics, backend selection (`auto`, `d3d12`, `vulkan`, `headless`), Win11 DWM backdrops | `WindowConfig`, `WindowMetrics`, `BackendPreference`, `BackdropStyle` |
| `platform` | OS paths (`AppDirs`), clipboard (`os_clipboard_get`/`set`), validated URL opening (`open_url`), dark-mode probing | `PlatformServices`, `AppDirs`, `HeadlessPlatform`, `validate_open_url` |
| `router` | Client-side desktop router with static/typed/wildcard segments, percent-decoded query strings, guards, bounded history | `Router`, `RouteMatch`, `RouteMeta`, `GuardDecision`, `RouteGuardContext` |
| `state` | Thread-safe `Mutex`-guarded reactive state with revisions, dirty invalidation flag, subscriber IDs, batching, undo/redo | `StateStore<T>`, `Signal<T>`, `SubscriptionId`, `UndoStack<T>` |
| `commands` | Cross-platform shortcuts (`primary` = `Ctrl`), `veyl` modifier interop, `CommandAction` intents, fuzzy palette search | `CommandRegistry`, `CommandSpec`, `CommandAction`, `CommandMatch`, `KeyChord`, `Modifiers` |
| `storage` | Crash-safe atomic (`write_atomic_durable`) JSON settings with `@serial` `save<T>`/`load<T>`, schema migration, byte caps | `SettingsStore`, `SettingsOptions`, `MigrationFn` |
| `tasks` | Worker threads with `std::context::Context` cancellation, `NaN`-safe progress clamping, scope cancel, non-blocking UI drain | `TaskBridge`, `TaskContext`, `TaskCompletion`, `TaskProgress`, `TaskId` |
| `notifications` | Bounded toast queue with monotonic millisecond TTL expiry & promotion, FIFO alert/confirm/prompt modal queue | `ToastQueue`, `Toast`, `ToastTone`, `DialogQueue`, `DialogRequest`, `DialogResult` |
| `shell` | XSS/injection-safe `.uix` builders (`escape_uix_text`/`attr`), app shell, split workspace, `validate` forms, settings rows | `AppShellSpec`, `NavItem`, `SplitWorkspaceSpec`, `FormSpec`, `SettingsSectionSpec` |
| `app` | High-level app orchestrator, `loom` DI integration, unified frame loop, deterministic headless test harness | `AppBuilder`, `SeamApp`, `SeamTestHarness`, `CloseVetoFn` |

## Headless Testing (`SeamTestHarness` & `SeamHost`)

`seam` embeds `veyl::EmbeddedHost<rhift::Null>` with `MockTextBackend` so full UI compilation, CSS token injection, `@state` updates, `Router` navigation, `AppShellSpec` rendering, `TaskBridge` completion draining, and `a11y_snapshot()` assertions run deterministically in CI without a GPU or display server:

```cx
import seam;
import std::string::String;

fn test_headless_app() fails seam::SeamError {
    var shell = seam::AppShellSpec.new("Test App", "/", "Home");
    shell.add_nav(seam::NavItem.new("home", "Home", "/", null));

    let builder = seam::AppBuilder.new("dev.test.app", "Test App")
        .shell(move shell)
        .route_view(
            "/",
            "Home",
            fn(_r: &seam::RouteMatch): String => String.from("<text id=\"home-txt\">Home</text>"),
        );

    var harness = try seam::SeamTestHarness.open(move builder);
    discard try harness.navigate("/");
    discard harness.advance_ms(16);
    discard try harness.step();
    assert(harness.a11y_snapshot().nodes.len() >= 1, "expected accessible UI tree");
    return (move harness).shutdown();
}
```

Run the full package test suite:

```powershell
clynx test --manifest-path packages/seam/clynx.toml --test-jobs 4
```

## Running `examples/notes_app`

Build and run the multi-view Notes sample app in headless smoke mode or as a native desktop window:

```powershell
# Fetch & build
clynx fetch --manifest-path packages/seam/examples/notes_app/clynx.toml
clynx build --manifest-path packages/seam/examples/notes_app/clynx.toml

# Headless CI smoke verification (exits 0)
.\packages\seam\examples\notes_app\.clynx\build\dev\notes_app.exe --smoke

# Interactive native window (Windows D3D12/Vulkan or Linux Vulkan)
.\packages\seam\examples\notes_app\.clynx\build\dev\notes_app.exe
```
