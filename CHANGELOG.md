# Changelog

## Unreleased

- feat(weft)!: remove legacy `Bindable`, `FromParam`, `EmptyInput`, unified dispatch, and `_v2` registration APIs; promote canonical unversioned names, modular `controller_{plan,invoke,discover,export}`, `AppExtractor`/`ExtractorRegistry`, `after_config<T>`/`ConfigRegistrar`, `OutcomeDesc`/`WEFT_*` diagnostics, canonical OpenAPI 3.1 + `openapi_diff`, `RouteHandle`/`Created::at`, 3-state `PatchField<T>` + RFC 9110 `IfMatch`, native async `AsyncRequestFrame`/`AsyncFilter`/`AsyncMiddleware`, `RequestBudget`/`OpsFrameState`, opt-in `rate_limit`/`admission`, `sse`/`StagedUploadFile`, standalone `tools/weft_cli` (W12/W13 client codegen), `examples/hello_server` real listener, and `samples/contacts_api` (in-memory + SQLite 3.54.1)
- feat(weft): add `HostBuilder.allow_hosts` (`AllowedHostsConfig`), `ValidatorRegistry` / `HostBuilder.add_validator<T>`, controller `@UseRateLimit`/`@ReplaceRateLimit`/`@UseAdmission`/`@AdmissionClassAttr` reflection, `record_route_export_view`, dual sync+async `trusted_proxies`/`cookie_session_refresh`/`install_async_auth_middleware`, bounded JSON nesting + strict `.json_partial` 415 enforcement, `TestRequestBuilder.send_async`/`send_async_with_context`, OpenAPI 3.1 golden fixture (`tests/fixtures/openapi_golden.json`), and `docs/migration-guide.md`

## 0.12.1

- fix(rhift/capi): update panic-allowlist for AtomicShared.get/header split ([aa2a3078d](https://github.com/willramanand/agni-packages/commit/aa2a3078d7bb7ff8ae62621e26288dc6a74be6d9))
- chore: update first\_party\_limits file\_length.total (+2 for yaml typed decode fix) ([a0a14dd29](https://github.com/willramanand/agni-packages/commit/a0a14dd29a6cfe90d6c9e69ab914f8a60de92b7e))
- ci: pin Agni compiler to ccc63c307 (runtime optimizations + stdlib audit remediation) ([54d63b3c4](https://github.com/willramanand/agni-packages/commit/54d63b3c48ed074f56681c0207e3734ae4eb7507))
- fix(yaml): use statement if for meta::Field.default check in Decode ([fc66ea108](https://github.com/willramanand/agni-packages/commit/fc66ea10842b5f80965038e89bd34a1446a6d248))

## 0.12.0

- fix(veyl/examples): handle text/IME CanvasEventKind variants in node\_graph sample ([400028e46](https://github.com/willramanand/agni-packages/commit/400028e46df4f0c7a527debb4606344a744ce393))
- fix(veyl): gate test-only imports in desktop\_host\_test with &#64;build::test ([27352998f](https://github.com/willramanand/agni-packages/commit/27352998f8b0e14405d571da3c6312642931c893))
- chore(ci): update first-party audit limits for veyl fixes ([8ee8b938c](https://github.com/willramanand/agni-packages/commit/8ee8b938c344b6f42a39f890447d634dd1260eff))
- refactor(veyl): prefer MouseButton enum over redundant button constants ([8ed34bcfe](https://github.com/willramanand/agni-packages/commit/8ed34bcfeb55a4dafd6ba84f0b186129dbf2d96f))
- style(veyl): format modified files with first-party profile ([ae15748ec](https://github.com/willramanand/agni-packages/commit/ae15748ecdba4d6a96909846dca4e7e67395967e))
- feat(veyl/linux): wire button mapping, cursor, text measure, capture, resize retry, and exports ([541bd54f9](https://github.com/willramanand/agni-packages/commit/541bd54f9ddad6f2432ff8ef5e7ab91e5c40433a))
- fix(veyl): win32 host buttons, cursor, text measure, capture, and HiDPI resize ([87979d9e9](https://github.com/willramanand/agni-packages/commit/87979d9e95d1c8c8a3b5059f0fa0802ac4c37e29))
- feat(veyl/host): add cursor API, canvas Tab capture, text/IME routing, pointer capture, and DPI resize ([2fb736e9a](https://github.com/willramanand/agni-packages/commit/2fb736e9a41830c84445fe76c1ca755e8ad72649))
- fix(veyl): preserve canvas IME caret rect and set BackendTextSync line\_height ([ef289ffc4](https://github.com/willramanand/agni-packages/commit/ef289ffc488c107119ac8c1e64417bee15ce04ae))
- fix(veyl): reset full node style on class toggle reapply ([ef1b7f221](https://github.com/willramanand/agni-packages/commit/ef1b7f221695c4a0b073d3b09067f7e4e7b3c4e0))
- feat(veyl/canvas): add MouseButton, CursorShape, capture\_tab, text/IME events, and multiline wrapped text ([990ff805d](https://github.com/willramanand/agni-packages/commit/990ff805da111ac5e60c8861f4f98b1b53afa54d))
- feat(veyl/win32): add middle mouse button, capture tracking, and WM\_CHAR surrogate combining ([cba1c03b2](https://github.com/willramanand/agni-packages/commit/cba1c03b21f814ad1709b4938e14ed4b205e1cfc))

## 0.11.0

- chore(rhift,ci): document bounded cast for W0925 and update first-party audit limits ([1aadf71d4](https://github.com/willramanand/agni-packages/commit/1aadf71d427367b566c8a0455ee3bb55735b06dc))
- feat(rhift): add per-pass GPU timestamps via GraphCommandPass/GraphComputePass.write\_timestamp and FrameGraph.execute\_timed (FR-925) ([c1a607bc1](https://github.com/willramanand/agni-packages/commit/c1a607bc10436371c7f9a3516be392bfb658042e))

## 0.10.2

- docs(packages): overhaul all 25 first-party READMEs and add concise verified examples ([7a257420b](https://github.com/willramanand/agni-packages/commit/7a257420b36e175fc6965dd421ec7af34c69bdf1))

## 0.10.1

- ci(publish): skip todo\_api binary sample in release build loop (requires un-staged vendored C libs) ([ad2034373](https://github.com/willramanand/agni-packages/commit/ad20343734a5602f7ff292a0ce61793cf987bf26))
- docs(rhift): use line comments for in-body safety notes (W0701) ([fba72ae91](https://github.com/willramanand/agni-packages/commit/fba72ae913762e3e07d0bc73d5e3ad7c90dfc326))
- test(rhift): document bounded narrowing casts in volume upload test for W0925 ([f131c3217](https://github.com/willramanand/agni-packages/commit/f131c3217fb00100429d5aa38f2d0cb5fe2f840b))
- fix(rhift,veyl,seam,ci): 3D volume uploads, D3D12 lifecycle lock, narrow CAPI allowlist, release CI gate, and test fixes ([4d90f49ad](https://github.com/willramanand/agni-packages/commit/4d90f49ade99961c4b4a59f4e88321f7f9832597))

## 0.10.0

- fix(loom,veyl,rhift): clean unused imports and make rhift C ABI release paths panic-free ([74b7cb16e](https://github.com/willramanand/agni-packages/commit/74b7cb16ef06f7eed39c88ed3438a50f7630367d))
- feat(rhift,veyl): sync Vulkan undefined barriers, reuse D3D12 probe devices, add canvas text typeface options ([2b20bc609](https://github.com/willramanand/agni-packages/commit/2b20bc6091644299b76bcba2cf568b4775519c57))

## 0.9.0

- style(veyl): format test files with agni fmt ([45c148636](https://github.com/willramanand/agni-packages/commit/45c1486361c09d231324183b389a5ce4b77a0642))
- test(veyl): fix RendererConfig initialization, linear match, and binding shadow ([5da32f25c](https://github.com/willramanand/agni-packages/commit/5da32f25c7d987e8dcd51eaa3f4c24f388c05423))
- feat(rhift,veyl)!: 3D view WSize, structured storage UAV, indirect &amp; combined depth-read barriers, Vulkan shaderInt16, UiRenderer abandon, canvas text options, and image ID return ([1b6571dc6](https://github.com/willramanand/agni-packages/commit/1b6571dc602aa33bafbaeb9c082534beed1de01d))
- chore(audit): update packages first-party audit baseline for PQC additions ([1ccb126ab](https://github.com/willramanand/agni-packages/commit/1ccb126ab8cca271ba66f86f9f729ad92d74b59f))
- feat(weft,loom,cord): add ML-DSA JWT auth, H3/HTTPS policy configs, and typed policy tests ([5c53b123c](https://github.com/willramanand/agni-packages/commit/5c53b123c83873844241099a88a987d82386cb67))
- feat(transports): enforce PQC TLS policies in redis, smtp, sql-wire, sql-odbc, s3, and tally ([e2320d432](https://github.com/willramanand/agni-packages/commit/e2320d432174514d67525f16de3ab73031b4e949))
- feat(quic,http3): enforce std::net::tls\_policy hybrid KEX and ML-DSA peer auth ([26293d7c7](https://github.com/willramanand/agni-packages/commit/26293d7c798f0ff7bcdebbef81efa4d74989a594))
- feat(knot,syn): add RFC 9964 ML-DSA JWS/JWT/AKP JWKS and Syn seed-only key custody ([c85836bf5](https://github.com/willramanand/agni-packages/commit/c85836bf55e655a5095c704518fca7941300fdb3))

## 0.8.1

- refactor(rhift): reuse D3d12WindowProbe in Vulkan VkWindowProbe ([c67fee4de](https://github.com/willramanand/agni-packages/commit/c67fee4de9db997631bf16db3c50f2d0eda01e48))
- ci(publish): pin Agni v0.12.1 ([5d61eecfd](https://github.com/willramanand/agni-packages/commit/5d61eecfd83cf471a04d8a7d7934efc9d45796b1))
- fix(rhift): detect minimized Win32 window in Vulkan begin\_frame (FR-311) ([f2e75bab3](https://github.com/willramanand/agni-packages/commit/f2e75bab3f4ae5d6cdc39cd1431300fea7f6d7d8))

## 0.8.0

- docs(rhift): document &#64;fails cases on create\_graph\_bind\_groups ([a2e473319](https://github.com/willramanand/agni-packages/commit/a2e4733192f86ba7a7e7b596584d3391ff4e22a1))
- fix(veyl,ci): update policy test counts, Linux host cfg access, fmt, and doc comment ([d5e954100](https://github.com/willramanand/agni-packages/commit/d5e954100a37661b123cd30ecf9692dcf47be83e))
- ci(publish): pin Agni v0.12.0 ([8b0672fce](https://github.com/willramanand/agni-packages/commit/8b0672fce2ded2df136f8d8ad3be60965147fca7))
- feat(rhift,quic,veyl): Kiln batch 3 validation, barriers, graph, TLS trust, close/reset, UiRenderer, multi-scene, input ([43cbf329a](https://github.com/willramanand/agni-packages/commit/43cbf329ae9bd180af0aaa4975f21aa75195977f))
- fix(veyl): remove unused std::option/std::result imports flagged by Agni 0.11 lint ([e19500130](https://github.com/willramanand/agni-packages/commit/e19500130a17aed2351372f804328ddc58af96c3))
- style(seam): reformat test spawn() calls for Agni 0.11 formatter ([47d6aebae](https://github.com/willramanand/agni-packages/commit/47d6aebae8cd1f8e83c9b7a946d340c7e376c492))
- style(seam): reformat method spawn() calls for Agni 0.11 formatter ([dd9581f27](https://github.com/willramanand/agni-packages/commit/dd9581f274cd6b312ceb1715f4baf752f9bd8843))
- ci(publish): pin Agni v0.11.1 (-fPIC embedded runtime) ([2aab0afdc](https://github.com/willramanand/agni-packages/commit/2aab0afdc1e93b35b5aa44ccff26ad32d50fbc23))
- ci: pin Agni v0.11.0 (951df9be3) ([a9c2722ef](https://github.com/willramanand/agni-packages/commit/a9c2722ef9a9a96636f32a2b4f3443ab8202a3be))
- feat(quic,rhift): Kiln batch 2 retry validation, always-retry, swapchain latency, Vulkan wait/LUID/VRAM, and D3D12 minimized detection ([73354a344](https://github.com/willramanand/agni-packages/commit/73354a34430535605ea41d803e04454a4e63daea))

## 0.7.0

- docs(veyl): document pub(pkg) canvas command and external texture descriptor items ([808308992](https://github.com/willramanand/agni-packages/commit/8083089927dae9154950af68f08d8f29f3d0bd12))
- chore(veyl): resolve first-party lint diagnostics in canvas tests, sample, and bench ([248350c41](https://github.com/willramanand/agni-packages/commit/248350c4175529973b9d094e017c403f153b9fa5))
- feat(veyl): add retained &lt;canvas&gt;, external textures, UIX unknown-tag errors, transform % translate, and async brightness probe ([2f9a894dc](https://github.com/willramanand/agni-packages/commit/2f9a894dce76b3a8c90c26980dbe5ced6b24fcf2))
- feat(quic): expose ConnStats and stream/datagram progress events ([faa25222b](https://github.com/willramanand/agni-packages/commit/faa25222ba052fa994c037848b64e974d834abbc))
- ci: parallelize policy/doc gates and cache LLVM, ccache, and aws-lc ([ae527341e](https://github.com/willramanand/agni-packages/commit/ae527341e022a607ec1c496e4597e3e1469b6ed0))

## 0.6.0

- ci: pin released Agni main 99fb43a20 and exclude agni-fmt.toml from release triggers ([8f3bc575e](https://github.com/willramanand/agni-packages/commit/8f3bc575e7190d2b464a62861b7128b7b8ff5e36))
- ci: pin agni feat-oo-syntax-inference for Linux validation ([af4a37087](https://github.com/willramanand/agni-packages/commit/af4a37087dd4d86b38247b02e4a0fb641c8bc5ee))
- feat(packages): enforce first-party lint/fmt profiles and API Design Standard Edition 1 ([2ccfb9c8d](https://github.com/willramanand/agni-packages/commit/2ccfb9c8d3b7c4f72ab36f6ff81838d686b5b3dd))
- chore(packages): migrate all 50 first-party projects and generators to Beta2026 OO-syntax ([e27156b82](https://github.com/willramanand/agni-packages/commit/e27156b828e1864d923bcde294e1ba4e0a27ab24))
- docs: share purpose-based branch naming across coding agents ([f5d469a5e](https://github.com/willramanand/agni-packages/commit/f5d469a5eeeff8a5d643e633ea6531b419d5bce2))

## 0.5.1

- fix(packages): validate native conversions and require clean compiler reports ([b68568b43](https://github.com/willramanand/agni-packages/commit/b68568b43e801cde652be31db4d06ff7ff72062e))

## 0.5.0

- fix(veyl): type showcase modes and surface loading, presentation and snapshot failures ([287d2db15](https://github.com/willramanand/agni-packages/commit/287d2db153b8946e4e47eaeac7371758450bbe0c))
- fix(packages): regenerate fixed-width COM results and enforce Veyl fixture failures ([30199ab4d](https://github.com/willramanand/agni-packages/commit/30199ab4dd117f25b53315ef719ef1654f8309bc))
- docs(rhift): record typed handle and root parameter migrations ([8fe18c5c0](https://github.com/willramanand/agni-packages/commit/8fe18c5c08a9d7ab2fcfa2683cd2763525c72688))
- feat(packages)!: adopt typed SQL columns and simplify graphics, UI and driver code ([836471ac6](https://github.com/willramanand/agni-packages/commit/836471ac6556e2b4693175a4fa3ba262a99a0cd8))

## 0.4.0

- ci: verify packages with the lean UUID import closure ([4e00e5233](https://github.com/willramanand/agni-packages/commit/4e00e52336b4524064351ee56777dd54ac9a06df))
- feat(packages)!: use named wire and UI options and verify public contracts ([fa7d76cbf](https://github.com/willramanand/agni-packages/commit/fa7d76cbfb19ccaf6bd346b10d653a904949326f))
- docs(packages): explain application state, units and package helper contracts ([4f573e1ac](https://github.com/willramanand/agni-packages/commit/4f573e1ac818747c99486f07e258216d844fd1a6))
- fix(packages): handle optional Linux paths and enforce public source contracts ([c57f1d2f7](https://github.com/willramanand/agni-packages/commit/c57f1d2f7a4ce9e17bf44f5a5ae972683fee944b))
- feat(packages)!: adopt typed options and enforce first-party code quality ([b99e18bfe](https://github.com/willramanand/agni-packages/commit/b99e18bfef48f31fa6b281d4b7be0324cbcc77e5))
- fix(packages): apply strict checks to Linux backends and platform tests ([b2d135368](https://github.com/willramanand/agni-packages/commit/b2d135368a86ff5b95348a98b35038b76ca120cb))
- ci: install pinned LLVM archive verification tools for Linux builds ([0d92e71ed](https://github.com/willramanand/agni-packages/commit/0d92e71ede4eda3416d6ada2683c910665ea8cfb))
- ci: check every package with the pinned compiler and matching Veyl SDK ([ba4cbdedc](https://github.com/willramanand/agni-packages/commit/ba4cbdedc78786f81f75e5baab3bc67f6383fe9b))
- ci(packages): verify strict coverage and exclude local policy from archives ([ac7a3899c](https://github.com/willramanand/agni-packages/commit/ac7a3899cdb749e945821035e9baceaad59ad33f))
- refactor(sql-odbc): preserve cursor allocation metadata at lookup guards ([2a09be2c4](https://github.com/willramanand/agni-packages/commit/2a09be2c46bc6598810048b58c79774031cc78c9))
- docs(weft): name the WebSocket send error variant ([5522775ea](https://github.com/willramanand/agni-packages/commit/5522775ea94e9461b1c560fc71ab0851b30acd80))
- docs(syn): group failure details for the directory error type ([d293cc13d](https://github.com/willramanand/agni-packages/commit/d293cc13db3dc5187f9ad99823fef362534db1d6))
- fix(seam): keep palette focus above an open dialog ([fcb82234a](https://github.com/willramanand/agni-packages/commit/fcb82234a7e20994b32a5931b67cf1a533b261e4))
- refactor(packages): simplify control flow and preserve error and ownership boundaries ([f38f9bc7a](https://github.com/willramanand/agni-packages/commit/f38f9bc7aad6fed7cd1cf2f45615d60e8e4296f5))
- feat(policy): adopt strict checks in all 50 Agni projects ([f667d0736](https://github.com/willramanand/agni-packages/commit/f667d0736f49b007ef8f93764d0e94c3ce8c1dda))

## 0.3.0

- All 25 first-party libraries and the two Rhift backend bindings use the same version. Registry packages declare their dependencies using registry versions, and checkout examples retain local paths.
- Rhift includes the native shader catalog generator, typed window and frame APIs, and recovery tests for acquired images.
- Veyl supports typed UIX projects with the UIX SDK 2 interface. Install a native SDK built by the same Agni compiler for the same operating system.
- Package READMEs include installation commands. The [release workflow](docs/releases.md) verifies every archive before uploads begin.

<details>
<summary>Changes by commit</summary>

- Identify the UIX SDK 2 interface independently of the Veyl package version ([ebb095f66](https://github.com/willramanand/agni-packages/commit/ebb095f66f503fef96d9519dbae053d6a6a8f04f))
- Release public packages at 0.3.0 with repeatable offline lock regeneration ([5b5430bcc](https://github.com/willramanand/agni-packages/commit/5b5430bcceef026afd4904ee970dcadb4c02f67f))
- Preflight tracked first-party packages and verify immutable registry replays ([c57c91cea](https://github.com/willramanand/agni-packages/commit/c57c91cea9cd39af14315515d1ddb11f84947203))
- Generate the complete Rhift Slang catalog with the native Agni shader tool ([3e344137d](https://github.com/willramanand/agni-packages/commit/3e344137d65afa4b7bf6de928d429f439ff67377))
- Use the verified compiler SHA with corrected UIX symbol resolution ([f76613556](https://github.com/willramanand/agni-packages/commit/f766135568f4260f0666630cd51b136b77977bc5))
- Point the package roadmap to the native Rhift shader tool pins ([0716960e6](https://github.com/willramanand/agni-packages/commit/0716960e6692c6a934eceeb4ba0f202433b3f511))
- Validate package resolution with the UIX-capable Agni revision ([44ed722ff](https://github.com/willramanand/agni-packages/commit/44ed722ff4d3845de96bbde1404ff7e21161492d))
- Prevent Veyl presentation and resize after image cleanup failure ([d415544c3](https://github.com/willramanand/agni-packages/commit/d415544c3b645c2356c31718c12db1d7867b29ab))
- Retain close-only frame state after a failed explicit image skip ([fb03dc9e9](https://github.com/willramanand/agni-packages/commit/fb03dc9e9980e7ce870720cc658f853a7a0c0084))
- Show package exports and explain incremental UI and sidecar behavior ([020f2e3a9](https://github.com/willramanand/agni-packages/commit/020f2e3a953583ba73789f53c27e00e27ee8dae9))
- Use the pinned Rhift shader tools from shared and linked checkouts ([e6edefeff](https://github.com/willramanand/agni-packages/commit/e6edefeff8c6504e15b8a12ce0cb83bbcd5adfbe))
- Resolve SDK import libraries for C and C++ host tests ([173df5c13](https://github.com/willramanand/agni-packages/commit/173df5c13c14e4403eea88ba4b6ea1b208d38b70))
- Track committed child lifetimes and cancel scoped work on disposal ([bbfd74594](https://github.com/willramanand/agni-packages/commit/bbfd745948c2b5cfd92bc7969c744ae75abf0a73))
- Document UIX 2 project integration and use the public Fluent types module in Settings ([7399411d7](https://github.com/willramanand/agni-packages/commit/7399411d7a480e81d3f62c7ab885d3e5661a8780))
- Expose typed context updates, localized counts and headless component tests ([002e3e196](https://github.com/willramanand/agni-packages/commit/002e3e196aa2d2c0091536e943dc92d9819043e5))
- Use checked Lumen button variants and keyed tabs, budgets and logs in System Monitor ([5714af060](https://github.com/willramanand/agni-packages/commit/5714af0606225ea85707c64b6fbd89daf8281415))
- Use shared Fluent controls, native slider binding and keyed Settings tabs ([c2a938993](https://github.com/willramanand/agni-packages/commit/c2a93899338ae9cefe71c38835251f4239eec3a1))
- Navigate enabled tabs through projected content while respecting nested tab groups ([d09f40b88](https://github.com/willramanand/agni-packages/commit/d09f40b889ff36dc0b60a8fadca5cb2054421584))
- Publish typed request phases and recover a failed panel without replacing sibling state ([5c7948e9d](https://github.com/willramanand/agni-packages/commit/5c7948e9d666f8865ab0f2aa228b1e6c6180888b))
- Anchor projected branches and keyed rows at their owning slot ([862d26b54](https://github.com/willramanand/agni-packages/commit/862d26b542316eb9eec05a0c732b70924acf352b))
- Recognize UIX 2 declarations and offer source-aware edition fixes ([97c276752](https://github.com/willramanand/agni-packages/commit/97c276752954d79f37e9038ad487b5ab6d9489d6))
- Format parser-owned UIX whitespace and preserve comments during migration ([2adcff09e](https://github.com/willramanand/agni-packages/commit/2adcff09eb6b61828607a17585ba6ef135f85fe4))
- Drive Material tasks with keyed data, typed edits, local views and undo ([ae6fc5bf7](https://github.com/willramanand/agni-packages/commit/ae6fc5bf7f6d8af17ecea8997c43b7074cef3701))
- Use scoped Agni batches for typed local filtering and bounded paged views ([62a742048](https://github.com/willramanand/agni-packages/commit/62a742048810b4b959439a874ef4f1573e0b6d1e))
- Migrate Fluent and Settings declarations and expose checked package exports ([b0ae69dd9](https://github.com/willramanand/agni-packages/commit/b0ae69dd99ea35dfe05fd0fee51d32f4eabb1f2b))
- Migrate the Material package and Tasks project to explicit UIX 2 sources ([a1b8ea3fe](https://github.com/willramanand/agni-packages/commit/a1b8ea3fe776d27bb3c903eeab8e3d2ec8cf0fdc))
- Retain original V1 token and button projects for all three design systems ([ea4b83f0f](https://github.com/willramanand/agni-packages/commit/ea4b83f0f0862e3176be6a165c3f4a353152e9a3))
- Report the field name and rejected type on invalid UIX record fields ([643b44330](https://github.com/willramanand/agni-packages/commit/643b44330e7df04d0e7fe729dbaae92f77b8acae))
- Navigate cross-language UIX symbols against checked project source maps ([8b20e80f9](https://github.com/willramanand/agni-packages/commit/8b20e80f9f8af398396829f9176d1deff4c8d201))
- Stage compatible live bundle replacements across mounted windows before publication ([08bda8452](https://github.com/willramanand/agni-packages/commit/08bda8452cf1585ae1491bdffa8737099199ea80))
- Consume an exported User schema with isolated C++ and C# SDK hosts ([ca8ca001e](https://github.com/willramanand/agni-packages/commit/ca8ca001e76b544a5f017fb934dc85003316136e))
- Bind Agni model projections to native records and checked enum identities ([214a26eca](https://github.com/willramanand/agni-packages/commit/214a26eca1a1a8fa7ee8709eb2f56c16fd365175))
- Mount typed Agni props and own generated event and change subscriptions ([71b293d11](https://github.com/willramanand/agni-packages/commit/71b293d1189182d0bb897bf7fe196851c412179a))
- Retire subscriptions and cloned handles on immediate and deferred unmount ([f5beef376](https://github.com/willramanand/agni-packages/commit/f5beef37688267cc69f18af782355ac494f8ce8f))
- Report transitive UIX inputs and resolve explicit portable schema modules ([a120bcf8c](https://github.com/willramanand/agni-packages/commit/a120bcf8ccf895612d9a94d052c71e19b280dce4))
- Assemble a relocatable native Veyl SDK and exercise installed C++17 consumers without Agni ([4d25809cc](https://github.com/willramanand/agni-packages/commit/4d25809cc2f5f26bc8f007364e49d2f3f3ba972e))
- Retain imported components per keyed row through projection, reorder and disposal ([0c33e32c2](https://github.com/willramanand/agni-packages/commit/0c33e32c2aab52a4c3cf8512808677923fc9457e))
- Resolve Linux accessibility references by stable node identity across row changes ([abf3df34d](https://github.com/willramanand/agni-packages/commit/abf3df34d68268dfbeb90ec2a6daebc297b08519))
- Expose field errors, focus invalid inputs and discard superseded or unmounted form responses ([336a7a05c](https://github.com/willramanand/agni-packages/commit/336a7a05c5264ae414bda589456bde068458047f))
- Support keyed accessible tab lists with independent roving focus and selection ([857ea7cad](https://github.com/willramanand/agni-packages/commit/857ea7cad87bc70a6d0379a06586051a86eb0509))
- Align panel and other AT-SPI role numbers with the platform definitions ([acf93e611](https://github.com/willramanand/agni-packages/commit/acf93e61147b274dcf369cb3235553c40f84a999))
- Scope component references to live instances and restore keyboard focus after dialog dismissal ([6f2e9b947](https://github.com/willramanand/agni-packages/commit/6f2e9b9470aca584a5ea38c55a6a7872c4e70dbe))
- Exercise four generated clients against one Data 1.1 component and the live runtime ([883b459d9](https://github.com/willramanand/agni-packages/commit/883b459d935a2ac9d73c4bc9e837ac5c077cae38))
- Journal ordered model edits and update indexed keyed rows with atomic cross-instance rollback ([07514df7e](https://github.com/willramanand/agni-packages/commit/07514df7ead7672ffa7bb4fa8c420126119da082))
- Run the UIX Settings screen against bindable Fluent controls and verify style reload ([72cc34ff5](https://github.com/willramanand/agni-packages/commit/72cc34ff523983878cb34b7ba2a09dfd08d09556))
- Project typed caller content with checked lexical scope, fallback and keyed disposal ([6427bc676](https://github.com/willramanand/agni-packages/commit/6427bc676278f0984d2bfe28c40b6ae0751ce18b))
- Apply checked native disabled states, text placeholders and dynamic slider ranges ([3b9602115](https://github.com/willramanand/agni-packages/commit/3b960211552b357932a09b98f369f200e6d9fe97))
- Forward typed bindables through transactional owner writes and preserve active input across rollback ([bd481305d](https://github.com/willramanand/agni-packages/commit/bd481305da75d3334f352c3e5338364652daf63a))
- Generate typed records, optional values and event payload decoders for Data 1.1 consumers ([ef2c346f0](https://github.com/willramanand/agni-packages/commit/ef2c346f0b61fc773dd300274b0003bbe0352abc))
- Lower typed private UIX actions into bounded handler code with checked event subscriptions ([ba846c4f4](https://github.com/willramanand/agni-packages/commit/ba846c4f44d0676ae87ba195466fbd4ca5309f6d))
- Distinguish state change notifications from same-numbered events in managed and Agni adapters ([a33807f6f](https://github.com/willramanand/agni-packages/commit/a33807f6f3fbfed1b37b5e8fe0da7343fa1808f0))
- Exercise Data 1.0 and 1.1, enum events and disposal from a strict C11 consumer ([926e2ecfc](https://github.com/willramanand/agni-packages/commit/926e2ecfcea7b86ba7bee2e081b743bdaa96be15))
- Promote present values into matching optionals for assignment, event arguments and symmetric equality ([719973f1b](https://github.com/willramanand/agni-packages/commit/719973f1b010d5b3e6bc8655f5049735367216f8))
- Explain shared UIX contracts, source migration, publication and Data 1.1 lifetimes ([ba62a2f70](https://github.com/willramanand/agni-packages/commit/ba62a2f70850f8dfa6ea92842b0b634564312589))
- Negotiate Data 1.1 for record and optional values, row patches, range reads and revisions ([164a5f7b6](https://github.com/willramanand/agni-packages/commit/164a5f7b68008cfa4f00acdce04f5f22211f3298))
- Map checked declarations to portable source units and UTF-8 spans without changing interface identity ([988d5af09](https://github.com/willramanand/agni-packages/commit/988d5af09dcd5438d1d958189e650ecb323eedb0))
- Prepare reloads off the live tree and require explicit policy for state loss ([a2ea8db24](https://github.com/willramanand/agni-packages/commit/a2ea8db24c5f1ffdcebc0dc5a05b14f7c240a1f1))
- Generate shared nominal enum bindings and publish complete output sets behind an atomic manifest ([3ad20ab3f](https://github.com/willramanand/agni-packages/commit/3ad20ab3f3f46174187f1b671a69594ce2842ab7))
- Preserve optional presence and nominal state across reloads and resolve module identities by ownership ([50fd1c305](https://github.com/willramanand/agni-packages/commit/50fd1c3057e52cd7315e18f6a718f2d63a62eff0))
- Resolve typed module constants, initialize constant derivations and export reachable types from checked contracts ([ce0225200](https://github.com/willramanand/agni-packages/commit/ce02252005364cc931b0953683897f144ca56218))
- Regenerate embedded showcase bundles with normalized format 1.1 contracts ([c54001c69](https://github.com/willramanand/agni-packages/commit/c54001c695a4b716eca0c3268b7c2031f799687f))
- Hash reachable contracts by qualified name, field order, requiredness and signed tags while retaining the original loader ([99dcc097c](https://github.com/willramanand/agni-packages/commit/99dcc097c502aab7542a339807f6dd739b0ab6bc))
- Preserve the missing key error before checking other patch fields ([0100d4edc](https://github.com/willramanand/agni-packages/commit/0100d4edc14bcec9499c6a261305687e2bcc82e6))
- Share UIX project diagnostics and member fixes with editors and highlight edition two syntax ([f32ad92a0](https://github.com/willramanand/agni-packages/commit/f32ad92a036606c97903ce571c615ecf81f0d8c7))
- Check nominal enum members through UIX compilation, bundle validation, dispatch and host writes ([55fc839ce](https://github.com/willramanand/agni-packages/commit/55fc839ce7532af0eb334d5666c815e9bffa7bb4))
- Resolve package-owned UIX sources and preview, verify and roll back edition migrations ([f04c655cd](https://github.com/willramanand/agni-packages/commit/f04c655cd4319f3d23101681aa0c95a58c1b6f34))
- Add explicit UIX editions, native expression syntax and source-aware project compilation ([f1e21ba23](https://github.com/willramanand/agni-packages/commit/f1e21ba2354ecf24414ba86ac370f4abfdb1591c))
- Apply test gating to scene fixtures and their test-only imports together ([a0945fd98](https://github.com/willramanand/agni-packages/commit/a0945fd986f66f9624ffdcb6e3f54154f80e1481))
- Deliver checked lists and committed typed events through negotiated Veyl host APIs ([03ffdaf46](https://github.com/willramanand/agni-packages/commit/03ffdaf467e4bf0023c668af873e069ca6860b24))
- Stage child event cascades and preserve keyed input identity across reorder ([8c24a80c6](https://github.com/willramanand/agni-packages/commit/8c24a80c6c75644d16191ad1c4d17518ae1e9a29))
- Share nominal keyed row records across components and check list forwarding ([7c1716f9c](https://github.com/willramanand/agni-packages/commit/7c1716f9c621894fa9358fe4e43716c74c7c99b0))
- Resolve imported event payloads against their child and read staged handler writes ([b288e33e4](https://github.com/willramanand/agni-packages/commit/b288e33e453a4c93e513bc293fc091fc231d780d))
- Use Rhift full-extent passes and typed texture views in Veyl ([3e6c62384](https://github.com/willramanand/agni-packages/commit/3e6c623844188de7860f6a4e88ee64656a65cc54))
- Present the first triangle with a dedicated display and app-owned Slang module ([1069e9f7c](https://github.com/willramanand/agni-packages/commit/1069e9f7caf10bf3bbb6df1f4b866decbbfdaefa))
- Generate and verify standalone graphics shader modules with a native Agni project tool ([bbce532b1](https://github.com/willramanand/agni-packages/commit/bbce532b1ed2c2d64e658c997818b5e0d7f4dbb0))
- Add a typed GPU and display owner with automatic and manual frame acquisition ([5900b0e8b](https://github.com/willramanand/agni-packages/commit/5900b0e8b46b8c0d511c028b4e75c40b1130a99c))
- Rhift: Present a first triangle with resize handling and check both native paths ([f8647f8cc](https://github.com/willramanand/agni-packages/commit/f8647f8cc107566da57d93734f4d5a4b4b75da7c))
- Rhift: Add optional Win32 and XCB window ownership with drawable lifetime checks ([455992652](https://github.com/willramanand/agni-packages/commit/4559926527fcdb7da4b7d5e2bcd2dd3b2a39ae66))
- Rhift: Own dedicated textures and default views together in the shadow scene ([f10eed2fe](https://github.com/willramanand/agni-packages/commit/f10eed2fe76eb2c7019f08c2021c9344cdbe8614))
- Rhift: Generate format-aware graphics descriptors and use them in tutorials ([aadeca73f](https://github.com/willramanand/agni-packages/commit/aadeca73f4f96d3b3944a52b631c9778dc07ce2c))
- Rhift: Support presentation slots without uploads and frame-owned clear passes ([310fcf21f](https://github.com/willramanand/agni-packages/commit/310fcf21faae0e8b11fdb3acd97b36eb56ed1aca))
- Rhift: Add default device selection and single-count render and graph draws ([3b8a10f6b](https://github.com/willramanand/agni-packages/commit/3b8a10f6b1e2ac9fd64038d8f927aed3b05d2a90))
- Document typed Rhift adoption, measured costs, rollback and remaining performance work ([261bad249](https://github.com/willramanand/agni-packages/commit/261bad249d19735c0510fa9120baacda94c2b973))
- Exercise Veyl publication, delayed destruction and dirty atlas retries in private copies ([c3df3431d](https://github.com/willramanand/agni-packages/commit/c3df3431defb0d36ac0b32ab7938d9477b72a8f2))
- Refresh the generated C header for the unified Agni toolchain ([025e28537](https://github.com/willramanand/agni-packages/commit/025e28537437a8411ea1b8c615ca521171eb6f22))
- Keep Veyl's Linux verification script runnable from a Windows checkout ([2035617cb](https://github.com/willramanand/agni-packages/commit/2035617cbb1ba162760faddf2149226fd6a167d4))
- Teach typed targets, buffer constructors, full extents and receipt-bound cleanup ([d348f3389](https://github.com/willramanand/agni-packages/commit/d348f33899e28221572250a05474171253e08df2))
- Compare equivalent Null workloads with separate correctness and repeatability checks ([0f84491eb](https://github.com/willramanand/agni-packages/commit/0f84491eb6e725f26c2d505337b40e5f7ef6ef17))
- Compare Veyl upload bytes, barriers, receipts and staging allocations across checkouts ([8da0fe3bb](https://github.com/willramanand/agni-packages/commit/8da0fe3bb5f160d0a53ff2d91e07753e14f0d224))
- Check static programs and optionally compare recorded tutorial payloads on both hosts ([731f0b070](https://github.com/willramanand/agni-packages/commit/731f0b0702b53b9cfe4c210ee2bfaa4d9390fe40))
- Offer linear window recording with explicit cancellation and shared timeout budget ([5e0dd56a1](https://github.com/willramanand/agni-packages/commit/5e0dd56a1c16f1f49340de008817e1daef914074))
- Type packed handle fields and C device states without changing ABI values ([632c3f9d1](https://github.com/willramanand/agni-packages/commit/632c3f9d1b8b62d409d16ee7412b958dd860e043))
- Distinguish four resource kinds in budget accounting ([9a632d088](https://github.com/willramanand/agni-packages/commit/9a632d088c52e1d6c779a611a969cfc3f9c235e8))
- Expose integer-backed hazard and native backend domains with checked readers ([a4585c0f4](https://github.com/willramanand/agni-packages/commit/a4585c0f4da9f18c6cc2ce65905606731aa922d5))
- Report allocated frame storage after applying the renderer minimum ([8ec4946d3](https://github.com/willramanand/agni-packages/commit/8ec4946d3c5f5c156eef469f49f72fee34ea7f0c))
- Match direct and graph compute calls while preserving existing graph names ([13b9ec2f2](https://github.com/willramanand/agni-packages/commit/13b9ec2f2640b9893ed4644b497ab93fed40721d))
- Own the shadow scene as a unit and retire against actual submissions ([5f247c5bd](https://github.com/willramanand/agni-packages/commit/5f247c5bd774aa71a253ebbb567c5549a0250742))
- Bind typed linear retirement calls to an explicit receipt without batching ([46ebf03aa](https://github.com/willramanand/agni-packages/commit/46ebf03aa95fadb71b86040e37e3ed5bb787280b))
- Reuse Veyl frame storage for image and ordered atlas uploads with explicit large-image fallback ([df01e2c4b](https://github.com/willramanand/agni-packages/commit/df01e2c4b115c2997864a4bad3f1ed93b1875bce))
- Construct the generated depth descriptor without a full intermediate copy ([0c60a943f](https://github.com/willramanand/agni-packages/commit/0c60a943f10d352238a50e79805f687441716cf2))
- Inline typed push validation and keep fault construction off the success path ([62b606059](https://github.com/willramanand/agni-packages/commit/62b606059d8c039a36d4cb4879cae21847c25f9c))
- Stage checked texture regions and typed buffers directly in the active frame ring ([272a3311f](https://github.com/willramanand/agni-packages/commit/272a3311f9deaac83e251b2f05c898514354ab43))
- Add explicit attachment and view presets with transactional color target replacement ([bb3eafc29](https://github.com/willramanand/agni-packages/commit/bb3eafc29273e8e5f33649f4d4e66704a3d3c4ca))
- Let generated programs supply shader stages and bindings while preserving caller raster state ([89ac50784](https://github.com/willramanand/agni-packages/commit/89ac507847694bf098179789179f14afd0c74429))
- Generate typed shader metadata and an opt-in static Rhift program package ([d7f9eae93](https://github.com/willramanand/agni-packages/commit/d7f9eae936267485a0138f51587fa405804eea04))
- Use typed tutorial uploads and compare ordered Null traces with the explicit originals ([e922afbd4](https://github.com/willramanand/agni-packages/commit/e922afbd4005f7963e090ce48fc84d51676dc4ef))
- Lend checked Plain data to direct and graph pushes, buffer writes and upload rings ([d8cf3b6f8](https://github.com/willramanand/agni-packages/commit/d8cf3b6f8f8e87ac9975e619724d5967f38729f5))
- Prove triangle and fill payload layouts against both shader targets ([3c7f02dc2](https://github.com/willramanand/agni-packages/commit/3c7f02dc2108d5c7cf36036c3470aec547d8306c))
- Provide the pinned shared LLVM runtime for the Agni formatter bootstrap in CI ([32f419c31](https://github.com/willramanand/agni-packages/commit/32f419c31d580842ecf67c0e3842f1091e950acc))
- Pin package CI to the unified Agni executable and test tool selection ([b5d1cee28](https://github.com/willramanand/agni-packages/commit/b5d1cee2821f8d848ecce15979c1030136e1a98c))
- Explain the Windows GPU requirement before running Veyl performance checks ([c2671cacc](https://github.com/willramanand/agni-packages/commit/c2671cacc5573dbc246fc70009107da6c0154152))
- Exercise mixed PostgreSQL DataRow storage and recovery in both readers ([1d1131ae2](https://github.com/willramanand/agni-packages/commit/1d1131ae27dde36fb18d2d14d21bc9a351afe9f7))
- Use one Agni executable for Rhift builds, checks, examples and benchmark selection ([846f3e6ae](https://github.com/willramanand/agni-packages/commit/846f3e6aee1a5dcc53f54069ba6a7f98f4a1f74a))
- Reproduce Rhift bindings with agni bind-c and verify native inputs and derived declarations ([f0edd1508](https://github.com/willramanand/agni-packages/commit/f0edd15089fc8293895e749dfefb1edd18866253))
- Migrate Veyl bindings, generator, dispatch and sample to the single Agni driver ([1dfcd96c5](https://github.com/willramanand/agni-packages/commit/1dfcd96c5a7a2eceef84bb6bda869255aec9243e))
- Select a single Agni driver for Syn, Weft, Validate and the SQL benchmarks ([50b9e7525](https://github.com/willramanand/agni-packages/commit/50b9e7525927c9c35f2612f810e9851d839ca823))
- Verify package pins and offline locks with one Agni command ([0e6967281](https://github.com/willramanand/agni-packages/commit/0e69672817ad39cfd5b1ff5aae78a4e562532d92))
- Stop abandoned HTTP/3 producers and exercise pending and timed out Weft streams separately ([12059ec39](https://github.com/willramanand/agni-packages/commit/12059ec39c7de4d1268ff1f0de0eb5d96b12e332))
- Retire stopped QUIC writes without closing the receive side or sibling streams ([0a4f8dd7e](https://github.com/willramanand/agni-packages/commit/0a4f8dd7e4c717ac5cb5b2884fb690569d378afd))
- Use a static Agni client-data key for SQLite query control and check detach by name ([36c9ee270](https://github.com/willramanand/agni-packages/commit/36c9ee270ac17018fe46660e822d404a2ef5e860))
- Identify Agni implementations in Veyl and SMTP API comments ([4e98f24f8](https://github.com/willramanand/agni-packages/commit/4e98f24f81f6ba344bd550afaef9adaa60051bc9))
- Show the tested Agni tutorial command and Veyl CLI name in samples and help ([364ad5df1](https://github.com/willramanand/agni-packages/commit/364ad5df1fcdc0be098468727a7ec140a5e4e06e))
- Check exact receive limits and draining after a QUIC stream exceeds its budget ([ea6b35e16](https://github.com/willramanand/agni-packages/commit/ea6b35e16354dd816b48687c9249613d9016f227))
- Round up positive QUIC retry thresholds without overflowing during split ([050239f26](https://github.com/willramanand/agni-packages/commit/050239f26fda4a94ebfb0699eea3e3e9a5eeb0cd))
- Exercise YAML defaults and inclusive limits inherited from serialization ([35bce08d1](https://github.com/willramanand/agni-packages/commit/35bce08d1784398f14ad1bcedfd314bdbb97d1b9))
- Check Spool retry ceilings and dead letter page boundaries ([9501bd303](https://github.com/willramanand/agni-packages/commit/9501bd303f9a489defb2cc03bd72a8a367327cad))
- Exercise SMTP message limits at exact boundaries ([62bf25725](https://github.com/willramanand/agni-packages/commit/62bf25725e0609b1bcd739a979769015e51d66f7))
- Verify S3 default and overridden retry and transfer limits ([b4dae72b4](https://github.com/willramanand/agni-packages/commit/b4dae72b4440d8e185b3ee998349c8d52dba18ba))
- Check Redis RESP depth and payload boundaries ([39c2aef05](https://github.com/willramanand/agni-packages/commit/39c2aef052108b34ccc7874ade569f3f24524c8c))
- Match the standard Agni batch savepoint across native SQL drivers ([f059edef1](https://github.com/willramanand/agni-packages/commit/f059edef16f81939ab21e0eaa2ed357629c6a9c6))
- Identify native SQL clients as Agni and preserve explicit application names ([739897469](https://github.com/willramanand/agni-packages/commit/73989746996d1e1073cbe356219947f4e4c609c4))
- Keep Veyl subscriptions live through the final cloned handle ([8d6251549](https://github.com/willramanand/agni-packages/commit/8d6251549e6e990964b55e77308e8c84204bedb0))
- Keep busy plugin handles available for release retries in Agni and C++ ([e957ed462](https://github.com/willramanand/agni-packages/commit/e957ed462da8caca3465fe27dae56977825fe1d1))
- Retain the UI Automation callback until its matching window detaches ([3f56b725f](https://github.com/willramanand/agni-packages/commit/3f56b725f0708461c60a88bff520f876b2276b8a))
- Release Win32 clipboard storage when ownership transfer fails ([8fc80de6b](https://github.com/willramanand/agni-packages/commit/8fc80de6b4c3aa4cb09f0c147e02d100c0ae5acc))
- Reserve Veyl handles before publishing owned resources ([76aaa3b3c](https://github.com/willramanand/agni-packages/commit/76aaa3b3c8e595cc6e327c2bd9be506bd76f1f5c))
- Keep attached Veyl plugins live and reject stale registration IDs ([6925bbdcb](https://github.com/willramanand/agni-packages/commit/6925bbdcbee5d8f40f1fde950a91872776d279c3))
- Specify validation scope and verify a single complete-record hook ([0be7ab286](https://github.com/willramanand/agni-packages/commit/0be7ab286979839e15da867316ee97e1a1dcbe92))
- Break the readiness probe fixture cycle and check registry ownership ([2bbb8bf79](https://github.com/willramanand/agni-packages/commit/2bbb8bf7905e56849ebf3b2db406cb247238e882))
- Preserve unread stream bytes if QUIC receive compaction fails ([f8b7f58fd](https://github.com/willramanand/agni-packages/commit/f8b7f58fd8f5a063b3477ca74d10f46b9b900235))
- Detach SQLite progress and client data before closing the database ([1cac704ae](https://github.com/willramanand/agni-packages/commit/1cac704ae9721ed461d9519075238b053d4ded91))
- Exercise partial configuration and DI initialization rollback at every position ([c57112f7e](https://github.com/willramanand/agni-packages/commit/c57112f7e333519faab9225e18b5516c3787134a))
- Document job wake ownership and check queued, joined and abandoned job cleanup ([fa82a8f6f](https://github.com/willramanand/agni-packages/commit/fa82a8f6ffec8981e4c6326e27400234bac5ec56))
- Exercise stream copy, acknowledgement and teardown with queued data ([a1835e6fe](https://github.com/willramanand/agni-packages/commit/a1835e6fee9d78b59e7b6dc1f99ec2a05c892089))
- Release QUIC TLS owners when version, binding or peer-name setup fails ([95042d8cf](https://github.com/willramanand/agni-packages/commit/95042d8cf3cd522aafd27d0922eb017764f26a88))
- Format the new QUIC shard lifecycle test ([977af0d2c](https://github.com/willramanand/agni-packages/commit/977af0d2c95b13433f259c12418dc31caf5ac025))
- Release native connections and shared capacity when a QUIC shard drops ([383013512](https://github.com/willramanand/agni-packages/commit/3830135128445e6d7be056dc6ab04bc85e4fce88))
- Resolve Weft rejection and embedding fixtures through the locked local dependency graph ([aacc62abb](https://github.com/willramanand/agni-packages/commit/aacc62abbbb86d3b44aa5e063d9a4c441e3599d2))
- Bind secret strings directly and keep the todo API key in a secret owner ([30cdfec44](https://github.com/willramanand/agni-packages/commit/30cdfec4406598d1f48b036226f6cd18c2b50f82))
- Keep the API key pepper in one wipe-on-drop buffer across builder moves ([9a2d01973](https://github.com/willramanand/agni-packages/commit/9a2d01973ee751fc958a12af2d34abce9a3524c3))
- Clear transferred SQL credential buffers through capacity while preserving byte comparison ([a2ca0a9a0](https://github.com/willramanand/agni-packages/commit/a2ca0a9a0b3dc2af299930689a20be6d6410f1bf))
- Keep SMTP auth status codes without reflecting peer text in diagnostics ([d47de631a](https://github.com/willramanand/agni-packages/commit/d47de631a429ca3f1db2fcc38ad2a2a5a7d688ab))
- Reserve the full XOAUTH2 payload before encoding and test wire and length bounds ([8733d86ea](https://github.com/willramanand/agni-packages/commit/8733d86ea104f7800263ee33230149b3796c3d4f))
- Own Redis passwords and clear credential handshake buffers after use ([0528defd6](https://github.com/willramanand/agni-packages/commit/0528defd6d5857360fe2741ccb2271d371d82f73))
- Keep S3 credentials in secret owners and clear each signing key on every result ([a812e071d](https://github.com/willramanand/agni-packages/commit/a812e071dd7711cab08085b5adb2f5e66bc51439))
- Own OAuth token material in secret buffers and borrow fields for encoding ([184e46f48](https://github.com/willramanand/agni-packages/commit/184e46f48e4efff9ca524c87f4d8af850abd6d42))
- Bound HTTP/3 response bodies and drain unknown frame payloads incrementally ([24886be2d](https://github.com/willramanand/agni-packages/commit/24886be2d4edfe240823aad77ee34f352b1a1b1f))
- Require complete HTTP/3 responses and preserve stream terminal causes ([ff9f48097](https://github.com/willramanand/agni-packages/commit/ff9f4809772c36a34cf1f2c36999ac78519ede16))
- Mark the unused media range test counter explicitly ([42ee80011](https://github.com/willramanand/agni-packages/commit/42ee80011a2cd854a11d847fe1c1fc1896dfc336))
- Link the package roadmap to the Agni API implementation record ([ac5342e83](https://github.com/willramanand/agni-packages/commit/ac5342e83513d25d11304c81332d56a7f5ea8e42))
- Preserve atomic Veyl updates and Rhift frame and resource lifetimes ([576ab3a15](https://github.com/willramanand/agni-packages/commit/576ab3a158172c1dd8594fca0d1474369d5c6d82))
- Preserve repeated Weft inputs, validation results and negotiated representations ([847b972ae](https://github.com/willramanand/agni-packages/commit/847b972aee4a6356bb6acbcdef33e1f5c0b787d9))
- Enforce SQL cardinality, resolve ambiguous columns and transfer owned parameters ([37fc4add9](https://github.com/willramanand/agni-packages/commit/37fc4add98d29f13c5788b720fc28f1033e4f5ef))
- Validate Cord declarations and flag sources and apply typed Seam settings ([1d1007efa](https://github.com/willramanand/agni-packages/commit/1d1007efa87965dd0054d2169dd2060287849eba))
- Preserve ODBC session semantics and verify SQL runtime costs ([6310b2a90](https://github.com/willramanand/agni-packages/commit/6310b2a9036bce268bb6b5b12726c9fab4212970))
- Validate required package locks and stabilize SQL drivers and Seam ([942f1a165](https://github.com/willramanand/agni-packages/commit/942f1a165358c6135e74501d0a9aa03a899809ab))

</details>
