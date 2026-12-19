"""One real UIX project, the four generated veneers and the same Data 1.1 runtime."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import CLANG, CLANGXX, REPO_ROOT, _vcvars64_env, agni_executable
from test_event_host import command, compiler, import_library, runtime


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
            lib = import_library(self.dll)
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

    def test_agni_packaged_client(self):
        # Separate source, executable and working directories. A valid runtime
        # in cwd must never substitute for a missing executable-side library.
        src = self.case / "client source"
        src.mkdir()
        shutil.copy2(self.case / "Types.uix", src)
        for name in ("client.agni", "Client.uix"):
            shutil.copy2(REPO_ROOT / "tests/abi/generated" / name, src)
        shutil.copy2(REPO_ROOT / "bindings/agni/veyl.agni", src)
        (src / "veyl.json").write_text(
            '{"uiVersion":2,"components":["Types.uix","Client.uix"]}\n', encoding="utf-8")
        command([self.cli, "build", "veyl.json", "-o", "client.uib", "--meta-dir", "meta"], src)
        command([self.cli, "bindgen", "--meta", "meta/demo_client.meta.json",
                 "--lang", "agni", "--out", "demo_client.agni"], src)

        agni = agni_executable()
        flags = ["-j", "1", "--module-root", src, "--cache-root", src / "cache"]
        exe = src / ("client.exe" if os.name == "nt" else "client")
        command([agni, "build", src / "client.agni", "--release", *flags, "-o", exe], src)
        denied = src / "denied.agni"
        denied.write_text(
            "module denied;\nimport demo_client::Client;\nimport veyl::VeylError;\n"
            "pub fn write(c: &Client) fails VeylError { try c.set_doubled(7); return ok(); }\n",
            encoding="utf-8")
        result = subprocess.run([agni, "check", denied, *flags], cwd=src,
                                text=True, capture_output=True, timeout=120)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("E0100: unknown function 'set_doubled'", result.stdout + result.stderr)

        installed = self.case / "relocated app"
        cwd = self.case / "unrelated cwd"
        installed.mkdir()
        cwd.mkdir()
        app = installed / exe.name
        shutil.copy2(exe, app)
        shutil.copy2(src / "client.uib", cwd)
        library = "veyl.dll" if os.name == "nt" else "libveyl.so"
        shutil.copy2(self.dll, cwd / library)
        env = {"PATH": ""}
        if os.name == "nt":
            env.update(SystemRoot=os.environ["SystemRoot"],
                       PATH=os.path.join(os.environ["SystemRoot"], "System32"))
        command([app, "expect-missing"], cwd, env)
        shutil.copy2(self.dll, installed / library)
        command([app], cwd, env)

    def test_agni_reload(self):
        src = self.case / "reload"
        src.mkdir()
        shutil.copy2(REPO_ROOT / "tests/abi/generated/reload.agni", src)
        shutil.copy2(REPO_ROOT / "bindings/agni/veyl.agni", src)
        shutil.copy2(self.dll, src / ("veyl.dll" if os.name == "nt" else "libveyl.so"))
        (src / "veyl.json").write_text(
            '{"uiVersion":2,"components":["Anchor.uix","Board.uix"]}\n', encoding="utf-8")
        (src / "Anchor.uix").write_text(
            "@ui 2\n@component demo.Anchor\n<text>Unchanged</text>\n", encoding="utf-8")
        for name, expr in (("old", "title"), ("changed", "title"),
                           ("broken", "title + title"), ("next", 'title + " next"')):
            button = "Before" if name == "old" else "After"
            extra = "@state extra: bool = false\n" if name == "changed" else ""
            more = "" if name == "old" else "<text>New structure</text>"
            (src / "Board.uix").write_text(
                "@ui 2\n@component demo.Board\n@state count: i64 = 1\n"
                f'@state title: string = "Start"\n{extra}@derived display: string = {expr}\n'
                "@event bump(id: i64)\n<column>\n"
                '    <button on:click={count = count + 1; emit bump(count)}>'
                f"{button}</button>\n    <text>{{display}}</text>{more}\n</column>\n",
                encoding="utf-8")
            command([self.cli, "build", "veyl.json", "-o", name + ".uib", "--meta-dir", name], src)
        command([self.cli, "bindgen", "--meta", "old/demo_board.meta.json",
                 "--lang", "agni", "--out", "demo_board.agni"], src)
        exe = src / ("reload.exe" if os.name == "nt" else "reload")
        command([agni_executable(), "build", src / "reload.agni", "--release", "-j", "1",
                 "--module-root", src, "--cache-root", src / "cache", "-o", exe], src)
        command([exe], src)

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
