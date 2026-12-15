"""Generate and verify Rhift C/COM bindings via `crux bind-c`.

Targets:
  - D3D12 + DXGI (COM, windows-x64): bindings/d3d12/src/d3d12.agni (+ .bind-c.toml)
    DXGI is bound in the same COM module so DXGI_FORMAT / LUID / IUnknown share
    nominal type identity with D3D12 interfaces.
  - Vulkan Windows (windows-x64, Win32 surface): bindings/vulkan/src/win32.agni (+ .bind-c.toml)
  - Vulkan Linux (linux-x64, xcb surface): bindings/vulkan/src/linux.agni (+ .bind-c.toml)

Modes:
  --generate       Generate bindings for the current OS and update bindings/bindings.lock.json.
  --check          Regenerate into an isolated scratch dir, assert byte-identical .agni outputs
                   and manifest items/inputs, verify lockfile hashes, clang layout parity, and
                   D-C360/D-C362/D-C363 COM safety invariants.
  --verify-layout  Fast gate check: verify all lockfile hashes, check 100% struct/union layout
                   parity via `cruxc check --emit-layout`, and verify COM safety invariants.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from xml.parsers import expat

REPO = Path(__file__).resolve().parent.parent
BINDINGS = REPO / "bindings"
LOCK_FILE = BINDINGS / "bindings.lock.json"
COM_OVERLAY = BINDINGS / "com-overlay.toml"

WINDOWS = os.name == "nt"
DEFAULT_WIN_CRUX = Path("C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/crux.exe")
DEFAULT_WIN_CRUXC = Path("C:/repos/cairn/.claude/worktrees/rhift-cc/build-release/cruxc.exe")
DEFAULT_LINUX_CRUX = Path("/mnt/c/repos/cairn/.claude/worktrees/rhift-cc/build-linux-release/crux")
DEFAULT_LINUX_CRUXC = Path("/mnt/c/repos/cairn/.claude/worktrees/rhift-cc/build-linux-release/cruxc")

WIN_SDK_VERSION = "10.0.26100.0"
VULKAN_SDK_VERSION = "1.4.341.1"
WIN_SDK_ROOT = Path("C:/Program Files (x86)/Windows Kits/10")
VULKAN_SDK_ROOT_WIN = Path(os.environ.get("VULKAN_SDK", f"C:/VulkanSDK/{VULKAN_SDK_VERSION}"))
VULKAN_SDK_ROOT_LINUX = Path(
    os.environ.get("RHIFT_VULKAN_SDK_LINUX", f"/mnt/c/VulkanSDK/{VULKAN_SDK_VERSION}")
)

TRACKED_LOCK_FILES = (
    "bindings/com-overlay.toml",
    "bindings/d3d12/src/d3d12.agni",
    "bindings/d3d12/src/d3d12.bind-c.toml",
    "bindings/vulkan/src/win32.agni",
    "bindings/vulkan/src/win32.bind-c.toml",
    "bindings/vulkan/src/linux.agni",
    "bindings/vulkan/src/linux.bind-c.toml",
)

D3D12_BOUND_HEADERS = (
    "unknwnbase.h",
    "objidlbase.h",
    "d3d12.h",
    "d3d12sdklayers.h",
    "d3dcommon.h",
    "dxgi.h",
    "dxgi1_2.h",
    "dxgi1_3.h",
    "dxgi1_4.h",
    "dxgi1_5.h",
    "dxgi1_6.h",
    "dxgicommon.h",
    "dxgiformat.h",
    "dxgitype.h",
    "dxgidebug.h",
)

D3D12_UMBRELLA = """#define CINTERFACE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <rpc.h>
#include <rpcndr.h>
#include <unknwnbase.h>
#include <objidlbase.h>
#include <d3d12.h>
#include <d3d12sdklayers.h>
#include <dxgi1_6.h>
#include <dxgidebug.h>
"""

VK_WIN32_UMBRELLA = """#define WIN32_LEAN_AND_MEAN
#define VK_USE_PLATFORM_WIN32_KHR
#include <windows.h>
#include <vulkan/vulkan.h>
"""

VK_LINUX_UMBRELLA = """#define VK_USE_PLATFORM_XCB_KHR
#include <xcb/xcb.h>
#include <vulkan/vulkan.h>
"""

# Untrusted input bounds (matching Crux H9.3a).
VK_XML_MAX_BYTES = 64 * 1024 * 1024
VK_XML_MAX_DEPTH = 64
VK_XML_MAX_ELEMENTS = 4 * 1024 * 1024
LOCK_MAX_BYTES = 1 * 1024 * 1024
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")

REQUIRED_ADDRESS_TYPES = {
    "D3D12_CPU_DESCRIPTOR_HANDLE",
    "D3D12_GPU_DESCRIPTOR_HANDLE",
    "D3D12_GPU_VIRTUAL_ADDRESS",
}
REQUIRED_UNSAFE_COM = {
    ("IClassFactory", "CreateInstance"),
    ("ICallFactory", "CreateCall"),
    ("IPSFactoryBuffer", "CreateProxy"),
}


class Refused(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def resolve_tools(crux_arg: str | None, cruxc_arg: str | None) -> tuple[Path, Path]:
    if WINDOWS:
        crux = Path(crux_arg or os.environ.get("CRUX_BIN") or DEFAULT_WIN_CRUX)
        cruxc = Path(cruxc_arg or os.environ.get("CRUXC_BIN") or DEFAULT_WIN_CRUXC)
    else:
        crux = Path(crux_arg or os.environ.get("CRUX_LINUX_BIN") or DEFAULT_LINUX_CRUX)
        cruxc = Path(cruxc_arg or os.environ.get("CRUXC_LINUX_BIN") or DEFAULT_LINUX_CRUXC)
    if not crux.is_file():
        raise SystemExit(f"crux not found: {crux}")
    if not cruxc.is_file():
        raise SystemExit(f"cruxc not found: {cruxc}")
    return crux, cruxc


def clang_builtin_include() -> Path:
    candidates = [
        "C:/Program Files/LLVM/bin/clang.exe" if WINDOWS else "/usr/bin/clang-23",
        "clang",
    ]
    for c in candidates:
        if shutil.which(c) or Path(c).is_file():
            res = subprocess.run([c, "-print-resource-dir"], capture_output=True, text=True, timeout=30)
            if res.returncode == 0 and res.stdout.strip():
                p = Path(res.stdout.strip()) / "include"
                if p.is_dir():
                    return p
    raise SystemExit("cannot locate clang resource include directory")


def _version_key(path: Path) -> tuple[int, ...]:
    parts = []
    for seg in path.name.split("."):
        parts.append(int(seg) if seg.isdigit() else -1)
    return tuple(parts)


def windows_sdk_roots() -> tuple[list[Path], list[Path]]:
    inc_root = WIN_SDK_ROOT / "Include" / WIN_SDK_VERSION
    um = inc_root / "um"
    shared = inc_root / "shared"
    ucrt = inc_root / "ucrt"
    for d in (um, shared, ucrt):
        if not d.is_dir():
            raise SystemExit(f"Windows SDK directory missing: {d}")

    vswhere = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / (
        "Microsoft Visual Studio/Installer/vswhere.exe"
    )
    if not vswhere.is_file():
        raise SystemExit(f"vswhere.exe not found: {vswhere}")
    vs_res = subprocess.run(
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if vs_res.returncode != 0 or not vs_res.stdout.strip():
        raise SystemExit(f"Visual Studio C++ x64 tools not found (rc={vs_res.returncode})")
    msvc_base = Path(vs_res.stdout.strip()) / "VC" / "Tools" / "MSVC"
    msvc_versions = sorted([p for p in msvc_base.iterdir() if p.is_dir()], key=_version_key, reverse=True)
    if not msvc_versions:
        raise SystemExit(f"No MSVC version under {msvc_base}")
    msvc_inc = msvc_versions[0] / "include"
    if not msvc_inc.is_dir():
        raise SystemExit(f"MSVC include missing: {msvc_inc}")
    return [um, shared], [ucrt, msvc_inc]


def _api_includes_vulkan(api_attr: str | None) -> bool:
    return api_attr is None or "vulkan" in [a.strip() for a in api_attr.split(",")]


def parse_vk_xml_contracts(vk_xml: Path) -> list[dict[str, str]]:
    """Bounded, encoding-safe Expat parser for vk.xml pointer contracts."""
    with vk_xml.open("rb") as f:
        data = f.read(VK_XML_MAX_BYTES + 1)
    if len(data) > VK_XML_MAX_BYTES:
        raise Refused(f"vk.xml exceeds {VK_XML_MAX_BYTES} bytes")

    parser = expat.ParserCreate()
    depth = 0
    elements = 0
    root_tag: str | None = None

    # State machine for <command><proto><name>...</name></proto><param>...</param></command>
    in_command = False
    command_api_ok = False
    command_depth = 0
    in_proto = False
    in_proto_name = False
    proto_name_chunks: list[str] = []
    in_param = False
    param_api_ok = False
    param_attrs: dict[str, str] = {}
    param_text_chunks: list[str] = []
    in_param_name = False
    param_name_chunks: list[str] = []
    current_params: list[tuple[str, str, dict[str, str]]] = []

    seen: set[str] = set()
    rows: list[dict[str, str]] = []

    def forbid_dtd(*_args):
        raise Refused("vk.xml contains forbidden DOCTYPE / ENTITY declaration")

    def forbid_ext_entity(*_args):
        raise Refused("vk.xml contains forbidden external entity reference")

    def on_start(tag: str, attrs: dict[str, str]):
        nonlocal depth, elements, root_tag
        nonlocal in_command, command_api_ok, command_depth
        nonlocal in_proto, in_proto_name, proto_name_chunks
        nonlocal in_param, param_api_ok, param_attrs, param_text_chunks, in_param_name, param_name_chunks
        nonlocal current_params

        depth += 1
        elements += 1
        if root_tag is None:
            root_tag = tag
            if root_tag != "registry":
                raise Refused(f"vk.xml root element is <{root_tag}>, expected <registry>")
        if depth > VK_XML_MAX_DEPTH:
            raise Refused(f"vk.xml exceeds max depth {VK_XML_MAX_DEPTH}")
        if elements > VK_XML_MAX_ELEMENTS:
            raise Refused(f"vk.xml exceeds max elements {VK_XML_MAX_ELEMENTS}")

        if tag == "command" and not in_command:
            in_command = True
            command_depth = depth
            command_api_ok = _api_includes_vulkan(attrs.get("api"))
            proto_name_chunks = []
            current_params = []
        elif in_command and command_api_ok:
            if depth == command_depth + 1 and tag == "proto":
                in_proto = True
            elif in_proto and tag == "name":
                in_proto_name = True
            elif depth == command_depth + 1 and tag == "param":
                in_param = True
                param_api_ok = _api_includes_vulkan(attrs.get("api"))
                param_attrs = dict(attrs)
                param_text_chunks = []
                param_name_chunks = []
            elif in_param and param_api_ok and tag == "name":
                in_param_name = True

    def on_char(text: str):
        if in_proto_name:
            proto_name_chunks.append(text)
        if in_param and param_api_ok:
            param_text_chunks.append(text)
            if in_param_name:
                param_name_chunks.append(text)

    def on_end(tag: str):
        nonlocal depth, in_command, in_proto, in_proto_name, in_param, in_param_name
        if in_param and tag == "name":
            in_param_name = False
        elif in_param and tag == "param" and depth == command_depth + 1:
            if param_api_ok:
                current_params.append(
                    ("".join(param_name_chunks).strip(), "".join(param_text_chunks), param_attrs)
                )
            in_param = False
        elif in_proto and tag == "name":
            in_proto_name = False
        elif in_proto and tag == "proto" and depth == command_depth + 1:
            in_proto = False
        elif in_command and tag == "command" and depth == command_depth:
            if command_api_ok:
                function = "".join(proto_name_chunks).strip()
                if function and IDENT_RE.match(function) and function not in seen:
                    seen.add(function)
                    names = [n for n, _decl, _attrs in current_params]
                    for name, decl, attrs in current_params:
                        if "*" not in decl or not IDENT_RE.match(name):
                            continue
                        is_const = decl.lstrip().startswith("const")
                        length = attrs.get("len")
                        optional = (attrs.get("optional") or "").split(",")[0] == "true"
                        row: dict[str, str] = {"function": function, "param": name}
                        if length:
                            first = length.split(",")[0]
                            parts = first.split("->")
                            if first == "null-terminated":
                                row["contract"] = "cstring"
                            elif parts[0] in names and all(IDENT_RE.match(part) for part in parts):
                                row["contract"] = "reads" if is_const else "writes"
                                row["len"] = first
                            else:
                                row["contract"] = "unknown"
                        else:
                            row["contract"] = "optional" if optional else "nonnull"
                        rows.append(row)
            in_command = False
        depth -= 1

    parser.StartDoctypeDeclHandler = forbid_dtd
    parser.EntityDeclHandler = forbid_dtd
    parser.UnparsedEntityDeclHandler = forbid_dtd
    parser.ExternalEntityRefHandler = forbid_ext_entity
    parser.StartElementHandler = on_start
    parser.CharacterDataHandler = on_char
    parser.EndElementHandler = on_end

    try:
        parser.Parse(data, True)
    except expat.ExpatError as err:
        raise Refused(f"vk.xml is not well-formed XML: {err}") from err
    if root_tag != "registry":
        raise Refused("vk.xml is empty or missing <registry> root")
    return rows


def generate_vk_overlay(vk_xml: Path, out_toml: Path) -> None:
    try:
        rows = parse_vk_xml_contracts(vk_xml)
    except Refused as err:
        raise SystemExit(f"refused vk.xml: {err}") from err
    lines = ["# Generated from vk.xml by tools/gen-bindings.py. Do not edit.", "schema = 1"]
    for row in rows:
        lines.append("")
        lines.append("[[param]]")
        for key in ("function", "param", "contract", "len"):
            if key in row:
                lines.append(f'{key} = "{row[key]}"')
    out_toml.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_bind_c(crux: Path, header: Path, module: str, target: str, out_cx: Path, extra_args: list[str]) -> str:
    out_cx.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(crux),
        "bind-c",
        "--header",
        str(header),
        "--module",
        module,
        "--target",
        target,
        "--out",
        str(out_cx),
        *extra_args,
    ]
    t0 = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    ms = int((time.perf_counter() - t0) * 1000)
    if res.returncode != 0:
        raise SystemExit(
            f"bind-c failed for {module} ({target}) in {ms} ms (rc={res.returncode}):\n"
            f"{res.stdout}\n{res.stderr}"
        )
    print(f"[bind-c] {module} ({target}) ok in {ms} ms -> {out_cx.name} ({out_cx.stat().st_size} B)")
    return res.stderr


def gen_d3d12(crux: Path, work: Path, out_cx: Path) -> None:
    bound_roots, sys_roots = windows_sdk_roots()
    com_root = work / "d3d12_inc"
    com_root.mkdir(parents=True, exist_ok=True)
    for hdr in D3D12_BOUND_HEADERS:
        src = next((r / hdr for r in bound_roots if (r / hdr).is_file()), None)
        if src is None:
            raise SystemExit(f"Windows SDK header not found: {hdr}")
        shutil.copyfile(src, com_root / hdr)
    umbrella = work / "d3d12_umbrella.h"
    umbrella.write_text(D3D12_UMBRELLA, encoding="utf-8")
    args = [
        "--com",
        "--define",
        "UNICODE",
        "--include",
        str(com_root),
        "--system-include",
        str(clang_builtin_include()),
        "--overlay",
        str(COM_OVERLAY),
    ]
    for root in bound_roots + sys_roots:
        args += ["--system-include", str(root)]
    stderr = run_bind_c(crux, umbrella, "d3d12", "windows-x64", out_cx, args)
    stale = [
        line
        for line in stderr.splitlines()
        if any(k in line.lower() for k in ("unused", "no wrapper", "unbound", "addref entry", "address entry"))
    ]
    if stale:
        raise SystemExit("stale/unused COM overlay entries reported by bind-c:\n" + "\n".join(stale[:20]))


def gen_vulkan_win32(crux: Path, work: Path, out_cx: Path) -> None:
    vk_inc = VULKAN_SDK_ROOT_WIN / "Include"
    vk_xml = VULKAN_SDK_ROOT_WIN / "share" / "vulkan" / "registry" / "vk.xml"
    if not (vk_inc / "vulkan" / "vulkan.h").is_file():
        raise SystemExit(f"Vulkan SDK header missing: {vk_inc / 'vulkan' / 'vulkan.h'}")
    if not vk_xml.is_file():
        raise SystemExit(f"Vulkan registry missing: {vk_xml}")
    overlay = work / "vk-overlay.toml"
    generate_vk_overlay(vk_xml, overlay)

    bound_roots, sys_roots = windows_sdk_roots()
    umbrella = work / "vk_win32_umbrella.h"
    umbrella.write_text(VK_WIN32_UMBRELLA, encoding="utf-8")
    args = [
        "--include",
        str(vk_inc),
        "--system-include",
        str(clang_builtin_include()),
        "--overlay",
        str(overlay),
    ]
    for root in bound_roots + sys_roots:
        args += ["--system-include", str(root)]
    run_bind_c(crux, umbrella, "win32", "windows-x64", out_cx, args)


def gen_vulkan_linux(crux: Path, work: Path, out_cx: Path) -> None:
    vk_inc_src = VULKAN_SDK_ROOT_LINUX / "Include"
    vk_xml = VULKAN_SDK_ROOT_LINUX / "share" / "vulkan" / "registry" / "vk.xml"
    if not (vk_inc_src / "vulkan" / "vulkan.h").is_file():
        raise SystemExit(f"Vulkan SDK header missing (Linux): {vk_inc_src / 'vulkan' / 'vulkan.h'}")
    if not vk_xml.is_file():
        raise SystemExit(f"Vulkan registry missing (Linux): {vk_xml}")
    # Stage Vulkan headers on native Linux fs (avoids WSL DrvFS stat latency under libclang).
    vk_inc = work / "vk_inc"
    if vk_inc.exists():
        shutil.rmtree(vk_inc)
    shutil.copytree(vk_inc_src, vk_inc)
    overlay = work / "vk-overlay-linux.toml"
    generate_vk_overlay(vk_xml, overlay)

    umbrella = work / "vk_linux_umbrella.h"
    umbrella.write_text(VK_LINUX_UMBRELLA, encoding="utf-8")
    args = [
        "--include",
        str(vk_inc),
        "--system-include",
        str(clang_builtin_include()),
        "--system-include",
        "/usr/include/x86_64-linux-gnu",
        "--system-include",
        "/usr/include",
        "--overlay",
        str(overlay),
    ]
    run_bind_c(crux, umbrella, "linux", "linux-x64", out_cx, args)


def validate_com_overlay(overlay_path: Path) -> None:
    if not overlay_path.is_file() or overlay_path.is_symlink():
        raise Refused(f"com-overlay.toml missing or symlink: {overlay_path}")
    with overlay_path.open("rb") as f:
        data = f.read(LOCK_MAX_BYTES + 1)
    if len(data) > LOCK_MAX_BYTES:
        raise Refused("com-overlay.toml exceeds 1 MiB")
    doc = tomllib.loads(data.decode("utf-8"))
    if type(doc.get("schema")) is not int or doc.get("schema") != 1:
        raise Refused(f"com-overlay.toml schema must be 1, got {doc.get('schema')!r}")

    addr_types = {row.get("type") for row in doc.get("address", [])}
    missing_addr = REQUIRED_ADDRESS_TYPES - addr_types
    if missing_addr:
        raise Refused(f"com-overlay.toml missing required [[address]] entries: {sorted(missing_addr)}")

    unsafe_pairs = {(row.get("interface"), row.get("method")) for row in doc.get("unsafe", [])}
    missing_unsafe = REQUIRED_UNSAFE_COM - unsafe_pairs
    if missing_unsafe:
        raise Refused(f"com-overlay.toml missing required [[unsafe]] entries: {sorted(missing_unsafe)}")

    for row in doc.get("addref", []):
        iface = row.get("interface", "")
        if iface.startswith("ID3D12"):
            raise Refused(f"D-C363 violated in com-overlay.toml: {iface}.{row.get('method')} listed in [[addref]]")


def _extract_fn_headers(text: str) -> list[tuple[bool, str, str]]:
    """Return (is_unsafe, fn_name, params_str) for every `pub [unsafe] fn` across newlines."""
    results: list[tuple[bool, str, str]] = []
    pat = re.compile(r"\bpub\s+(?:(unsafe)\s+)?fn\s+([A-Za-z_][A-Za-z0-9_.]*)(?:\s*<[^>]*>)?\s*\(")
    pos = 0
    while m := pat.search(text, pos):
        is_unsafe = m.group(1) is not None
        name = m.group(2)
        i = m.end()
        depth = 1
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        params = text[m.end() : i - 1]
        results.append((is_unsafe, name, params))
        pos = i
    return results


def _split_top_level_commas(s: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in s:
        if ch in "(<[":
            depth += 1
        elif ch in ")>]":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _compute_transitive_address_types(text: str) -> set[str]:
    """Compute all struct/union/type names that transitively contain D-C360 address types."""
    # Parse `pub [c] struct/union Name { ... }` bodies and `pub type Alias = Target;`
    record_deps: dict[str, set[str]] = {}
    rec_pat = re.compile(r"\bpub\s+(?:c\s+)?(?:struct|union)\s+([A-Za-z_][A-Za-z0-9_]*)[^{;]*\{")
    pos = 0
    while m := rec_pat.search(text, pos):
        name = m.group(1)
        i = m.end()
        depth = 1
        while i < len(text) and depth > 0:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end() : i - 1]
        tokens = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", body))
        record_deps.setdefault(name, set()).update(tokens)
        pos = i

    for m in re.finditer(r"\bpub\s+type\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]+);", text):
        alias, rhs = m.group(1), m.group(2)
        record_deps.setdefault(alias, set()).update(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", rhs))

    addr = set(REQUIRED_ADDRESS_TYPES)
    for name in list(record_deps.keys()):
        upper = name.upper()
        if "DESCRIPTOR_HANDLE" in upper or "GPU_VIRTUAL_ADDRESS" in upper:
            addr.add(name)

    changed = True
    while changed:
        changed = False
        for name, deps in record_deps.items():
            if name not in addr and (deps & addr):
                addr.add(name)
                changed = True
    return addr


def check_d3d12_safety_invariants(d3d12_cx: Path, overlay_path: Path = COM_OVERLAY) -> None:
    try:
        validate_com_overlay(overlay_path)
    except Refused as err:
        raise SystemExit(str(err)) from err

    text = d3d12_cx.read_text(encoding="utf-8")
    com_ifaces = set(
        re.findall(r"\bpub\s+struct\s+([A-Za-z_][A-Za-z0-9_]*)\s+impl\s+unsafe\s+com::Interface\s*\{", text)
    )
    required_ifaces = (
        "ID3D12Device",
        "ID3D12CommandQueue",
        "ID3D12CommandAllocator",
        "ID3D12GraphicsCommandList",
        "ID3D12Fence",
        "ID3D12Resource",
        "ID3D12DescriptorHeap",
        "ID3D12RootSignature",
        "ID3D12PipelineState",
        "ID3D12Debug",
        "ID3D12InfoQueue",
        "IDXGIFactory4",
        "IDXGIAdapter1",
        "IDXGISwapChain3",
    )
    missing = [i for i in required_ifaces if i not in com_ifaces]
    if missing:
        raise SystemExit(f"D3D12 invariant failed: missing sealed COM structs: {missing}")

    addr_types = _compute_transitive_address_types(text)
    fn_headers = _extract_fn_headers(text)

    bad_d3d_iface: list[str] = []
    bad_addr: list[str] = []
    safe_n = 0
    unsafe_n = 0

    for is_unsafe, fn_name, params_str in fn_headers:
        params = _split_top_level_commas(params_str)
        is_method = bool(params) and re.match(r"self\s*:\s*&", params[0]) is not None
        if is_method:
            if is_unsafe:
                unsafe_n += 1
            else:
                safe_n += 1
        if is_unsafe:
            continue

        non_self_params = params[1:] if is_method else params
        for p in non_self_params:
            if ":" not in p:
                continue
            ptype = p.split(":", 1)[1]
            type_idents = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", ptype))
            # D-C363: no safe ID3D12* method may borrow/take any COM interface parameter.
            if fn_name.startswith("ID3D12") and (type_idents & com_ifaces):
                bad_d3d_iface.append(f"{fn_name}({p})")
            # D-C360: no safe wrapper may take any transitive address-bearing type.
            if type_idents & addr_types:
                bad_addr.append(f"{fn_name}({p})")

    if bad_d3d_iface:
        raise SystemExit(
            "D-C363 violated: safe ID3D12* method takes COM interface param:\n"
            + "\n".join(bad_d3d_iface[:20])
        )
    if bad_addr:
        raise SystemExit(
            "D-C360 violated: safe wrapper takes address-bearing param:\n" + "\n".join(bad_addr[:20])
        )
    print(
        f"[safety] d3d12 COM invariants ok (ifaces={len(com_ifaces)}, "
        f"addr_types={len(addr_types)}, safe={safe_n}, unsafe={unsafe_n})"
    )


def verify_layout_parity(cruxc: Path, cx_path: Path, module: str, target: str, work: Path) -> int:
    manifest_path = cx_path.with_suffix(".bind-c.toml")
    if not manifest_path.is_file():
        raise SystemExit(f"missing bind-c manifest: {manifest_path}")
    app = work / f"layout-{module}-{target}"
    shutil.rmtree(app, ignore_errors=True)
    app.mkdir(parents=True)
    shutil.copyfile(cx_path, app / f"{module}.agni")
    (app / "main.agni").write_text(
        f"module layout_check;\nimport {module};\nfn main(): i32 {{ return 0; }}\n",
        encoding="utf-8",
    )
    layout_json = work / f"{module}-{target}.layout.json"
    t0 = time.perf_counter()
    res = subprocess.run(
        [
            str(cruxc),
            "check",
            str(app / "main.agni"),
            "--target",
            target,
            "--emit-layout",
            str(layout_json),
            "--error-limit",
            "0",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    ms = int((time.perf_counter() - t0) * 1000)
    if res.returncode != 0:
        raise SystemExit(
            f"cruxc layout check failed for {module} ({target}) in {ms} ms:\n{res.stdout}\n{res.stderr}"
        )

    crux_records = {
        r["name"].split(".", 1)[1]: r
        for r in json.loads(layout_json.read_text(encoding="utf-8"))["records"]
        if r["name"].startswith(module + ".")
    }
    manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    records = [i for i in manifest.get("item", []) if i["kind"] in ("struct", "union")]
    if not records:
        raise SystemExit(f"layout parity FAILED for {module} ({target}): manifest has 0 records")
    diffs = []
    for item in records:
        mine = crux_records.get(item["name"])
        if mine is None:
            diffs.append(f"{item['name']}: missing in cruxc layout output")
            continue
        if (mine["size"], mine["align"]) != (item["size"], item["align"]):
            diffs.append(
                f"{item['name']}: size/align {mine['size']}/{mine['align']} != clang {item['size']}/{item['align']}"
            )
        offsets = {f["name"]: f["offset"] for f in mine["fields"]}
        for field in item.get("fields", []):
            if "bits" in field:
                continue
            if offsets.get(field["name"]) != field["offset_bits"] // 8:
                diffs.append(
                    f"{item['name']}.{field['name']}: offset {offsets.get(field['name'])} != clang {field['offset_bits'] // 8}"
                )
    if diffs:
        raise SystemExit(
            f"layout parity FAILED for {module} ({target}): {len(diffs)} diffs:\n" + "\n".join(diffs[:40])
        )
    print(f"[layout] {module} ({target}) ok: {len(records)} records match clang 100% ({ms} ms)")
    return len(records)


def collect_lock_entries(repo: Path = REPO) -> dict:
    files = {}
    missing = []
    for rel in TRACKED_LOCK_FILES:
        p = repo / rel
        if not p.is_file():
            missing.append(rel)
            continue
        files[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    if missing:
        raise SystemExit(f"cannot write lockfile, missing tracked binding files: {missing}")
    return {
        "schema": 1,
        "windows_sdk_version": WIN_SDK_VERSION,
        "vulkan_sdk_version": VULKAN_SDK_VERSION,
        "files": files,
    }


def verify_lock_hashes(lock_path: Path = LOCK_FILE, repo: Path = REPO) -> None:
    if not lock_path.is_file():
        raise Refused(f"missing lock file: {lock_path}")
    with lock_path.open("rb") as f:
        raw = f.read(LOCK_MAX_BYTES + 1)
    if len(raw) > LOCK_MAX_BYTES:
        raise Refused(f"lock file exceeds {LOCK_MAX_BYTES} bytes")
    try:
        lock = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as err:
        raise Refused(f"invalid lock JSON: {err}") from err
    if not isinstance(lock, dict) or type(lock.get("schema")) is not int or lock.get("schema") != 1:
        raise Refused(f"lock schema must be 1, got {lock.get('schema') if isinstance(lock, dict) else None!r}")
    files = lock.get("files")
    if not isinstance(files, dict):
        raise Refused("lock 'files' must be a JSON object")
    got_keys = set(files.keys())
    want_keys = set(TRACKED_LOCK_FILES)
    if got_keys != want_keys:
        raise Refused(
            f"lock file entry set mismatch: missing={sorted(want_keys - got_keys)}, "
            f"extra={sorted(got_keys - want_keys)}"
        )
    for rel in TRACKED_LOCK_FILES:
        meta = files[rel]
        if not isinstance(meta, dict) or type(meta.get("bytes")) is not int or not isinstance(meta.get("sha256"), str):
            raise Refused(f"malformed lock entry for {rel}")
        p = repo / rel
        if not p.is_file() or p.is_symlink():
            raise Refused(f"lock entry missing or symlink on disk: {rel}")
        h = hashlib.sha256()
        got_size = 0
        with p.open("rb") as f:
            while chunk := f.read(1 << 20):
                got_size += len(chunk)
                h.update(chunk)
        got_hash = h.hexdigest()
        if got_size != meta["bytes"] or got_hash != meta["sha256"]:
            raise Refused(
                f"lock mismatch for {rel}: got ({got_size}, {got_hash}), expected ({meta['bytes']}, {meta['sha256']})"
            )
    print(f"[lock] {lock_path.name} verified ({len(TRACKED_LOCK_FILES)}/7 entries)")


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--verify-layout", action="store_true")
    ap.add_argument("--crux", default=None)
    ap.add_argument("--cruxc", default=None)
    ap.add_argument("--work-dir", default=None)
    args = ap.parse_args()

    crux, cruxc = resolve_tools(args.crux, args.cruxc)
    if args.work_dir:
        work = Path(args.work_dir)
        work.mkdir(parents=True, exist_ok=True)
        cleanup = False
    else:
        base = Path("C:/repos/tmp/rhift") if WINDOWS else Path.home() / "tmp" / "rhift"
        base.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="rhift-bind-", dir=str(base)))
        cleanup = True

    try:
        d3d12_cx = BINDINGS / "d3d12" / "src" / "d3d12.agni"
        vk_win_cx = BINDINGS / "vulkan" / "src" / "win32.agni"
        vk_lin_cx = BINDINGS / "vulkan" / "src" / "linux.agni"

        if args.generate:
            if WINDOWS:
                gen_d3d12(crux, work, d3d12_cx)
                check_d3d12_safety_invariants(d3d12_cx)
                verify_layout_parity(cruxc, d3d12_cx, "d3d12", "windows-x64", work)
                gen_vulkan_win32(crux, work, vk_win_cx)
                verify_layout_parity(cruxc, vk_win_cx, "win32", "windows-x64", work)
            else:
                gen_vulkan_linux(crux, work, vk_lin_cx)
                verify_layout_parity(cruxc, vk_lin_cx, "linux", "linux-x64", work)
            lock = collect_lock_entries()
            LOCK_FILE.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"[lock] wrote {LOCK_FILE}")
            return 0

        if args.verify_layout:
            try:
                verify_lock_hashes()
            except Refused as err:
                raise SystemExit(f"lock verification failed: {err}") from err
            if WINDOWS:
                check_d3d12_safety_invariants(d3d12_cx)
                verify_layout_parity(cruxc, d3d12_cx, "d3d12", "windows-x64", work)
                verify_layout_parity(cruxc, vk_win_cx, "win32", "windows-x64", work)
            else:
                verify_layout_parity(cruxc, vk_lin_cx, "linux", "linux-x64", work)
            return 0

        if args.check:
            try:
                verify_lock_hashes()
            except Refused as err:
                raise SystemExit(f"lock verification failed: {err}") from err
            regen = work / "regen"
            if WINDOWS:
                r_d3d = regen / "d3d12.agni"
                r_vk = regen / "win32.agni"
                gen_d3d12(crux, work, r_d3d)
                gen_vulkan_win32(crux, work, r_vk)
                for label, checked_in, fresh in (("d3d12.agni", d3d12_cx, r_d3d), ("win32.agni", vk_win_cx, r_vk)):
                    if checked_in.read_bytes() != fresh.read_bytes():
                        raise SystemExit(f"regen NOT byte-identical for {label}")
                    print(f"[regen] {label} byte-identical")
                for label, checked_in, fresh in (
                    ("d3d12.bind-c.toml", d3d12_cx.with_suffix(".bind-c.toml"), r_d3d.with_suffix(".bind-c.toml")),
                    ("win32.bind-c.toml", vk_win_cx.with_suffix(".bind-c.toml"), r_vk.with_suffix(".bind-c.toml")),
                ):
                    if checked_in.read_bytes() != fresh.read_bytes():
                        raise SystemExit(f"regen manifest mismatch for {label}")
                    print(f"[regen] {label} byte-identical")
                check_d3d12_safety_invariants(d3d12_cx)
                verify_layout_parity(cruxc, d3d12_cx, "d3d12", "windows-x64", work)
                verify_layout_parity(cruxc, vk_win_cx, "win32", "windows-x64", work)
            else:
                r_vk = regen / "linux.agni"
                gen_vulkan_linux(crux, work, r_vk)
                if vk_lin_cx.read_bytes() != r_vk.read_bytes():
                    raise SystemExit("regen NOT byte-identical for linux.agni")
                print("[regen] linux.agni byte-identical")
                if vk_lin_cx.with_suffix(".bind-c.toml").read_bytes() != r_vk.with_suffix(".bind-c.toml").read_bytes():
                    raise SystemExit("regen manifest mismatch for linux.bind-c.toml")
                print("[regen] linux.bind-c.toml byte-identical")
                verify_layout_parity(cruxc, vk_lin_cx, "linux", "linux-x64", work)
            return 0
    finally:
        if cleanup:
            shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
