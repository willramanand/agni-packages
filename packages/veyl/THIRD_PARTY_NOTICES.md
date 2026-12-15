# Third-Party Notices & Attributions

Veyl is an independent Crux-native UI engine and framework. Where specific rendering algorithms, data format codecs, or system library interfaces are adapted or dynamically loaded, their respective licenses and attributions are listed below.

## Adapted Algorithms & Specifications

| Component | Location | Attribution & License |
|---|---|---|
| Slug Quadratic Bézier Path Coverage | `src/render/path.agni`, `shaders/path_slug.slang` | Adapted from Eric Lengyel's Slug algorithm ("GPU-Centered Font Rendering Directly from Glyph Outlines", JCGT 2017) and Zed Industries GPUI (#66809), Apache-2.0 / MIT. |
| Analytic Rounded-Box Shadow Blur | `shaders/common.slang`, `src/render/backend.agni` | Adapted from Raph Levien's fast analytic blurred rounded-rectangle technique, Apache-2.0 / MIT. |
| Lossless QOI Image Codec | `src/render/image.agni` | Adapted from Dominic Szablewski's Quite OK Image Format (QOI) specification, MIT / MIT-0. |
| Flexbox & CSS Grid Layout Conformance | `src/layout/engine.agni` | Conformance cases informed by DioxusLabs Taffy (MIT) and W3C CSS Flexbox / Grid specifications. |
| RFC 1950/1951 DEFLATE & PNG Decoder | `src/render/image.agni` | Clean-room bounded implementation of W3C PNG (1.2) and IETF RFC 1950 / RFC 1951 specifications. |
| Geist & Geist Mono Fonts (Bundled Assets) | `examples/assets/fonts/` | Geist & Geist Mono by Vercel (`geist@1.7.0`), SIL Open Font License 1.1 (OFL-1.1). |

## Dynamically Loaded System Libraries (Not Bundled)

- **Windows:** Standard OS DLLs (`user32.dll`, `kernel32.dll`, `gdi32.dll`, `dwmapi.dll`, `shell32.dll`, `ole32.dll`, `imm32.dll`, `dwrite.dll`, `uiautomationcore.dll`).
- **Linux (`src/platform/linux/`):**
  - `libfontconfig.so.1` (HPND-style Fontconfig license)
  - `libharfbuzz.so.0` (Old MIT license)
  - `libfreetype.so.6` (FreeType License / GPLv2)
  - `libicuuc.so.74` (Unicode License v3)
  - `libxkbcommon.so.0` (MIT)
  - `libxcb.so.1` (X11 / MIT)
  - `libwayland-client.so.0` (MIT)
  - `libdbus-1.so.3` (AFL-2.1 / GPLv2+)
  - `libc.so.6` (GNU LGPLv2.1+)

## Build & Verification Tooling (Not Redistributed in Binaries)

- **Slang Shader Compiler (`slangc`):** Khronos / NVIDIA Slang (Apache-2.0 with LLVM Exception).
- **Crux Compiler (`cruxc` / `crux`):** Cairn / Crux toolchain.
