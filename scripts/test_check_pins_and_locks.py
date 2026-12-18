#!/usr/bin/env python3
"""Run static fixtures with --no-agni, or require the real resolver by default."""

from __future__ import annotations

import contextlib
import io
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
    agni = None

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lock = self.root / "app/agni.lock"
        self.example = self.root / "packages/seam/examples/notes_app"
        for project in (self.root / "dep", self.root / "app", self.example):
            deps = ('\n[dependencies]\ndep = { path = "../dep", version = "0.2.0" }\n'
                    if project.name == "app" else "")
            write_text(
                project / "agni.toml",
                f'[package]\nname = "{project.name}"\nversion = "0.2.0"\nentry = "src/main.agni"\n{deps}',
            )
            write_text(project / "src/main.agni", "fn main(): i32 { return 0; }\n")

        if self.agni:
            for project in ("dep", "app"):
                subprocess.run(
                    [self.agni, "fetch", "--manifest-path", self.root / project / "agni.toml", "--offline"],
                    check=True,
                )
        else:
            # Static validation doesn't try to reproduce the resolver's fingerprints.
            dep = "[[packages]]\nid = 'dep'\nname = 'dep'\nsource = 'path'\nversion = '0.2.0'\n"
            write_text(self.root / "dep/agni.lock", "root = 'dep'\n" + dep + "path = '.'\n")
            write_text(
                self.lock,
                "root = 'app'\n" + dep + "path = '../dep'\n"
                "[[packages]]\nid = 'app'\nname = 'app'\nsource = 'path'\nversion = '0.2.0'\n"
                "path = '.'\n[packages.dependencies]\ndep = 'dep'\n",
            )

    def expect_error(self, fragment: str) -> None:
        errors = cpl.check_tree(self.root, self.agni)
        self.assertTrue(any(fragment in error for error in errors), errors)

    def test_clean_and_permitted_lockless(self) -> None:
        locks = {p: p.read_bytes() for p in self.root.rglob("agni.lock")}
        for _ in range(2):
            self.assertEqual(cpl.check_tree(self.root, self.agni), [])
            self.assertEqual({p: p.read_bytes() for p in self.root.rglob("agni.lock")}, locks)
        self.assertFalse((self.example / "agni.lock").exists())

    def test_missing_lock(self) -> None:
        self.lock.unlink()
        self.expect_error("project=app target=agni.lock: missing")

    def test_untracked_lock(self) -> None:
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "dep/agni.lock"], cwd=self.root, check=True)
        self.expect_error("project=app target=agni.lock: untracked")
        subprocess.run(["git", "add", "app/agni.lock"], cwd=self.root, check=True)
        self.assertEqual(cpl.check_tree(self.root, self.agni), [])

    def test_unexpected_locks(self) -> None:
        for path in (self.example, self.root / "orphan"):
            write_text(path / "agni.lock", "")
            self.expect_error(f"project={path.relative_to(self.root).as_posix()} target=agni.lock: unexpected")

    def test_stale_pin(self) -> None:
        path = self.root / "app/agni.toml"
        write_text(path, path.read_text().replace('version = "0.2.0" }', 'version = "0.1.0" }'))
        self.expect_error("project=app target=dep")

    def test_wrong_version(self) -> None:
        write_text(self.lock, self.lock.read_text().replace("version = '0.2.0'", "version = '0.1.0'"))
        self.expect_error("project=app target=dep")

    def test_wrong_edge(self) -> None:
        text = self.lock.read_text()
        edge = next(line for line in text.splitlines() if line.strip().startswith("dep = "))
        root = next(line for line in text.splitlines() if line.startswith("root = "))
        write_text(self.lock, text.replace(edge, edge.split("=")[0] + "=" + root.split("=")[1]))
        self.expect_error("project=app target=agni.lock: wrong edge")

    def test_unexpected_edge(self) -> None:
        text = self.lock.read_text()
        edge = next(line for line in text.splitlines() if line.strip().startswith("dep = "))
        write_text(self.lock, text.replace(edge, edge + "\n" + edge.replace("dep =", "bogus =")))
        self.expect_error("project=app target=agni.lock: unexpected edge app.bogus")

    def test_missing_agni_is_a_failure(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cpl.main(["--root", str(self.root), "--agni", "nonexistent_agni_binary_xyz"]), 2)

    def test_explicit_resolver_cannot_be_disabled(self):
        with self.assertRaises(SystemExit) as error, contextlib.redirect_stderr(io.StringIO()):
            cpl.main(["--root", str(self.root), "--agni", "agni", "--no-agni"])
        self.assertEqual(error.exception.code, 2)


class ResolverTests(PinAndLockFixtureTests):
    @classmethod
    def setUpClass(cls) -> None:
        cls.agni = cpl.resolve_agni_bin(None)
        if not cls.agni:
            raise RuntimeError("Agni executable required for resolver fixtures. Set AGNI_BIN or AGNI, or use --no-agni.")

    def test_stale_declaration_hash(self) -> None:
        text = self.lock.read_text()
        decl = next(line for line in text.splitlines() if line.startswith("declaration = "))
        write_text(self.lock, text.replace(decl, "declaration = '00000000000000000000000000000000'"))
        before = self.lock.read_bytes()
        self.expect_error("project=app target=agni.lock: stale/unlocked")
        self.assertEqual(self.lock.read_bytes(), before)


if __name__ == "__main__":
    if "--no-agni" in sys.argv:
        sys.argv.remove("--no-agni")
        unittest.main(defaultTest="PinAndLockFixtureTests")
    else:
        unittest.main()
