"""Compile and verify Rhift Slang shaders to DXIL (sm_6_0) + SPIR-V (spirv_1_6 / vulkan1.3).

Reuses the hash-pinned Slang, DXC, and SPIRV-Tools binaries from shaders/dependencies.json
as data (R-G8). Every tool binary is read with a size cap, SHA-256 verified against the pin,
checked against an exact allowed file list per tool dir (blocking side-loaded DLLs), and copied
into an isolated per-run snapshot directory before execution (closing verify-to-exec TOCTOU).

Modes:
  --build        Verify pinned tools, compile shaders/{triangle,mesh}.slang -> shaders/out/*.{dxil,spv},
                 and write shaders/shaders.lock.json (Windows only).
  --check        Verify lockfile + recompile into isolated scratch dir and assert byte-identical
                 blobs (Windows; on Linux verifies lockfile + binary headers).
  --verify-lock  Cross-platform fast gate: verify shaders/shaders.lock.json hashes and binary
                 headers without invoking Windows shader tools.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SHADERS_DIR = REPO / "shaders"
OUT_DIR = SHADERS_DIR / "out"
LOCK_FILE = SHADERS_DIR / "shaders.lock.json"
DEPS_JSON = SHADERS_DIR / "dependencies.json"

WINDOWS = os.name == "nt"
MAX_BLOB_BYTES = 16 * 1024 * 1024
MAX_LOCK_BYTES = 1 * 1024 * 1024
MAX_TOOL_FILE_BYTES = 256 * 1024 * 1024
TOOL_TIMEOUT = 120
VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}\Z")
ALLOWED_TOOL_DIR_EXTRAS = {"pins.json", "licenses"}

ENTRIES = (
    ("triangle_vs", "triangle.slang", "vs_main", "vertex"),
    ("triangle_ps", "triangle.slang", "ps_main", "fragment"),
    ("mesh_vs", "mesh.slang", "vs_main", "vertex"),
    ("mesh_ps", "mesh.slang", "ps_main", "fragment"),
    ("textured_quad_vs", "textured_quad.slang", "vs_main", "vertex"),
    ("textured_quad_ps", "textured_quad.slang", "ps_main", "fragment"),
    ("compute_fill_cs", "compute_fill.slang", "cs_main", "compute"),
    ("ro_storage_quad_vs", "ro_storage_quad.slang", "vs_main", "vertex"),
    ("ro_storage_quad_ps", "ro_storage_quad.slang", "ps_main", "fragment"),
    ("mrt_quad_vs", "mrt_quad.slang", "vs_main", "vertex"),
    ("mrt_quad_ps", "mrt_quad.slang", "ps_main", "fragment"),
    ("dual_blend_quad_vs", "dual_blend_quad.slang", "vs_main", "vertex"),
    ("dual_blend_quad_ps", "dual_blend_quad.slang", "ps_main", "fragment"),
    ("storage_tex_cs", "storage_tex.slang", "cs_main", "compute"),
    ("array_sample_vs", "array_sample.slang", "vs_main", "vertex"),
    ("array_sample_ps", "array_sample.slang", "ps_main", "fragment"),
    ("shadow_cmp_vs", "shadow_cmp.slang", "vs_main", "vertex"),
    ("shadow_cmp_ps", "shadow_cmp.slang", "ps_main", "fragment"),
    ("bindless_quad_vs", "bindless_quad.slang", "vs_main", "vertex"),
    ("bindless_quad_ps", "bindless_quad.slang", "ps_main", "fragment"),
    ("bindless_fill_cs", "bindless_fill.slang", "cs_main", "compute"),
    ("mesh_tri_ms", "mesh_tri.slang", "ms_main", "mesh"),
    ("mesh_tri_ps", "mesh_tri.slang", "ps_main", "fragment"),
    ("rayquery_hit_cs", "rayquery_hit.slang", "cs_main", "compute"),
    ("lit_shadow_depth_vs", "lit_shadow.slang", "shadow_vs", "vertex"),
    ("lit_shadow_vs", "lit_shadow.slang", "vs_main", "vertex"),
    ("lit_shadow_ps", "lit_shadow.slang", "ps_main", "fragment"),
)

DXIL_PROFILES = {
    "mesh_tri_ms": "sm_6_5",
    "mesh_tri_ps": "sm_6_5",
    "rayquery_hit_cs": "sm_6_5",
}

PROGRAMS = (
    ("triangle", "triangle.slang", ("triangle_vs", "triangle_ps")),
    ("mesh", "mesh.slang", ("mesh_vs", "mesh_ps")),
    ("textured_quad", "textured_quad.slang", ("textured_quad_vs", "textured_quad_ps")),
    ("compute_fill", "compute_fill.slang", ("compute_fill_cs",)),
    ("ro_storage_quad", "ro_storage_quad.slang", ("ro_storage_quad_vs", "ro_storage_quad_ps")),
    ("mrt_quad", "mrt_quad.slang", ("mrt_quad_vs", "mrt_quad_ps")),
    ("dual_blend_quad", "dual_blend_quad.slang", ("dual_blend_quad_vs", "dual_blend_quad_ps")),
    ("storage_tex", "storage_tex.slang", ("storage_tex_cs",)),
    ("array_sample", "array_sample.slang", ("array_sample_vs", "array_sample_ps")),
    ("shadow_cmp", "shadow_cmp.slang", ("shadow_cmp_vs", "shadow_cmp_ps")),
    ("bindless_quad", "bindless_quad.slang", ("bindless_quad_vs", "bindless_quad_ps")),
    ("bindless_fill", "bindless_fill.slang", ("bindless_fill_cs",)),
    ("mesh_tri", "mesh_tri.slang", ("mesh_tri_ms", "mesh_tri_ps")),
    ("rayquery_hit", "rayquery_hit.slang", ("rayquery_hit_cs",)),
    ("lit_shadow", "lit_shadow.slang", ("lit_shadow_depth_vs", "lit_shadow_vs", "lit_shadow_ps")),
)

TRACKED_LOCK_FILES = (
    "shaders/triangle.slang",
    "shaders/mesh.slang",
    "shaders/textured_quad.slang",
    "shaders/compute_fill.slang",
    "shaders/ro_storage_quad.slang",
    "shaders/mrt_quad.slang",
    "shaders/dual_blend_quad.slang",
    "shaders/storage_tex.slang",
    "shaders/array_sample.slang",
    "shaders/shadow_cmp.slang",
    "shaders/bindless_quad.slang",
    "shaders/bindless_fill.slang",
    "shaders/mesh_tri.slang",
    "shaders/rayquery_hit.slang",
    "shaders/lit_shadow.slang",
    "shaders/out/triangle_vs.dxil",
    "shaders/out/triangle_ps.dxil",
    "shaders/out/triangle_vs.spv",
    "shaders/out/triangle_ps.spv",
    "shaders/out/mesh_vs.dxil",
    "shaders/out/mesh_ps.dxil",
    "shaders/out/mesh_vs.spv",
    "shaders/out/mesh_ps.spv",
    "shaders/out/textured_quad_vs.dxil",
    "shaders/out/textured_quad_ps.dxil",
    "shaders/out/textured_quad_vs.spv",
    "shaders/out/textured_quad_ps.spv",
    "shaders/out/compute_fill_cs.dxil",
    "shaders/out/compute_fill_cs.spv",
    "shaders/out/ro_storage_quad_vs.dxil",
    "shaders/out/ro_storage_quad_ps.dxil",
    "shaders/out/ro_storage_quad_vs.spv",
    "shaders/out/ro_storage_quad_ps.spv",
    "shaders/out/mrt_quad_vs.dxil",
    "shaders/out/mrt_quad_ps.dxil",
    "shaders/out/mrt_quad_vs.spv",
    "shaders/out/mrt_quad_ps.spv",
    "shaders/out/dual_blend_quad_vs.dxil",
    "shaders/out/dual_blend_quad_ps.dxil",
    "shaders/out/dual_blend_quad_vs.spv",
    "shaders/out/dual_blend_quad_ps.spv",
    "shaders/out/storage_tex_cs.dxil",
    "shaders/out/storage_tex_cs.spv",
    "shaders/out/array_sample_vs.dxil",
    "shaders/out/array_sample_ps.dxil",
    "shaders/out/array_sample_vs.spv",
    "shaders/out/array_sample_ps.spv",
    "shaders/out/shadow_cmp_vs.dxil",
    "shaders/out/shadow_cmp_ps.dxil",
    "shaders/out/shadow_cmp_vs.spv",
    "shaders/out/shadow_cmp_ps.spv",
    "shaders/out/bindless_quad_vs.dxil",
    "shaders/out/bindless_quad_ps.dxil",
    "shaders/out/bindless_quad_vs.spv",
    "shaders/out/bindless_quad_ps.spv",
    "shaders/out/bindless_fill_cs.dxil",
    "shaders/out/bindless_fill_cs.spv",
    "shaders/out/mesh_tri_ms.dxil",
    "shaders/out/mesh_tri_ms.spv",
    "shaders/out/mesh_tri_ps.dxil",
    "shaders/out/mesh_tri_ps.spv",
    "shaders/out/rayquery_hit_cs.dxil",
    "shaders/out/rayquery_hit_cs.spv",
    "shaders/out/lit_shadow_depth_vs.dxil",
    "shaders/out/lit_shadow_depth_vs.spv",
    "shaders/out/lit_shadow_vs.dxil",
    "shaders/out/lit_shadow_ps.dxil",
    "shaders/out/lit_shadow_vs.spv",
    "shaders/out/lit_shadow_ps.spv",
    "shaders/src/gen_triangle.agni",
    "shaders/src/gen_mesh.agni",
    "shaders/src/gen_textured_quad.agni",
    "shaders/src/gen_compute_fill.agni",
    "shaders/src/gen_ro_storage_quad.agni",
    "shaders/src/gen_mrt_quad.agni",
    "shaders/src/gen_dual_blend_quad.agni",
    "shaders/src/gen_storage_tex.agni",
    "shaders/src/gen_array_sample.agni",
    "shaders/src/gen_shadow_cmp.agni",
    "shaders/src/gen_bindless_quad.agni",
    "shaders/src/gen_bindless_fill.agni",
    "shaders/src/gen_mesh_tri.agni",
    "shaders/src/gen_rayquery_hit.agni",
    "shaders/src/gen_lit_shadow.agni",
    "shaders/programs/src/lib.agni",
)


class Refused(Exception):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_capped(path: Path, limit: int, label: str) -> bytes:
    try:
        with path.open("rb") as f:
            data = f.read(limit + 1)
    except OSError as err:
        raise Refused(f"cannot read {label}: {err}") from err
    if len(data) > limit:
        raise Refused(f"{label} exceeds {limit} bytes")
    return data


def find_toolchain_root() -> Path:
    candidates = []
    if env_dir := os.environ.get("RHIFT_TOOLCHAIN_DIR"):
        candidates.append(Path(env_dir))
    candidates.append(REPO / ".local" / "toolchain")
    # Support git worktrees located under <main-repo>/.wt/<name>.
    candidates.append(REPO.parent.parent / ".local" / "toolchain")
    for c in candidates:
        if c.is_dir():
            return c
    raise Refused(
        "pinned shader toolchain dir not found (checked RHIFT_TOOLCHAIN_DIR, .local/toolchain)"
    )


def _validated_tool_spec(deps: object, key: str) -> tuple[str, dict[str, str]]:
    if not isinstance(deps, dict) or key not in deps or not isinstance(deps[key], dict):
        raise Refused(f"dependencies.json missing tool object '{key}'")
    obj = deps[key]
    version = obj.get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise Refused(f"dependencies.json invalid version for '{key}': {version!r}")
    files = obj.get("files")
    if not isinstance(files, dict) or not files:
        raise Refused(f"dependencies.json missing 'files' map for '{key}'")
    clean: dict[str, str] = {}
    for rel_key, want_sha in files.items():
        if not isinstance(rel_key, str) or not isinstance(want_sha, str):
            raise Refused(f"dependencies.json malformed file pin under '{key}'")
        fname = Path(rel_key).name
        if not fname or fname in (".", ".."):
            raise Refused(f"dependencies.json invalid filename '{rel_key}' under '{key}'")
        clean[fname] = want_sha
    return version, clean


def verify_and_snapshot_tools(
    tc_root: Path, snapshot_root: Path, deps_path: Path = DEPS_JSON
) -> tuple[Path, Path, Path]:
    """Verify exact files + SHA-256 of pinned tools and copy verified bytes into snapshot_root."""
    raw = read_capped(deps_path, MAX_LOCK_BYTES, "dependencies.json")
    try:
        deps = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise Refused(f"invalid dependencies.json: {err}") from err

    slang_ver, slang_files = _validated_tool_spec(deps, "slang")
    dxc_ver, dxc_files = _validated_tool_spec(deps, "dxc")
    spv_ver, spv_files = _validated_tool_spec(deps, "spirv_tools")

    specs = [
        ("slang", tc_root / f"slang-{slang_ver}", slang_files),
        ("dxc", tc_root / f"dxc-{dxc_ver}", dxc_files),
        ("spirv_tools", tc_root / f"spirv_tools-{spv_ver}", spv_files),
    ]
    snap_dirs: dict[str, Path] = {}
    for name, src_dir, pinned_map in specs:
        if not src_dir.is_dir() or src_dir.is_symlink():
            raise Refused(f"pinned tool directory missing or symlink: {src_dir}")
        allowed = set(pinned_map.keys()) | ALLOWED_TOOL_DIR_EXTRAS
        for entry in src_dir.iterdir():
            if entry.name not in allowed:
                raise Refused(f"unexpected file in pinned tool dir {src_dir.name}: {entry.name}")
        dst_dir = snapshot_root / name
        dst_dir.mkdir(parents=True, exist_ok=True)
        for fname, want_sha in pinned_map.items():
            fpath = src_dir / fname
            if not fpath.is_file() or fpath.is_symlink():
                raise Refused(f"pinned tool file missing or symlink: {fpath}")
            data = read_capped(fpath, MAX_TOOL_FILE_BYTES, fname)
            got = sha256_bytes(data)
            if got != want_sha:
                raise Refused(f"pinned tool SHA-256 mismatch for {fpath}: {got} != {want_sha}")
            (dst_dir / fname).write_bytes(data)
        snap_dirs[name] = dst_dir

    return snap_dirs["slang"] / "slangc.exe", snap_dirs["dxc"], snap_dirs["spirv_tools"] / "spirv-val.exe"


def validate_dxil_blob(blob: bytes, label: str) -> None:
    if len(blob) < 32 or len(blob) > MAX_BLOB_BYTES:
        raise Refused(f"{label}: invalid DXIL size {len(blob)}")
    if blob[:4] != b"DXBC":
        raise Refused(f"{label}: missing DXBC magic header")
    if not any(blob[4:20]):
        raise Refused(f"{label}: unsigned DXIL container (zero digest)")
    version, total_size, part_count = struct.unpack_from("<III", blob, 20)
    if version != 1:
        raise Refused(f"{label}: unsupported DXBC version {version}")
    if total_size != len(blob):
        raise Refused(f"{label}: DXBC header size {total_size} != actual {len(blob)}")
    if part_count == 0:
        raise Refused(f"{label}: DXBC container has 0 parts")
    table_end = 32 + part_count * 4
    if table_end > len(blob):
        raise Refused(f"{label}: DXBC part offset table truncated")
    for i in range(part_count):
        (off,) = struct.unpack_from("<I", blob, 32 + i * 4)
        if off < table_end or off + 8 > len(blob):
            raise Refused(f"{label}: DXBC part {i} offset {off} out of bounds")
        (part_size,) = struct.unpack_from("<I", blob, off + 4)
        if part_size > len(blob) - (off + 8):
            raise Refused(f"{label}: DXBC part {i} size {part_size} out of bounds")


def validate_spv_blob(blob: bytes, label: str) -> None:
    if len(blob) < 20 or len(blob) > MAX_BLOB_BYTES or (len(blob) % 4) != 0:
        raise Refused(f"{label}: invalid SPIR-V size {len(blob)}")
    magic, version = struct.unpack_from("<II", blob, 0)
    if magic != 0x07230203:
        raise Refused(f"{label}: bad SPIR-V magic 0x{magic:08x}")
    major = (version >> 16) & 0xFF
    minor = (version >> 8) & 0xFF
    if (major, minor) != (1, 6):
        raise Refused(f"{label}: expected SPIR-V 1.6, got {major}.{minor}")


def minimal_env(tool_dir: Path) -> dict[str, str]:
    sys_root = os.environ.get("SystemRoot", r"C:\Windows")
    return {
        "SystemRoot": sys_root,
        "PATH": f"{tool_dir};{Path(sys_root) / 'System32'}",
    }


IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}\Z")

SCALAR_TO_AGNI = {
    "float32": ("f32", 4),
    "float64": ("f64", 8),
    "uint32": ("u32", 4),
    "int32": ("i32", 4),
    "uint64": ("u64", 8),
    "int64": ("i64", 8),
}


def _to_upper_snake(name: str) -> str:
    s1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return s1.upper()


def _agni_field_type(type_obj: dict) -> tuple[str, int]:
    if not isinstance(type_obj, dict):
        raise Refused("malformed reflection field type")
    kind = type_obj.get("kind")
    if kind == "scalar":
        st = type_obj.get("scalarType")
        if st not in SCALAR_TO_AGNI:
            raise Refused(f"unsupported reflected scalar type: {st!r}")
        return SCALAR_TO_AGNI[st]
    if kind == "vector":
        elem = type_obj.get("elementType", {})
        cnt = type_obj.get("elementCount")
        if not isinstance(cnt, int) or cnt < 2 or cnt > 4:
            raise Refused(f"unsupported reflected vector length: {cnt!r}")
        base_ty, base_sz = _agni_field_type(elem)
        return f"{base_ty}[{cnt}]", base_sz * cnt
    raise Refused(f"unsupported reflected field kind: {kind!r}")


def _extract_param_bindings(param: dict) -> list[dict]:
    if "bindings" in param and isinstance(param["bindings"], list):
        return [b for b in param["bindings"] if isinstance(b, dict)]
    if "binding" in param and isinstance(param["binding"], dict):
        return [param["binding"]]
    return []


def _classify_binding_kind(type_obj: dict) -> int:
    kind = type_obj.get("kind")
    if kind == "array":
        elem = type_obj.get("elementType", {})
        if isinstance(elem, dict):
            return _classify_binding_kind(elem)
    if kind == "constantBuffer":
        return 0  # BindingKind.uniform_buffer
    if kind in ("samplerState", "samplerComparisonState"):
        return 3  # BindingKind.sampler
    if kind == "resource":
        shape = type_obj.get("baseShape", "")
        if not isinstance(shape, str):
            raise Refused(f"invalid reflected resource baseShape: {shape!r}")
        if shape in ("byteAddressBuffer", "structuredBuffer"):
            access = type_obj.get("access", "read")
            if access in ("readWrite", "write"):
                return 1  # BindingKind.storage_buffer
            return 4  # BindingKind.read_only_storage_buffer
        if shape == "accelerationStructure":
            return 8  # BindingKind.accel_struct
        if shape.startswith("texture"):
            access = type_obj.get("access", "read")
            if access in ("readWrite", "write"):
                return 7  # BindingKind.storage_texture
            return 2  # BindingKind.sampled_texture
    raise Refused(f"unsupported reflected resource binding type: {type_obj!r}")


SRC_REL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}\.slang\Z")


def _require_u32(val: object, label: str, min_val: int = 0) -> int:
    if type(val) is not int or val < min_val or val > 0xFFFF_FFFF:
        raise Refused(f"invalid u32 value for {label}: {val!r}")
    return val


# Each variant selects actual stage blobs. Depth-only cannot inherit a PS.
VARIANTS = {
    "triangle": {"graphics": ("triangle_vs", "triangle_ps")},
    "compute_fill": {"compute": ("compute_fill_cs",)},
    "lit_shadow": {"graphics": ("lit_shadow_vs", "lit_shadow_ps"), "depth": ("lit_shadow_depth_vs",)},
}
TYPED_PROGRAMS = set(VARIANTS)
# A no-input signature is an API promise. Reject reflection drift instead
# of silently changing the arguments of the generated constructors.
EMPTY_VERTEX_INPUTS = {("triangle", "graphics")}
BINDING_KINDS = (
    "uniform_buffer", "storage_buffer", "sampled_texture", "sampler", "read_only_storage_buffer",
    "dynamic_uniform_buffer", "dynamic_storage_buffer", "storage_texture", "accel_struct",
)
STAGES = {"vertex": "vs", "fragment": "ps", "compute": "cs"}


def _vertex_inputs(ep: dict, target: str) -> list:
    inputs = []
    if not isinstance(ep.get("parameters"), list):
        raise Refused("missing vertex inputs")
    for param in ep["parameters"]:
        if param.get("semanticName") == "SV_VERTEXID":
            continue
        base = param.get("binding", {})
        fields = param.get("type", {}).get("fields")
        if not isinstance(fields, list) or not fields or base.get("kind") != "varyingInput":
            raise Refused(f"{param.get('name')}: unsupported vertex input")
        indices = set()
        for field in fields:
            name = field.get("name")
            binding = field.get("binding", {})
            if not isinstance(name, str) or not IDENT_RE.fullmatch(name) or binding.get("kind") != "varyingInput":
                raise Refused(f"unsupported vertex attribute {name!r}")
            index = _require_u32(binding.get("index"), name)
            if index in indices:
                raise Refused(f"{name}: duplicate vertex register {index}")
            indices.add(index)
            # DXIL may pack sequential registers even with sparse TEXCOORD
            # semantics. D3D12 uses SemanticIndex, Vulkan uses Location.
            if field.get("semanticName") != "TEXCOORD":
                raise Refused(f"{name}: expected TEXCOORD")
            semantic = _require_u32(field.get("semanticIndex", 0), name)
            slot = _require_u32(_require_u32(base.get("index"), name) + index, name)
            location = semantic if target == "DXIL" else slot
            t = field.get("type", {})
            if (t.get("kind") != "vector" or t.get("elementType", {}).get("kind") != "scalar"
                    or t["elementType"].get("scalarType") != "float32" or t.get("elementCount") not in (2, 3, 4)):
                raise Refused(f"{name}: expected float32 vector vertex input")
            if any(n == name or loc == location for n, loc, _ in inputs):
                raise Refused(f"{name}: duplicate vertex location or name {location}")
            inputs.append((name, location, t["elementCount"]))
        if _require_u32(base.get("count", 1), "vertex count") != max(indices) + 1:
            raise Refused(f"{param.get('name')}: vertex input extent mismatch")
    return inputs


def _resource(param: dict, usage: dict, target: str) -> tuple:
    name = param["name"]
    t = param["type"]
    kind = _classify_binding_kind(t)
    register = {0: "constantBuffer", 1: "unorderedAccess", 2: "shaderResource", 3: "samplerState"}.get(kind)
    if register is None or t.get("kind") == "array":
        raise Refused(f"{name}: unsupported descriptor type or array")
    expected = register if target == "DXIL" else "descriptorTableSlot"
    b = param["binding"]
    used = usage["binding"]
    if b.get("kind") != expected or {k: v for k, v in used.items() if k != "used"} != b:
        raise Refused(f"{name}: {target} binding differs from entry usage")
    active = _require_u32(used.get("used"), name + ".used")
    if active > 1:
        raise Refused(f"{name}: invalid entry usage")
    sizes = t.get("sizes")
    if sizes != [{"kind": expected, "value": 1}] or b.get("count", 1) != 1:
        raise Refused(f"{name}: expected exactly one descriptor")
    group = _require_u32(b.get("space", 0), name + ".space") - int(target == "DXIL")
    slot = _require_u32(b.get("index"), name + ".index")
    if group < 0:
        raise Refused(f"{name}: DXIL space0 reserved for push constants")
    # Keep the nominal UBO and exact resource interpretation in the comparison.
    shape = (t.get("kind"), t.get("baseShape"), t.get("access"), t.get("resultType"),
             t.get("elementType", {}).get("name"))
    return group, slot, kind, shape, active


def _stage_metadata(program: str, name: str, spv: dict, dx: dict) -> tuple:
    _, _, entry, stage = next(spec for spec in ENTRIES if spec[0] == name)
    try:
        vk_ep, dx_ep = spv["entryPoints"][0], dx["entryPoints"][0]
        inputs = []
        if stage == "vertex":
            inputs = _vertex_inputs(vk_ep, "SPIRV")
            dx_inputs = _vertex_inputs(dx_ep, "DXIL")
            if inputs != dx_inputs:
                raise Refused(f"SPIR-V and DXIL vertex attributes differ: {inputs} vs {dx_inputs}")
        if stage == "compute" and vk_ep.get("threadGroupSize") is None:
            raise Refused("missing compute threadGroupSize")
        vk_use = _index_named(vk_ep.get("bindings"), "SPIR-V usage")
        dx_use = _index_named(dx_ep.get("bindings"), "DXIL usage")
        resources = {}
        dx_params = {p["name"]: p for p in dx["parameters"]}
        if vk_use.keys() != dx_params.keys() or dx_use.keys() != dx_params.keys():
            raise Refused("missing or unexpected entry binding")
        for p in spv["parameters"]:
            key = p["name"]
            push = [b for b in _extract_param_bindings(p) if b.get("kind") == "pushConstantBuffer"]
            if push:
                if len(push) != 1 or push[0].get("index") != 0 or push[0].get("space", 0) != 0:
                    raise Refused(f"{key}: expected one push range at 0")
                for target, declaration, usage in (
                    ("SPIR-V", p, vk_use[key]), ("DXIL", dx_params[key], dx_use[key]),
                ):
                    active = _extract_param_bindings(usage)
                    expected = _extract_param_bindings(declaration)
                    if (len(active) != len(expected)
                            or any(b.get("used", 1) not in (0, 1) for b in active)
                            or [{k: v for k, v in b.items() if k != "used"} for b in active] != expected):
                        raise Refused(f"{key}: {target} push binding differs from entry usage")
                continue
            vk = _resource(p, vk_use[key], "SPIRV")
            d3d = _resource(dx_params[key], dx_use[key], "DXIL")
            if vk != d3d:
                raise Refused(f"{key}: target binding mismatch {vk} vs {d3d}")
            resources[key] = vk
        return stage, entry, inputs, resources
    except (Refused, KeyError, TypeError, AttributeError) as err:
        raise Refused(f"{program} {stage} {entry}: {err}") from err


def _program_lines(program: str, spv: list, dx: list) -> list[str]:
    names = next(names for p, _, names in PROGRAMS if p == program)
    stages = {name: _stage_metadata(program, name, vk, d3d) for name, vk, d3d in zip(names, spv, dx)}
    lines = []
    declarations = {}
    for variant, selected in VARIANTS[program].items():
        prefix = variant.upper()
        slots = {}
        visibility = {}
        inputs = []
        expected = {"graphics": ["vertex", "fragment"], "depth": ["vertex"], "compute": ["compute"]}
        if [stages[n][0] for n in selected] != expected[variant]:
            raise Refused(f"{program} {variant}: incorrect stage combination")
        lines.append("")
        for name in selected:
            stage, entry, attributes, resources = stages[name]
            lines.append(f'pub const {prefix}_{STAGES[stage].upper()}_ENTRY: StringView = "{entry}";')
            inputs.extend(attributes)
            for key, (group, slot, kind, shape, active) in resources.items():
                where = (group, slot)
                identity = (where, kind, shape)
                if key in declarations and declarations[key] != identity:
                    raise Refused(f"{program} {stage} {entry}: {key} changes descriptor type or slot")
                declarations[key] = identity
                if where in slots and slots[where] != (key, kind, shape):
                    raise Refused(f"{program} {stage} {entry}: conflicting descriptor {key} at {where}")
                slots[where] = key, kind, shape
                if active:
                    visibility.setdefault(key, []).append(stage)
        if (program, variant) in EMPTY_VERTEX_INPUTS and inputs:
            raise Refused(f"{program} vertex {stages[selected[0]][1]}: empty-input preset requires no vertex attributes")
        if variant != "compute":
            lines.append(f"pub const {prefix}_INPUT_COUNT: u32 = {len(inputs)};")
            for field, location, width in inputs:
                label = f"{prefix}_INPUT_{_to_upper_snake(field)}"
                lines.append(f"pub const {label}_LOCATION: u32 = {location};")
                lines.append(f"pub const {label}_FLOAT32_COMPONENTS: u32 = {width};")
        lines.append(f"pub const {prefix}_BINDING_COUNT: u32 = {len(visibility)};")
        for key, visible in sorted(visibility.items()):
            label = f"{prefix}_BINDING_{_to_upper_snake(key)}"
            lines.append(f"pub const {label}_COUNT: u32 = 1;")
            for stage in expected[variant]:
                lines.append(f"pub const {label}_{stage.upper()}: bool = {str(stage in visible).lower()};")
        if variant == "compute":
            required = {"params": 0, "data_buf": 1}
            kinds = {key: kind for (group, _), (key, kind, _) in slots.items() if group == 0}
            if kinds != required or visibility.keys() != required.keys():
                raise Refused(f"{program} compute {entry}: expected params UBO and data_buf storage in set 0")
    return lines


def _uniform(type_obj: dict, label: str) -> tuple[int, int]:
    sizes = type_obj.get("sizes")
    if not isinstance(sizes, list) or len(sizes) != 1 or not isinstance(sizes[0], dict):
        raise Refused(f"{label}: expected one uniform size")
    size = sizes[0]
    align = _require_u32(size.get("alignment"), label + ".alignment")
    if size.get("kind") != "uniform" or align not in (4, 8, 16):
        raise Refused(f"{label}: unsupported uniform alignment {align}")
    return _require_u32(size.get("value"), label + ".size", 1), align


def _record_layout(param: dict, target: str, is_push: bool) -> tuple:
    block = param["type"]
    elem = block.get("elementType")
    if not isinstance(elem, dict) or elem.get("kind") != "struct":
        raise Refused(f"{param['name']}: expected a record")
    name = elem.get("name")
    if not isinstance(name, str) or not IDENT_RE.fullmatch(name):
        raise Refused(f"invalid record name {name!r}")
    size, align = _uniform(elem, name)
    root = block.get("elementVarLayout", {}).get("binding", {})
    if (root.get("kind"), root.get("offset"), root.get("size"), root.get("elementStride")) != ("uniform", 0, size, 0):
        raise Refused(f"{name}: inconsistent aggregate range")
    fields = elem.get("fields")
    if not isinstance(fields, list) or not fields:
        raise Refused(f"{name}: empty record")
    layout = []
    end = 0
    field_alignments = []
    for f in fields:
        if not isinstance(f, dict) or not isinstance(f.get("name"), str) or not IDENT_RE.fullmatch(f["name"]):
            raise Refused(f"{name}: invalid field")
        label = f"{name}.{f['name']}"
        t = f.get("type")
        binding = f.get("binding")
        if not isinstance(t, dict) or not isinstance(binding, dict) or binding.get("kind") != "uniform":
            raise Refused(f"{label}: missing uniform layout")
        vector = t.get("kind") == "vector"
        scalar = t.get("elementType") if vector else t
        if (not isinstance(scalar, dict) or scalar.get("kind") != "scalar"
                or scalar.get("scalarType") not in ("float32", "int32", "uint32")):
            raise Refused(f"{label}: expected a 32-bit numeric scalar or vector")
        cty, width = _agni_field_type(t)
        declared, field_align = _uniform(t, label)
        offset = _require_u32(binding.get("offset"), label + ".offset")
        stride = _require_u32(binding.get("elementStride"), label + ".elementStride")
        if offset != end or offset % field_align or field_align > align:
            raise Refused(f"{label}: misaligned or noncontiguous field at {offset}, expected {end}")
        if stride != (4 if vector else 0) or width != declared or binding.get("size") != width:
            raise Refused(f"{label}: incompatible width or stride")
        layout.append((f["name"], cty, offset, width))
        field_alignments.append(field_align)
        end = _require_u32(end + width, label + ".end")
    if is_push and end > 128:
        raise Refused(f"{name}: {end} push bytes exceed Rhift's 128-byte limit")
    # Slang includes SPIR-V aggregate tail rounding (e.g. 48 for triangle).
    # Only the occupied field range [0, 40) is sent. No field or host padding
    # can be part of that range. Uniform buffers must match the full extent.
    expected = (end + align - 1) & -align if target == "SPIRV" and is_push else end
    if size != expected:
        raise Refused(f"{name}: reflected extent {size}, expected {expected} for {end} occupied bytes")
    return name, layout, (size, align, field_alignments)


def _index_named(items: list, label: str) -> dict:
    result = {}
    if not isinstance(items, list):
        raise Refused(f"missing {label}")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not IDENT_RE.fullmatch(item["name"]):
            raise Refused(f"invalid {label} name")
        if item["name"] in result:
            raise Refused(f"duplicate {label} {item['name']}")
        result[item["name"]] = item
    return result


def _typed_layouts(program: str, src_rel: str, spv_docs: list, dx_docs: list) -> dict:
    names = next(names for p, _, names in PROGRAMS if p == program)
    specs = {n: (src, ep, stage) for n, src, ep, stage in ENTRIES}
    if len(spv_docs) != len(names) or len(dx_docs) != len(names):
        raise Refused(f"{program}: require DXIL and SPIR-V reflection for every stage")
    layouts = {}
    push_identity = None
    for name, spv, dx in zip(names, spv_docs, dx_docs):
        src, entry, stage = specs[name]
        try:
            for doc in (spv, dx):
                if not isinstance(doc, dict) or not isinstance(doc.get("entryPoints"), list) or len(doc["entryPoints"]) != 1:
                    raise Refused("expected one entry point per target")
                ep = doc["entryPoints"][0]
                if src_rel != src or not isinstance(ep, dict) or (ep.get("name"), ep.get("stage")) != (entry, stage):
                    raise Refused("source, entry or stage mismatch")
            if spv["entryPoints"][0].get("threadGroupSize") != dx["entryPoints"][0].get("threadGroupSize"):
                raise Refused("target threadGroupSize mismatch")
            vk = _index_named(spv.get("parameters"), "SPIR-V parameter")
            d3d = _index_named(dx.get("parameters"), "DXIL parameter")
            if vk.keys() != d3d.keys():
                raise Refused("target parameter names differ")
            push = [p for p, param in vk.items()
                    if any(b.get("kind") == "pushConstantBuffer" for b in _extract_param_bindings(param))]
            if len(push) != 1:
                raise Refused("expected exactly one push block")
            for p, param in vk.items():
                is_push = p == push[0]
                if is_push:
                    b = d3d[p].get("binding", {})
                    if (b.get("kind"), b.get("index"), b.get("space", 0)) != ("constantBuffer", 0, 0):
                        raise Refused(f"{p}: expected DXIL push at b0, space0")
                if not is_push and param.get("type", {}).get("kind") != "constantBuffer":
                    continue
                if any(item.get("type", {}).get("kind") != "constantBuffer" for item in (param, d3d[p])):
                    raise Refused(f"{p}: constant buffer mismatch")
                record, fields, spirv = _record_layout(param, "SPIRV", is_push)
                dx_record, dx_fields, dxil = _record_layout(d3d[p], "DXIL", is_push)
                if dx_record != record or fields != dx_fields:
                    raise Refused(f"{p}.{record}: DXIL and SPIR-V fields differ: {dx_fields} vs {fields}")
                if is_push:
                    if push_identity not in (None, (p, record)):
                        raise Refused(f"{p}.{record}: conflicting push identity")
                    push_identity = (p, record)
                data = (fields, {"DXIL": dxil, "SPIRV": spirv})
                if record in layouts and layouts[record] != data:
                    raise Refused(f"{p}.{record}: layout varies across stages")
                layouts[record] = data
        except (Refused, AttributeError, KeyError, TypeError) as err:
            raise Refused(f"{program} {stage} {entry}: {err}") from err
    return layouts


def generate_agni_reflection(
    prog_name: str, src_rel: str, refl_docs: list[dict], dx_docs: list[dict] | None = None,
) -> bytes:
    """Deterministically generate an Agni reflection module from Slang reflection JSON documents."""
    if not IDENT_RE.match(prog_name):
        raise Refused(f"invalid shader program identifier: {prog_name!r}")
    if not isinstance(src_rel, str) or not SRC_REL_RE.match(src_rel):
        raise Refused(f"invalid shader source filename: {src_rel!r}")

    typed = _typed_layouts(prog_name, src_rel, refl_docs, dx_docs or []) if prog_name in TYPED_PROGRAMS else {}
    program_lines = _program_lines(prog_name, refl_docs, dx_docs) if typed else []
    push_bytes = 0
    workgroup: tuple[int, int, int] | None = None
    bindings: dict[str, tuple[int, int, int]] = {}  # name -> (set, slot, kind_id)
    structs: dict[str, tuple[int, list[tuple[str, str, int, int]]]] = {}  # name -> (tight_size, [(fname, cty, off, sz)])

    for doc in refl_docs:
        if not isinstance(doc, dict) or not isinstance(doc.get("parameters"), list):
            raise Refused(f"malformed reflection JSON for {prog_name}")
        raw_eps = doc.get("entryPoints", [])
        if not isinstance(raw_eps, list):
            raise Refused(f"malformed entryPoints in reflection JSON for {prog_name}")
        for ep in raw_eps:
            if not isinstance(ep, dict):
                raise Refused(f"malformed entryPoint entry in reflection JSON for {prog_name}")
            tgs = ep.get("threadGroupSize")
            if tgs is not None:
                if not isinstance(tgs, list) or len(tgs) != 3:
                    raise Refused(f"invalid threadGroupSize in reflection JSON for {prog_name}: {tgs!r}")
                wg = (
                    _require_u32(tgs[0], "threadGroupSize[0]", min_val=1),
                    _require_u32(tgs[1], "threadGroupSize[1]", min_val=1),
                    _require_u32(tgs[2], "threadGroupSize[2]", min_val=1),
                )
                if workgroup is not None and workgroup != wg:
                    raise Refused(f"conflicting threadGroupSize across entry points for {prog_name}: {workgroup} vs {wg}")
                workgroup = wg

        for param in doc["parameters"]:
            if not isinstance(param, dict):
                raise Refused(f"malformed parameter entry in reflection JSON for {prog_name}")
            pname = param.get("name")
            if not isinstance(pname, str) or not IDENT_RE.match(pname):
                raise Refused(f"invalid reflected parameter name: {pname!r}")
            ptype = param.get("type")
            if not isinstance(ptype, dict):
                raise Refused(f"missing type for reflected parameter '{pname}'")
            pbinds = _extract_param_bindings(param)
            is_push = any(b.get("kind") == "pushConstantBuffer" for b in pbinds)

            # Extract struct layout if constantBuffer with struct elementType.
            if ptype.get("kind") == "constantBuffer":
                elem = ptype.get("elementType", {})
                if isinstance(elem, dict) and elem.get("kind") == "struct":
                    sname = elem.get("name")
                    if not isinstance(sname, str) or not IDENT_RE.match(sname):
                        raise Refused(f"invalid reflected struct name: {sname!r}")
                    raw_fields = elem.get("fields", [])
                    if not isinstance(raw_fields, list) or not raw_fields:
                        raise Refused(f"reflected struct '{sname}' has no fields")
                    fields_out: list[tuple[str, str, int, int]] = []
                    seen_fields: set[str] = set()
                    tight_end = 0
                    max_align = 4
                    for fld in raw_fields:
                        if not isinstance(fld, dict):
                            raise Refused(f"malformed field entry in reflected struct '{sname}'")
                        fname = fld.get("name")
                        if not isinstance(fname, str) or not IDENT_RE.match(fname):
                            raise Refused(f"invalid reflected field name in '{sname}': {fname!r}")
                        if fname in seen_fields:
                            raise Refused(f"duplicate reflected field '{fname}' in struct '{sname}'")
                        seen_fields.add(fname)
                        fb = fld.get("binding")
                        if not isinstance(fb, dict):
                            raise Refused(f"missing binding layout for '{sname}.{fname}'")
                        off = _require_u32(fb.get("offset"), f"{sname}.{fname}.offset", min_val=0)
                        fsz = _require_u32(fb.get("size"), f"{sname}.{fname}.size", min_val=1)
                        if off < tight_end:
                            raise Refused(
                                f"out-of-order or overlapping field '{sname}.{fname}': offset={off} < prev_end={tight_end}"
                            )
                        ft = fld.get("type")
                        if not isinstance(ft, dict):
                            raise Refused(f"missing type for reflected field '{sname}.{fname}'")
                        cty, csz = _agni_field_type(ft)
                        if csz != fsz:
                            raise Refused(
                                f"reflected field size mismatch for '{sname}.{fname}': slang={fsz}, agni={csz}"
                            )
                        if cty in ("f64", "u64", "i64") or cty.startswith(("f64[", "u64[", "i64[")):
                            max_align = 8
                        fields_out.append((fname, cty, off, fsz))
                        tight_end = off + fsz
                    tight_size = (tight_end + (max_align - 1)) & ~(max_align - 1)
                    if sname in structs and structs[sname] != (tight_size, fields_out):
                        raise Refused(f"conflicting reflected struct layout for '{sname}' across stages")
                    structs[sname] = (tight_size, fields_out)
                    if is_push and tight_size > push_bytes:
                        push_bytes = tight_size

            if not is_push:
                slot_bind = next((b for b in pbinds if b.get("kind") == "descriptorTableSlot"), None)
                if slot_bind is not None:
                    b_set = _require_u32(slot_bind.get("space", 0), f"{pname}.space", min_val=0)
                    b_slot = _require_u32(slot_bind.get("index", 0), f"{pname}.index", min_val=0)
                    b_kind = _classify_binding_kind(ptype)
                    if pname in bindings and bindings[pname] != (b_set, b_slot, b_kind):
                        raise Refused(f"conflicting reflected binding for '{pname}' across stages")
                    bindings[pname] = (b_set, b_slot, b_kind)

    lines: list[str] = [
        f"// AUTO-GENERATED by tools/compile-shaders.py from shaders/{src_rel}. Do not edit.",
        f"module gen_{prog_name};",
        "",
        "import std::memory;",
        *(["import std::string::StringView;"] if typed else []),
        "",
        f"pub const PUSH_CONSTANT_BYTES: u32 = {push_bytes};",
        f"pub const BINDING_COUNT: u32 = {len(bindings)};",
    ]
    if workgroup is not None:
        lines.append(f"pub const WORKGROUP_SIZE_X: u32 = {workgroup[0]};")
        lines.append(f"pub const WORKGROUP_SIZE_Y: u32 = {workgroup[1]};")
        lines.append(f"pub const WORKGROUP_SIZE_Z: u32 = {workgroup[2]};")

    if typed:
        lines.extend(program_lines)
        if bindings:
            lines.extend(["", "pub c enum BindingKind: u32 {"])
            for tag, kind in enumerate(BINDING_KINDS):
                lines.append(f"    {kind} = {tag},")
            lines.extend(["}", "BindingKind impl Copy;"])

    if bindings:
        lines.append("")
        for bname, (b_set, b_slot, b_kind) in sorted(bindings.items(), key=lambda kv: (kv[1][0], kv[1][1], kv[0])):
            up = _to_upper_snake(bname)
            lines.append(f"pub const BINDING_{up}_SET: u32 = {b_set};")
            lines.append(f"pub const BINDING_{up}_SLOT: u32 = {b_slot};")
            if typed:
                lines.append(f"pub fn binding_{bname}_kind(): BindingKind {{ return BindingKind.{BINDING_KINDS[b_kind]}; }}")
            lines.append(f"pub const BINDING_{up}_KIND: u32 = {b_kind};")

    for sname in sorted(structs.keys()):
        tight_size, fields_out = structs[sname]
        up_s = _to_upper_snake(sname)
        lines.append("")
        lines.append(f"pub const {up_s}_SIZE: usize = {tight_size};")
        for fname, _cty, off, _fsz in fields_out:
            lines.append(f"pub const {up_s}_{_to_upper_snake(fname)}_OFFSET: usize = {off};")
        lines.append("")
        if typed:
            layout, targets = typed[sname]
            if layout != fields_out:
                raise Refused(f"{prog_name}.{sname}: inconsistent emitted fields")
            for target, (extent, alignment, field_alignments) in targets.items():
                lines.append(f"pub const {up_s}_{target}_EXTENT: usize = {extent};")
                lines.append(f"pub const {up_s}_{target}_ALIGN: usize = {alignment};")
                for (field, cty, _, _), align in zip(fields_out, field_alignments):
                    prefix = f"{up_s}_{_to_upper_snake(field)}_{target}"
                    lines.append(f"pub const {prefix}_ALIGN: usize = {align};")
                    lines.append(f"pub const {prefix}_STRIDE: usize = {4 if '[' in cty else 0};")
            lines.append("")
        traits = " impl Copy, Plain" if typed else ""
        lines.append(f"pub c struct {sname}{traits} {{")
        for fname, cty, _off, _fsz in fields_out:
            lines.append(f"    pub {fname}: {cty};")
        lines.append("}")
        if typed:
            lines.append(f'static_assert(memory::size_of<{sname}>() == {up_s}_SIZE, "{sname} size");')
            for fname, _, _, _ in fields_out:
                off = f"{up_s}_{_to_upper_snake(fname)}_OFFSET"
                lines.append(f'static_assert(memory::offset_of<{sname}>(.{fname}) == {off}, "{sname}.{fname} offset");')

    lines.append("")
    lines.append("pub fn verify_layout(): bool {")
    for sname in sorted(structs.keys()):
        tight_size, fields_out = structs[sname]
        up_s = _to_upper_snake(sname)
        lines.append(f"    if (memory::size_of<{sname}>() != {up_s}_SIZE) {{ return false; }}")
        lines.append(f"    let sample_{sname} = memory::c_zeroed<{sname}>();")
        lines.append(f"    let base_{sname} = (&raw sample_{sname}).expose_provenance();")
        for fname, _cty, _off, _fsz in fields_out:
            up_f = _to_upper_snake(fname)
            lines.append(
                f"    if (((&raw sample_{sname}.{fname}).expose_provenance() - base_{sname}) != {up_s}_{up_f}_OFFSET) {{ return false; }}"
            )
    lines.append("    return true;")
    lines.append("}")
    lines.append("")
    return ("\n".join(lines)).encode("utf-8")


def generate_program_adapters() -> bytes:
    """Reference existing static shader blobs, borrowing only the caller's vertex slices."""
    lines = [
        "// AUTO-GENERATED by tools/compile-shaders.py. Do not edit.",
        "module lib;",
        "",
        "import rhift::BindGroupLayoutEntry;",
        "import rhift::BindingKind;",
        "import rhift::ComputePipelineDesc;",
        "import rhift::CompareOp;",
        "import rhift::DepthStencilState;",
        "import rhift::Format;",
        "import rhift::GraphicsPipelineDesc;",
        "import rhift::ShaderStage;",
        "import rhift::VertexAttribute;",
        "import rhift::VertexBinding;",
        "import rhift_shaders;",
        *[f"import rhift_shaders::gen_{p};" for p in VARIANTS],
        "import std::flags::Flags;",
        "import std::slice;",
    ]
    for program, variants in VARIANTS.items():
        module = f"gen_{program}"
        for variant, entries in variants.items():
            prefix = variant.upper()
            vertex = "bindings: Slice<VertexBinding>, attrs: Slice<VertexAttribute>"
            lines.append("")
            if variant == "depth":
                vs, = entries
                lines.extend([
                    f"pub fn {program}_depth(depth_format: Format, {vertex}): GraphicsPipelineDesc {{",
                    "    // Build the final value directly to avoid copying a temporary depth descriptor.",
                    "    return GraphicsPipelineDesc {",
                    f"        vs_dxil: rhift_shaders::{vs.upper()}_DXIL,",
                    f"        vs_spirv: rhift_shaders::{vs.upper()}_SPV,",
                    f"        vs_entry: {module}::{prefix}_VS_ENTRY,",
                    '        ps_dxil: "".bytes(), ps_spirv: "".bytes(),',
                    "        color_format: Format.unknown,",
                    "        depth_stencil: DepthStencilState {",
                    "            format: depth_format, depth_test: true, depth_write: true, compare: CompareOp.less,",
                    "        },",
                    f"        push_constant_bytes: {module}::PUSH_CONSTANT_BYTES,",
                    "        vertex_bindings: bindings, vertex_attributes: attrs,",
                    "        ..",
                    "    };",
                    "}",
                ])
                continue
            graphics = variant == "graphics"
            result = "GraphicsPipelineDesc" if graphics else "ComputePipelineDesc"
            args = vertex if graphics and (program, variant) not in EMPTY_VERTEX_INPUTS else ""
            fields = []
            for name in entries:
                stage = next(STAGES[s] for n, _, _, s in ENTRIES if n == name)
                fields.append(f"        {stage}_dxil: rhift_shaders::{name.upper()}_DXIL,")
                fields.append(f"        {stage}_spirv: rhift_shaders::{name.upper()}_SPV,")
                fields.append(f"        {stage}_entry: {module}::{prefix}_{stage.upper()}_ENTRY,")
            fields.append(f"        push_constant_bytes: {module}::PUSH_CONSTANT_BYTES,")
            if graphics:
                bindings = "bindings" if args else "(slice::empty<VertexBinding>())[0..0]"
                attrs = "attrs" if args else "(slice::empty<VertexAttribute>())[0..0]"
                fields.extend([f"        vertex_bindings: {bindings},", f"        vertex_attributes: {attrs},"])
            lines.extend([f"pub fn {program}({args}): {result} {{", f"    return {result} {{",
                          *fields, "        ..", "    };", "}"])
            if graphics:
                params = "color_format: Format" + (", " + args if args else "")
                lines.extend(["", f"pub fn {program}_for({params}): {result} {{",
                              f"    return {result} {{", *fields, "        color_format: color_format,",
                              "        ..", "    };", "}"])

    # _program_lines checks this exact two-entry shape on every regeneration.
    lines.extend([
        "",
        "pub fn compute_fill_layout(): BindGroupLayoutEntry[2] {",
        "    var stages = Flags<ShaderStage>.empty();",
        "    stages.insert(.compute);",
        "    return [",
        "        BindGroupLayoutEntry {",
        "            binding: gen_compute_fill::BINDING_PARAMS_SLOT,",
        "            kind: BindingKind.uniform_buffer, stages: stages,",
        "        },",
        "        BindGroupLayoutEntry {",
        "            binding: gen_compute_fill::BINDING_DATA_BUF_SLOT,",
        "            kind: BindingKind.storage_buffer, stages: stages,",
        "        },",
        "    ];",
        "}",
        "",
    ])
    return "\n".join(lines).encode("utf-8")


def _compile_entry(
    spec: tuple[str, str, str, str],
    slangc: Path,
    dxc_dir: Path,
    spirv_val: Path,
    run_cwd: Path,
    work_root: Path,
) -> tuple[str, bytes, bytes, dict, dict | None]:
    name, src_rel, entry, stage = spec
    src = (SHADERS_DIR / src_rel).resolve()
    if not src.is_file():
        raise Refused(f"shader source missing: {src}")

    entry_work = work_root / name
    entry_work.mkdir(parents=True, exist_ok=True)

    # DXIL (sm_6_0 default, or per-entry override e.g. sm_6_5 for mesh/rayquery)
    dxil_profile = DXIL_PROFILES.get(name, "sm_6_0")
    dxil_out = entry_work / f"{name}.dxil"
    dxil_cmd = [
        str(slangc),
        str(src),
        "-entry",
        entry,
        "-stage",
        stage,
        "-target",
        "dxil",
        "-profile",
        dxil_profile,
        "-warnings-as-errors",
        "all",
        "-dxc-path",
        str(dxc_dir),
        "-o",
        str(dxil_out),
    ]
    dx_refl = entry_work / f"{name}.dx.json"
    if any(p in TYPED_PROGRAMS and name in entries for p, _, entries in PROGRAMS):
        dxil_cmd.extend(["-reflection-json", str(dx_refl)])
    res = subprocess.run(
        dxil_cmd,
        cwd=str(run_cwd),
        env=minimal_env(slangc.parent),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT,
    )
    if res.returncode != 0 or res.stdout.strip() or res.stderr.strip():
        raise Refused(f"slangc dxil failed for {name} (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")
    dxil_bytes = read_capped(dxil_out, MAX_BLOB_BYTES, f"{name}.dxil")
    validate_dxil_blob(dxil_bytes, f"{name}.dxil")

    # SPIR-V (spirv_1_6 / vulkan1.3) + reflection JSON
    spv_out = entry_work / f"{name}.spv"
    refl_out = entry_work / f"{name}.refl.json"
    spv_cmd = [
        str(slangc),
        str(src),
        "-entry",
        entry,
        "-stage",
        stage,
        "-target",
        "spirv",
        "-profile",
        "spirv_1_6",
        "-fvk-use-entrypoint-name",
        "-Wno-41012",
        "-warnings-as-errors",
        "all",
        "-reflection-json",
        str(refl_out),
        "-o",
        str(spv_out),
    ]
    res = subprocess.run(
        spv_cmd,
        cwd=str(run_cwd),
        env=minimal_env(slangc.parent),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT,
    )
    if res.returncode != 0 or res.stdout.strip() or res.stderr.strip():
        raise Refused(f"slangc spirv failed for {name} (rc={res.returncode}):\n{res.stdout}\n{res.stderr}")
    spv_bytes = read_capped(spv_out, MAX_BLOB_BYTES, f"{name}.spv")
    validate_spv_blob(spv_bytes, f"{name}.spv")
    refl_raw = read_capped(refl_out, MAX_LOCK_BYTES, f"{name}.refl.json")
    try:
        refl_doc = json.loads(refl_raw.decode("utf-8"))
        dx_doc = None
        if "-reflection-json" in dxil_cmd:
            dx_doc = json.loads(read_capped(dx_refl, MAX_LOCK_BYTES, dx_refl.name).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise Refused(f"invalid reflection JSON for {name}: {err}") from err

    val_res = subprocess.run(
        [str(spirv_val), "--target-env", "vulkan1.3", str(spv_out)],
        cwd=str(run_cwd),
        env=minimal_env(spirv_val.parent),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=TOOL_TIMEOUT,
    )
    if val_res.returncode != 0 or val_res.stdout.strip() or val_res.stderr.strip():
        raise Refused(
            f"spirv-val failed for {name} (rc={val_res.returncode}):\n{val_res.stdout}\n{val_res.stderr}"
        )
    return name, dxil_bytes, spv_bytes, refl_doc, dx_doc


def compile_all(work: Path) -> dict[str, bytes]:
    tc_root = find_toolchain_root()
    snap_root = work / "tools_snap"
    slangc, dxc_dir, spirv_val = verify_and_snapshot_tools(tc_root, snap_root)
    run_cwd = work / "cwd"
    run_cwd.mkdir(parents=True, exist_ok=True)
    built: dict[str, bytes] = {}
    refl_by_entry: dict[str, dict] = {}
    dx_by_entry: dict[str, dict] = {}
    workers = max(1, min(8, os.cpu_count() or 4))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(
            pool.map(
                lambda spec: _compile_entry(spec, slangc, dxc_dir, spirv_val, run_cwd, work),
                ENTRIES,
            )
        )
    for name, dxil_bytes, spv_bytes, refl_doc, dx_doc in results:
        built[f"shaders/out/{name}.dxil"] = dxil_bytes
        built[f"shaders/out/{name}.spv"] = spv_bytes
        refl_by_entry[name] = refl_doc
        if dx_doc is not None:
            dx_by_entry[name] = dx_doc

    for prog_name, src_rel, entry_names in PROGRAMS:
        docs = [refl_by_entry[e] for e in entry_names]
        dx_docs = [dx_by_entry[e] for e in entry_names] if prog_name in TYPED_PROGRAMS else []
        built[f"shaders/src/gen_{prog_name}.agni"] = generate_agni_reflection(prog_name, src_rel, docs, dx_docs)

    built["shaders/programs/src/lib.agni"] = generate_program_adapters()
    return built


def collect_lock(repo: Path = REPO) -> dict:
    files = {}
    for rel in TRACKED_LOCK_FILES:
        p = repo / rel
        if not p.is_file():
            raise Refused(f"tracked shader file missing: {rel}")
        data = read_capped(p, MAX_BLOB_BYTES, rel)
        files[rel] = {"sha256": sha256_bytes(data), "bytes": len(data)}
    return {"schema": 1, "targets": {"dxil": "sm_6_0", "spirv": "spirv_1_6/vulkan1.3"}, "files": files}


def verify_lock(lock_path: Path = LOCK_FILE, repo: Path = REPO) -> None:
    if not lock_path.is_file():
        raise Refused(f"shader lockfile missing: {lock_path}")
    raw = read_capped(lock_path, MAX_LOCK_BYTES, "shaders.lock.json")
    try:
        lock = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise Refused(f"invalid shaders.lock.json: {err}") from err
    if not isinstance(lock, dict) or type(lock.get("schema")) is not int or lock.get("schema") != 1:
        raise Refused("shaders.lock.json schema must be integer 1")
    files = lock.get("files")
    if not isinstance(files, dict):
        raise Refused("shaders.lock.json 'files' must be an object")
    if set(files.keys()) != set(TRACKED_LOCK_FILES):
        raise Refused(
            f"shaders.lock.json key mismatch: missing={sorted(set(TRACKED_LOCK_FILES) - set(files.keys()))}, "
            f"extra={sorted(set(files.keys()) - set(TRACKED_LOCK_FILES))}"
        )
    for rel in TRACKED_LOCK_FILES:
        meta = files[rel]
        if (
            not isinstance(meta, dict)
            or type(meta.get("bytes")) is not int
            or not isinstance(meta.get("sha256"), str)
        ):
            raise Refused(f"malformed lock entry for {rel}")
        p = repo / rel
        if not p.is_file() or p.is_symlink():
            raise Refused(f"locked file missing or symlink on disk: {rel}")
        data = read_capped(p, MAX_BLOB_BYTES, rel)
        if len(data) != meta["bytes"] or sha256_bytes(data) != meta["sha256"]:
            raise Refused(f"hash/size mismatch for {rel}")
        if rel.endswith(".dxil"):
            validate_dxil_blob(data, rel)
        elif rel.endswith(".spv"):
            validate_spv_blob(data, rel)
    print(f"[shaders] lock verified ({len(TRACKED_LOCK_FILES)}/{len(TRACKED_LOCK_FILES)} files, headers valid)")


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--verify-lock", action="store_true")
    args = ap.parse_args()

    try:
        if args.verify_lock:
            verify_lock()
            return 0

        if args.build:
            if not WINDOWS:
                raise Refused("--build requires Windows pinned shader tools")
            base = Path("C:/repos/tmp/rhift")
            base.mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(prefix="rhift-shd-", dir=str(base)))
            try:
                built = compile_all(work)
                OUT_DIR.mkdir(parents=True, exist_ok=True)
                for rel, data in built.items():
                    (REPO / rel).parent.mkdir(parents=True, exist_ok=True)
                    (REPO / rel).write_bytes(data)
                    print(f"[shaders] wrote {rel} ({len(data)} B, sha256={sha256_bytes(data)[:12]}..)")
                lock = collect_lock()
                LOCK_FILE.write_bytes((json.dumps(lock, indent=2, sort_keys=True) + "\n").encode("utf-8"))
                print(f"[shaders] wrote {LOCK_FILE.relative_to(REPO).as_posix()}")
            finally:
                shutil.rmtree(work, ignore_errors=True)
            return 0

        if args.check:
            verify_lock()
            if WINDOWS:
                base = Path("C:/repos/tmp/rhift")
                base.mkdir(parents=True, exist_ok=True)
                work = Path(tempfile.mkdtemp(prefix="rhift-shd-", dir=str(base)))
                try:
                    fresh = compile_all(work)
                    for rel, data in fresh.items():
                        checked_in = read_capped(REPO / rel, MAX_BLOB_BYTES, rel)
                        if checked_in != data:
                            raise Refused(f"shader regen NOT byte-identical for {rel}")
                        print(f"[shaders] {rel} regen byte-identical ({len(data)} B)")
                finally:
                    shutil.rmtree(work, ignore_errors=True)
            return 0
    except Refused as err:
        print(f"[shaders] ERROR: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
