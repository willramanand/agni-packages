#!/usr/bin/env python3
"""Tests for tools/bindgen/gen.py and generated C11 / C++17 / Agni veneers."""

from __future__ import annotations

import functools
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GEN_PY = REPO_ROOT / "tools" / "bindgen" / "gen.py"
META_SAMPLE = REPO_ROOT / "tests" / "data" / "bindgen" / "demo_counter.meta.json"
CLANG = r"C:\Program Files\LLVM\bin\clang.exe"
CLANGXX = r"C:\Program Files\LLVM\bin\clang++.exe"
PYTHON = sys.executable
VSWHERE = pathlib.Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
VS_FALLBACK = pathlib.Path(r"C:\Program Files\Microsoft Visual Studio\18\Community")


def agni_executable() -> str:
    selected = shutil.which(os.environ.get("AGNI_BIN") or os.environ.get("AGNI") or "agni")
    if not selected:
        raise FileNotFoundError("Set AGNI_BIN or add agni to PATH")
    return str(pathlib.Path(selected).absolute())


@functools.lru_cache(maxsize=1)
def _vcvars64_env() -> dict[str, str]:
    vs_path: pathlib.Path | None = None
    if VSWHERE.is_file():
        res = subprocess.run(
            [str(VSWHERE), "-latest", "-property", "installationPath"],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            vs_path = pathlib.Path(res.stdout.strip().splitlines()[0])
    if vs_path is None or not vs_path.is_dir():
        vs_path = VS_FALLBACK

    env = dict(os.environ)
    msvc_root = vs_path / "VC" / "Tools" / "MSVC"
    sdk_root = pathlib.Path(r"C:\Program Files (x86)\Windows Kits\10")
    if msvc_root.is_dir() and sdk_root.is_dir():
        msvc_vers = sorted([p for p in msvc_root.iterdir() if p.is_dir()], reverse=True)
        inc_root = sdk_root / "Include"
        lib_root = sdk_root / "Lib"
        sdk_vers = sorted([p for p in inc_root.iterdir() if p.is_dir()], reverse=True) if inc_root.is_dir() else []
        if msvc_vers and sdk_vers:
            mv = msvc_vers[0]
            sv = sdk_vers[0].name
            inc_dirs = [
                str(mv / "include"),
                str(inc_root / sv / "ucrt"),
                str(inc_root / sv / "um"),
                str(inc_root / sv / "shared"),
            ]
            lib_dirs = [
                str(mv / "lib" / "x64"),
                str(lib_root / sv / "ucrt" / "x64"),
                str(lib_root / sv / "um" / "x64"),
            ]
            bin_dir = str(mv / "bin" / "Hostx64" / "x64")
            env["INCLUDE"] = os.pathsep.join(inc_dirs + ([env["INCLUDE"]] if env.get("INCLUDE") else []))
            env["LIB"] = os.pathsep.join(lib_dirs + ([env["LIB"]] if env.get("LIB") else []))
            env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
    return env


class BindgenTest(unittest.TestCase):
    def _run_gen(self, meta_path: pathlib.Path, lang: str, out_path: pathlib.Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [PYTHON, str(GEN_PY), "--meta", str(meta_path), "--lang", lang, "--out", str(out_path)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_selects_only_the_configured_agni(self) -> None:
        with tempfile.TemporaryDirectory(prefix="veyl tool ") as tmp:
            root = pathlib.Path(tmp).resolve()
            suffix = ".exe" if os.name == "nt" else ""
            legacy = root / "legacy"
            legacy.mkdir()
            for name in ("crux", "cruxc", "agnic"):
                (legacy / (name + suffix)).touch(mode=0o755)
            paths = []
            for name in ("default", "configured", "preferred"):
                folder = root / name
                folder.mkdir()
                exe = folder / ("agni" + suffix)
                exe.touch(mode=0o755)
                paths.append(exe)
            default, configured, preferred = paths
            env = {"PATH": os.pathsep.join((str(legacy), str(default.parent))), "PATHEXT": ".EXE",
                   "CRUX_BIN": str(configured), "AGNI_COMPILER": str(configured)}
            for overrides, expected in (
                ({}, default),
                ({"AGNI": str(configured)}, configured),
                ({"AGNI_BIN": str(preferred), "AGNI": str(configured)}, preferred),
                ({"PATH": str(legacy)}, None),
                ({"AGNI_BIN": str(root / "absent"), "AGNI": str(configured)}, None),
            ):
                with self.subTest(overrides=overrides), patch.dict(os.environ, env | overrides, clear=True):
                    if expected is None:
                        with self.assertRaises(FileNotFoundError):
                            agni_executable()
                    else:
                        self.assertEqual(pathlib.Path(agni_executable()), expected)

    def test_retired_language_selector_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "retired.agni"
            result = self._run_gen(META_SAMPLE, "crux", out)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(out.exists())

    def test_validation_rejects_bad_metadata(self) -> None:
        base = json.loads(META_SAMPLE.read_text(encoding="utf-8"))
        bad_cases = [
            {**base, "format": 2},
            {**base, "component": "demo.123bad"},
            {**base, "component": "demo.class"},
            {**base, "interface_hash": "not-a-hash"},
            {**base, "slots": [{"id": 0, "name": "a", "kind": "unknown", "type": "i64"}]},
            {**base, "slots": [{"id": 0, "name": "a", "kind": "state", "type": "vec3"}]},
            {
                **base,
                "slots": [
                    {"id": 0, "name": "a", "kind": "state", "type": "i64"},
                    {"id": 0, "name": "b", "kind": "state", "type": "i64"},
                ],
            },
            {
                **base,
                "slots": [
                    {"id": 0, "name": "dup", "kind": "state", "type": "i64"},
                    {"id": 1, "name": "dup", "kind": "state", "type": "i64"},
                ],
            },
            {**base, "slots": [{"id": 0, "name": "return", "kind": "state", "type": "i64"}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            for idx, payload in enumerate(bad_cases):
                mp = tdir / f"bad_{idx}.json"
                mp.write_text(json.dumps(payload), encoding="utf-8")
                res = self._run_gen(mp, "cpp", tdir / f"bad_{idx}.hpp")
                self.assertNotEqual(res.returncode, 0, f"case {idx} should fail")
                self.assertIn("error:", res.stderr)

    def test_no_c3_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [PYTHON, str(GEN_PY), "--meta", str(META_SAMPLE), "--lang", "c3", "--out", str(pathlib.Path(tmp) / "x.c3")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)

    def test_determinism_lf_and_no_derived_setters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            for lang, ext in (("c", "veyl.h"), ("cpp", "veyl.hpp"), ("agni", "veyl.agni"), ("csharp", "cs")):
                out1 = tdir / f"first.{ext}"
                out2 = tdir / f"second.{ext}"
                r1 = self._run_gen(META_SAMPLE, lang, out1)
                r2 = self._run_gen(META_SAMPLE, lang, out2)
                self.assertEqual(r1.returncode, 0, r1.stderr)
                self.assertEqual(r2.returncode, 0, r2.stderr)
                b1 = out1.read_bytes()
                b2 = out2.read_bytes()
                self.assertEqual(b1, b2, f"non-deterministic output for {lang}")
                self.assertNotIn(b"\r\n", b1, f"CRLF detected in {lang}")
                text = b1.decode("utf-8")
                self.assertNotIn("set_label", text, f"derived slot setter leaked in {lang}")
                self.assertNotIn("Set_label", text, f"derived slot setter leaked in {lang}")

    def test_c11_header_and_generated_compiles_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            gen_h = tdir / "demo_counter.veyl.h"
            r = self._run_gen(META_SAMPLE, "c", gen_h)
            self.assertEqual(r.returncode, 0, r.stderr)

            c_user = tdir / "use_counter.c"
            c_user.write_text(
                '#include "demo_counter.veyl.h"\n'
                "VeylStatus use_demo(const VeylFrameworkApi* fw, VeylBundle bun, VeylWindow win) {\n"
                "    VeylComponent c = 0;\n"
                "    VeylInstance i = 0;\n"
                "    int64_t val = 0;\n"
                "    uint64_t rev = 0;\n"
                "    (void)veyl_demo_counter_find(fw, bun, &c);\n"
                "    (void)veyl_demo_counter_mount(fw, win, c, NULL, &i);\n"
                "    (void)veyl_demo_counter_set_count(fw, i, 5, &rev);\n"
                "    return veyl_demo_counter_get_count(fw, i, &val, &rev);\n"
                "}\n",
                encoding="utf-8",
            )
            for src in (REPO_ROOT / "tests" / "abi" / "veyl_facts.c", c_user):
                res = subprocess.run(
                    [
                        CLANG,
                        "-std=c11",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-I",
                        str(REPO_ROOT / "include"),
                        "-I",
                        str(tdir),
                        "-fsyntax-only",
                        str(src),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res.returncode, 0, f"clang failed for {src}:\n{res.stderr}")

    def test_cpp17_veneer_compiles_and_runs_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            gen_hpp = tdir / "demo_counter.veyl.hpp"
            r = self._run_gen(META_SAMPLE, "cpp", gen_hpp)
            self.assertEqual(r.returncode, 0, r.stderr)

            exe = tdir / "host_cpp_smoke.exe"
            comp = subprocess.run(
                [
                    CLANGXX,
                    "-std=c++17",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(REPO_ROOT / "include"),
                    "-I",
                    str(REPO_ROOT / "bindings" / "cpp"),
                    "-I",
                    str(tdir),
                    str(REPO_ROOT / "tests" / "abi" / "host_cpp_smoke.cpp"),
                    "-o",
                    str(exe),
                ],
                capture_output=True,
                text=True,
                env=_vcvars64_env(),
                check=False,
            )
            self.assertEqual(comp.returncode, 0, f"clang++ failed:\n{comp.stderr}")
            run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, f"smoke binary failed: {run.stderr}")

    def test_agni_veneer_isolated_and_typechecks_with_agni(self) -> None:
        agni_veneer = REPO_ROOT / "bindings" / "agni" / "veyl.agni"
        veneer_src = agni_veneer.read_text(encoding="utf-8")
        # External veneer MUST NEVER import engine internals
        for line in veneer_src.splitlines():
            stripped = line.strip()
            if stripped.startswith("import "):
                self.assertTrue(
                    stripped.startswith("import std::"),
                    f"external Agni veneer must only import std::, got: {stripped}",
                )

        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            (tdir / "veyl.agni").write_text(veneer_src, encoding="utf-8")
            r = self._run_gen(META_SAMPLE, "agni", tdir / "demo_counter.agni")
            self.assertEqual(r.returncode, 0, r.stderr)

            host = tdir / "host_smoke.agni"
            host.write_text(
                "module host_smoke;\n\n"
                "import demo_counter::Counter;\n"
                "import demo_counter::Event;\n"
                "import demo_counter::Slot;\n"
                "import veyl::Api;\n"
                "import veyl::GetApiFn;\n"
                "import veyl::ModeFlags;\n"
                "import veyl::VeylError;\n\n"
                "pub fn smoke(get_api: GetApiFn, bytes: Slice<u8>) fails VeylError {\n"
                "    let api = try Api::discover(get_api);\n"
                "    let app = try api.app_create(null);\n"
                "    let win = try app.window_create(null);\n"
                "    let bun = try app.bundle_load(bytes);\n"
                "    let comp = try Counter::find(&bun);\n"
                "    let counter = try Counter::mount(&win, &comp);\n"
                "    try counter.set_count(10);\n"
                "    let v = try counter.get_count();\n"
                "    let lbl = try counter.get_label();\n"
                "    try counter.set_theme(1, ModeFlags::dark | ModeFlags::high_contrast);\n"
                "    let s_raw = Slot::count.raw();\n"
                "    let e_raw = Event::increment.raw();\n"
                "    discard v + (s_raw as i64) + (e_raw as i64);\n"
                "    discard move lbl;\n"
                "    try (move counter).release();\n"
                "    let one_step = try Counter::mount_from(&win, &bun);\n"
                "    discard move one_step;\n"
                "    return ok();\n"
                "}\n",
                encoding="utf-8",
            )
            chk = subprocess.run(
                [agni_executable(), "check", str(host), "--module-root", str(tdir), "--cache-root", str(tdir / ".cache")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, f"agni check failed:\n{chk.stdout}\n{chk.stderr}")

    def test_csharp_veneer_compiles_with_dotnet_build(self) -> None:
        runtime_cs = REPO_ROOT / "bindings" / "csharp" / "Veyl.cs"
        self.assertTrue(runtime_cs.is_file(), "bindings/csharp/Veyl.cs must exist")
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            (tdir / "Veyl.cs").write_text(runtime_cs.read_text(encoding="utf-8"), encoding="utf-8")
            r = self._run_gen(META_SAMPLE, "csharp", tdir / "DemoCounter.cs")
            self.assertEqual(r.returncode, 0, r.stderr)

            (tdir / "HostSmoke.cs").write_text(
                "using Veyl.Generated;\n"
                "using Veyl.Runtime;\n"
                "public static class HostSmoke\n"
                "{\n"
                "    public static void Use(IVeylHost host, VeylBundle bun, VeylWindow win)\n"
                "    {\n"
                "        var comp = Counter.Find(host, bun);\n"
                "        using var counter = Counter.Mount(host, win, comp);\n"
                "        counter.Set_count(42);\n"
                "        _ = counter.Get_label();\n"
                "        using var oneStep = Counter.Mount(host, win, bun);\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            (tdir / "Smoke.csproj").write_text(
                "<Project Sdk=\"Microsoft.NET.Sdk\">\n"
                "  <PropertyGroup>\n"
                "    <TargetFramework>net10.0</TargetFramework>\n"
                "    <OutputType>Library</OutputType>\n"
                "    <Nullable>enable</Nullable>\n"
                "    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>\n"
                "  </PropertyGroup>\n"
                "</Project>\n",
                encoding="utf-8",
            )
            bld = subprocess.run(
                ["dotnet", "build", str(tdir / "Smoke.csproj"), "--nologo", "-v", "q"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bld.returncode, 0, f"dotnet build failed:\n{bld.stdout}\n{bld.stderr}")


if __name__ == "__main__":
    unittest.main()
