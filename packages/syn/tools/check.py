#!/usr/bin/env python3
"""Syn CI gate (ROADMAP S0 + S1).

1. `agni check --target T` (with and without `--test`) for all six target profiles.
2. Compile-fail fixtures `tests/reject/*.agni`: each must fail with exactly the code named on
   line 1 (`// expect-error: E####`). A control program using the same plan must compile, so a
   broken plan cannot pass as "rejected".
3. `agni test` (host target) unless `--no-test`.

Usage: python tools/check.py [--agni PATH] [--no-test]
  Use one agni executable for project checks and standalone fixtures.
"""
import argparse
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
DIAG_ERR_RE = re.compile(r":\s*error(?:\s+|\[)(E\d{4})(?:\]|:)")
CONTROL = """module reject_fixture;

import syn::SecretBytes;

fn main(): i32 {
    let a = SecretBytes.from_slice("token".bytes());
    let b = move a;
    return (b.len() - 5) as i32;
}
"""


def toml_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def plan(syn_root: Path, fixture_dir: Path) -> str:
    version = tomllib.loads((syn_root / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]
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
        'entry = "main.agni"',
        'dependencies = { syn = "syn" }',
        "",
        "[[packages]]",
        'id = "syn"',
        'name = "syn"',
        f'version = "{version}"',
        f'root = "{toml_escape(str(syn_root.resolve()))}"',
        'source_root = "src"',
        'entry = "src/lib.agni"',
        "",
    ])


def check_source(agni: str, syn_root: Path, text: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory(prefix="syn-reject-") as td:
        tdp = Path(td)
        (tdp / "main.agni").write_text(text, encoding="utf-8")
        (tdp / "plan.toml").write_text(plan(syn_root, tdp), encoding="utf-8")
        proc = subprocess.run(
            [agni, "check", "--color=never", "--source-plan", str(tdp / "plan.toml"), str(tdp / "main.agni")],
            capture_output=True, text=True)
        return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def run_reject(agni: str, syn_root: Path, fx: Path) -> tuple[bool, str]:
    text = fx.read_text(encoding="utf-8")
    first = text.splitlines()[0].strip() if text else ""
    m = EXPECT_RE.match(first)
    if not m:
        return False, f"{fx.name}: missing '// expect-error: E####' on line 1"
    want = m.group(1)
    code, out = check_source(agni, syn_root, text)
    got = set(DIAG_ERR_RE.findall(out))
    if code == 0:
        return False, f"{fx.name}: compiled, expected {want}"
    if got != {want}:
        return False, f"{fx.name}: expected only {want}, got {sorted(got)}\n{out}"
    return True, f"{fx.name} -> {want}"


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
    syn_root = Path(__file__).resolve().parent.parent
    failed = 0

    for t in TARGETS:
        for extra in ([], ["--test"]):
            p = subprocess.run([agni, "check", "--target", t, "--color=never", *extra], cwd=syn_root,
                               capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[check] {'ok  ' if ok else 'FAIL'} {t} {' '.join(extra)}")
            if not ok:
                print(p.stdout + p.stderr)

    fixtures = sorted((syn_root / "tests" / "reject").glob("*.agni"))
    if fixtures:
        code, out = check_source(agni, syn_root, CONTROL)
        if code != 0:
            print(f"[reject] FAIL control program does not compile:\n{out}")
            failed += 1
        else:
            print("[reject] ok   control compiles")
    with ThreadPoolExecutor(max_workers=max(1, min(len(fixtures), os.cpu_count() or 4))) as pool:
        results = list(pool.map(lambda fx: run_reject(agni, syn_root, fx), fixtures))
    for ok, msg in results:
        failed += 0 if ok else 1
        print(f"[reject] {'ok  ' if ok else 'FAIL'} {msg}")

    if not args.no_test:
        p = subprocess.run([agni, "test", "--color=never"], cwd=syn_root)
        ok = p.returncode == 0
        failed += 0 if ok else 1
        print(f"[test]   {'ok  ' if ok else 'FAIL'} agni test")

    for ex in ("launcher", "cli", "server"):
        ex_dir = syn_root / "examples" / ex
        for t in ("windows-x64", "linux-x64"):
            p = subprocess.run([agni, "check", "--target", t, "--color=never"], cwd=ex_dir,
                               capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[example] {'ok  ' if ok else 'FAIL'} examples/{ex} {t}")
            if not ok:
                print(p.stdout + p.stderr)

    if not args.no_test:
        for ex in ("launcher", "cli"):
            ex_dir = syn_root / "examples" / ex
            p = subprocess.run([agni, "run", "--color=never"], cwd=ex_dir, capture_output=True, text=True)
            ok = p.returncode == 0
            failed += 0 if ok else 1
            print(f"[example-run] {'ok  ' if ok else 'FAIL'} examples/{ex}")
            if not ok:
                print(p.stdout + p.stderr)

        srv_dir = syn_root / "examples" / "server"
        bp = subprocess.run([agni, "build", "--color=never"], cwd=srv_dir, capture_output=True, text=True)
        if bp.returncode != 0:
            failed += 1
            print(f"[example-build] FAIL examples/server\n{bp.stdout}{bp.stderr}")
        else:
            exe_name = "syn_server_example" + (".exe" if os.name == "nt" else "")
            srv_exe = srv_dir / ".agni" / "build" / "dev" / exe_name
            with tempfile.TemporaryDirectory(prefix="syn-srv-") as td:
                tdp = Path(td)
                p_miss = subprocess.run(
                    [str(srv_exe), "--credentials-dir", str(tdp)],
                    capture_output=True, text=True, timeout=5,
                )
                lines = [ln for ln in (p_miss.stderr or "").splitlines() if ln.strip()]
                ok_miss = (p_miss.returncode != 0) and (len(lines) == 1) and ("registration-token" in lines[0])
                failed += 0 if ok_miss else 1
                print(f"[example-run] {'ok  ' if ok_miss else 'FAIL'} examples/server missing-token")
                if not ok_miss:
                    print(f"rc={p_miss.returncode} stderr={p_miss.stderr!r}")

                (tdp / "registration-token").write_bytes(b"srv-reg-tok\n")
                p_ok = subprocess.run(
                    [str(srv_exe), f"--credentials-dir={tdp}"],
                    capture_output=True, text=True, timeout=5,
                )
                ok_hit = (p_ok.returncode == 0)
                failed += 0 if ok_hit else 1
                print(f"[example-run] {'ok  ' if ok_hit else 'FAIL'} examples/server present-token")
                if not ok_hit:
                    print(p_ok.stdout + p_ok.stderr)

    print(f"[syn] {'PASS' if failed == 0 else f'FAIL ({failed})'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
