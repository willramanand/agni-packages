"""Exercise content slot contracts through the native UIX project compiler."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_bindgen import REPO_ROOT
from test_event_host import command, compiler


TYPES = """@module demo.types
@record User { id: i64; label: string }
"""
CHILD = """@component demo.Child
@import "./Types.uix" as types
@prop users: list<types.User>
@slot default
@slot header
@slot required row(item: types.User, prefix: string)
<column>
    <slot name="header"><text>Header fallback</text></slot>
    @foreach (user in users; key = user.id) {
        <slot name="row" item={user} prefix="View " />
    }
    <slot><text>Body fallback</text></slot>
</column>
"""
PARENT = """@component demo.Parent
@import "./Types.uix" as types
@import "./Child.uix" as Child
@prop users: list<types.User>
@state suffix = "!"
@state selected: i64 = 0
<column>
    <Child users={users}>
        <fill slot="header"><text>Header</text></fill>
        <fill slot="row" let:item let:prefix>
            <button on:click={selected = item.id}><text>{prefix + item.label + suffix}</text></button>
        </fill>
    </Child>
</column>
"""


class ContentSlotsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.cli = compiler(Path(work.name))

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.put("veyl.json", '{"uiVersion":2,"components":["Parent.uix"]}')
        self.put("Types.uix", TYPES)
        self.put("Child.uix", CHILD)
        self.put("Parent.uix", PARENT)

    def put(self, name, text):
        (self.root / name).write_bytes(text.encode("utf8"))

    def build(self):
        command([self.cli, "build", "veyl.json", "-o", "app.uib", "--meta-dir", "meta"], self.root)
        command([self.cli, "inspect", "app.uib", "--json"], self.root)
        return self.root / "meta"

    def reject(self, message, code="UI3203"):
        run = subprocess.run([self.cli, "check", "veyl.json", "--json"], cwd=self.root,
                             capture_output=True, text=True, encoding="utf8", timeout=30)
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        report = json.loads(run.stdout)
        self.assertFalse(report["ok"])
        errors = [d for d in report["diagnostics"] if d["code"] == code and message in d["message"]]
        self.assertTrue(errors, report)
        return errors[0]

    def test_checked_signature_and_identity(self):
        def contract():
            return json.loads((self.build() / "demo_child.meta.json").read_text(encoding="utf8"))
        meta = contract()
        self.assertEqual(meta["format"], 2)
        self.assertIn("content_slots", meta["features"])
        default, header, row = meta["content_slots"]
        self.assertEqual(default, {"name": "default", "required": False, "params": []})
        self.assertEqual(header["name"], "header")
        self.assertEqual(row, {"name": "row", "required": True, "params": [
            {"name": "item", "type": "demo.types.User", "optional": False},
            {"name": "prefix", "type": "string", "optional": False}]})
        declarations = meta["source"]["declarations"]
        origin = next(d for d in declarations if d["name"] == "demo.Child.row.item")
        self.assertEqual(origin["kind"], "content_parameter")
        self.assertEqual(CHILD.encode()[origin["start"]:origin["end"]], b"item")
        self.put("Child.uix", CHILD.replace("@slot default\n@slot header", "@slot header\n@slot default")
                 .replace("Body fallback", "Styling"))
        self.assertEqual(contract()["interface_hash"], meta["interface_hash"])
        self.put("Child.uix", CHILD.replace("required row", "row"))
        self.assertNotEqual(contract()["interface_hash"], meta["interface_hash"])
        self.put("Child.uix", CHILD.replace("prefix: string", "prefix: string, seq: i64")
                 .replace('prefix="View "', 'prefix="View " seq={user.id}'))
        self.assertNotEqual(contract()["interface_hash"], meta["interface_hash"])

    def test_fill_diagnostics_with_definition(self):
        normal = '<fill slot="header"><text>Header</text></fill>'
        for text, reason in (
            (PARENT.replace(normal, '<fill slot="other"/>'), "no such content slot"),
            (PARENT.replace(normal, normal + normal), "duplicate fill"),
            (PARENT.replace(normal, '<fill slot="default"/><text>Second</text>'), "duplicate fill"),
            (PARENT.replace("let:item", "let:missing"), "undeclared scoped"),
            (PARENT[:PARENT.index('        <fill slot="row"')] + "</Child></column>", "missing required"),
        ):
            with self.subTest(reason=reason):
                self.put("Parent.uix", text)
                issue = self.reject(reason)
                self.assertEqual(Path(issue["path"]).name, "Parent.uix")
                self.assertEqual(Path(issue["related"]["path"]).name, "Child.uix")
                self.assertGreater(issue["related"]["line"], 0)

    def test_parameter_type_and_lexical_scope(self):
        self.put("Child.uix", CHILD.replace("item={user}", "item={user.id}"))
        issue = self.reject("argument type mismatch")
        self.assertEqual(issue["related"]["line"], 6)
        self.put("Child.uix", CHILD.replace('prefix="View "', ""))
        self.reject("missing content slot argument")
        self.put("Child.uix", CHILD)
        self.put("Parent.uix", PARENT.replace("item.label", "user.label"))
        self.reject("unknown identifier", "UI2102")
        self.put("Parent.uix", PARENT.replace("let:item", "let:item let:item"))
        self.reject("shadow")
        self.put("Parent.uix", PARENT.replace("let:item", "").replace("item.label", "suffix"))
        self.reject("unknown identifier", "UI2102")

    def test_legacy_implicit_default(self):
        self.put("Child.uix", "@ui 1\n@component demo.Child\n<column><slot><text>body</text></slot></column>")
        self.put("Parent.uix", '@component demo.Parent\n@import "./Child.uix" as Child\n'
                 '<column><Child>custom</Child><Child/></column>')
        self.build()

    def test_fluent_settings_actions(self):
        for name in ("Card", "Button", "FluentTokens"):
            shutil.copy2(REPO_ROOT / f"design_systems/fluent/{name}.uix", self.root)
        actions = """@component app.Settings
@import "./Button.uix" as Button
@import "./Card.uix" as Card
@state confirm_reset = false
@state valid = true
@event save()
<Card title="Device">
    <row>
        <Button on:press={confirm_reset = true}>Reset</Button>
        <Button appearance="primary" disabled={!valid} on:press={emit save()}>Save</Button>
        <Button label="Undo" />
    </row>
</Card>"""
        self.put("Parent.uix", actions)
        self.build()
        self.put("Parent.uix", actions.replace('appearance="primary"', 'appearance="primary" label="Another"'))
        self.reject("choose a label", "UI3301")


if __name__ == "__main__":
    unittest.main()
