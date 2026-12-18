#!/usr/bin/env python3
"""End-to-end test: .uix -> Agni compile_uix -> .uib + .meta.json -> bindgen -> C11 / C++17 / Agni."""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_bindgen import CLANG, CLANGXX, agni_executable, GEN_PY, PYTHON, REPO_ROOT, _vcvars64_env


COUNTER_UIX = """@ui 1
@component demo.Counter
@state i64 count = 0
@derived string label = "Count: " + str(count)
@prop bool enabled = true
@event increment()

<column class="gap-2 p-4">
  <text class="title">@label</text>
  <button on:click="count = count + 1; emit increment()">Add</button>
</column>
<style>
.title { width: 320px; height: 48px; }
</style>
"""


class UixE2ETest(unittest.TestCase):
    def test_uix_compile_to_uib_meta_and_all_host_veneers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            out_uib = (tdir / "demo_counter.uib").as_posix()
            out_meta = (tdir / "demo_counter.meta.json").as_posix()

            # Escape COUNTER_UIX as a single-line Agni string literal
            esc = (
                COUNTER_UIX.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("\n", "\\n")
            )
            driver = tdir / "compile_driver.agni"
            driver.write_text(
                "module uix_e2e_driver;\n\n"
                "import bundle::format::Bundle;\n"
                "import std::fs;\n"
                "import std::io;\n"
                "import std::process;\n"
                "import uix::compiler::compile_uix;\n\n"
                "fn main() {\n"
                f'    let src = "{esc}";\n'
                "    let out = compile_uix(src);\n"
                "    if (!out.ok || out.diags.has_errors) {\n"
                '        discard io::println("compile_uix failed");\n'
                "        process::exit(1);\n"
                "    }\n"
                "    match Bundle.load(out.uib.as_slice()) {\n"
                "        ok(b) => { discard move b; },\n"
                '        err(_) => { discard io::println("Bundle.load failed"); process::exit(2); },\n'
                "    };\n"
                f'    match fs::write_file("{out_uib}", out.uib.as_slice()) {{\n'
                "        ok() => {},\n"
                "        err(_) => { process::exit(3); },\n"
                "    };\n"
                f'    match fs::write_file("{out_meta}", out.meta_json.view().bytes()) {{\n'
                "        ok() => {},\n"
                "        err(_) => { process::exit(4); },\n"
                "    };\n"
                "}\n",
                encoding="utf-8",
            )

            run = subprocess.run(
                [agni_executable(), "run", str(driver), "--module-root", str(REPO_ROOT / "src")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run.returncode, 0, f"agni run failed:\n{run.stdout}\n{run.stderr}")

            uib_bytes = pathlib.Path(out_uib).read_bytes()
            self.assertGreater(len(uib_bytes), 64, "compiled .uib should be non-trivial")

            meta_text = pathlib.Path(out_meta).read_text(encoding="utf-8")
            meta = json.loads(meta_text)
            self.assertEqual(meta["format"], 1)
            self.assertEqual(meta["component"], "demo.Counter")
            self.assertRegex(meta["interface_hash"], r"^0x[0-9a-f]{16}$")
            self.assertEqual([s["name"] for s in meta["slots"]], ["count", "label", "enabled"])
            self.assertEqual([s["kind"] for s in meta["slots"]], ["state", "derived", "prop"])
            self.assertEqual([e["name"] for e in meta["events"]], ["increment"])

            # Run bindgen against compiler-emitted .meta.json for C11, C++17, and Agni
            c_hdr = tdir / "demo_counter.h"
            cpp_hdr = tdir / "demo_counter.hpp"
            cx_ven = tdir / "demo_counter.agni"
            for lang, out_p in [("c", c_hdr), ("cpp", cpp_hdr), ("agni", cx_ven)]:
                gen = subprocess.run(
                    [PYTHON, str(GEN_PY), "--meta", out_meta, "--lang", lang, "--out", str(out_p)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(gen.returncode, 0, f"bindgen {lang} failed:\n{gen.stderr}")
                self.assertNotIn(
                    "set_label",
                    out_p.read_text(encoding="utf-8"),
                    f"derived slot label must be read-only in {lang} veneer",
                )

            # Verify C11 veneer compiles strictly
            c_user = tdir / "check_c.c"
            c_user.write_text('#include "demo_counter.h"\nint use_it(void) { return 0; }\n', encoding="utf-8")
            c_chk = subprocess.run(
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
                    str(c_user),
                ],
                capture_output=True,
                text=True,
                env=_vcvars64_env(),
                check=False,
            )
            self.assertEqual(c_chk.returncode, 0, f"clang C11 failed:\n{c_chk.stderr}")

            # Verify C++17 veneer compiles strictly
            cpp_user = tdir / "check_cpp.cpp"
            cpp_user.write_text('#include "demo_counter.hpp"\nint use_it() { return 0; }\n', encoding="utf-8")
            cpp_chk = subprocess.run(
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
                    "-fsyntax-only",
                    str(cpp_user),
                ],
                capture_output=True,
                text=True,
                env=_vcvars64_env(),
                check=False,
            )
            self.assertEqual(cpp_chk.returncode, 0, f"clang++ C++17 failed:\n{cpp_chk.stderr}")

            # Verify Agni veneer typechecks against standalone bindings/agni/veyl.agni
            (tdir / "veyl.agni").write_text(
                (REPO_ROOT / "bindings" / "agni" / "veyl.agni").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            cx_user = tdir / "check_cx.agni"
            cx_user.write_text(
                "module check_cx;\n\n"
                "import demo_counter::Counter;\n"
                "import veyl::Api;\n\n"
                "pub fn ping(): u32 => 1;\n",
                encoding="utf-8",
            )
            cx_chk = subprocess.run(
                [agni_executable(), "check", str(cx_user), "--module-root", str(tdir), "--cache-root", str(tdir / ".cache")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cx_chk.returncode, 0, f"agni check failed:\n{cx_chk.stdout}\n{cx_chk.stderr}")


if __name__ == "__main__":
    unittest.main()
