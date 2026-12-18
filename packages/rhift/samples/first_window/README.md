# Present your first triangle

[triangle.agni](src/triangle.agni) draws a red triangle over a blue background. Start with `show`. [main.agni](src/main.agni) selects the backend and prints diagnostics. [events.agni](src/events.agni) drives the automated resize test only.

## Run it

Run `agni build --offline --locked --release -j 1` here. The [manifest](agni.toml) uses `rhift` and `rhift_window`. The generated module and binaries are checked in, so this build needs neither Slang nor Python.

| Platform | Command |
|---|---|
| Windows, Direct3D 12 | `./.agni/build/release/first_window.exe` |
| Windows, Vulkan | `./.agni/build/release/first_window.exe --vulkan` |
| Linux, Vulkan with XCB | `./.agni/build/release/first_window` |

Close the window to exit. Append `--hidden` to present three frames, request a real resize from 640×480 to 704×512 after the first, verify the final extent and reuse a frame slot. This test requires a nonzero submission serial and zero reported validation messages. Linux needs a display connection, which `xvfb-run -a` can provide.

## From open to present

Here is the visible loop with the command-line and smoke-test branches removed.

```agni
module main;

import rhift::InstanceDesc;
import rhift_window::{DefaultGpu, SurfaceError, WindowConfig};
import shaders::triangle as shader;

fn main() fails SurfaceError {
    var gpu = try DefaultGpu.open(InstanceDesc { debug: .validation, .. });
    var window = try gpu.open_window(WindowConfig { title: "Rhift | First triangle", .. });
    var desc = shader::pipeline(window.format());
    desc.cull = .none;
    let pipeline = try window.create_pipeline(&desc);
    let data = shader::Push {
        color: [1.0, 0.0, 0.0, 1.0],
        v0: [-0.75, 0.75], v1: [0.75, 0.75], v2: [0.0, -0.75],
    };

    while let next = try window.next_frame() {
        var frame = move next;
        {
            var pass = try frame.clear([0.0, 0.0, 1.0, 1.0]);
            pass.set_pipeline(&pipeline);
            pass.push(&data);
            pass.draw_vertices(3);
        }
        discard try (move frame).present();
    }
    try (move window).finish(move pipeline);
    try (move gpu).shutdown();
    return ok();
}
```

1. `DefaultGpu` selects D3D12 on Windows and Vulkan on Linux. Use `Gpu<Vulkan>` to select Vulkan explicitly. The device requests presentation support.
2. The [display](../../window/src/lib.agni) borrows the device and owns the native window, swapchain and two presentation slots. The [generated module](src/shaders/triangle.agni) supplies the descriptor and a checked 40-byte push record. Edit the descriptor before creating the pipeline once.
3. `next_frame` drains events, combines resizes and returns an acquired image or `null` on close. The pass ends before presentation. Keep the returned submission receipt for tracking work or use `(move frame).cancel()` to give up a drawable.
4. `finish` drains the last submission and retires the ring and the pipeline used exclusively by this display. Use `close` when you manage the pipeline separately. `shutdown` consumes the GPU and reports validation messages. On failure propagate the error out of this dedicated renderer so its resources unwind. Close the device after a close-only failure.

## Choose your level of control

`open_window_with(config, swap, slots, timeout)` accepts a `SwapchainDesc`, slot count and `std::time::Duration`. The default five seconds applies to each acquisition attempt and separately to the final receipt wait. A visible minimized or occluded window can wait for events indefinitely. Device teardown can also wait. Zero selects polling.

For your own scheduling use `poll_event`, `resize` and `begin_frame`. Handle drawable, occluded and out-of-date results directly. A format change requires rebuilding the pipeline. The automatic loop reports `surface_lost` in that case. Use `WindowSurface` with a separate device and ring for multiple windows, explicit queues or custom adapter selection.

After editing [triangle.slang](shaders/triangle.slang), follow the [Agni shader build instructions](../../tools/shaders/README.md) from the Rhift package root.
