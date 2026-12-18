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
# This example intentionally resolves against the enclosing Seam checkout on first use.
LOCKLESS_PROJECTS = {"packages/seam/examples/notes_app"}


def resolve_agni_bin(explicit: str | None) -> str | None:
    candidate = explicit if explicit is not None else os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
    selected = shutil.which(candidate)
    return str(Path(selected).absolute()) if selected else None


def discover_projects(root: Path) -> tuple[list[Path], set[Path]]:
    manifests: list[Path] = []
    locks: set[Path] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if "agni.toml" in filenames:
            manifests.append(Path(dirpath) / "agni.toml")
        if "agni.lock" in filenames:
            locks.add(Path(dirpath) / "agni.lock")
    return sorted(manifests), locks


def tracked_locks(root: Path) -> set[Path] | None:
    # Source archives and standalone fixtures have no index. In a checkout, a
    # locally generated lock must not hide a missing file in the next clone.
    if not (root / ".git").exists():
        return None
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", "agni.lock", "*/agni.lock"],
        capture_output=True, check=True,
    )
    return {root / os.fsdecode(name) for name in result.stdout.split(b"\0") if name}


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
    errors: list[str] = []
    proj_rel = manifest.parent.relative_to(root).as_posix()
    lock_doc = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    packages = lock_doc.get("packages", [])
    paths = {
        row["id"]: (manifest.parent / row["path"]).resolve()
        for row in packages if row.get("source") == "path"
    }
    if paths.get(lock_doc.get("root")) != manifest.parent.resolve():
        errors.append(f"[LOCK] project={proj_rel} target=agni.lock: wrong or missing root")
    for pkg in packages:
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
        target = target_doc["package"]
        if pkg_name != target["name"]:
            errors.append(f"[LOCK] project={proj_rel} target={pkg_name}: wrong package name")
        # Check resolved local edges by destination, not by spelling of an alias.
        # Agni remains authoritative for declaration hashes and full graph validity.
        edges = pkg.get("dependencies", {})
        declared = target_doc.get("dependencies", {})
        for alias in sorted(edges.keys() - declared.keys()):
            errors.append(f"[LOCK] project={proj_rel} target=agni.lock: unexpected edge {pkg_name}.{alias}")
        for alias, spec in declared.items():
            if isinstance(spec, dict) and "path" in spec:
                expected = (target_toml.parent / spec["path"]).resolve()
                if paths.get(edges.get(alias)) != expected:
                    errors.append(f"[LOCK] project={proj_rel} target=agni.lock: wrong edge {pkg_name}.{alias}")
        target_ver = target["version"]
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
        after = lock_path.read_bytes() if lock_path.is_file() else None
        if res.returncode != 0 or after != before:
            if after != before:
                lock_path.write_bytes(before)
            detail = (res.stderr or res.stdout).strip().splitlines()
            msg = detail[-1] if detail else f"exit={res.returncode}"
            errors.append(f"[LOCK] project={proj_rel} target=agni.lock: stale/unlocked ({msg})")
    return errors


def check_tree(root: Path, agni_bin: str | None) -> list[str]:
    manifests, locks = discover_projects(root)
    if not manifests:
        return [f"No agni.toml manifests found under {root}"]
    tracked = tracked_locks(root)
    errors: list[str] = []
    required = {
        m.with_name("agni.lock") for m in manifests
        if m.parent.relative_to(root).as_posix() not in LOCKLESS_PROJECTS
    }
    for path in sorted((locks | (tracked or set())) - required):
        project = path.parent.relative_to(root).as_posix()
        errors.append(f"[LOCK] project={project} target=agni.lock: unexpected lock")
    for manifest in manifests:
        project = manifest.parent.relative_to(root).as_posix()
        lock = manifest.with_name("agni.lock")
        try:
            errors.extend(check_manifest_pins(manifest, root))
            if lock not in required:
                continue
            if lock not in locks:
                errors.append(f"[LOCK] project={project} target=agni.lock: missing required lock")
                continue
            if tracked is not None and lock not in tracked:
                errors.append(f"[LOCK] project={project} target=agni.lock: untracked required lock")
            errors.extend(check_lockfile(manifest, root, agni_bin))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"[PIN/LOCK] project={project}: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Root directory to scan recursively for agni.toml / agni.lock",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--agni", default=None, help="Agni executable (default: AGNI_BIN, AGNI, then agni on PATH)")
    mode.add_argument("--no-agni", action="store_true", help="Skip invoking `agni fetch --locked --offline`")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    agni_bin = None if args.no_agni else resolve_agni_bin(args.agni)
    if not args.no_agni and not agni_bin:
        print("error: agni binary not found (pass --agni, set AGNI_BIN or AGNI, or pass --no-agni)", file=sys.stderr)
        return 2
    manifests, locks = discover_projects(root)
    if not manifests:
        print(f"error: no agni.toml manifests found under {root}", file=sys.stderr)
        return 2

    errors = check_tree(root, agni_bin)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        print(f"FAILED: {len(errors)} pin/lock issue(s) across {len(manifests)} manifests", file=sys.stderr)
        return 1

    mode = "static + Agni locked/offline" if agni_bin else "static"
    print(f"OK: {len(manifests)} manifests, {len(locks)} locks verified ({mode})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
