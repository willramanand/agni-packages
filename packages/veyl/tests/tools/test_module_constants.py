"""Typed module literals through native project import resolution."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_event_host import compiler


class ModuleConstantsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.veyl = compiler(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "src").mkdir()
        (self.root / "veyl.json").write_text(
            '{"uiVersion":2,"namespace":"app","sourceRoot":"src","components":["src/Main.uix"]}',
            encoding="utf-8",
        )

    def file(self, name, text):
        (self.root / "src" / name).write_text(text, encoding="utf-8")

    def invoke(self, *args, status=0):
        result = subprocess.run([self.veyl, *args], cwd=self.root, capture_output=True,
                                encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout

    def reject(self, code):
        report = json.loads(self.invoke("check", "veyl.json", "--json", status=1))
        self.assertFalse(report["ok"])
        self.assertIn(code, {item["code"] for item in report["diagnostics"]}, report)
        return next(d for d in report["diagnostics"] if d["code"] == code)

    def build(self):
        self.invoke("build", "veyl.json", "-o", "app.uib", "--meta-dir", "meta")
        self.assertEqual([f.name for f in (self.root / "meta").glob("*.json")], ["app_main.meta.json"])
        return (self.root / "app.uib").read_bytes()

    def test_selected_and_qualified_constants_are_equivalent(self):
        self.file("types.uix", "@module app.types\n@enum Role { owner = 8, viewer = -10 }\n"
                  "@const limit: i64 = 0x3_2\n@const initial: Role = .owner\n"
                  "@const empty: string? = null\n@const fallback: string? = \"Mañana\"\n")
        self.file("Main.uix", "@component app.Main\n@import app::types::{limit, Role, initial, empty, fallback}\n"
                  "@state count = limit\n@state role: Role = initial\n"
                  "@derived label = empty ?? (fallback ?? \"\")\n<text>{label}</text>\n")
        first = self.build()
        meta = self.root / "meta/app_main.meta.json"
        contract = json.loads(meta.read_bytes())
        main = self.root / "src/Main.uix"
        self.file("Main.uix", main.read_text(encoding="utf-8").replace(
            "limit, Role, initial, empty, fallback", "fallback, empty, initial, Role, limit"))
        self.assertEqual(first, self.build())
        self.file("types.uix", "@module app.types\n@const empty: string? = null\n"
                  "@const fallback: string? = \"Mañana\"\n@const initial: Role = Role.owner\n"
                  "@enum Role { owner = 8, viewer = -10 }\n@const limit: i64 = 50\n")
        self.file("Main.uix", '@component app.Main\n@import "./types.uix" as t\n'
                  "@state count = t.limit\n@state role: t.Role = t.initial\n"
                  "@derived label = t.empty ?? (t.fallback ?? \"\")\n<text>{label}</text>\n")
        self.assertEqual(first, self.build())
        self.file("types.uix", "@module app.types\n@const empty: string? = null\n"
                  "@const fallback: string? = \"Mañana\"\n@const initial: Role = Role.owner\n"
                  "@enum Role { viewer = -10, owner = 8 }\n@const limit: i64 = 50\n")
        self.assertEqual(first, self.build())
        current = json.loads(meta.read_bytes())
        self.assertNotEqual(current.pop("source"), contract.pop("source"))
        self.assertEqual(contract, current)

    def test_imported_nominal_type_and_shadowing(self):
        self.file("roles.uix", "@module app.roles\n@enum Role { user = -1, admin = 4 }\n")
        self.file("types.uix", "@module app.types\n@import app::roles::{Role}\n"
                  "@const initial: Role = Role.admin\n")
        self.file("Main.uix", "@component app.Main\n@import app::types::{initial}\n"
                  "@import app::roles::{Role}\n@state role: Role = initial\n<text>OK</text>\n")
        self.build()
        self.file("Main.uix", "@component app.Main\n@import app::types::{initial}\n"
                  "@enum Other { admin = 4 }\n@state role: Other = initial\n<text>OK</text>\n")
        self.reject("UI2101")
        self.file("Main.uix", "@component app.Main\n@import app::types::{initial}\n"
                  "@state initial = 5\n<text>{initial}</text>\n")
        self.reject("UI2002")
        self.file("Main.uix", "@component app.Main\n@import app::types::{missing}\n<text>OK</text>\n")
        diag = self.reject("UI1020")
        self.assertIn("app.types", diag["message"])
        self.assertIn("missing", diag["message"])
        self.assertTrue(diag["related"]["path"].endswith("types.uix"))

    def test_null_preserves_its_declared_type(self):
        self.file("types.uix", "@module app.types\n@const absent: string? = null\n")
        self.file("Main.uix", "@component app.Main\n@import app::types::{absent}\n"
                  "@state target: i64? = absent\n<text>Test</text>\n")
        self.reject("UI2101")
        self.file("Main.uix", "@component app.Main\n@import app::types::{absent}\n"
                  "@state target = absent\n@derived text = target ?? \"none\"\n<text>{text}</text>\n")
        self.build()

    def test_literal_and_module_restrictions(self):
        self.file("Main.uix", '@component app.Main\n@import "./types.uix" as t\n<text>Test</text>\n')
        for line, code in [
            ("@const missing = 1", "UI2103"),
            ("@const limit: i64 = null", "UI2101"),
            ("@const flag: bool = 1", "UI2101"),
            ("@const role: Role = 1", "UI2101"),
            ("@const flag: bool = run()", "UI2101"),
            ("@const count: i64 = 1 + 2", "UI2101"),
            ("@const missing: Nope = 1", "UI2103"),
            ("@const default_role: Role = .missing", "UI2113"),
            ("@const default_role: Role = Other.user", "UI2113"),
            ("@const Role: string = \"x\"", "UI2002"),
            ("@const x: i64 = 1\n@const x: i64 = 2", "UI2002"),
            ("@const x: i64 = 9223372036854775808", "UI1007"),
            ("@const x: i64 = -9223372036854775809", "UI1007"),
            ("@const x: i64 = 0x_", "UI1007"),
            ("@const x: f64 = 1e9999", "UI1007"),
        ]:
            with self.subTest(decl=line):
                self.file("types.uix", f"@module app.types\n@enum Role {{ user = 1 }}\n{line}\n")
                self.reject(code)
        self.file("Main.uix", "@component app.Main\n@const x: i64 = 1\n<text>Test</text>\n")
        self.reject("UI1002")

    def test_dotted_namespace_and_declared_module_path(self):
        manifest = self.root / "veyl.json"
        manifest.write_text(json.dumps({
            "uiVersion": 2, "namespace": "org.app", "sourceRoot": "src",
            "components": ["src/Main.uix", "src/Definitions.uix"],
        }), encoding="utf-8")
        self.file("Definitions.uix", "@module org.app.types\n@const size: i64 = 6\n")
        self.file("Main.uix", "@component app.Main\n@import org::app::types::{size}\n<text>{size}</text>\n")
        self.build()
        self.file("Definitions.uix", "@module org.other\n@const size: i64 = 6\n")
        self.reject("UI1020")

    def test_explicit_dependency_manifest_and_public_boundary(self):
        package = self.root / "lib"
        package.mkdir()
        (package / "defs.uix").write_text(
            "@module company.widgets.types\n@const size: i64 = 42\n", encoding="utf-8")
        manifest = {"uiVersion": 2, "namespace": "company.widgets", "exports": {"types": "defs.uix"}}
        (package / "sdk.json").write_text(json.dumps(manifest), encoding="utf-8")
        (self.root / "veyl.json").write_text(json.dumps({
            "uiVersion": 2, "namespace": "app", "sourceRoot": "src",
            "packages": {"controls": "lib/sdk.json"}, "components": ["src/Main.uix"],
        }), encoding="utf-8")
        self.file("Main.uix", "@component app.Main\n@import controls::types::{size}\n<text>{size}</text>\n")
        first = self.build()
        self.file("Main.uix", '@component app.Main\n@import "../lib/defs.uix" as t\n<text>{t.size}</text>\n')
        self.assertEqual(first, self.build())
        manifest["exports"] = {}
        (package / "sdk.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.reject("UI1020")

    def test_qualified_field_and_import_edge_locations(self):
        self.file("types.uix", "@module app.types\n@const size: i64 = 6\n")
        self.file("Main.uix", '@component app.Main\n@import "./types.uix" as t\n'
                  '@state n = t.missing\n<text>{n}</text>\n')
        diag = self.reject("UI1020")
        self.assertEqual(diag["line"], 3)
        self.assertIn("app.types", diag["message"])
        self.assertIn("missing", diag["message"])
        self.assertTrue(diag["related"]["path"].endswith("types.uix"))
        self.file("Main.uix", '@component app.Main\n@import "./Cycle.uix" as C\n'
                  '@import "./types.uix" as t\n<text>{t.size}</text>\n')
        self.file("Cycle.uix", '@component app.Cycle\n@import "./Main.uix" as Main\n'
                  '@import "./types.uix" as t\n<text>{t.size}</text>\n')
        error = self.reject("UI2020")
        self.assertEqual(error["line"], 2)
        self.assertIn("Cycle.uix", error["message"])

    def test_extreme_values(self):
        self.file("types.uix", "@module app.types\n@const min_value: i64 = -9223372036854775808\n"
                  "@const max_value: i64 = 0x7FFF_FFFF_FFFF_FFFF\n@const exact: f64 = -1.25e2\n")
        self.file("Main.uix", "@component app.Main\n@import app::types::{min_value, max_value, exact}\n"
                  "@state a = min_value\n@state b = max_value\n@state c = exact\n<text>{c}</text>\n")
        self.build()


if __name__ == "__main__":
    unittest.main()
