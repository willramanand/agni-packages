"""Agni-owned model export and a real generated consumer using the Data 1.1 ABI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import REPO_ROOT, agni_executable
from test_event_host import command, compiler, runtime


MODEL = """module app::types;
import std::string::String;

pub enum UserRole: i32 impl Copy {
    viewer = 0,
    editor = 1,
    administrator = 2,
}

pub struct User {
    pub id: i64;
    pub name: String;
    pub email: String?;
    pub role: UserRole;
    private_note: String;
    pub(pkg) local_note: String;
}

pub fn user(email: String?): User {
    return User {
        id: 8, name: String.from("Rae"), email: move email, role: .editor,
        private_note: String.new(), local_note: String.new()
    };
}
"""

SELECTOR = '''source = "src/app/types.agni"
module = "app.types"
generated = "ui"
enums = ["app::types::UserRole"]

[records]
"app::types::User" = ["id", "name", "email", "role"]
'''

COMPONENT = '''@ui 2
@component app.UserCard
@import app::types::{User, UserRole}
@prop user: User
@prop users: list<User>
@state role: UserRole = UserRole.viewer
<column>
    <text>{user.name}</text>
    <text>{user.email ?? "No email"}</text>
    @foreach (row in users; key = row.id) {
        <text>{row.name}</text>
    }
</column>
'''


class Models(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="agni models ")
        cls.addClassCleanup(temp.cleanup)
        work = Path(temp.name)
        cls.cli = compiler(work)
        cls.dll = runtime(work)
        cls.agni = agni_executable()

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="native user ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        src = self.work / "src" / "app"
        src.mkdir(parents=True)
        (src / "types.agni").write_text(MODEL, encoding="utf-8")
        (self.work / "models.toml").write_text(SELECTOR, encoding="utf-8")
        (self.work / "UserCard.uix").write_text(COMPONENT, encoding="utf-8")
        command([self.agni, "check", "src/app/types.agni", "--module-root", "src", "-j", "1",
                 "--veyl-export", "models.toml", "--veyl-out", "export"], self.work)
        self.map = self.work / "export/types.origin.json"
        self.build = [self.cli, "build", "UserCard.uix", "-o", "user.uib", "--bindings-dir", "ui",
                      "--types", self.work / "export/types.uix", "--lang", "agni", "--meta", "card.json",
                      "--inputs", "files.json"]
        self.bindgen = [self.cli, "bindgen", "--meta", "card.json", "--lang", "agni",
                        "--out", "regen/app_user_card.agni"]

    def test_native_round_trip(self):
        command([*self.build, "--origins", self.map], self.work)
        inputs = json.loads((self.work / "files.json").read_bytes())["inputs"]
        self.assertIn(self.map, {Path(p) for p in inputs})
        ui = self.work / "ui"
        command([*self.bindgen, "--origins", self.map], self.work)
        for path in ui.rglob("*.agni"):
            other = self.work / "regen" / path.relative_to(ui)
            self.assertEqual(path.read_bytes(), other.read_bytes())
        record = (ui / "veyl_types/app/types/user.agni").read_text()
        self.assertIn("pub import veyl_host::app::types::User;", record)
        self.assertIn("pub struct UserProjection", record)
        self.assertNotIn("pub struct User {", record)
        self.assertNotIn("private_note", record)
        self.assertIn("pub import veyl_host::app::types::UserRole;",
                      (ui / "veyl_types/app/types/user_role.agni").read_text())
        shutil.copy2(REPO_ROOT / "bindings/agni/veyl.agni", ui)
        shutil.copy2(REPO_ROOT / "tests/abi/generated/model_host.agni", self.work / "src/main.agni")
        # The generated module references the checked host, with no second model definition.
        (self.work / "source.toml").write_text(f'''schema_version = 2
entry_package = "app"
[[packages]]
id = "app"
root = "{self.work.as_posix()}"
entry = "src/main.agni"
dependencies = {{ ui = "ui" }}
[[packages]]
id = "ui"
root = "{ui.as_posix()}"
source_root = "."
dependencies = {{ veyl_host = "app" }}
''', encoding="utf-8")
        exe = self.work / ("consumer.exe" if os.name == "nt" else "consumer")
        command([self.agni, "build", "src/main.agni", "--source-plan", "source.toml",
                 "-j", "1", "-o", exe], self.work)
        command([exe, self.dll], self.work)

    def test_fully_projected_record_keeps_native_getter(self):
        src = self.work / "src/app/types.agni"
        src.write_text(MODEL.split("    private_note:")[0] + "}\n", encoding="utf-8")
        command([self.agni, "check", src, "--module-root", "src", "-j", "1",
                 "--veyl-export", "models.toml", "--veyl-out", "export"], self.work)
        command([*self.build, "--origins", self.map], self.work)
        meta = (self.work / "ui/veyl_types/app/types/user.agni").read_text()
        self.assertIn("pub import veyl_host::app::types::User;", meta)
        self.assertNotIn("struct", meta)
        wrapper = (self.work / "ui/app_user_card.agni").read_text()
        self.assertNotIn("UserProjection", wrapper)
        self.assertIn("return ok(User {", wrapper)

    def test_standalone_and_stale_origins(self):
        command(self.build, self.work)
        record = (self.work / "ui/veyl_types/app/types/user.agni").read_text()
        self.assertIn("pub struct User {", record)
        for name, field, change in [("User.email", "optional", False), ("User.name", "type", "i64"),
                                    ("UserRole.viewer", "tag", 5), ("User", "native", "a;::User")]:
            origins = json.loads(self.map.read_bytes())
            item = next(x for x in origins["declarations"] if x["id"] == "app.types." + name)
            item[field] = change
            bad = self.work / "mismatch.json"
            bad.write_text(json.dumps(origins), encoding="utf-8")
            p = subprocess.run([*self.bindgen, "--origins", bad], cwd=self.work,
                               capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 0, p)
            self.assertIn("error:", p.stderr)
            self.assertFalse((self.work / "regen/app_user_card.agni").exists())
        original = self.map.read_bytes()
        conflict = subprocess.run([*self.bindgen[:-1], "export/types.origin.json", "--origins",
                                   "export/types.origin.json"], cwd=self.work, capture_output=True, timeout=60)
        self.assertNotEqual(conflict.returncode, 0)
        self.assertEqual(self.map.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
