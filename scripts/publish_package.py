#!/usr/bin/env python3
"""Publish immutable first-party Agni packages from Git HEAD.

python -IB scripts/publish_package.py all --dry-run [--out DIR]   # offline
python -IB scripts/publish_package.py all --check-registry         # GET only
python -IB scripts/publish_package.py all --tag packages-v0.3.0    # CI
python -IB scripts/publish_package.py weft --tag weft-v0.3.0

Live publication uses AGNI_REGISTRY_TOKEN. A named target never publishes
other packages. All of its dependencies must already match the registry.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import tarfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request


REPO_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/willramanand/agni-packages"
DEFAULT_REGISTRY = "https://pkg.agnilang.org"
# Public libraries only. Examples, tools and unregistered projects stay inside
# their parent archive. These two generated libraries are also dependencies.
NESTED = ("packages/rhift/bindings/d3d12", "packages/rhift/bindings/vulkan")
MAX_FILES = 4096
MAX_FILE = 16 << 20
MAX_TAR = 64 << 20
MAX_GZIP = 10 << 20
MAX_MANIFEST = 256 << 10
MAX_DESCRIPTION = 1024
# Neither the workspace's resolution nor its engineering policy travels with
# a dependency. This applies to nested examples and bindings in the tar too.
LOCAL_FILES = ("/agni.lock", "/agni-lint.toml")


def _roots(files) -> list[str]:
    roots = {posixpath.dirname(f) for f in files if re.fullmatch(r"packages/[^/]+/agni\.toml", f)}
    return sorted(roots.union(NESTED))


def public_roots(repo: Path = REPO_ROOT) -> list[Path]:
    """Working-tree paths for release tooling. Publishing instead uses Git bytes."""
    repo = repo.resolve()
    manifests = (f.relative_to(repo).as_posix() for f in (repo / "packages").glob("*/agni.toml"))
    return [repo / directory for directory in _roots(manifests)]


class Invalid(ValueError):
    pass


def checked_name(name: str) -> str:
    if (not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name)
            or name.endswith(("-", "_")) or "--" in name or "__" in name
            or name in {"std", "core", "c", "main", "test", "agni", "crux"}):
        raise Invalid(f"invalid package name {name!r}")
    return name


def checked_version(version: str) -> str:
    if isinstance(version, str) and len(version) <= 128:
        core, sep, pre = version.partition("-")
        fields = core.split(".")
        if (len(fields) == 3 and all(re.fullmatch(r"0|[1-9][0-9]*", n) and int(n) < 2**53
                                     for n in fields)
                and (not sep or all(re.fullmatch(r"[0-9A-Za-z-]+", n) and
                                    not (n.isdigit() and len(n) > 1 and n.startswith("0"))
                                    for n in pre.split(".")))):
            return version
    raise Invalid(f"invalid release version {version!r}")


def check_path(path: str) -> None:
    if len(path.encode()) > 512 or re.search(r'[\x00-\x1f\x7f\\:<>"|?*]', path):
        raise Invalid(f"invalid archive path {path!r}")
    for part in path.lower().split("/"):
        if (not part or part in {".agni", ".git", ".crux"} or part.startswith(".env")
                or part.endswith((".", " "))
                or re.fullmatch(r"con|aux|nul|prn|com[1-9]|lpt[1-9]", part.partition(".")[0])):
            raise Invalid(f"invalid archive path {path!r}")


def tracked_files(root: Path) -> dict[str, bytes]:
    # Read Git objects from a single revision, independent of checkout EOLs,
    # local builds and untracked files. Refuse to silently ignore tracked edits.
    def git(*args):
        return subprocess.check_output(["git", "-c", "core.autocrlf=false", *args], cwd=root)

    revision = git("rev-parse", "HEAD").decode().strip()
    if subprocess.call(["git", "--no-optional-locks", "diff", "--quiet", revision, "--", "packages"],
                       cwd=root):
        raise Invalid("tracked package changes differ from HEAD")
    data = git("archive", "--format=tar", revision, "--", "packages")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tree:
        for item in tree:
            if item.isdir():
                continue
            if not item.isfile() or item.name in files:
                raise Invalid(f"expected distinct regular files at {item.name}")
            if item.name.endswith(LOCAL_FILES):
                continue
            check_path(item.name)
            if item.size > MAX_FILE:
                raise Invalid(f"file exceeds 16 MiB: {item.name}")
            files[item.name] = tree.extractfile(item).read()
    return files


@dataclass
class Package:
    root: str
    name: str
    version: str
    doc: dict


def table(doc, key):
    value = doc.get(key, {})
    if not isinstance(value, dict):
        raise Invalid(f"expected [{key}] table")
    return value


def strings(value):
    return isinstance(value, list) and all(isinstance(s, str) for s in value)


def validate_description(name: str, value: object, source: str = "manifest") -> str:
    hint = f"set a non-empty [package].description (<= {MAX_DESCRIPTION} UTF-8 bytes) in agni.toml"
    if not isinstance(value, str):
        raise Invalid(f"{name}: missing or non-string description in {source}; {hint}")
    if not value.strip():
        raise Invalid(f"{name}: empty or whitespace-only description in {source}; {hint}")
    if len(value.encode("utf-8")) > MAX_DESCRIPTION:
        raise Invalid(f"{name}: description exceeds {MAX_DESCRIPTION} UTF-8 bytes in {source}; {hint}")
    return value


def discover(files: dict[str, bytes]) -> dict[str, Package]:
    found = {}
    canonical = set()
    for root in _roots(files):
        path = root + "/agni.toml"
        if path not in files or len(files[path]) > MAX_MANIFEST:
            raise Invalid(f"missing or oversized manifest {path}")
        doc = tomllib.loads(files[path].decode())
        pkg = table(doc, "package")
        name = checked_name(pkg.get("name"))
        version = checked_version(pkg.get("version"))
        key = name.replace("-", "_")
        if key in canonical:
            raise Invalid(f"duplicate or conflicting package name {name}")
        canonical.add(key)
        entry = pkg.get("entry")
        if not isinstance(entry, str) or not entry or f"{root}/{entry}" not in files:
            raise Invalid(f"{name}: missing tracked package entry {entry!r}")
        check_path(entry)
        validate_description(name, pkg.get("description"), "source manifest")
        if {"dev-dependencies", "build-dependencies", "workspace"} & doc.keys():
            raise Invalid(f"{name}: unsupported first-party manifest sections")
        for feature, members in table(doc, "features").items():
            if not strings(members):
                raise Invalid(f"{name}: expected string list for feature {feature}")
        found[name] = Package(root, name, version, doc)
    return found


def rewrite_dependencies(packages: dict[str, Package]) -> dict[str, list[str]]:
    by_path = {p.root: p for p in packages.values()}
    graph = {}
    for pkg in packages.values():
        edges = set()
        deps = table(pkg.doc, "dependencies")
        for alias, dep in deps.items():
            checked_name(alias)
            if not isinstance(dep, dict) or set(dep) - {
                    "path", "package", "features", "default_features", "version"}:
                raise Invalid(f"{pkg.name}: expected a first-party path for {alias}")
            path = dep.get("path")
            if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
                raise Invalid(f"{pkg.name}: unresolved path for {alias}")
            target = by_path.get(posixpath.normpath(posixpath.join(pkg.root, path)))
            if not target or dep.get("package", target.name) != target.name:
                raise Invalid(f"{pkg.name}: unresolved dependency {alias} at {path}")
            if "version" in dep and dep["version"] != target.version:
                raise Invalid(f"{pkg.name}: {alias} does not require local version {target.version}")
            if not strings(dep.get("features", [])) or type(dep.get("default_features", True)) is not bool:
                raise Invalid(f"{pkg.name}: invalid feature requirement for {alias}")
            for feature in dep.get("features", []):
                if feature not in table(target.doc, "features"):
                    raise Invalid(f"{pkg.name}: missing {target.name} feature {feature}")
            edges.add(target.name)
            spec = {"version": "^" + target.version}
            if target.name != alias:
                spec["package"] = target.name
            for option in ("features", "default_features"):
                if option in dep:
                    spec[option] = dep[option]
            deps[alias] = spec
        graph[pkg.name] = sorted(edges)
    return graph


def order(graph: dict[str, list[str]], target: str) -> list[str]:
    result = []
    visiting = set()

    def visit(name):
        if name not in graph:
            raise Invalid(f"unknown package {name}")
        if name in visiting:
            raise Invalid(f"dependency cycle through {name}")
        if name in result:
            return
        visiting.add(name)
        for dependency in graph[name]:
            visit(dependency)
        visiting.remove(name)
        result.append(name)

    for name in sorted(graph) if target == "all" else [target]:
        visit(name)
    return result


def toml_value(value) -> str:
    if isinstance(value, dict):
        items = ", ".join(f"{toml_key(k)} = {toml_value(v)}" for k, v in value.items())
        return "{ " + items + " }"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    if isinstance(value, (str, int)):
        return json.dumps(value, ensure_ascii=False)
    raise Invalid(f"unsupported manifest value {type(value).__name__}")


def toml_key(s):
    return s if re.fullmatch(r"[a-zA-Z0-9_-]+", s) else toml_value(s)


def manifest(pkg: Package) -> bytes:
    # Emit from the parsed tables, preserving non-dependency options and checking
    # the actual serialized representation instead of matching individual lines.
    meta = pkg.doc["package"]
    meta.setdefault("repository", REPOSITORY)
    meta.setdefault("license", "MIT")
    validate_description(pkg.name, meta.get("description"), "staged manifest")
    for key, cap in (("license", 128), ("description", MAX_DESCRIPTION), ("repository", 512), ("homepage", 512)):
        value = meta.get(key, "")
        if not isinstance(value, str) or len(value.encode()) > cap:
            raise Invalid(f"{pkg.name}: invalid {key}")
    lines = []
    for key in pkg.doc:
        lines.append(f"[{toml_key(key)}]")
        for name, value in table(pkg.doc, key).items():
            lines.append(f"{toml_key(name)} = {toml_value(value)}")
        lines.append("")
    raw = "\n".join(lines)
    if len(raw.encode()) > MAX_MANIFEST:
        raise Invalid(f"{pkg.name}: manifest too large or failed round trip")
    parsed = tomllib.loads(raw)
    if parsed != pkg.doc:
        raise Invalid(f"{pkg.name}: manifest too large or failed round trip")
    validate_description(pkg.name, table(parsed, "package").get("description"), "staged manifest")
    return raw.encode()

def readme(pkg: Package, files: dict[str, bytes]) -> bytes:
    raw = files.get(pkg.root + "/README.md")
    if raw is None:
        api = {"rhift_d3d12": "Direct3D 12", "rhift_vulkan": "Vulkan"}.get(pkg.name)
        if pkg.root not in NESTED or not api:
            raise Invalid(f"{pkg.name}: missing README.md")
        body = (f"# {pkg.name}\n\nGenerated {api} bindings for [Rhift](../../README.md).\n\n"
                f"[Reproduce the bindings](../README.md) or [browse the source](src/).\n")
    else:
        body = raw.decode()
    tag = f"packages-v{pkg.version}"

    def link(match):
        mark, label, url = match.groups()
        parts = urllib.parse.urlsplit(url)
        if parts.scheme or parts.netloc or not parts.path:
            return match.group()
        path = posixpath.normpath(posixpath.join(pkg.root, urllib.parse.unquote(parts.path)))
        directory = any(f.startswith(path + "/") for f in files)
        if path not in files and not directory:
            raise Invalid(f"{pkg.name}: missing README target {url}")
        if mark:
            prefix = "https://raw.githubusercontent.com/willramanand/agni-packages"
        else:
            prefix = REPOSITORY + ("/tree" if directory else "/blob")
        addr = prefix + "/" + tag + "/" + urllib.parse.quote(path)
        if parts.query:
            addr += "?" + parts.query
        if parts.fragment:
            addr += "#" + parts.fragment
        return f"{mark}[{label}]({addr})"

    lines = []
    fence = None
    for line in body.splitlines(keepends=True):
        if line.lstrip().startswith(("~~~", "```")):
            marker = line.lstrip()[:3]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
        elif not fence:
            line = re.sub(r"(!?)\[([^\]\n]*)\]\(([^)\s]+)\)", link, line)
        lines.append(line)
    data = "".join(lines).encode()
    if len(data) > MAX_MANIFEST:
        raise Invalid(f"{pkg.name}: README exceeds registry limit")
    return data


@dataclass
class Archive:
    name: str
    version: str
    data: bytes
    digest: str

    @property
    def label(self):
        return f"{self.name}@{self.version}"


def pack(pkg: Package, files: dict[str, bytes]) -> Archive:
    prefix = pkg.root + "/"
    contents = {key[len(prefix):]: value for key, value in files.items()
                if key.startswith(prefix) and not key.endswith(LOCAL_FILES)}
    contents["agni.toml"] = manifest(pkg)
    contents["README.md"] = readme(pkg, files)
    if len(contents) > MAX_FILES:
        raise Invalid(f"{pkg.name}: too many files")
    seen = set()
    directories = {}
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path, data in sorted(contents.items()):
            check_path(path)
            # Agni also checks the spelling of implicit directory prefixes.
            parent = posixpath.dirname(path)
            while parent:
                key = parent.lower()
                if key in seen or directories.setdefault(key, parent) != parent:
                    raise Invalid(f"{pkg.name}: directory collision at {path}")
                parent = posixpath.dirname(parent)
            if path.lower() in seen or path.lower() in directories or len(data) > MAX_FILE:
                raise Invalid(f"{pkg.name}: case collision or oversized file {path}")
            seen.add(path.lower())
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o644
            info.mtime = 0
            if tar.offset + len(data) > MAX_TAR:
                raise Invalid(f"{pkg.name}: oversized tar")
            tar.addfile(info, io.BytesIO(data))
    if stream.tell() > MAX_TAR:
        raise Invalid(f"{pkg.name}: oversized tar")
    output = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=output, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(stream.getbuffer())
    data = output.getvalue()
    if len(data) > MAX_GZIP:
        raise Invalid(f"{pkg.name}: oversized compressed archive")
    return Archive(pkg.name, pkg.version, data, hashlib.sha256(data).hexdigest())


def plan(files: dict[str, bytes], target: str, tag: str | None = None) -> list[Archive]:
    packages = discover(files)
    graph = rewrite_dependencies(packages)
    names = order(graph, target)
    if not names:
        raise Invalid("empty release")
    prefix = "packages" if target == "all" else target
    for name in names:
        if tag is not None and target in ("all", name) and tag != f"{prefix}-v{packages[name].version}":
            raise Invalid(f"tag {tag!r} does not match {name}@{packages[name].version}")
    return [pack(packages[name], files) for name in names]


def response_json(response):
    raw = response.read((2 << 20) + 1)
    if len(raw) > 2 << 20:
        raise Invalid("oversized registry response")
    body = json.loads(raw)
    if not isinstance(body, dict):
        raise Invalid("invalid registry response")
    return body


def published(base: str, archive: Archive) -> bool:
    """Immutable versions may only be reused when the exact archive was accepted."""
    url = f"{base}/api/v1/packages/{archive.name}"
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "agni-packages-ci/0.3"})
        with urllib.request.urlopen(request, timeout=30) as response:
            doc = response_json(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and response_json(exc).get("error") == "not_found":
            return False
        raise
    package = table(doc, "package")
    versions = doc.get("versions")
    if package.get("name") != archive.name or not isinstance(versions, list):
        raise Invalid(f"{archive.label}: unexpected registry metadata")
    matches = []
    for v in versions:
        if not isinstance(v, dict) or not isinstance(v.get("version"), str):
            raise Invalid(f"{archive.label}: malformed registry version")
        if v["version"] == archive.version:
            matches.append(v)
    if not matches:
        return False
    if (len(matches) != 1 or matches[0].get("yanked") is not False
            or matches[0].get("archive_sha256") != archive.digest
            or matches[0].get("size_bytes") != len(archive.data)):
        raise Invalid(f"{archive.label}: immutable version differs or is yanked, bump the version")
    return True


def publish_request(base: str, archive: Archive):
    token = os.environ.get("AGNI_REGISTRY_TOKEN", "").strip()
    if not token:
        raise Invalid("AGNI_REGISTRY_TOKEN is required for publication")
    return urllib.request.Request(
        f"{base}/api/v1/packages/{archive.name}/{archive.version}",
        data=archive.data, method="PUT", headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/gzip",
            "X-Archive-Sha256": archive.digest,
            "User-Agent": "agni-packages-ci/0.3",
        })


def upload(base: str, archive: Archive):
    request = publish_request(base, archive)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            receipt = response_json(response)
            if (response.status != 201 or receipt.get("name") != archive.name
                    or receipt.get("version") != archive.version
                    or receipt.get("archive_sha256") != archive.digest
                    or receipt.get("size_bytes") != len(archive.data)):
                raise Invalid(f"{archive.label}: registry receipt did not confirm the uploaded archive")
    except urllib.error.HTTPError as exc:
        if (exc.code == 409 and response_json(exc).get("error") in {"version_exists", "conflict"}
                and published(base, archive)):
            print("MATCH", archive.label)
            return
        raise
    print("PUBLISHED", archive.label)


def run(args):
    artifacts = plan(tracked_files(REPO_ROOT), args.target, args.tag)
    for a in artifacts:
        print(f"READY {a.label} bytes={len(a.data)} sha256={a.digest}")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for a in artifacts:
            (args.out / f"{a.name}-{a.version}.tar.gz").write_bytes(a.data)
    if args.dry_run:
        return
    base = os.environ.get("AGNI_REGISTRY_URL", DEFAULT_REGISTRY).rstrip("/")
    if not base.startswith("https://"):
        raise Invalid("expected an HTTPS registry URL")
    pending = []
    for a in artifacts:
        if published(base, a):
            print("MATCH", a.label)
        elif args.target not in ("all", a.name):
            raise Invalid(f"{a.label}: required dependency has not been published")
        else:
            pending.append(a)
            print("NEW", a.label)
    if not args.check_registry:
        for a in pending:
            upload(base, a)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("target", help="public package name or all")
    parser.add_argument("--tag", help="require packages-vVERSION or NAME-vVERSION")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="validate and pack offline")
    modes.add_argument("--check-registry", action="store_true", help="compare via public GETs only")
    parser.add_argument("--out", type=Path, help="save dry-run archives in a new directory")
    args = parser.parse_args(argv)
    if args.out and not args.dry_run:
        parser.error("--out requires --dry-run")
    try:
        run(args)
    except (ValueError, OSError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
