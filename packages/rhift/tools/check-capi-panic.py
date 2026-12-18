#!/usr/bin/env python3
"""Verifies native `[lib] deny-panic-from` + `panic-allowlist` coverage on `rhift_capi`."""
import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

EXPORT_RE = re.compile(r"^export\s+C\s+(?:unsafe\s+)?fn\s+([a-zA-Z0-9_]+)\b", re.MULTILINE)


def discover_exports(repo_root: Path) -> list[str]:
    symbols: list[str] = []
    seen: set[str] = set()
    scan_roots = [
        repo_root / "capi" / "src",
        repo_root / "src",
    ]
    for root in scan_roots:
        for path in sorted(root.rglob("*.agni")):
            for sym in EXPORT_RE.findall(path.read_text(encoding="utf-8")):
                if sym not in seen:
                    seen.add(sym)
                    symbols.append(sym)
    return symbols


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify [lib] deny-panic-from over all Rhift C ABI exports")
    ap.add_argument("--agni", help="Path to agni executable (required unless --verify-manifest-only)")
    ap.add_argument("--release", action="store_true", help="Run panic gate with release lowering (--release)")
    ap.add_argument(
        "--verify-manifest-only",
        action="store_true",
        help="Verify deny-panic-from & panic-allowlist sync only (when agni build already ran [lib] deny-panic-from)",
    )
    args = ap.parse_args()
    if not args.verify_manifest_only and not args.agni:
        ap.error("--agni is required unless --verify-manifest-only is passed")

    repo_root = Path(__file__).resolve().parent.parent
    capi_manifest = repo_root / "capi" / "agni.toml"
    allowlist_path = repo_root / "capi" / "panic-allowlist.txt"
    if not capi_manifest.is_file():
        print(f"[panic-gate] missing {capi_manifest}", file=sys.stderr)
        return 2

    symbols = discover_exports(repo_root)
    if not symbols:
        print("[panic-gate] no export C fn symbols found", file=sys.stderr)
        return 2

    manifest_data = tomllib.loads(capi_manifest.read_text(encoding="utf-8"))
    configured = manifest_data.get("lib", {}).get("deny-panic-from", [])
    if set(configured) != set(symbols) or len(configured) != len(symbols):
        missing = sorted(set(symbols) - set(configured))
        extra = sorted(set(configured) - set(symbols))
        print(
            f"[panic-gate] {capi_manifest} [lib] deny-panic-from mismatch "
            f"(missing={missing}, extra={extra})",
            file=sys.stderr,
        )
        return 2

    # Guard invariant: no `export C fn` symbol (unqualified OR module-qualified) may ever be allowlisted.
    if allowlist_path.is_file():
        sym_set = set(symbols)
        for lineno, raw in enumerate(allowlist_path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("@"):
                close = line.find(")")
                if close != -1:
                    line = line[close + 1 :].lstrip()
            name = line.split(": ", 1)[0].strip().rstrip("?")
            tail = name.rsplit("::", 1)[-1]
            if name in sym_set or tail in sym_set:
                print(
                    f"[panic-gate] {allowlist_path}:{lineno}: exported C entry '{name}' must never be allowlisted",
                    file=sys.stderr,
                )
                return 2

    if args.verify_manifest_only:
        profile = "release" if args.release else "dev"
        print(
            f"[panic-gate] PASS ({profile}, manifest verified; enforced by build): "
            f"all {len(symbols)} export C fn entries covered by [lib] deny-panic-from"
        )
        return 0

    selected = shutil.which(args.agni)
    if not selected:
        ap.error(f"Agni executable not found: {args.agni!r}")
    cmd = [
        str(Path(selected).absolute()),
        "check",
        "--offline",
        "--locked",
        "--manifest-path",
        str(capi_manifest),
    ]
    if args.release:
        cmd.append("--release")

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        return proc.returncode

    profile = "release" if args.release else "dev"
    print(f"[panic-gate] PASS ({profile}): all {len(symbols)} export C fn entries verified panic-free via [lib] deny-panic-from")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
