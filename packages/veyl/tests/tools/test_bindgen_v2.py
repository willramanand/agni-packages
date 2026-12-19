"""Native bindgen v2 contracts. All host consumers use the external SDK surface."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import (CLANG, CLANGXX, GEN_PY, REPO_ROOT, META_SAMPLE,
                          _vcvars64_env, agni_executable)


def enum_meta(component="Profile"):
    return {
        "format": 2, "package": "app", "component": "app." + component,
        "interface_hash": "0xf123456789abcdef", "source": {"generator": "veyl"},
        "features": ["enums"], "content_slots": [],
        "types": [{"name": "app.types.Role", "kind": "enum", "members": [
            {"name": "guest", "tag": -2147483648}, {"name": "user", "tag": 1},
            {"name": "editor", "tag": 2147483647}]}],
        "slots": [{"id": 0, "name": "role", "kind": "prop", "type": "app.types.Role",
                   "optional": False, "required": True, "has_default": False,
                   "writable": True, "bindable": False, "bind_policy": 0}],
        "events": [{"id": 0, "name": "chosen", "args": [
            {"name": "role", "type": "app.types.Role", "optional": False}]}],
    }


class V2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("VEYL_CLI"):
            cls.cli = Path(os.environ["VEYL_CLI"]).resolve(strict=True)
            return
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.cli = Path(tmp.name) / ("veyl.exe" if os.name == "nt" else "veyl")
        subprocess.run([agni_executable(), "build", REPO_ROOT / "tools/veyl-cli/main.agni",
                        "--module-root", REPO_ROOT / "src", "--cache-root", Path(tmp.name) / "cache",
                        "-j", "1", "-o", cls.cli], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="veyl bindings ")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.meta = self.out / "contract.meta.json"

    def generate(self, obj, lang, name, *, valid=True, python=False):
        self.meta.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        target = self.out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, "-IB", GEN_PY] if python else [self.cli, "bindgen"]
        proc = subprocess.run([*command, "--meta", self.meta, "--lang", lang, "--out", target],
                              capture_output=True, text=True, env=dict(os.environ, VEYL_CLI=str(self.cli)))
        if valid:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return target.read_bytes()
        self.assertNotEqual(proc.returncode, 0, obj)
        self.assertIn("error:", proc.stderr)
        return proc.stderr

    def test_python_and_native_share_formats(self):
        for data in (META_SAMPLE.read_text(encoding="utf-8"), enum_meta()):
            for lang in ("agni", "csharp", "c", "cpp"):
                with self.subTest(lang=lang):
                    first = self.generate(data, lang, "native/one")
                    second = self.generate(data, lang, "python/one", python=True)
                    self.assertEqual(first, second)
                    self.assertNotIn(b"\r\n", first)
                    for f in (self.out / "native").rglob("*"):
                        if f.is_file():
                            other = self.out / "python" / f.relative_to(self.out / "native")
                            self.assertEqual(f.read_bytes(), other.read_bytes())

    def test_reject_inconsistent_contract_without_clobbering(self):
        sentinel = self.out / "existing.h"
        sentinel.write_bytes(b"previous")
        base = enum_meta()
        cases = []
        for obj, key, value in (
            ([], "interface_hash", 1), ([], "interface_hash", "0x01"),
            ([], "features", ["invented"]), ([], "features", []),
            ([], "features", ["enums", "enums"]), ([], "unknown", True),
            (["slots", 0], "type", "Role"), (["slots", 0], "row", "X"),
            (["slots", 0], "kind", "derived"), (["slots", 0], "has_default", True),
            (["slots", 0], "id", 1), (["slots", 0], "bind_policy", 2),
            (["slots", 0], "optional", 0), (["slots", 0], "writable", "yes"),
            (["events", 0, "args", 0], "type", "wrong.Role"),
            (["types", 0], "name", "Role"), (["types", 0], "members", []),
            (["types", 0, "members", 1], "tag", 2147483648),
            (["types", 0, "members", 1], "tag", -2147483649),
            (["types", 0, "members", 1], "tag", True),
            (["types", 0, "members", 1], "tag", 2147483647),
            (["types", 0, "members", 1], "name", "editor"),
            (["types", 0, "members", 1], "name", "return"),
        ):
            data = copy.deepcopy(base)
            dest = data
            for part in obj:
                dest = dest[part]
            dest[key] = value
            cases.append(data)
        cases.append(json.dumps(base).replace('"format": 2', '"format": 2, "format": 2'))
        cases.append({**base, "types": base["types"] * 2})
        for data in cases:
            with self.subTest(data=data):
                self.generate(data, "c", sentinel.name, valid=False)
                self.assertEqual(sentinel.read_bytes(), b"previous")

    def headers(self, cpp, code, *, conflict=False):
        lang, ext = ("cpp", "hpp") if cpp else ("c", "h")
        self.generate(enum_meta(), lang, "profile." + ext)
        sibling = enum_meta("Dialog")
        if conflict:
            sibling["types"][0]["members"][1]["tag"] = 90
        self.generate(sibling, lang, "dialog." + ext)
        host = self.out / ("main." + lang)
        host.write_text(f'#include "profile.{ext}"\n#include "dialog.{ext}"\n' + code, encoding="utf-8")
        tool = ((CLANGXX if cpp else CLANG) if os.name == "nt" else ("clang++" if cpp else "clang"))
        exe = self.out / ("host.exe" if os.name == "nt" else "host")
        p = subprocess.run([tool, "-std=c++17" if cpp else "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I", REPO_ROOT / "include", "-I", REPO_ROOT / "bindings/cpp", host, "-o", exe],
                           env=_vcvars64_env() if os.name == "nt" else None, text=True, capture_output=True)
        if conflict:
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("Conflicting UIX definition", p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)
            subprocess.run([exe], check=True)

    def test_c_shared_enum(self):
        self.headers(False, r"""
#include <assert.h>
static int64_t live;
static VeylStatus get(VeylInstance h, uint32_t slot, int64_t *v, uint64_t *r) {
    (void)h; (void)slot; (void)r; *v = live; return VEYL_OK;
}
static VeylStatus put(VeylInstance h, uint32_t slot, int64_t v, uint64_t *r) {
    (void)h; (void)slot; (void)r; live = v; return VEYL_OK;
}
int main(void) {
    VeylFrameworkApi fw = {0}; fw.get_i64 = get; fw.set_i64 = put;
    veyl_app_types_Role role = veyl_app_types_Role_user;
    assert(veyl_app_profile_set_role(&fw, 1, veyl_app_types_Role_guest, NULL) == VEYL_OK);
    assert(veyl_app_dialog_get_role(&fw, 1, &role, NULL) == VEYL_OK);
    assert(role == veyl_app_types_Role_guest && live == INT32_MIN);
    assert(veyl_app_profile_set_role(&fw, 1, (veyl_app_types_Role)71, NULL) == VEYL_TYPE_MISMATCH);
    assert(live == INT32_MIN);
    live = INT64_C(4294967297);
    assert(veyl_app_dialog_get_role(&fw, 1, &role, NULL) == VEYL_TYPE_MISMATCH);
    assert(role == veyl_app_types_Role_guest);
    return 0;
}
""")

    def test_cpp_shared_enum(self):
        self.headers(True, r"""
#include <cassert>
static int64_t live;
int main() {
    VeylFrameworkApi fw{};
    fw.get_i64 = [](VeylInstance, uint32_t, int64_t *v, uint64_t*) -> VeylStatus { *v = live; return VEYL_OK; };
    fw.set_i64 = [](VeylInstance, uint32_t, int64_t v, uint64_t*) -> VeylStatus { live = v; return VEYL_OK; };
    veyl::Api api{}; api.fw = &fw;
    app::Profile left(veyl::Instance(api, 0));
    app::Dialog right(veyl::Instance(api, 0));
    assert(left.set_role(app::types::Role::guest));
    assert(right.set_role(left.get_role().value()));
    assert(!left.set_role(static_cast<app::types::Role>(71)));
    assert(live == INT32_MIN);
    live = INT64_C(4294967297);
    assert(right.get_role().status() == VEYL_TYPE_MISMATCH);
}
""")

    def test_c_and_cpp_reject_incompatible_definitions(self):
        for cpp in (False, True):
            self.headers(cpp, "int main(void) { return 0; }\n", conflict=True)

    def test_agni_shared_enum(self):
        self.generate(enum_meta(), "agni", "app_profile.agni")
        self.generate(enum_meta("Dialog"), "agni", "app_dialog.agni")
        shutil.copy(REPO_ROOT / "bindings/agni/veyl.agni", self.out / "veyl.agni")
        src = self.out / "host.agni"
        src.write_text("""module host;
import app_profile::Profile;
import app_dialog::Dialog;
import veyl_types::app::types::role::Role;
import veyl::VeylError;

pub fn transfer(a: &Profile, b: &Dialog) fails VeylError {
    try a.set_role(Role.guest);
    let current = try a.get_role();
    try b.set_role(current);
    return ok();
}
""", encoding="utf-8")
        p = subprocess.run([agni_executable(), "check", src, "--module-root", self.out,
                            "--cache-root", self.out / "cache", "-j", "1"], text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_csharp_shared_enum(self):
        self.generate(enum_meta(), "csharp", "Profile.cs")
        self.generate(enum_meta("Dialog"), "csharp", "Dialog.cs")
        shutil.copy(REPO_ROOT / "bindings/csharp/Veyl.cs", self.out / "Veyl.cs")
        (self.out / "Host.cs").write_text("""using Veyl.Generated;
public static class Host {
    public static void Transfer(Profile a, Dialog b) {
        a.Set_role(app.types.Role.guest);
        b.Set_role(a.Get_role());
    }
}
""", encoding="utf-8")
        csproj = self.out / "Host.csproj"
        csproj.write_text("""<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework><Nullable>enable</Nullable>
    <NuGetAudit>false</NuGetAudit><TreatWarningsAsErrors>true</TreatWarningsAsErrors>
  </PropertyGroup>
</Project>""", encoding="utf-8")
        p = subprocess.run(["dotnet", "build", csproj, "--nologo", "-v", "q", "-m:1"],
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
