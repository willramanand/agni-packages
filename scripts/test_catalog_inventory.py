"""Dynamic inventory checks for official package manifests and catalog/metadata.json."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tomllib
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_package as pub

ALLOWED_PACKAGE_KEYS = {"name", "version", "entry", "license", "description", "repository", "homepage"}
ALLOWED_CATEGORIES = {
    "web",
    "networking",
    "desktop",
    "graphics",
    "database",
    "storage",
    "security",
    "cli",
    "infrastructure",
    "data-formats",
}
EXPECTED_DESCRIPTIONS = {
    "weft": "HTTP and WebSocket web framework for building APIs and services in Agni.",
    "warp": "Typed SQL queries, transactions and migrations for Agni applications.",
    "sql-sqlite": "Embedded SQLite driver for Agni's standard SQL interface.",
    "cord": "Command-line argument parsing, subcommands, shell completions and terminal widgets.",
    "rhift": "GPU rendering abstraction for Direct3D 12 and Vulkan.",
    "veyl": "Declarative UIX layout and rendering for desktop and embedded interfaces.",
    "seam": "Desktop application framework that combines Veyl and Rhift for Windows and Linux.",
}
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class CatalogInventoryTest(unittest.TestCase):
    def setUp(self):
        self.repo = pub.REPO_ROOT
        self.roots = pub.public_roots(self.repo)
        self.packages = {}
        for root in self.roots:
            doc = tomllib.loads((root / "agni.toml").read_text(encoding="utf-8"))
            pkg = doc["package"]
            self.packages[pkg["name"]] = (root, pkg)

    def test_inventory_includes_rhift_bindings(self):
        self.assertIn("rhift_d3d12", self.packages)
        self.assertIn("rhift_vulkan", self.packages)
        self.assertEqual(len(self.packages), len(self.roots))

    def test_official_manifests_metadata_and_distinct_descriptions(self):
        seen_descriptions = {}
        for name, (root, pkg) in sorted(self.packages.items()):
            with self.subTest(package=name):
                extra_keys = set(pkg) - ALLOWED_PACKAGE_KEYS
                self.assertEqual(extra_keys, set(), f"{name}: unexpected manifest keys {sorted(extra_keys)}")
                entry = pkg.get("entry")
                self.assertIsInstance(entry, str)
                self.assertTrue((root / entry).is_file(), f"{name}: missing entry {entry}")
                license_val = pkg.get("license")
                self.assertIsInstance(license_val, str)
                self.assertTrue(license_val.strip())
                self.assertLessEqual(len(license_val.encode("utf-8")), 128)
                repo_val = pkg.get("repository")
                self.assertEqual(repo_val, pub.REPOSITORY)
                desc = pub.validate_description(name, pkg.get("description"), "source manifest")
                self.assertTrue(desc.endswith("."), f"{name}: description must be a sentence")
                self.assertNotIn("\n", desc)
                self.assertNotIn(desc, seen_descriptions, f"{name} duplicates {seen_descriptions.get(desc)}")
                seen_descriptions[desc] = name
                if name in EXPECTED_DESCRIPTIONS:
                    self.assertEqual(desc, EXPECTED_DESCRIPTIONS[name])

    def test_catalog_metadata_sidecar_schema(self):
        path = self.repo / "catalog" / "metadata.json"
        self.assertTrue(path.is_file(), "missing catalog/metadata.json")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("schema_version"), 1)
        entries = data.get("packages")
        self.assertIsInstance(entries, dict)
        self.assertEqual(set(entries), set(self.packages))
        for name, meta in sorted(entries.items()):
            with self.subTest(package=name):
                self.assertEqual(set(meta), {"keywords", "categories", "official"})
                self.assertIs(meta["official"], True)
                keywords = meta["keywords"]
                self.assertIsInstance(keywords, list)
                self.assertTrue(1 <= len(keywords) <= 12)
                self.assertEqual(len(keywords), len(set(keywords)))
                for kw in keywords:
                    self.assertIsInstance(kw, str)
                    self.assertTrue(kw)
                    self.assertEqual(kw, kw.lower())
                    self.assertLessEqual(len(kw.encode("utf-8")), 32)
                    self.assertIsNone(CONTROL_RE.search(kw))
                categories = meta["categories"]
                self.assertIsInstance(categories, list)
                self.assertTrue(1 <= len(categories) <= 3)
                self.assertEqual(len(categories), len(set(categories)))
                for cat in categories:
                    self.assertIn(cat, ALLOWED_CATEGORIES)


if __name__ == "__main__":
    unittest.main()
