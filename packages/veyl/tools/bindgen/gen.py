#!/usr/bin/env python3
"""Run the native Veyl generator for existing Python build scripts.

Set VEYL_CLI to select a prebuilt tool, or install veyl on PATH. A source
checkout can also use Agni directly. The validator and emitters live in
src/cli/bindgen.agni; neither generated code nor the native CLI needs Python.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Veyl component veneer generator")
    parser.add_argument("--meta", required=True, help="Path to *.meta.json")
    parser.add_argument("--lang", required=True, choices=["c", "cpp", "agni", "csharp"])
    parser.add_argument("--out", required=True, help="Output file path")
    args = parser.parse_args(argv)
    flags = ["bindgen", "--meta", args.meta, "--lang", args.lang, "--out", args.out]
    try:
        cli = os.environ.get("VEYL_CLI") or shutil.which("veyl")
        if cli:
            return subprocess.run([cli, *flags], check=False).returncode
        source = Path(__file__).resolve().parents[2]
        agni = os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni"
        with tempfile.TemporaryDirectory(prefix="veyl-bindgen-") as scratch:
            exe = Path(scratch) / ("veyl.exe" if os.name == "nt" else "veyl")
            build = subprocess.run(
                [agni, "build", str(source / "tools/veyl-cli/main.agni"), "-j", "1",
                 "--module-root", str(source / "src"), "-o", str(exe)], check=False)
            if build.returncode:
                return build.returncode
            return subprocess.run([str(exe), *flags], check=False).returncode
    except OSError as exc:
        print(f"error: cannot run native bindgen: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
