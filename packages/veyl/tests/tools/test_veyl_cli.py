#!/usr/bin/env python3
"""End-to-end tests for native Agni veyl CLI (`check`, `build`, `inspect`, `watch`, `bindgen`, `lsp`)."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_bindgen import CLANG, CLANGXX, agni_executable, REPO_ROOT, _vcvars64_env


COUNTER_V1 = """@ui 1
@component demo.Counter
@state i64 count = 0
@derived string label = "Count: " + str(count)
@event increment()

<column class="gap-2 p-4">
  <text>@label</text>
  <button on:click="count = count + 1; emit increment()">Add</button>
</column>
"""

COUNTER_V2 = """@ui 1
@component demo.Counter
@state i64 count = 0
@derived string label = "Total: " + str(count)
@prop bool enabled = true
@event increment()

<column class="gap-2 p-4">
  <text>@label</text>
  <button on:click="count = count + 1; emit increment()">Increment</button>
</column>
"""

BAD_TYPE_UIX = """@ui 1
@component demo.BadType
@state i64 n = 0
@derived string s = "x" + n
<box/>
"""

BROKEN_UIX = """@ui 1
@component demo.BadA11y
@state i64 n = 0
<button/>
"""


def _frame_lsp(msg: dict) -> bytes:
    body = json.dumps(msg, separators=(",", ":")).encode("utf-8")
    hdr = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return hdr + body


def _parse_lsp_stream(data: bytes) -> list[dict]:
    out: list[dict] = []
    pos = 0
    while pos < len(data):
        sep = data.find(b"\r\n\r\n", pos)
        if sep < 0:
            break
        hdr_text = data[pos:sep].decode("ascii", errors="replace")
        clen = 0
        for line in hdr_text.splitlines():
            if line.lower().startswith("content-length:"):
                clen = int(line.split(":", 1)[1].strip())
        body_start = sep + 4
        body_end = body_start + clen
        out.append(json.loads(data[body_start:body_end].decode("utf-8")))
        pos = body_end
    return out


class VeylCliTest(unittest.TestCase):
    _tmp_dir_obj: tempfile.TemporaryDirectory[str]
    veyl_exe: pathlib.Path

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_dir_obj = tempfile.TemporaryDirectory()
        cls.veyl_exe = pathlib.Path(cls._tmp_dir_obj.name) / "veyl.exe"
        build = subprocess.run(
            [
                agni_executable(),
                "build",
                str(REPO_ROOT / "tools" / "veyl-cli" / "main.agni"),
                "--module-root",
                str(REPO_ROOT / "src"),
                "--cache-root",
                str(pathlib.Path(cls._tmp_dir_obj.name) / ".cache"),
                "-o",
                str(cls.veyl_exe),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if build.returncode != 0:
            raise AssertionError(f"agni build veyl.exe failed:\n{build.stdout}\n{build.stderr}")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp_dir_obj.cleanup()

    def test_help_and_check(self) -> None:
        h = subprocess.run([str(self.veyl_exe), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(h.returncode, 0, h.stderr)
        self.assertIn("Usage:", h.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            good = tdir / "good.uix"
            bad_type = tdir / "bad_type.uix"
            bad_a11y = tdir / "bad_a11y.uix"
            good.write_text(COUNTER_V1, encoding="utf-8")
            bad_type.write_text(BAD_TYPE_UIX, encoding="utf-8")
            bad_a11y.write_text(BROKEN_UIX, encoding="utf-8")

            r_good = subprocess.run([str(self.veyl_exe), "check", str(good)], capture_output=True, text=True, check=False)
            self.assertEqual(r_good.returncode, 0, r_good.stderr)

            r_bad1 = subprocess.run([str(self.veyl_exe), "check", str(bad_type), "--json"], capture_output=True, text=True, check=False)
            self.assertEqual(r_bad1.returncode, 1)
            p1 = json.loads(r_bad1.stdout)
            self.assertFalse(p1["ok"])
            self.assertIn("UI2101", {d["code"] for d in p1["diagnostics"]})

            r_bad2 = subprocess.run([str(self.veyl_exe), "check", str(bad_a11y), "--json"], capture_output=True, text=True, check=False)
            self.assertEqual(r_bad2.returncode, 1)
            p2 = json.loads(r_bad2.stdout)
            self.assertFalse(p2["ok"])
            self.assertIn("UI3301", {d["code"] for d in p2["diagnostics"]})

    def test_build_inspect_a11y_and_bindgen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            src = tdir / "counter.uix"
            uib = tdir / "counter.uib"
            meta = tdir / "counter.meta.json"
            src.write_text(COUNTER_V2, encoding="utf-8")

            rb = subprocess.run(
                [str(self.veyl_exe), "build", str(src), "-o", str(uib), "--meta", str(meta)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rb.returncode, 0, rb.stderr)
            self.assertTrue(uib.is_file() and uib.stat().st_size > 64)
            self.assertTrue(meta.is_file())

            ri = subprocess.run(
                [str(self.veyl_exe), "inspect", str(uib), "--a11y", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ri.returncode, 0, ri.stderr)
            rep = json.loads(ri.stdout)
            self.assertEqual(rep["components"][0]["name"], "demo.Counter")
            self.assertIn("a11y-dump/1", rep["a11y_dump"])
            self.assertIn("Increment", rep["a11y_dump"])

            # Generate veneers via native CLI bindgen & verify compile checks
            c_hdr = tdir / "demo_counter.h"
            cpp_hdr = tdir / "demo_counter.hpp"
            cx_ven = tdir / "demo_counter.agni"
            for lang, out_p in [("c", c_hdr), ("cpp", cpp_hdr), ("agni", cx_ven)]:
                bg = subprocess.run(
                    [str(self.veyl_exe), "bindgen", "--meta", str(meta), "--lang", lang, "--out", str(out_p)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(bg.returncode, 0, f"veyl bindgen {lang} failed:\n{bg.stderr}")
                self.assertNotIn("set_label", out_p.read_text(encoding="utf-8"))

            # Invalid selectors must leave the last valid binding untouched.
            generated = cx_ven.read_bytes()
            for lang in ("crux", "c3"):
                with self.subTest(lang=lang):
                    rejected = subprocess.run(
                        [str(self.veyl_exe), "bindgen", "--meta", str(meta), "--lang", lang, "--out", str(cx_ven)],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(rejected.returncode, 2, rejected.stderr)
                    self.assertIn(f"unsupported bindgen target '{lang}'", rejected.stderr)
                    self.assertEqual(cx_ven.read_bytes(), generated)

            c_user = tdir / "u.c"
            c_user.write_text('#include "demo_counter.h"\nint ok(void) { return 0; }\n', encoding="utf-8")
            cc = subprocess.run(
                [CLANG, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(REPO_ROOT / "include"), "-I", str(tdir), "-fsyntax-only", str(c_user)],
                capture_output=True,
                text=True,
                env=_vcvars64_env(),
                check=False,
            )
            self.assertEqual(cc.returncode, 0, cc.stderr)

            cpp_user = tdir / "u.cpp"
            cpp_user.write_text('#include "demo_counter.hpp"\nint ok() { return 0; }\n', encoding="utf-8")
            cxx = subprocess.run(
                [CLANGXX, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(REPO_ROOT / "include"), "-I", str(REPO_ROOT / "bindings" / "cpp"), "-I", str(tdir), "-fsyntax-only", str(cpp_user)],
                capture_output=True,
                text=True,
                env=_vcvars64_env(),
                check=False,
            )
            self.assertEqual(cxx.returncode, 0, cxx.stderr)

            (tdir / "veyl.agni").write_text((REPO_ROOT / "bindings" / "agni" / "veyl.agni").read_text(encoding="utf-8"), encoding="utf-8")
            cx_chk = subprocess.run(
                [agni_executable(), "check", str(cx_ven), "--module-root", str(tdir), "--cache-root", str(tdir / ".cache")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cx_chk.returncode, 0, f"{cx_chk.stdout}\n{cx_chk.stderr}")

    def test_watch_hot_reload_and_error_overlay_preserves_valid_uib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            src = tdir / "app.uix"
            uib = tdir / "app.uib"
            meta = tdir / "app.meta.json"
            src.write_text(COUNTER_V1, encoding="utf-8")

            observed_v2_bytes: list[bytes] = []

            def driver_edits() -> None:
                # Wait until initial v1 build lands
                for _ in range(40):
                    if uib.is_file():
                        break
                    time.sleep(0.02)
                v1_bytes = uib.read_bytes()
                src.write_text(COUNTER_V2, encoding="utf-8")
                # Wait for hot reload to update .uib
                for _ in range(40):
                    if uib.is_file() and uib.read_bytes() != v1_bytes:
                        break
                    time.sleep(0.025)
                observed_v2_bytes.append(uib.read_bytes())
                # Write broken .uix and ensure error overlay does not clobber valid v2 .uib
                src.write_text(BROKEN_UIX, encoding="utf-8")

            th = threading.Thread(target=driver_edits, daemon=True)
            th.start()
            rw = subprocess.run(
                [
                    str(self.veyl_exe),
                    "watch",
                    str(src),
                    "-o",
                    str(uib),
                    "--meta",
                    str(meta),
                    "--interval-ms",
                    "25",
                    "--max-ticks",
                    "60",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            th.join(timeout=5.0)
            self.assertEqual(rw.returncode, 0, rw.stderr)
            self.assertTrue(observed_v2_bytes, "v2 build must occur during watch")
            self.assertEqual(uib.read_bytes(), observed_v2_bytes[0], "broken edit must preserve previous valid .uib")
            events = [json.loads(line) for line in rw.stdout.splitlines() if line.strip()]
            reloads = [e for e in events if e.get("event") == "reloaded"]
            errs = [e for e in events if e.get("ok") is False]
            self.assertGreaterEqual(len(reloads), 2)
            self.assertGreaterEqual(len(errs), 1)
            self.assertIn("UI3301", {d["code"] for d in errs[-1]["diagnostics"]})

    def test_lsp_stdio_framed_roundtrip(self) -> None:
        stream = b"".join(
            [
                _frame_lsp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                _frame_lsp({"jsonrpc": "2.0", "method": "initialized", "params": {}}),
                _frame_lsp(
                    {
                        "jsonrpc": "2.0",
                        "method": "textDocument/didOpen",
                        "params": {
                            "textDocument": {
                                "uri": "file:///test.uix",
                                "languageId": "uix",
                                "version": 1,
                                "text": BROKEN_UIX,
                            }
                        },
                    }
                ),
                _frame_lsp(
                    {
                        "jsonrpc": "2.0",
                        "method": "textDocument/didChange",
                        "params": {
                            "textDocument": {"uri": "file:///test.uix", "version": 2},
                            "contentChanges": [{"text": BAD_TYPE_UIX}],
                        },
                    }
                ),
                _frame_lsp({"jsonrpc": "2.0", "id": 2, "method": "shutdown"}),
                _frame_lsp({"jsonrpc": "2.0", "method": "exit"}),
            ]
        )
        res = subprocess.run(
            [str(self.veyl_exe), "lsp"],
            input=stream,
            capture_output=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr.decode("utf-8", errors="replace"))
        msgs = _parse_lsp_stream(res.stdout)
        self.assertEqual(len(msgs), 4)
        self.assertEqual(msgs[0]["id"], 1)
        self.assertEqual(msgs[0]["result"]["capabilities"]["textDocumentSync"], 1)
        self.assertEqual(msgs[1]["method"], "textDocument/publishDiagnostics")
        self.assertEqual(msgs[1]["params"]["uri"], "file:///test.uix")
        self.assertIn("UI3301", {d["code"] for d in msgs[1]["params"]["diagnostics"]})
        self.assertEqual(msgs[2]["method"], "textDocument/publishDiagnostics")
        self.assertIn("UI2101", {d["code"] for d in msgs[2]["params"]["diagnostics"]})
        self.assertEqual(msgs[3]["id"], 2)
        self.assertIsNone(msgs[3]["result"])

    def test_project_manifest_build_and_meta_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = pathlib.Path(tmp)
            card = tdir / "card.uix"
            screen = tdir / "screen.uix"
            manifest = tdir / "veyl.json"
            out_uib = tdir / "app.uib"
            meta_dir = tdir / "meta"

            card.write_text(
                "@ui 1\n"
                "@component ui.Card\n"
                "@prop string title\n"
                "@slot default\n"
                "@event close()\n"
                "<column><text>@title</text><slot><text>Fallback</text></slot><button on:click=\"emit close()\">X</button></column>\n",
                encoding="utf-8",
            )
            screen.write_text(
                "@ui 1\n"
                "@component app.Main\n"
                '@import "./card.uix" as Card\n'
                '@state string heading = "Hello"\n'
                "<column><Card title=\"@heading\"><text>Body</text></Card></column>\n",
                encoding="utf-8",
            )
            manifest.write_text(
                json.dumps({"components": ["card.uix", "screen.uix"], "entry": "app.Main"}),
                encoding="utf-8",
            )

            chk = subprocess.run(
                [str(self.veyl_exe), "check", str(manifest), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
            self.assertTrue(json.loads(chk.stdout)["ok"])

            bld = subprocess.run(
                [str(self.veyl_exe), "build", str(manifest), "-o", str(out_uib), "--meta-dir", str(meta_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bld.returncode, 0, bld.stdout + bld.stderr)
            self.assertTrue(out_uib.is_file() and out_uib.stat().st_size > 64)
            self.assertTrue((meta_dir / "ui_card.meta.json").is_file())
            self.assertTrue((meta_dir / "app_main.meta.json").is_file())

            ins = subprocess.run(
                [str(self.veyl_exe), "inspect", str(out_uib), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ins.returncode, 0, ins.stderr)
            rep = json.loads(ins.stdout)
            names = [c["name"] for c in rep["components"]]
            self.assertEqual(names, ["ui.Card", "app.Main"])


if __name__ == "__main__":
    unittest.main()
