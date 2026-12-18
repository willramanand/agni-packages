# Reproducing Rhift bindings

Use Python 3.11 or later from the Rhift package directory. Use a checkout
with LF endings. Run the native commands once on Windows x64 and once on
Linux x64. Each host needs an Agni toolchain with `bind-c` generator 10
and the headers and registry from Vulkan SDK 1.4.341.1.

| Host | Reviewed inputs | Generated modules |
| --- | --- | --- |
| Windows | Windows SDK 10.0.26100.0, LLVM 23.1.1, `VULKAN_SDK` | `d3d12` including DXGI, `win32` |
| Linux | Ubuntu clang 23.1.8, system and XCB headers, `RHIFT_VULKAN_SDK_LINUX` | `linux` |

The SDK variables point at a root containing `Include/vulkan/vulkan.h` and
`share/vulkan/registry/vk.xml`. Even a change in the recorded Clang build
can require review. The complete native manifests identify exact inputs.
Use `python3` on Linux when appropriate.

## Verification

```sh
python -I tests/test_gen_bindings.py
python -I tools/gen-bindings.py --verify-layout --agni agni
python -I tools/gen-bindings.py --check --agni agni
```

The offline tests exercise all three modules. The layout gate verifies the
shared lock, reconstructs every raw pair, checks the COM invariants and
compares this host's derived record layouts to the C manifests. The last
command also reruns the native generator and checks byte equality of both
files for each host module. Use `--work-dir PATH` to keep a fresh scratch
directory under PATH for inspection, including the raw and derived stages.

## Regeneration

1. Run `python -I tools/gen-bindings.py --generate --agni agni` on each host.
   The generator validates all inputs and derived layouts for that host before
   writing its files. On Windows it checks the COM invariants before and after
   the transformation. Each run leaves the shared lock untouched.
2. Combine the three `.agni` files and their unmodified `.bind-c.toml` files
   in one checkout. If using two checkouts, copy each host's pairs as binary
   files to the same relative paths. Run
   `python -I tools/gen-bindings.py --finalize-lock` once on the combined tree.
   This offline step checks every pair and the overlay before writing schema 2.
   It cannot attest that a native compiler was run on either host.
3. Verify the combined tree on both hosts as above. Commit both host outputs
   and `bindings.lock.json` together after all checks pass.

## Raw and derived provenance

The binder's `output` digest describes the exact raw module. Its native
`.bind-c.toml` remains untouched alongside the derived source. Schema 2
records that digest verbatim plus the raw SHA-256, byte count, target and
reviewed policy digest in `raw_inputs`. The `files` entries cover the three
derived modules, the three native manifests and the COM overlay. To export
the original three source and manifest pairs without a compiler, run
`python -I tools/gen-bindings.py --recover-raw PATH` with a new directory.
Recovery verifies the lock, reverses the additions, checks the raw pins, then
reapplies the policy and requires exact equality with the shipped source.

The reviewed transformation adds OS attributes to Vulkan modules and
preserves the historical Rhift trait choices. It leaves all 216 Agni structs
in D3D12 unchanged, including 215 sealed COM interfaces. C records receive
`Copy`. Only `VkExtent3D`, `VkQueueFamilyProperties`, `VkExtensionProperties`
and `VkLayerProperties` also receive `Plain`. C enums receive `Copy, Plain`
and distinct Vulkan handles receive `Copy`. The policy preserves method bodies
including explicit COM argument moves.

Each receipt pins the exact raw source and native manifest by SHA-256.
A separate SHA-256 covers the original reviewed inventory of 1,069 D3D12,
1,752 Windows Vulkan and 1,729 Linux Vulkan declarations. Sort by name
and concatenate one UTF-8 line per declaration with tabs between the kind,
name, lowercase SHA-256 of the full raw `DECLARATION` match, and the exact
trait spelling or `unchanged`. Every line ends in LF. Duplicate names fail.
Neither generation nor lock finalization updates these pins.

For a toolchain or SDK update, retain the old recovered pairs and generate
new raw pairs in scratch. Inspect header, declaration, layout, method,
skip-list and manifest differences against them. Review ownership, padding,
bit validity and OS scope per changed type before changing the source pins,
policy or its digest. A matching name alone cannot authorize a trait.
Review COM or overlay changes separately. Repeat the full two-host procedure.
