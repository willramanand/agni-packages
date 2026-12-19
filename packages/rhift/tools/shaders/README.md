# Build application shaders with Agni and Slang

From the Rhift package root, use the [first window](../../samples/first_window/) as a working example. Its [manifest](../../samples/first_window/agni.toml) names the entry points in [shaders/triangle.slang](../../samples/first_window/shaders/triangle.slang).

```toml
[tool.slang.triangle]
vertex = "vs_main"
fragment = "ps_main"
```

With a version of Agni that forwards project arguments after `--`, run

```sh
agni run --manifest-path tools/shaders/agni.toml --offline --locked --release -j 1 -- --project samples/first_window --release
```

The first `--release` builds the tool. The second selects the application profile. The tool finds Agni through an absolute `AGNI_BIN` or PATH. It checks all program declarations first, verifies each lock, regenerates stale programs and then runs `agni build` offline with the application lock. A matching lock skips Slang. Ordinary `agni build` uses the saved outputs and never runs this tool. Run the project command after editing shader sources.

The tool can also be built once and run directly. On Linux omit `.exe`.

```sh
agni build --manifest-path tools/shaders/agni.toml --offline --locked --release -j 1
./tools/shaders/.agni/build/release/rhift_shader.exe --project samples/first_window --release
```

## Outputs and checks

Each `[tool.slang.NAME]` needs a unique Agni module identifier that is a portable filename. Use `shaders/NAME.slang` as input. Commit `src/shaders/NAME.agni`, `NAME.lock` and both stages in DXIL and SPIR-V together. Import `shaders::triangle as shader` and use `shader::Push` with `shader::pipeline(format)`. No generator or reflection data is linked into the application.

```sh
./tools/shaders/.agni/build/release/rhift_shader.exe --verify-lock --source samples/first_window/shaders/triangle.slang --out samples/first_window/src/shaders --program triangle --vertex vs_main --fragment ps_main
```

* `--verify-lock` checks source, module and blob hashes against the lock, entry names, profile, pinned digest and container headers. This portable check does no compilation.
* `--check` compiles and compares every output byte without installing files. Use it to catch emitter changes even if the lock still matches.
* `--build` compiles and replaces changed files only. All four compilations, validation, reflection and destination checks for a program complete before installation. Each file is replaced atomically with the lock last. A failure can leave earlier programs updated. Rerun the check after interrupted writes.

## Supported profile

Generation and full comparison use the pinned Windows tools in `.local/toolchain` and [shaders/dependencies.json](../../shaders/dependencies.json). To override these locations set absolute `RHIFT_TOOLCHAIN_DIR` and `RHIFT_SHADER_PINS`. Update `PINS_SHA256` in [compiler.agni](src/compiler.agni) when updating the LF pin document. Regenerate affected locks and run the full comparison.

Use one self-contained Slang file per program. Each stage must report that file as its only source dependency. The targets are DXIL shader model 6.0 and SPIR-V 1.6 for Vulkan 1.3. The vertex stage takes `uint SV_VertexID` and returns `float4 SV_Position`. The fragment stage takes no input and returns `float4 SV_Target`. Supply one named push record at `b0`, space 0, with 1 to 32 tightly packed 32-bit float, signed or unsigned numeric fields, including vectors of two to four elements. Occupied bytes must fit 128 bytes. Both targets must agree on field offsets and occupied range. Generated static assertions verify the Agni representation.

Other interfaces, includes, additional bindings and compute programs are outside this profile.

## Bundled shader catalog

Run these commands from the Rhift package directory. The same Agni executable handles application modules and the checked-in [catalog](../../shaders/). Neither mode requires Python.

```sh
agni build --offline --locked --release -j 1 --manifest-path tools/shaders/agni.toml
agni test --offline --locked --release -j 1 --test-jobs 1 --manifest-path tools/shaders/agni.toml
./tools/shaders/.agni/build/release/rhift_shader.exe --catalog --verify-lock
```

On Linux omit `.exe`. Portable verification checks the pin document, reconstructs the canonical schema 1 lock from the fixed inventory, validates binary containers and compares the entire lock byte for byte. It requires no Slang installation. The lock covers 15 sources, 54 binaries, 15 reflection modules and the program companion. The DXIL target in this schema records the default profile. [The stage table](src/catalog_model.agni) selects shader model 6.5 for both mesh-triangle stages and the ray-query compute stage.

On Windows, use the pinned tools for both of the following operations.

```powershell
$shader = './tools/shaders/.agni/build/release/rhift_shader.exe'
& $shader --catalog --build
& $shader --catalog --check
agni test --offline --locked --release -j 1 --test-jobs 1 --manifest-path shaders/agni.toml
agni test --offline --locked --release -j 1 --test-jobs 1 --manifest-path shaders/programs/agni.toml
```

`--build` snapshots the pinned tools once and compiles all 27 stages serially for both targets. Each stage must have one source dependency. Each SPIR-V binary passes the pinned Vulkan 1.3 validator. The generator checks both reflection documents before producing [neutral modules](../../shaders/src/) and the [descriptor companion](../../shaders/programs/src/lib.agni). It checks the source bytes again, preflights all destinations and replaces changed files atomically, with the lock last. Rerun after any interrupted update. The generator refuses to overwrite handwritten Agni modules.

`--check` first verifies the committed lock, then compiles into scratch space and compares every output byte without changing the checkout. Linux reports an error for both regeneration modes. Use `--verify-lock` there.

The catalog covers graphics, compute, mesh, depth-only and bindless fixtures. It checks 32-bit numeric scalar/vector blocks, push ranges up to 128 occupied bytes, uniform blocks up to 1,024 fields, resource register mappings and entry usage. The generated adapters for triangle, compute fill and lit shadow also check their supported input signatures, binding visibility and variant composition. Extend the native stage and reflection tests when adding a new interface.
