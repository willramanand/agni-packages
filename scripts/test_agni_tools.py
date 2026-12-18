"""Offline checks for package tool selection and standalone source arguments."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
GATES = ("packages/syn/tools/check.py", "packages/weft/tools/check.py", "packages/validate/tests/check_rules.py")


class ToolTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agni tools ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.tools = []
        for name in ("on-path", "configured", "explicit"):
            folder = root / name
            folder.mkdir()
            tool = folder / ("agni.exe" if os.name == "nt" else "agni")
            tool.touch(mode=0o755)
            self.tools.append(tool)

    def test_selection(self):
        default, configured, explicit = self.tools
        env = {"PATH": str(default.parent), "PATHEXT": ".EXE"}
        resolve = runpy.run_path(str(ROOT / "scripts/check_pins_and_locks.py"))["resolve_agni_bin"]
        for options, overrides, wanted in [
            ([], {}, default),
            ([], {"AGNI": str(configured)}, configured),
            ([], {"AGNI_BIN": str(configured), "AGNI": str(explicit)}, configured),
            (["--agni", str(explicit)], {"AGNI_BIN": str(configured)}, explicit),
            (["--agni", "agni"], {"AGNI_BIN": str(configured)}, default),
            (["--agni", str(explicit.parent / "absent")], {"AGNI_BIN": str(configured)}, None),
            ([], {"AGNI_BIN": str(explicit.parent / "absent"), "AGNI": str(configured)}, None),
            ([], {"AGNI": str(explicit.parent / "absent")}, None),
            ([], {"PATH": str(default.parent / "empty")}, None),
        ]:
            with patch.dict(os.environ, env | overrides, clear=True):
                selected = resolve(options[1] if options else None)
                self.assertEqual(Path(selected) if selected else None, wanted)
                for script in GATES:
                    with self.subTest(script=script, options=options, overrides=overrides):
                        path = str(ROOT / script)
                        main = runpy.run_path(path)["main"]
                        with patch.object(sys, "argv", [path, *options]), \
                             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                             patch.object(subprocess, "run", side_effect=StopIteration) as launch:
                            if wanted is None:
                                self.assertEqual(main(), 2)
                                launch.assert_not_called()
                            else:
                                with self.assertRaises(StopIteration):
                                    main()
                                command = launch.call_args.args[0]
                                self.assertEqual(Path(command[0]), wanted)
                                self.assertEqual(command[1], "check")
                                if "validate" in script:
                                    self.assertEqual(Path(command[2]).name, "main.agni")

    def test_no_legacy_discovery(self):
        folder = self.tools[0].parent / "legacy"
        folder.mkdir()
        for basename in ("agnic", "crux", "cruxc"):
            (folder / (basename + self.tools[0].suffix)).touch(mode=0o755)
        env = {"PATH": str(folder), "PATHEXT": ".EXE", "CRUX_BIN": str(self.tools[1]),
               "AGNI_COMPILER": str(self.tools[1]), "CRUX": str(self.tools[1])}
        with patch.dict(os.environ, env, clear=True), patch.object(subprocess, "run") as launch:
            resolve = runpy.run_path(str(ROOT / "scripts/check_pins_and_locks.py"))["resolve_agni_bin"]
            self.assertIsNone(resolve(None))
            for script in GATES:
                path = str(ROOT / script)
                with self.subTest(script=script), patch.object(sys, "argv", [path]), \
                     contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(runpy.run_path(path)["main"](), 2)
            launch.assert_not_called()

    def test_no_compiler_override(self):
        for script in (*GATES, "scripts/check_pins_and_locks.py"):
            path = str(ROOT / script)
            for flag in ("--compiler", "--agnic", "--crux"):
                args = [path, "--agni", str(self.tools[0]), flag, str(self.tools[1])]
                with self.subTest(script=script, flag=flag), patch.object(sys, "argv", args), \
                     contextlib.redirect_stderr(io.StringIO()), patch.object(subprocess, "run") as launch:
                    with self.assertRaises(SystemExit) as error:
                        runpy.run_path(path)["main"]()
                    self.assertEqual(error.exception.code, 2)
                    launch.assert_not_called()

    def test_standalone_fixtures(self):
        for pkg, verb in (("syn", "check"), ("weft", "build")):
            root = ROOT / "packages" / pkg
            gate = runpy.run_path(str(root / "tools/check.py"))
            tool = str(self.tools[-1])
            result = subprocess.CompletedProcess([], 0, "", "")
            with patch.object(subprocess, "run", return_value=result) as launch:
                self.assertEqual(gate["check_source"](tool, root, gate["CONTROL"])[0], 0)
                command = launch.call_args.args[0]
                self.assertEqual(command[:2], [tool, verb])
                self.assertIn("--source-plan", command)
                self.assertEqual([Path(x).name for x in command if x.endswith(".agni")], ["main.agni"])


if __name__ == "__main__":
    unittest.main()
