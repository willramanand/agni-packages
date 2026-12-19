# Veyl component metadata

`veyl build veyl.json -o app.uib --meta-dir meta` writes one UTF-8 JSON object per component. Select the file by its `component` field. The SDK sample finds `sample.Settings` in the build output. Use the CLI and runtime from one SDK. Treat the generated source, metadata and bundle as one generation.

## Shared fields

| Field | Meaning |
| --- | --- |
| `format` | Integer 1 or 2. Reject unsupported versions before generation. |
| `component` | Qualified component name. |
| `interface_hash` | A 64-bit contract identifier serialized as a string with `0x` and 16 hex digits. Preserve every bit. Pass it to component lookup before mounting. |
| `slots` | Array of objects with zero-based integer `id`, local `name`, `kind` (`prop`, `state` or `derived`) and `type`. |
| `events` | Array of objects with zero-based integer `id`, local `name` and ordered `args`. Each argument has a `name` and `type`. |

Scalar contracts can use format 1 even in a UIX 2 project. The scalar types are `bool`, `i64`, `f64` and `string`. Never reinterpret a type that the host does not support. A changed slot ID, payload layout or contract hash requires regenerated code. A component hash identifies its interface and does not identify the exact source file or prove compatibility with arbitrary runtime versions.

## Format 2

Format 2 adds the `package` prefix, a `features` list, `types`, `content_slots` and source provenance. Features can include `content_slots`, `enums`, `lists`, `models`, `optional` and `records`. Inspect slot properties directly for bindability.

* Each type definition has a qualified `name` and `kind`. A record's ordered `fields` carry names, types and optionality. An enum's `members` pair names and explicit integer tags. Use the tag, including its sign, rather than a member's position.
* Slot, field, parameter and event argument descriptors include a Boolean `optional`. Distinguish an absent value from zero, false or an empty string. Named types refer to the definition by qualified name. A collection uses `type` equal to `list` or `model` and a qualified `row` type. The slot's `key` gives the identity field, or the empty string when unkeyed.
* A slot adds `required`, `has_default`, `writable`, `bindable` and integer `bind_policy`. Host writes and two-way binding are different capabilities. Derived slots are read-only.
* Each content slot has a `name`, a Boolean `required` and ordered `params`. Content is composed in UIX. A content slot is distinct from a host state slot.
* `source.generator` identifies the emitter. The entries in `source.declarations` include `kind`, qualified `name`, logical `unit`, `start`, `end`, `line` and `column` for tooling. These fields are outside the semantic contract hash.

## Runtime boundary

Header paths are relative to the SDK. `include/veyl/veyl.h` and `veyl_framework.h` define the public ABI, with table and size inventories alongside them in `*.abi.json`. Use `veyl_get_api` to negotiate each required table by major version and minimum size. The Data 1.1 extension supports scalar, record and materialized collection transfers. Use row-major typed cells and caller-owned byte buffers for reads. A nonzero expected revision requests a consistency check. A lazy model handle is outside this materialized row API.

Use the main thread for framework calls. The runtime borrows descriptor inputs only until return and callback payloads only during delivery. Copy data before retaining it. Cancel subscriptions before disposing their owners. A callback must return normally across the C ABI. The sample performs a semantic activation and pumps the application to deliver the typed event after the selection commits.
