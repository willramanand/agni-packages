# Assemble and verify the Veyl SDK

Run from the Veyl package root. The producer requires the installed Agni toolchain on PATH, CMake 3.21 or newer and GNU tar on Linux. The build is native and offline. Choose new directories outside the checkout for each attempt.

For projects with `[veyl]` in `agni.toml`, the compiler checks four newline-terminated lines in the SDK’s `VERSION` file. They contain `Veyl <version>` (stable version 0.3.0 or newer), the exact interface marker `UIX SDK 2`, the native platform (`Windows` or `Linux`) and the exact output of `agni --version`. Older three-line SDKs must be rebuilt. Build the SDK with the same Agni release and native platform as the consuming project. Set `AGNI_VEYL_SDK` to the absolute path of the extracted `veyl-sdk` directory.

```sh
cmake -DOUTPUT=/absolute/path/to/release -P tools/sdk/build.cmake
```

To select a specific toolchain pass `-DAGNI=/absolute/path/to/agni` before `-P`. Both the CLI, including native binding generation, and the shared library build in Release with one code-generation worker. A separate temporary manifest gives the runtime its shared-library entry. The ordinary Veyl library and renderer project remain unchanged.

Distribute only the resulting `veyl-<version>-<platform>.tar` with its reported SHA-256. The `work` directory contains producer inputs and intermediate files. Archive members come from an explicit file list, are sorted and carry fixed timestamps. Publish a matching SDK for each supported target. Record the generating commit, OS, architecture, compiler and archive checksum with the release.

## External verification

Copy `tests/tools/verify_sdk.cmake` and the trusted archive to an unrelated directory. Use a fresh output path. The test machine needs CMake, Ninja, a C++17 compiler and its usual build tools. Use the Visual Studio x64 developer shell with the Windows SDK and dumpbin, or Linux with GCC, binutils and ldconfig. The test does not invoke Agni, Python, a checkout or a network service.

```sh
cmake -DARCHIVE=/absolute/path/to/veyl-0.10.0-Linux.tar -DOUTPUT=/absolute/path/to/empty-run -P verify_sdk.cmake
```

The script restricts PATH, clears tool overrides, verifies every SDK checksum, relocates the installation and moves the example to its own directory. It builds from UIX and C++ source in Release, checks the deployed file inventory and runtime dependencies, moves the SDK and build directories aside and executes the installed application with an empty PATH. The final line must report `Selected 701 (Display), received 1 event`. This proves a headless C++17 integration. Separate release checks cover graphics, accessibility, and the other language bindings.

See [the consumer guide](../../docs/guides/standalone-sdk.md) and [metadata reference](../../docs/reference/component-metadata.md).
