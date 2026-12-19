# Use the standalone Veyl SDK

Extract the archive for your native platform into an empty directory. The extracted `veyl-sdk` directory is movable. Its four-line `VERSION` records the stable Veyl package version, the `UIX SDK 2` interface marker, the native platform and the producer compiler identity. Agni projects require Veyl 0.3.0 or newer and an exact platform and compiler match. Replace any earlier three-line SDK with a matching distribution. `SHA256SUMS` lists the packaged files. Keep the license notices with redistributed binaries.

## Build the included C++17 application

Use CMake 3.21 or newer, Ninja and a native 64-bit C++17 compiler. On Windows use an x64 Visual Studio developer shell with the Windows SDK installed. On Linux use GCC or Clang, a compatible C++ standard library and a glibc system compatible with the producer. The C++ application needs neither Python nor Agni. The Veyl CLI includes the binding generator.

Run the following commands from the directory containing `veyl-sdk`. Replace `/absolute/path/to/veyl-sdk` with its full path. The source project may also be copied to your own directory.

```sh
cmake -S veyl-sdk/examples/settings -B host-build -G Ninja -DCMAKE_BUILD_TYPE=Release "-DVeyl_DIR=/absolute/path/to/veyl-sdk/lib/cmake/Veyl"
cmake --build host-build --parallel 1
cmake --install host-build --prefix app
cd app
```

Run `./settings` on Linux or `.\settings.exe` on Windows. A successful run prints `Selected 701 (Display), received 1 event`. This is a headless ABI demonstration. It mounts the component, edits a row by key, activates the new label, reads the selection and verifies delivery and cancellation. It needs no graphics SDK or display server.

The installed application directory contains the executable, the matching shared runtime and `settings.uib`. Start in this directory so the example can open the relative bundle path. The build uses a static MSVC runtime on Windows. The Linux executable searches its own directory for `libveyl.so`. Applications that choose a different C++ runtime must provision its libraries.

## Integrate another host

The CMake package supplies `Veyl::cli` and `Veyl::runtime`. The runtime target sets the public include path and `VEYL_SHARED`. Windows links with `lib/veyl.lib` and loads `bin/veyl.dll`. Linux links with `lib/libveyl.so`. Package the matching library with your application. Supply `include` to C11 and C++17 compilers. The optional C# and Agni veneers live in `bindings`.

With the SDK's `bin` on PATH, run the following from a writable copy of `examples/settings/ui`.

```sh
veyl check veyl.json
veyl build veyl.json -o settings.uib --meta-dir meta
veyl bindgen --meta meta/sample_settings.meta.json --lang cpp --out Settings.hpp
```

For a different component, select its metadata from the actual build output as shown in `Generate.cmake`. The native generator accepts `--lang c`, `--lang cpp`, `--lang csharp` and `--lang agni`. Consult [the metadata reference](../reference/component-metadata.md) for type and lifetime rules. Rebuild the wrapper when the interface changes.
