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

## 15-Line Quickstart

Runs natively on Windows (`D3D12` / `Vulkan` via `Win32DesktopHost`) and Linux (`Vulkan` via `LinuxDesktopHost` with Wayland/XCB auto-selection):

```cx
import seam;

fn main() {
    var app = seam::AppBuilder.new("dev.example.notes", "Seam Notes")
        .window(1100, 720)
        .theme(.clynx, .system)
        .backend(.auto)
        .in_memory_settings()
        .route("home", "/", "Home")
        .initial_uix("@ui 1\n@component app.Home\n<column><text>Hello Seam</text></column>\n");

    match (move app).run() {
        ok(_metrics) => {},
        err(_e) => assert(false, "desktop host failed"),
    }
}
```

## Architecture & Module Reference

| Module | Responsibilities | Key Types & Functions |
| :--- | :--- | :--- |
| `host` | GPU/headless `veyl` + `rhift` runtime, `.uix` compile & live hot-reload, frame timing, a11y tree snapshots | `SeamHost`, `SeamInputEvent`, `UixFileWatcher`, `run_desktop_loop` |
| `theme` | Built-in design-system presets (`clynx`, `lumen`, `material`, `fluent`), OS dark-mode detection, `--seam-*` CSS emission | `SeamTheme`, `ThemeMode`, `ThemePreset`, `ThemePalette` |
| `window` | Window geometry, DPI/frame metrics, backend selection (`auto`, `d3d12`, `vulkan`, `headless`), Win11 DWM backdrops | `WindowConfig`, `WindowMetrics`, `BackendPreference`, `BackdropStyle` |
| `platform` | OS paths (`AppDirs`), clipboard (`os_clipboard_get`/`set`), validated URL opening (`open_url`), dark-mode probing | `PlatformServices`, `AppDirs`, `HeadlessPlatform`, `validate_open_url` |
| `router` | Client-side desktop router with static/typed/wildcard segments, percent-decoded query strings, guards, bounded history | `Router`, `RouteMatch`, `RouteMeta`, `GuardDecision`, `RouteGuardContext` |
| `state` | Thread-safe `Mutex`-guarded reactive state with revisions, dirty invalidation flag, subscriber IDs, batching, undo/redo | `StateStore<T>`, `Signal<T>`, `SubscriptionId`, `UndoStack<T>` |
| `commands` | Cross-platform shortcuts (`primary` = `Ctrl`), `veyl` modifier interop, command execution, fuzzy palette search | `CommandRegistry`, `CommandSpec`, `CommandMatch`, `KeyChord`, `Modifiers` |
| `storage` | Crash-safe atomic (`write_atomic_durable`) JSON settings with `@serial` `save<T>`/`load<T>`, schema migration, byte caps | `SettingsStore`, `SettingsOptions`, `MigrationFn` |
| `tasks` | Worker threads with `std::context::Context` cancellation, `NaN`-safe progress clamping, scope cancel, non-blocking UI drain | `TaskBridge`, `TaskContext`, `TaskCompletion`, `TaskProgress`, `TaskId` |
| `notifications` | Bounded toast queue with monotonic millisecond TTL expiry & promotion, FIFO alert/confirm/prompt modal queue | `ToastQueue`, `Toast`, `ToastTone`, `DialogQueue`, `DialogRequest`, `DialogResult` |
| `shell` | XSS/injection-safe `.uix` builders (`escape_uix_text`/`attr`), app shell, split workspace, `validate` forms, settings rows | `AppShellSpec`, `NavItem`, `SplitWorkspaceSpec`, `FormSpec`, `SettingsSectionSpec` |
| `app` | High-level app orchestrator, `loom` DI integration, unified frame loop, deterministic headless test harness | `AppBuilder`, `SeamApp`, `SeamTestHarness` |

## Headless Testing (`SeamTestHarness` & `SeamHost`)

`seam` embeds `veyl::EmbeddedHost<rhift::Null>` with `MockTextBackend` so full UI compilation, CSS token injection, `@state` updates, `Router` navigation, `TaskBridge` completion draining, and `a11y_snapshot()` assertions run deterministically in CI without a GPU or display server:

```cx
var harness = try seam::AppBuilder.new("dev.test.app", "Test App")
    .in_memory_settings()
    .route("home", "/", "Home")
    .initial_uix(shell.render_uix(&theme, &toasts, &dialogs).view())
    .open_test_harness();

try harness.navigate("/");
harness.advance_ms(16);
discard try harness.step();
let a11y = harness.a11y_snapshot();
assert(a11y.nodes.len() >= 1, "expected accessible UI tree");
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
