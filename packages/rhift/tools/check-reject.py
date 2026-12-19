#!/usr/bin/env python3
"""Automated compile-fail rejection test runner for `tests/reject/*.agni`.

Verifies that every safety invariant enforced by Agni's type/linearity/borrow checker
(E0201 move after submit, E0208 unconsumed linear resources/command lists/frame images, E0202 aliased `&mut`
borrows for nested render passes and resize-during-acquire) fails compilation with
the exact expected diagnostic code.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

EXPECT_RE = re.compile(r"^//\s*expect-error:\s*(E\d{4})\s*$")
DIAG_ERR_RE = re.compile(r":\s*error(?:\s+|\[)(E\d{4})(?:\]|:)")


def toml_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def version(root: Path) -> str:
    return tomllib.loads((root / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]


def build_plan(repo_root: Path, fixture_dir: Path, entry_rel: str) -> str:
    rhift_root = repo_root.resolve()
    jobs_root = (repo_root.parent / "jobs").resolve()
    vk_root = (repo_root / "bindings" / "vulkan").resolve()
    d3d_root = (repo_root / "bindings" / "d3d12").resolve()
    return "\n".join([
        "schema_version = 2",
        'entry_package = "reject_fixture"',
        'profiles = ["dev"]',
        "",
        "[[packages]]",
        'id = "reject_fixture"',
        'name = "reject_fixture"',
        'version = "0.1.0"',
        f'root = "{toml_escape(str(fixture_dir.resolve()))}"',
        'source_root = "."',
        f'entry = "{toml_escape(entry_rel)}"',
        'dependencies = { rhift = "rhift" }',
        "",
        "[[packages]]",
        'id = "rhift"',
        'name = "rhift"',
        f'version = "{version(rhift_root)}"',
        f'root = "{toml_escape(str(rhift_root))}"',
        'source_root = "src"',
        'entry = "src/lib.agni"',
        'dependencies = { jobs = "jobs", rhift_d3d12 = "rhift_d3d12", rhift_vulkan = "rhift_vulkan" }',
        "",
        "[[packages]]",
        'id = "jobs"',
        'name = "jobs"',
        f'version = "{version(jobs_root)}"',
        f'root = "{toml_escape(str(jobs_root))}"',
        'source_root = "src"',
        'entry = "src/lib.agni"',
        "",
        "[[packages]]",
        'id = "rhift_vulkan"',
        'name = "rhift_vulkan"',
        f'version = "{version(vk_root)}"',
        f'root = "{toml_escape(str(vk_root))}"',
        'source_root = "src"',
        'entry = "src/lib.agni"',
        "",
        "[[packages]]",
        'id = "rhift_d3d12"',
        'name = "rhift_d3d12"',
        f'version = "{version(d3d_root)}"',
        f'root = "{toml_escape(str(d3d_root))}"',
        'source_root = "src"',
        'entry = "src/lib.agni"',
        "",
    ])


def _run_fixture(repo_root: Path, agni: str, fx: Path) -> tuple[str, str, bool, str]:
    lines = fx.read_text(encoding="utf-8").splitlines()
    if not lines:
        return fx.name, "", False, f"[reject] {fx.name}: empty fixture file"
    m = EXPECT_RE.match(lines[0].strip())
    if not m:
        return fx.name, "", False, f"[reject] {fx.name}: missing '// expect-error: E####' on line 1"
    expected = m.group(1)

    with tempfile.TemporaryDirectory(prefix="rhift-reject-") as td:
        td_path = Path(td)
        src_copy = td_path / "main.agni"
        src_copy.write_bytes(fx.read_bytes())
        plan_path = td_path / "source-plan.toml"
        plan_path.write_text(build_plan(repo_root, td_path, "main.agni"), encoding="utf-8")

        proc = subprocess.run(
            [agni, "check", "--source-plan", str(plan_path), str(src_copy)],
            capture_output=True,
            text=True,
        )
        combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode == 0:
            return fx.name, expected, False, f"[reject] FAIL {fx.name}: unexpectedly compiled (expected {expected})"
        emitted = set(DIAG_ERR_RE.findall(combined))
        unexpected = emitted - {expected}
        if expected not in emitted or unexpected:
            return (
                fx.name,
                expected,
                False,
                f"[reject] FAIL {fx.name}: expected only {{{expected}}}, got {sorted(emitted)}:\n{combined}",
            )
        return fx.name, expected, True, ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Run Rhift compile-fail reject tests")
    ap.add_argument("--agni", help="Path or command name for the Agni executable")
    args = ap.parse_args()
    requested = args.agni if args.agni is not None else (
        os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
    )
    selected = shutil.which(requested)
    if not selected:
        ap.error(f"Agni executable not found: {requested!r}")
    agni = str(Path(selected).absolute())

    repo_root = Path(__file__).resolve().parent.parent
    reject_dir = repo_root / "tests" / "reject"
    fixtures = sorted(reject_dir.glob("*.agni"))
    if not fixtures:
        print(f"[reject] no fixtures found in {reject_dir}", file=sys.stderr)
        return 2

    workers = max(1, min(len(fixtures), os.cpu_count() or 4))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda fx: _run_fixture(repo_root, agni, fx), fixtures))

    passed = 0
    for name, expected, ok, err in results:
        if not ok:
            print(err, file=sys.stderr)
            return 2 if not expected else 1
        print(f"[reject] PASS {name} -> {expected}")
        passed += 1

    print(f"[reject] ALL PASS ({passed}/{len(fixtures)} compile-fail fixtures verified)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
