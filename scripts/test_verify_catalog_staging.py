"""Tests for offline A1/A2 staging and catalog metadata verification."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_package as pub
import verify_catalog_staging as vcs


def make_archive(name: str, version: str, manifest_text: str, extra_files: dict[str, bytes] | None = None) -> pub.Archive:
    contents = {"agni.toml": manifest_text.encode("utf-8"), "README.md": b"# Test\n"}
    if extra_files:
        contents.update(extra_files)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        for path, data in sorted(contents.items()):
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    payload = stream.getvalue()
    return pub.Archive(name, version, payload, hashlib.sha256(payload).hexdigest())


def make_synthetic_repo(root: Path, metadata: dict) -> None:
    (root / "catalog").mkdir(parents=True, exist_ok=True)
    (root / "catalog" / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")


class VerifyCatalogStagingTest(unittest.TestCase):
    def setUp(self):
        self.net = self.enterContext(
            patch.object(pub.urllib.request, "urlopen", side_effect=AssertionError("unexpected network"))
        )
        self.publish = self.enterContext(
            patch.object(pub, "publish_request", side_effect=AssertionError("unexpected publish"))
        )

    def test_workspace_representative_staging_and_determinism(self):
        files = vcs.workspace_package_files(pub.REPO_ROOT)
        digests_1 = vcs.verify_representative_staging(pub.REPO_ROOT, vcs.REPRESENTATIVE_PACKAGES, files)
        digests_2 = vcs.verify_representative_staging(pub.REPO_ROOT, vcs.REPRESENTATIVE_PACKAGES, files)
        self.assertEqual(set(digests_1), set(vcs.REPRESENTATIVE_PACKAGES))
        self.assertEqual(digests_1, digests_2)
        for pkg in ("weft", "warp", "sql-sqlite", "cord", "seam", "rhift", "rhift_d3d12", "rhift_vulkan"):
            self.assertEqual(len(digests_1[pkg]), 64)

    def test_workspace_catalog_metadata_valid(self):
        count = vcs.verify_catalog_metadata(pub.REPO_ROOT)
        self.assertGreaterEqual(count, len(vcs.REPRESENTATIVE_PACKAGES))

    def test_detects_non_deterministic_archive_drift(self):
        files = {
            "packages/demo/agni.toml": (
                b'[package]\nname = "demo"\nversion = "0.1.0"\n'
                b'entry = "src/lib.agni"\ndescription = "Demo package."\n'
            ),
            "packages/demo/src/lib.agni": b"module demo;\n",
            "packages/demo/README.md": b"# Demo\n",
            "packages/rhift/bindings/d3d12/agni.toml": (
                b'[package]\nname = "rhift_d3d12"\nversion = "0.1.0"\n'
                b'entry = "src/lib.agni"\ndescription = "Direct3D 12 bindings."\n'
            ),
            "packages/rhift/bindings/d3d12/src/lib.agni": b"module lib;\n",
            "packages/rhift/bindings/vulkan/agni.toml": (
                b'[package]\nname = "rhift_vulkan"\nversion = "0.1.0"\n'
                b'entry = "src/lib.agni"\ndescription = "Vulkan bindings."\n'
            ),
            "packages/rhift/bindings/vulkan/src/lib.agni": b"module lib;\n",
        }
        drift_a = make_archive(
            "demo",
            "0.1.0",
            '[package]\nname = "demo"\nversion = "0.1.0"\nentry = "src/lib.agni"\ndescription = "Demo package."\n',
            {"src/lib.agni": b"module demo; // run A\n"},
        )
        drift_b = make_archive(
            "demo",
            "0.1.0",
            '[package]\nname = "demo"\nversion = "0.1.0"\nentry = "src/lib.agni"\ndescription = "Demo package."\n',
            {"src/lib.agni": b"module demo; // run B\n"},
        )
        with patch.object(pub, "pack", side_effect=[drift_a, drift_b]):
            with self.assertRaisesRegex(vcs.VerificationError, "non-deterministic archive hash"):
                vcs.verify_representative_staging(pub.REPO_ROOT, ("demo",), files)

    def test_rejects_deferred_keys_in_staged_archive(self):
        for key, value in (
            ("keywords", '["demo"]'),
            ("categories", '["cli"]'),
            ("agni-version", '"0.1.0"'),
            ("platforms", '["windows-x64"]'),
        ):
            with self.subTest(key=key):
                manifest = (
                    '[package]\nname = "demo"\nversion = "0.1.0"\nentry = "src/lib.agni"\n'
                    f'description = "Demo package."\n{key} = {value}\n'
                )
                arch = make_archive("demo", "0.1.0", manifest)
                with self.assertRaisesRegex(vcs.VerificationError, "unapproved deferred"):
                    vcs.verify_archive_bytes(arch, expected_name="demo")

    def test_rejects_bad_description_and_leaked_local_files(self):
        bad_manifest = (
            '[package]\nname = "demo"\nversion = "0.1.0"\nentry = "src/lib.agni"\n'
            'description = "   "\n'
        )
        with self.assertRaisesRegex(pub.Invalid, "description"):
            vcs.verify_archive_bytes(make_archive("demo", "0.1.0", bad_manifest))

        good_manifest = (
            '[package]\nname = "demo"\nversion = "0.1.0"\nentry = "src/lib.agni"\n'
            'description = "Demo package."\n'
        )
        leaked = make_archive("demo", "0.1.0", good_manifest, {"agni.lock": b"secret"})
        with self.assertRaisesRegex(vcs.VerificationError, "local-only file leaked"):
            vcs.verify_archive_bytes(leaked)

    def test_rejects_invalid_catalog_metadata(self):
        pkg = pub.Package(
            "packages/demo",
            "demo",
            "0.1.0",
            {
                "package": {
                    "name": "demo",
                    "version": "0.1.0",
                    "entry": "src/lib.agni",
                    "description": "Demo package.",
                    "license": "MIT",
                    "repository": pub.REPOSITORY,
                }
            },
        )
        bad_cases = [
            ("wrong-schema-bool", {"schema_version": True, "packages": {"demo": {"keywords": ["cli"], "categories": ["cli"], "official": True}}}),
            ("missing-package", {"schema_version": 1, "packages": {}}),
            ("extra-package", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli"], "categories": ["cli"], "official": True}, "ghost": {"keywords": ["cli"], "categories": ["cli"], "official": True}}}),
            ("official-false", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli"], "categories": ["cli"], "official": False}}}),
            ("dup-keyword", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli", "cli"], "categories": ["cli"], "official": True}}}),
            ("upper-keyword", {"schema_version": 1, "packages": {"demo": {"keywords": ["CLI"], "categories": ["cli"], "official": True}}}),
            ("long-keyword", {"schema_version": 1, "packages": {"demo": {"keywords": ["a" * 33], "categories": ["cli"], "official": True}}}),
            ("control-keyword", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli\n"], "categories": ["cli"], "official": True}}}),
            ("bad-category", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli"], "categories": ["unknown"], "official": True}}}),
            ("too-many-categories", {"schema_version": 1, "packages": {"demo": {"keywords": ["cli"], "categories": ["cli", "web", "storage", "security"], "official": True}}}),
        ]
        for label, doc in bad_cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                make_synthetic_repo(repo, doc)
                with self.assertRaises(vcs.VerificationError):
                    vcs.verify_catalog_metadata(repo, {"demo": pkg})

    def test_cli_exit_codes(self):
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = vcs.main([])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("OK catalog=", out.getvalue())

        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = vcs.main(["--package", "nonexistent-package"])
        self.assertEqual(code, 1)
        self.assertIn("ERROR:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
