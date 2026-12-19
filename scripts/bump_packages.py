#!/usr/bin/env python3
"""Set one stable version across published packages and regenerate local locks offline."""

from __future__ import annotations

import argparse
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

# Support python -I without permitting imports from the caller's working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pins_and_locks as checks
from publish_package import public_roots

ROOT = Path(__file__).resolve().parents[1]
SEMVER = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
VERSION = re.compile(r"""(\bversion\s*=\s*["'])""" + SEMVER + r"""(["'])""")
DEPENDENCIES = ("dependencies", "dev-dependencies", "build-dependencies")


def version_key(version: str) -> tuple[int, ...]:
    if not re.fullmatch(SEMVER, version):
        raise ValueError(f"expected stable MAJOR.MINOR.PATCH, got {version!r}")
    return tuple(map(int, version.split(".")))


def manifest_text(path: Path, text: str, public: set[Path], projects: set[Path], version: str) -> str:
    """Edit only existing version fields. Verify the entire parsed result, including aliases."""
    expected = tomllib.loads(text)
    package = expected["package"]
    if path.parent in public:
        if version_key(package["version"]) > version_key(version):
            raise ValueError(f"{path}: refusing to downgrade {package['version']} to {version}")
        package["version"] = version
    pins = set()
    for section in DEPENDENCIES:
        for alias, spec in expected.get(section, {}).items():
            if not isinstance(spec, dict) or "path" not in spec:
                raise ValueError(f"{path}: unsupported non-local dependency {alias}")
            target = (path.parent / spec["path"]).resolve()
            if target not in projects or Path(spec["path"]).is_absolute():
                raise ValueError(f"{path}: expected local project for {alias}")
            if target in public and "version" in spec:
                spec["version"] = version
                pins.add((section, alias))

    lines = text.splitlines(keepends=True)
    section = ""
    for i, line in enumerate(lines):
        header = re.match(r"\s*\[([\w.-]+)\]", line)
        if header:
            section = header[1]
        key = line.partition("=")[0].strip().strip("\"'")
        if (section == "package" and key == "version" and path.parent in public) or (section, key) in pins:
            lines[i] = VERSION.sub(lambda m: m[1] + version + m[2], line, count=1)
    result = "".join(lines)
    if tomllib.loads(result) != expected:
        raise ValueError(f"{path}: unsupported manifest formatting, check inline dependency pins")
    return result


def references(root: Path, public: set[Path], version: str) -> dict[Path, bytes]:
    """Manage only the release fields. Example app, service, ABI and protocol versions are independent."""
    names = {tomllib.loads((p / "agni.toml").read_text("utf-8"))["package"]["name"] for p in public}
    prefix = r"^(?:" + "|".join(sorted(map(re.escape, names))) + r")\s*=\s*"
    docs = {p / "README.md" for p in public if p.parent == root / "packages"}
    docs.update([root / "packages/rhift/docs/guide/01-getting-started.md",
                 root / "packages/veyl/docs/guides/host-integration.md"])
    result = {}

    def update(path: Path, pattern: str, count: int | None = None) -> None:
        text = path.read_bytes().decode()
        revised, found = re.subn(pattern, lambda m: m[1] + version, text, flags=re.MULTILINE)
        if found == 0 or (count is not None and found != count):
            raise ValueError(f"{path}: unexpected release field count {found}")
        result[path] = revised.encode()

    for path in sorted(docs):
        update(path, "(" + prefix + r'(?:\{[^}\n]*\bversion\s*=\s*)?")' + SEMVER + r'(?=")')
    update(root / "README.md", r"^(agni add weft@)" + SEMVER + r"(?=\s|$)", 1)
    update(root / "packages/veyl/tools/sdk/README.md", r"(veyl-)" + SEMVER + r"(?=-Linux\.tar)", 1)
    update(root / "packages/veyl/src/cli/lsp.agni", r'(veyl-lsp\\",\\"version\\":\\")' + SEMVER, 1)
    for package in ("loom", "redis", "s3", "seam", "spool", "syn", "warp"):
        filename = "host.agni" if package in ("loom", "seam") else "diag.agni"
        update(root / "packages" / package / "src" / filename,
               r'((?:Meter|Tracer)\.new\([^,\n]+, ")' + SEMVER + r'(?="\))', 1 if package == "seam" else 2)
    return result


def copy_input(project: Path, destination: Path, value: str) -> None:
    source = (project / value).resolve(strict=True)
    relative = source.relative_to(project)
    target = destination / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def regenerate(root: Path, staged: Path, contents: dict[Path, bytes], agni: str) -> dict[Path, bytes]:
    # Fetch inspects entries and [veyl].project. Never feed it previous lock bytes,
    # artifacts or caches from this checkout.
    for manifest, data in contents.items():
        target = staged / manifest.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        doc = tomllib.loads(data.decode())
        copy_input(manifest.parent, target.parent, doc["package"]["entry"])
        if "veyl" in doc:
            copy_input(manifest.parent, target.parent, doc["veyl"]["project"])

    locks = {}
    for manifest in contents:
        relative = manifest.relative_to(root)
        if relative.parent.as_posix() in checks.LOCKLESS_PROJECTS:
            continue
        target = staged / relative
        run = subprocess.run([agni, "fetch", "--offline", "--manifest-path", str(target)],
                             cwd=target.parent, capture_output=True, text=True)
        if run.returncode:
            raise ValueError(f"{relative}: Agni fetch failed: {(run.stderr or run.stdout).strip()}")
        data = target.with_name("agni.lock").read_bytes()
        for row in tomllib.loads(data.decode())["packages"]:
            path = row["path"]
            if (row["source"] != "path" or PureWindowsPath(path).anchor or
                    not (target.parent / path).resolve().is_relative_to(staged)):
                raise ValueError(f"{relative}: unexpected non-local resolution {path}")
        locks[manifest.with_name("agni.lock")] = data
    errors = checks.check_tree(staged, agni)
    if errors:
        raise ValueError("\n".join(errors))
    return locks


def prepare(root: Path, version: str, agni: str) -> dict[Path, bytes]:
    version_key(version)
    manifests, existing = checks.discover_projects(root / "packages")
    public = set(public_roots(root))
    projects = {path.parent for path in manifests}
    if not public or not public <= projects:
        raise ValueError("missing public package manifest")
    contents = {path: manifest_text(path, path.read_bytes().decode(), public, projects, version).encode()
                for path in manifests}
    metadata = references(root, public, version)
    with tempfile.TemporaryDirectory(prefix="agni-release-") as tmp:
        locks = regenerate(root, Path(tmp).resolve(), contents, agni)
    extra = existing - locks.keys()
    if extra:
        raise ValueError(f"unexpected lock file {min(extra).relative_to(root)}")
    return contents | locks | metadata


def matches(path: Path, expected: bytes) -> bool:
    if not path.exists():
        return False
    actual = path.read_bytes()
    if path.name == "agni.lock":
        # Agni emits LF but a Windows checkout can contain Git-converted CRLF.
        return actual.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n")
    return actual == expected


def write_changes(changes: dict[Path, bytes]) -> None:
    pending = {}
    try:
        for path, data in changes.items():
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                pending[path] = Path(stream.name)
                stream.write(data)
            if path.exists():
                shutil.copymode(path, pending[path])
        for path, tmp in pending.items():
            os.replace(tmp, path)
    finally:
        for tmp in pending.values():
            tmp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="stable MAJOR.MINOR.PATCH for all public packages")
    parser.add_argument("--agni", help="Agni executable (default AGNI_BIN, AGNI, then agni on PATH)")
    parser.add_argument("--check", action="store_true", help="exit 1 on drift without changing the checkout")
    args = parser.parse_args(argv)
    agni = checks.resolve_agni_bin(args.agni)
    if not agni:
        parser.error("Agni executable not found")
    try:
        plan = prepare(ROOT, args.version, agni)
        changes = {p: data for p, data in plan.items() if not matches(p, data)}
        for path in sorted(changes):
            print(path.relative_to(ROOT).as_posix())
        if not args.check:
            write_changes(changes)
        print(f"{args.version}: {len(public_roots(ROOT))} public packages, "
              f"{sum(p.name == 'agni.lock' for p in plan)} verified locks, "
              f"{len(changes)} {'stale' if args.check else 'changed'} files")
        return int(args.check and bool(changes))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"release preparation failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
