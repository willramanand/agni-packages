"""An installed Veyl can publish one reproducible generation without a build host."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_event_host import compiler, REPO_ROOT


class PublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.cli = compiler(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "portable project"
        shutil.copytree(REPO_ROOT / "tests/data/events/roles", self.root)
        self.marker = self.root / "app.uib.veyl/current.json"

    def build(self, *extra, target="agni", expect=True):
        result = subprocess.run(
            [self.cli, "build", "veyl.json", "-o", "app.uib", "--meta-dir", "meta",
             "--bindings-dir", "gen", "--lang", target, *extra],
            cwd=self.root, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode == 0, expect, result.stderr)
        if not expect:
            self.assertTrue(result.stderr)
        return result

    def pinned(self):
        manifest = json.loads(self.marker.read_text(encoding="utf-8"))
        self.assertEqual(manifest["format"], 1)
        result = {}
        for item in manifest["files"]:
            name = item["name"]
            self.assertNotIn(name, result)
            self.assertFalse(Path(name).is_absolute())
            data = (self.marker.parent / "objects" / item["sha256"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])
            self.assertEqual(len(data), item["size"])
            path = ("app.uib" if name == "bundle.uib" else
                    ("meta/" if name.endswith(".meta.json") else "gen/") + name)
            self.assertEqual((self.root / path).read_bytes(), data)
            result[name] = data
        return result

    def test_shared_type_single_generation_and_noop(self):
        self.build()
        files = self.pinned()
        self.assertEqual(set(files), {"bundle.uib", "demo_parent.meta.json",
                         "demo_select_item.meta.json", "demo_parent.agni",
                         "demo_select_item.agni", "veyl_types/demo/types/role.agni"})
        for name in ("demo_parent", "demo_select_item"):
            meta = json.loads(files[name + ".meta.json"])
            self.assertIn(meta["interface_hash"][2:].lower(), files[name + ".agni"].decode().lower())
        stamp = self.marker.stat().st_mtime_ns
        self.build()
        self.assertEqual(stamp, self.marker.stat().st_mtime_ns)
        self.assertEqual(files, self.pinned())

    def test_failed_generation_keeps_last_good_files(self):
        self.build()
        old = self.pinned()
        path = self.root / "Parent.uix"
        path.write_text(path.read_text().replace("Editing", "Revised"))
        self.build(target="bad-language", expect=False)
        self.assertEqual(old, self.pinned())
        self.build("--meta-dir", "app.uib", expect=False)
        self.assertEqual(old, self.pinned())
        self.build()
        self.assertNotEqual(old["bundle.uib"], self.pinned()["bundle.uib"])

    def test_conflicting_shared_type_is_not_overwritten(self):
        self.build()
        old = self.pinned()
        path = self.root / "Types.uix"
        path.write_text(path.read_text().replace("owner = 20", "owner = 99"))
        self.assertIn("conflicting shared type", self.build(expect=False).stderr)
        self.assertEqual(old, self.pinned())

    @unittest.skipUnless(os.name == "nt", "Windows blocks replacement of a locked file")
    def test_late_failure_restores_previous_outputs(self):
        self.build(target="cpp")
        old = self.pinned()
        path = self.root / "Types.uix"
        path.write_text(path.read_text().replace("owner = 20", "owner = 99"))
        with (self.root / "app.uib").open("rb"):
            self.build(target="cpp", expect=False)
        self.assertEqual(old, self.pinned())
        self.build(target="cpp")
        self.assertNotEqual(old["bundle.uib"], self.pinned()["bundle.uib"])
