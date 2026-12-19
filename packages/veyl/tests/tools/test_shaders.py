#!/usr/bin/env python3
"""Verify offline Slang shader compilation (DXIL sm_6_6 + SPIR-V 1.5) and GPU struct parity."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
from unittest import mock
import pathlib
import subprocess
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
COMPILE_SCRIPT = REPO_ROOT / "tools" / "compile_shaders.py"


class ShaderBuildTest(unittest.TestCase):
    def test_shared_rhift_toolchain_uses_manifest_version(self) -> None:
        spec = importlib.util.spec_from_file_location("veyl_shaders", COMPILE_SCRIPT)
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"RHIFT_TOOLCHAIN_DIR": tmp}):
            root = pathlib.Path(tmp)
            tool.REPO_ROOT = root / "veyl"
            manifest = root / "rhift/shaders/dependencies.json"
            manifest.parent.mkdir(parents=True)
            digest = tool.hashlib.sha256(b"selected").hexdigest()
            manifest.write_text(json.dumps({"slang": {"version": "v1", "files": {"bin/slangc.exe": digest}}}))
            for version in ["v1", "v9"]:
                folder = root / f"slang-{version}"
                folder.mkdir()
                (folder / "slangc.exe").write_bytes(b"selected" if version == "v1" else b"unrelated")
            selected = root / "slang-v1/slangc.exe"
            self.assertEqual(tool.rhift_tool("slang", "slangc.exe"), str(selected))
            selected.write_bytes(b"mismatch")
            with self.assertRaisesRegex(RuntimeError, "mismatched"):
                tool.rhift_tool("slang", "slangc.exe")

    def test_compile_all_shaders_dxil_spirv_and_layout_parity(self) -> None:
        res = subprocess.run(
            [sys.executable, str(COMPILE_SCRIPT), "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}")
        summary = json.loads(res.stdout)
        self.assertEqual(summary["count"], 10)
        by_name = {e["name"]: e for e in summary["entrypoints"]}
        self.assertIn("quad_vs", by_name)
        self.assertIn("quad_ps", by_name)
        self.assertIn("path_slug_ps", by_name)
        self.assertIn("composite_ps", by_name)
        self.assertIn("backdrop_blur_down_ps", by_name)
        self.assertIn("backdrop_blur_up_ps", by_name)
        self.assertEqual(by_name["quad_vs"]["sizes"].get("g_quads"), 64)
        self.assertEqual(by_name["quad_ps"]["sizes"].get("g_paint_words"), 16)
        self.assertEqual(by_name["quad_vs"]["sizes"].get("g_frame"), 32)
        self.assertEqual(by_name["path_slug_ps"]["sizes"].get("g_quads"), 64)


if __name__ == "__main__":
    unittest.main()
