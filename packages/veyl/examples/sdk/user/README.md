# Sharing app.UserCard with C++ and C#

The producer exports `app.types.User` and `app.types.UserRole` to one checked edition 2 `types.uix`. Select `id: i64`, `name: string`, `email: string?` and `role: UserRole` in that order. The example expects viewer, editor and administrator with tags 0, 1 and 2. Keep the model source, native adapters and origin map on the producer side.

Run from the Veyl package directory with CMake 3.21 or newer, the SDK CLI and the checked export. Use a fresh output directory.

```sh
cmake -DTYPES=/build/export/types.uix -DVEYL=/sdk/bin/veyl -DOUTPUT=/build/published -P examples/sdk/user/publish.cmake
```

After checking the actual public fields and tags, the script creates `published/users` with the manifest, exported module, UserCard source and component metadata. Give the consumer that directory, a trusted prebuilt SDK archive for their platform, the `consumer` example directory and `tests/tools/verify_user_sdk.cmake`. No application or compiler checkout is required.

## Outside the checkout

Use an x64 host with a C++17 toolchain, Ninja, CMake and the .NET 10 SDK. Windows requires an x64 Visual Studio developer shell. Use native absolute paths for each argument and a new output directory.

```sh
cmake -DARCHIVE=/host/veyl-sdk.tar -DPACKAGE=/host/users -DCONSUMER=/host/consumer -DOUTPUT=/host/trial -P verify_user_sdk.cmake
```

The script checks the SDK inventory, restricts executable lookup, rebuilds the UI from the declared package mapping and compares component metadata byte for byte. It generates both wrappers with the installed Veyl CLI. The C++ host links the installed runtime. The C# example implements the SDK's application-owned host interface with the public x64 API tables and copies typed payloads inside the callback. Both programs mount the imported component, update the same keyed user, read each change and check three typed events for absent, present and empty email. Activation uses the headless debug API. Each host then unsubscribes, unmounts and checks that all handles have been released.
