#!/usr/bin/env python3
"""Cross-process Windows UIA test: Agni UIA COM server + C++ IUIAutomation probe."""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_bindgen import CLANGXX, agni_executable, REPO_ROOT, _vcvars64_env


class WindowsUiaProbeTest(unittest.TestCase):
    def test_cross_process_cpp_iuiautomation_slice(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            host_exe = tmp / "veyl-uia-probe.exe"
            client_exe = tmp / "uia_slice.exe"

            build_host = subprocess.run(
                [
                    agni_executable(),
                    "build",
                    str(REPO_ROOT / "tools" / "veyl-uia-probe" / "main.agni"),
                    "--module-root",
                    str(REPO_ROOT / "src"),
                    "--cache-root",
                    str(tmp / ".cache"),
                    "-o",
                    str(host_exe),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                build_host.returncode,
                0,
                f"agni build veyl-uia-probe failed:\n{build_host.stdout}\n{build_host.stderr}",
            )

            build_client = subprocess.run(
                [
                    CLANGXX,
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    str(REPO_ROOT / "tests" / "uia" / "uia_slice.cpp"),
                    "-o",
                    str(client_exe),
                    "-lole32",
                    "-loleaut32",
                    "-luiautomationcore",
                    "-luser32",
                ],
                env=_vcvars64_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                build_client.returncode,
                0,
                f"clang++ uia_slice.cpp failed:\n{build_client.stdout}\n{build_client.stderr}",
            )

            host = subprocess.Popen(
                [str(host_exe)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                assert host.stdout is not None
                first_line = host.stdout.readline().strip()
                self.assertTrue(
                    first_line.startswith("HWND="),
                    f"expected HWND=..., got {first_line!r}",
                )
                hwnd_str = first_line.split("=", 1)[1]

                client = subprocess.run(
                    [str(client_exe), hwnd_str],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                host_out, host_err = host.communicate(timeout=10)
            except Exception:
                host.kill()
                host.wait()
                raise

            self.assertEqual(
                client.returncode,
                0,
                f"uia_slice.exe failed:\nstdout={client.stdout}\nstderr={client.stderr}\n"
                f"host_out={host_out}\nhost_err={host_err}",
            )
            self.assertIn("UIA_SLICE_OK", client.stdout)
            self.assertIn("ACTION:invoke:btn_inc", host_out)
            self.assertIn("ACTION:toggle:chk_dark", host_out)
            self.assertIn("ACTION:set_value:Grace", host_out)


if __name__ == "__main__":
    unittest.main()
