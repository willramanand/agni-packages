#!/usr/bin/env python3
"""End-to-end validation of design_systems/{lumen,material,fluent} packages and examples/samples/*."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_bindgen import agni_executable, REPO_ROOT


PROJECTS = [
    ("tests/data/legacy_controls/fluent/veyl.json", "fluent.FlButton", 2),
    ("tests/data/legacy_controls/lumen/veyl.json", "lumen.LmButton", 2),
    ("tests/data/legacy_controls/material/veyl.json", "material.MdButton", 2),
    ("design_systems/lumen/veyl.json", "lumen.Showcase", 14),
    ("design_systems/material/veyl.json", "material.Showcase", 28),
    ("design_systems/fluent/veyl.json", "fluent.Showcase", 37),
    ("examples/samples/settings_app/veyl.json", "sample.SettingsApp", 13),
    ("examples/samples/tasks_app/veyl.json", "sample.TasksApp", 12),
    ("examples/samples/system_monitor/veyl.json", "sample.SystemMonitor", 11),
    ("examples/samples/hello_agni/ui/veyl.json", "hello.App", 1),
]


class DesignSystemsAndSamplesTest(unittest.TestCase):
    _tmp_dir_obj: tempfile.TemporaryDirectory[str]
    veyl_exe: pathlib.Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir_obj = tempfile.TemporaryDirectory()
        if os.environ.get("VEYL_CLI"):
            cls.veyl_exe = pathlib.Path(os.environ["VEYL_CLI"]).resolve(strict=True)
            return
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

    def test_design_systems_and_samples_compile_and_inspect(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td)
            for idx, (rel_manifest, root_comp, expected_count) in enumerate(PROJECTS):
                mf_path = REPO_ROOT / rel_manifest
                self.assertTrue(mf_path.is_file(), f"missing manifest: {mf_path}")

                chk = subprocess.run(
                    [str(self.veyl_exe), "check", str(mf_path), "--json"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(chk.returncode, 0, f"veyl check failed for {rel_manifest}:\n{chk.stdout}\n{chk.stderr}")
                cdata = json.loads(chk.stdout)
                self.assertTrue(cdata["ok"], f"diagnostics failed for {rel_manifest}: {chk.stdout}")

                uib_path = out_dir / f"bundle_{idx}.uib"
                meta_dir = out_dir / f"meta_{idx}"
                bld = subprocess.run(
                    [
                        str(self.veyl_exe),
                        "build",
                        str(mf_path),
                        "-o",
                        str(uib_path),
                        "--meta-dir",
                        str(meta_dir),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(bld.returncode, 0, f"veyl build failed for {rel_manifest}:\n{bld.stdout}\n{bld.stderr}")
                self.assertTrue(uib_path.is_file() and uib_path.stat().st_size > 64)

                meta_files = list(meta_dir.glob("*.meta.json"))
                self.assertEqual(len(meta_files), expected_count, f"meta count mismatch for {rel_manifest}")

                insp = subprocess.run(
                    [str(self.veyl_exe), "inspect", str(uib_path), "--json"],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(insp.returncode, 0, f"veyl inspect failed for {rel_manifest}:\n{insp.stdout}\n{insp.stderr}")
                idata = json.loads(insp.stdout)
                comp_names = [c["name"] for c in idata["components"]]
                self.assertEqual(len(comp_names), expected_count, f"component count mismatch for {rel_manifest}")
                self.assertIn(root_comp, comp_names, f"missing root component {root_comp} in {rel_manifest}")


if __name__ == "__main__":
    unittest.main()
