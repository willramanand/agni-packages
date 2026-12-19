"""Build and run an actual C++17 consumer of the shared runtime and UIX project.

Use VEYL_RUNTIME (absolute library filename, with its import library beside it
on Windows) and VEYL_CLI to reuse prebuilt artifacts without invoking Agni.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

from test_bindgen import CLANGXX, REPO_ROOT, _vcvars64_env, agni_executable


def command(args, cwd: Path, env=None) -> str:
    p = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=600, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise AssertionError(f"{args!r} returned {p.returncode}\n{p.stdout}")
    return p.stdout


def runtime(directory: Path) -> Path:
    if os.environ.get("VEYL_RUNTIME"):
        return Path(os.environ["VEYL_RUNTIME"]).resolve(strict=True)
    # Keep the ordinary Veyl library entry intact. The SDK library exposes
    # only the real ABI discovery function, excluding desktop callbacks.
    package = directory / "runtime"
    shutil.copytree(REPO_ROOT / "src", package / "src")
    version = tomllib.loads((REPO_ROOT / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]
    (package / "agni.toml").write_text(
        f'[package]\nname = "veyl"\nversion = "{version}"\nentry = "src/abi/runtime.agni"\n'
        '\n[lib]\nkind = "shared"\n', encoding="utf-8"
    )
    agni = agni_executable()
    command([agni, "fetch", "--offline", "--manifest-path", "agni.toml"], package)
    command([agni, "build", "--locked", "--offline", "--release", "-j", "1",
             "--manifest-path", "agni.toml"], package)
    return package / ".agni/build/release" / ("veyl.dll" if os.name == "nt" else "libveyl.so")


def import_library(dll: Path) -> Path:
    """Resolve a packaged SDK or the sibling import library of a local build."""
    if dll.parent.name == "bin":
        installed = dll.parent.parent / "lib" / dll.with_suffix(".lib").name
        if installed.is_file():
            return installed
    return dll.with_suffix(".lib").resolve(strict=True)


def compiler(directory: Path) -> Path:
    if os.environ.get("VEYL_CLI"):
        return Path(os.environ["VEYL_CLI"]).resolve(strict=True)
    cli = directory / ("veyl.exe" if os.name == "nt" else "veyl")
    command([agni_executable(), "build", REPO_ROOT / "tools/veyl-cli/main.agni", "-j", "1",
             "--module-root", REPO_ROOT / "src", "--cache-root", directory / ".cache",
             "-o", cli], directory)
    return cli


class EventHostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        cls.stage = work / "host"
        cls.stage.mkdir()
        dll = runtime(work)
        cls.cli = compiler(work)
        shutil.copy2(dll, cls.stage)
        shutil.copytree(REPO_ROOT / "include", cls.stage / "include")
        shutil.copy2(REPO_ROOT / "bindings/cpp/veyl.hpp", cls.stage)
        shutil.copy2(REPO_ROOT / "tests/abi/host_cpp_events.cpp", cls.stage)
        cls.exe = cls.stage / ("events.exe" if os.name == "nt" else "events")
        if os.name == "nt":
            lib = import_library(dll)
            shutil.copy2(lib, cls.stage)
            linker = [lib.name]
            cls.host_env = dict(os.environ, PATH=os.path.join(os.environ["SystemRoot"], "System32"))
            cxx = CLANGXX
            build_env = _vcvars64_env()
        else:
            linker = ["-L.", "-lveyl", "-Wl,-rpath,$ORIGIN"]
            cls.host_env = dict(os.environ, PATH="", LD_LIBRARY_PATH="")
            cxx = os.environ.get("CXX", "c++")
            build_env = None
        command([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-DVEYL_SHARED", "-Iinclude",
                 "host_cpp_events.cpp", *linker, "-o", cls.exe.name], cls.stage, build_env)

    def exercise(self, case: str, expected: int):
        fixture = self.stage / case
        shutil.copytree(REPO_ROOT / "tests/data/events" / case, fixture)
        command([self.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], fixture)
        meta = json.loads((fixture / "meta/demo_parent.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["component"], "demo.Parent")
        self.assertEqual((meta["slots"][0]["id"], meta["slots"][0]["name"]), (0, "selected"))
        self.assertEqual(meta["events"][0]["name"], "navigated")
        self.assertEqual(meta["events"][0]["id"], 0)
        self.assertEqual(meta["format"], 2 if case in ("roles", "keyed") else 1)
        if case == "roles":
            expected_arg = {"name": "role", "type": "demo.types.Role", "optional": False}
        elif case == "keyed":
            expected_arg = {"name": "id", "type": "i64", "optional": False}
        else:
            expected_arg = {"name": "id", "type": "i64"}
        self.assertEqual(meta["events"][0]["args"], [expected_arg])
        if case == "keyed":
            self.assertEqual((meta["slots"][1]["id"], meta["slots"][1]["name"]), (1, "tabs"))
        result = command([self.exe, "parent.uib", meta["interface_hash"], case], fixture, self.host_env)
        self.assertIn(f"selected={expected} navigated=1 revision=2", result)

    def test_model_keyed_edits(self):
        fixture = self.stage / "model"
        shutil.copytree(REPO_ROOT / "tests/data/events/model", fixture)
        command([self.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], fixture)
        meta = json.loads((fixture / "meta/demo_parent.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["slots"][0]["key"], "id")
        result = command([self.exe, "parent.uib", meta["interface_hash"], "model"], fixture, self.host_env)
        for n in (100, 10000, 100000):
            self.assertIn(f"model={n} visible=0", result)
        self.assertIn("model=100 visible=1", result)

    def test_record_optional_keyed_patch_and_ranges(self):
        fixture = self.stage / "data"
        shutil.copytree(REPO_ROOT / "tests/data/events/data", fixture)
        command([self.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], fixture)
        meta = json.loads((fixture / "meta/demo_parent.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["format"], 2)
        self.assertEqual([s["name"] for s in meta["slots"]], [
            "user", "email", "users", "count", "doubled", "maybe", "history",
        ])
        self.assertEqual(meta["slots"][2]["key"], "id")
        self.assertEqual(meta["slots"][2]["row"], meta["slots"][0]["type"])
        result = command([self.exe, "parent.uib", meta["interface_hash"], "data"], fixture, self.host_env)
        self.assertIn("data=1.1 records=ok patch=ok ranges=ok", result)

    def test_child_selection_after_commit(self):
        self.exercise("fixed", 42)

    def test_modern_child_selection_after_commit(self):
        self.exercise("modern", 42)

    def test_imported_enum_selection_and_invalid_host_tag(self):
        self.exercise("roles", 2)

    def test_seventh_selection_after_reorder(self):
        self.exercise("keyed", 701)


if __name__ == "__main__":
    unittest.main()
