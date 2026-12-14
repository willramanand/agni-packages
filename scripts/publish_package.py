#!/usr/bin/env python3
"""Publish one or all first-party packages from clynx-packages to the Clynx Registry.

Usage:
  CLYNX_REGISTRY_TOKEN=clynx_... python scripts/publish_package.py weft
  CLYNX_REGISTRY_TOKEN=clynx_... python scripts/publish_package.py all
"""
import gzip
import hashlib
import io
import os
import re
import sys
import tarfile
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGES_ROOT = REPO_ROOT / "packages"
API_BASE = os.environ.get("CLYNX_REGISTRY_URL", "https://pkg.willram.dev").rstrip("/")

SKIP_DIRS = {".git", ".clynx", ".crux", "target", "build", "node_modules", "__pycache__", ".vs"}
SKIP_FILES = {"clynx.lock"}


def discover_packages() -> tuple[dict[str, Path], dict[str, str]]:
    dirs: dict[str, Path] = {}
    versions: dict[str, str] = {}
    candidates = sorted(p for p in PACKAGES_ROOT.iterdir() if p.is_dir() and (p / "clynx.toml").is_file())
    for extra in (PACKAGES_ROOT / "rhift" / "bindings" / "d3d12", PACKAGES_ROOT / "rhift" / "bindings" / "vulkan"):
        if (extra / "clynx.toml").is_file():
            candidates.append(extra)
    for pdir in candidates:
        doc = tomllib.loads((pdir / "clynx.toml").read_text(encoding="utf-8"))
        name = doc["package"]["name"]
        ver = doc["package"]["version"]
        dirs[name] = pdir
        versions[name] = ver
    return dirs, versions


def rewrite_manifest(raw_toml: str, pkg_versions: dict[str, str]) -> str:
    doc = tomllib.loads(raw_toml)
    pkg = doc.get("package", {})
    out_lines: list[str] = []
    in_pkg = False
    added_meta = False

    def extra_meta() -> list[str]:
        extra = []
        if "repository" not in pkg:
            extra.append('repository = "https://github.com/willramanand/clynx-packages"')
        if "license" not in pkg:
            extra.append('license = "MIT"')
        return extra

    for line in raw_toml.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            if in_pkg and not added_meta:
                out_lines.extend(extra_meta())
                added_meta = True
            in_pkg = stripped == "[package]"
            out_lines.append(line)
            continue
        m = re.match(r'^([a-zA-Z0-9_-]+)\s*=\s*\{([^}]*path\s*=\s*["\']([^"\']+)["\'][^}]*)\}\s*$', stripped)
        if m:
            alias, inner, path_val = m.group(1), m.group(2), m.group(3)
            target = path_val.split("/")[-1] if path_val.startswith("../") else alias
            ver = pkg_versions.get(target, "0.1.0")
            feat_m = re.search(r"features\s*=\s*(\[[^\]]*\])", inner)
            if target != alias or feat_m:
                parts = [f'version = "^{ver}"']
                if target != alias:
                    parts.append(f'package = "{target}"')
                if feat_m:
                    parts.append(f"features = {feat_m.group(1)}")
                out_lines.append(f'{alias} = {{ {", ".join(parts)} }}')
            else:
                out_lines.append(f'{alias} = "^{ver}"')
            continue
        out_lines.append(line)

    if in_pkg and not added_meta:
        out_lines.extend(extra_meta())

    result = "\n".join(out_lines) + "\n"
    tomllib.loads(result)
    return result


def build_tarball(pkg_dir: Path, pkg_versions: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tf:
            for root, dirs, files in os.walk(pkg_dir):
                dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS)
                for fname in sorted(files):
                    if fname in SKIP_FILES or fname.startswith(".env"):
                        continue
                    fpath = Path(root) / fname
                    if fpath.stat().st_size > 4 * 1024 * 1024:
                        continue
                    rel = fpath.relative_to(pkg_dir).as_posix()
                    data = (
                        rewrite_manifest(fpath.read_text(encoding="utf-8"), pkg_versions).encode("utf-8")
                        if rel == "clynx.toml"
                        else fpath.read_bytes()
                    )
                    info = tarfile.TarInfo(name=rel)
                    info.size = len(data)
                    info.mtime = 0
                    info.mode = 0o644
                    tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def main() -> int:
    token = os.environ.get("CLYNX_REGISTRY_TOKEN", "").strip()
    if not token:
        print("error: CLYNX_REGISTRY_TOKEN environment variable is required", file=sys.stderr)
        return 2
    if len(sys.argv) < 2:
        print("usage: publish_package.py <package-name|all>", file=sys.stderr)
        return 2

    target = sys.argv[1].strip()
    dirs, versions = discover_packages()
    names = sorted(dirs.keys()) if target == "all" else [target]
    failed = 0
    for name in names:
        if name not in dirs:
            print(f"error: unknown package '{name}'", file=sys.stderr)
            failed += 1
            continue
        ver = versions[name]
        tgz = build_tarball(dirs[name], versions)
        sha = hashlib.sha256(tgz).hexdigest()
        req = urllib.request.Request(
            f"{API_BASE}/api/v1/packages/{name}/{ver}",
            data=tgz,
            method="PUT",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/gzip",
                "X-Archive-Sha256": sha,
                "User-Agent": "clynx-packages-ci/0.1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                print(f"PUBLISHED {name}@{ver} ({len(tgz)} B) -> HTTP {resp.status}")
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf-8", errors="replace")
            if err.code == 409 and "version_exists" in body:
                print(f"SKIP {name}@{ver} (already published)")
            else:
                print(f"FAIL {name}@{ver} -> HTTP {err.code}: {body}", file=sys.stderr)
                failed += 1
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
