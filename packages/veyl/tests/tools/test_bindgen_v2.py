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



def data_meta(component="Profile"):
    doc = enum_meta(component)
    doc["features"] = ["enums", "lists", "models", "optional", "records"]
    doc["events"].append({"id": 1, "name": "reset", "args": []})
    doc["events"].append({"id": 2, "name": "updated", "args": [
        {"name": "previous", "type": "app.types.Role", "optional": True},
        {"name": "label", "type": "string", "optional": False},
    ]})
    doc["types"].insert(0, {"name": "app.types.User", "kind": "record", "fields": [
        {"name": "id", "type": "i64", "optional": False},
        {"name": "label", "type": "string", "optional": True},
        {"name": "role", "type": "app.types.Role", "optional": False},
        {"name": "old_role", "type": "app.types.Role", "optional": True},
        {"name": "active", "type": "bool", "optional": False},
        {"name": "score", "type": "f64", "optional": True},
        {"name": "handle", "type": "string", "optional": False},
    ]})
    for i, (name, ty, optional) in enumerate([
        ("users", "list", False), ("person", "app.types.User", True),
        ("previous", "app.types.Role", True), ("nickname", "string", True),
        ("directory", "model", False), ("all_users", "list", False),
        ("current", "app.types.User", False),
    ], start=1):
        slot = dict(doc["slots"][0], id=i, name=name, type=ty, optional=optional, required=False)
        if ty in ("list", "model"):
            slot.update(row="app.types.User", key={"users": "id", "directory": "handle"}.get(name, ""))
        if name == "current":
            slot.update(kind="derived", writable=False)
        doc["slots"].append(slot)
    return doc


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

    def headers(self, cpp, code, *, conflict=False, factory=enum_meta):
        lang, ext = ("cpp", "hpp") if cpp else ("c", "h")
        self.generate(factory(), lang, "profile." + ext)
        sibling = factory("Dialog")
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

    def test_data_contract(self):
        doc = data_meta()
        doc["features"].insert(0, "content_slots")
        doc["content_slots"] = [{"name": "row", "required": True, "params": [
            {"name": "item", "type": "app.types.User", "optional": False}]}]
        header = self.generate(doc, "cpp", "data.hpp")
        self.assertIn(b"upsert_users", header)
        self.assertNotIn(b"upsert_all_users", header)
        self.assertNotIn(b"set_current", header)
        self.assertIn(b"get_current", header)
        for path, key, bad in [
            (["content_slots", 0], "required", 1),
            (["content_slots", 0, "params", 0], "type", "list"),
            (["types", 0, "fields", 1], "type", "app.types.User"),
            (["slots", 1], "row", "app.types.Role"),
            (["slots", 1], "key", "label"),
            (["slots", 1], "key", "missing"),
            (["slots", 1], "key", "role"),
            (["slots", 2], "type", "app.types.Unknown"),
            (["events", 2, "args", 1], "type", "app.types.User"),
        ]:
            with self.subTest(path=path, key=key, bad=bad):
                invalid = copy.deepcopy(doc)
                obj = invalid
                for part in path:
                    obj = obj[part]
                obj[key] = bad
                self.generate(invalid, "cpp", "data.hpp", valid=False)
                self.assertEqual((self.out / "data.hpp").read_bytes(), header)

    def test_generated_cpp_live(self):
        """Compile each incompatible demo.Parent independently and mount it through the real ABI."""
        from test_event_host import command, import_library, runtime
        dll = runtime(self.out)
        if os.name == "nt":
            tool, build_env = CLANGXX, _vcvars64_env()
            host_env = dict(os.environ, PATH=os.path.join(os.environ["SystemRoot"], "System32"))
            link = [import_library(dll).name]
        else:
            tool, build_env = os.environ.get("CXX", "c++"), None
            host_env = dict(os.environ, PATH="", LD_LIBRARY_PATH="")
            link = ["-L.", "-lveyl", "-Wl,-rpath,$ORIGIN"]
        for case, expected in (("fixed", 42), ("modern", 42), ("roles", 2), ("keyed", 701), ("data", 0)):
            with self.subTest(case=case):
                stage = self.out / case
                shutil.copytree(REPO_ROOT / "tests/data/events" / case, stage)
                shutil.copy2(REPO_ROOT / "tests/abi/host_cpp_generated.cpp", stage)
                shutil.copy2(REPO_ROOT / "bindings/cpp/veyl.hpp", stage)
                shutil.copytree(REPO_ROOT / "include", stage / "include")
                shutil.copy2(dll, stage)
                if os.name == "nt":
                    shutil.copy2(import_library(dll), stage)
                command([self.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], stage)
                command([self.cli, "bindgen", "--meta", "meta/demo_parent.meta.json",
                         "--lang", "cpp", "--out", "parent.hpp"], stage)
                exe = stage / ("typed.exe" if os.name == "nt" else "typed")
                command([tool, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-DVEYL_SHARED", "-Iinclude",
                         f"-DTEST_{case.upper()}", f"-DEXPECTED={expected}", "host_cpp_generated.cpp",
                         *link, "-o", exe.name], stage, build_env)
                command([exe], stage, host_env)

    def test_c_data(self):
        self.headers(False, r"""
#include <assert.h>
static VeylStatus patch(VeylInstance h, uint32_t slot, const VeylPatchDesc *d, uint64_t *rev) {
    (void)h;
    assert(slot == 1 && d->operation == VEYL_PATCH_REMOVE && d->data.field_count == 1);
    assert(d->data.expected_revision == 9 && d->data.interface_hash == VEYL_COMP_APP_PROFILE_HASH);
    assert(d->data.values[0].as.i == 42 && d->key.len == 2);
    *rev = 10; return VEYL_OK;
}
int main(void) {
    VeylDataApi api = {0};
    api.header.major = 1; api.header.minor = 1; api.patch = patch;
    uint64_t rev = 0;
    assert(veyl_app_profile_remove_users(&api, 1, 42, 9, &rev) == VEYL_UNSUPPORTED);
    api.header.struct_size = sizeof(api);
    assert(veyl_app_profile_remove_users(&api, 1, 42, 9, &rev) == VEYL_OK && rev == 10);
    veyl_app_types_User input = {0}, output = {0};
    input.id = 42; input.role = veyl_app_types_Role_user; input.active = 1;
    VeylValue cells[7];
    VeylEvent ev = {0};
    ev.struct_size = sizeof(ev); ev.event_id = 1;
    veyl_app_profile_reset_args reset;
    ev.slot = 1;
    assert(veyl_app_profile_decode_event_reset(&ev, &reset) == VEYL_SCHEMA_MISMATCH);
    ev.slot = UINT32_MAX;
    assert(veyl_app_profile_decode_event_reset(&ev, &reset) == VEYL_OK);
    assert(veyl_app_profile_encode_users(&input, cells, 6) == VEYL_INVALID_ARGUMENT);
    assert(veyl_app_profile_encode_users(&input, cells, 7) == VEYL_OK);
    assert(veyl_app_dialog_decode_users(cells, 7, &output) == VEYL_OK);
    assert(output.id == 42 && !output.has_label && !output.has_old_role && output.active);
    cells[2].as.i = INT64_C(4294967297);
    assert(veyl_app_dialog_decode_users(cells, 7, &output) == VEYL_TYPE_MISMATCH);
    assert(veyl_app_profile_encode_previous(NULL, cells, 1) == VEYL_OK);
    assert(cells[0].type == VEYL_VALUE_NONE);
    return 0;
}
""", factory=data_meta)

    def test_cpp_data(self):
        self.headers(True, r"""
#include <cassert>
int main() {
    VeylDataApi data{};
    data.header.struct_size = sizeof(data); data.header.major = 1; data.header.minor = 1;
    data.set_list = [](VeylInstance, uint32_t slot, const VeylListDesc *d, uint64_t*) -> VeylStatus {
        assert(slot == 1 && d->row_count == 1 && d->field_count == 7);
        assert(d->values[0].as.i == 42 && d->values[1].as.s.len == 3 && d->values[2].as.i == 1);
        assert(d->values[3].type == VEYL_VALUE_NONE && d->values[5].as.f == 0.25);
        return VEYL_OK;
    };
    data.read_range = [](VeylInstance, uint32_t slot, const VeylRangeDesc *d, VeylRangeInfo *info) -> VeylStatus {
        assert(slot == 1 && d->first == 2 && d->row_count == 1 && d->field_count == 7);
        info->present = 1; info->revision = 3; info->total_rows = 4; info->rows = 1;
        info->value_count = 7; info->byte_count = 1;
        if (!d->values) return VEYL_BUFFER_TOO_SMALL;
        assert(d->expected_revision == 3);
        d->bytes[0] = 'a';
        d->values[0].type = VEYL_VALUE_I64; d->values[0].as.i = 42;
        d->values[2].type = VEYL_VALUE_I64; d->values[2].as.i = INT32_MIN;
        d->values[4].type = VEYL_VALUE_BOOL;
        d->values[6].type = VEYL_VALUE_STRING; d->values[6].as.s = {d->bytes, 1};
        return VEYL_OK;
    };
    VeylValue payload[2]{};
    VeylEvent e{};
    e.struct_size = sizeof(e); e.slot = UINT32_MAX; e.event_id = 2; e.arg_count = 2; e.args = payload;
    char borrowed[] = "abc";
    payload[1].type = VEYL_VALUE_STRING; payload[1].as.s = {borrowed, 3};
    auto decoded = app::Profile::decode_event_updated(e);
    borrowed[0] = 'X';
    assert(decoded && !decoded.value().previous && decoded.value().label == "abc");
    e.slot = 2;
    assert(app::Profile::decode_event_updated(e).status() == VEYL_SCHEMA_MISMATCH);
    e.slot = UINT32_MAX; e.arg_count = 1;
    assert(!app::Profile::decode_event_updated(e));
    e.arg_count = 2; payload[0].type = VEYL_VALUE_I64; payload[0].as.i = INT64_C(4294967297);
    assert(app::Profile::decode_event_updated(e).status() == VEYL_TYPE_MISMATCH);
    veyl::Api api{}; api.data = &data;
    app::Profile p(veyl::Instance(api, 0));
    app::types::User u{42, "abc", app::types::Role::user, {}, true, 0.25, "xx"};
    assert(p.set_users({u}));
    u.old_role = static_cast<app::types::Role>(30);
    assert(!p.set_users({u}));
    size_t total = 0;
    auto result = p.read_users(2, 1, &total);
    assert(result && total == 4 && result.value().size() == 1);
    auto& row = result.value()[0];
    assert(row.handle == "a" && !row.label && row.role == app::types::Role::guest);
}
""", factory=data_meta)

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
        self.agni_host(enum_meta, "")

    def test_agni_data(self):
        self.agni_host(data_meta, """
pub fn update(a: &Profile, b: &Dialog) fails VeylError {
    let page = try a.read_users(0, 5, 0);
    let revision = try b.set_users(page.rows.as_slice());
    if (!page.rows.is_empty()) {
        let newer = try b.upsert_users(&page.rows[0], revision);
        let removed = try b.remove_users(page.rows[0].id, newer);
        assert(removed >= newer);
    }
    let (person, r) = try b.get_person(0);
    if let who = &person {
        let next = try b.set_person(who, r);
        let cleared = try b.clear_person(next);
        assert(cleared >= next);
    }
    return ok();
}
""")

    def agni_host(self, factory, extra):
        self.generate(factory(), "agni", "app_profile.agni")
        self.generate(factory("Dialog"), "agni", "app_dialog.agni")
        shutil.copy(REPO_ROOT / "bindings/agni/veyl.agni", self.out / "veyl.agni")
        src = self.out / "host.agni"
        src.write_text("""module host;
import app_profile::Profile;
import app_dialog::Dialog;
import veyl_types::app::types::role::Role;
import veyl::VeylError;

pub fn transfer(a: &Profile, b: &Dialog) fails VeylError {
    try a.set_role(Role::guest);
    let current = try a.get_role();
    try b.set_role(current);
    return ok();
}
""" + extra, encoding="utf-8")
        p = subprocess.run([agni_executable(), "check", src, "--module-root", self.out,
                            "--cache-root", self.out / "cache", "-j", "1"], text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_csharp_shared_enum(self):
        self.csharp_host(enum_meta, "")

    def test_csharp_data(self):
        self.csharp_host(data_meta, """
public static class Update {
    public static void Apply(Profile a, Dialog b) {
        var page = a.Read_users(0, 3);
        ulong revision = b.Set_users(page.Rows);
        if (page.Rows.Length > 0) {
            ulong newer = b.Upsert_users(page.Rows[0], revision);
            b.Remove_users(page.Rows[0].id, newer);
        }
        var person = b.Get_person();
        if (person.Value != null) b.Set_person(person.Value, person.Revision);
        else b.Clear_person(person.Revision);
        b.Set_previous(null);
    }
}
""")

    def csharp_host(self, factory, extra):
        self.generate(factory(), "csharp", "Profile.cs")
        self.generate(factory("Dialog"), "csharp", "Dialog.cs")
        shutil.copy(REPO_ROOT / "bindings/csharp/Veyl.cs", self.out / "Veyl.cs")
        (self.out / "Host.cs").write_text("""using Veyl.Generated;
public static class Host {
    public static void Transfer(Profile a, Dialog b) {
        a.Set_role(app.types.Role.guest);
        b.Set_role(a.Get_role());
    }
}
""" + extra, encoding="utf-8")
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
