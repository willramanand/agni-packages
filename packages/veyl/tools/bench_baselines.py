#!/usr/bin/env python3
"""Measure Veyl Agni headless/Win32 performance, memory, and binary size vs C3 baseline."""

from __future__ import annotations

import json
import os
import shutil
import pathlib
import subprocess
import sys
import tempfile
import time

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
C3_BASELINE_PATH = REPO_ROOT / "docs" / "prototype-idle-baseline.json"
OUT_PATH = REPO_ROOT / "docs" / "perf-baselines-p4.json"


def _build_release(agni: str, src: pathlib.Path, out_exe: pathlib.Path, cache_root: pathlib.Path) -> None:
    res = subprocess.run(
        [
            agni,
            "build",
            str(src),
            "--module-root",
            str(REPO_ROOT / "src"),
            "--cache-root",
            str(cache_root),
            "--release",
            "-o",
            str(out_exe),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"agni build --release {src} failed:\n{res.stdout}\n{res.stderr}")


def main() -> int:
    agni = shutil.which(os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni")
    if not agni:
        raise SystemExit("Set AGNI_BIN or add agni to PATH")
    agni = str(pathlib.Path(agni).absolute())
    c3_baseline = json.loads(C3_BASELINE_PATH.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        cache_dir = tmp / ".cache"
        bench_exe = tmp / "veyl-bench.exe"
        cli_exe = tmp / "veyl-cli.exe"

        _build_release(agni, REPO_ROOT / "tools" / "veyl-bench" / "main.agni", bench_exe, cache_dir)
        _build_release(agni, REPO_ROOT / "tools" / "veyl-cli" / "main.agni", cli_exe, cache_dir)

        t0 = time.perf_counter()
        run_bench = subprocess.run(
            [str(bench_exe)],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if run_bench.returncode != 0:
            raise RuntimeError(f"veyl-bench failed:\n{run_bench.stdout}\n{run_bench.stderr}")

        metrics = json.loads(run_bench.stdout.strip().splitlines()[-1])

        report = {
            "milestone": "P4.3",
            "gpu_status": "UNEXECUTED - blocked on Rhift G2 (headless NullRenderer + Win32 HWND idle loop measured)",
            "binaries_release_bytes": {
                "veyl_bench_exe": bench_exe.stat().st_size,
                "veyl_cli_exe": cli_exe.stat().st_size,
            },
            "veyl_crux_measured": {
                "process_wall_total_ms": wall_ms,
                **metrics,
                "hot_per_node_bytes": {
                    "TreeLink": 24,
                    "LayoutBox": 48,
                    "QuadInstance": 64,
                },
            },
            "c3_reference_baseline": {
                "source": "docs/prototype-idle-baseline.json",
                "peak_working_set_bytes": c3_baseline["peak_sampled_working_set_bytes"],
                "private_bytes": c3_baseline["peak_sampled_private_bytes"],
                "idle_polls": c3_baseline["observed"]["polls"],
                "idle_rapid_polls_under_5ms": c3_baseline["observed"]["rapid_polls_under_5ms"],
                "components_bytes": c3_baseline["components"],
            },
            "comparison": {
                "working_set_reduction_ratio": round(
                    c3_baseline["peak_sampled_working_set_bytes"] / max(1, metrics["peak_working_set_bytes"]),
                    2,
                ),
                "private_bytes_reduction_ratio": round(
                    c3_baseline["peak_sampled_private_bytes"] / max(1, metrics["private_bytes"]),
                    2,
                ),
            },
        }
        OUT_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
