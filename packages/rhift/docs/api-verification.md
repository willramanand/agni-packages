# Rhift API verification · 18 December 2026

The Windows and Linux release checks passed. The upload replay saved eight standalone staging buffers. **Timing equivalence is unverified.** Keep the raw recording and staging paths available. The [measurement record](api-results.json) contains the two trace identities, per-upload observations, code shape, source counts, C exports and correctness output. Its timing field is deliberately empty.

## What changed

The reference is packages `b5d1cee2821f8d848ecce15979c1030136e1a98c`. The intervening `32f419c3` changed CI only. The implementation snapshot is `d348f338`. The reviewed candidate is `c3df3431defb0d36ac0b32ab7938d9477b72a8f2`, including Veyl's LF script rule, the generated C header and isolated failure tests. The release runs used the implementation sources, with the last three tutorial edits applied to the Linux snapshot. The later failure test runs separately. The frozen reference passed 9 units and 23 programs in Windows development and release, four tutorials, the two Vortex demo tests and 170 Veyl tests.

| Review area | Commits |
|---|---|
| Representation, borrowing, first tutorial comparison and push code generation | 3c7f02dc, d8cf3b6f, e922afbd, 62b60605 |
| Shader metadata, static descriptors and depth constructor | d7f9eae9, 89ac5078, 0c60a943 |
| Attachment presets, ownership and frame uploads | bb3eafc2, 272a3311 |
| Renderer and atlas, capacity reporting, replay and failure tests | df01e2c4, 8ec4946d, 8da0fe3b, c3df3431 |
| Retirement, shadow scene, graph names and presentation | 46ebf03a, 5f247c5b, 13b9ec2f, 5e0dd56a |
| Numeric domains, packed fields and generated C header | a4585c0f, 9a632d08, 632c3f9d, 025e2853 |
| Release gates, workload harness, adoption and Linux scripts | 731f0b07, 0f84491e, d348f338, 2035617c |

The [migration guide](guide/07-api-migration.md) maps old calls, retained names and rollback order. Use integer-backed enums for closed alternatives such as hazard type, native backend, budget class, handle kind and texture table. Keep byte counts, offsets, binding indices and masks in their original domains. The diagnostic backend byte and packed C handle tag differ for D3D12 and Vulkan. Unknown diagnostic bytes survive decoding.

Agni rejected generic interface requirements and enum-valued global constants in the probes with E0901. Use a borrowed receipt with named consuming methods and generated functions returning typed binding kinds. Moving a field directly from a drop function failed with E0206. The window rollback takes the pending owner once with `memory::replace`. Successful operations consume the wrapper directly.

## Reproduction

Start in `packages/rhift` with the unified Agni 0.5.0 driver on PATH and AGNI_BIN set to its absolute path. The Windows tool SHA-256 is recorded in the upload results. Use the pinned shader tools via RHIFT_TOOLCHAIN_DIR. For the replay, OLD_REPO and NEW_REPO each contain packages/jobs, packages/rhift and packages/veyl. Use fresh output directories.

| Key | Command and scope |
|---|---|
| W | `pwsh -NoProfile -File tools/check.ps1 -Release -SkipLinux -Jobs 2 -AgniBin "$env:AGNI_BIN"` on Windows x64, D3D12 WARP and hardware, Vulkan 1.3, RTX 5090 driver 32.0.16.2114 |
| L | `bash tools/check-linux.sh --release --jobs 2` on Ubuntu x64 in WSL, LLVM 23, Mesa Lavapipe with LP_NUM_THREADS=2 and VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json. Software Vulkan only. |
| V | `pwsh -NoProfile -File ../veyl/tools/check.ps1 -Release -AgniBin "$env:AGNI_BIN"` and `(cd ../veyl && bash tools/check-linux.sh)` in the respective environments. Linux includes Xvfb, live WSLg Wayland and the cross-process AT-SPI probe. |
| T | `python -IB tests/tutorial_parity.py --out tutorial-results` on Windows, private instrumented Null release builds |
| U | `python -IB tests/veyl_upload_parity.py --base OLD_REPO --candidate NEW_REPO --out upload-results` and `python -IB tests/veyl_upload_failures.py` on Windows, private Null development builds |
| S | The original snapshot ran the Python shader tests, lock verification and Windows regeneration comparison. For the current [Agni commands](../tools/shaders/README.md#bundled-shader-catalog), use `--catalog --check` on Windows and `--catalog --verify-lock` on Linux. |
| B | `python -IB tests/test_bench_api.py` and `python -IB tools/bench_api.py --smoke --out prepared` on Windows, Null release |

W and L each passed 13 units, 29 standalone programs and 20 expected compiler rejections. V passed 171 Windows and 158 Linux tests. The Windows tutorials reported zero debug messages on the native paths. Linux tutorials 01–03 reported zero on Vulkan. Tutorial 04 ran on Null in Linux. No physical Linux GPU result is claimed. The release checks also exercised validation and failure decorators.

Earlier Windows trials had intermittent process exits in the Veyl multi-backend swapchain test and the Rhift swapchain render program. The unchanged binaries then passed individual repeats and both final suites passed. The cause remains unknown. Repeat those two programs first if investigating Windows stability.

## Acceptance matrix

A pass applies to the listed fixtures and backends. The Null traces compare command arguments and bytes. Native image tests separately check execution.

| ID | Result | Evidence and boundaries |
|---|---|---|
| R01 | Pass · W L T | Direct and graph triangle use 40 occupied bytes despite a rounded 48-byte SPIR-V extent. Direct red center and blue corner, graph green center and seed checks passed. Ordered commands match. |
| R02 | Pass · W L T | Eight push bytes, binding and dispatch parity. Readback checks every `(i * 5 + 1) * 3 + 7`. |
| R03 | Pass · W L S | [Typed data](../tests/typed_data.agni), compiler rejects and shader generation cover representation, padding, alignment, unsupported types and overflow. A generic push cannot authenticate the identity of a same-sized shader block. |
| R04 | Pass · W L | Typed writes, adjacent sentinel bytes, empty and invalid ranges, wrong device and memory class, split jobs and readback. |
| R05 | Pass · W L S | 20 generator tests and 85 locked outputs. Independent field rename, binding and input location mutations invalidated the lock and regenerated expected metadata. DXIL and SPIR-V shader bytes in the unmutated set stayed identical. |
| R06 | Pass · W L | [Targets](../tests/targets.agni) and multi-workload fixtures cover descriptor overrides, cube and mip handling, depth and 4× resolve. The preset parity tests use Null. |
| R07 | Pass · W L | Target creation and resize faults, parent pins, delayed completion and collection retry. A failed replacement retains the original pair. |
| R08 | Pass for footprints · W L | [Frame uploads](../tests/frame_upload.agni) cover cursor, capacity, stride, overflow, usage and no-change preflight. The [layout tests](../src/transfer.agni) verify the 12-byte texel at offset 1,536 and the 7×5 BC1 edge with two 16-byte rows and 512 padded bytes. The live single-mip Null case uses 8×8 BC1. |
| R09 | Pass · U V | Image prefix, replacement, atlas and oversized storage. Forced reserve overflow after submit kept the new view and texture alive through the receipt without publishing them. A short payload after begin abandoned the recording without advancing the frame. |
| R10 | Pass · U V | Empty and invalid regions submit nothing. Touching, overlapping, strided and resized inputs preserve order. A forced failure after the first barrier restored shader-read state and retained the dirty rectangle. Retry submitted it once. Fault injection uses Null. |
| R11 | Pass · W L | [Retirement](../tests/retire_after.agni) covers 13 typed routes, independently advanced queues, explicit join, placement, view pins and a failure between two successful operations. |
| R12 | Pass · W L | [Reject fixtures](../tests/reject/) matched all 20 expected diagnostics including loans, moves and double presentation. |
| R13 | Pass · W L | [Window outcomes](../tests/window_frame.agni) on Null and Faulty cover cancellation, timeout, resize, acquisition and presentation counters. No normal backstop skip. Native swapchains use the direct route. |
| R14 | Pass · W L | [Frame failures](../tests/frame_failures.agni) and window tests cover before and after handoff, skip failure, actual receipt, next slot and close-only recovery. |
| R15 | Pass · W L T | [Graph compute](../tests/graph_compute.agni), graph workloads, async dependencies, exports and the Vortex demo fixture. The demo retains the three-pass, zero-culled, two-transient assertions where applicable. |
| R16 | Pass · W L | [Shadow scene](../samples/lit_shadow_3d/src/main.agni) passed Null, Windows image parity and cleanup faults. Both Windows native windowed runs passed four frames. A separate private release build requested a resize after frame one, observed 704×512 after depth replacement and finished eight frames on each Windows backend. Linux Vulkan used software. |
| R17 | Pass · W L V | Downstream builds, C11, C++20/23, panic and host checks, 817 D3D12, 1,368 Win32 and 1,346 Linux layouts. See the link guard note below. |
| R18 | Partial · B T U | Correctness, source counts, allocation observations and Windows code comparisons passed. Quiet timing blocked during other workloads. Native workload coverage remains open. |

## Executable comparisons and ownership

* Run T for the [explicit tutorials](../tests/fixtures/tutorials/) and [current tutorials](../samples/tutorials/tests/). The first three produced byte-identical ordered Null traces including uploads, barriers, push payloads, submissions and waits. The idle wait remains at teardown. Tutorial 04 keeps direct async presentation because it has no drawing commands.
* Build the shadow sample from the reference and candidate with `agni test --offline --locked --release --manifest-path samples/lit_shadow_3d/agni.toml`. The original stage assembly and generated lit and depth factories borrow bytecode and caller vertex layout. Neither submits. The sample owns the scene, records both passes and retires against the actual graphics receipt. An uncertain handoff goes to device teardown.
* U exercises [image replacement and glyph regions](../tests/fixtures/veyl_upload.agni.in) on both implementations. Both publish after submit. The frame ring can wait for slot reuse. Dedicated staging remains explicit for oversized groups. [Failure cases](../tests/fixtures/veyl_failures.agni.in) use a private source copy. No test switch enters the renderer.
* The direct and borrowed retirement calls in R11 consume each owner immediately without submission, polling or implied queue join. R13 compares explicit skip with consuming cancellation. Starting a frame spends one timeout budget across slot and acquisition. Cancel abandons the list and skips the image. Errors after a queue handoff follow R14.

The same Agni installation regenerated byte-identical Windows headers from both trees and `llvm-readobj --coff-exports` found the same 68 names. The previously checked-in header came from an older driver banner. Its guard suffix changed from `d1284baf75e0602c` to `8ba653be610cf062`. Rebuild the host with the matching generated header and library.

## Cost observations

The upload replay recorded 12 cases, 10 submissions, 14 copies, 24 barriers and 23,757 identical logical bytes. The normalized comparison ignores source buffer identity after checking its lifetime. Standalone staging fell from 10 buffers totaling 2,105,856 bytes to 2 totaling 1,049,600. The ring already reserves at least 524,288 bytes per slot. The exact fit uses it. Larger inputs still allocate. These are allocation totals, not peak memory or elapsed time.

Windows release objects for D3D12 and Vulkan reached the same HAL calls. The typed success paths used 8 instructions for triangle, 7 for graph triangle and 8 for compute versus 16, 15 and 12 with manual packing. A raw borrowed slice still saves one comparison and one branch. No successful typed path adjusted the stack. Direct and borrowed Null buffer and graphics pipeline retirement matched including relocation targets. Replacing a depth descriptor intermediate removed a 744-byte stack frame and a 656-byte copy. The final constructor had 76 instructions and no call.

| Handwritten scope | Code lines | Imports | Unsafe blocks | All loops | Selected descriptor fields | Error arms or returns |
|---|---|---|---|---|---|---|
| Triangle | 181 → 111 | 42 → 23 | 1 → 0 | 1 → 0 | 17 → 0 | 3 → 4 |
| Compute | 216 → 153 | 31 → 26 | 2 → 0 | 4 → 2 | 19 → 2 | 3 → 4 |
| Graph | 259 → 230 | 51 → 42 | 1 → 0 | 4 → 3 | 16 → 8 | 7 → 8 |
| Shadow | 1,337 → 1,220 | 81 → 69 | 1 → 1 | 20 → 18 | 17 → 3 | 16 → 32 |
| Veyl renderer | 1,067 → 1,136 | 72 → 73 | 5 → 5 | 9 → 9 | 10 → 10 | 73 → 79 |
| Upload subset | 295 → 363 | 0 → 0 | 0 → 0 | 7 → 7 | 1 → 1 | 22 → 28 |
| Texture cache | 394 → 430 | 23 → 25 | 0 → 0 | 6 → 6 | 5 → 5 | 17 → 20 |

Lexical counts remove blank lines and line comments and exclude shadow tests. Error arms and returns approximate cleanup complexity. The upload subset overlaps the renderer. The explicit oversized fallback and failure cleanup grew Veyl. Generated shader sources grew from 729 to 947 lines, the companion added 83 and Rhift sources including embedded tests grew from 51,586 to 52,304. Only the triangle reached a 30–50% reduction.

## Next measurement

B passed five harness tests. Manual and typed modes each checked 64 draws, dispatches and descriptor pairs, eight uploads with 4,096 bytes checked, and 256 delayed retirements and collections. This compares two paths in one build. It cannot establish whole-revision performance.

When the host is quiet, record the actual power state and run `python -IB tools/bench_api.py --measure prepared --out paired --pairs 10 --quiet-confirmed --power-state "ACTUAL POWER STATE"`. The [driver](../tools/bench_api.py) rejects load over 10% and batches below 0.5 ms. It takes control pairs first and caps the baseline p95 absolute paired difference at 5%. Excess noise invalidates the comparison. It reports median, p95 and a nonparametric paired median interval. Preserve the raw pairs and increase the even pair count if precision is insufficient.

Still unmeasured are native CPU and GPU timings, pipeline cold and warm cache behavior, sustained atlas and UI latency, multipass and reclamation costs, peak memory, and clean and incremental build and distribution costs. The optional co-recorded Veyl path remains deferred because immediate publication and external submission ownership require distinct cancellation semantics.
