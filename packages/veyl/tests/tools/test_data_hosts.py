"""Run real Data 1.1 consumers with only the public SDK and the compiled UIX."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from test_bindgen import REPO_ROOT, agni_executable
from test_event_host import command, compiler, runtime


class DataHostsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        stage = Path(root.name)
        cls.library = runtime(stage)
        cli = compiler(stage)
        cls.case = stage / "data"
        shutil.copytree(REPO_ROOT / "tests/data/events/data", cls.case)
        command([cli, "build", "veyl.json", "-o", "data.uib", "--meta-dir", "meta"], cls.case)
        meta = json.loads((cls.case / "meta/demo_parent.meta.json").read_text(encoding="utf-8"))
        cls.digest = meta["interface_hash"]

    def test_agni_data(self):
        host = self.case / "agni_host"
        host.mkdir()
        shutil.copy2(REPO_ROOT / "bindings/agni/veyl.agni", host)
        shutil.copy2(REPO_ROOT / "tests/abi/host_data.agni", host)
        exe = host / ("host.exe" if os.name == "nt" else "host")
        command([agni_executable(), "build", host / "host_data.agni", "-j", "1",
                 "--module-root", host, "--cache-root", host / "cache", "-o", exe], host)
        command([exe, self.library, str(int(self.digest, 16))], self.case)

    def test_csharp_data(self):
        host = self.case / "csharp_host"
        host.mkdir()
        shutil.copy2(REPO_ROOT / "bindings/csharp/Veyl.cs", host)
        shutil.copy2(REPO_ROOT / "tests/abi/host_data.cs", host)
        (host / "Host.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            '<TargetFramework>net10.0</TargetFramework><OutputType>Exe</OutputType>'
            '<Nullable>enable</Nullable><TreatWarningsAsErrors>true</TreatWarningsAsErrors>'
            '</PropertyGroup></Project>', encoding="utf-8")
        (host / "NuGet.Config").write_text(
            '<configuration><packageSources><clear/></packageSources></configuration>', encoding="utf-8")
        command(["dotnet", "build", "-m:1", "--disable-build-servers", "-c", "Release"], host)
        result = command(["dotnet", "bin/Release/net10.0/Host.dll", self.library,
                          self.case / "data.uib", self.digest], host)
        self.assertIn("Data 1.1 C# passed", result)


if __name__ == "__main__":
    unittest.main()
