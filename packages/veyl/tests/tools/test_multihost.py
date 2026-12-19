#!/usr/bin/env python3
"""Multi-host ABI gate (P2.3): real C11, C++17, Agni external host, host_loop.c, and never-abort check."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from test_bindgen import PYTHON, _vcvars64_env, agni_executable

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
GEN_PY = REPO_ROOT / "tools" / "bindgen" / "gen.py"
META_SAMPLE = REPO_ROOT / "tests" / "data" / "bindgen" / "demo_counter.meta.json"
CLANG = r"C:\Program Files\LLVM\bin\clang.exe"
CLANGXX = r"C:\Program Files\LLVM\bin\clang++.exe"
SYS_LIBS = ["-lkernel32", "-ladvapi32", "-lbcrypt", "-lws2_32", "-luserenv", "-lntdll", "-lsynchronization", "-ldbghelp"]


class MultiHostGateTest(unittest.TestCase):
    _tmpdir: tempfile.TemporaryDirectory[str]
    _work: pathlib.Path
    _obj_dir: pathlib.Path
    _gen_dir: pathlib.Path
    _uib_path: pathlib.Path
    _engine_objs: list[str]
    _env: dict[str, str]

    @classmethod
    def setUpClass(cls) -> None:
        cls._agni = agni_executable()
        # An installed Agni binary may use development runtime artifacts
        # from a separate, matching toolchain build.
        runtime = pathlib.Path(os.environ.get(
            "VEYL_TEST_AGNI_RUNTIME", pathlib.Path(cls._agni).resolve().parent / "generated" / "runtime"
        ))
        cls._panic_obj = str(runtime / "panic-O0.o")
        cls._builtins = str(runtime / "builtins.a")
        for artifact in (cls._panic_obj, cls._builtins):
            if not pathlib.Path(artifact).is_file():
                raise FileNotFoundError(f"Multihost tests require an Agni development build. Missing {artifact}")
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._work = pathlib.Path(cls._tmpdir.name)
        cls._obj_dir = cls._work / "eng_obj"
        cls._gen_dir = cls._work / "gen"
        cls._obj_dir.mkdir()
        cls._gen_dir.mkdir()
        cls._env = _vcvars64_env()

        # 1. Build real Veyl engine objects once with C entry shim calling veyl_host_entry()
        shim = cls._work / "veyl_host_shim.agni"
        shim.write_text(
            "module veyl_host_shim;\n\n"
            "import abi::runtime::veyl_get_api;\n\n"
            "extern C fn veyl_host_entry(): i32;\n\n"
            "fn main(): i32 {\n"
            "    if (false) {\n"
            "        unsafe { discard veyl_get_api(0, 0, 0, null); }\n"
            "    }\n"
            "    unsafe { return veyl_host_entry(); }\n"
            "}\n",
            encoding="utf-8",
        )
        build_eng = subprocess.run(
            [
                cls._agni,
                "build",
                str(shim),
                "--module-root",
                str(REPO_ROOT / "src"),
                "--cache-root",
                str(cls._work / ".cache_eng"),
                "--emit-obj",
                "-o",
                str(cls._obj_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if build_eng.returncode != 0:
            raise RuntimeError(f"agni engine emit-obj failed:\n{build_eng.stdout}\n{build_eng.stderr}")
        cls._engine_objs = sorted(str(p) for p in cls._obj_dir.glob("*.o"))
        if not cls._engine_objs:
            raise RuntimeError("no engine .o files emitted")

        # 3. Generate real validated demo_counter.uib using BundleWriter
        cls._uib_path = cls._work / "demo_counter.uib"
        uib_emit = cls._work / "emit_uib.agni"
        uib_str = str(cls._uib_path).replace("\\", "/")
        uib_emit.write_text(
            "module emit_uib;\n\n"
            "import bundle::format::BIND_TEXT;\n"
            "import bundle::format::BindRec;\n"
            "import bundle::format::Bundle;\n"
            "import bundle::format::CAP_THEM_MODES;\n"
            "import bundle::format::CODE_EXPR;\n"
            "import bundle::format::CompRec;\n"
            "import bundle::format::ELEM_BOX;\n"
            "import bundle::format::ELEM_TEXT;\n"
            "import bundle::format::EventRec;\n"
            "import bundle::format::NONE_U32;\n"
            "import bundle::format::OP_CAT;\n"
            "import bundle::format::OP_PUSH_S;\n"
            "import bundle::format::OP_RET;\n"
            "import bundle::format::OP_SLOT;\n"
            "import bundle::format::OP_STR_I;\n"
            "import bundle::format::PROP_BG_COLOR;\n"
            "import bundle::format::PROP_HEIGHT;\n"
            "import bundle::format::PROP_WIDTH;\n"
            "import bundle::format::SITE_ELEM;\n"
            "import bundle::format::SITE_TEXT;\n"
            "import bundle::format::SLOT_DERIVED;\n"
            "import bundle::format::SLOT_PROP;\n"
            "import bundle::format::SLOT_STATE;\n"
            "import bundle::format::SiteRec;\n"
            "import bundle::format::SlotRec;\n"
            "import bundle::format::StyleOp;\n"
            "import bundle::format::StyleProg;\n"
            "import bundle::format::TVAL_COLOR_RGBA;\n"
            "import bundle::format::TYPE_BOOL;\n"
            "import bundle::format::TYPE_F64;\n"
            "import bundle::format::TYPE_I64;\n"
            "import bundle::format::TYPE_STRING;\n"
            "import bundle::format::ThemeDef;\n"
            "import bundle::format::ThemeVal;\n"
            "import bundle::format::TokenDecl;\n"
            "import bundle::format::VKIND_LIT;\n"
            "import bundle::format::VKIND_TOKEN;\n"
            "import bundle::format::type_word;\n"
            "import bundle::writer::BundleWriter;\n"
            "import bundle::writer::CodeBuilder;\n"
            "import std::fs::File;\n"
            "import std::io::println;\n"
            "import std::io::write_all;\n"
            "import std::memory;\n\n"
            "fn main(): i32 {\n"
            "    var w = BundleWriter.new();\n"
            '    let qn = w.intern_str("demo.Counter");\n'
            '    let s_count = w.intern_str("count");\n'
            '    let s_label = w.intern_str("label");\n'
            '    let s_enabled = w.intern_str("enabled");\n'
            '    let s_ratio = w.intern_str("ratio");\n'
            '    let s_inc = w.intern_str("increment");\n'
            '    let s_prefix = w.intern_str("Count: ");\n'
            '    let s_tok = w.intern_str("bg");\n'
            '    let s_t0 = w.intern_str("Light");\n'
            '    let s_t1 = w.intern_str("Dark");\n'
            "    let tw_i = type_word(TYPE_I64, 0, false);\n"
            "    let tw_s = type_word(TYPE_STRING, 0, false);\n"
            "    let tw_b = type_word(TYPE_BOOL, 0, false);\n"
            "    let tw_f = type_word(TYPE_F64, 0, false);\n"
            "    w.tokens.push(TokenDecl { name: s_tok, type_word: tw_i, flags: 0 });\n"
            "    w.themes.push(ThemeDef { name: s_t0, value_first: 0, flags: 0 });\n"
            "    for (var m: u32 = 0; m < CAP_THEM_MODES; m += 1) {\n"
            "        w.tvals.push(ThemeVal { vtype: TVAL_COLOR_RGBA, unit: 0, n: 0, a: 0xFFFF_FFFF, b: 0, c: 0 });\n"
            "    }\n"
            "    w.themes.push(ThemeDef { name: s_t1, value_first: CAP_THEM_MODES, flags: 0 });\n"
            "    for (var m: u32 = 0; m < CAP_THEM_MODES; m += 1) {\n"
            "        w.tvals.push(ThemeVal { vtype: TVAL_COLOR_RGBA, unit: 0, n: 0, a: 0x2222_33FF, b: 0, c: 0 });\n"
            "    }\n"
            "    w.style_ops.push(StyleOp { prop: PROP_WIDTH, vkind: VKIND_LIT, unit: 0, value: memory::bitcast<u32>(320.0 as f32) });\n"
            "    w.style_ops.push(StyleOp { prop: PROP_HEIGHT, vkind: VKIND_LIT, unit: 0, value: memory::bitcast<u32>(200.0 as f32) });\n"
            "    w.style_ops.push(StyleOp { prop: PROP_BG_COLOR, vkind: VKIND_TOKEN, unit: 0, value: 0 });\n"
            "    w.style_progs.push(StyleProg { base_op_first: 0, base_op_count: 3, entry_count: 0, entry_first: 0, cond_first: 0, cond_count: 0, trans_count: 0, trans_first: 0 });\n"
            "    var cb = CodeBuilder.new();\n"
            "    cb.op_u32(OP_PUSH_S, s_prefix, 0, 1);\n"
            "    cb.op_u16(OP_SLOT, 0, 0, 1);\n"
            "    cb.op0(OP_STR_I, 1, 1);\n"
            "    cb.op0(OP_CAT, 2, 1);\n"
            "    cb.op0(OP_RET, 1, 0);\n"
            "    let cid = w.add_code(0, CODE_EXPR, 0, tw_s, NONE_U32, &mut cb);\n"
            "    var cb_b = CodeBuilder.new();\n"
            "    cb_b.op_u16(OP_SLOT, 1, 0, 1);\n"
            "    cb_b.op0(OP_RET, 1, 0);\n"
            "    let cbid = w.add_code(0, CODE_EXPR, 0, tw_s, NONE_U32, &mut cb_b);\n"
            "    let d0 = w.add_i64(0) as u32;\n"
            "    let df = w.add_f64(1.0) as u32;\n"
            "    w.slots.push(SlotRec { name: s_count, kind: SLOT_STATE, bind_policy: 0, mode: 0, pad: 0, type_word: tw_i, default_ref: d0, key_field: 0, derived_code: NONE_U32 });\n"
            "    w.slots.push(SlotRec { name: s_label, kind: SLOT_DERIVED, bind_policy: 0, mode: 0, pad: 0, type_word: tw_s, default_ref: 0, key_field: 0, derived_code: cid });\n"
            "    w.slots.push(SlotRec { name: s_enabled, kind: SLOT_PROP, bind_policy: 0, mode: 0, pad: 0, type_word: tw_b, default_ref: 1, key_field: 0, derived_code: NONE_U32 });\n"
            "    w.slots.push(SlotRec { name: s_ratio, kind: SLOT_STATE, bind_policy: 0, mode: 0, pad: 0, type_word: tw_f, default_ref: df, key_field: 0, derived_code: NONE_U32 });\n"
            "    w.events.push(EventRec { name: s_inc, arg_first: 0, arg_count: 0 });\n"
            "    w.sites.push(SiteRec { kind: SITE_ELEM, flags: 0, elem: ELEM_BOX, parent: NONE_U32, end: 2, ref_idx: 0, aux: 0, style: 0, a11y: NONE_U32, text: 0, site_key: 0xD001 });\n"
            "    w.sites.push(SiteRec { kind: SITE_TEXT, flags: 0, elem: ELEM_TEXT, parent: 0, end: 2, ref_idx: 0, aux: 0, style: NONE_U32, a11y: NONE_U32, text: 0, site_key: 0xD002 });\n"
            "    w.binds.push(BindRec { target_kind: BIND_TEXT, scope: 0, prop: 0, site: 1, code: cbid, extra: 0 });\n"
            "    w.comps.push(CompRec {\n"
            "        qname: qn, lang_major: 1, lang_minor: 0, interface_hash: 0,\n"
            "        slot_first: 0, slot_count: 4, event_first: 0, event_count: 1,\n"
            "        cslt_first: 0, cslt_count: 0, site_first: 0, site_count: 2,\n"
            "        code_first: 0, code_count: 2, toggle_n: 0, flags: 0,\n"
            "    });\n"
            "    let data = w.build();\n"
            "    match Bundle.load(data.as_slice()) {\n"
            "        ok(_) => {},\n"
            "        err(_) => { return 9; },\n"
            "    }\n"
            "    let ih = w.comps[0].interface_hash;\n"
            '    discard println($"HASH={ih}");\n'
            f'    match File.create("{uib_str}") {{\n'
            "        ok(f) => {\n"
            "            var fh = move f;\n"
            "            match write_all(&mut fh, data.as_slice()) {\n"
            "                ok() => { return 0; },\n"
            "                err(_) => { return 2; },\n"
            "            }\n"
            "        },\n"
            "        err(_) => { return 1; },\n"
            "    }\n"
            "    return 0;\n"
            "}\n",
            encoding="utf-8",
        )
        run_uib = subprocess.run(
            [
                cls._agni,
                "run",
                str(uib_emit),
                "--module-root",
                str(REPO_ROOT / "src"),
                "--cache-root",
                str(cls._work / ".cache_uib"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if run_uib.returncode != 0 or not cls._uib_path.is_file():
            raise RuntimeError(f"failed emitting demo_counter.uib:\n{run_uib.stdout}\n{run_uib.stderr}")
        m = re.search(r"HASH=(\d+)", run_uib.stdout)
        if not m:
            raise RuntimeError(f"missing HASH in emit_uib stdout: {run_uib.stdout!r}")
        real_hash = int(m.group(1))
        meta_obj = json.loads(META_SAMPLE.read_text(encoding="utf-8"))
        meta_obj["interface_hash"] = f"0x{real_hash:016x}"
        real_meta = cls._work / "demo_counter.real.meta.json"
        real_meta.write_text(json.dumps(meta_obj), encoding="utf-8")

        # 3. Emit C11, C++17, Agni veneers matching real demo_counter.uib hash
        for lang, ext in (("c", "demo_counter.veyl.h"), ("cpp", "demo_counter.veyl.hpp"), ("agni", "demo_counter.agni")):
            r = subprocess.run(
                [PYTHON, str(GEN_PY), "--meta", str(real_meta), "--lang", lang, "--out", str(cls._gen_dir / ext)],
                capture_output=True,
                text=True,
                check=False,
            )
            if r.returncode != 0:
                raise RuntimeError(f"bindgen failed for {lang}: {r.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_never_abort_deny_panic_from(self) -> None:
        res = subprocess.run(
            [
                self._agni,
                "check",
                str(REPO_ROOT / "src" / "abi" / "runtime.agni"),
                "--module-root",
                str(REPO_ROOT / "src"),
                "--cache-root",
                str(self._work / ".cache_nopanic"),
                "--unsafe-checks=off",
                "--deny-panic-from=veyl_get_api",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"--deny-panic-from failed:\n{res.stdout}\n{res.stderr}")

    def test_real_c11_host_counter(self) -> None:
        exe = self._work / "host_c_counter.exe"
        comp = subprocess.run(
            [
                CLANG,
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-D_CRT_SECURE_NO_WARNINGS",
                "-I",
                str(REPO_ROOT / "include"),
                "-I",
                str(self._gen_dir),
                str(REPO_ROOT / "tests" / "abi" / "host_c_counter.c"),
                *self._engine_objs,
                self._panic_obj,
                self._builtins,
                *SYS_LIBS,
                "-o",
                str(exe),
            ],
            capture_output=True,
            text=True,
            env=self._env,
            check=False,
        )
        self.assertEqual(comp.returncode, 0, f"C11 link failed:\n{comp.stderr}")
        env = dict(self._env, VEYL_TEST_UIB=str(self._uib_path))
        run = subprocess.run([str(exe)], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(run.returncode, 0, f"host_c_counter failed:\n{run.stderr}")

    def test_real_cpp17_host_counter(self) -> None:
        exe = self._work / "host_cpp_counter.exe"
        comp = subprocess.run(
            [
                CLANGXX,
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-D_CRT_SECURE_NO_WARNINGS",
                "-I",
                str(REPO_ROOT / "include"),
                "-I",
                str(REPO_ROOT / "bindings" / "cpp"),
                "-I",
                str(self._gen_dir),
                str(REPO_ROOT / "tests" / "abi" / "host_cpp_counter.cpp"),
                *self._engine_objs,
                self._panic_obj,
                self._builtins,
                *SYS_LIBS,
                "-o",
                str(exe),
            ],
            capture_output=True,
            text=True,
            env=self._env,
            check=False,
        )
        self.assertEqual(comp.returncode, 0, f"C++17 link failed:\n{comp.stderr}")
        env = dict(self._env, VEYL_TEST_UIB=str(self._uib_path))
        run = subprocess.run([str(exe)], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(run.returncode, 0, f"host_cpp_counter failed:\n{run.stderr}")

    def test_real_host_loop_wait_source(self) -> None:
        exe = self._work / "host_loop.exe"
        comp = subprocess.run(
            [
                CLANG,
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                str(REPO_ROOT / "include"),
                str(REPO_ROOT / "tests" / "abi" / "host_loop.c"),
                *self._engine_objs,
                self._panic_obj,
                self._builtins,
                *SYS_LIBS,
                "-o",
                str(exe),
            ],
            capture_output=True,
            text=True,
            env=self._env,
            check=False,
        )
        self.assertEqual(comp.returncode, 0, f"host_loop link failed:\n{comp.stderr}")
        run = subprocess.run([str(exe)], capture_output=True, text=True, env=self._env, check=False)
        self.assertEqual(run.returncode, 0, f"host_loop failed:\n{run.stderr}")

    def test_real_agni_external_host_counter(self) -> None:
        host_mod_dir = self._work / "agni_host_mod"
        host_obj_dir = self._work / "agni_host_obj"
        host_mod_dir.mkdir(exist_ok=True)
        host_obj_dir.mkdir(exist_ok=True)
        shutil.copyfile(REPO_ROOT / "bindings" / "agni" / "veyl.agni", host_mod_dir / "veyl.agni")
        shutil.copyfile(self._gen_dir / "demo_counter.agni", host_mod_dir / "demo_counter.agni")

        uib_str = str(self._uib_path).replace("\\", "/")
        host_cx = host_mod_dir / "agni_host_entry.agni"
        host_cx.write_text(
            "module agni_host_entry;\n\n"
            "import demo_counter::Counter;\n"
            "import demo_counter::Slot;\n"
            "import veyl::Api;\n"
            "import veyl::ApiKind;\n"
            "import veyl::ModeFlags;\n"
            "import veyl::VeylError;\n"
            "import veyl::VeylStatus;\n"
            "import std::collection::ArrayList;\n"
            "import std::fs::File;\n"
            "import std::io::read_to_end;\n\n"
            "extern C fn veyl_get_api(api: ApiKind, major: u32, caller_size: u32, out: (((const void*)?)*)?): VeylStatus;\n\n"
            "pub export C fn veyl_host_entry(): i32 {\n"
            "    var bytes = ArrayList<u8>.new();\n"
            f'    match File.open("{uib_str}") {{\n'
            "        ok(f) => {\n"
            "            var fh = move f;\n"
            "            match read_to_end(&mut fh, &mut bytes) {\n"
            "                ok(_) => {},\n"
            "                err(_) => { return 2; },\n"
            "            }\n"
            "        },\n"
            "        err(_) => { return 1; },\n"
            "    }\n"
            "    let r = run_counter(bytes.as_slice());\n"
            "    if (match &r { ok() => false, err(_) => true, }) {\n"
            "        return 3;\n"
            "    }\n"
            "    return 0;\n"
            "}\n\n"
            "fn run_counter(uib: Slice<u8>) fails VeylError {\n"
            "    let api = try Api.discover(veyl_get_api);\n"
            "    let app = try api.app_create(null);\n"
            "    let win = try app.window_create(null);\n"
            "    let bun = try app.bundle_load(uib);\n"
            "    let counter = try Counter.mount_from(&win, &bun);\n"
            "    try counter.set_count(88);\n"
            "    let lbl = try counter.get_label();\n"
            '    assert(lbl == "Count: 88", "agni external host derived label");\n'
            "    assert(Slot.count.raw() == 0, \"Slot enum id == 0\");\n"
            "    try counter.set_theme(1, ModeFlags.dark);\n"
            "    return ok();\n"
            "}\n",
            encoding="utf-8",
        )
        # Emit object for external Agni host (also needs a dummy main in source for agni build, stripped via cgu-only link, or omit main? agni build requires fn main; emit cgu objs!)
        host_with_main = host_mod_dir / "agni_host_bin.agni"
        host_with_main.write_text(
            "module agni_host_bin;\n\n"
            "import agni_host_entry::veyl_host_entry;\n\n"
            "fn main(): i32 { return veyl_host_entry(); }\n",
            encoding="utf-8",
        )
        build_h = subprocess.run(
            [
                self._agni,
                "build",
                str(host_with_main),
                "--module-root",
                str(host_mod_dir),
                "--cache-root",
                str(self._work / ".cache_agni_host"),
                "--emit-obj",
                "-o",
                str(host_obj_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(build_h.returncode, 0, f"agni host emit-obj failed:\n{build_h.stdout}\n{build_h.stderr}")
        host_objs = sorted(str(p) for p in host_obj_dir.glob("*.o"))
        exe = self._work / "host_agni_counter.exe"
        link_cmd = [
            CLANG,
            *host_objs,
            *self._engine_objs,
            self._panic_obj,
            self._builtins,
            *SYS_LIBS,
            "-Wl,/FORCE:MULTIPLE",
            "-o",
            str(exe),
        ]
        comp = subprocess.run(link_cmd, capture_output=True, text=True, env=self._env, check=False)
        self.assertEqual(comp.returncode, 0, f"agni host link failed:\n{comp.stderr}")
        run = subprocess.run([str(exe)], capture_output=True, text=True, env=self._env, check=False)
        self.assertEqual(run.returncode, 0, f"host_agni_counter failed:\n{run.stderr}")


if __name__ == "__main__":
    unittest.main()
