#!/usr/bin/env python3
"""Weft CI gate.

1. `agni check --target T` (with and without `--test`) for all six target profiles.
2. Compile-fail fixtures `tests/reject/*.agni`: each must fail with the code named on line 1
   (`// expect-error: E####`), paired with a compiling control program.
3. `@build::embed_dir` + `StaticAssets.from_embedded` fixture in `tests/fixtures/embed_dir/`.
4. `agni test` (host target) with optional symlink probe dir, unless `--no-test`.

Usage: python tools/check.py [--agni PATH] [--no-test]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TARGETS = ["windows-x64", "windows-arm64", "linux-x64", "linux-arm64", "macos-x64", "macos-arm64"]
EXPECT_RE = re.compile(r"^//\s*expect-error:\s*(E\d{4})\s*$")
EXPECT_TEXT_RE = re.compile(r"^//\s*expect-text:\s*(.+?)\s*$")
DIAG_ERR_RE = re.compile(r":\s*error(?:\s+|\[)(E\d{4})(?:\]|:)")
CONTROL = """module reject_fixture;

import std::http;
import weft;
import weft::controller as ctrl;

fn main(): i32 {
    var app = weft::App::new();
    discard &app;
    let ce = weft::ConfigError::of(.invalid_route, "/", "ok");
    discard move ce;
    return 0;
}
"""


def plan(weft_root: Path, fixture_dir: Path) -> str:
    """Compile the standalone fixture against exactly Weft's locked package graph."""
    lock = tomllib.loads((weft_root / "agni.lock").read_text(encoding="utf-8"))
    lines = [
        "schema_version = 2",
        'entry_package = "weft_fixture"',
        'profiles = ["dev"]',
        "",
        "[[packages]]",
        'id = "weft_fixture"',
        'name = "weft_fixture"',
        'version = "0.1.0"',
        f'root = {json.dumps(fixture_dir.resolve().as_posix(), ensure_ascii=False)}',
        'source_root = "."',
        'entry = "main.agni"',
        "[packages.dependencies]",
        f'weft = {json.dumps(lock["root"])}',
    ]
    for package in lock["packages"]:
        if package["source"] != "path":
            raise ValueError(f"Expected a local Weft dependency, got {package['name']}")
        root = (weft_root / package["path"]).resolve()
        manifest = tomllib.loads((root / "agni.toml").read_text(encoding="utf-8"))
        entry = Path(manifest["package"]["entry"])
        lines.extend(["", "[[packages]]"])
        for key in ("id", "name", "version"):
            lines.append(f"{key} = {json.dumps(package[key])}")
        lines.extend([
            f"root = {json.dumps(root.as_posix(), ensure_ascii=False)}",
            f"source_root = {json.dumps(entry.parent.as_posix())}",
            f"entry = {json.dumps(entry.as_posix())}",
            "[packages.dependencies]",
        ])
        for alias, target in package["dependencies"].items():
            lines.append(f"{json.dumps(alias)} = {json.dumps(target)}")
    return "\n".join(lines) + "\n"


def check_source(agni: str, weft_root: Path, text: str) -> tuple[int, str]:
    exe_ext = ".exe" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(prefix="weft-reject-") as td:
        tdp = Path(td)
        (tdp / "main.agni").write_text(text, encoding="utf-8")
        (tdp / "plan.toml").write_text(plan(weft_root, tdp), encoding="utf-8")
        proc = subprocess.run(
            [agni, "build", "--color=never", "--source-plan", str(tdp / "plan.toml"),
             str(tdp / "main.agni"), "-o", str(tdp / f"out{exe_ext}")],
            capture_output=True, text=True,
        )
        return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def run_reject(agni: str, weft_root: Path, fx: Path) -> tuple[bool, str]:
    text = fx.read_text(encoding="utf-8")
    lines = text.splitlines()
    first = lines[0].strip() if lines else ""
    m = EXPECT_RE.match(first)
    if not m:
        return False, f"{fx.name}: missing '// expect-error: E####' on line 1"
    want = m.group(1)
    want_texts: list[str] = []
    for ln in lines[1:]:
        tm = EXPECT_TEXT_RE.match(ln.strip())
        if tm:
            want_texts.append(tm.group(1))
        elif ln.strip() and not ln.strip().startswith("//"):
            break
    code, out = check_source(agni, weft_root, text)
    got = set(DIAG_ERR_RE.findall(out))
    if code == 0:
        return False, f"{fx.name}: compiled, expected {want}"
    if want not in got:
        return False, f"{fx.name}: expected {want}, got {sorted(got)}\n{out}"
    missing = [t for t in want_texts if t not in out]
    if missing:
        return False, f"{fx.name}: matched {want} but missing expect-text {missing}\n{out}"
    suffix = f" (text ok: {len(want_texts)})" if want_texts else ""
    return True, f"{fx.name} -> {want}{suffix}"


def run_twin(agni: str, weft_root: Path, fx: Path) -> tuple[bool, str]:
    text = fx.read_text(encoding="utf-8")
    code, out = check_source(agni, weft_root, text)
    if code != 0:
        return False, f"twin/{fx.name}: failed to compile\n{out}"
    return True, f"twin/{fx.name} -> compiles"


def run_embed_fixture(agni: str, weft_root: Path) -> tuple[bool, str]:
    fx_src = weft_root / "tests" / "fixtures" / "embed_dir"
    exe_ext = ".exe" if os.name == "nt" else ""
    with tempfile.TemporaryDirectory(prefix="weft-embed-") as td:
        tdp = Path(td)
        pkg = tdp / "pkg"
        pkg.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fx_src / "embed_dir_static_assets.agni", pkg / "main.agni")
        shutil.copytree(fx_src / "dist", pkg / "dist")
        (pkg / "empty").mkdir(exist_ok=True)
        (pkg / "plan.toml").write_text(plan(weft_root, pkg), encoding="utf-8")
        exe = pkg / f"embed_app{exe_ext}"
        b = subprocess.run(
            [agni, "build", "--color=never", "--source-plan", str(pkg / "plan.toml"),
             str(pkg / "main.agni"), "-o", str(exe)],
            capture_output=True, text=True,
        )
        if b.returncode != 0:
            return False, f"build failed:\n{b.stdout}\n{b.stderr}"
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30, check=False)
        if r.returncode != 0:
            return False, f"run failed ({r.returncode}):\n{r.stdout}\n{r.stderr}"
        return True, "embed_dir_static_assets"


def setup_symlink_dir(base: Path) -> str | None:
    sym_dist = base / "dist"
    sym_sib = base / "dist_secret"
    sym_dist.mkdir(parents=True, exist_ok=True)
    sym_sib.mkdir(parents=True, exist_ok=True)
    (base / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")
    (sym_sib / "trap.txt").write_text("TRAP_SECRET", encoding="utf-8")
    (sym_dist / "index.html").write_text("<h1>ok</h1>", encoding="utf-8")
    try:
        os.symlink(base / "secret.txt", sym_dist / "escape.txt")
        os.symlink(sym_sib / "trap.txt", sym_dist / "sib_link.txt")
        return str(sym_dist)
    except OSError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agni", help="Agni executable (default: AGNI_BIN, AGNI, then agni on PATH)")
    ap.add_argument("--no-test", action="store_true")
    args = ap.parse_args()
    requested = args.agni if args.agni is not None else os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
    selected = shutil.which(requested)
    if not selected:
        print(f"Agni executable not found: {requested!r}", file=sys.stderr)
        return 2
    agni = str(Path(selected).absolute())
    weft_root = Path(__file__).resolve().parent.parent
    failed = 0

    for t in TARGETS:
        for extra in ([], ["--test"]):
            p = subprocess.run([agni, "check", "--target", t, "--color=never", *extra], cwd=weft_root,
                               capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[check] {'ok  ' if ok else 'FAIL'} {t} {' '.join(extra)}")
            if not ok:
                print(p.stdout + p.stderr)

    fixtures = sorted((weft_root / "tests" / "reject").glob("*.agni"))
    if fixtures:
        code, out = check_source(agni, weft_root, CONTROL)
        if code != 0:
            print(f"[reject] FAIL control program does not compile:\n{out}")
            failed += 1
        else:
            print("[reject] ok   control compiles")
    with ThreadPoolExecutor(max_workers=max(1, min(len(fixtures), os.cpu_count() or 4))) as pool:
        results = list(pool.map(lambda fx: run_reject(agni, weft_root, fx), fixtures))
    for ok, msg in results:
        failed += 0 if ok else 1
        print(f"[reject] {'ok  ' if ok else 'FAIL'} {msg}")

    twins_dir = weft_root / "tests" / "reject" / "twins"
    twins = sorted(twins_dir.glob("*.agni")) if twins_dir.is_dir() else []
    if twins:
        with ThreadPoolExecutor(max_workers=max(1, min(len(twins), os.cpu_count() or 4))) as pool:
            t_results = list(pool.map(lambda fx: run_twin(agni, weft_root, fx), twins))
        for ok, msg in t_results:
            failed += 0 if ok else 1
            print(f"[reject] {'ok  ' if ok else 'FAIL'} {msg}")

    if not args.no_test:
        ok, msg = run_embed_fixture(agni, weft_root)
        failed += 0 if ok else 1
        print(f"[embed]  {'ok  ' if ok else 'FAIL'} {msg}")

        with tempfile.TemporaryDirectory(prefix="weft-sym-") as sym_tmp:
            env = dict(os.environ)
            env.setdefault("AGNI_TEST_SCALE_PCT", "200")
            sym_dir = setup_symlink_dir(Path(sym_tmp))
            if sym_dir:
                env["AGNI_WEFT_SYMLINK_DIR"] = sym_dir
            p = subprocess.run([agni, "test", "--color=never"], cwd=weft_root, env=env)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[test]   {'ok  ' if ok else 'FAIL'} agni test")

    sample_dir = weft_root / "samples" / "todo_api"
    if sample_dir.is_dir():
        for extra in ([], ["--test"]):
            p = subprocess.run([agni, "check", "--color=never", *extra], cwd=sample_dir,
                               capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[sample] {'ok  ' if ok else 'FAIL'} todo_api check {' '.join(extra)}")
            if not ok:
                print(p.stdout + p.stderr)
        if not args.no_test:
            env = dict(os.environ)
            env.setdefault("AGNI_TEST_SCALE_PCT", "200")
            p = subprocess.run([agni, "test", "--color=never"], cwd=sample_dir, env=env,
                               capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[sample] {'ok  ' if ok else 'FAIL'} todo_api test")
            if not ok:
                print(p.stdout + p.stderr)

    print(f"[weft] {'PASS' if failed == 0 else f'FAIL ({failed})'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
