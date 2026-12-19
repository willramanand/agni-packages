#!/usr/bin/env python3
"""Project ownership and source resolution at the native Veyl CLI boundary."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import REPO_ROOT, agni_executable


class ProjectSourcesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("VEYL_CLI"):
            cls.cli = Path(os.environ["VEYL_CLI"]).resolve(strict=True)
            return
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.cli = Path(tmp.name) / ("veyl.exe" if os.name == "nt" else "veyl")
        subprocess.run(
            [agni_executable(), "build", REPO_ROOT / "tools/veyl-cli/main.agni", "-j", "1",
             "--module-root", REPO_ROOT / "src", "--cache-root", Path(tmp.name) / "cache",
             "-o", cls.cli],
            check=True,
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bundle = self.root / "out.uib"

    def put(self, rel, text):
        file = self.root / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def manifest(self, **fields):
        return self.put("app/veyl.json", json.dumps(
            dict(uiVersion=2, namespace="app", sourceRoot="src", **fields)))

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            [self.cli, *args], capture_output=True, encoding="utf-8", timeout=30, cwd=self.root,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def check(self, path, code=None):
        report = json.loads(self.invoke("check", path, "--json", expected=int(code is not None)))
        self.assertEqual(report["ok"], code is None)
        if code:
            self.assertIn(code, {d["code"] for d in report["diagnostics"]}, report)
        return report

    def build(self, path, *args):
        self.invoke("build", path, "-o", self.bundle, *args)
        return json.loads(self.invoke("inspect", self.bundle, "--json"))["components"]

    def test_file_root_edition_and_inference(self):
        page = self.put("app/src/settings/Profile.uix", "\ufeff  // lead\n<text>Hello</text>\n")
        self.manifest(components=["src/**/*.uix"])
        report = self.check(page)
        self.assertIn("UI1021", {d["code"] for d in report["diagnostics"]})
        self.assertIn("app.settings.Profile", report["diagnostics"][0]["message"])
        page.write_text("@ui 1\n@component app.Fixed\n<text>Legacy</text>\n", encoding="utf-8")
        self.assertEqual([c["name"] for c in self.build(page)], ["app.Fixed"])
        self.put("app/src/settings/veyl.json", '{"uiVersion":1}')
        page.write_text("@component app.Legacy\n<text>Legacy</text>\n", encoding="utf-8")
        self.assertEqual([c["name"] for c in self.build(page)], ["app.Legacy"])
        page.write_text("<text>Unanchored</text>\n", encoding="utf-8")
        self.check(page, "UI1002")
        page.write_text("@ui 2\n@component app.Explicit\n<text>New</text>\n", encoding="utf-8")
        self.check(page)
        self.check(self.put("solo.uix", "@ui 2\n<text>No anchor</text>\n"), "UI1002")

    def test_globs_are_deterministic_deduplicated_and_unicode(self):
        self.put("app/src/sub/Ä.uix", "@component app.Child\n<text>C</text>\n")
        self.put("app/src/Main.uix", "<text>Hello</text>\n")
        self.put("app/src/sub/ignored.txt", "not markup")
        manifest = self.manifest(components=["src/**/*.uix", "src/sub/?.uix", "src/./Main.uix"])
        self.assertEqual({c["name"] for c in self.build(manifest)}, {"app.Child", "app.Main"})
        before = self.bundle.read_bytes()
        self.manifest(components=["src/sub/?.uix", "src/*.uix"])
        self.build(manifest)
        self.assertEqual(before, self.bundle.read_bytes())
        self.check(self.manifest(components=["src/Missing*.uix"]), "UI1020")

    def test_transitive_imports_exact_paths_and_file_metadata(self):
        self.put("app/src/a/Item.uix", "<text>A</text>\n")
        self.put("app/src/b/Item.uix", "<text>B</text>\n")
        self.put("app/src/Pair.uix",
                 '@import "./a/Item.uix" as Left\n@import "b/Item.uix" as Right\n'
                 '<column><Left/><Right/></column>\n')
        main = self.put("app/src/Main.uix", '@import "./Pair.uix" as Pair\n<column><Pair/></column>\n')
        manifest = self.manifest(components=["src/Main.uix"])
        comps = self.build(manifest)
        self.assertEqual({c["name"] for c in comps}, {"app.a.Item", "app.b.Item", "app.Pair", "app.Main"})
        before = self.bundle.read_bytes()
        meta = self.root / "main.json"
        self.assertEqual(self.build(main, "--meta", meta), comps)
        self.assertEqual(json.loads(meta.read_text(encoding="utf-8"))["component"], "app.Main")
        root_hash = next(c["interface_hash"] for c in comps if c["name"] == "app.Main")
        self.assertEqual(self.check(main)["interface_hash"], root_hash)
        self.put("app/src/Pair.uix",
                 '@import "b/Item.uix" as Right\n@import "./a/Item.uix" as Left\n'
                 '<column><Left/><Right/></column>\n')
        self.build(manifest)
        self.assertEqual(before, self.bundle.read_bytes())

    def test_dependency_exports_and_namespace(self):
        self.put("lib/veyl.json", json.dumps({
            "uiVersion": 1, "namespace": "fluent", "components": ["Showcase.uix", "Old.uix"],
            "exports": {"Button": "Old.uix"},
        }))
        self.put("lib/Old.uix", "@component fluent.Button\n@prop string title\n<text>@title</text>\n")
        self.put("lib/Showcase.uix", "invalid private source")
        manifest = self.manifest(components=["src/Main.uix"], packages={"fluent": "../lib"})
        for imp, tag in [("fluent::{Button}", "Button"), ("fluent as ui", "ui.Button")]:
            self.put("app/src/Main.uix", f'@import {imp}\n<column><{tag} title="Save"/></column>\n')
            self.assertEqual({c["name"] for c in self.build(manifest)}, {"fluent.Button", "app.Main"})
        for imp in ["fluent::{Showcase}", "unknown::{Button}", '"../../lib/Showcase.uix" as Demo']:
            self.put("app/src/Main.uix", f"@import {imp}\n<text>Test</text>\n")
            self.check(manifest, "UI1020")
        self.put("app/src/Main.uix", "@import fluent::{Button}\n<column><Button title=\"Save\"/></column>\n")
        self.put("lib/veyl.json", '{"namespace":"fluent","components":["Old.uix"]}')
        self.check(manifest)

    def test_module_identity_and_component_separation(self):
        self.put("app/src/types.uix", "@module app.types\n@record User { id: i64 }\n")
        self.put("app/src/Main.uix", "@import app::types::{User}\n<text>OK</text>\n")
        manifest = self.manifest(components=["src/Main.uix"])
        self.assertEqual([c["name"] for c in self.build(manifest)], ["app.Main"])
        self.put("app/src/types.uix", "@module app.other\n@record User { id: i64 }\n")
        self.assertIn("@module app.types", self.check(manifest, "UI1020")["diagnostics"][0]["message"])

    def test_alias_conflicts_cycles_and_missing_import_chains(self):
        manifest = self.manifest(components=["src/Main.uix"])
        self.put("app/src/Main.uix", '@import "./A.uix" as Card\n<text>OK</text>\n')
        self.put("app/src/A.uix", '@import "./Missing.uix" as B\n<text>OK</text>\n')
        missing = self.check(manifest, "UI1020")["diagnostics"][0]
        for name in ("Main.uix", "A.uix", "Missing.uix", " -> "):
            self.assertIn(name, missing["message"])
        self.put("app/src/A.uix", '@import "./Main.uix" as Main\n<text>OK</text>\n')
        self.assertIn(" -> ", self.check(manifest, "UI2020")["diagnostics"][0]["message"])
        self.put("app/src/A.uix", "<text>A</text>\n")
        self.put("app/src/Main.uix", '@import "./A.uix" as Card\n@import "./A.uix" as card\n<text>OK</text>\n')
        self.assertEqual(self.check(manifest, "UI2002")["diagnostics"][0]["line"], 2)
        self.put("app/src/Main.uix", '@component app.a\n@import "./A.uix" as Card\n<text>OK</text>\n')
        self.check(manifest, "UI2002")

    def test_invalid_manifest_and_imported_diagnostic_paths(self):
        main = self.put("app/src/Main.uix", '@import "./Other.uix" as Other\n<text>OK</text>\n')
        self.put("app/src/Other.uix", "@ui 7\n<text>Other</text>\n")
        for bad in [0, True, "2", 3]:
            self.put("app/veyl.json", json.dumps({"uiVersion": bad}))
            self.check(main, "UI1001")
        manifest = self.manifest(components=["src/Main.uix"])
        self.assertTrue(self.check(manifest, "UI1001")["path"].endswith("Other.uix"))
        self.put("app/src/Other.uix", "@ui 1\n@component app.Other\n@state i64 count = true\n<text>@count</text>\n")
        result = self.check(manifest, "UI2101")
        self.assertTrue(any(d.get("path", "").endswith("Other.uix") for d in result["diagnostics"]))

    def test_watch_tracks_import_and_preserves_last_valid_bundle(self):
        main = self.put("app/src/Main.uix", '@import "./Other.uix" as Other\n<column><Other/></column>\n')
        child = self.put("app/src/Other.uix", "<text>One</text>\n")
        self.manifest(components=["src/Main.uix"])
        with subprocess.Popen([self.cli, "watch", main, "-o", self.bundle,
                               "--interval-ms", "25", "--max-ticks", "65"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8") as proc:
            def wait_until(predicate):
                deadline = time.monotonic() + 10
                while not predicate() and proc.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(predicate())
            wait_until(self.bundle.exists)
            before = self.bundle.read_bytes()
            child.write_text("<text>Two</text>\n", encoding="utf-8")
            wait_until(lambda: self.bundle.read_bytes() != before)
            valid = self.bundle.read_bytes()
            child.write_text("@ui 7\n", encoding="utf-8")
            stdout, stderr = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 0, stderr)
        events = [json.loads(line) for line in stdout.splitlines()]
        self.assertGreaterEqual(sum(e.get("event") == "reloaded" for e in events), 2)
        self.assertIn("UI1001", {d["code"] for e in events for d in e.get("diagnostics", [])})
        self.assertEqual(valid, self.bundle.read_bytes())


if __name__ == "__main__":
    unittest.main()
