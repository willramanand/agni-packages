#!/usr/bin/env python3
"""End-to-end validation of P4.3 workbench, Lumen shell, Ember & Ash proof screens + baselines."""

from __future__ import annotations

import contextlib
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_bindgen import agni_executable, REPO_ROOT


SCREENS = [
    ("workbench.uix", "veyl.Workbench", "Workbench"),
    ("lumen_shell.uix", "veryaos.LumenShell", "VeryaOS Lumen"),
    ("ember_ash_hud.uix", "vortex.EmberAshHud", "Ember"),
]


class PerformanceHostTest(unittest.TestCase):
    def test_unsupported_host_fails_before_building(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "tools"))
        import check_perf_gate

        errors = io.StringIO()
        with (
            mock.patch.object(sys, "platform", "linux"),
            mock.patch.object(check_perf_gate.shutil, "which") as lookup,
            mock.patch.object(subprocess, "run") as run,
            contextlib.redirect_stderr(errors),
        ):
            self.assertEqual(check_perf_gate.main(), 2)
        lookup.assert_not_called()
        run.assert_not_called()
        self.assertIn("Windows", errors.getvalue())
        self.assertIn("D3D12", errors.getvalue())


class WorkbenchParityTest(unittest.TestCase):
    _tmp_dir_obj: tempfile.TemporaryDirectory[str]
    veyl_exe: pathlib.Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir_obj = tempfile.TemporaryDirectory()
        cls.veyl_exe = pathlib.Path(cls._tmp_dir_obj.name) / "veyl.exe"
        build = subprocess.run(
            [
                agni_executable(),
                "build",
                str(REPO_ROOT / "tools" / "veyl-cli" / "main.agni"),
                "--module-root",
                str(REPO_ROOT / "src"),
                "--cache-root",
                str(pathlib.Path(cls._tmp_dir_obj.name) / ".cache"),
                "-o",
                str(cls.veyl_exe),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if build.returncode != 0:
            raise AssertionError(f"agni build veyl.exe failed:\n{build.stdout}\n{build.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_dir_obj.cleanup()

    def test_proof_screens_compile_inspect_and_generate_veneers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            for fname, comp_name, a11y_marker in SCREENS:
                uix_path = REPO_ROOT / "examples" / "workbench" / fname
                self.assertTrue(uix_path.exists(), f"missing {uix_path}")

                chk = subprocess.run(
                    [str(self.veyl_exe), "check", str(uix_path), "--json"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(chk.returncode, 0, f"veyl check failed for {fname}:\n{chk.stdout}\n{chk.stderr}")

                uib_path = out_dir / (fname + ".uib")
                meta_path = out_dir / (fname + ".meta.json")
                bld = subprocess.run(
                    [str(self.veyl_exe), "build", str(uix_path), "-o", str(uib_path), "--meta", str(meta_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(bld.returncode, 0, f"veyl build failed for {fname}:\n{bld.stdout}\n{bld.stderr}")

                insp = subprocess.run(
                    [str(self.veyl_exe), "inspect", str(uib_path), "--a11y", "--json"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(insp.returncode, 0, f"veyl inspect failed for {fname}:\n{insp.stdout}\n{insp.stderr}")
                idata = json.loads(insp.stdout)
                self.assertEqual(idata["components"][0]["name"], comp_name)
                self.assertIn(a11y_marker, idata["a11y_dump"])

                if fname == "workbench.uix":
                    cpp_out = out_dir / "workbench_veneer.hpp"
                    cx_out = out_dir / "workbench_veneer.agni"
                    for lang, dst in [("cpp", cpp_out), ("agni", cx_out)]:
                        bg = subprocess.run(
                            [str(self.veyl_exe), "bindgen", "--meta", str(meta_path), "--lang", lang, "--out", str(dst)],
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        self.assertEqual(bg.returncode, 0, f"bindgen {lang} failed:\n{bg.stderr}")
                        self.assertTrue(dst.exists() and dst.stat().st_size > 200)

    def test_perf_baselines_file_valid(self) -> None:
        base_path = REPO_ROOT / "docs" / "perf-baselines-p4.json"
        self.assertTrue(base_path.exists(), "docs/perf-baselines-p4.json must exist")
        data = json.loads(base_path.read_text(encoding="utf-8"))
        self.assertEqual(data["milestone"], "P4.3")
        self.assertIn("EXECUTED", data["gpu_status"])
        self.assertIn("Rhift", data["gpu_status"])
        m = data["veyl_crux_measured"]
        self.assertGreater(m["startup_compile_mount_frame_us"], 0)
        self.assertGreater(m["layout_10k_full_us"], m["layout_10k_incremental_us"])
        self.assertEqual(m["idle_events"], 0)
        self.assertGreater(data["comparison"]["working_set_reduction_ratio"], 1.0)
        g = data["gpu_measured"]
        self.assertEqual(g["quads_10k_draw_calls"], 1)
        self.assertEqual(g["idle_presents"], 0)
        self.assertGreaterEqual(g["idle_skipped"], 20)
        self.assertEqual(g["debug_messages"], 0)
        self.assertTrue(g["qoi_roundtrip_ok"])

    def test_perf_gate_evaluator_detects_regressions(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "tools"))
        import check_perf_gate

        baseline = json.loads((REPO_ROOT / "docs" / "perf-baselines-p4.json").read_text(encoding="utf-8"))
        ok_failures = check_perf_gate.evaluate_perf_gate(
            baseline["veyl_crux_measured"],
            baseline["binaries_release_bytes"],
            baseline,
        )
        self.assertEqual(ok_failures, [])

        bad_measured = dict(baseline["veyl_crux_measured"])
        bad_measured["peak_working_set_bytes"] = baseline["veyl_crux_measured"]["peak_working_set_bytes"] * 3
        bad_sizes = dict(baseline["binaries_release_bytes"])
        bad_sizes["veyl_cli_exe"] = baseline["binaries_release_bytes"]["veyl_cli_exe"] * 2
        bad_failures = check_perf_gate.evaluate_perf_gate(bad_measured, bad_sizes, baseline)
        self.assertTrue(any("peak_working_set_bytes" in f for f in bad_failures))
        self.assertTrue(any("veyl_cli_exe" in f for f in bad_failures))

    def test_gpu_perf_gate_evaluator_detects_regressions(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "tools"))
        import check_perf_gate

        baseline = json.loads((REPO_ROOT / "docs" / "perf-baselines-p4.json").read_text(encoding="utf-8"))
        self.assertEqual(check_perf_gate.evaluate_gpu_perf_gate(baseline["gpu_measured"], baseline), [])

        bad_gpu = dict(baseline["gpu_measured"])
        bad_gpu["quads_10k_draw_calls"] = 4
        bad_gpu["idle_presents"] = 2
        bad_gpu["debug_messages"] = 1
        bad_gpu["qoi_roundtrip_ok"] = False
        bad_gpu["d3d12_vs_vk_lumen_light_max_diff"] = 9
        bad_gpu["quads_10k_ssbo_us"] = 999999
        failures = check_perf_gate.evaluate_gpu_perf_gate(bad_gpu, baseline)
        self.assertTrue(any("quads_10k_draw_calls" in f for f in failures))
        self.assertTrue(any("idle_presents" in f for f in failures))
        self.assertTrue(any("debug_messages" in f for f in failures))
        self.assertTrue(any("qoi_roundtrip_ok" in f for f in failures))
        self.assertTrue(any("d3d12_vs_vk_lumen_light_max_diff" in f for f in failures))
        self.assertTrue(any("quads_10k_ssbo_us" in f for f in failures))


if __name__ == "__main__":
    unittest.main()
