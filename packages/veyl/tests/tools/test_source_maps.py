"""Native metadata-2 declaration maps use byte ranges from the original source."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_event_host import compiler


class SourceMapsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.cli = compiler(Path(work.name))

    def setUp(self):
        project = tempfile.TemporaryDirectory(prefix="source π ")
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.file("veyl.json", '{"uiVersion":2,"namespace":"demo","sourceRoot":"src",'
                  '"components":["src/Main.uix"]}')

    def file(self, name, body):
        dest = self.root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body.encode("utf-8"))
        return dest.read_bytes()

    def run_cli(self, *args):
        result = subprocess.run([self.cli, *args], cwd=self.root, capture_output=True,
                                encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def build(self):
        self.run_cli("build", "veyl.json", "-o", "app.uib", "--meta-dir", "meta")
        data = (self.root / "meta/demo_main.meta.json").read_bytes()
        self.assertNotIn(str(self.root).encode(), data)
        obj = json.loads(data)
        if obj["format"] == 2:
            self.assertEqual(obj["source"]["generator"], "veyl")
            for d in obj["source"]["declarations"]:
                self.assertNotIn("/", d["unit"])
                self.assertNotIn("\\", d["unit"])
        return obj

    def assert_sites(self, obj, units):
        self.assertEqual(obj["format"], 2)
        seen = set()
        for d in obj["source"]["declarations"]:
            key = d["kind"], d["name"]
            self.assertNotIn(key, seen)
            seen.add(key)
            text = units[d["unit"]]
            first, last = d["start"], d["end"]
            symbol = d["name"] if d["kind"] == "component" else d["name"].split(".")[-1]
            self.assertEqual(text[first:last].decode("utf-8"), symbol, d)
            self.assertEqual(d["line"], text[:first].count(b"\n") + 1)
            self.assertEqual(d["column"], first - text[:first].rfind(b"\n"))
        return seen

    def test_original_utf8_bytes_and_transitive_types(self):
        types = self.file("src/Types.uix", "\ufeff// π\r\n@module demo.types\r\n"
                          "@enum Role { admin = 20, guest = -7 }\r\n"
                          "@record Entry {\r\n id: i64;\r\n /* ☼ */ label: string?; role: Role\r\n}\r\n"
                          "@record Private { hidden: bool }\r\n")
        main = self.file("src/Main.uix", "\ufeff/* tool */\r\n@component demo.Main\r\n"
                         '@import "./Types.uix" as t\r\n'
                         "@state /* å */ rows: list<t.Entry>\r\n"
                         "@state current: t.Role = .guest\r\n"
                         "@derived enabled = current == .guest\r\n"
                         "@event picked(\r\n  role: t.Role, /* 🌐 */ index: i64)\r\n<text>OK</text>\r\n")
        obj = self.build()
        self.assertEqual(self.assert_sites(obj, {"demo.Main": main, "demo.types": types}), {
            ("component", "demo.Main"), ("slot", "demo.Main.rows"), ("slot", "demo.Main.current"),
            ("slot", "demo.Main.enabled"), ("event", "demo.Main.picked"),
            ("argument", "demo.Main.picked.role"), ("argument", "demo.Main.picked.index"),
            ("enum", "demo.types.Role"), ("member", "demo.types.Role.admin"),
            ("member", "demo.types.Role.guest"), ("record", "demo.types.Entry"),
            ("field", "demo.types.Entry.id"), ("field", "demo.types.Entry.label"),
            ("field", "demo.types.Entry.role"),
        })

    def test_provenance_changes_do_not_change_contract_bundle_or_wrapper(self):
        self.file("src/Types.uix", "@module demo.types\n@enum Role { first = -1, second = 2 }\n")
        main = ('@component demo.Main\n@import "./Types.uix" as t\n'
                '@state role: t.Role = .first\n@event picked(role: t.Role)\n<text>OK</text>\n')
        self.file("src/Main.uix", main)

        def emit():
            obj = self.build()
            self.run_cli("bindgen", "--lang", "cpp", "--meta", "meta/demo_main.meta.json",
                         "--out", "Main.hpp")
            self.assertTrue((self.root / "Main.hpp").is_file())
            wrappers = {p.name: p.read_bytes() for p in self.root.glob("*.hpp")}
            return obj, (self.root / "app.uib").read_bytes(), wrappers

        before, bundle, headers = emit()
        self.file("src/Main.uix", "// moved 🔎\n\n" + main)
        after, new_bundle, new_headers = emit()
        self.assertNotEqual(before.pop("source"), after.pop("source"))
        self.assertEqual(before, after)
        self.assertEqual(bundle, new_bundle)
        self.assertEqual(headers, new_headers)

    def test_inferred_name_and_legacy_metadata(self):
        self.file("src/Main.uix", "@state count: i64? = null\n<text>OK</text>\n")
        declaration = self.build()["source"]["declarations"][0]
        self.assertEqual(declaration, {"kind": "component", "name": "demo.Main", "unit": "demo.Main",
                                       "start": 0, "end": 0, "line": 1, "column": 1})
        self.file("src/Main.uix", "@ui 1\n@component demo.Main\n@state i64 count = 4\n<text>@count</text>\n")
        simple = self.build()
        self.assertEqual(simple["format"], 1)
        self.assertNotIn("source", simple)

    def test_migration_verifies_whole_contract_except_locations(self):
        self.file("veyl.json", '{"components":["src/Main.uix"]}')
        original = self.file("src/Main.uix", "@ui 1\n@component demo.Main\n"
                             "@state string? title = none\n@event picked(i64 index, string label)\n"
                             "<text>OK</text>\n")
        before = self.build()
        self.assert_sites(before, {"demo.Main": original})
        self.run_cli("migrate", "veyl.json", "--to", "2", "--write")
        updated = (self.root / "src/Main.uix").read_bytes()
        after = self.build()
        self.assert_sites(after, {"demo.Main": updated})
        self.assertNotEqual(before.pop("source"), after.pop("source"))
        self.assertEqual(before, after)
        self.run_cli("migrate", "veyl.json", "--to", "2", "--rollback")
        self.assertEqual((self.root / "src/Main.uix").read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
