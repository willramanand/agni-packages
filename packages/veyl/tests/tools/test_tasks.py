"""Real Tasks UIX, generated Agni client and native focus/legacy projection."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from test_bindgen import REPO_ROOT, agni_executable
from test_event_host import command, compiler, runtime


class TasksViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="Veyl Tasks ")
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        cls.stage = work / "generated"
        cls.app = REPO_ROOT / "examples/samples/tasks_app"
        cls.cli = compiler(work)
        cls.cache = work / "cache"
        cls.dll = runtime(work)
        command([cls.cli, "build", cls.app / "veyl.json", "-o", work / "tasks.uib",
                 "--meta-dir", work / "meta", "--bindings-dir", cls.stage, "--lang", "agni"], work)
        shutil.copy2(work / "tasks.uib", cls.stage)
        for src in ("veyl.agni", "veyl_views.agni"):
            shutil.copy2(REPO_ROOT / "bindings/agni" / src, cls.stage)
        shutil.copy2(cls.dll, cls.stage / ("veyl.dll" if os.name == "nt" else "libveyl.so"))
        shutil.copy2(cls.app / "tasks.agni", cls.stage)

    def test_generated_client(self):
        src = self.stage / "tasks_host.agni"
        shutil.copy2(REPO_ROOT / "tests/abi/generated" / src.name, src)
        exe = self.stage / ("client.exe" if os.name == "nt" else "client")
        command([agni_executable(), "build", src, "--release", "-j", "1",
                 "--module-root", self.stage, "--cache-root", self.cache, "-o", exe], self.stage)
        command([exe], self.stage)

    def test_focus_and_original_v1_controls(self):
        legacy = REPO_ROOT / "tests/data/tasks_v1/veyl.json"
        command([self.cli, "build", legacy, "-o", "legacy.uib", "--meta-dir", "legacy"], self.stage)
        meta = json.loads((self.stage / "legacy/sample_tasks_app.meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["interface_hash"], "0xcd1ce04cacada2ae")
        src = REPO_ROOT / "tests/abi/generated/tasks_focus.agni"
        exe = self.stage / ("focus.exe" if os.name == "nt" else "focus")
        command([agni_executable(), "build", src, "-j", "1", "--module-root", REPO_ROOT / "src",
                 "--cache-root", self.cache, "-o", exe], self.stage)
        command([exe], self.stage)


if __name__ == "__main__":
    unittest.main()
