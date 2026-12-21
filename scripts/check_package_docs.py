#!/usr/bin/env python3
"""Render every public package and verify each local HTML link and fragment."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_package import public_roots


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = set()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if not value:
                continue
            if name == "id":
                if value in self.ids:
                    raise ValueError(f"duplicate anchor {value!r}")
                self.ids.add(value)
            elif name == "href":
                self.links.add(value)


def check_site(root: Path) -> int:
    paths = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    missing = {"index.html", "all.html", "search-index.js"} - paths
    if missing:
        raise ValueError(f"missing documentation files {sorted(missing)}")
    pages = {}
    for path in sorted(paths):
        if path.endswith(".html"):
            page = Page()
            try:
                page.feed((root / path).read_text(encoding="utf8"))
                page.close()
            except ValueError as exc:
                raise ValueError(f"{path}: {exc}") from exc
            pages[path] = page
    for path, page in pages.items():
        for href in sorted(page.links):
            link = urlsplit(href)
            if link.scheme or link.netloc:
                continue
            target = path
            if link.path:
                target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(link.path)))
            if target not in paths or (link.fragment and target in pages and
                                       unquote(link.fragment) not in pages[target].ids):
                raise ValueError(f"{path}: unresolved link {href!r}")
    return len(pages)


def doc_warnings(output: bytes, root: Path) -> set[str]:
    # Dependencies can appear in multiple renders. Keep a single, relocatable
    # entry for each package diagnostic and leave stdlib coverage to Agni CI.
    warnings = set()
    for line in output.decode("utf8", errors="replace").splitlines():
        match = re.fullmatch(r"(.+?\.agni)(:\d+:\d+: warning W07\d\d: .*)", line)
        if not match:
            continue
        path = Path(match[1])
        if path.is_absolute() and path.is_relative_to(root):
            warnings.add(path.relative_to(root).as_posix() + match[2])
    return warnings


def check_warnings(warnings: set[str], destination: Path | None):
    if destination:
        destination.write_text("".join(w + "\n" for w in sorted(warnings)), encoding="utf8")
    counts = Counter(w.split(": warning ", 1)[1].split(":", 1)[0] for w in warnings)
    print(f"Documentation warnings in packages: {dict(sorted(counts.items()))}")
    if warnings:
        raise ValueError("Resolve package documentation warnings before publication\n" +
                         "\n".join(sorted(warnings)))


def default_jobs() -> int:
    return min(4, os.cpu_count() or 1)


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return parsed


def check_project_docs(tool: Path, project: Path, packages_root: Path) -> tuple[int, set[str]]:
    with tempfile.TemporaryDirectory(prefix="agni-docs-") as work:
        site = Path(work) / "site"
        result = subprocess.run(
            [tool, "doc", "--offline", "--locked", "--no-daemon", "-j", "1", "--out", site],
            cwd=project, capture_output=True, timeout=420)
        if result.returncode:
            output = result.stdout + result.stderr
            errors = [row for row in output.splitlines() if b"error " in row]
            sys.stderr.buffer.write(b"\n".join(errors) + b"\n" if errors else output[-8192:])
            raise RuntimeError(f"documentation failed for {project.name}")
        warnings = doc_warnings(result.stderr, packages_root)
        try:
            count = check_site(site)
        except ValueError as exc:
            raise ValueError(f"{project.name}: {exc}") from exc
        return count, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agni", required=True, type=Path)
    parser.add_argument("--warnings", type=Path, help="save distinct package documentation warnings")
    parser.add_argument("--jobs", type=positive_int, default=default_jobs(),
                        help="parallel package documentation workers (default: %(default)s)")
    args = parser.parse_args(argv)
    tool = args.agni.resolve(strict=True)
    projects = public_roots()
    if not projects:
        raise ValueError("empty public package inventory")
    total = 0
    root = Path(__file__).resolve().parents[1] / "packages"
    warnings = set()
    with ThreadPoolExecutor(max_workers=min(args.jobs, len(projects))) as pool:
        futures = [(project, pool.submit(check_project_docs, tool, project, root))
                   for project in projects]
        try:
            for project, future in futures:
                count, project_warnings = future.result()
                warnings.update(project_warnings)
                total += count
                print(f"{project.name}: {count} HTML pages", flush=True)
        except BaseException:
            for _, future in futures:
                future.cancel()
            raise
    check_warnings(warnings, args.warnings)
    print(f"Checked {total} HTML pages across {len(projects)} packages")


if __name__ == "__main__":
    main()
