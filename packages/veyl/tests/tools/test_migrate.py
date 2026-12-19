"""Syntax migration through the real CLI. Set VEYL_CLI to reuse a build."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_bindgen import REPO_ROOT
from test_event_host import compiler


PARENT = """/* @ui 1 */
@component demo.Parent
@import "./Leaf.uix" as Alias
@state string query = "test {id} @foo"
@state /*x*/ i64 /*y*/ hits = 0
@derived bool busy = hits > 0
@event chosen(i64 id, string label)
<column>
    @* literal {!!} @name *@
    <Alias count="4" label="004" enabled="false" ratio="1"/>
    <text-input @bind:value="query" aria-label="Query"/>
    <button class:active="@busy" disabled="@busy" on:click="hits = hits + 1; emit chosen(hits, query)">Go</button>
    <text>Ã‰tÃ©: {x} Ã¼@@example.org @query @(hits + 1) @@if</text>
</column>
<style>
.active { background-color: #3366ffff; }
</style>
"""
LEAF = """@ui 1
@component demo.Leaf
@prop i64 count
@prop string label
@prop f64 ratio
@prop bool enabled
<text>@label</text>
"""
MANIFEST = b'{"nested":{"uiVersion": 1},"uiVersion" : 1, "components":["Parent.uix", "Leaf.uix"]}\n'


def snapshot(root: Path) -> dict[Path, bytes | None]:
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class MigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.exe = compiler(Path(work.name))

    def setUp(self):
        case = tempfile.TemporaryDirectory()
        self.addCleanup(case.cleanup)
        self.root = Path(case.name) / "migration case"
        self.root.mkdir()
        self.manifest = self.root / "veyl.json"
        self.parent = self.root / "Parent.uix"
        self.leaf = self.root / "Leaf.uix"
        self.journal = self.root / ".veyl-migration/rollback.json"
        self.manifest.write_bytes(MANIFEST)
        self.parent.write_bytes(PARENT.replace("\n", "\r\n").encode("utf-8-sig"))
        self.leaf.write_bytes(LEAF.encode())

    def cli(self, *args, success=True) -> str:
        result = subprocess.run([self.exe, *args], cwd=self.root, capture_output=True,
                                text=True, encoding="utf-8", timeout=45)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout

    def migrate(self, operation, success=True) -> dict:
        payload = json.loads(self.cli("migrate", "veyl.json", "--to", "2", operation,
                                      "--json", success=success))
        self.assertEqual(payload["ok"], success, payload)
        return payload

    def test_preview_exact_edits_and_roundtrip(self):
        original = snapshot(self.root)
        human = self.cli("migrate", "veyl.json", "--to", "2", "--check")
        self.assertIn("Parent.uix", human)
        self.assertIn("hits: /*y*/ i64", human)
        preview = self.migrate("--check")["changes"]
        self.assertEqual(snapshot(self.root), original)
        self.assertEqual(len(preview), 3)
        self.assertEqual(preview, self.migrate("--write")["changes"])
        for change in preview:
            path = Path(change["path"])
            data = original[path.relative_to(self.root)]
            for edit in reversed(change["edits"]):
                data = data[:edit["start"]] + edit["replacement"].encode() + data[edit["end"]:]
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(self.manifest.read_bytes(), MANIFEST.replace(b'" : 1', b'" : 2'))
        raw = self.parent.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf@ui 2\r\n/* @ui 1 */\r\n"))
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        text = raw.decode()
        for part in (
            '@import "./Leaf.uix" as Alias',
            '@state query: string = "test {id} @foo"',
            "@state /*x*/ hits: /*y*/ i64 = 0",
            "@derived busy: bool = hits > 0",
            "@event chosen(id: i64, label: string)",
            "@* literal {!!} @name *@",
            '<Alias count={4} label="004" enabled={false} ratio={1.0}/>',
            '<text-input bind:value={query} aria-label="Query"/>',
            "class:active={busy} disabled={busy} on:click={hits = hits + 1; emit chosen(hits, query)}",
            "Ã‰tÃ©: {{x}} Ã¼@example.org {query} {hits + 1} &#64;",
            ".active { background-color: #3366ffff; }",
        ):
            self.assertIn(part, text)
        self.cli("check", "veyl.json")
        applied = snapshot(self.root)
        self.assertEqual([], self.migrate("--check")["changes"])
        self.assertEqual([], self.migrate("--write")["changes"])
        self.assertEqual(snapshot(self.root), applied)
        self.assertEqual(3, len(self.migrate("--rollback")["changes"]))
        self.assertEqual(snapshot(self.root), original)

    def test_existing_fixtures_keep_exported_interfaces(self):
        for name, count in [("fixed", 3), ("keyed", 4), ("modern", 0)]:
            with self.subTest(name=name):
                case = self.root.parent / name
                shutil.copytree(REPO_ROOT / "tests/data/events" / name, case)
                self.root = case
                original = snapshot(case)
                before = case.parent / (name + "-before")
                after = case.parent / (name + "-after")
                self.cli("build", "veyl.json", "-o", before.with_suffix(".uib"), "--meta-dir", before)
                changes = self.migrate("--write")["changes"]
                self.assertEqual(len(changes), count)
                self.cli("build", "veyl.json", "-o", after.with_suffix(".uib"), "--meta-dir", after)
                prior, current = snapshot(before), snapshot(after)
                self.assertTrue(prior)
                self.assertEqual(prior.keys(), current.keys())
                for path in prior:
                    if not path.name.endswith(".meta.json"):
                        self.assertEqual(prior[path], current[path])
                        continue
                    left, right = json.loads(prior[path]), json.loads(current[path])
                    if left["format"] == 2:
                        old_locations = left.pop("source")
                        new_locations = right.pop("source")
                        self.assertEqual(
                            [(d["kind"], d["name"], d["unit"]) for d in old_locations["declarations"]],
                            [(d["kind"], d["name"], d["unit"]) for d in new_locations["declarations"]],
                        )
                    self.assertEqual(left, right)
                if count:
                    self.migrate("--rollback")
                self.assertEqual(snapshot(case), original)

    def test_rejects_invalid_and_ambiguous_inputs_before_writes(self):
        for bad in ['<button on:click="">Go</button>', '<button on:click="!">Go</button>',
                    '<text-input @bind:value="absent" aria-label="Query"/>',
                    '<text>@undefined</text>']:
            with self.subTest(bad=bad):
                self.parent.write_bytes(f"@ui 1\n@component demo.Parent\n{bad}\n".encode())
                original = snapshot(self.root)
                for mode in ("--check", "--write"):
                    error = self.migrate(mode, success=False)
                    self.assertTrue(error["message"])
                    self.assertEqual(Path(error["path"]), self.parent)
                    self.assertEqual(error["line"], 3)
                    self.assertGreater(error["column"], 1)
                    self.assertEqual(snapshot(self.root), original)

    def test_nested_manifest_owns_its_sources(self):
        nested = self.root / "nested"
        nested.mkdir()
        (nested / "veyl.json").write_bytes(b'{"components":["Child.uix"]}')
        child = nested / "Child.uix"
        child.write_bytes(b'@ui 1\n@component demo.Child\n<text>test</text>\n')
        self.manifest.write_bytes(b'{"components":["Leaf.uix", "nested/Child.uix"]}')
        # An undeclared external root compiles under v1 and becomes invalid
        # under v2 even without an explicit @import.
        original = snapshot(self.root)
        error = self.migrate("--write", success=False)
        self.assertEqual(error["code"], "UI1020")
        self.assertEqual(snapshot(self.root), original)
        self.manifest.write_bytes(b'{"components":["Leaf.uix", "nested/Child.uix"],'
                                  b'"packages":{"dep":"nested"}}')
        old = snapshot(nested)
        self.migrate("--write")
        self.assertEqual(snapshot(nested), old)
        self.assertTrue(self.leaf.read_text().startswith("@ui 2"))
        self.cli("check", "veyl.json")

    def test_rollback_preflight_and_resume(self):
        original = snapshot(self.root)
        self.migrate("--write")
        migrated = self.parent.read_bytes()
        self.parent.write_bytes(migrated + b"\n")
        changed = snapshot(self.root)
        error = self.migrate("--rollback", success=False)
        self.assertIn("changed", error["message"])
        self.assertEqual(changed, snapshot(self.root))
        self.parent.write_bytes(migrated)
        self.leaf.write_bytes(original[Path("Leaf.uix")])
        self.migrate("--rollback")
        self.assertEqual(snapshot(self.root), original)

    def test_existing_or_corrupt_receipt_is_never_overwritten(self):
        self.journal.parent.mkdir()
        self.journal.write_bytes(b"existing")
        original = snapshot(self.root)
        for mode in ("--write", "--rollback"):
            self.migrate(mode, success=False)
            self.assertEqual(snapshot(self.root), original)

    @unittest.skipUnless(os.name == "nt", "requires an open handle preventing replacement")
    def test_manifest_replace_failure_restores_already_written_sources(self):
        original = snapshot(self.root)
        with self.manifest.open("rb"):
            error = self.migrate("--write", success=False)
        self.assertIn("cannot write", error["message"])
        self.assertIn("veyl.json", error["message"])
        self.assertEqual(snapshot(self.root), original)

    def test_single_explicit_legacy_source_in_modern_project(self):
        self.manifest.write_bytes(b'{"uiVersion":2,"components":["Leaf.uix","Other.uix"]}')
        other = self.root / "Other.uix"
        text = b"@component demo.Other\n<text>mail@example.org</text>\n"
        other.write_bytes(text)
        changes = self.migrate("--write")["changes"]
        self.assertEqual([Path(item["path"]) for item in changes], [self.leaf])
        self.assertEqual(other.read_bytes(), text)
        self.assertTrue(self.leaf.read_text().startswith("@ui 2"))

    def test_literal_backslashes_quotes_and_reverse_root_order(self):
        # V1 reads attribute contents literally, including quoted text inside
        # balanced parentheses. V2 decodes escapes and sorts independent roots.
        self.manifest.write_bytes(b'{"components":["Parent.uix","Leaf.uix"]}')
        self.parent.write_text(
            '@ui 1\n@component demo.Parent\n'
            r'<text-input aria-label="C:\new\team &amp; ("quoted")"/>'
            '\n', encoding="utf-8")
        self.migrate("--write")
        result = self.parent.read_text(encoding="utf-8")
        self.assertIn(r'aria-label="C:\\new\\team &amp; (\"quoted\")"', result)
        self.cli("check", "veyl.json")
        self.assertEqual([], self.migrate("--check")["changes"])

    def test_command_rejects_conflicting_modes_and_unsupported_editions(self):
        original = snapshot(self.root)
        for args in [("--to", "2"), ("--to", "1", "--write"), ("--to", "2", "--check", "--write")]:
            self.cli("migrate", "veyl.json", *args, success=False)
        self.assertEqual(snapshot(self.root), original)


if __name__ == "__main__":
    unittest.main()
