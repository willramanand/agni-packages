"""One real UIX project, the four generated veneers and the same Data 1.1 runtime."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import CLANG, CLANGXX, REPO_ROOT, _vcvars64_env, agni_executable
from test_event_host import command, compiler, runtime


class GeneratedDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="veyl generated ")
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        cls.dll = runtime(work)
        cls.cli = compiler(work)
        cls.case = work / "project"
        shutil.copytree(REPO_ROOT / "tests/data/events/generated", cls.case)
        command([cls.cli, "build", "veyl.json", "-o", "parent.uib", "--meta-dir", "meta"], cls.case)

    def stage(self, lang, output, host):
        directory = self.case / lang
        directory.mkdir()
        shutil.copy2(REPO_ROOT / "tests/abi/generated" / host, directory)
        shutil.copy2(self.case / "parent.uib", directory)
        command([self.cli, "bindgen", "--meta", self.case / "meta/demo_parent.meta.json",
                 "--lang", lang, "--out", output], directory)
        return directory

    def native(self, cpp):
        lang = "cpp" if cpp else "c"
        src = "host." + lang
        stage = self.stage(lang, "parent.hpp" if cpp else "parent.h", src)
        shutil.copy2(self.dll, stage)
        shutil.copytree(REPO_ROOT / "include", stage / "include")
        if cpp:
            shutil.copy2(REPO_ROOT / "bindings/cpp/veyl.hpp", stage)
        if os.name == "nt":
            lib = self.dll.with_suffix(".lib")
            shutil.copy2(lib, stage)
            link = [lib.name]
            tool, build_env = (CLANGXX if cpp else CLANG), _vcvars64_env()
            host_env = dict(os.environ, PATH=os.path.join(os.environ["SystemRoot"], "System32"))
        else:
            link = ["-L.", "-lveyl", "-Wl,-rpath,$ORIGIN"]
            tool = os.environ.get("CXX", "c++") if cpp else os.environ.get("CC", "cc")
            build_env = None
            host_env = dict(os.environ, PATH="", LD_LIBRARY_PATH="")
        exe = stage / ("host.exe" if os.name == "nt" else "host")
        command([tool, "-std=c++17" if cpp else "-std=c11", "-Wall", "-Wextra", "-Werror",
                 "-DVEYL_SHARED", "-Iinclude", src, *link, "-o", exe.name], stage, build_env)
        command([exe], stage, host_env)

    def test_c(self):
        self.native(False)

    def test_cpp(self):
        self.native(True)

    def test_agni(self):
        stage = self.stage("agni", "demo_parent.agni", "host.agni")
        shutil.copy2(REPO_ROOT / "bindings/agni/veyl.agni", stage)
        exe = stage / ("host.exe" if os.name == "nt" else "host")
        command([agni_executable(), "build", stage / "host.agni", "-j", "1", "--module-root", stage,
                 "--cache-root", stage / "cache", "-o", exe], stage)
        command([exe, self.dll], stage)

    def test_csharp(self):
        stage = self.stage("csharp", "Parent.cs", "Host.cs")
        shutil.copy2(REPO_ROOT / "bindings/csharp/Veyl.cs", stage)
        (stage / "Host.csproj").write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            '<TargetFramework>net10.0</TargetFramework><OutputType>Exe</OutputType>'
            '<Nullable>enable</Nullable><TreatWarningsAsErrors>true</TreatWarningsAsErrors>'
            '</PropertyGroup></Project>', encoding="utf-8")
        (stage / "NuGet.Config").write_text(
            '<configuration><packageSources><clear/></packageSources></configuration>', encoding="utf-8")
        command(["dotnet", "build", "-m:1", "--disable-build-servers", "-c", "Release"], stage)
        command(["dotnet", "bin/Release/net10.0/Host.dll", self.dll], stage)


if __name__ == "__main__":
    unittest.main()
