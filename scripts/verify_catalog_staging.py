#!/usr/bin/env python3
"""Offline A1/A2 staging and catalog metadata verification harness.

Stages representative official packages into disposable temp directories using
publish_package.py's staging/archive functions, verifies manifest rules and
deterministic byte-identical archives, and validates catalog/metadata.json
coverage and A2 schema rules for every official package in the workspace.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_package as pub

REPRESENTATIVE_PACKAGES = (
    "weft",
    "warp",
    "sql-sqlite",
    "cord",
    "seam",
    "rhift",
    "rhift_d3d12",
    "rhift_vulkan",
)
DEFERRED_PACKAGE_KEYS = frozenset({"keywords", "categories", "agni-version", "platforms"})
ALLOWED_PACKAGE_KEYS = frozenset({
    "name",
    "version",
    "entry",
    "license",
    "description",
    "repository",
    "homepage",
})
ALLOWED_CATEGORIES = frozenset({
    "web",
    "networking",
    "desktop",
    "graphics",
    "database",
    "storage",
    "security",
    "cli",
    "infrastructure",
    "data-formats",
})
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class VerificationError(ValueError):
    """Raised when staging, archive, or catalog metadata verification fails."""


def workspace_package_files(repo: Path = pub.REPO_ROOT) -> dict[str, bytes]:
    """Read tracked files under packages/ from the working tree."""
    raw = subprocess.check_output(["git", "ls-files", "-z", "--", "packages"], cwd=repo)
    files: dict[str, bytes] = {}
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        rel = entry.decode("utf-8")
        if rel.endswith(pub.LOCAL_FILES):
            continue
        if rel in files:
            raise VerificationError(f"duplicate tracked package path: {rel}")
        pub.check_path(rel)
        path = repo / rel
        if path.is_symlink() or not path.is_file():
            raise VerificationError(f"expected regular tracked file at {rel}")
        if path.stat().st_size > pub.MAX_FILE:
            raise VerificationError(f"file exceeds {pub.MAX_FILE} bytes: {rel}")
        files[rel] = path.read_bytes()
    return files


def check_package_manifest_keys(name: str, pkg_table: dict, source: str) -> None:
    """Reject deferred manifest keys and unexpected [package] keys."""
    deferred = sorted(DEFERRED_PACKAGE_KEYS & set(pkg_table))
    if deferred:
        raise VerificationError(
            f"{name}: unapproved deferred [package] keys in {source}: {deferred}"
        )
    unexpected = sorted(set(pkg_table) - ALLOWED_PACKAGE_KEYS)
    if unexpected:
        raise VerificationError(
            f"{name}: unexpected [package] keys in {source}: {unexpected}"
        )


def verify_archive_bytes(archive: pub.Archive, expected_name: str | None = None) -> dict:
    """Verify a staged .tar.gz archive's digest, manifest rules, and hygiene."""
    actual_digest = hashlib.sha256(archive.data).hexdigest()
    if actual_digest != archive.digest:
        raise VerificationError(
            f"{archive.label}: sha256 mismatch expected={archive.digest} actual={actual_digest}"
        )
    if expected_name is not None and archive.name != expected_name:
        raise VerificationError(
            f"{archive.label}: expected archive package {expected_name!r}, got {archive.name!r}"
        )
    members: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive.data), mode="r:gz") as tar:
        for item in tar:
            if not item.isfile():
                raise VerificationError(f"{archive.label}: non-regular archive member {item.name!r}")
            if item.name in members:
                raise VerificationError(f"{archive.label}: duplicate archive member {item.name!r}")
            if f"/{item.name}".endswith(pub.LOCAL_FILES):
                raise VerificationError(f"{archive.label}: local-only file leaked into archive: {item.name}")
            extracted = tar.extractfile(item)
            if extracted is None:
                raise VerificationError(f"{archive.label}: unreadable archive member {item.name!r}")
            members[item.name] = extracted.read()
    manifest_bytes = members.get("agni.toml")
    if manifest_bytes is None:
        raise VerificationError(f"{archive.label}: missing agni.toml in archive")
    if len(manifest_bytes) > pub.MAX_MANIFEST:
        raise VerificationError(f"{archive.label}: agni.toml exceeds {pub.MAX_MANIFEST} bytes")
    if "README.md" not in members:
        raise VerificationError(f"{archive.label}: missing README.md in archive")
    try:
        doc = tomllib.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise VerificationError(f"{archive.label}: invalid agni.toml: {exc}") from exc
    pkg = doc.get("package")
    if not isinstance(pkg, dict):
        raise VerificationError(f"{archive.label}: missing or non-table [package] in agni.toml")
    if pkg.get("name") != archive.name:
        raise VerificationError(
            f"{archive.label}: manifest name {pkg.get('name')!r} != archive name {archive.name!r}"
        )
    if pkg.get("version") != archive.version:
        raise VerificationError(
            f"{archive.label}: manifest version {pkg.get('version')!r} != archive version {archive.version!r}"
        )
    pub.validate_description(archive.name, pkg.get("description"), "staged archive agni.toml")
    check_package_manifest_keys(archive.name, pkg, "staged archive agni.toml")
    return doc


def stage_target(files: dict[str, bytes], target: str, out_dir: Path) -> list[pub.Archive]:
    """Stage target and its dependency closure into out_dir using publish_package.plan."""
    archives = pub.plan(files, target)
    out_dir.mkdir(parents=True, exist_ok=True)
    for archive in archives:
        dest = out_dir / f"{archive.name}-{archive.version}.tar.gz"
        dest.write_bytes(archive.data)
    return archives


def verify_staged_file(path: Path, expected: pub.Archive) -> dict:
    """Read a staged archive from disk, verify exact bytes, and inspect contents."""
    if not path.is_file():
        raise VerificationError(f"{expected.label}: missing staged archive {path}")
    raw = path.read_bytes()
    actual_digest = hashlib.sha256(raw).hexdigest()
    if raw != expected.data or actual_digest != expected.digest:
        raise VerificationError(
            f"{expected.label}: staged file drift at {path.name} "
            f"(expected={expected.digest} actual={actual_digest})"
        )
    return verify_archive_bytes(expected, expected_name=expected.name)


def verify_representative_staging(
    repo: Path = pub.REPO_ROOT,
    targets: tuple[str, ...] = REPRESENTATIVE_PACKAGES,
    files: dict[str, bytes] | None = None,
) -> dict[str, str]:
    """Stage targets twice into disposable temp dirs and verify determinism and rules."""
    if not targets:
        raise VerificationError("representative package list is empty")
    if files is None:
        files = workspace_package_files(repo)
    discovered = pub.discover(files)
    missing = [name for name in targets if name not in discovered]
    if missing:
        raise VerificationError(f"missing representative packages in workspace: {missing}")

    reversed_files = dict(reversed(list(files.items())))
    digests: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="agni-catalog-stage-a-") as dir_a, \
            tempfile.TemporaryDirectory(prefix="agni-catalog-stage-b-") as dir_b:
        root_a = Path(dir_a)
        root_b = Path(dir_b)
        for target in targets:
            run_a = stage_target(files, target, root_a / target)
            run_b = stage_target(reversed_files, target, root_b / target)
            if [(a.name, a.version) for a in run_a] != [(b.name, b.version) for b in run_b]:
                raise VerificationError(f"{target}: non-deterministic staging plan order")
            for arch_a, arch_b in zip(run_a, run_b):
                if arch_a.digest != arch_b.digest or arch_a.data != arch_b.data:
                    raise VerificationError(
                        f"{arch_a.label}: non-deterministic archive hash "
                        f"run1={arch_a.digest} run2={arch_b.digest}"
                    )
                verify_staged_file(root_a / target / f"{arch_a.name}-{arch_a.version}.tar.gz", arch_a)
                verify_staged_file(root_b / target / f"{arch_b.name}-{arch_b.version}.tar.gz", arch_b)
                if arch_a.name == target:
                    digests[target] = arch_a.digest
    return digests


def verify_catalog_metadata(
    repo: Path = pub.REPO_ROOT,
    packages: dict[str, pub.Package] | None = None,
) -> int:
    """Validate catalog/metadata.json coverage and A2 schema rules for all official packages."""
    if packages is None:
        packages = pub.discover(workspace_package_files(repo))
    for name, pkg in sorted(packages.items()):
        check_package_manifest_keys(name, pub.table(pkg.doc, "package"), "source manifest")

    meta_path = repo / "catalog" / "metadata.json"
    if not meta_path.is_file():
        raise VerificationError(f"missing catalog metadata file: {meta_path}")
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerificationError(f"invalid catalog/metadata.json: {exc}") from exc
    if not isinstance(data, dict):
        raise VerificationError("catalog/metadata.json: expected top-level JSON object")
    if set(data) != {"schema_version", "packages"}:
        raise VerificationError(
            f"catalog/metadata.json: unexpected top-level keys {sorted(data)}"
        )
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise VerificationError(
            f"catalog/metadata.json: expected schema_version 1, got {data['schema_version']!r}"
        )
    entries = data["packages"]
    if not isinstance(entries, dict):
        raise VerificationError("catalog/metadata.json: 'packages' must be a JSON object")

    expected_names = set(packages)
    actual_names = set(entries)
    missing = sorted(expected_names - actual_names)
    extra = sorted(actual_names - expected_names)
    if missing or extra:
        raise VerificationError(
            f"catalog/metadata.json coverage mismatch: missing={missing} extra={extra}"
        )

    for name, meta in sorted(entries.items()):
        if not isinstance(meta, dict):
            raise VerificationError(f"catalog/metadata.json[{name}]: expected object")
        if set(meta) != {"keywords", "categories", "official"}:
            raise VerificationError(
                f"catalog/metadata.json[{name}]: expected keys ['categories', 'keywords', 'official'], "
                f"got {sorted(meta)}"
            )
        if meta["official"] is not True:
            raise VerificationError(
                f"catalog/metadata.json[{name}]: official must be boolean true"
            )
        keywords = meta["keywords"]
        if not isinstance(keywords, list) or not (1 <= len(keywords) <= 12):
            raise VerificationError(
                f"catalog/metadata.json[{name}]: keywords must be a list of 1..12 items"
            )
        if len(keywords) != len(set(keywords)):
            raise VerificationError(f"catalog/metadata.json[{name}]: duplicate keywords")
        for kw in keywords:
            if (
                not isinstance(kw, str)
                or not kw
                or kw != kw.strip()
                or kw != kw.lower()
                or len(kw.encode("utf-8")) > 32
                or CONTROL_RE.search(kw)
            ):
                raise VerificationError(
                    f"catalog/metadata.json[{name}]: invalid keyword {kw!r}"
                )
        categories = meta["categories"]
        if not isinstance(categories, list) or not (1 <= len(categories) <= 3):
            raise VerificationError(
                f"catalog/metadata.json[{name}]: categories must be a list of 1..3 items"
            )
        if len(categories) != len(set(categories)):
            raise VerificationError(f"catalog/metadata.json[{name}]: duplicate categories")
        for cat in categories:
            if not isinstance(cat, str) or cat not in ALLOWED_CATEGORIES:
                raise VerificationError(
                    f"catalog/metadata.json[{name}]: invalid category {cat!r}"
                )
    return len(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        type=Path,
        default=pub.REPO_ROOT,
        help="repository root containing packages/ and catalog/metadata.json",
    )
    parser.add_argument(
        "--package",
        dest="packages",
        action="append",
        help="representative package to stage (repeatable; defaults to canonical A1/A2 set)",
    )
    args = parser.parse_args(argv)
    targets = tuple(args.packages) if args.packages else REPRESENTATIVE_PACKAGES
    try:
        repo = args.repo.resolve(strict=True)
        files = workspace_package_files(repo)
        discovered = pub.discover(files)
        catalog_count = verify_catalog_metadata(repo, discovered)
        digests = verify_representative_staging(repo, targets, files)
    except (
        VerificationError,
        pub.Invalid,
        OSError,
        subprocess.CalledProcessError,
        tarfile.TarError,
        json.JSONDecodeError,
        tomllib.TOMLDecodeError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    for name in targets:
        print(f"STAGED {name} sha256={digests[name]} deterministic=true")
    print(f"OK catalog={catalog_count} staged={len(digests)} deterministic=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
