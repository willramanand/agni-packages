#!/usr/bin/env python3
"""Offline Slang shader compiler, validator & layout reflection verifier for Veyl (DXIL + SPIR-V)."""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SHADERS_DIR = REPO_ROOT / "shaders"
OUT_DIR = SHADERS_DIR / "out"
LOCK_FILE = SHADERS_DIR / "shaders.lock.json"

ENTRYPOINTS: list[tuple[str, str, str, str]] = [
    ("quad_vs", "quad.slang", "vs_main", "vertex"),
    ("quad_ps", "quad.slang", "ps_main", "fragment"),
    ("path_slug_vs", "path_slug.slang", "vs_main", "vertex"),
    ("path_slug_ps", "path_slug.slang", "ps_main", "fragment"),
    ("composite_vs", "composite.slang", "vs_main", "vertex"),
    ("composite_ps", "composite.slang", "ps_main", "fragment"),
    ("backdrop_blur_down_vs", "backdrop_blur_down.slang", "vs_main", "vertex"),
    ("backdrop_blur_down_ps", "backdrop_blur_down.slang", "ps_main", "fragment"),
    ("backdrop_blur_up_vs", "backdrop_blur_up.slang", "vs_main", "vertex"),
    ("backdrop_blur_up_ps", "backdrop_blur_up.slang", "ps_main", "fragment"),
]


def rhift_tool(name: str, executable: str) -> str | None:
    """Use Rhift's declared version even when multiple Slang releases are installed."""
    rhift = REPO_ROOT.parent / "rhift"
    manifest = rhift / "shaders" / "dependencies.json"
    if not manifest.is_file():
        return None
    spec = json.loads(manifest.read_text(encoding="utf-8"))[name]
    root = pathlib.Path(os.environ.get("RHIFT_TOOLCHAIN_DIR") or rhift / ".local" / "toolchain")
    directory = root / f"{name}-{spec['version']}"
    if not directory.is_dir():
        return None
    for relative, expected in spec["files"].items():
        tool = directory / pathlib.Path(relative).name
        if not tool.is_file() or hashlib.sha256(tool.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"missing or mismatched Rhift shader tool: {tool}")
    return str(directory / executable)


def find_slangc() -> str:
    env = os.environ.get("SLANGC")
    if env and pathlib.Path(env).is_file():
        return env
    if pinned := rhift_tool("slang", "slangc.exe"):
        return pinned
    on_path = shutil.which("slangc")
    if on_path:
        return on_path
    candidates = sorted(glob.glob("C:/VulkanSDK/*/Bin/slangc.exe"), reverse=True)
    if candidates:
        return candidates[0]
    raise FileNotFoundError("slangc not found (set SLANGC or install VulkanSDK)")


def find_spirv_val() -> str | None:
    env = os.environ.get("SPIRV_VAL")
    if env and pathlib.Path(env).is_file():
        return env
    if pinned := rhift_tool("spirv_tools", "spirv-val.exe"):
        return pinned
    on_path = shutil.which("spirv-val")
    if on_path:
        return on_path
    candidates = sorted(glob.glob("C:/VulkanSDK/*/Bin/spirv-val.exe"), reverse=True)
    if candidates:
        return candidates[0]
    return None


def validate_dxil_blob(blob: bytes, label: str) -> None:
    if len(blob) < 32 or blob[:4] != b"DXBC" or not any(blob[4:20]):
        raise RuntimeError(f"{label}: invalid/unsigned DXBC container")


def validate_spv_blob(blob: bytes, label: str) -> None:
    if len(blob) < 24 or (len(blob) % 4) != 0:
        raise RuntimeError(f"{label}: invalid SPIR-V size {len(blob)}")
    magic, version = struct.unpack_from("<II", blob, 0)
    major = (version >> 16) & 0xFF
    minor = (version >> 8) & 0xFF
    if magic != 0x07230203 or (major, minor) != (1, 6):
        raise RuntimeError(f"{label}: expected SPIR-V 1.6 magic 0x07230203, got magic=0x{magic:08x} v{major}.{minor}")


def _extract_struct_sizes(refl: dict) -> dict[str, int]:
    """Extracts buffer/UBO element byte sizes from Slang reflection JSON."""
    sizes: dict[str, int] = {}
    for param in refl.get("parameters", []):
        pname = param.get("name")
        ptype = param.get("type") or {}
        if not isinstance(pname, str) or not isinstance(ptype, dict):
            continue
        et = ptype.get("resultType") or ptype.get("elementType") or {}
        if not isinstance(et, dict):
            ev = ptype.get("elementVarLayout") or {}
            if isinstance(ev, dict):
                et = ev.get("type") or {}
        fields = et.get("fields") or []
        if fields:
            end_off = 0
            for f in fields:
                fb = f.get("binding") or {}
                if isinstance(fb.get("offset"), int) and isinstance(fb.get("size"), int):
                    end_off = max(end_off, fb["offset"] + fb["size"])
            if end_off > 0:
                sizes[pname] = end_off
    return sizes


def compile_all(out_dir: pathlib.Path, slangc: str, spirv_val: str | None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: list[dict] = []

    for out_name, src_name, entry, stage in ENTRYPOINTS:
        src_path = SHADERS_DIR / src_name
        spv_path = out_dir / f"{out_name}.spv"
        dxil_path = out_dir / f"{out_name}.dxil"
        refl_path = out_dir / f"{out_name}.refl.json"

        cmd_spv = [
            slangc,
            str(src_path),
            "-I",
            str(SHADERS_DIR),
            "-target",
            "spirv",
            "-profile",
            "spirv_1_6",
            "-fvk-use-entrypoint-name",
            "-stage",
            stage,
            "-entry",
            entry,
            "-reflection-json",
            str(refl_path),
            "-o",
            str(spv_path),
        ]
        res_spv = subprocess.run(cmd_spv, capture_output=True, text=True, check=False)
        if res_spv.returncode != 0 or res_spv.stderr.strip():
            raise RuntimeError(f"slangc SPIR-V failed/warned for {src_name}:{entry}:\n{res_spv.stdout}\n{res_spv.stderr}")

        spv_bytes = spv_path.read_bytes()
        validate_spv_blob(spv_bytes, out_name)
        if spirv_val:
            val = subprocess.run([spirv_val, "--target-env", "vulkan1.3", str(spv_path)], capture_output=True, text=True, check=False)
            if val.returncode != 0:
                raise RuntimeError(f"spirv-val failed for {out_name}.spv:\n{val.stdout}\n{val.stderr}")

        cmd_dxil = [
            slangc,
            str(src_path),
            "-I",
            str(SHADERS_DIR),
            "-target",
            "dxil",
            "-profile",
            "sm_6_0",
            "-stage",
            stage,
            "-entry",
            entry,
            "-o",
            str(dxil_path),
        ]
        res_dxil = subprocess.run(cmd_dxil, capture_output=True, text=True, check=False)
        if res_dxil.returncode != 0 or res_dxil.stderr.strip():
            raise RuntimeError(f"slangc DXIL failed/warned for {src_name}:{entry}:\n{res_dxil.stdout}\n{res_dxil.stderr}")

        dxil_bytes = dxil_path.read_bytes()
        validate_dxil_blob(dxil_bytes, out_name)

        refl = json.loads(refl_path.read_text(encoding="utf-8"))
        refl_path.unlink(missing_ok=True)
        sizes = _extract_struct_sizes(refl)
        if "g_frame" in sizes and sizes["g_frame"] != 32:
            raise RuntimeError(f"{out_name}: g_frame size {sizes['g_frame']} != 32 bytes")
        if "g_quads" in sizes and sizes["g_quads"] != 64:
            raise RuntimeError(f"{out_name}: g_quads element size {sizes['g_quads']} != 64 bytes")
        if "g_paint_words" in sizes and sizes["g_paint_words"] != 16:
            raise RuntimeError(f"{out_name}: g_paint_words element size {sizes['g_paint_words']} != 16 bytes")
        if "g_layer" in sizes and sizes["g_layer"] != 32:
            raise RuntimeError(f"{out_name}: g_layer size {sizes['g_layer']} != 32 bytes")
        if "g_blur" in sizes and sizes["g_blur"] != 32:
            raise RuntimeError(f"{out_name}: g_blur size {sizes['g_blur']} != 32 bytes")

        artifacts.append(
            {
                "name": out_name,
                "source": src_name,
                "entry": entry,
                "stage": stage,
                "spv_bytes": len(spv_bytes),
                "spv_sha256": hashlib.sha256(spv_bytes).hexdigest(),
                "dxil_bytes": len(dxil_bytes),
                "dxil_sha256": hashlib.sha256(dxil_bytes).hexdigest(),
                "sizes": sizes,
            }
        )

    return {"slangc": slangc, "spirv_val": spirv_val or "none", "count": len(artifacts), "entrypoints": artifacts}


def verify_lock() -> dict:
    if not LOCK_FILE.is_file():
        raise RuntimeError(f"missing {LOCK_FILE}")
    lock = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
    for ent in lock["entrypoints"]:
        name = ent["name"]
        spv_p = OUT_DIR / f"{name}.spv"
        dxil_p = OUT_DIR / f"{name}.dxil"
        spv = spv_p.read_bytes()
        dxil = dxil_p.read_bytes()
        validate_spv_blob(spv, name)
        validate_dxil_blob(dxil, name)
        if hashlib.sha256(spv).hexdigest() != ent["spv_sha256"]:
            raise RuntimeError(f"{name}.spv hash mismatch against shaders.lock.json")
        if hashlib.sha256(dxil).hexdigest() != ent["dxil_sha256"]:
            raise RuntimeError(f"{name}.dxil hash mismatch against shaders.lock.json")
    return {"verified": len(lock["entrypoints"]), "lock_file": str(LOCK_FILE)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile Veyl Slang shaders to DXIL + SPIR-V")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true", help="Compile all shaders to shaders/out and write shaders.lock.json")
    group.add_argument("--check", action="store_true", help="Compile all shaders into a temporary directory and verify lock + byte parity")
    group.add_argument("--verify-lock", action="store_true", help="Verify committed shaders/out/*.{dxil,spv} against shaders.lock.json")
    group.add_argument("--out-dir", type=pathlib.Path, help="Emit .dxil and .spv outputs here")
    args = parser.parse_args(argv)

    if args.verify_lock:
        print(json.dumps(verify_lock(), indent=2))
        return 0

    slangc = find_slangc()
    spirv_val = find_spirv_val()
    if args.build:
        summary = compile_all(OUT_DIR, slangc, spirv_val)
        LOCK_FILE.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return 0

    if args.check:
        verify_lock()
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            summary = compile_all(td_path, slangc, spirv_val)
            for ent in summary["entrypoints"]:
                name = ent["name"]
                if (td_path / f"{name}.spv").read_bytes() != (OUT_DIR / f"{name}.spv").read_bytes():
                    raise RuntimeError(f"{name}.spv not byte-identical to committed output")
                if (td_path / f"{name}.dxil").read_bytes() != (OUT_DIR / f"{name}.dxil").read_bytes():
                    raise RuntimeError(f"{name}.dxil not byte-identical to committed output")
        print(json.dumps(summary, indent=2))
        return 0

    summary = compile_all(args.out_dir, slangc, spirv_val)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
