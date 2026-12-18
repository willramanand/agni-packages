# Present your first triangle

The [triangle code](src/triangle.agni) draws a red triangle over a blue clear. [main.agni](src/main.agni) selects the backend and reports errors. [events.agni](src/events.agni) handles resize, minimization and close. Start with `show` and follow the call to `render`.

## Run the example

From this directory with Agni on PATH, run `agni build --offline --locked --release -j 1`. The [manifest](agni.toml) uses the local packages. The generated Agni code and shader binaries are checked in.

| Platform | Command |
|---|---|
| Windows, Direct3D 12 | `./.agni/build/release/first_window.exe` |
| Windows, Vulkan | `./.agni/build/release/first_window.exe --vulkan` |
| Linux, Vulkan with XCB | `./.agni/build/release/first_window` |

Close the window to exit. For an automated smoke test append `--hidden`. It presents three frames, requests a native resize from 640×480 to 704×512 after the first, checks the final extent, reuses the first slot and requires a nonzero submission serial and zero reported validation messages. Linux still needs a display connection. Use `xvfb-run -a` for a virtual display.

## Open the device and window

```agni
let inst = try Instance<B>.create(rhift::InstanceDesc { debug: .validation, .. });
var dev = try inst.open_default(DeviceDesc.presenting());
var surface = try WindowSurface<B>.open(&mut dev, WindowConfig {
    title: "Rhift | First triangle", visible: !hidden, ..
});
```

The backend type is selected at compile time for each instantiation. The device requests the normal features plus swapchain support. It opens the first compatible adapter in backend order and returns any opening error directly. Choose a specific adapter with `inst.open` or request extra queues by editing the descriptor.

The optional [window package](../../window/src/lib.agni) owns the window and releases its swapchain first. Use `attach` with a moved `Window` and a custom `SwapchainDesc` to select a different mode or image count. Engines that own their own platform handles can still use the native swapchain API.

## Create the pipeline once

```agni
var desc = rhift_programs::triangle_for(surface.format());
desc.cull = .none;
var ring = try FrameRing<B>.presentation(&dev.core, 2);
```

[triangle_for](../../shaders/programs/src/lib.agni) constructs a descriptor using the actual surface format and the two compiled stages. The [Slang workflow](../../docs/guide/05-shaders-c-cpp-and-debugging.md) runs offline. Call `dev.core.create_graphics_pipeline(&desc)` before acquiring an image. The source handles a creation failure by releasing the ring on the way to closing this dedicated device.

Two frame slots give the CPU two reusable command pools. The vertex shader reads the positions and color from a 40-byte `gen_triangle::Push`, so the example needs no vertex buffer, mapped upload buffer or transfer submission.

## Draw and present

Once per frame, call `surface.begin_window(ring, &dev.core, &mut dev.graphics, TIMEOUT_NS)`. A single timeout covers slot reuse and acquisition. The drawable arm contains the entire recording sequence.

```agni
var f = move frame;
{
    var pass = try f.clear([0.0, 0.0, 1.0, 1.0]);
    pass.set_pipeline(pipeline);
    pass.push(&data);
    pass.draw_vertices(3);
}
last = try (move f).present();
```

`clear` discards previous contents, transitions the image to a render target, begins a color pass and sets the viewport and scissor. The block ends the pass. Presentation transitions the image to present and returns its real submission. Use `draw(DrawArgs { .. })` for offsets and instancing. For loads, depth, partial redraw or multiple passes, use [manual recording](../../docs/guide/03-frames-swapchains-and-async.md) from the start of the frame.

## Keep control of the loop

- Present a suboptimal drawable before requesting recreation. To give up a drawable explicitly, consume it with `cancel()` and check the result.
- An out-of-date or occluded result has no image. Recreate on the next iteration for out-of-date and back off when occluded. Minimized windows keep processing events without acquiring.
- The sample coalesces resize events, checks the resulting extent and stops on a format change. A renderer that continues across a format change must rebuild its format-dependent pipeline.
- At normal shutdown wait for the final submission once, retire the ring and pipeline, collect retired resources and close the surface before the device. Zero serial means no work was submitted. A failed handoff can leave completion uncertain. The sample abandons the tokens and closes its dedicated device. It never retries a consumed drawable.

For an application with many resources see the [shadow scene](../lit_shadow_3d/src/main.agni). Its `TextureWithView` keeps the shadow texture and default view together, lends each independently and retires the view before its parent against a single receipt.
