"""Generate and verify Rhift C/COM bindings via `agni bind-c`.

Targets:
  - D3D12 + DXGI (COM, windows-x64): bindings/d3d12/src/d3d12.agni (+ .bind-c.toml)
    DXGI is bound in the same COM module so DXGI_FORMAT / LUID / IUnknown share
    nominal type identity with D3D12 interfaces.
  - Vulkan Windows (windows-x64, Win32 surface): bindings/vulkan/src/win32.agni (+ .bind-c.toml)
  - Vulkan Linux (linux-x64, xcb surface): bindings/vulkan/src/linux.agni (+ .bind-c.toml)

Modes:
  --generate       Stage and validate raw inputs, then write host modules and native manifests.
  --finalize-lock  Validate all three pairs across both hosts and write the shared lock.
  --recover-raw    Recover the exact three raw pairs into a new directory.
  --check          Verify the lock and COM invariants, regenerate this host and compare
                   both files byte for byte, then verify derived layout parity.
  --verify-layout  Verify the lock, COM invariants and derived layouts on this host.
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
from typing import NamedTuple
from xml.parsers import expat

REPO = Path(__file__).resolve().parent.parent
BINDINGS = REPO / "bindings"
LOCK_FILE = BINDINGS / "bindings.lock.json"
COM_OVERLAY = BINDINGS / "com-overlay.toml"

WINDOWS = os.name == "nt"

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


def run_bind_c(agni: Path, header: Path, module: str, target: str, out_cx: Path, extra_args: list[str]) -> str:
    out_cx.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(agni),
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


def gen_d3d12(agni: Path, work: Path, out_cx: Path) -> None:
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
    stderr = run_bind_c(agni, umbrella, "d3d12", "windows-x64", out_cx, args)
    stale = [
        line
        for line in stderr.splitlines()
        if any(k in line.lower() for k in ("unused", "no wrapper", "unbound", "addref entry", "address entry"))
    ]
    if stale:
        raise SystemExit("stale/unused COM overlay entries reported by bind-c:\n" + "\n".join(stale[:20]))


def gen_vulkan_win32(agni: Path, work: Path, out_cx: Path) -> None:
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
    run_bind_c(agni, umbrella, "win32", "windows-x64", out_cx, args)


def gen_vulkan_linux(agni: Path, work: Path, out_cx: Path) -> None:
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
    run_bind_c(agni, umbrella, "linux", "linux-x64", out_cx, args)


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
    pat = re.compile(r"\bpub\s+(?:(unsafe)\s+)?fn\s+([A-Za-z_][A-Za-z0-9_.:]*)(?:\s*<[^>]*>)?\s*\(")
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
        re.findall(r"\bpub\s+struct\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*|\s+impl\s+)unsafe\s+com::Interface\s*\{", text)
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
        has_explicit_self = bool(params) and re.match(r"self\s*:\s*&", params[0]) is not None
        is_method = has_explicit_self or ("." in fn_name and "::" not in fn_name)
        if is_method:
            if is_unsafe:
                unsafe_n += 1
            else:
                safe_n += 1
        if is_unsafe:
            continue

        non_self_params = params[1:] if has_explicit_self else params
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


def verify_layout_parity(agni: Path, cx_path: Path, module: str, target: str, work: Path) -> int:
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
            str(agni),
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
            f"agni layout check failed for {module} ({target}) in {ms} ms:\n{res.stdout}\n{res.stderr}"
        )

    agni_records = {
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
        mine = agni_records.get(item["name"])
        if mine is None:
            diffs.append(f"{item['name']}: missing in agni layout output")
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


# A receipt binds one reviewed binder output to the complete historical Rhift
# declaration inventory. Never learn these pins from --generate or --finalize-lock.
# See bindings/README.md for the review procedure and digest encoding.
class Receipt(NamedTuple):
    target: str
    raw_sha256: str
    manifest_sha256: str
    policy_sha256: str


OVERLAY_SHA256 = "25babcabfbb27f8ee4ac57a41aa1e10608b31675324b83e1febb408cac31d138"
RECEIPTS = {
    "d3d12": Receipt(
        "windows-x64",
        "2bfe721dd7f18505f77603fe843157273ec3d4c956d07248a08aaca639353dcb",
        "b9da3dcbbcef714b3c96401ea92c0249208a541d3d4e3a503a9ad392e185def5",
        "bf8ad60b25a1c7a95ef3f0b6f56e7053c92af6986cb7e4cc3f1a3b9dd1a13e68",
    ),
    "win32": Receipt(
        "windows-x64",
        "fceec7748f5b4fce93ae053a5cf611d43ba12f46abbcdaf340189c1ad226ef44",
        "ad11fae106ab70a8ac20218778ebe7e0211dc8791231f148882f8741be63b03a",
        "239ab273824102503eb8c12e625e3afff37c84e519c82dcae8813efb353e78f8",
    ),
    "linux": Receipt(
        "linux-x64",
        "e26ce867074ee3934d9e386d7b7589eb7832b33ce5dd6dca17c7983d9c5fe023",
        "15b706517434a57b9035a1d9fcbfc50d5e126f328f54cce1abdff0ec484ffbb6",
        "5ee9d492fcc7735fc18d12d1cd35a8340f89b17b743571fa77a8d4abb3e1b20f",
    ),
}
PLAIN_RECORDS = {"VkExtent3D", "VkQueueFamilyProperties", "VkExtensionProperties", "VkLayerProperties"}
DECLARATION = re.compile(
    r"(?m)^pub (?P<kind>c struct|c union|c enum|distinct|struct) (?P<name>[A-Za-z_][A-Za-z_0-9]*)"
    r"(?:[^{;\n]+)?(?:;| \{\n(?:[^\n]*\n)*?^\})"
)


def binding_path(repo: Path, module: str) -> Path:
    package = "d3d12" if module == "d3d12" else "vulkan"
    return repo / "bindings" / package / "src" / f"{module}.agni"


def _module_header(module: str) -> str:
    os_attr = "" if module == "d3d12" else f'@target::os("{RECEIPTS[module].target.split("-")[0]}")\n'
    return f"// Rhift traits applied by tools/gen-bindings.py. See bindings/README.md.\n{os_attr}module {module};"


def _apply_traits(module: str, text: str) -> str:
    """Compute a candidate in memory. Release it only for the exact audited inventory."""
    decisions = {}

    def annotate(match: re.Match) -> str:
        kind, name = match["kind"], match["name"]
        if name in decisions:
            raise Refused(f"{module}: duplicate declaration {name}")
        traits = "unchanged"
        changed = match[0]
        if kind in ("c struct", "c union"):
            traits = "Copy, Plain" if name in PLAIN_RECORDS else "Copy"
            changed = changed.replace(" {\n", f": {traits} {{\n", 1)
        elif kind in ("c enum", "distinct"):
            traits = "Copy, Plain" if kind == "c enum" else "Copy"
            changed += f"\n{name} impl {traits};"
        # Plain Agni structs include the sealed COM wrappers. Leave them alone.
        shape = hashlib.sha256(match[0].encode()).hexdigest()
        decisions[name] = f"{kind}\t{name}\t{shape}\t{traits}\n"
        return changed

    result = DECLARATION.sub(annotate, text)
    inventory = "".join(decisions[name] for name in sorted(decisions))
    if hashlib.sha256(inventory.encode()).hexdigest() != RECEIPTS[module].policy_sha256:
        raise Refused(f"{module}: declaration policy drift, review every changed declaration")
    return result


def _apply_oo_syntax(module: str, text: str) -> str:
    """Translate raw bind-c legacy syntax into Beta2026 OO syntax."""
    if module != "d3d12":
        return text
    text = re.sub(
        r"(?m)^(pub struct \w+) impl (unsafe com::Interface) \{$",
        r"\1: \2 {",
        text,
    )
    text = re.sub(r"(?m)^(pub fn \w+)\.iid\(\)", r"\1::iid()", text)
    text = re.sub(r"\bU\.iid\(\)", "U::iid()", text)
    text = re.sub(r"\bcom::Com<(\w+)>\.(adopt_out|adopt_ptr)\(", r"com::Com<\1>::\2(", text)
    text = re.sub(r"\bmemory::Uninit<(\w+)>\.new\(", r"memory::Uninit<\1>::new(", text)
    text = re.sub(
        r"(?m)^(pub (?:unsafe )?fn (\w+)\.\w+(?:<[^>]+>)?\()self: &\2(?:,\s*)?",
        r"\1",
        text,
    )
    return text


def _revert_oo_syntax(module: str, text: str) -> str:
    """Undo Beta2026 OO syntax back to the reviewed raw bind-c form."""
    if module != "d3d12":
        return text
    text = re.sub(
        r"(?m)^(pub (?:unsafe )?fn (\w+)\.\w+(?:<[^>]+>)?\()(\))",
        r"\1self: &\2\3",
        text,
    )
    text = re.sub(
        r"(?m)^(pub (?:unsafe )?fn (\w+)\.\w+(?:<[^>]+>)?\()(?!self: &\2\b)",
        r"\1self: &\2, ",
        text,
    )
    text = re.sub(r"\bmemory::Uninit<(\w+)>::new\(", r"memory::Uninit<\1>.new(", text)
    text = re.sub(r"\bcom::Com<(\w+)>::(adopt_out|adopt_ptr)\(", r"com::Com<\1>.\2(", text)
    text = re.sub(r"\bU::iid\(\)", "U.iid()", text)
    text = re.sub(r"(?m)^(pub fn \w+)::iid\(\)", r"\1.iid()", text)
    text = re.sub(
        r"(?m)^(pub struct \w+): (unsafe com::Interface) \{$",
        r"\1 impl \2 {",
        text,
    )
    return text


def derive(module: str, raw: bytes, manifest: bytes) -> bytes:
    receipt = RECEIPTS[module]
    if hashlib.sha256(raw).hexdigest() != receipt.raw_sha256:
        raise Refused(f"{module}: unreviewed raw source")
    if hashlib.sha256(manifest).hexdigest() != receipt.manifest_sha256:
        raise Refused(f"{module}: unreviewed bind-c manifest")
    text = _apply_traits(module, raw.decode("utf-8"))
    text = _apply_oo_syntax(module, text)
    return text.replace(f"module {module};", _module_header(module), 1).encode("utf-8")


def recover_raw(module: str, derived: bytes, manifest: bytes) -> bytes:
    """Undo only the Rhift additions, then prove both byte streams exactly."""
    try:
        text = derived.decode("utf-8")
    except UnicodeDecodeError as err:
        raise Refused(f"{module}: invalid derived source") from err
    text = text.replace(_module_header(module), f"module {module};", 1)
    text = _revert_oo_syntax(module, text)
    text = re.sub(r"(?m)^(pub c (?:struct|union) \w+): (Copy(?:, Plain)?) \{$", r"\1 {", text)
    text = re.sub(r"(?m)^\w+ impl Copy(?:, Plain)?;\n", "", text)
    raw = text.encode("utf-8")
    if derive(module, raw, manifest) != derived:
        raise Refused(f"{module}: derived module differs from reviewed transformation")
    return raw


def validate_overlay_pin(repo: Path) -> None:
    overlay = repo / "bindings/com-overlay.toml"
    if overlay.is_symlink() or not overlay.is_file() or sha256_file(overlay) != OVERLAY_SHA256:
        raise Refused("unreviewed COM overlay")


def validated_inputs(repo: Path) -> dict:
    validate_overlay_pin(repo)
    inputs = {}
    for module, receipt in RECEIPTS.items():
        path = binding_path(repo, module)
        manifest = path.with_suffix(".bind-c.toml").read_bytes()
        raw = recover_raw(module, path.read_bytes(), manifest)
        # Keep the binder's own output digest verbatim. The SHA-256 pins
        # authenticate the entire raw pair without a third-party hash library.
        data = tomllib.loads(manifest.decode("utf-8"))
        if (data["module"], data["target"], data["generator"]) != (module, receipt.target, 10):
            raise Refused(f"{module}: wrong bind-c receipt")
        inputs[module] = {
            "target": receipt.target,
            "sha256": receipt.raw_sha256,
            "bytes": len(raw),
            "output": data["output"],
            "policy_sha256": receipt.policy_sha256,
        }
    check_d3d12_safety_invariants(binding_path(repo, "d3d12"), repo / "bindings/com-overlay.toml")
    return inputs


def collect_lock_entries(repo: Path = REPO) -> dict:
    files = {}
    missing = []
    for rel in TRACKED_LOCK_FILES:
        p = repo / rel
        if not p.is_file() or p.is_symlink():
            missing.append(rel)
            continue
        files[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    if missing:
        raise SystemExit(f"cannot write lockfile, missing tracked binding files: {missing}")
    return {
        "schema": 2,
        "raw_inputs": validated_inputs(repo),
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
    if not isinstance(lock, dict) or type(lock.get("schema")) is not int or lock.get("schema") != 2:
        raise Refused(f"lock schema must be 2, got {lock.get('schema') if isinstance(lock, dict) else None!r}")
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
    if lock.get("raw_inputs") != validated_inputs(repo):
        raise Refused("raw binding receipt mismatch")
    if lock.get("windows_sdk_version") != WIN_SDK_VERSION or lock.get("vulkan_sdk_version") != VULKAN_SDK_VERSION:
        raise Refused("lock SDK version mismatch")
    print(f"[lock] {lock_path.name} verified ({len(TRACKED_LOCK_FILES)}/7 entries)")


def run_host(agni: Path, work: Path, generate: bool, verify_only: bool) -> None:
    targets = {"d3d12": gen_d3d12, "win32": gen_vulkan_win32} if WINDOWS else {"linux": gen_vulkan_linux}
    staged = {}
    for module, emit in targets.items():
        dest = binding_path(REPO, module)
        path = dest
        if not verify_only:
            raw_path = work / "raw" / dest.name
            emit(agni, work, raw_path)
            manifest = raw_path.with_suffix(".bind-c.toml").read_bytes()
            source = derive(module, raw_path.read_bytes(), manifest)
            path = work / "derived" / dest.name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source)
            path.with_suffix(".bind-c.toml").write_bytes(manifest)
            if module == "d3d12":
                check_d3d12_safety_invariants(raw_path)
                check_d3d12_safety_invariants(path)
            for out, data in ((dest, source), (dest.with_suffix(".bind-c.toml"), manifest)):
                if generate:
                    if out.is_symlink():
                        raise Refused(f"unexpected symlink: {out}")
                    staged[out] = data
                elif out.read_bytes() != data:
                    raise Refused(f"regen mismatch for {out}")
                else:
                    print(f"[regen] {out.name} byte-identical")
        verify_layout_parity(agni, path, module, RECEIPTS[module].target, work)

    # A failed host check must not overwrite the previous good artifacts.
    if generate:
        for out, data in staged.items():
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        print("[regen] host files written. Run --finalize-lock after combining both hosts.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--verify-layout", action="store_true")
    mode.add_argument("--finalize-lock", action="store_true")
    mode.add_argument("--recover-raw", type=Path, metavar="DIR")
    ap.add_argument("--agni", help="Path or command name for the Agni executable")
    ap.add_argument("--work-dir", help="Keep a fresh work directory under this path")
    args = ap.parse_args()

    if args.finalize_lock:
        if LOCK_FILE.is_symlink():
            raise Refused(f"unexpected symlink: {LOCK_FILE}")
        lock = collect_lock_entries()
        LOCK_FILE.write_bytes((json.dumps(lock, indent=2, sort_keys=True) + "\n").encode())
        print(f"[lock] wrote {LOCK_FILE}")
        return 0

    if args.generate:
        validate_overlay_pin(REPO)
    else:
        verify_lock_hashes()

    if args.recover_raw:
        if args.recover_raw.exists():
            raise Refused("select a new directory for raw output")
        args.recover_raw.mkdir(parents=True)
        for module in RECEIPTS:
            path = binding_path(REPO, module)
            manifest = path.with_suffix(".bind-c.toml").read_bytes()
            out = args.recover_raw / path.name
            out.write_bytes(recover_raw(module, path.read_bytes(), manifest))
            out.with_suffix(".bind-c.toml").write_bytes(manifest)
        return 0

    requested = args.agni if args.agni is not None else (
        os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
    )
    selected = shutil.which(requested)
    if not selected:
        ap.error(f"Agni executable not found: {requested!r}")
    agni = Path(selected).absolute()
    base = Path(args.work_dir) if args.work_dir else (
        Path("C:/repos/tmp/rhift") if WINDOWS else Path.home() / "tmp" / "rhift"
    )
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="rhift-bind-", dir=base.resolve()))
    try:
        if args.work_dir:
            print(f"[work] {work}")
        run_host(agni, work, args.generate, args.verify_layout)
    finally:
        if not args.work_dir:
            shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as err:
        raise SystemExit(str(err)) from err
