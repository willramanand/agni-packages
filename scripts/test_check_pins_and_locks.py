#!/usr/bin/env python3
"""Fixture tests for scripts/check_pins_and_locks.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pins_and_locks as cpl


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class PinAndLockFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.agni = cpl.resolve_agni_bin(None)

        write_text(
            self.root / "dep" / "agni.toml",
            '[package]\nname = "dep"\nversion = "0.2.0"\nentry = "src/lib.agni"\n',
        )
        write_text(self.root / "dep" / "src" / "lib.agni", "pub fn id(): i32 { return 1; }\n")

        write_text(
            self.root / "app" / "agni.toml",
            '[package]\nname = "app"\nversion = "0.1.0"\nentry = "src/main.agni"\n\n'
            '[dependencies]\ndep = { path = "../dep", version = "0.2.0" }\n',
        )
        write_text(self.root / "app" / "src" / "main.agni", "fn main(): i32 { return 0; }\n")

        # Unmanaged project without agni.lock must remain allowed
        write_text(
            self.root / "unlocked_sample" / "agni.toml",
            '[package]\nname = "unlocked_sample"\nversion = "0.1.0"\nentry = "src/main.agni"\n\n'
            '[dependencies]\ndep = { path = "../dep" }\n',
        )
        write_text(self.root / "unlocked_sample" / "src" / "main.agni", "fn main(): i32 { return 0; }\n")

        if self.agni:
            for proj in ("dep", "app"):
                res = subprocess.run(
                    [self.agni, "fetch", "--manifest-path", str(self.root / proj / "agni.toml"), "--offline"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_clean_fixture_passes(self) -> None:
        errors = cpl.check_tree(self.root, self.agni)
        self.assertEqual(errors, [])

    def test_stale_pin_fails_with_project_and_target(self) -> None:
        write_text(
            self.root / "app" / "agni.toml",
            '[package]\nname = "app"\nversion = "0.1.0"\nentry = "src/main.agni"\n\n'
            '[dependencies]\ndep = { path = "../dep", version = "0.1.0" }\n',
        )
        errors = cpl.check_tree(self.root, None)
        self.assertTrue(any("project=app" in e and "target=dep" in e for e in errors), errors)

    def test_stale_lock_fails_with_project_and_target(self) -> None:
        if not self.agni:
            self.skipTest("agni.exe not available")
        lock_path = self.root / "app" / "agni.lock"
        orig = lock_path.read_text(encoding="utf-8")
        stale = orig.replace("version = '0.2.0'", "version = '0.1.0'")
        self.assertNotEqual(stale, orig)
        lock_path.write_text(stale, encoding="utf-8")
        errors = cpl.check_tree(self.root, self.agni)
        self.assertTrue(any("project=app" in e and "target=dep" in e for e in errors), errors)

    def test_stale_declaration_hash_fails(self) -> None:
        if not self.agni:
            self.skipTest("agni.exe not available")
        lock_path = self.root / "app" / "agni.lock"
        orig = lock_path.read_text(encoding="utf-8")
        lines = orig.splitlines()
        mutated = []
        changed = False
        for line in lines:
            if not changed and line.startswith("declaration = '"):
                mutated.append("declaration = '00000000000000000000000000000000'")
                changed = True
            else:
                mutated.append(line)
        self.assertTrue(changed)
        lock_path.write_text("\n".join(mutated) + "\n", encoding="utf-8")
        errors = cpl.check_tree(self.root, self.agni)
        self.assertTrue(any("project=app" in e and "target=agni.lock" in e for e in errors), errors)

    def test_missing_agni_fails_without_no_agni(self) -> None:
        rc = cpl.main(["--root", str(self.root), "--agni", "nonexistent_agni_binary_xyz"])
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
