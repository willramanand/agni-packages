#!/usr/bin/env python3
"""Recursively verify local path dependency pins and tracked agni.lock files."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".agni",
    ".crux",
    "target",
    "build",
    "build-release",
    "node_modules",
    "__pycache__",
    ".vs",
}
DEFAULT_AGNI = Path(r"C:\repos\cairn\build-release\agni.exe")


def resolve_agni_bin(explicit: str | None) -> str | None:
    if explicit is not None:
        val = explicit.strip()
        return val if val and (Path(val).is_file() or shutil.which(val)) else None
    env = os.environ.get("AGNI_BIN", "").strip()
    if env:
        return env if (Path(env).is_file() or shutil.which(env)) else None
    if DEFAULT_AGNI.is_file():
        return str(DEFAULT_AGNI)
    return shutil.which("agni")


def discover_manifests(root: Path) -> list[Path]:
    manifests: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if "agni.toml" in filenames:
            manifests.append(Path(dirpath) / "agni.toml")
    return sorted(manifests)


def check_manifest_pins(manifest: Path, root: Path) -> list[str]:
    errors: list[str] = []
    proj_rel = manifest.parent.relative_to(root).as_posix()
    doc = tomllib.loads(manifest.read_text(encoding="utf-8"))
    for section in ("dependencies", "dev-dependencies", "build-dependencies"):
        table = doc.get(section, {})
        if not isinstance(table, dict):
            continue
        for alias, spec in table.items():
            if not isinstance(spec, dict) or "path" not in spec:
                continue
            target_dir = (manifest.parent / spec["path"]).resolve()
            target_toml = target_dir / "agni.toml"
            if not target_toml.is_file():
                errors.append(
                    f"[PIN] project={proj_rel} target={alias} ({spec['path']}): missing {target_toml}"
                )
                continue
            target_doc = tomllib.loads(target_toml.read_text(encoding="utf-8"))
            target_pkg = target_doc.get("package", {})
            target_name = target_pkg.get("name", alias)
            target_ver = target_pkg.get("version", "")
            req_ver = spec.get("version")
            if req_ver is not None and req_ver != target_ver:
                errors.append(
                    f"[PIN] project={proj_rel} target={target_name} ({alias}): "
                    f"pinned {req_ver!r} != manifest {target_ver!r}"
                )
    return errors


def check_lockfile(manifest: Path, root: Path, agni_bin: str | None) -> list[str]:
    lock_path = manifest.parent / "agni.lock"
    if not lock_path.is_file():
        return []
    errors: list[str] = []
    proj_rel = manifest.parent.relative_to(root).as_posix()
    lock_doc = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    for pkg in lock_doc.get("packages", []):
        if pkg.get("source") != "path" or "path" not in pkg:
            continue
        target_toml = (manifest.parent / pkg["path"] / "agni.toml").resolve()
        pkg_name = pkg.get("name", "<unknown>")
        if not target_toml.is_file():
            errors.append(
                f"[LOCK] project={proj_rel} target={pkg_name} ({pkg['path']}): missing target manifest"
            )
            continue
        target_doc = tomllib.loads(target_toml.read_text(encoding="utf-8"))
        target_ver = target_doc.get("package", {}).get("version", "")
        lock_ver = pkg.get("version", "")
        if lock_ver != target_ver:
            errors.append(
                f"[LOCK] project={proj_rel} target={pkg_name}: "
                f"locked {lock_ver!r} != manifest {target_ver!r}"
            )

    if agni_bin:
        before = lock_path.read_bytes()
        res = subprocess.run(
            [agni_bin, "fetch", "--manifest-path", str(manifest), "--locked", "--offline"],
            capture_output=True,
            text=True,
        )
        after = lock_path.read_bytes()
        if res.returncode != 0 or after != before:
            if after != before:
                lock_path.write_bytes(before)
            detail = (res.stderr or res.stdout).strip().splitlines()
            msg = detail[-1] if detail else f"exit={res.returncode}"
            errors.append(f"[LOCK] project={proj_rel} target=agni.lock: stale/unlocked ({msg})")
    return errors


def check_tree(root: Path, agni_bin: str | None) -> list[str]:
    manifests = discover_manifests(root)
    errors: list[str] = []
    for manifest in manifests:
        errors.extend(check_manifest_pins(manifest, root))
        errors.extend(check_lockfile(manifest, root, agni_bin))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Root directory to scan recursively for agni.toml / agni.lock",
    )
    parser.add_argument("--agni", default=None, help="Path to agni binary (or set AGNI_BIN)")
    parser.add_argument("--no-agni", action="store_true", help="Skip invoking `agni fetch --locked --offline`")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    agni_bin = None if args.no_agni else resolve_agni_bin(args.agni)
    if not args.no_agni and not agni_bin:
        print("error: agni binary not found (pass --agni, set AGNI_BIN, or pass --no-agni)", file=sys.stderr)
        return 2
    manifests = discover_manifests(root)
    if not manifests:
        print(f"error: no agni.toml manifests found under {root}", file=sys.stderr)
        return 2

    errors = check_tree(root, agni_bin)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print(f"FAILED: {len(errors)} pin/lock issue(s) across {len(manifests)} manifests", file=sys.stderr)
        return 1

    locked_count = sum(1 for m in manifests if (m.parent / "agni.lock").is_file())
    print(f"OK: {len(manifests)} manifests, {locked_count} tracked locks verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
