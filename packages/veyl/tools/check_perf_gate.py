#!/usr/bin/env python3
"""Check Windows release benchmarks and binary sizes against the P4.3 budgets."""

from __future__ import annotations

import json
import os
import shutil
import pathlib
import subprocess
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
BASELINE_PATH = REPO_ROOT / "docs" / "perf-baselines-p4.json"


def evaluate_perf_gate(measured: dict, bin_sizes: dict, baseline: dict) -> list[str]:
    """Returns a list of failure reasons; empty means all perf & size gates passed."""
    failures: list[str] = []
    bm = baseline["veyl_crux_measured"]
    bb = baseline["binaries_release_bytes"]

    startup_limit = max(int(bm["startup_compile_mount_frame_us"]) * 4, 3000)
    if measured["startup_compile_mount_frame_us"] > startup_limit:
        failures.append(f"startup_compile_mount_frame_us {measured['startup_compile_mount_frame_us']} > {startup_limit}")

    tick_limit = max(int(bm["frame_cpu_workbench_us"]) * 6, 250)
    if measured["frame_cpu_workbench_us"] > tick_limit:
        failures.append(f"frame_cpu_workbench_us {measured['frame_cpu_workbench_us']} > {tick_limit}")

    full_limit = max(int(bm["layout_10k_full_us"]) * 4, 2500)
    if measured["layout_10k_full_us"] > full_limit:
        failures.append(f"layout_10k_full_us {measured['layout_10k_full_us']} > {full_limit}")

    inc_limit = max(int(bm["layout_10k_incremental_us"]) * 8, 250)
    if measured["layout_10k_incremental_us"] > inc_limit:
        failures.append(f"layout_10k_incremental_us {measured['layout_10k_incremental_us']} > {inc_limit}")

    if measured.get("idle_events", -1) != 0:
        failures.append(f"idle_events {measured.get('idle_events')} != 0")

    ws_limit = int(bm["peak_working_set_bytes"] * 1.5)
    if measured["peak_working_set_bytes"] > ws_limit:
        failures.append(f"peak_working_set_bytes {measured['peak_working_set_bytes']} > {ws_limit}")

    priv_limit = int(bm["private_bytes"] * 1.5)
    if measured["private_bytes"] > priv_limit:
        failures.append(f"private_bytes {measured['private_bytes']} > {priv_limit}")

    for key in ("veyl_bench_exe", "veyl_cli_exe"):
        sz_limit = int(bb[key] * 1.5)
        if bin_sizes[key] > sz_limit:
            failures.append(f"{key} size {bin_sizes[key]} > {sz_limit}")

    return failures


def evaluate_gpu_perf_gate(gpu_measured: dict, baseline: dict) -> list[str]:
    """Returns a list of GPU benchmark/parity/validation gate failure reasons."""
    failures: list[str] = []
    gm = baseline["gpu_measured"]

    if gpu_measured.get("quads_10k_draw_calls") != 1:
        failures.append(f"quads_10k_draw_calls {gpu_measured.get('quads_10k_draw_calls')} != 1")
    if gpu_measured.get("idle_presents") != 0:
        failures.append(f"idle_presents {gpu_measured.get('idle_presents')} != 0")
    if gpu_measured.get("idle_skipped", 0) < 20:
        failures.append(f"idle_skipped {gpu_measured.get('idle_skipped')} < 20")
    if gpu_measured.get("debug_messages") != 0:
        failures.append(f"debug_messages {gpu_measured.get('debug_messages')} != 0")
    if gpu_measured.get("qoi_roundtrip_ok") is not True:
        failures.append(f"qoi_roundtrip_ok {gpu_measured.get('qoi_roundtrip_ok')} is not True")

    for diff_key in (
        "d3d12_vs_vk_lumen_light_max_diff",
        "d3d12_vs_vk_lumen_dark_max_diff",
        "d3d12_vs_vk_ember_max_diff",
    ):
        val = gpu_measured.get(diff_key, 255)
        if val > 3:
            failures.append(f"{diff_key} {val} > 3")

    for us_key in ("quads_10k_ssbo_us", "workbench_text_atlas_us", "layers_kawase_blur_us"):
        limit = max(int(gm[us_key]) * 5, 50000)
        val = gpu_measured.get(us_key, limit + 1)
        if val > limit:
            failures.append(f"{us_key} {val} > {limit}")

    return failures


def _build_release(agni: str, src: pathlib.Path, out_exe: pathlib.Path, cache_dir: pathlib.Path) -> None:
    res = subprocess.run(
        [
            agni,
            "build",
            str(src),
            "--module-root",
            str(REPO_ROOT / "src"),
            "--cache-root",
            str(cache_dir),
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
    if sys.platform != "win32":
        print(
            "error: the Veyl P4.3 performance gate requires Windows with D3D12 and Vulkan. "
            "Run tools/check_perf_gate.py on a Windows GPU host.",
            file=sys.stderr,
        )
        return 2
    agni = shutil.which(os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni")
    if not agni:
        raise SystemExit("Set AGNI_BIN or add agni to PATH")
    agni = str(pathlib.Path(agni).absolute())
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        cache_dir = tmp / ".cache"
        bench_exe = tmp / "veyl-bench.exe"
        cli_exe = tmp / "veyl-cli.exe"
        _build_release(agni, REPO_ROOT / "tools" / "veyl-bench" / "main.agni", bench_exe, cache_dir)
        _build_release(agni, REPO_ROOT / "tools" / "veyl-cli" / "main.agni", cli_exe, cache_dir)

        run = subprocess.run([str(bench_exe)], capture_output=True, text=True, timeout=30, check=False)
        if run.returncode != 0:
            print(run.stderr, file=sys.stderr)
            return 2
        measured = json.loads(run.stdout.strip().splitlines()[-1])
        bin_sizes = {
            "veyl_bench_exe": bench_exe.stat().st_size,
            "veyl_cli_exe": cli_exe.stat().st_size,
        }

    gpu_manifest = REPO_ROOT / "tools" / "veyl-gpu-bench" / "agni.toml"
    gpu_build = subprocess.run(
        [agni, "build", "--offline", "--locked", "--release", "--manifest-path", str(gpu_manifest)],
        capture_output=True,
        text=True,
        check=False,
    )
    if gpu_build.returncode != 0:
        raise RuntimeError(f"agni build --offline --locked --release --manifest-path {gpu_manifest} failed:\n{gpu_build.stdout}\n{gpu_build.stderr}")
    gpu_exe = REPO_ROOT / "tools" / "veyl-gpu-bench" / ".agni" / "build" / "release" / "veyl_gpu_bench.exe"
    gpu_run = subprocess.run([str(gpu_exe)], capture_output=True, text=True, timeout=60, check=False)
    if gpu_run.returncode != 0:
        print(gpu_run.stderr, file=sys.stderr)
        return 2
    gpu_measured = json.loads(gpu_run.stdout.strip().splitlines()[-1])

    failures = evaluate_perf_gate(measured, bin_sizes, baseline) + evaluate_gpu_perf_gate(gpu_measured, baseline)
    print(json.dumps({"measured": measured, "gpu_measured": gpu_measured, "binaries": bin_sizes, "failures": failures}, indent=2))
    if failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
