"""Exercise the installed UIX grammar and the real Content-Length LSP transport."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bindgen import REPO_ROOT, agni_executable
from test_veyl_cli import _frame_lsp, _parse_lsp_stream


class Grammar(unittest.TestCase):
    def test_language_contribution(self):
        editor = REPO_ROOT / "editors/vscode"
        package = json.loads((editor / "package.json").read_text(encoding="utf-8"))
        language, = package["contributes"]["languages"]
        grammar, = package["contributes"]["grammars"]
        self.assertEqual(language["extensions"], [".uix"])
        self.assertEqual(language["id"], grammar["language"])
        config = json.loads((editor / language["configuration"]).read_text(encoding="utf-8"))
        self.assertIn(["{", "}"], config["brackets"])
        tm = json.loads((editor / grammar["path"]).read_text(encoding="utf-8"))
        self.assertEqual(tm["scopeName"], grammar["scopeName"])
        repo = tm["repository"]

        def check(pattern):
            for key in ("match", "begin", "end"):
                if key in pattern:
                    re.compile(pattern[key])
            if "include" in pattern and pattern["include"].startswith("#"):
                self.assertIn(pattern["include"][1:], repo)
            for child in pattern.get("patterns", []):
                check(child)

        for obj in (tm, *repo.values()):
            check(obj)
        pattern = repo["directive"]["match"]
        for keyword in ("@ui", "@prop", "@state", "@derived", "@module", "@enum",
                        "@record", "@event", "@import", "@fn", "@foreach", "@slot"):
            self.assertRegex(keyword, pattern)
        self.assertNotRegex("admin@module.com", pattern)
        self.assertRegex("<ui.Button", repo["tag"]["begin"])
        self.assertIn({"include": "#expression"}, repo["expression"]["patterns"])
        attrs = next(p["match"] for p in repo["tag"]["patterns"] if "binding" in p.get("name", ""))
        for name in ("@bind:value", "bind:value", "class:active", "style:width", "on:action.save"):
            self.assertIsNotNone(re.fullmatch(attrs, name))


def position(src, offset):
    prefix = src[:offset]
    return {"line": prefix.count("\n"),
            "character": len(prefix.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2}


def token_range(src, token):
    i = src.index(token)
    return {"start": position(src, i), "end": position(src, i + len(token))}


def edited(src, action, uri):
    change, = action["edit"]["changes"][uri]
    lines = src.splitlines(keepends=True)

    def offset(point):
        i = point["line"]
        line = lines[i].encode("utf-16-le")[:point["character"] * 2].decode("utf-16-le")
        return sum(map(len, lines[:i])) + len(line)

    start = offset(change["range"]["start"])
    end = offset(change["range"]["end"])
    return src[:start] + change["newText"] + src[end:]


class Editor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("VEYL_CLI"):
            cls.exe = Path(os.environ["VEYL_CLI"]).resolve(strict=True)
            return
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.exe = Path(root.name) / ("veyl.exe" if os.name == "nt" else "veyl")
        subprocess.run([agni_executable(), "build", str(REPO_ROOT / "tools/veyl-cli/main.agni"),
                        "--module-root", str(REPO_ROOT / "src"), "-j", "1",
                        "--cache-root", str(Path(root.name) / "cache"), "-o", str(cls.exe)], check=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="UIX project ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.main = self.root / "Main.uix"
        self.uri = self.main.as_uri()
        self.frames = []

    def send(self, method, **params):
        self.frames.append({"method": "textDocument/" + method, "params": params})

    def open(self, text, uri=None):
        self.send("didOpen", textDocument={"uri": uri or self.uri, "version": 1, "text": text})

    def change(self, text, version=2):
        self.send("didChange", textDocument={"uri": self.uri, "version": version},
                  contentChanges=[{"text": "obsolete"}, {"text": text}])

    def actions(self, selection=None, **context):
        selection = selection or {"start": {"line": 0, "character": 0}, "end": {"line": 99, "character": 0}}
        self.send("codeAction", textDocument={"uri": self.uri}, range=selection,
                  context={"diagnostics": [], **context})
        self.frames[-1]["id"] = "actions:" + str(len(self.frames))

    def run_server(self):
        stream = [{"method": "initialize", "id": 42, "params": {}}, *self.frames,
                  {"method": "shutdown", "id": 73}, {"method": "exit"}]
        self.frames.clear()
        p = subprocess.run([str(self.exe), "lsp"], cwd=self.root, capture_output=True,
                           input=b"".join(_frame_lsp(dict(f, jsonrpc="2.0")) for f in stream),
                           timeout=15, check=True)
        result = _parse_lsp_stream(p.stdout)
        self.assertEqual(result[0]["id"], 42)
        self.assertTrue(result[0]["result"]["capabilities"]["codeActionProvider"])
        self.assertEqual(result[-1]["id"], 73)
        return [r["result"] if "id" in r else r["params"]["diagnostics"] for r in result[1:-1]]

    def test_manifest_explicit_override_and_full_sync(self):
        (self.root / "veyl.json").write_text('{"uiVersion":2,"components":["Main.uix"]}', encoding="utf-8")
        self.main.write_text("@ui 9", encoding="utf-8")
        v2 = "@component demo.Main\n@state count: i64 = 0\n<text>{count}</text>"
        self.open(v2)
        self.change("@ui 1\n@component demo.Main\n@state i64 count = 0\n<text>@count</text>")
        self.change("@ui 2\n" + v2, 3)
        self.send("didClose", textDocument={"uri": self.uri})
        self.actions()
        self.assertEqual(self.run_server(), [[], [], [], [], []])
        self.assertEqual(self.main.read_text(encoding="utf-8"), "@ui 9")

    def test_edition_fix_and_stale_action_invalidation(self):
        source = "\ufeff/* 😀 */ @ui 9\n@component demo.Main\n@state n: i64 = 0\n<text>{n}</text>"
        self.open(source)
        self.actions(token_range(source, "@ui 9"))
        self.actions(token_range(source, "@component"))
        self.actions(only=["refactor"])
        self.change(source.replace("@ui 9", "@ui 2"))
        self.actions()
        bad, fixes, *empty = self.run_server()
        self.assertEqual(bad[0]["code"], "UI1001")
        self.assertEqual(bad[0]["range"], token_range(source, "@ui 9"))
        self.assertEqual(len(fixes), 1)
        self.assertEqual(edited(source, fixes[0], self.uri), source.replace("@ui 9", "@ui 2"))
        self.assertEqual(empty, [[], [], [], []])

    def test_switch_edition_only_when_syntax_matches(self):
        v1 = "@component demo.Main\n@state i64 count = 0\n<text>@count</text>"
        v2 = "@component demo.Main\n@state count: i64 = 0\n<text>{count}</text>"
        for src, wanted in [(v2, "@ui 2\n" + v2), ("@ui 2\n" + v1, "@ui 1\n" + v1),
                            ("@ui 1\n" + v2, "@ui 2\n" + v2),
                            ("@ui 1\n@ui 2\n" + v1, "@ui 1\n\n" + v1)]:
            with self.subTest(src=src):
                self.open(src)
                self.actions()
                bad, fixes = self.run_server()
                self.assertTrue(bad)
                self.assertEqual(len(fixes), 1, fixes)
                self.assertEqual(edited(src, fixes[0], self.uri), wanted)
                self.open(wanted)
                self.assertEqual(self.run_server(), [[]])

    def test_immutable_write_uses_actual_target_span_and_type(self):
        src = ('@ui 2\n@component demo.Main\n@prop count: i64\n@state selected: i64 = 0\n'
               '@state wrong: string = ""\n<button aria-label="😅 🙀" on:click={count = 2}>OK</button>')
        self.open(src)
        self.actions()
        bad, fixes = self.run_server()
        self.assertEqual(bad[0]["code"], "UI2201")
        self.assertEqual(bad[0]["range"]["start"], position(src, src.rindex("count")))
        self.assertEqual(bad[0]["relatedInformation"][0]["location"]["range"]["start"]["line"], 2)
        self.assertIn("i64", bad[0]["message"])
        self.assertEqual(len(fixes), 1)
        fixed = edited(src, fixes[0], self.uri)
        self.assertEqual(fixed, src.replace("count = 2", "selected = 2"))
        self.open(fixed)
        self.assertEqual(self.run_server(), [[]])

    def test_nearest_edition_for_new_leaf_and_malformed_manifest(self):
        (self.root / "veyl.json").write_text('{"uiVersion":1}', encoding="utf-8")
        child = self.root / "child é + group"
        child.mkdir()
        mf = child / "veyl.json"
        mf.write_text('{"uiVersion":2}', encoding="utf-8")
        path = child / "New.uix"
        self.uri = path.as_uri().replace(":", "%3A").replace("file%3A", "file:")
        src = "@component demo.New\n@state n: i64 = 0\n<text>{n}</text>"
        self.open(src)
        self.assertEqual(self.run_server(), [[]])
        self.assertFalse(path.exists())
        mf.write_text('{"uiVersion":7}', encoding="utf-8")
        self.open(src)
        self.actions()
        bad, fixes = self.run_server()
        self.assertTrue(bad)
        self.assertEqual(fixes, [])

    def test_no_quick_fixes_for_unrelated_problems(self):
        for src in ('@ui 2\n@component demo.Bad\n@state a = null\n<box/>',
                    '@ui 2\n@component demo.Bad\n@prop count: i64\n@state wrong: bool = true\n'
                    '<button on:click={count = 3}>OK</button>',
                    '@ui 1\n@component demo.Bad\n@import "./Missing.uix" as M\n<M/>'):
            with self.subTest(src=src):
                self.open(src)
                self.actions()
                errors, actions = self.run_server()
                self.assertTrue(errors)
                self.assertEqual(actions, [])

    def test_invalid_payload_uses_disk_declaration_location(self):
        fixture = REPO_ROOT / "tests/data/events/fixed"
        child = self.root / "SelectItem.uix"
        child.write_bytes((fixture / child.name).read_bytes())
        parent = (fixture / "Parent.uix").read_text(encoding="utf-8")
        self.open(parent.replace("event.id", "event.key"))
        self.actions()
        errors, actions = self.run_server()
        where = errors[0]["relatedInformation"][0]["location"]
        self.assertEqual(where["uri"], child.as_uri())
        self.assertEqual(where["range"]["start"], {"line": 4, "character": 0})
        self.assertEqual(len(actions), 1)
        self.assertIn("event.id", actions[0]["title"])

    def test_enum_member_fixes_use_imported_declaration(self):
        (self.root / "veyl.json").write_text(
            '{"uiVersion":2,"namespace":"app","sourceRoot":".","components":["Main.uix"]}',
            encoding="utf-8")
        module = self.root / "types.uix"
        decl = "@module app.types\n@enum Role { user = 1, editor = 2 }\n"
        module.write_text(decl, encoding="utf-8")
        src = ("@component app.Main\n@import app::types::{Role}\n"
               "@state selected: Role = Role.admin\n<box/>")
        self.open(src)
        self.actions(token_range(src, "admin"))
        errors, actions = self.run_server()
        self.assertIn("UI2113", [d["code"] for d in errors], errors)
        diag = next(d for d in errors if d["code"] == "UI2113")
        self.assertEqual(diag["range"], token_range(src, "admin"))
        self.assertIn("Role", diag["message"])
        self.assertIn("admin", diag["message"])
        where = diag["relatedInformation"][0]["location"]
        self.assertEqual(where["uri"], module.as_uri())
        self.assertEqual(where["range"]["start"], position(decl, decl.index("@enum")))
        self.assertEqual(len(actions), 2)
        fixed = [edited(src, a, self.uri) for a in actions]
        self.assertEqual(fixed, [src.replace("admin", member) for member in ("user", "editor")])
        self.open(fixed[0])
        self.change(fixed[1])
        self.assertEqual(self.run_server(), [[], []])

    def test_literal_inference_and_immutable_derived(self):
        src = ("@ui 2\n@component demo.Main\n@derived count = 0\n@state selection = 1\n"
               "@state other = false\n<button on:click={count += 1}>OK</button>")
        self.open(src)
        self.actions()
        bad, fixes = self.run_server()
        self.assertIn("UI2201", [d["code"] for d in bad], bad)
        self.assertEqual(len(fixes), 1)
        fixed = edited(src, fixes[0], self.uri)
        self.assertEqual(fixed, src.replace("count +=", "selection +="))
        self.open(fixed)
        self.assertEqual(self.run_server(), [[]])

    def test_standalone_document_and_closed_buffer(self):
        self.uri = "untitled:新しい"
        self.open("@component demo.Main\n@state n: i64 = 0\n<text>{n}</text>")
        self.actions()
        self.send("didClose", textDocument={"uri": self.uri})
        self.actions()
        bad, fixes, closed, stale = self.run_server()
        self.assertEqual(bad[0]["code"], "UI1010")
        self.assertEqual(len(fixes), 1)
        self.assertEqual([closed, stale], [[], []])

    def test_local_enum_members(self):
        for value in ("Role.admin", ".admin"):
            with self.subTest(value=value):
                src = ("@ui 2\n@component demo.Main\n@enum Role { user = 1, editor = 2 }\n"
                       f"@state selected: Role = {value}\n<box/>")
                self.open(src)
                self.actions()
                bad, fixes = self.run_server()
                diag = next(d for d in bad if d["code"] == "UI2113")
                self.assertIn("relatedInformation", diag)
                self.assertEqual(diag["range"], token_range(src, "admin"))
                self.assertEqual(len(fixes), 2)
                self.assertEqual(edited(src, fixes[0], self.uri), src.replace("admin", "user"))
                self.open(edited(src, fixes[0], self.uri))
                self.assertEqual(self.run_server(), [[]])

    def test_quoted_enum_prop_edits_only_literal(self):
        (self.root / "veyl.json").write_text(
            '{"uiVersion":2,"namespace":"app","sourceRoot":"."}', encoding="utf-8")
        module = self.root / "types.uix"
        module.write_text("@module app.types\n@enum Role { user = 1, editor = 2 }\n", encoding="utf-8")
        (self.root / "Child.uix").write_text(
            "@component app.Child\n@import app::types::{Role}\n@prop role: Role\n<box/>", encoding="utf-8")
        src = '@component app.Main\n@import "./Child.uix" as Child\n<Child role = "admin"/>'
        self.open(src)
        self.actions()
        bad, fixes = self.run_server()
        self.assertIn("UI2113", [d["code"] for d in bad], bad)
        diag = next(d for d in bad if d["code"] == "UI2113")
        self.assertEqual(diag["range"], token_range(src, "admin"))
        self.assertEqual(diag["relatedInformation"][0]["location"]["uri"], module.as_uri())
        self.assertEqual(len(fixes), 2)
        self.assertEqual(edited(src, fixes[1], self.uri), src.replace('"admin"', '"editor"'))
        self.open(edited(src, fixes[1], self.uri))
        self.assertEqual(self.run_server(), [[]])

    def test_action_context_does_not_match_unrelated_diagnostic(self):
        src = "@ui 9\n@component demo.Main\n@state n: i64 = 0\n<text>{n}</text>"
        self.open(src)
        self.actions(diagnostics=[{"code": "UI1001", "range": token_range(src, "@component")}])
        self.actions(diagnostics=[{"code": "UI1001", "source": "other"}])
        self.actions(diagnostics=[{"code": "UI1001", "range": token_range(src, "@ui 9")}])
        bad, stale, other, valid = self.run_server()
        self.assertEqual([item["code"] for item in bad], ["UI1001", "UI1010"])
        self.assertEqual([stale, other], [[], []])
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0]["diagnostics"], [bad[0]])

    def test_event_field_uses_open_child_and_refreshes_importer(self):
        fixture = REPO_ROOT / "tests/data/events/fixed"
        child = self.root / "SelectItem.uix"
        child.write_bytes((fixture / child.name).read_bytes())
        parent = (fixture / "Parent.uix").read_text(encoding="utf-8").replace("Display", "🌤️🕑")
        overlay = child.read_text(encoding="utf-8").replace("@event select(i64 id)", "@event select(i64 index)")
        self.open(parent)
        self.open(overlay, child.as_uri())
        self.actions()
        self.send("didClose", textDocument={"uri": child.as_uri()})
        self.actions()
        base, opened, bad, fixes, *empty = self.run_server()
        self.assertEqual([base, opened, *empty], [[], [], [], [], []])
        diag = next(d for d in bad if d["code"] == "UI2102")
        self.assertIn("index: i64", diag["message"])
        self.assertEqual(diag["range"]["start"], position(parent, parent.index("event.id") + 6))
        related = diag["relatedInformation"][0]
        self.assertEqual(related["location"]["uri"], child.as_uri())
        self.assertEqual(related["location"]["range"]["start"], position(overlay, overlay.index("@event")))
        self.assertEqual(len(fixes), 1)
        fixed = edited(parent, fixes[0], self.uri)
        self.assertEqual(fixed, parent.replace("event.id", "event.index"))
        self.open(overlay, child.as_uri())
        self.open(fixed)
        self.assertEqual(self.run_server(), [[], []])


if __name__ == "__main__":
    unittest.main()
