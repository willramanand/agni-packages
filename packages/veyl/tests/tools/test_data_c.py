"""Exercise the public Data ABI from a standalone C11 host against real bundles."""

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from test_bindgen import CLANG, REPO_ROOT, _vcvars64_env
from test_event_host import command, compiler, import_library, runtime


class DataCHostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        cls.cli = compiler(work)
        library = runtime(work)
        stage = cls.stage = work / "host"
        stage.mkdir()
        shutil.copy2(library, stage)
        shutil.copytree(REPO_ROOT / "include", stage / "include")
        shutil.copy2(REPO_ROOT / "tests/abi/host_data.c", stage)
        cls.exe = stage / ("data.exe" if os.name == "nt" else "data")
        if os.name == "nt":
            lib = import_library(library)
            shutil.copy2(lib, stage)
            link = [lib.name]
            cc, env = CLANG, _vcvars64_env()
            cls.host_env = dict(os.environ, PATH=os.path.join(os.environ["SystemRoot"], "System32"))
        else:
            link = ["-L.", "-lveyl", "-Wl,-rpath,$ORIGIN"]
            cc, env = os.environ.get("CC", "cc"), None
            cls.host_env = dict(os.environ, PATH="", LD_LIBRARY_PATH="")
        command([cc, "-std=c11", "-pedantic", "-Wall", "-Wextra", "-Werror", "-DVEYL_SHARED",
                 "-Iinclude", "host_data.c", *link, "-o", cls.exe.name], stage, env)

    def build(self, name):
        fixture = self.stage / ("project-" + name)
        shutil.copytree(REPO_ROOT / "tests/data/events" / name, fixture)
        command([self.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], fixture)
        meta = json.loads((fixture / "meta/demo_parent.meta.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["component"], meta["format"]), ("demo.Parent", 2))
        types = {t["name"]: t for t in meta["types"]}
        self.assertEqual([m["tag"] for m in types["demo.types.Role"]["members"]], [-7, 2, 20])
        return fixture, meta

    def exercise(self, name, fixture, meta):
        output = command([self.exe, name, "parent.uib", meta["interface_hash"]], fixture, self.host_env)
        self.assertIn("C11 Data 1.1 passed, zero live handles", output)
        return output

    def test_data(self):
        fixture, meta = self.build("data")
        self.assertEqual([(s["id"], s["name"]) for s in meta["slots"]],
                         list(enumerate(["user", "email", "users", "count", "doubled", "maybe", "history"])))
        self.assertEqual(meta["slots"][2]["key"], "id")
        user = next(t for t in meta["types"] if t["name"] == "demo.types.User")
        self.assertEqual([(f["name"], f["type"], f["optional"]) for f in user["fields"]],
                         [("id", "i64", False), ("email", "string", True),
                          ("role", "demo.types.Role", False), ("label", "string", False)])
        self.assertIn("Data 1.0 prefix", self.exercise("data", fixture, meta))

    def test_roles(self):
        fixture, meta = self.build("roles")
        self.assertEqual((meta["slots"][0]["id"], meta["slots"][0]["name"]), (0, "selected"))
        self.assertEqual((meta["events"][0]["id"], meta["events"][0]["name"]), (0, "navigated"))
        self.assertIn("typed navigation event", self.exercise("roles", fixture, meta))


if __name__ == "__main__":
    unittest.main()
