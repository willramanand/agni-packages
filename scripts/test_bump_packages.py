"""Offline regression tests for the coordinated version bump."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bump_packages as bump


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="package versions ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.package = self.root / "packages/app"
        self.path = self.package / "agni.toml"
        self.package.mkdir(parents=True)
        self.public = {self.root / "packages/sql-sqlite", self.root / "packages/rhift/bindings/d3d12"}
        self.projects = self.public | {self.package, self.root / "packages/local"}
        self.text = """[package]
version = '0.1.0' # local example
name = "demo"
entry = "src/main.agni"
[dependencies]
sql_sqlite = { path = "../sql-sqlite", version = '0.2.0' }
local = { path = "../local", version = "0.1.0" }
[dev-dependencies]
rhift_d3d12 = { path = "../rhift/bindings/d3d12", version = "0.1.0" }
[build-dependencies]
unpinned = { path = "../sql-sqlite" }
[target.windows-x64]
libraries = ['advapi32']
"""

    def rewrite(self, text, version="0.3.0"):
        return bump.manifest_text(self.path, text, self.public, self.projects, version)

    def test_stable_version(self):
        for value in ("v0.3.0", "0.3", "0.03.0", "0.3.0-pre", "0.3.0+local", "-1.2.3", "1.0.0\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bump.version_key(value)
        self.assertGreater(bump.version_key("0.10.0"), bump.version_key("0.9.99"))

    def test_alias_and_nested_pins_resolve_by_location(self):
        result = self.rewrite(self.text)
        doc = tomllib.loads(result)
        self.assertEqual(doc["dependencies"]["sql_sqlite"]["version"], "0.3.0")
        self.assertEqual(doc["dev-dependencies"]["rhift_d3d12"]["version"], "0.3.0")
        self.assertEqual(doc["dependencies"]["local"]["version"], "0.1.0")
        self.assertNotIn("version", doc["build-dependencies"]["unpinned"])
        self.assertIn("version = '0.1.0' # local example", result)
        self.assertEqual(doc["target"], tomllib.loads(self.text)["target"])
        self.assertEqual(self.rewrite(result), result)

    def test_public_version_and_downgrade(self):
        self.public.add(self.package)
        result = self.rewrite(self.text)
        self.assertIn("version = '0.3.0' # local example", result)
        with self.assertRaisesRegex(ValueError, "downgrade"):
            self.rewrite(result, "0.2.99")

    def test_reject_unresolved_and_nonlocal_dependencies(self):
        for value in ('{ path = "../unknown" }', '"0.2.0"', '{ git = "example" }'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.rewrite(self.text.replace('{ path = "../sql-sqlite" }', value))

    def test_no_writes_after_bad_fetch(self):
        text = self.text.split("[dependencies]")[0]
        self.path.write_text(text, encoding="utf-8")
        (self.package / "src").mkdir()
        (self.package / "src/main.agni").write_bytes(b"module main;")
        lock = self.path.with_name("agni.lock")
        lock.write_bytes(b"original")
        result = subprocess.CompletedProcess([], 1, "", "unavailable")
        with patch.object(bump, "ROOT", self.root), patch.object(bump, "public_roots", return_value=[self.package]), \
             patch.object(bump, "references", return_value={}), patch.object(bump.checks, "resolve_agni_bin", return_value="agni"), \
             patch.object(subprocess, "run", return_value=result) as invoke, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(bump.main(["--version", "0.3.0"]), 2)
        self.assertEqual(invoke.call_args.args[0][1:3], ["fetch", "--offline"])
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)
        self.assertEqual(lock.read_bytes(), b"original")

    def test_check_is_read_only(self):
        self.path.write_bytes(b"old")
        with patch.object(bump, "ROOT", self.root), patch.object(bump, "prepare", return_value={self.path: b"new"}), \
             patch.object(bump.checks, "resolve_agni_bin", return_value="agni"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(bump.main(["--version", "0.3.0", "--check"]), 1)
            self.assertEqual(self.path.read_bytes(), b"old")
            self.assertEqual(bump.main(["--version", "0.3.0"]), 0)
            self.assertEqual(self.path.read_bytes(), b"new")
            self.assertEqual(bump.main(["--version", "0.3.0", "--check"]), 0)

    def test_windows_lock_checkout(self):
        lock = self.path.with_name("agni.lock")
        lock.write_bytes(b"format_version = 3\r\n")
        self.assertTrue(bump.matches(lock, b"format_version = 3\n"))
        self.assertFalse(bump.matches(lock, b"format_version = 2\n"))

    def test_current_docs_and_sdk(self):
        root = Path(__file__).resolve().parents[1]
        public = set(bump.public_roots(root))
        versions = {tomllib.loads((p / "agni.toml").read_text(encoding="utf-8"))["package"]["version"]
                    for p in public}
        self.assertEqual(len(versions), 1)
        current = versions.pop()
        metadata = bump.references(root, public, current)
        for path, expected in metadata.items():
            self.assertEqual(path.read_bytes(), expected, path)
        for package in public:
            if package.parent == root / "packages":
                readme = metadata[package / "README.md"].decode()
                self.assertIn(f"agni add {package.name}", readme.splitlines())
                self.assertIn(f'{package.name} = "{current}"', readme.splitlines())


if __name__ == "__main__":
    unittest.main()
